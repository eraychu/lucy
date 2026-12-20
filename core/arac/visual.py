"""Optional offline game surface. The agent supplies the control policy, never executable code."""
import json
import os
from pathlib import Path
import queue
import secrets
import subprocess
import threading
import time

from core.arac.kayit import Arac
from core.turn.visual_control import AxisControl, Rule
from core.turn.voice_draft import may_dispatch

_ENV = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Lucy" / "boing-env"
_PY = _ENV / "Scripts" / "python.exe"
_SURFACE = Path(__file__).resolve().parents[2] / "tools" / "boing_surface.py"
_LOCK = threading.Lock()


def KOSUL():  # noqa: N802
    return _PY.is_file() and (_ENV / "Lib/site-packages/boing_gym/env.py").is_file()


def _read(stream, frames):
    try:
        for line in stream:
            frames.put(line)
    finally:
        frames.put(None)


def _play(control, seconds, cancel, seed, show):
    frames = queue.Queue()
    counts = [0, 0, 0]
    score = [0, 0]
    first = {}
    if (cancel and cancel.is_set()) or not may_dispatch():
        return "YAPILMADI — talimat değişti veya durduruldu."
    with subprocess.Popen([str(_PY), "-I", str(_SURFACE), str(seed), "show" if show else "off"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as child:
        try:
            threading.Thread(target=_read, args=(child.stdout, frames), daemon=True).start()
            start = next_tick = time.monotonic()
            reason = "süre bitti"
            while True:
                line = frames.get(timeout=8)
                if not line:
                    raise OSError("surface closed")
                sample = json.loads(line)
                if sample is None:
                    reason = "pencere kapandı, odağı kaybetti veya Esc ile durdu. Yeniden başlatma"
                    if cancel is not None:
                        cancel.set()
                    break
                points, score, done = sample
                if not sum(counts):
                    start = next_tick = time.monotonic()
                    first = points
                if done:
                    reason = "oyun sona erdi"
                    break
                if sum(counts) >= seconds * 60:
                    break
                action = control.decide(points)
                next_tick = max(next_tick + 1/60, time.monotonic())
                time.sleep(max(0, next_tick - time.monotonic()))
                if (cancel and cancel.is_set()) or not may_dispatch():
                    reason = "durduruldu veya talimat değişti"
                    break
                child.stdin.write(f"{action}\n".encode())
                child.stdin.flush()
                counts[action+1] += 1
            elapsed = time.monotonic() - start
        finally:
            if child.poll() is None:
                child.kill()
    return (f"Boing, yeni izole oyun, {reason}. Oyun ödüllerine göre Lucy {score[0]} – rakip {score[1]}. "
            f"İlk görüntü {first}. {sum(counts)} kare, {elapsed:.2f} sn, yukarı/bekle/aşağı {counts}. "
            f"Belirsiz kare {control.losses}, yeniden bulma {control.recoveries}. "
            "Konumlar RGB görüntüsünden, hareketler oyun API'sinden. Masaüstü girdisi yok.")


def _run(args, b):
    from core.turn.provenance import scope_memo

    try:
        seconds = args["seconds"]
        if type(seconds) is not int or not 1 <= seconds <= 100:
            raise ValueError
        control = AxisControl("orb", *(Rule.parse(args[key], ("orb", "center", "self"))
                                       for key in ("closing", "departing")), step=6)
    except (KeyError, TypeError, ValueError):
        return "YAPILMADI — süre ve iki geçerli hareket kuralı gerekli."
    if not KOSUL() or not _LOCK.acquire(blocking=False):
        return "YAPILMADI — Boing kurulu değil veya bir oyun zaten sürüyor."
    try:
        memo = scope_memo("visual_play.session", dict)
        if memo is not None and "result" in memo:
            return "Yeni maç açılmadı. Bu isteğin oturum sonucu: " + memo["result"]
        result = _play(control, seconds, getattr(b, "cancel_event", None), secrets.randbits(32),
                       os.getenv("LUCY_BOING_HEADLESS") != "1")
        if memo is not None:
            memo["result"] = result
        return result
    except (OSError, ValueError, queue.Empty, subprocess.SubprocessError):
        return "DOĞRULANAMADI — izole oyun görüntüsü kesildi. Oturum sonlandırıldı."
    finally:
        _LOCK.release()


_RULE = {"type": "object", "properties": {
    "target": {"type": "string", "enum": ["orb", "center", "self"]},
    "offset": {"type": "integer", "minimum": -120, "maximum": 120},
    "lead": {"type": "integer", "minimum": 0, "maximum": 20}},
    "required": ["target", "offset", "lead"], "additionalProperties": False}

ARACLAR = (
    Arac(ad="visual_play", sira=1470, aileler=("oyun",), etki="gorev", yurut=_run,
         tarif=("Yerel Boing masa tenisi oyununda yeni maç başlatıp seçtiğin kuralları RGB görüntüsüne göre "
                "60 Hz uygular. Soldaki 112 px raket sensin, adım 6 px. Topa vuruş açısı temas yerine bağlı. "
                "Top yaklaşırken closing, uzaklaşırken departing için dikey hedefi sen seç "
                "(orb top, center orta, self kendin), offset piksel (+ aşağı, − yukarı), "
                "lead hızla kaç kare ileri bakılacağı. Her istekte tek oturum, süre bitince skoru bildir. Sadece Boing için."),
         sema={"type": "object", "properties": {"closing": _RULE, "departing": _RULE,
               "seconds": {"type": "integer", "minimum": 1, "maximum": 100}},
               "required": ["closing", "departing", "seconds"]}),
)
