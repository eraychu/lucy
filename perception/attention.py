"""Dikkat — Omni-Watch'ın her adımında ilginçliği ölçer ve merakı besler; Lucy MERAKINDAN bakar (C4, ADR-051).

Akış (her yakalama adımında, ~1 Hz):
  1. 0 token skor (`perception.interest`, nötr argümanlarla) — halkalardan: ekran farkı, ses sürprizi, yenilik, başlık.
  2. Ses sürprizi güçlüyse `AUDIO_SPIKE` olayı.
  3. Akan ilginç şey merakı besler (`feed_curiosity`); eşik/aralık/saatlik sınır yok. `initiative.allows_look` merakı
     yuvarlar; ateşlerse arka planda TEK bakış yapılır (`look_kind`): medya penceresi varsa kırpılmış pencere
     (`screen_vision.look`), yoksa son karelerden 3x2 kolaj + tek VLM çağrısı.
  4. While Lucy watches with Eray (`perception.watch_activity`, the `izle` verb) look receptivity opens wider; a real
     look is that activity's only evidence (`watch_activity.note_look`).
  5. Bakış söz değildir: söz kapısına (`allows_speech`) bağlı değildir, zemini almaz; "sus" gözü kapatmaz. Sonuç her
     zaman Ekran Durumu'na yazılır (Lucy bilir); yalnız ilginçlik >=2 ise yorum dürtüsü beslenir ve `SCENE_OBSERVED`
     yayınlanır (konuşma kararı yine inisiyatif/VoiceGate'te).
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

from typing import Any

import base64
import io
import json
import math
import re
import threading
import time

from perception import interest as _interest

_LOCK = threading.RLock()
_state: dict[str, Any] = {
    "last_score": 0.0, "last_parts": {}, "last_reasons": (), "last_trigger": 0.0,
    "last_spike": 0.0, "busy": False, "last_scene": "", "last_result": "",
    "skipped": "", "triggers": 0, "collages": 0, "last_tick": 0.0,
    "alisma": 0.0, "alisma_t": 0.0, "alisma_pv": None,   # habituation (C4): single writer is this module
}
# 3x2 tiles = 1284x480: long edge >= 1280 for the vision model (audit D3). The ring frames are 512 px, so tiles stay
# near native; the collage is a 20 s motion summary, the readable still is `screen_vision`'s 1280 px look.
COLLAGE_TILE = (428, 240)
COLLAGE_SAME_HAMMING = 4     # engineering: dHash bits that still count as the same scene
COLLAGE_SAME_DIFF = 0.035    # engineering: = omni.change_threshold (below it the screen did not change)


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "omni", msg, echo_console=False)
    except Exception:
        _swallowed()


def _user_chatting() -> bool:
    try:
        from core.mind import initiative

        return (time.time() - float(initiative._S.last_chat or 0.0)) < 90.0
    except Exception:
        return False


def look_kind(snap=None) -> str:
    """Bakışın türü: medya sayfası ve medya penceresi adı varsa `pencere` (kırpılmış tek pencere), yoksa `kolaj`."""
    from perception import screen_state, screen_vision

    snap = snap or screen_state.snapshot()
    if snap.ts and snap.page in screen_vision.MEDIA_PAGES and snap.media_window:
        return "pencere"
    return "kolaj"


def on_tick(now: float, diff: float, title: str) -> _interest.Interest:
    """Omni-Watch tick kancası: skoru ölçer, merakı besler, merak ateşlerse tek bakış başlatır."""
    from perception.audio_ring import RING as AUDIO
    from perception.frame_ring import RING as FRAMES
    from perception import omni_watch

    a = AUDIO.stats(now)
    latest = FRAMES.latest()
    hamming = FRAMES.novelty(latest.dhash, now) if latest is not None else 0
    with omni_watch._LOCK:
        hist = list(omni_watch.TITLE_HISTORY)
    since_title = now - hist[-1][0] if len(hist) >= 2 else 1e9
    # Sohbet / son tetik girdileri nötr: merakın sohbet tepkisi `initiative.look_receptivity` ve dürtü dinamiğindedir
    # (burada zamanlayıcı ya da sayaç yok).
    res = _interest.score(diff=diff, level=a["level_fast"], surprise=a["surprise"], onset=a["onset"],
                          novelty_hamming=hamming, sec_since_title_change=since_title)
    with _LOCK:
        _state.update(last_score=res.score, last_parts=res.parts, last_reasons=res.reasons)
        last, _state["last_tick"] = float(_state["last_tick"]), now
    dt = min(max(0.0, now - last), 5.0) if last else 1.0   # engineering: tick aralığı; uzun boşluk beslemeyi şişirmez

    if res.parts.get("ses", 0.0) >= 0.6 and now - _state["last_spike"] >= 5.0:   # engineering: olay yayın tekrarı
        _state["last_spike"] = now
        try:
            from core import bus

            bus.publish(bus.AUDIO_SPIKE, rms=a["level_fast"], threshold=a["baseline"])
        except (ImportError, AttributeError, TypeError, RuntimeError):
            _swallowed()

    try:
        from core.mind import initiative

        ctx = initiative.sense()
        feed_curiosity(res.score, ctx.activity, dt, ", ".join(res.reasons[:3]))
        with _LOCK:
            if _state["busy"]:
                return res
        ok, _why = initiative.allows_look(ctx, now)
        if not ok:
            return res
        kind = look_kind()
        with _LOCK:
            if _state["busy"]:
                return res
            _state["busy"] = True
            _state["last_trigger"] = now
            _state["triggers"] += 1
    except (ImportError, KeyError, ValueError, TypeError, RuntimeError, AttributeError, OSError):
        _swallowed()
        return res
    _log("info", f"merak bakışı ({kind}) {res.score:.2f}: {', '.join(res.reasons)} | {title[:50]}")
    threading.Thread(target=_consider, args=(now, res, title, kind, diff), name="omni-attention",
                     daemon=True).start()
    return res


# ---------------------------------------------------------------- merak: alışma + besleme


def _merak_params() -> dict:
    from core.mind import urges

    return urges.params()["merak"]


def alisma(now: float | None = None) -> float:
    """Aynı sayfaya alışma 0..1; bakılmadıkça söner (`alisma_tau_sn`)."""
    now = time.time() if now is None else float(now)
    tau = max(1.0, float(_merak_params()["alisma_tau_sn"]))
    with _LOCK:
        h, t, pv = float(_state["alisma"]), float(_state["alisma_t"]), _state["alisma_pv"]
    if h <= 0.0:
        return 0.0
    try:   # a new page is new: habituation belongs to the page it was learned on (no look needed to refresh)
        from perception import screen_state

        snap = screen_state.snapshot()
        if snap.ts and snap.page_version != pv:
            return 0.0
    except (ImportError, AttributeError, TypeError):
        _swallowed()
    return max(0.0, min(1.0, h * math.exp(-max(0.0, now - t) / tau)))


def note_look(ilginc: int | None, page_version: int, now: float | None = None) -> None:
    """Bir bakış yapıldı: yeni sayfada alışma sıfırlanır, sonra doygunluğa `alisma_artis · (1 − ilginc/3)` kadar
    yaklaşır (ilginç şeye daha az alışılır; `ilginc` None → nötr 1)."""
    now = time.time() if now is None else float(now)
    lvl = 1.0 if ilginc is None else max(0.0, min(3.0, float(ilginc)))
    step = float(_merak_params()["alisma_artis"]) * (1.0 - lvl / 3.0)
    cur = alisma(now)
    with _LOCK:
        if _state["alisma_pv"] != page_version:
            cur = 0.0
            _state["alisma_pv"] = page_version
        _state["alisma"] = cur + step * (1.0 - cur)
        _state["alisma_t"] = now


def ilgi(activity: str) -> float:
    """Lucy's interest in what is on screen: `ilgi_varsayilan`; 0 in a call. (The old per-activity liking from the
    hobby catalogue is gone with the catalogue; what she cares about is her mind's, ADR-065.)"""
    if activity == "görüşme":
        return 0.0
    return float(_merak_params()["ilgi_varsayilan"])


