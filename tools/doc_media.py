"""Media hands: audio/video transcription, saving screenshots, QR codes — Lucy's own tools (2026-12-05 capability night).

Companion of `tools/doc_hands.py` (documents). Same stance: reversible, verified, honest, third-party content marked.

- `transcribe_media`: an audio or video file -> text with timestamps, with the LOCAL Whisper model (free, no network,
  no API). Decoding is PyAV's (bundled FFmpeg: wav, mp3, flac, ogg, m4a/aac, mp4, mkv, webm ... no ffmpeg on PATH
  needed), streamed in bounded chunks (a few minutes each, cut at the quietest moment so a word is not split); the
  turn's cancel event is checked between chunks and between segments. The model is the one the rest of Lucy already
  configures (`small`, cpu, int8: `voice/listener.py` and `tools/video_audio.py`); when `tools.video_audio` has already
  loaded its shared instance it is reused, and a model this tool loads is handed to it, so one process holds one copy.
  The model is only ever read from disk (`local_files_only`): this tool never downloads.
  The transcript is third-party content. Read mode (no `save_to`) is an `okuma` call: the text comes back as bounded
  pages (`start` pages on; the full text is kept in Lucy's own `data/transcripts` folder, so asking for the next page
  never transcribes again) and the dispatcher wraps it as external data. With `save_to` the call is a `yerel_yazma`:
  the full text goes to Eray's file and the answer carries only facts (no transcript text, because a write result is
  not wrapped).
- `save_screenshot`: a monitor / all monitors / a window -> a PNG at the path Eray names, verified by reading it back.
  Lucy's own windows are kept out of the picture exactly like her own sight does (`body/pet_windows.py` registry:
  windows excluded at OS level by `WDA_EXCLUDEFROMCAPTURE` are simply not there; any other registered window is
  painted black).
- `make_qr`: text/URL -> QR PNG with the installed `qrcode`.

Writes never overwrite silently: the same helper chain as the document hands (`file_hands._make_room`, Recycle Bin on
`replace`).
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
import threading
import time
from pathlib import Path

from tools import doc_hands as D

# Engineering bounds (never behaviour).
_SR = 16000                       # Whisper's sample rate
_CHUNK_SEC = 300                  # one transcription call covers about this much audio
_SEARCH_SEC = 12                  # the cut is made at the quietest 100 ms inside this window after _CHUNK_SEC
_BLOCK = _SR * 20
# The model Lucy already uses for speech (voice/listener.py `JarvisListener`, tools/video_audio.py).
_MODEL_SIZE, _DEVICE, _COMPUTE = "small", "cpu", "int8"

_MODEL_LOCK = threading.Lock()
_MODEL = None


# ---------------------------------------------------------------- model
def _shared():
    va = sys.modules.get("tools.video_audio")
    return getattr(va, "_local_model", None) if va is not None else None


def _publish(model) -> None:
    va = sys.modules.get("tools.video_audio")
    if va is not None and getattr(va, "_local_model", None) is None:
        va._local_model = model


def _load_model():
    """(model, seconds spent loading it, where it came from). Raises RuntimeError with a plain reason."""
    global _MODEL
    with _MODEL_LOCK:
        m = _shared() or _MODEL
        if m is not None:
            _publish(m)
            return m, 0.0, "hazır (ortak örnek)"
        t0 = time.monotonic()
        try:
            from faster_whisper import WhisperModel

            m = WhisperModel(_MODEL_SIZE, device=_DEVICE, compute_type=_COMPUTE, local_files_only=True)
        except ImportError as exc:
            raise RuntimeError("faster-whisper kurulu değil") from exc
        except Exception as exc:  # noqa: BLE001 — a missing model file ends as a plain fact, never a download
            raise RuntimeError(f"yerel '{_MODEL_SIZE}' Whisper modeli diskten yüklenemedi ({type(exc).__name__}); "
                               "ağdan indirme yapılmaz") from exc
        _MODEL = m
        _publish(m)
        return m, time.monotonic() - t0, "diskten yüklendi"


# ---------------------------------------------------------------- decoding
class NoAudio(RuntimeError):
    pass


def _decode_blocks(path: Path):
    """Yield (float32 mono 16 kHz arrays of ~`_BLOCK` samples); first yielded value is the duration in seconds (or
    None). PyAV decodes; a corrupt frame is skipped like faster-whisper's own decoder does."""
    import av
    import numpy as np

    resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=_SR)
    # NB: faster-whisper's own `decode_audio` passes `metadata_errors=` to `av.open`, which the installed PyAV (19.x) no
    # longer accepts (a TypeError, 2026-12-05) — so this tool decodes itself and hands the model arrays, never paths.
    with av.open(str(path), mode="r") as c:
        if not c.streams.audio:
            raise NoAudio("bu dosyada ses akışı yok")
        yield (c.duration / 1_000_000.0) if c.duration else None

        def frames():
            it = c.decode(audio=0)
            while True:
                try:
                    yield next(it)
                except StopIteration:
                    return
                except av.error.InvalidDataError:
                    continue

        pend: list = []
        n = 0
        for fr in frames():
            fr.pts = None
            for rf in resampler.resample(fr):
                a = rf.to_ndarray().reshape(-1)
                pend.append(a)
                n += len(a)
                if n >= _BLOCK:
                    yield np.concatenate(pend).astype(np.float32) / 32768.0
                    pend, n = [], 0
        for rf in resampler.resample(None):
            a = rf.to_ndarray().reshape(-1)
            pend.append(a)
            n += len(a)
        if n:
            yield np.concatenate(pend).astype(np.float32) / 32768.0


