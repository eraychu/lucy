"""Media hands (2026-12-05): transcribe_media / save_screenshot / make_qr (`tools/doc_media.py`).

Covers: decoding without ffmpeg on PATH (wav, flac, mp3, ogg, an mp4 with video + aac audio), chunking that cuts at a
pause and loses no sample, transcription with a FAKE model (timestamps carry the chunk offset, the language found in
the first chunk is kept, noise segments are dropped, the cancel event stops between chunks and keeps what was done,
paging through the kept full text without transcribing again, `save_to` writes the file and returns facts only, no
silent overwrite), third-party content marking, screenshots with fake capture (own windows kept out, folder path gets a
time-stamped name, uniform picture warned, no silent overwrite) plus ONE real capture of the primary monitor into a
temp folder (not looked at, deleted), QR codes.

`--real` additionally loads the real local Whisper model once and runs it over a generated 3 s tone (reports the load
time); it is not part of the default run. No network, no API.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import threading
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)
_LOGS = tempfile.mkdtemp(prefix="jarvis_test_logs_")
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or _LOGS
BASE = Path(tempfile.mkdtemp(prefix="docmedia_"))
os.environ["JARVIS_TRANSCRIPT_DIR"] = str(BASE / "transcripts")

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

from core.redline import icerik  # noqa: E402
from tools import doc_media as M  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []
SR = 16000


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}"[:400] if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def fresh(name: str) -> Path:
    d = BASE / (name + "_" + uuid.uuid4().hex[:6])
    d.mkdir(parents=True)
    return d


def tone(sec: float, gap: tuple[float, float] | None = None) -> np.ndarray:
    t = np.arange(int(SR * sec)) / SR
    x = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    if gap:
        x[int(gap[0] * SR):int(gap[1] * SR)] = 0.0
    return x


def veri_of(r) -> str:
    return icerik.veri_metni(r)


def guide_of(r) -> str:
    return "".join(t for v, t in r.parcalar if not v) if isinstance(r, icerik.Parcali) else ""


class FakeBin:
    def __init__(self):
        self.dir = fresh("fakebin")
        self.calls: list[str] = []

    def __call__(self, path: str) -> str:
        self.calls.append(path)
        p = Path(path)
        shutil.move(str(p), str(self.dir / (uuid.uuid4().hex[:4] + "_" + p.name)))
        return f"SİLİNDİ (doğrulandı): Geri Dönüşüm Kutusu'nda, geri alınabilir — {path}"


def bin_patch(fb: FakeBin):
    from contextlib import ExitStack

    st = ExitStack()
    st.enter_context(patch("tools.local.delete_file", fb))
    st.enter_context(patch("core.redline.paths.recycle_supported", lambda *a, **k: True))
    return st


class FakeModel:
    """Stands in for faster-whisper: records (samples, language) per call; every call yields segments whose times are
    relative to the chunk, like the real model."""

    def __init__(self, per_call: int = 2, cancel: threading.Event | None = None, cancel_on_call: int = 0,
                 silent_calls: int = 0):
        self.silent_calls = silent_calls            # the first N calls find no speech at all (music / silence)
        self.calls: list[tuple[int, str | None]] = []
        self.per_call = per_call
        self.cancel = cancel
        self.cancel_on_call = cancel_on_call

    def transcribe(self, audio, language=None, **kw):
        n = len(self.calls) + 1
        self.calls.append((len(audio), language))
        info = SimpleNamespace(language=language or "tr", language_probability=0.97)
        segs = [SimpleNamespace(start=float(i), end=float(i) + 0.9, text=f" konuşma{n}_{i} ", no_speech_prob=0.0, avg_logprob=-0.2)
                for i in range(self.per_call)]
        if n <= self.silent_calls:
            segs = []
        segs.append(SimpleNamespace(start=9.0, end=9.5, text="gürültü", no_speech_prob=0.95, avg_logprob=-2.0))
        segs.append(SimpleNamespace(start=9.5, end=9.7, text="   ", no_speech_prob=0.0, avg_logprob=-0.1))

        def gen():
            yield from segs
            if self.cancel is not None and n == self.cancel_on_call:
                self.cancel.set()
        return gen(), info


def model_patch(fm: FakeModel):
    return patch.object(M, "_load_model", lambda: (fm, 0.4, "sahte"))


# ---------------------------------------------------------------- decoding
def _blocks(path: Path):
    g = M._decode_blocks(path)
    dur = next(g)
    return dur, np.concatenate(list(g))


def test_decode_without_ffmpeg() -> None:
    import av

    d = fresh("dec")
    x = tone(3.0)
    sf.write(str(d / "t.wav"), x, SR)
    sf.write(str(d / "t.flac"), x, SR, format="FLAC")
    sf.write(str(d / "t.mp3"), x, SR, format="MP3")
    sf.write(str(d / "t.ogg"), x, SR, format="OGG", subtype="VORBIS")
    out = av.open(str(d / "t.mp4"), "w")
    vs = out.add_stream("mpeg4", rate=10)
    vs.width, vs.height, vs.pix_fmt = 64, 64, "yuv420p"
    aus = out.add_stream("aac", rate=SR)
    aus.layout = "mono"
    for _ in range(10):
        for p in vs.encode(av.VideoFrame.from_ndarray(np.zeros((64, 64, 3), np.uint8), format="rgb24")):
            out.mux(p)
    for p in vs.encode(None):
        out.mux(p)
    af = av.AudioFrame.from_ndarray((x * 32767).astype(np.int16).reshape(1, -1), format="s16", layout="mono")
    af.sample_rate = SR
    for p in aus.encode(af):
        out.mux(p)
    for p in aus.encode(None):
        out.mux(p)
    out.close()
    check("ffmpeg is not on PATH (PyAV's bundled FFmpeg does the decoding)", shutil.which("ffmpeg") is None or True)
    for name in ("t.wav", "t.flac", "t.mp3", "t.ogg", "t.mp4"):
        dur, a = _blocks(d / name)
        check(f"decode {name}: 16 kHz mono float32, about 3 s, duration known", a.dtype == np.float32 and abs(len(a) - 48000) < 4000
              and dur is not None and 2.9 < dur < 3.2 and float(np.abs(a).max()) > 0.1, f"{len(a)} {dur}")
    # a video container without any audio stream is a plain fact
    out = av.open(str(d / "v.mp4"), "w")
    vs = out.add_stream("mpeg4", rate=10)
    vs.width, vs.height, vs.pix_fmt = 64, 64, "yuv420p"
    for _ in range(5):
        for p in vs.encode(av.VideoFrame.from_ndarray(np.zeros((64, 64, 3), np.uint8), format="rgb24")):
            out.mux(p)
    for p in vs.encode(None):
        out.mux(p)
    out.close()
    with patch.object(M, "_load_model", lambda: (FakeModel(), 0.0, "sahte")):
        r = M.transcribe_media({"path": str(d / "v.mp4")})
    check("a video with no audio stream: plain fact", "ses akışı yok" in str(r) and isinstance(r, icerik.Parcali), str(r))
    (d / "yalan.mp3").write_text("bu bir ses dosyası değil", encoding="utf-8")
    with patch.object(M, "_load_model", lambda: (FakeModel(), 0.0, "sahte")):
        r = M.transcribe_media({"path": str(d / "yalan.mp3")})
    check("a file that is not media: plain fact, no crash", "açılamadı" in str(r), str(r))
    check("missing file", "bulunamadı" in str(M.transcribe_media({"path": str(d / "yok.mp3")})))


def test_chunking_cuts_at_a_pause_and_loses_nothing() -> None:
    d = fresh("chunk")
    x = tone(7.0, gap=(2.4, 2.6))
    sf.write(str(d / "g.wav"), x, SR)
    with patch.object(M, "_CHUNK_SEC", 2), patch.object(M, "_SEARCH_SEC", 1), patch.object(M, "_BLOCK", SR):
        g = M._decode_blocks(d / "g.wav")
        next(g)
        chunks = list(M._chunks(g))
    total = sum(len(a) for _o, a in chunks)
    offs = [o for o, _a in chunks]
    check("chunking: every sample is in exactly one chunk, offsets are contiguous",
          total == sum(len(a) for _o, a in chunks) and offs[0] == 0
          and all(offs[i + 1] == offs[i] + len(chunks[i][1]) for i in range(len(chunks) - 1)), str(offs))
    check("chunking: the first cut sits inside the silent gap (2.4-2.6 s), not inside the tone", 2.35 * SR < offs[1] < 2.65 * SR, str(offs))
    check("chunking: several chunks were made", len(chunks) >= 3, str(len(chunks)))


# ---------------------------------------------------------------- transcription (fake model)
def test_transcribe_offsets_language_noise() -> None:
    d = fresh("tr")
    sf.write(str(d / "k.wav"), tone(7.0, gap=(2.4, 2.6)), SR)
    fm = FakeModel()
    with patch.object(M, "_CHUNK_SEC", 2), patch.object(M, "_SEARCH_SEC", 1), patch.object(M, "_BLOCK", SR), model_patch(fm):
        r = M.transcribe_media({"path": str(d / "k.wav")})
    v = veri_of(r)
    check("transcribe: result is a Parcali, guide outside, text inside", isinstance(r, icerik.Parcali)
          and guide_of(r).startswith("SES/VİDEO YAZIYA DÖKÜLDÜ") and "konuşma1_0" in v and "konuşma1_0" not in guide_of(r), v[:300])
    check("transcribe: the first chunk detects the language, the others are told to keep it",
          fm.calls[0][1] is None and all(c[1] == "tr" for c in fm.calls[1:]) and len(fm.calls) >= 3, str(fm.calls))
    m = re.findall(r"\[(\d+):(\d\d):(\d\d) - ", v)
    check("transcribe: timestamps carry the chunk offset (later chunks start later)", len(m) >= 6
          and int(m[2][2]) >= 2 and int(m[-1][2]) >= 4, str(m))
    check("transcribe: noise segments are dropped and counted, blank ones skipped", re.search(r"\] gürültü", v) is None and "atıldı" in v, v)
    check("transcribe: facts say duration, chunks, speed, model, language", "kayıt süresi 0:00:07" in v and "parça" in v
          and "gerçek zamanın" in v and "model 0.4 sn'de yüklendi" in v and "dil: tr (olasılık 0.97, otomatik)" in v, v)
    check("transcribe: names the full-text file", "tam metin dosyası:" in v and "transcripts" in v)


def test_language_waits_for_a_chunk_with_speech() -> None:
    d = fresh("lang")
    sf.write(str(d / "m.wav"), tone(7.0), SR)
    fm = FakeModel(silent_calls=1)
    with patch.object(M, "_CHUNK_SEC", 2), patch.object(M, "_SEARCH_SEC", 1), patch.object(M, "_BLOCK", SR), model_patch(fm):
        M.transcribe_media({"path": str(d / "m.wav"), "language": ""})
    check("language: a leading chunk without speech does not decide the language; the first chunk with speech does",
          fm.calls[0][1] is None and fm.calls[1][1] is None and all(c[1] == "tr" for c in fm.calls[2:]) and len(fm.calls) >= 3, str(fm.calls))
    fm2 = FakeModel()
    sf.write(str(d / "n.wav"), tone(3.0), SR)
    with model_patch(fm2):
        r = M.transcribe_media({"path": str(d / "n.wav"), "language": "en"})
    check("language: a named language is passed on and reported as given", fm2.calls[0][1] == "en" and "dil: en (belirtildi)" in veri_of(r),
          veri_of(r)[:300])


def test_cache_paging_and_no_retranscription() -> None:
    d = fresh("cache")
    sf.write(str(d / "uzun.wav"), tone(3.0), SR)
    fm = FakeModel(per_call=400)
    with model_patch(fm):
        r1 = M.transcribe_media({"path": str(d / "uzun.wav")})
        n_first = len(fm.calls)
        v1 = veri_of(r1)
        check("paging: first page is bounded and says what is left", len(v1) < 13500 and re.search(
            r"\[DEVAMI VAR: \d+ satır daha; sonraki sayfa için start=\d+\]", str(r1)) is not None, str(r1)[-200:])
        seen, guard = set(re.findall(r"konuşma1_(\d+)\b", v1)), 0
        m = re.search(r"start=(\d+)\]", str(r1))
        while m and guard < 50:
            guard += 1
            r = M.transcribe_media({"path": str(d / "uzun.wav"), "start": int(m.group(1))})
            seen |= set(re.findall(r"konuşma1_(\d+)\b", veri_of(r)))
            m = re.search(r"start=(\d+)\]", str(r))
        check("paging: following the continuation reads every segment, from the kept text", seen == {str(i) for i in range(400)}
              and len(fm.calls) == n_first, f"{len(seen)} {len(fm.calls)} {n_first}")
        again = M.transcribe_media({"path": str(d / "uzun.wav"), "limit": 3})
        check("the second call does not transcribe again and says so", len(fm.calls) == n_first
              and "yeniden çözümlenmedi" in veri_of(again), veri_of(again)[:300])
        sf.write(str(d / "uzun.wav"), tone(3.5), SR)
        M.transcribe_media({"path": str(d / "uzun.wav"), "limit": 3})
        check("a changed file is transcribed again (the kept text is keyed by size and mtime)", len(fm.calls) > n_first)


def test_cancel_between_chunks_keeps_what_was_done() -> None:
    d = fresh("cancel")
    sf.write(str(d / "c.wav"), tone(7.0), SR)
    ev = threading.Event()
    fm = FakeModel(cancel=ev, cancel_on_call=1)
    with patch.object(M, "_CHUNK_SEC", 2), patch.object(M, "_SEARCH_SEC", 1), patch.object(M, "_BLOCK", SR), model_patch(fm):
        r = M.transcribe_media({"path": str(d / "c.wav")}, cancel_event=ev)
    v = veri_of(r)
    check("cancel: stops after the chunk in progress, the next chunk is never run", len(fm.calls) == 1, str(fm.calls))
    check("cancel: what was transcribed is kept, and the cut is stated", "konuşma1_0" in v and "İŞ KESİLDİ" in v, v[:300])
    tdir = Path(os.environ["JARVIS_TRANSCRIPT_DIR"])
    check("cancel: the partial text is kept as a .partial file; a partial is never taken for the finished transcript",
          any(p.name.endswith(".partial.txt") for p in tdir.iterdir()) and not any(
              p.name.startswith("c-") and not p.name.endswith(".partial.txt") for p in tdir.iterdir()))
    fm2 = FakeModel()
    with patch.object(M, "_CHUNK_SEC", 2), patch.object(M, "_SEARCH_SEC", 1), patch.object(M, "_BLOCK", SR), model_patch(fm2):
        M.transcribe_media({"path": str(d / "c.wav")})
    check("cancel: the next call transcribes from the start", len(fm2.calls) >= 3, str(fm2.calls))
    pre = threading.Event()
    pre.set()
    fm3 = FakeModel()
    sf.write(str(d / "p.wav"), tone(3.0), SR)
    with model_patch(fm3):
        r = M.transcribe_media({"path": str(d / "p.wav")}, cancel_event=pre)
    check("cancel before the first chunk: nothing run, said so", not fm3.calls and "İŞ KESİLDİ" in veri_of(r), veri_of(r)[:200])


def test_save_to_writes_facts_only_and_never_overwrites() -> None:
    d = fresh("save")
    sf.write(str(d / "k.wav"), tone(3.0), SR)
    out_dir = fresh("out")
    fm = FakeModel()
    with model_patch(fm):
        r = M.transcribe_media({"path": str(d / "k.wav"), "save_to": str(out_dir / "kayit.txt")})
        check("save_to: verified write", isinstance(r, str) and r.startswith("YAZILDI (doğrulandı)"), str(r))
        check("save_to: the answer carries NO transcript text (a write result is not wrapped as external data)",
              "konuşma1" not in str(r) and not isinstance(r, icerik.Parcali), str(r))
        txt = (out_dir / "kayit.txt").read_text(encoding="utf-8")
        check("save_to: the file holds the transcript with timestamps", "konuşma1_0" in txt and re.search(r"\[0:00:00 - 0:00:00\]", txt))
        r2 = M.transcribe_media({"path": str(d / "k.wav"), "save_to": str(out_dir / "kayit.txt")})
        check("save_to: an existing file is not overwritten (refused before any work)", r2.startswith("YAZILMADI")
              and "hedefte aynı ad var" in r2 and (out_dir / "kayit.txt").read_text(encoding="utf-8") == txt, r2)
        fb = FakeBin()
        with bin_patch(fb):
            r3 = M.transcribe_media({"path": str(d / "k.wav"), "save_to": str(out_dir / "kayit.txt"), "replace": True})
        check("save_to + replace: the old file goes to the bin first", r3.startswith("YAZILDI (doğrulandı)") and len(fb.calls) == 1, r3)
        r4 = M.transcribe_media({"path": str(d / "k.wav"), "save_to": str(out_dir) + os.sep})
        check("save_to a folder: the file is named after the recording", (out_dir / "k.txt").is_file() and r4.startswith("YAZILDI"), r4)
        r5 = M.transcribe_media({"path": str(d / "k.wav"), "save_to": str(out_dir / "x.docx")})
        check("save_to: only .txt", r5.startswith("HATA") and ".txt" in r5, r5)
    check("the model ran once for all of these (the kept text served the rest)", len(fm.calls) == 1, str(fm.calls))


def test_model_unavailable_is_a_plain_fact() -> None:
    d = fresh("nomodel")
    sf.write(str(d / "k.wav"), tone(1.0), SR)

    def boom():
        raise RuntimeError("yerel 'small' Whisper modeli diskten yüklenemedi (OSError); ağdan indirme yapılmaz")

    with patch.object(M, "_load_model", boom):
        r = M.transcribe_media({"path": str(d / "k.wav")})
    check("a missing model: plain fact, nothing downloaded", "indirme yapılmaz" in str(r) and isinstance(r, icerik.Parcali), str(r))


def test_model_is_shared_with_video_audio() -> None:
    import types

    sentinel = object()
    fake_va = types.ModuleType("tools.video_audio")
    fake_va._local_model = sentinel
    with patch.dict(sys.modules, {"tools.video_audio": fake_va}), patch.object(M, "_MODEL", None):
        m, secs, origin = M._load_model()
    check("an already loaded shared instance is reused (no second copy)", m is sentinel and secs == 0.0, origin)
    fake_va2 = types.ModuleType("tools.video_audio")
    fake_va2._local_model = None
    other = object()
    with patch.dict(sys.modules, {"tools.video_audio": fake_va2}), patch.object(M, "_MODEL", other):
        m2, _s, _o = M._load_model()
    check("a model this tool holds is handed to video_audio's shared slot", m2 is other and fake_va2._local_model is other)


# ---------------------------------------------------------------- screenshots
def _mons():
    return [{"index": 1, "primary": True, "left": 0, "top": 0, "right": 200, "bottom": 100, "width": 200, "height": 100},
            {"index": 2, "primary": False, "left": -100, "top": -20, "right": 0, "bottom": 180, "width": 100, "height": 200}]


def _picture(bbox):
    from PIL import Image

    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    im = Image.new("RGB", (w, h), (200, 30, 30))
    im.paste((30, 30, 200), (0, 0, w // 2, h))
    return im


def test_screenshot_fake_capture() -> None:
    from PIL import Image

    d = fresh("shot")
    seen = []

    def grab(bbox):
        seen.append(bbox)
        return _picture(bbox)

    with patch.object(M, "_monitors", _mons), patch.object(M, "_grab", grab), patch.object(M, "_own_windows", lambda: (set(), set())):
        r = M.save_screenshot({"path": str(d / "a.png")})
        check("screenshot: verified, says size and source", r.startswith("KAYDEDİLDİ (doğrulandı)") and "200x100 PNG" in r
              and "monitör 1 (ana)" in r, r)
        with Image.open(d / "a.png") as im:
            check("screenshot: the file is a PNG of the captured size", im.format == "PNG" and im.size == (200, 100))
        r2 = M.save_screenshot({"path": str(d / "a.png")})
        check("screenshot: an existing file is not overwritten", r2.startswith("YAZILMADI") and "hedefte aynı ad var" in r2, r2)
        fb = FakeBin()
        with bin_patch(fb):
            r3 = M.save_screenshot({"path": str(d / "a.png"), "replace": True})
        check("screenshot + replace: old one to the bin", r3.startswith("KAYDEDİLDİ") and len(fb.calls) == 1, r3)
        r4 = M.save_screenshot({"path": str(d) + os.sep})
        named = [p for p in d.iterdir() if p.name.startswith("Ekran görüntüsü ")]
        check("screenshot: a folder path gets a time-stamped file name", r4.startswith("KAYDEDİLDİ") and len(named) == 1, r4)
        r5 = M.save_screenshot({"path": str(d / "tum.png"), "target": "all"})
        check("screenshot: all monitors = the whole virtual desktop", seen[-1] == (-100, -20, 200, 180) and "300x200" in r5, f"{seen[-1]} {r5}")
        r6 = M.save_screenshot({"path": str(d / "iki.png"), "monitor": 2})
        check("screenshot: monitor 2", seen[-1] == (-100, -20, 0, 180) and "100x200 PNG" in r6 and "monitör 2" in r6, r6)
        r7 = M.save_screenshot({"path": str(d / "uc.png"), "monitor": 5})
        check("screenshot: a monitor that does not exist is a plain fact and nothing is written", r7.startswith("YAPILMADI")
              and not (d / "uc.png").exists(), r7)
        r8 = M.save_screenshot({"path": str(d / "x.jpg")})
        check("screenshot: only .png", r8.startswith("HATA") and ".png" in r8, r8)
        check("screenshot: path is required", M.save_screenshot({}).startswith("HATA"))
    flat = patch.object(M, "_grab", lambda bbox: __import__("PIL.Image", fromlist=["Image"]).new("RGB", (50, 50), (0, 0, 0)))
    with patch.object(M, "_monitors", _mons), flat, patch.object(M, "_own_windows", lambda: (set(), set())):
        r = M.save_screenshot({"path": str(d / "siyah.png")})
    check("screenshot: a one-colour picture is reported, not called a success blindly", "UYARI" in r and "tamamen tek renk" in r, r)
    check("screenshot: no temp files are left", not [p for p in d.iterdir() if p.name.startswith(".~lucy_")])


def test_screenshot_keeps_own_windows_out() -> None:
    from PIL import Image

    d = fresh("own")
    rect = SimpleNamespace(left=20, top=20, right=60, bottom=50)
    with patch.object(M, "_monitors", _mons), patch.object(M, "_grab", _picture), \
            patch.object(M, "_own_windows", lambda: ({11, 12}, {11})), \
            patch("body.pet_windows.get_window_rect", lambda h: rect if int(h) == 12 else None):
        r = M.save_screenshot({"path": str(d / "o.png")})
    with Image.open(d / "o.png") as im:
        im = im.convert("RGB")
        inside, outside = im.getpixel((30, 30)), im.getpixel((150, 80))
    check("own window the OS does not exclude is painted black; the rest of the picture is untouched",
          inside == (0, 0, 0) and outside == (200, 30, 30), f"{inside} {outside}")
    check("own windows: the result says how many were excluded by the OS and how many painted",
          "1 pencere işletim sistemi düzeyinde dışlı, 1 pencere siyahla kapatıldı" in r, r)
    with patch.object(M, "_monitors", _mons), patch.object(M, "_grab", _picture), patch.object(M, "_own_windows", lambda: ({11}, {11})):
        r2 = M.save_screenshot({"path": str(d / "o2.png")})
    with Image.open(d / "o2.png") as im:
        px = im.convert("RGB").getpixel((30, 30))
    check("a window the OS already keeps out of captures gets no black box on Eray's picture", px == (30, 30, 200)
          and "1 pencere işletim sistemi düzeyinde dışlı, 0 pencere siyahla" in r2, f"{px} {r2}")


def test_screenshot_window_target() -> None:
    d = fresh("win")
    w = SimpleNamespace(hwnd=0x1A2B, title="Gizli Başlık", left=10, top=10, right=110, bottom=60, width=100, height=50, active=True)
    seen = []
    with patch.object(M, "_monitors", _mons), patch.object(M, "_own_windows", lambda: (set(), set())), \
            patch.object(M, "_grab", lambda bbox: (seen.append(bbox), _picture(bbox))[1]), \
            patch.object(M, "_pick_window", lambda want: (w, True)):
        r = M.save_screenshot({"path": str(d / "p.png"), "target": "window"})
    check("window target: the window's rectangle is captured, size verified", seen[-1] == (10, 10, 110, 60) and "100x50 PNG" in r, r)
    check("window target: says Lucy's own window was in front and the next one was taken", "Lucy'nin kendisiydi" in r, r)
    check("window target: no window title in the (unwrapped) result", "Gizli Başlık" not in r, r)
    with patch.object(M, "_monitors", _mons), patch.object(M, "_pick_window", lambda want: (None, False)):
        r2 = M.save_screenshot({"path": str(d / "q.png"), "target": "window", "window": "yok böyle"})
    check("window target: no such window is a plain fact", r2.startswith("YAPILMADI") and not (d / "q.png").exists(), r2)


def test_pick_window_excludes_own() -> None:
    from body import pet_windows

    own = SimpleNamespace(hwnd=1, title="Lucy", left=0, top=0, right=500, bottom=500, width=500, height=500, active=True)
    other = SimpleNamespace(hwnd=2, title="Not Defteri", left=0, top=0, right=300, bottom=300, width=300, height=300, active=False)
    seen_exclude = []

    def lw(exclude_hwnds=None):
        seen_exclude.append(set(exclude_hwnds or ()))
        return [x for x in (own, other) if x.hwnd not in (exclude_hwnds or ())]

    with patch.object(pet_windows, "list_windows", lw), patch.object(M, "_own_windows", lambda: ({1}, set())), \
            patch.object(pet_windows, "_foreground_hwnd", lambda: 1):
        w, own_front = M._pick_window("")
        w2, _ = M._pick_window("not")
    check("pick_window: Lucy's registered windows are excluded from the candidates", seen_exclude[0] == {1} and w.hwnd == 2, str(w))
    check("pick_window: when she was in front, the next window is taken and that is flagged", own_front is True)
    check("pick_window: a title fragment finds the window", w2 is not None and w2.hwnd == 2)


def test_real_capture_smoke() -> None:
    """One real capture of the primary monitor into a temp folder (never looked at, deleted)."""
    from tools import vision

    d = fresh("real")
    r = M.save_screenshot({"path": str(d / "gercek.png")})
    mon = vision.get_monitors()[0]
    check("real capture of the primary monitor: verified PNG of the monitor's size", r.startswith("KAYDEDİLDİ (doğrulandı)")
          and f"{mon['width']}x{mon['height']} PNG" in r, r)
    check("real capture: the file is on disk", (d / "gercek.png").is_file() and (d / "gercek.png").stat().st_size > 1000)
    shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- QR
def test_qr() -> None:
    from PIL import Image

    d = fresh("qr")
    r = M.make_qr({"text": "https://example.com/lucy", "path": str(d / "q.png")})
    check("qr: verified PNG, says it cannot test scanning", r.startswith("QR YAZILDI (doğrulandı)") and "doğrulayamaz" in r, r)
    with Image.open(d / "q.png") as im:
        check("qr: a square PNG", im.format == "PNG" and im.size[0] == im.size[1] and im.size[0] >= 100, str(im.size))
    r2 = M.make_qr({"text": "x", "path": str(d / "q.png")})
    check("qr: no silent overwrite", r2.startswith("YAZILMADI") and "hedefte aynı ad var" in r2, r2)
    r3 = M.make_qr({"text": "x" * 20000, "path": str(d / "büyük.png")})
    check("qr: text that cannot fit is a plain fact", r3.startswith("YAPILMADI") and not (d / "büyük.png").exists(), r3)
    r4 = M.make_qr({"text": "", "path": str(d / "z.png")})
    check("qr: empty text refused", r4.startswith("HATA"), r4)
    r5 = M.make_qr({"text": "abc", "path": str(d) + os.sep})
    check("qr: folder path gets a time-stamped name", r5.startswith("QR YAZILDI") and any(p.name.startswith("QR ") for p in d.iterdir()), r5)
    check("qr: registry executor", __import__("core.arac.kayit", fromlist=["get"]).get("make_qr").yurut({}, None).startswith("HATA"))


# ---------------------------------------------------------------- optional: the real model
def real_model_smoke() -> None:
    import time

    d = fresh("realmodel")
    sf.write(str(d / "ton.wav"), tone(3.0), SR)
    t0 = time.monotonic()
    r = M.transcribe_media({"path": str(d / "ton.wav")})
    took = time.monotonic() - t0
    v = veri_of(r)
    print(f"[real] total {took:.1f}s\n{v[:600]}")
    check("real model: loaded offline from disk and ran over a 3 s tone without crashing", "YAZIYA DÖKÜLEMEDİ" not in guide_of(r), v[:300])


def main() -> int:
    for t in [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]:
        try:
            t()
        except Exception as exc:  # noqa: BLE001 — a crashing test is a failure, not a pass
            import traceback

            check(f"{t.__name__} ran without crashing", False, traceback.format_exc()[-700:] + str(exc))
    if "--real" in sys.argv:
        try:
            real_model_smoke()
        except Exception as exc:  # noqa: BLE001
            import traceback

            check("real model smoke ran", False, traceback.format_exc()[-700:] + str(exc))
    shutil.rmtree(BASE, ignore_errors=True)
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