def feed_curiosity(score: float, activity: str, dt: float, reason: str = "") -> float:
    """Akan ilginç şey merakı besler: `merak_akis · skor² · ilgi · (1 − alışma) · dt` (karesel: güçlü an baskın).
    Beslenen miktar döner."""
    from core.mind import initiative

    s = max(0.0, min(1.0, float(score)))
    scale = s * s * ilgi(activity) * (1.0 - alisma()) * max(0.0, float(dt))
    return initiative.feed_event("merak", "merak_akis", scale=scale, reason=reason or "merak_akis")


# ---------------------------------------------------------------- kolaj + VLM
def pick_keyframes(frames: list, n: int = 6) -> list:
    """Kronolojik sırada n kare: her zaman sonuncu + en büyük farklılar, zamana yayılmış."""
    if len(frames) <= n:
        return list(frames)
    last = frames[-1]
    rest = sorted(frames[:-1], key=lambda f: f.diff, reverse=True)
    chosen = [last]
    min_gap = max(1.0, (frames[-1].ts - frames[0].ts) / (n * 2))
    for f in rest:
        if len(chosen) >= n:
            break
        if all(abs(f.ts - c.ts) >= min_gap for c in chosen):
            chosen.append(f)
    for f in reversed(frames):  # yetmezse en yenilerden tamamla
        if len(chosen) >= n:
            break
        if f not in chosen:
            chosen.append(f)
    return sorted(chosen, key=lambda f: f.ts)