def _quiet_cut(buf, lo: int, hi: int) -> int:
    """Sample index in [lo, hi) at the quietest 100 ms frame (a chunk boundary inside a pause, not inside a word)."""
    import numpy as np

    fr = _SR // 10
    seg = buf[lo:hi]
    k = len(seg) // fr
    if k < 1:
        return lo
    rms = np.sqrt(np.mean(seg[:k * fr].reshape(k, fr) ** 2, axis=1))
    return lo + int(np.argmin(rms)) * fr + fr // 2


def _chunks(blocks):
    """(offset in samples, audio) chunks of about `_CHUNK_SEC`, cut at pauses."""
    import numpy as np

    buf = np.zeros(0, dtype=np.float32)
    off = 0
    lo, hi = _CHUNK_SEC * _SR, (_CHUNK_SEC + _SEARCH_SEC) * _SR
    for blk in blocks:
        buf = np.concatenate([buf, blk]) if len(buf) else blk
        while len(buf) >= hi:
            cut = _quiet_cut(buf, lo, hi)
            yield off, buf[:cut]
            buf = buf[cut:]
            off += cut
    if len(buf):
        yield off, buf


def _ts(sec: float) -> str:
    sec = max(0.0, float(sec))
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}"


# ---------------------------------------------------------------- transcription
def _cache_file(p: Path, language, partial: bool = False) -> Path:
    from core.data_paths import data_dir

    st = p.stat()
    key = hashlib.sha1(f"{os.path.normcase(str(p))}|{st.st_size}|{st.st_mtime_ns}|{language or 'auto'}".encode("utf-8"))
    stem = re.sub(r"[^\w\-]+", "_", p.stem)[:40] or "kayit"
    return data_dir("JARVIS_TRANSCRIPT_DIR", "transcripts") / f"{stem}-{key.hexdigest()[:12]}{'.partial' if partial else ''}.txt"


