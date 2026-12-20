"""Optional offline game surface. The agent supplies the control policy, never executable code."""
import atexit
from dataclasses import dataclass
import json
import os
from pathlib import Path
import queue
import secrets
import subprocess
import threading
import time

from core.arac.kayit import Arac

_ENV = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Lucy" / "boing-env"
_PY = _ENV / "Scripts" / "python.exe"
_SURFACE = Path(__file__).resolve().parents[2] / "tools" / "boing_surface.py"
_LOCK = threading.Lock()
_ACTIVE_PAUSED: set["_PausedSession"] = set()
_PAUSED_LOCK = threading.Lock()


@dataclass(eq=False)
class _PausedSession:
    child: subprocess.Popen
    frames: queue.Queue
    stopping: threading.Event
    surface_closed: threading.Event
    pending: tuple
    counts: list[int]
    score: list[int]
    first: dict
    elapsed: float
    fallback_steps: int
    remaining: int
    control_state: tuple

    def close(self) -> None:
        self.stopping.set()
        with _PAUSED_LOCK:
            _ACTIVE_PAUSED.discard(self)
        try:
            if self.child.poll() is None:
                self.child.kill()
                self.child.wait(timeout=2)
        except (OSError, subprocess.SubprocessError):
            pass
        for stream in (getattr(self.child, "stdin", None), getattr(self.child, "stdout", None)):
            try:
                if stream is not None:
                    stream.close()
            except OSError:
                pass


def close_paused_session(memo=None, *, close_turn: bool = True) -> bool:
    """Terminate any suspended mid-match session for this turn."""
    if memo is None:
        from core.turn.provenance import scope_memo

        memo = scope_memo("visual_play.session", dict)
    if not isinstance(memo, dict):
        return False
    with _PAUSED_LOCK:
        if close_turn:
            memo["closed"] = True
        paused = memo.pop("paused", None)
        if paused is not None:
            _ACTIVE_PAUSED.discard(paused)
    if paused is None:
        return False
    paused.close()
    return True


def _close_all_paused() -> None:
    with _PAUSED_LOCK:
        sessions = list(_ACTIVE_PAUSED)
        _ACTIVE_PAUSED.clear()
    for sess in sessions:
        sess.close()


atexit.register(_close_all_paused)


def KOSUL():  # noqa: N802
    return (os.environ.get("LUCY_BOING_BENCH") == "1"
            and _PY.is_file()
            and (_ENV / "Lib/site-packages/boing_gym/env.py").is_file())


def _read(stream, frames, surface_closed, stopping=None):
    try:
        for line in stream:
            if line.strip() == b"null" and not (stopping and stopping.is_set()):
                surface_closed.set()
            frames.put(line)
    except OSError:
        pass
    finally:
        frames.put(None)


def _surface_stopped(frames, surface_closed) -> bool:
    return surface_closed.is_set()


def _format_summary(reason, score, first, counts, elapsed, control, fallback_steps, resumed=False):
    label = "Boing, aynı izole oyun sürdürüldü" if resumed else "Boing, yeni izole oyun"
    return (f"{label}, {reason}. Oyun ödüllerine göre Lucy {score[0]} – rakip {score[1]}. "
            f"İlk görüntü {first}. {sum(counts)} kare, {elapsed:.2f} sn, yukarı/bekle/aşağı {counts}. "
            f"Belirsiz kare {control.losses}, yeniden bulma {control.recoveries}. "
            f"Gerideyken alternatif plan {fallback_steps} kare etkin. "
            "Konumlar RGB görüntüsünden, skor ve hareketler oyun API'sinden. Masaüstü girdisi yok.")


def _restore_control(control, state):
    previous, losses, recoveries, lost = state
    control.previous = dict(previous)
    control.losses = losses
    control.recoveries = recoveries
    control.lost = lost


