"""Tur başına uçtan uca gecikme ölçümü: "Eray sustu → Lucy sesi duyuldu" ne kadar sürdü?

Saat, kullanıcının KONUŞMASI BİTTİĞİ an başlar (dinleyici, son ses karesinin zamanıyla);
sesli olmayan turlarda (telefon/yazı) `brain.ask` başlatır. İşaretler tur başından ms:

    stt_done_at_ms        son ses karesi → yazıya döküldü. Sessizlik bekleme süresi (`stt_endpoint_ms`, ~1.25 sn) DAHİL;
                          Groq'a gidip gelme `stt_transcribe_ms` (~0.45 sn)
    anlam_model_done_at_ms / anlam_done_at_ms  anlama modeli döndü / anlam kutusu açıldı (değişiklikler uygulandı);
                          ilk cümle bunu bekler (`_gate`), `anlam_done` ile `llm_first_token` arası ölçüdür
    llm_first_chunk_at_ms LLM akışının ilk olayı (düşünme kalp atışı dahil); `llm_first_token` ile arası = düşünme bekleme
                          süresi. Kayıtta ayrıca `tok_in/tok_cache_read/tok_cache_write/tok_out/tok_think` (6e)
    llm_first_token_at_ms ilk LLM parçası (sohbet şeridi, akış)
    llm_first_done_at_ms  ilk LLM yanıtı (araç şeridi, akışsız)
    first_sentence_at_ms  ilk cümle TTS'e verildi
    first_audio_at_ms     ilk ses çalmaya başladı   ← kullanıcının hissettiği gecikme. `first_audio_kind`: "answer" (cevabın
                          sesi) ya da "status" (araç turunun bekleme cümlesi: "Bakıyorum."); durum cümlesi çaldıysa cevabın
                          kendi sesi `answer_audio_at_ms`'e yazılır
    answer_done_at_ms     ask() döndü

Tur kaydı ask bitince ve ilk ses geldiğinde yazılır (hangisi sonra olursa). Hoparlör akışa
bağlanan `voice_turn_id` ile ilk sesi bildirir. Kimliği olmayan eski çağrılar sırayla eşleşir.
`verified_outcome_at_ms`, bağımsız gözlemcinin ilk başarılı kontrolüdür. Sonradan gelen ölçüm,
aynı tur kimliğiyle güncel bir satır ekler. Sessiz kalınan tur (Lucy'ye söylenmedi, sessizlik ricası, geri
bildirim) "sessiz tur" notuyla hemen yazılır; ses çalmadan kesilen akış (`audio_cut`, barge-in)
"ses kesildi", hiç ses üretemeden biten akış (`audio_failed`) "ses üretilemedi" notu alır. Not
"ses gelmedi" artık yalnız bekleme sınırını aşan (gerçekten kaybolan) cevaptır. Her tur
`logs/latency_<gün>.jsonl`'a bir satır + RAM'de son 100 tur (`summary()` → debugPanel p50/p95).

    from core import latency
    latency.turn_start(at=son_ses_monotonic, src="voice")
    latency.ensure_turn()            # ask başında: sesli tur saati varsa ona dokunma
    latency.mark_once("first_token")
    latency.finish(model="...")      # ask sonunda

Oku: `python -m core.latency [YYYY-MM-DD]`
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import json
import statistics
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
# Diğer günlüklerle aynı kural: testler JARVIS_LOG_DIR ile ayrı dizine yazar (üretim ölçümü kirlenmesin).
from core.data_paths import log_dir as _log_dir

LOGS_DIR = _log_dir()

STALE_SEC = 20.0  # sesli tur saati bu kadar eskiyse (ör. uyandırma sözcüğü yoktu) yeni tur say
# Mühendislik sınırları (davranış değil): bekleyen cevap sesi en fazla bu kadar bekler / bu kadar tur birikir;
# aşan "ses gelmedi" notuyla yazılır (gerçekten kaybolmuş cevap). En uzun araç cevabı ~40 sn sürdü (E2/E3).
AWAIT_MAX_SEC = 120.0
AWAIT_MAX_TURNS = 4

_LOCK = threading.RLock()
_t0: float | None = None
_marks: dict = {}
_meta: dict = {}
_awaiting: deque = deque()   # ask bitti, cevabın ilk sesi bekleniyor (en eski önde): {t0, turn, meta, marks, at, [status_first]}
_status_pending = False      # süren turun bir durum cümlesi söyleniyor (`status_line`): sıradaki ses o cümledir
_turn = 0
_RECENT: deque = deque(maxlen=100)
# perf slice (Track C): records are built under _LOCK but written to disk / system_log AFTER it is released, so the
# audio thread (audio_started) and the brain thread (mark_once) never wait on file I/O. _IO_LOCK keeps file order.
_PENDING: list = []
_IO_LOCK = threading.Lock()
_tagged: dict[str, dict] = {}
_voice_thread = threading.local()


def _now() -> float:
    return time.monotonic()


def _tagged_for(turn_id: str | None) -> dict | None:
    return _tagged.get(turn_id) if turn_id is not None else None


def turn_start(at: float | None = None, src: str = "ask", turn_id: str | None = None,
               observe_answer: bool = False, persist: bool = True) -> None:
    """Yeni tur. `at` = time.monotonic() cinsinden gerçek başlangıç (konuşmanın bittiği an).

    Önceki cevabın sesi henüz çalmadıysa kayıt KAPATILMAZ: o ses yeni tur sürerken de çalabilir (araç turunun
    cevabı, Eray'ın araya girdiği söz sırada beklerken) ve kendi turuna yazılır."""
    global _t0, _turn, _status_pending, _meta, _marks
    with _LOCK:
        _expire_awaiting_locked()
        # A tool answer that sounds AFTER its status line is only waited for until Eray speaks again: if it had not
        # started by then it was cut or dropped, and must not take the next answer's sound.
        if src == "voice":
            for item in [i for i in _awaiting if i.get("status_first") and not i["meta"].get("voice_turn_id")]:
                _awaiting.remove(item)
                _write_locked(item, "cevap sesi gelmedi")
        # ask'a hiç ulaşmayan sesli tur (uyandırma sözcüğü yok, boş STT) kaydedilmez.
        _t0 = float(at) if at is not None else _now()
        _marks = {}
        _meta = {"src": src}
        _turn += 1
        _status_pending = False
        _voice_thread.turn_id = turn_id
        if turn_id is not None:
            _meta["voice_turn_id"] = turn_id
            _tagged[turn_id] = {"t0": _t0, "turn": _turn, "meta": _meta, "marks": _marks,
                                "registered_wall": time.time(), "observe_answer": observe_answer, "persist": persist}
            if len(_tagged) > 100:
                del _tagged[next(iter(_tagged))]
    _drain()


def ensure_turn() -> None:
    """ask başında: taze bir (sesli) tur saati varsa koru, yoksa şimdi başlat."""
    with _LOCK:
        fresh = (_t0 is not None and not _marks.get("answer_done_at_ms")
                 and _now() - _t0 < STALE_SEC)
        _voice_thread.turn_id = _meta.get("voice_turn_id") if fresh else None
    if not fresh:
        turn_start(src="ask")


def active() -> bool:
    return _t0 is not None


def current_voice_turn_id() -> str | None:
    return getattr(_voice_thread, "turn_id", None)


@contextmanager
def voice_scope(turn_id: str | None):
    previous = current_voice_turn_id()
    _voice_thread.turn_id = turn_id
    try:
        yield
    finally:
        _voice_thread.turn_id = previous


def attach_voice_turn() -> None:
    """Attach a newly started worker to the listener's current turn."""
    with _LOCK:
        _voice_thread.turn_id = _meta.get("voice_turn_id")


def audio_context(turn_id: str | None = None, composed_at: float | None = None) -> dict | None:
    """Capture attribution before a speaker stream hands work off to its playback thread."""
    with _LOCK:
        if turn_id is None:
            turn_id = current_voice_turn_id()
            if composed_at is not None:
                for candidate in reversed(_tagged.values()):
                    if 0 <= composed_at - candidate["registered_wall"] < STALE_SEC:
                        turn_id = candidate["meta"]["voice_turn_id"]
                        break
        item = _tagged_for(turn_id)
        if item is None:
            return None
        context = {"turn_id": turn_id, "kind": "status" if item.pop("status_pending", False) else "answer"}
        item["stream"] = context
        return context


def turn_snapshot(turn_id: str) -> dict:
    with _LOCK:
        item = _tagged.get(turn_id)
        return {"turn": item["turn"], **item["meta"], **item["marks"]} if item else {}


def observed_answer(turn_id: str) -> str:
    with _LOCK:
        return _tagged.get(turn_id, {}).get("answer_audio_text", "")


def verified_outcome(turn_id: str, at: float | None = None) -> bool:
    """Record the external observer's first passing check, even after the turn was written."""
    with _LOCK:
        item = _tagged.get(turn_id)
        when = _now() if at is None else at
        if item is None or when < item["t0"]:
            return False
        if "verified_outcome_at_ms" not in item["marks"]:
            item["marks"]["verified_outcome_at_ms"] = round((when - item["t0"]) * 1000)
            _refresh_written_locked(item)
    _drain()
    return True


def _refresh_written_locked(item: dict) -> None:
    # Append a revised snapshot for late events, keeping one in-memory row per turn.
    if item.get("written"):
        _write_locked(item)


def mark_once(name: str) -> None:
    """`<name>_at_ms` = tur başından bu yana ms. Tekrar çağrılar yok sayılır. "first_audio" → `audio_started`."""
    if name == "first_audio":
        audio_started()
        return
    global _status_pending
    with _LOCK:
        item = _tagged_for(current_voice_turn_id())
        marks, t0 = (item["marks"], item["t0"]) if item else (_marks, _t0)
        if t0 is None:
            return
        key = f"{name}_at_ms"
        if key in marks:
            return
        marks[key] = round((_now() - t0) * 1000)
        if name == "first_sentence":
            if item is not None:
                item.pop("status_pending", None)
            else:
                _status_pending = False
        if item is not None and name == "anlam_done":
            _refresh_written_locked(item)
    if name == "anlam_done":
        _drain(background=True)


def audio_started(async_io: bool = False, turn_id: str | None = None, kind: str | None = None,
                  at: float | None = None, context: dict | None = None, text: str = "", **spans_ms) -> None:
    """Hoparlör bir akışın İLK sesini çalmaya başladı (akış başına bir kez). Ses en eski bekleyen cevaba aittir
    (cevaplar sırayla seslenir); bekleyen yoksa süren turun ilk sesidir. `spans_ms` (ör. tts_synth=, play_prep=):
    ilk ses zincirinin açık süreleri, `<ad>_ms` olarak o turun kaydına yazılır. `async_io`: dosya yazımı ses
    kanalını bekletmesin diye arka plan iş parçacığında yapılır (hoparlör iş parçacığı)."""
    global _status_pending
    with _LOCK:
        _expire_awaiting_locked()
        spans = {f"{k}_ms": round(v) for k, v in spans_ms.items() if v is not None}
        if context is not None:
            turn_id, kind = context["turn_id"], context["kind"]
        if turn_id is not None:
            item = _tagged_for(turn_id)
            if item is not None:
                marks, meta = item["marks"], item["meta"]
                at_ms = round(((at if at is not None else _now()) - item["t0"]) * 1000)
                if context is not None and "audio_at_ms" not in context:
                    context["audio_at_ms"] = at_ms
                if kind != "status":
                    if "answer_audio_at_ms" not in marks:
                        if "first_audio_at_ms" not in marks:
                            marks.update(first_audio_at_ms=at_ms, **spans)
                            meta["first_audio_kind"] = "answer"
                        if meta.get("note") in ("ses kesildi", "ses üretilemedi"):
                            meta.pop("note", None)
                        if text and item.get("observe_answer"):
                            item["answer_audio_text"] = text
                        marks["answer_audio_at_ms"] = at_ms
                        if item in _awaiting:
                            _awaiting.remove(item)
                            _write_locked(item)
                        else:
                            _refresh_written_locked(item)
                elif "first_audio_at_ms" not in marks:
                    marks.update(first_audio_at_ms=at_ms, **spans)
                    meta["first_audio_kind"] = "status"
                    if item.get("written"):
                        _refresh_written_locked(item)
        elif _status_pending and _t0 is not None and not _meta.get("voice_turn_id") and "first_audio_at_ms" not in _marks:
            # The running turn's own status line ("Bakıyorum."): it belongs to THIS turn, never to an older answer that
            # is still waiting for its sound (2026-12-08: a superseded answer took the next turn's status line, 26 s).
            _status_pending = False
            _drop_superseded_locked()
            _marks["first_audio_at_ms"] = round((_now() - _t0) * 1000)
            _meta["first_audio_kind"] = "status"
            _marks.update(spans)
        elif (item := next((i for i in _awaiting if not i["meta"].get("voice_turn_id")), None)) is not None:
            _awaiting.remove(item)
            at_ms = round((_now() - item["t0"]) * 1000)
            if item.get("status_first"):   # its status line sounded already: this is the answer's own sound
                item["marks"]["answer_audio_at_ms"] = at_ms
            else:
                item["marks"]["first_audio_at_ms"] = at_ms
                item["meta"]["first_audio_kind"] = "answer"
            item["marks"].update(spans)
            _write_locked(item)
        elif _t0 is not None and not _meta.get("voice_turn_id") and "first_audio_at_ms" not in _marks:
            _marks["first_audio_at_ms"] = round((_now() - _t0) * 1000)
            if "first_sentence_at_ms" in _marks:   # (no marker and no sentence yet: not known what it was; left unlabelled)
                _meta["first_audio_kind"] = "answer"
            _marks.update(spans)
        elif (_t0 is not None and not _meta.get("voice_turn_id") and _meta.get("first_audio_kind") == "status"
              and "answer_audio_at_ms" not in _marks
              and "first_sentence_at_ms" in _marks):
            # A work turn's answer sounding while the turn still runs (heard as it is written, core/turn/answer_stream.py),
            # after its status line: the answer's own sound, as for an answer voiced after the turn.
            _marks["answer_audio_at_ms"] = round((_now() - _t0) * 1000)
    _drain(background=async_io)


def streamed_status() -> None:
    """Sentences streamed as a work turn's reply turned out to be a status line (their round went on to call tools; the dialog
    loop closes that stream when the tool starts). Measurement attribution only: the turn's first sound, if it was theirs, is
    a status line's, and the answer's own first sentence is marked when it comes."""
    global _status_pending
    with _LOCK:
        item = _tagged_for(current_voice_turn_id())
        if item is not None and (stream := item.get("stream")) is not None:
            stream["kind"] = "status"
            marks, meta = item["marks"], item["meta"]
            marks.pop("first_sentence_at_ms", None)
            if "audio_at_ms" in stream:
                played = stream["audio_at_ms"]
                if marks.get("answer_audio_at_ms") == played:
                    marks.pop("answer_audio_at_ms")
                    item.pop("answer_audio_text", None)
                if marks.get("first_audio_at_ms") == played:
                    meta["first_audio_kind"] = "status"
                _refresh_written_locked(item)
            return
        if _t0 is None:
            return
        said_at = _marks.pop("first_sentence_at_ms", None)
        if said_at is not None and _marks.get("answer_audio_at_ms", -1) >= said_at:
            _marks.pop("answer_audio_at_ms")   # that "answer" sound was this status line too (several narrated rounds)
        if "first_audio_at_ms" not in _marks:
            _status_pending = True   # its sound has not started yet: the next sound is that line
        elif _meta.get("first_audio_kind") == "answer":
            _meta["first_audio_kind"] = "status"


def status_line() -> None:
    """The dialog loop is about to speak a status line for the running turn: the next audio start is that line. Measurement
    attribution only (which turn the sound belongs to and what it was); nothing is spoken or decided here."""
    global _status_pending
    with _LOCK:
        item = _tagged_for(current_voice_turn_id())
        if item is not None:
            item["status_pending"] = True
        elif _t0 is not None and not _meta.get("voice_turn_id"):
            _status_pending = True


def _drop_superseded_locked() -> None:
    """A newer turn's sound has started, and the speaker plays in order: an older answer that never sounded will not (its
    stream was dropped, e.g. the words went stale while Eray spoke again). Its record is written as it was, with no
    first audio, instead of taking the NEXT sound that plays."""
    for item in [i for i in _awaiting if not i["meta"].get("voice_turn_id")]:
        _awaiting.remove(item)
        _write_locked(item, "cevap sesi gelmedi" if item.get("status_first") else "yerini yeni tur aldı")


def _no_audio(reason: str, turn_id: str | None = None) -> None:
    with _LOCK:
        _expire_awaiting_locked()
        if turn_id is not None:
            item = _tagged_for(turn_id)
            if item is not None and "answer_audio_at_ms" not in item["marks"]:
                item["meta"].setdefault("note", reason)
                if item in _awaiting:
                    _awaiting.remove(item)
                    _write_locked(item)
        elif (item := next((i for i in _awaiting if not i["meta"].get("voice_turn_id")), None)) is not None:
            _awaiting.remove(item)
            _write_locked(item, reason)
        # Süren turun sesi (ilk cümle TTS'e gitmişti) çalmadan kesildi: tur bitince beklemeden yazılır.
        elif (_t0 is not None and not _meta.get("voice_turn_id")
              and "first_audio_at_ms" not in _marks and "first_sentence_at_ms" in _marks):
            _meta.setdefault("note", reason)
    _drain()


def audio_cut(turn_id: str | None = None) -> None:
    """Hoparlör henüz hiç ses çalmamış bir akışı kesti (barge-in / yeni söz): bekleyen cevabın sesi gelmeyecek."""
    _no_audio("ses kesildi", turn_id)


def audio_failed(turn_id: str | None = None) -> None:
    """Akış kesilmeden bitti ama hiç ses üretemedi (TTS sağlayıcıları başarısız): gerçek ses kaybı."""
    _no_audio("ses üretilemedi", turn_id)


def annotate(**kw) -> None:
    """Tur kaydına etiket ekle (ör. prompt_v, model). Açık tur yoksa yok sayılır."""
    with _LOCK:
        item = _tagged_for(current_voice_turn_id())
        if item is not None or _t0 is not None:
            meta = item["meta"] if item else _meta
            meta.update({k: v for k, v in kw.items() if v is not None})


def note_usage(usage) -> None:
    """Token usage of the turn's chat stream (the last chunk's `usage`) onto the record: `tok_in` (whole prompt),
    `tok_cache_read`, `tok_cache_write`, `tok_out`, `tok_think` (thinking tokens inside `tok_out`). Measurement only:
    `llm_first_chunk_at_ms` -> `llm_first_token_at_ms` is the thinking wait; these say how much was thought and how
    much of the prompt came from cache. A restarted stream (rethink) overwrites with the second call's numbers."""
    from core.metrics import cached_input as _cached
    def num(name: str) -> int:
        v = usage.get(name) if isinstance(usage, dict) else getattr(usage, name, 0)
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return 0
    annotate(tok_in=num("prompt_tokens"), tok_cache_read=_cached(usage),
             tok_cache_write=num("cache_write_5m_tokens") + num("cache_write_1h_tokens"),
             tok_out=num("completion_tokens"), tok_think=num("thinking_tokens"))


def record(name: str, ms: float) -> None:
    """`<name>_ms` = açık süre (ms)."""
    with _LOCK:
        item = _tagged_for(current_voice_turn_id())
        marks = item["marks"] if item else _marks
        marks[f"{name}_ms"] = round(ms)


@contextmanager
def span(name: str):
    t = time.perf_counter()
    try:
        yield
    finally:
        record(name, (time.perf_counter() - t) * 1000)


def finish(expect_audio: bool = True, note: str | None = None, **extra) -> None:
    """ask bitti. İlk ses zaten çaldıysa, ses beklenmiyorsa ya da ses kesildiyse hemen yaz; yoksa cevabın ilk
    sesini bekleyenler sırasına koy. `note`: tur notu (ör. "sessiz tur": Lucy bilerek sustu)."""
    try:
        _finish_locked(expect_audio, note, extra)
    finally:
        _drain()


def _finish_locked(expect_audio: bool, note: str | None, extra: dict) -> None:
    with _LOCK:
        tagged = _tagged_for(current_voice_turn_id())
        if tagged is None and _t0 is None:
            return
        if tagged is not None and "answer_done_at_ms" in tagged["marks"]:
            return
        meta, marks = (tagged["meta"], tagged["marks"]) if tagged else (_meta, _marks)
        item = tagged or {"t0": _t0, "turn": _turn, "meta": meta, "marks": marks}
        mark_once("answer_done")
        meta.update({k: v for k, v in extra.items() if v is not None})
        if note:
            meta.setdefault("note", note)
        status_first = meta.get("first_audio_kind") == "status"
        heard = "first_audio_at_ms" in marks and (not status_first or "answer_audio_at_ms" in marks)
        if meta is _meta:
            _clear_active_locked()
        if not expect_audio or meta.get("note") or heard:
            _write_locked(item)
            return
        item.update(at=_now(), status_first=status_first)
        _awaiting.append(item)
        while len(_awaiting) > AWAIT_MAX_TURNS:
            _write_locked(_awaiting.popleft(), "ses gelmedi")


def log_path(day: str | None = None) -> Path:
    return LOGS_DIR / f"latency_{day or datetime.now().strftime('%Y-%m-%d')}.jsonl"


def _expire_awaiting_locked() -> None:
    now = _now()
    while _awaiting and now - _awaiting[0]["at"] > AWAIT_MAX_SEC:
        _write_locked(_awaiting.popleft(), "ses gelmedi")


def _clear_active_locked() -> None:
    global _t0, _status_pending, _marks, _meta
    _status_pending = False
    _marks = {}
    _meta = {}
    _t0 = None


def _flush_locked(reason: str = "") -> None:
    if _t0 is None:
        return
    item = _tagged_for(_meta.get("voice_turn_id")) or {
        "t0": _t0, "turn": _turn, "meta": dict(_meta), "marks": dict(_marks)}
    _clear_active_locked()
    _write_locked(item, reason)


def _write_locked(item: dict, reason: str = "") -> None:
    rec = {"ts": datetime.now().isoformat(timespec="seconds"), "turn": item["turn"], **item["meta"], **item["marks"]}
    from core.data_paths import automated_tag
    if automated_tag():
        rec["auto"] = automated_tag()   # automated run: never counted as Eray's latency
    if reason:
        rec.setdefault("note", reason)
        item["meta"].setdefault("note", reason)
    if "llm_first_done_at_ms" in rec:
        rec["lane"] = "tool"
    elif "llm_first_token_at_ms" in rec:
        rec["lane"] = "chat"
    if not any(k.endswith("_ms") for k in rec):
        return
    if item.get("written"):
        for idx, previous in enumerate(_RECENT):
            if previous["turn"] == item["turn"]:
                _RECENT[idx] = rec
                break
    else:
        _RECENT.append(rec)
    item["written"] = True
    if item.get("persist", True):
        _PENDING.append((rec, log_path()))   # disk + system_log happen in _drain(), outside _LOCK


def _write_out(rec: dict, path: Path) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        _swallowed()
    try:
        from core.system_log import system_log
        system_log("info", "latency", f"[{rec.get('src', '?')}] "
                   + " ".join(f"{k}={v}" for k, v in rec.items() if k.endswith("_ms"))
                   + (f" note={rec['note']}" if rec.get("note") else ""))
    except Exception:
        _swallowed()


def _drain(background: bool = False) -> None:
    """Write the queued records (file + system_log) WITHOUT holding `_LOCK`. Lock order: _IO_LOCK -> _LOCK, never the
    reverse, so file order equals record order and a slow disk blocks only the writer."""
    if not _PENDING:
        return

    def work():
        with _IO_LOCK:
            with _LOCK:
                recs = list(_PENDING)
                _PENDING.clear()
            for rec, path in recs:
                _write_out(rec, path)

    if background:
        threading.Thread(target=work, name="latency-io", daemon=True).start()
    else:
        work()


def flush(**extra) -> None:
    """Geriye uyumluluk: turu hemen yaz."""
    with _LOCK:
        _meta.update({k: v for k, v in extra.items() if v is not None})
        _flush_locked()
    _drain()


KEY_MARKS = ("stt_done_at_ms", "llm_first_token_at_ms", "llm_first_done_at_ms",
             "first_sentence_at_ms", "first_audio_at_ms", "answer_audio_at_ms", "answer_done_at_ms")


def _pct(vals: list[float], p: float) -> int:
    s = sorted(vals)
    return round(s[min(len(s) - 1, int(round(p * (len(s) - 1))))])


def summary(src: str | None = None) -> dict:
    """Son turların p50/p95'i (debugPanel). `src`='voice' yalnız sesli turlar."""
    with _LOCK:
        rows = [r for r in _RECENT if src is None or r.get("src") == src]
    out: dict = {"turns": len(rows)}
    for k in KEY_MARKS:
        vals = [r[k] for r in rows if isinstance(r.get(k), (int, float))]
        if vals:
            out[k.replace("_at_ms", "")] = {"p50": _pct(vals, 0.5), "p95": _pct(vals, 0.95), "n": len(vals)}
    return out


def recent_from_file(n: int = 20, src: str | None = "voice", day: str | None = None, path: Path | None = None) -> list[dict]:
    """The last `n` turns of the day's record file that carry a heard first sound (`first_audio_at_ms`), oldest first. Reads
    the tail of `logs/latency_<day>.jsonl` (it survives a restart, `summary()` does not). Automated runs (`auto`) and
    self-checks are not Eray's latency. `src`: "voice" = spoken turns only, None = all. Read-only, bounded, never raises."""
    p = Path(path) if path is not None else log_path(day)
    try:
        with open(p, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 400_000))
            lines = fh.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out: list[dict] = []
    for ln in reversed(lines):
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if (not isinstance(r, dict) or r.get("auto") or r.get("selfcheck") or (src is not None and r.get("src") != src)
                or not isinstance(r.get("first_audio_at_ms"), (int, float))):
            continue
        out.append(r)
        if len(out) >= max(1, int(n)):
            break
    out.reverse()
    return out