def _transcribe(p: Path, language, cancel_event):
    """Run the model over the file in chunks. Returns dict(lines, facts, cancelled)."""
    model, load_s, origin = _load_model()
    t0 = time.monotonic()
    gen = _decode_blocks(p)
    total = next(gen)                                   # duration (None when the container does not say)
    lines: list[str] = []
    done_sec = 0.0
    n_chunks = 0
    dropped = 0
    cancelled = False
    lang = language
    seen_lang = None
    lang_prob = None
    lang_note = "belirtildi" if language else "otomatik"
    for off, audio in _chunks(gen):
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break
        base = off / _SR
        segs, info = model.transcribe(audio, language=lang, vad_filter=True, condition_on_previous_text=False,
                                      beam_size=1)
        det = (getattr(info, "language", None), getattr(info, "language_probability", None))
        before = len(lines)
        for s in segs:
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                break
            text = str(s.text).strip()
            if not text:
                continue
            if float(getattr(s, "no_speech_prob", 0.0)) > 0.6 and float(getattr(s, "avg_logprob", 0.0)) < -1.0:
                dropped += 1                            # not speech (the same rule the Groq path of video_audio uses)
                continue
            lines.append(f"[{_ts(base + float(s.start))} - {_ts(base + float(s.end))}] {text}")
        if lang is None:
            # The first chunk that carries speech decides the language and later chunks keep it (a chunk of silence or
            # music says nothing about the language, so it does not decide).
            lang_prob = det[1]
            if len(lines) > before:
                lang = det[0]
            elif det[0]:
                seen_lang = det[0]
        n_chunks += 1
        done_sec = base + len(audio) / _SR
        if cancelled:
            break
    took = time.monotonic() - t0
    facts = {"total": total, "done": done_sec, "chunks": n_chunks, "took": took, "dropped": dropped, "lang": lang or seen_lang,
             "lang_prob": lang_prob, "lang_note": lang_note, "load": load_s, "origin": origin}
    return {"lines": lines, "facts": facts, "cancelled": cancelled}


def _facts_line(f: dict, cancelled: bool, from_cache: bool = False) -> str:
    bits = []
    if f.get("total"):
        bits.append(f"kayıt süresi {_ts(f['total'])}")
    bits.append(f"çözümlenen {_ts(f['done'])}" + (f"/{_ts(f['total'])}" if f.get("total") else ""))
    bits.append(f"{f['chunks']} parça, {f['took']:.1f} sn sürdü"
                + (f" (gerçek zamanın {f['took'] / f['done']:.2f} katı)" if f["done"] > 0 else ""))
    if f.get("load"):
        bits.append(f"model {f['load']:.1f} sn'de yüklendi ({_MODEL_SIZE}, {_DEVICE}, {_COMPUTE})")
    if f.get("dropped"):
        bits.append(f"{f['dropped']} gürültü/konuşma olmayan parça atıldı")
    if f.get("lang"):
        p = f.get("lang_prob")
        bits.append(f"dil: {f['lang']}" + (f" (olasılık {p:.2f}, {f['lang_note']})" if p is not None else f" ({f['lang_note']})"))
    if cancelled:
        bits.append("İŞ KESİLDİ: kalan kısım çözümlenmedi")
    return " | ".join(bits)


def _save_target(raw: str, src: Path):
    """(Path, None) or (None, refusal): a .txt beside nothing in particular — exactly where Eray said."""
    local = D._local()
    try:
        t = local._resolve_path(raw)
    except (OSError, ValueError) as exc:
        return None, f"yol çözülemedi: {exc}"
    if t.is_dir() or raw.rstrip(" ").endswith(("/", "\\")):
        t = t / (src.stem + ".txt")
    if t.suffix.lower() != ".txt":
        return None, f"uzantı .txt olmalı (verilen: {t.suffix or 'yok'})"
    why = D._fh()._guard(None, t, read_only_src=True)
    return (None, why) if why else (t, None)