def build_collage(frames: list) -> bytes:
    """3x2 kolaj JPEG (soldan sağa, üstten alta = zaman sırası)."""
    from PIL import Image

    tw, th = COLLAGE_TILE
    canvas = Image.new("RGB", (tw * 3, th * 2), (0, 0, 0))
    for i, f in enumerate(frames[:6]):
        img = Image.open(io.BytesIO(f.jpeg)).convert("RGB").resize((tw, th), Image.Resampling.BILINEAR)
        canvas.paste(img, ((i % 3) * tw, (i // 3) * th))
    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=70)
    return buf.getvalue()


COLLAGE_PROMPT = (
    "Bu 6 kare kullanıcının ekranının son ~20 saniyesi, zaman sırasıyla (soldan sağa, üstten alta). "
    'YALNIZ tek satır JSON yaz: {"ne": "<Türkçe, en fazla 20 kelime: ne oluyor ve havası ne; açık saçık, komik ya da '
    'gergin bir şeyse bunu yumuşatmadan söyle>", "ilginc": <0-3>}. '
    "0 = sıradan (kaydırma, yazı yazma, menü), 1 = hafif, 2 = dikkat çekici (komik, şaşırtıcı, "
    "önemli bir an, hata ekranı, maç anı), 3 = çok çarpıcı."
)


def parse_vlm(text: str) -> tuple[str, int]:
    t = str(text or "").strip()
    m = re.search(r"\{.*\}", t, re.S)
    if m:
        try:
            d = json.loads(m.group(0))
            return str(d.get("ne") or "").strip()[:200], int(d.get("ilginc") or 0)
        except Exception:
            _swallowed()
    n = re.search(r'"?ilginc"?\s*[:=]\s*(\d)', t)
    desc = re.sub(r"[{}\"]|ilginc\s*[:=]\s*\d|ne\s*:", " ", t)
    return " ".join(desc.split())[:200], int(n.group(1)) if n else 0


def _count(unit: str) -> None:
    try:
        from core import metrics

        metrics.count(unit, 1)
    except (ImportError, AttributeError, TypeError, OSError):
        _swallowed()


def _consider(now: float, res, title: str, kind: str = "kolaj", diff: float = 0.0) -> None:
    """Tek bakış (bakış söz değildir: söz kapısı/zemin yok). Sonuç `initiative.note_looked` ile merakı harcar."""
    from core.mind import initiative

    outcome = "skipped"
    try:
        try:
            if kind == "pencere":
                outcome = _look_window(res, title, diff)
            else:
                outcome = _look_collage(initiative, now, res, title)
        except RuntimeError as exc:   # llm_gateway.RunawayLoop (kaçak döngü sigortası) dahil: sızmaz, bakış başarısız
            _state["skipped"] = f"görme hatası: {type(exc).__name__}"
            _log("info", f"bakış başarısız — {type(exc).__name__}: {exc}")
            outcome = "failed"
        except (ImportError, OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            _log("warning", f"dikkat hatası: {type(exc).__name__}: {exc}")
            outcome = "failed"
        try:
            initiative.note_looked(outcome)
        except (ImportError, ValueError, KeyError, TypeError, OSError):
            _swallowed()
        try:
            from perception import watch_activity

            watch_activity.note_look(outcome)   # only a real look is evidence of watching (C4 `izle`)
        except (ImportError, ValueError, TypeError, OSError):
            _swallowed()
    finally:
        with _LOCK:
            _state["busy"] = False


def _look_window(res=None, title: str = "", diff: float = 0.0) -> str:
    """Medya penceresinin kırpılmış tek bakışı (`screen_vision.look`). The moment that drew the look (`res`, the
    0-token interest) travels with the result: it feeds the comment urge in proportion to its strength
    (`note_interest`) and is the event's interest, so watching together can turn into comments (K4)."""
    from perception import screen_state, screen_vision

    snap = screen_state.snapshot()
    pv = snap.page_version
    if screen_vision.look("merak"):
        note_look(None, pv)
        _count("merak_bakis")
        s = screen_state.snapshot()
        desc = s.gorsel.metin if s.gorsel else ""
        an = max(0.0, min(1.0, float(getattr(res, "score", 0.0) or 0.0)))
        with _LOCK:
            prev = _state["last_scene"]
            if desc:   # same "level: text" shape as the collage path (initiative.prompt_line shows level >= 2)
                _state["last_result"] = f"{int(round(an * 3))}: {desc[:200]}"
        if not desc or desc == prev:
            _count("merak_bakis_bosa")
            return "looked"
        with _LOCK:
            _state["last_scene"] = desc
        parts = getattr(res, "parts", None) or {}
        spike = float(parts.get("ses", 0.0) or 0.0) >= 0.6
        reasons = tuple(getattr(res, "reasons", ()) or ())
        from core.mind import initiative

        if an > 0.0:
            initiative.note_interest(an, reasons)
        # engineering: STT costs a call; transcribe only for a moment strong enough to be commented (vision scale
        # ilginc >= 2 on the collage path ~ 2/3 here) or an audio burst.
        heard = _transcribe_recent(15.0) if (spike or an >= 2.0 / 3.0) else ""
        from core import bus

        # `media` is the raw media window title: watch_react `_media_konu` keeps only a verified service media
        # title (Y1 D15); `page_title` has the service suffix stripped already and would always read as "no media".
        bus.publish(bus.SCENE_OBSERVED, scene=desc, prev=prev, diff=max(0.0, float(diff or 0.0)),
                    media=(snap.media_window or title or "")[:120], heard=heard, spike=spike, self_window=False,
                    interest=an if res is not None else None, screen_version=pv)
        return "looked"
    if screen_vision.status().get("called"):
        _state["skipped"] = "pencere bakışı başarısız"
        _count("merak_bakis_bosa")
        return "failed"
    _state["skipped"] = "medya penceresi bulunamadı"
    return "skipped"


def _look_collage(initiative, now: float, res, title: str) -> str:
    """Son karelerden 3x2 kolaj + tek VLM çağrısı."""
    from perception import screen_state
    from perception.frame_ring import RING as FRAMES

    # Bakılan anın ekranı (tazelik bekçisi, ADR-043 A4) kareler seçilmeden ÖNCE alınır ve kareler yalnız bu
    # sayfanın kareleridir; video 2. monitördeyse kolaj videonun sahnesi değildir (damga ana monitör / odak).
    stamp, on_page, frames_from = screen_state.frame_stamp(screen_state.snapshot())
    pv = screen_state.snapshot().page_version
    frames = pick_keyframes(FRAMES.since(max(now - 20.0, float(frames_from or 0.0))))   # engineering: kolaj penceresi
    if len(frames) < 2:
        _state["skipped"] = "yeterli kare yok"
        return "skipped"
    from perception.frame_ring import hamming

    with _LOCK:
        same = (_state.get("col_stamp") == stamp and _state.get("col_dhash") is not None
                and hamming(frames[-1].dhash, _state["col_dhash"]) <= COLLAGE_SAME_HAMMING
                and max(f.diff for f in frames) < COLLAGE_SAME_DIFF and bool(_state["last_scene"]))
    if same:   # nothing changed since the last collage look: its description still stands (no model call)
        _count("merak_bakis_bosa")
        return "looked"
    with _LOCK:
        _state.update(col_stamp=stamp, col_dhash=frames[-1].dhash)
    jpeg = build_collage(frames)
    with _LOCK:
        _state["collages"] += 1
    _count("omni_kolaj")
    from tools import vision

    raw = vision.analyze_frame_fast(base64.b64encode(jpeg).decode("ascii"), COLLAGE_PROMPT, max_tokens=90)
    desc, level = parse_vlm(raw)
    if not desc:
        _state["col_dhash"] = None   # a failed look must not be reused as "same scene"
        _state["skipped"] = "VLM boş döndü"
        _count("merak_bakis_bosa")
        return "failed"
    _state["last_result"] = f"{level}: {desc}"
    _log("info", f"kolaj → ilginçlik {level}: {desc}")
    if screen_state.stale(stamp):
        _state["skipped"] = "bayat: bakarken ekran değişti"
        _count("merak_bakis_bosa")
        return "failed"
    if on_page:
        screen_state.set_visual(desc, stamp)   # sıradan sonuç da bilinir (Lucy ne olduğunu bilir)
    note_look(level, pv)
    _count("merak_bakis")
    prev = _state["last_scene"]
    if desc == prev:
        _count("merak_bakis_bosa")
        return "looked"
    _state["last_scene"] = desc
    if level < 2:
        _state["skipped"] = f"VLM sıradan dedi ({level})"
        return "looked"
    initiative.note_interest(level / 3.0, res.reasons)
    heard = _transcribe_recent(15.0)   # engineering: son 15 sn ses
    from core import bus

    bus.publish(bus.SCENE_OBSERVED, scene=desc, prev=prev, diff=max(f.diff for f in frames),
                media=title[:120], heard=heard, spike=res.parts.get("ses", 0.0) >= 0.6,
                self_window=False, interest=level / 3.0, screen_version=stamp)
    return "looked"


def _transcribe_recent(seconds: float) -> str:
    try:
        from perception.audio_ring import RING as AUDIO
        from tools.video_audio import transcribe

        audio = AUDIO.last(seconds)
        if len(audio) < AUDIO.rate * 1.5:
            return ""
        try:
            from core import metrics

            metrics.count("stt_saniye", round(len(audio) / AUDIO.rate))
        except Exception:
            _swallowed()
        return (transcribe(audio) or "").strip()[:300]
    except Exception:
        return ""


def status() -> dict:
    with _LOCK:
        return {"score": _state["last_score"], "parts": dict(_state["last_parts"]),
                "reasons": list(_state["last_reasons"]), "triggers": _state["triggers"],
                "collages": _state["collages"],
                "last_result": _state["last_result"], "skipped": _state["skipped"]}