def report(day: str | None = None) -> None:
    path = log_path(day)
    if not path.exists():
        print(f"[latency] log yok: {path}")
        return
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    rows = [r for r in rows if not r.get("selfcheck")]
    if not rows:
        print(f"[latency] {path} boş")
        return
    keys = [k for k in dict.fromkeys(k for r in rows for k in r) if k.endswith("_ms")]
    print(f"\n{path} — {len(rows)} tur\n")
    print(f"  {'':<26}{'medyan':>10}{'p95':>10}{'en kötü':>10}{'n':>6}")
    for k in keys:
        vals = [r[k] for r in rows if isinstance(r.get(k), (int, float))]
        if not vals:
            continue
        print(f"  {k:<26}{statistics.median(vals):>10.0f}{_pct(vals, 0.95):>10}{max(vals):>10}{len(vals):>6}")


def _reset_for_tests() -> None:
    global _t0, _turn, _status_pending
    with _LOCK:
        _t0 = None
        _status_pending = False
        _awaiting.clear()
        _tagged.clear()
        _voice_thread.turn_id = None
        _turn = 0
        _marks.clear()
        _meta.clear()
        _RECENT.clear()
        _PENDING.clear()


if __name__ == "__main__":
    import sys
    report(sys.argv[1] if len(sys.argv) > 1 else None)