def transcribe_media(args: dict, cancel_event=None):
    args = args if isinstance(args, dict) else {}
    p, why = D._read_path(str(args.get("path") or ""))
    if p is None:
        return f"HATA: {why}" if why == "path verilmedi" else D._guided("YAZIYA DÖKÜLEMEDİ: ", why)
    language = str(args.get("language") or "").strip().lower() or None
    save_to = str(args.get("save_to") or "").strip()
    replace = args.get("replace") is True
    target = None
    if save_to:
        target, why2 = _save_target(save_to, p)
        if target is None:
            return f"HATA: save_to: {why2}"
        if os.path.lexists(target) and not replace:
            return f"YAZILMADI: {D._fh()._make_room(target, False)}"
    try:
        cache = _cache_file(p, language)
        from_cache = cache.is_file()
        if from_cache:
            raw_lines = cache.read_text(encoding="utf-8").splitlines()
            res = {"lines": [ln for ln in raw_lines if ln and not ln.startswith("#")], "facts": None, "cancelled": False,
                   "header": (raw_lines[0].split(" | ", 2)[-1] if raw_lines and raw_lines[0].startswith("#") else "")}
        else:
            res = _transcribe(p, language, cancel_event)
            header = [f"# Lucy transkript | kaynak: {p.name} | {_facts_line(res['facts'], res['cancelled'])}"]
            body = "\n".join(header + res["lines"]) + "\n"
            out = _cache_file(p, language, partial=res["cancelled"])
            from core.data_paths import atomic_write_text

            atomic_write_text(out, body)
            cache = out
    except NoAudio as exc:
        return D._guided("YAZIYA DÖKÜLEMEDİ: ", f"{p} — {exc}")
    except RuntimeError as exc:
        return D._guided("YAZIYA DÖKÜLEMEDİ: ", str(exc))
    except Exception as exc:  # noqa: BLE001 — undecodable / corrupt media ends as a plain fact
        return D._guided("YAZIYA DÖKÜLEMEDİ (dosya ses/video olarak açılamadı ya da bozuk): ",
                         f"{p} — {type(exc).__name__}: {str(exc)[:160]}")
    facts = ("önceki çözümlemeden alındı (dosya değişmedi; yeniden çözümlenmedi) — " + res.get("header", "")
             if from_cache else _facts_line(res["facts"], res["cancelled"], False))
    lines = res["lines"]
    if target is not None:
        return _save_transcript(cache, target, replace, facts, len(lines), res["cancelled"])
    items: list[str] = []
    for ln in lines:
        items += D._split_long(ln)
    shown, nxt, rem, first, total = D._page(items, D._int(args.get("start")), D._int(args.get("limit")))
    meta = f"{p} | {facts} | {len(lines)} satır, satır {first}-{first + len(shown) - 1} / {total}"
    if not lines:
        meta = f"{p} | {facts} | konuşma bulunamadı (sessiz ya da müzik/efekt)"
    meta += f"\ntam metin dosyası: {cache}"
    return D._paged_result("SES/VİDEO YAZIYA DÖKÜLDÜ: ", meta, shown, nxt, rem, "satır")