def _play(control, seconds, cancel, seed, show, *, memo=None, resumed=None):
    from core.turn.voice_draft import may_dispatch

    _STOP_REASON = "pencere kapandı, odağı kaybetti veya Esc ile durdu. Yeniden başlatma"

    if resumed is not None:
        _restore_control(control, resumed.control_state)
        if _surface_stopped(resumed.frames, resumed.surface_closed) or resumed.child.poll() is not None:
            resumed.close()
            if cancel is not None:
                cancel.set()
            return _format_summary(
                _STOP_REASON, resumed.score, resumed.first, resumed.counts,
                resumed.elapsed, control, resumed.fallback_steps, resumed=True)

    if cancel and cancel.is_set():
        if resumed is not None:
            resumed.close()
        return "YAPILMADI — talimat değişti veya durduruldu."
    if not may_dispatch():
        if resumed is not None:
            parked = False
            if memo is not None and resumed.child.poll() is None:
                with _PAUSED_LOCK:
                    if not memo.get("closed"):
                        memo["paused"] = resumed
                        _ACTIVE_PAUSED.add(resumed)
                        parked = True
            if not parked:
                resumed.close()
        return "YAPILMADI — talimat değişti veya durduruldu."

    child = None
    stopping = threading.Event()
    surface_closed = threading.Event()
    keep_open = False
    try:
        if resumed is not None:
            child = resumed.child
            frames = resumed.frames
            stopping = resumed.stopping
            surface_closed = resumed.surface_closed
            counts = list(resumed.counts)
            score = list(resumed.score)
            fallback_steps = resumed.fallback_steps
            first = dict(resumed.first)
            prior_elapsed = resumed.elapsed
            pending = resumed.pending
            target_frames = sum(counts) + min(seconds * 60, resumed.remaining)
        else:
            frames = queue.Queue()
            counts = [0, 0, 0]
            score = [0, 0]
            fallback_steps = 0
            first = {}
            prior_elapsed = 0.0
            pending = None
            target_frames = seconds * 60
            child = subprocess.Popen(
                [str(_PY), "-I", str(_SURFACE), str(seed), "show" if show else "off"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            threading.Thread(target=_read, args=(child.stdout, frames, surface_closed, stopping), daemon=True).start()

        start = next_tick = time.monotonic()
        reason = "süre bitti, maç tamamlanmadı, yalnız ara skor"
        while True:
            if pending is not None:
                if _surface_stopped(frames, surface_closed):
                    reason = _STOP_REASON
                    if cancel is not None:
                        cancel.set()
                    break
                sample = pending
                pending = None
            else:
                line = frames.get(timeout=8)
                if not line:
                    if surface_closed.is_set():
                        reason = _STOP_REASON
                        if cancel is not None:
                            cancel.set()
                        break
                    raise OSError("surface closed")
                sample = json.loads(line)
            if sample is None:
                reason = _STOP_REASON
                if cancel is not None:
                    cancel.set()
                break
            points, score, done = sample
            if not sum(counts):
                start = next_tick = time.monotonic()
                first = points
            if done:
                reason = ("maç bitti" if max(score) >= 10 else "oyun süresi doldu, yalnız ara skor")
                break
            if sum(counts) >= target_frames:
                break
            prev_state = (dict(control.previous), control.losses, control.recoveries, control.lost)
            alternative = control.alternative if score[0] < score[1] else None
            action = control.decide(points, closing=alternative)
            next_tick = max(next_tick + 1/60, time.monotonic())
            time.sleep(max(0, next_tick - time.monotonic()))
            if surface_closed.is_set():
                _restore_control(control, prev_state)
                reason = _STOP_REASON
                if cancel is not None:
                    cancel.set()
                break
            if cancel and cancel.is_set():
                _restore_control(control, prev_state)
                reason = "durduruldu veya talimat değişti"
                break
            if not may_dispatch():
                _restore_control(control, prev_state)
                remaining = max(0, target_frames - sum(counts))
                elapsed = prior_elapsed + (time.monotonic() - start)
                if memo is not None and remaining > 0 and child.poll() is None:
                    paused = _PausedSession(
                        child=child, frames=frames, stopping=stopping, surface_closed=surface_closed,
                        pending=(points, list(score), done),
                        counts=list(counts), score=list(score), first=dict(first),
                        elapsed=elapsed, fallback_steps=fallback_steps, remaining=remaining,
                        control_state=prev_state)
                    with _PAUSED_LOCK:
                        if not memo.get("closed"):
                            memo["paused"] = paused
                            _ACTIVE_PAUSED.add(paused)
                            keep_open = True
                    if keep_open:
                        return (
                            f"Boing oturumu yeni talimat nedeniyle duraklatıldı (aynı maç açık). "
                            f"Oyun ödüllerine göre ara skor Lucy {score[0]} – rakip {score[1]}, "
                            f"kalan süre ~{remaining / 60:.1f} sn ({sum(counts)} kare, {elapsed:.2f} sn, "
                            f"yukarı/bekle/aşağı {counts}). "
                            "Yeni taktikle aynı maçtan devam etmek için visual_play'i yeni kurallarla çağır.")
                reason = "durduruldu veya talimat değişti"
                break
            try:
                child.stdin.write(f"{action}\n".encode())
                child.stdin.flush()
            except OSError:
                _restore_control(control, prev_state)
                if _surface_stopped(frames, surface_closed) or child.poll() is not None:
                    reason = _STOP_REASON
                    if cancel is not None:
                        cancel.set()
                    break
                raise
            counts[action+1] += 1
            fallback_steps += int(alternative is not None)
        elapsed = prior_elapsed + (time.monotonic() - start)
    finally:
        if not keep_open and child is not None:
            stopping.set()
            if child.poll() is None:
                child.kill()
                try:
                    child.wait(timeout=2)
                except subprocess.SubprocessError:
                    pass
            for stream in (getattr(child, "stdin", None), getattr(child, "stdout", None)):
                try:
                    if stream is not None:
                        stream.close()
                except OSError:
                    pass
    return _format_summary(reason, score, first, counts, elapsed, control, fallback_steps,
                           resumed=resumed is not None)


_default_play = _play


def _run(args, b):
    from core.turn.provenance import scope_memo
    from core.turn.visual_control import AxisControl, Rule

    try:
        seconds = args["seconds"]
        if type(seconds) is not int or not 1 <= seconds <= 100:
            raise ValueError
        targets = ("orb", "center", "self")
        control = AxisControl("orb", *(Rule.parse(args[key], targets)
                                       for key in ("closing", "departing")), step=6)
        if args.get("behind") is not None:
            control.alternative = Rule.parse(args["behind"], targets)
    except (KeyError, TypeError, ValueError):
        return "YAPILMADI — süre ve iki geçerli hareket kuralı gerekli."
    if not KOSUL() or not _LOCK.acquire(blocking=False):
        return "YAPILMADI — Boing kurulu değil veya bir oyun zaten sürüyor."
    memo = None
    paused = None
    try:
        memo = scope_memo("visual_play.session", dict)
        if memo is not None:
            with _PAUSED_LOCK:
                if memo.get("closed"):
                    return "YAPILMADI — talimat değişti veya durduruldu."
                paused = memo.pop("paused", None)
                if paused is not None:
                    _ACTIVE_PAUSED.discard(paused)
        if paused is None and memo is not None and "result" in memo:
            return "Yeni maç açılmadı. Bu isteğin oturum sonucu: " + memo["result"]
        cancel = getattr(b, "cancel_event", None)
        seed = secrets.randbits(32)
        show = os.getenv("LUCY_BOING_HEADLESS") != "1"
        if _play is _default_play:
            result = _play(control, seconds, cancel, seed, show, memo=memo, resumed=paused)
        else:
            if paused is not None:
                paused.close()
            result = _play(control, seconds, cancel, seed, show)
        if memo is not None and not result.startswith("YAPILMADI"):
            with _PAUSED_LOCK:
                if "paused" not in memo:
                    memo["result"] = result
        return result
    except (OSError, ValueError, queue.Empty, subprocess.SubprocessError):
        close_paused_session(memo, close_turn=False)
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
                "lead hızla kaç kare ileri bakılacağı. Gerideyken closing yerine farklı bir taktik vermek için "
                "behind kullan. Her istekte tek oturum; talimat değişikliğiyle duraklatılan maç aynı skorla sürer. "
                "Süre dolunca ara skoru söyle, maç zaferi ilan etme. Sadece Boing için."),
         sema={"type": "object", "properties": {"closing": _RULE, "departing": _RULE, "behind": _RULE,
               "seconds": {"type": "integer", "minimum": 1, "maximum": 100}},
               "required": ["closing", "departing", "seconds"]}),
)
