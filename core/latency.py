"""Tur başına uçtan uca gecikme ölçümü: "Eray sustu → Lucy sesi duyuldu" ne kadar sürdü?

Saat, kullanıcının KONUŞMASI BİTTİĞİ an başlar (dinleyici, son ses karesinin zamanıyla);
sesli olmayan turlarda (telefon/yazı) `brain.ask` başlatır. İşaretler tur başından ms:

    stt_done_at_ms        konuşma sonu → yazıya döküldü (sessizlik bekleme süresi dahil değil)
    llm_first_token_at_ms ilk LLM parçası (sohbet şeridi, akış)
    llm_first_done_at_ms  ilk LLM yanıtı (araç şeridi, akışsız)
    first_sentence_at_ms  ilk cümle TTS'e verildi
    first_audio_at_ms     ilk ses çalmaya başladı   ← kullanıcının hissettiği gecikme
    answer_done_at_ms     ask() döndü

Tur kaydı ask bitince ve ilk ses geldiğinde yazılır (hangisi sonra olursa). Cevap sesi bekleyen
turlar sırayla (FIFO) bekler: hoparlör her akışın İLK sesini bir kez bildirir (`audio_started`) ve
ses en eski bekleyen tura yazılır — ses yeni tur başladıktan sonra çalsa da kendi turunun kaydına
gider (stab1 2026-11-23: eskiden yeni tur başı bekleyeni "ses gelmedi" diye kapatıyor, geç gelen
sesi de yeni tura yazıyordu). Sessiz kalınan tur (Lucy'ye söylenmedi, sessizlik ricası, geri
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
import os
import statistics
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
# Diğer günlüklerle aynı kural: testler JARVIS_LOG_DIR ile ayrı dizine yazar (üretim ölçümü kirlenmesin).
LOGS_DIR = Path(os.environ.get("JARVIS_LOG_DIR") or (BASE_DIR / "logs"))

STALE_SEC = 20.0  # sesli tur saati bu kadar eskiyse (ör. uyandırma sözcüğü yoktu) yeni tur say
# Mühendislik sınırları (davranış değil): bekleyen cevap sesi en fazla bu kadar bekler / bu kadar tur birikir;
# aşan "ses gelmedi" notuyla yazılır (gerçekten kaybolmuş cevap). En uzun araç cevabı ~40 sn sürdü (E2/E3).
AWAIT_MAX_SEC = 120.0
AWAIT_MAX_TURNS = 4

_LOCK = threading.RLock()
_t0: float | None = None
_marks: dict = {}
_meta: dict = {}
_awaiting: deque = deque()   # ask bitti, cevabın ilk sesi bekleniyor (en eski önde): {t0, turn, meta, marks, at}
_turn = 0
_RECENT: deque = deque(maxlen=100)
# perf slice (Track C): records are built under _LOCK but written to disk / system_log AFTER it is released, so the
# audio thread (audio_started) and the brain thread (mark_once) never wait on file I/O. _IO_LOCK keeps file order.
_PENDING: list = []
_IO_LOCK = threading.Lock()


def _now() -> float:
    return time.monotonic()


def turn_start(at: float | None = None, src: str = "ask") -> None:
    """Yeni tur. `at` = time.monotonic() cinsinden gerçek başlangıç (konuşmanın bittiği an).

    Önceki cevabın sesi henüz çalmadıysa kayıt KAPATILMAZ: o ses yeni tur sürerken de çalabilir (araç turunun
    cevabı, Eray'ın araya girdiği söz sırada beklerken) ve kendi turuna yazılır."""
    global _t0, _turn
    with _LOCK:
        _expire_awaiting_locked()
        # ask'a hiç ulaşmayan sesli tur (uyandırma sözcüğü yok, boş STT) kaydedilmez.
        _t0 = float(at) if at is not None else _now()
        _marks.clear()
        _meta.clear()
        _meta["src"] = src
        _turn += 1
    _drain()


def ensure_turn() -> None:
    """ask başında: taze bir (sesli) tur saati varsa koru, yoksa şimdi başlat."""
    with _LOCK:
        fresh = (_t0 is not None and not _marks.get("answer_done_at_ms")
                 and _now() - _t0 < STALE_SEC)
    if not fresh:
        turn_start(src="ask")


def active() -> bool:
    return _t0 is not None


def mark_once(name: str) -> None:
    """`<name>_at_ms` = tur başından bu yana ms. Tekrar çağrılar yok sayılır. "first_audio" → `audio_started`."""
    if name == "first_audio":
        audio_started()
        return
    with _LOCK:
        if _t0 is None:
            return
        key = f"{name}_at_ms"
        if key in _marks:
            return
        _marks[key] = round((_now() - _t0) * 1000)


def audio_started(async_io: bool = False, **spans_ms) -> None:
    """Hoparlör bir akışın İLK sesini çalmaya başladı (akış başına bir kez). Ses en eski bekleyen cevaba aittir
    (cevaplar sırayla seslenir); bekleyen yoksa süren turun ilk sesidir. `spans_ms` (ör. tts_synth=, play_prep=):
    ilk ses zincirinin açık süreleri, `<ad>_ms` olarak o turun kaydına yazılır. `async_io`: dosya yazımı ses
    kanalını bekletmesin diye arka plan iş parçacığında yapılır (hoparlör iş parçacığı)."""
    with _LOCK:
        _expire_awaiting_locked()
        if _awaiting:
            item = _awaiting.popleft()
            item["marks"]["first_audio_at_ms"] = round((_now() - item["t0"]) * 1000)
            item["marks"].update({f"{k}_ms": round(v) for k, v in spans_ms.items() if v is not None})
            _write_locked(item)
        elif _t0 is not None and "first_audio_at_ms" not in _marks:
            _marks["first_audio_at_ms"] = round((_now() - _t0) * 1000)
            _marks.update({f"{k}_ms": round(v) for k, v in spans_ms.items() if v is not None})
    _drain(background=async_io)


def _no_audio(reason: str) -> None:
    with _LOCK:
        _expire_awaiting_locked()
        if _awaiting:
            _write_locked(_awaiting.popleft(), reason)
        # Süren turun sesi (ilk cümle TTS'e gitmişti) çalmadan kesildi: tur bitince beklemeden yazılır.
        elif _t0 is not None and "first_audio_at_ms" not in _marks and "first_sentence_at_ms" in _marks:
            _meta.setdefault("note", reason)
    _drain()


def audio_cut() -> None:
    """Hoparlör henüz hiç ses çalmamış bir akışı kesti (barge-in / yeni söz): bekleyen cevabın sesi gelmeyecek."""
    _no_audio("ses kesildi")


def audio_failed() -> None:
    """Akış kesilmeden bitti ama hiç ses üretemedi (TTS sağlayıcıları başarısız): gerçek ses kaybı."""
    _no_audio("ses üretilemedi")


def annotate(**kw) -> None:
    """Tur kaydına etiket ekle (ör. prompt_v, model). Açık tur yoksa yok sayılır."""
    with _LOCK:
        if _t0 is not None:
            _meta.update({k: v for k, v in kw.items() if v is not None})


def record(name: str, ms: float) -> None:
    """`<name>_ms` = açık süre (ms)."""
    with _LOCK:
        _marks[f"{name}_ms"] = round(ms)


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
        if _t0 is None:
            return
        mark_once("answer_done")
        _meta.update({k: v for k, v in extra.items() if v is not None})
        if note:
            _meta.setdefault("note", note)
        if not expect_audio or "first_audio_at_ms" in _marks or _meta.get("note"):
            _flush_locked()
            return
        _awaiting.append({"t0": _t0, "turn": _turn, "meta": dict(_meta), "marks": dict(_marks), "at": _now()})
        _clear_active_locked()
        while len(_awaiting) > AWAIT_MAX_TURNS:
            _write_locked(_awaiting.popleft(), "ses gelmedi")


def log_path(day: str | None = None) -> Path:
    return LOGS_DIR / f"latency_{day or datetime.now().strftime('%Y-%m-%d')}.jsonl"


def _expire_awaiting_locked() -> None:
    now = _now()
    while _awaiting and now - _awaiting[0]["at"] > AWAIT_MAX_SEC:
        _write_locked(_awaiting.popleft(), "ses gelmedi")


def _clear_active_locked() -> None:
    global _t0
    _marks.clear()
    _meta.clear()
    _t0 = None


def _flush_locked(reason: str = "") -> None:
    if _t0 is None:
        return
    item = {"t0": _t0, "turn": _turn, "meta": dict(_meta), "marks": dict(_marks)}
    _clear_active_locked()
    _write_locked(item, reason)


def _write_locked(item: dict, reason: str = "") -> None:
    rec = {"ts": datetime.now().isoformat(timespec="seconds"), "turn": item["turn"], **item["meta"], **item["marks"]}
    from core.data_paths import automated_tag
    if automated_tag():
        rec["auto"] = automated_tag()   # automated run: never counted as Eray's latency
    if reason:
        rec.setdefault("note", reason)
    if "llm_first_done_at_ms" in rec:
        rec["lane"] = "tool"
    elif "llm_first_token_at_ms" in rec:
        rec["lane"] = "chat"
    if not any(k.endswith("_ms") for k in rec):
        return
    _RECENT.append(rec)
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
             "first_sentence_at_ms", "first_audio_at_ms", "answer_done_at_ms")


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
    global _t0, _turn
    with _LOCK:
        _t0 = None
        _awaiting.clear()
        _turn = 0
        _marks.clear()
        _meta.clear()
        _RECENT.clear()
        _PENDING.clear()


if __name__ == "__main__":
    import sys
    report(sys.argv[1] if len(sys.argv) > 1 else None)