def _save_transcript(cache: Path, target: Path, replace: bool, facts: str, n_lines: int, cancelled: bool) -> str:
    if cancelled:
        return (f"YAZILMADI: iş kesildi, eksik metin '{target}' dosyasına yazılmadı. Kısmi metin Lucy'nin kendi "
                f"klasöründe: {cache}. {facts}")
    text = cache.read_text(encoding="utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = D._tmp_name(target)
    data = text.encode("utf-8")
    tmp.write_bytes(data)
    try:
        ok = tmp.read_bytes() == data
    except OSError:
        ok = False
    if not ok:
        D._unlink(tmp)
        return f"DOĞRULANAMADI: '{target}' yazılıp geri okunamadı. 'Kaydettim' deme."
    landed, note = D._land(tmp, target, replace)
    if not landed:
        return f"YAZILMADI: {note}"
    if not target.is_file() or target.stat().st_size != len(data):
        return f"DOĞRULANAMADI: '{target}' yerinde görünmüyor ya da boyutu değişti. 'Kaydettim' deme."
    return (f"YAZILDI (doğrulandı): '{target}' — {n_lines} satır, {target.stat().st_size} B; metin burada "
            f"döndürülmedi (okumak için read_file). {facts}. {note}").strip()


# ---------------------------------------------------------------- screenshots
def _own_windows() -> tuple[set, set]:
    """(registered own windows, those the OS already keeps out of captures)."""
    try:
        from body import pet_windows

        own = set(pet_windows.get_own_hwnds())
        return own, own & set(getattr(pet_windows, "_AFFINITY_DONE", set()))
    except ImportError:
        return set(), set()


def _mask_own(shot, ox: int, oy: int) -> tuple[int, int]:
    """Paint Lucy's own registered windows black unless the OS already excludes them from captures (a black box where
    the OS already left her out would only damage Eray's picture). Returns (excluded by the OS, painted)."""
    own, excluded = _own_windows()
    painted = 0
    if not own - excluded:
        return len(excluded), 0
    try:
        from PIL import ImageDraw
        from body import pet_windows

        draw = ImageDraw.Draw(shot)
        for hwnd in own - excluded:
            r = pet_windows.get_window_rect(int(hwnd))
            if r is None:
                continue
            box = [int(r.left) - ox, int(r.top) - oy, int(r.right) - ox, int(r.bottom) - oy]
            if box[2] > 0 and box[3] > 0 and box[0] < shot.width and box[1] < shot.height:
                draw.rectangle([max(0, box[0]), max(0, box[1]), min(shot.width, box[2]), min(shot.height, box[3])],
                               fill=(0, 0, 0))
                painted += 1
    except Exception:  # noqa: BLE001 — masking is best effort; the count says what happened
        from core.jarvis_log import swallowed

        swallowed()
    return len(excluded), painted


def _monitors() -> list[dict]:
    try:
        from tools import vision

        return vision.get_monitors()
    except Exception:  # noqa: BLE001 — fall back to the capture library's own monitor list
        import mss

        ctor = getattr(mss, "MSS", None) or mss.mss
        with ctor() as s:
            return [{"index": i, "primary": bool(m.get("is_primary", i == 1)), "left": m["left"], "top": m["top"],
                     "right": m["left"] + m["width"], "bottom": m["top"] + m["height"], "width": m["width"],
                     "height": m["height"]} for i, m in enumerate(s.monitors[1:], 1)]


def _grab(bbox):
    from PIL import Image, ImageGrab

    try:
        return ImageGrab.grab(bbox=bbox, all_screens=True).convert("RGB")
    except Exception:  # noqa: BLE001 — second route, like tools/vision.py
        import mss

        ctor = getattr(mss, "MSS", None) or mss.mss
        with ctor() as s:
            raw = s.grab({"left": bbox[0], "top": bbox[1], "width": bbox[2] - bbox[0], "height": bbox[3] - bbox[1]})
            return Image.frombytes("RGB", raw.size, raw.rgb)


def _png_target(raw: str, stem: str):
    """(Path, None) or (None, refusal). A folder (or a path ending in a slash) gets a time-stamped name inside it."""
    local = D._local()
    if not str(raw or "").strip():
        return None, "path verilmedi (ör. 'masaüstü/' ya da 'masaüstü/ekran.png')"
    try:
        t = local._resolve_path(str(raw))
    except (OSError, ValueError) as exc:
        return None, f"yol çözülemedi: {exc}"
    if t.is_dir() or str(raw).rstrip(" ").endswith(("/", "\\")):
        t = t / f"{stem} {time.strftime('%Y-%m-%d %H-%M-%S')}.png"
    elif not t.suffix:
        t = t.with_suffix(".png")
    if t.suffix.lower() != ".png":
        return None, f"uzantı .png olmalı (verilen: {t.suffix})"
    why = D._fh()._guard(None, t, read_only_src=True)
    return (None, why) if why else (t, None)


def _pick_window(want: str):
    """(WindowRect|None, own_was_front: bool)"""
    from body import pet_windows

    own, _ex = _own_windows()
    try:
        from tools.window_state import OWN_TITLE_RE
    except ImportError:
        OWN_TITLE_RE = None
    wins = [w for w in pet_windows.list_windows(exclude_hwnds=own)
            if not (OWN_TITLE_RE is not None and OWN_TITLE_RE.search(w.title or ""))]
    if want:
        w = want.casefold()
        m = [x for x in wins if w in (x.title or "").casefold()]
        return (m[0] if m else None), False
    front = pet_windows._foreground_hwnd()
    act = next((x for x in wins if x.hwnd == front), None)
    return (act or (wins[0] if wins else None)), (act is None)


def save_screenshot(args: dict) -> str:
    args = args if isinstance(args, dict) else {}
    target, why = _png_target(str(args.get("path") or ""), "Ekran görüntüsü")
    if target is None:
        return f"HATA: {why}"
    replace = args.get("replace") is True
    if os.path.lexists(target) and not replace:
        return f"YAZILMADI: {D._fh()._make_room(target, False)}"
    what = str(args.get("target") or "monitor").strip().lower()
    try:
        mons = _monitors()
        note = ""
        if what == "all":
            ox, oy = min(m["left"] for m in mons), min(m["top"] for m in mons)
            bbox = (ox, oy, max(m["right"] for m in mons), max(m["bottom"] for m in mons))
            src = f"tüm monitörler ({len(mons)})"
        elif what == "window":
            w, own_front = _pick_window(str(args.get("window") or "").strip())
            if w is None:
                return ("YAPILMADI: yakalanacak pencere bulunamadı"
                        + (" (verdiğin parçayı taşıyan görünür pencere yok)" if args.get("window") else "")
                        + ". Pencereleri window_control list ile görebilirsin.")
            ox, oy, bbox = w.left, w.top, (w.left, w.top, w.right, w.bottom)
            src = f"pencere 0x{w.hwnd:X} ({w.width}x{w.height})"
            if own_front:
                note = " Öndeki pencere Lucy'nin kendisiydi; en üstteki diğer pencereyi aldım."
            note += " Ekranda göründüğü gibi yakalandı: üstünü başka bir pencere kapatıyorsa o da görüntüde."
        else:
            idx = D._int(args.get("monitor"), 1)
            m = next((x for x in mons if x["index"] == idx), None)
            if m is None:
                return f"YAPILMADI: monitör {idx} yok; {len(mons)} monitör var (1-{len(mons)})."
            ox, oy, bbox = m["left"], m["top"], (m["left"], m["top"], m["right"], m["bottom"])
            src = f"monitör {m['index']}" + (" (ana)" if m["primary"] else "")
        shot = _grab(bbox)
        excluded, painted = _mask_own(shot, ox, oy)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = D._tmp_name(target)
        shot.save(tmp, format="PNG")
        from PIL import Image

        with Image.open(tmp) as back:
            back.load()
            size, ext = back.size, back.convert("RGB").getextrema()
        if size != shot.size:
            D._unlink(tmp)
            return f"DOĞRULANAMADI: '{target}' geri okunduğunda boyut {size}, beklenen {shot.size}. 'Kaydettim' deme."
        nbytes = tmp.stat().st_size
        landed, lnote = D._land(tmp, target, replace)
        if not landed:
            return f"YAZILMADI: {lnote}"
        if not target.is_file() or target.stat().st_size != nbytes:
            return f"DOĞRULANAMADI: '{target}' yerinde görünmüyor. 'Kaydettim' deme."
        flat = all(lo == hi for lo, hi in ext)
        own_txt = ""
        if excluded or painted:
            own_txt = (f" Lucy'nin kendi pencereleri görüntüye girmedi ({excluded} pencere işletim sistemi düzeyinde "
                       f"dışlı, {painted} pencere siyahla kapatıldı).")
        warn = " UYARI: görüntü tamamen tek renk (ekran kilitli ya da korumalı içerik olabilir)." if flat else ""
        return (f"KAYDEDİLDİ (doğrulandı): '{target}' — {size[0]}x{size[1]} PNG, {nbytes} B; kaynak: {src}; dosya "
                f"yeniden açıldı, boyut tuttu.{own_txt}{warn}{note} {lnote}").strip()
    except Exception as exc:  # noqa: BLE001
        return f"EKRAN GÖRÜNTÜSÜ HATASI: {type(exc).__name__}: {str(exc)[:200]}"


# ---------------------------------------------------------------- QR
def _decode_saved_qr(path: Path) -> bytes | None:
    """Decode the landed PNG, not the source image. No network and no payload in diagnostics."""
    try:
        import cv2
        import numpy as np

        pixels = cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        if pixels is None:
            return None
        detector = cv2.QRCodeDetector()
        if hasattr(detector, "detectAndDecodeBytes"):
            return detector.detectAndDecodeBytes(pixels)[0] or None
        return detector.detectAndDecode(pixels)[0].encode("utf-8") or None
    except Exception:  # noqa: BLE001 — missing optional decoder or unreadable image, no evidence
        return None


def make_qr(args: dict) -> str:
    args = args if isinstance(args, dict) else {}
    text = args.get("text")
    if not isinstance(text, str) or not text:
        return "HATA: text boş (QR'a konacak metin ya da bağlantı)"
    target, why = _png_target(str(args.get("path") or ""), "QR")
    if target is None:
        return f"HATA: {why}"
    replace = args.get("replace") is True
    if os.path.lexists(target) and not replace:
        return f"YAZILMADI: {D._fh()._make_room(target, False)}"
    box = min(30, max(2, D._int(args.get("box_size"), 10)))
    try:
        import qrcode
        from PIL import Image

        qr = qrcode.QRCode(box_size=box, border=4)
        qr.add_data(text)
        try:
            qr.make(fit=True)
        except Exception as exc:  # noqa: BLE001 — data overflow
            return f"YAPILMADI: metin bir QR'a sığmıyor ({type(exc).__name__}); kısalt."
        img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = D._tmp_name(target)
        img.save(tmp, format="PNG")
        with Image.open(tmp) as back:
            back.load()
            size = back.size
        if size != img.size:
            D._unlink(tmp)
            return f"DOĞRULANAMADI: '{target}' geri okunduğunda boyut tutmuyor. 'Hazırladım' deme."
        nbytes = tmp.stat().st_size
        landed, note = D._land(tmp, target, replace)
        if not landed:
            return f"YAZILMADI: {note}"
        if not target.is_file() or target.stat().st_size != nbytes:
            return f"DOĞRULANAMADI: '{target}' yerinde görünmüyor. 'Hazırladım' deme."
        decoded = _decode_saved_qr(target)
        if decoded != text.encode("utf-8"):
            detail = "yerel çözümleme yapılamadı" if decoded is None else "çözülen içerik istenenden farklı"
            return f"DOĞRULANAMADI: QR dosyası yazıldı: '{target}', {detail}. {note}".strip()
        from core.turn.effect_verify import mark_verified

        mark_verified("make_qr")
        return (f"QR YAZILDI (doğrulandı): '{target}' — {size[0]}x{size[1]} PNG, {nbytes} B, {len(text)} karakter "
                f"kodlandı. Son dosyadaki QR yerelde çözüldü, içerik birebir eşleşti. "
                f"Telefonla taranabilirliğini bu araç doğrulayamaz. {note}").strip()
    except Exception as exc:  # noqa: BLE001
        return f"QR HATASI: {type(exc).__name__}: {str(exc)[:200]}"
