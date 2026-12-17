"""Voice harness: drive a copy's REAL voice path (VAD, Groq STT, understanding, reply, TTS, barge-in, sleep hearing) with
synthesized Turkish WAVs through the dev fake microphone (`voice/fake_mic.py`), without a live mic.

  python tools/voice_harness.py make             # synthesize the WAVs (Windows OneCore tr-TR voice, offline)
  python tools/voice_harness.py check            # safety gate only (idle, games, test suite, running Lucy)
  python tools/voice_harness.py run              # gate, start a --dev --fakemic copy, run the scenario, stop, report
  python tools/voice_harness.py outcomes        # Calculator, Notepad and chat with independent checks
  python tools/voice_harness.py outcomes --offline [WAV]  # local fixture, mock brain and tool
  python tools/voice_harness.py analyze RUN.json # re-read a run's copy logs into the metrics

The copy is silent (JARVIS_SILENT_OUTPUT): clips are synthesized and "played" as zeros with real timing, so latency
first_audio_at_ms is "end of speech -> first clip started". WAVs and run results live under logs/voice_harness/.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import wave
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT = ROOT / "logs" / "voice_harness"
WAVS = OUT / "wavs"
IDLE_MIN_SEC = 120.0
GAMES = ("valorant", "league of legends", "leagueclient")   # the game / its client; the Riot launcher alone is not a game
PROVIDER_ENV = "JARVIS_ALLOWED_PROVIDERS"
POLL_SEC = 0.35
NOTE_TEXT = "Ses ölçümü tamamlandı"
OUTCOME_LINES = {
    "calculator": "Lusi, Hesap Makinesi'nde otuz yedi çarpı on iki işlemini yap ve sonucu ekranda bırak.",
    "notepad": "Lusi, Not Defteri'nde açık olan dosyanın sonuna yeni satırda Ses ölçümü tamamlandı yaz ve kaydet.",
    "chat": "Lusi, yalnızca merhaba de.",
}

ADDRESSED = {
    # "Lusi," (Turkish spelling + pause): the OneCore tr-TR voice slurs "Lucy" into the next word otherwise
    "chat_naber": "Lusi, naber?",
    "chat_gun": "Lusi, bugün günün nasıl geçti?",
    "tool_ekran": "Lusi, ekranda ne var?",
    "tool_ses": "Lusi, sesi biraz kısar mısın?",
    "tool_klasor": "Lusi, masaüstündeki klasörü aç.",
    "long_anlat": "Lusi, bana yıldızların nasıl oluştuğunu biraz uzun anlatır mısın?",
    "barge_dur": "Dur bi saniye.",
    "wake_lucy": "Lusi, uyan, buradayım.",
}
OVERHEARD = {
    "oh01": "Abi dün akşam maçı kaybettik ya, son raundda herkes dağıldı.",
    "oh02": "Sen bu akşam girecek misin, saat dokuz gibi açarım.",
    "oh03": "O haritada hep ortadan geliyorlar, biraz daha geride bekle.",
    "oh04": "Yeni çıkan karakter bence çok güçlü, kesin nerf yer.",
    "oh05": "Kulaklığım bozuldu galiba, sesin gidip geliyor.",
    "oh06": "Tamam tamam, ben sağ taraftan dönerim sen bombayı kur.",
    "oh07": "Rank atlamama iki maç kaldı, bu hafta hallederim.",
    "oh08": "Annem çağırıyor, beş dakikaya dönüyorum.",
    "oh09": "Şu silahı almak için para biriktiriyorum, çok pahalı.",
    "oh10": "Dün gece yayında adam tek başına beşini birden indirdi.",
}

_TTS_PS = r"""param([string]$ListFile, [string]$OutDir)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.DataReader,Windows.Storage.Streams,ContentType=WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
$s = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
$v = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.Language -eq 'tr-TR' } | Select-Object -First 1
if (-not $v) { Write-Error 'no tr-TR voice'; exit 2 }
$s.Voice = $v
Get-Content -Encoding UTF8 $ListFile | ForEach-Object {
  $parts = $_ -split '\|', 2
  if ($parts.Count -lt 2) { return }
  $stream = Await ($s.SynthesizeTextToStreamAsync($parts[1])) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
  $size = [uint32]$stream.Size
  $reader = New-Object Windows.Storage.Streams.DataReader($stream.GetInputStreamAt(0))
  $null = Await ($reader.LoadAsync($size)) ([uint32])
  $bytes = New-Object byte[] $size
  $reader.ReadBytes($bytes)
  [IO.File]::WriteAllBytes((Join-Path $OutDir ($parts[0] + '.wav')), $bytes)
  Write-Output ("ok " + $parts[0])
}
"""

_VOL_PS = r"""param([string]$Set)
Add-Type -TypeDefinition @"
using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume { int f(); int g(); int h(); int i(); int SetMasterVolumeLevelScalar(float l, System.Guid c); int j(); int GetMasterVolumeLevelScalar(out float l); }
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice { int Activate(ref System.Guid id, int ctx, int p, out IAudioEndpointVolume v); }
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator { int f(); int GetDefaultAudioEndpoint(int flow, int role, out IMMDevice d); }
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDE { }
public class VhVol {
  static IAudioEndpointVolume V() { var e = new MMDE() as IMMDeviceEnumerator; IMMDevice d; Marshal.ThrowExceptionForHR(e.GetDefaultAudioEndpoint(0, 1, out d)); IAudioEndpointVolume v; var g = typeof(IAudioEndpointVolume).GUID; Marshal.ThrowExceptionForHR(d.Activate(ref g, 23, 0, out v)); return v; }
  public static float Get() { float l; Marshal.ThrowExceptionForHR(V().GetMasterVolumeLevelScalar(out l)); return l; }
  public static void Set(float l) { Marshal.ThrowExceptionForHR(V().SetMasterVolumeLevelScalar(l, System.Guid.Empty)); }
}
"@
if ($Set) { [VhVol]::Set([float]$Set) }
[VhVol]::Get()
"""


# ---------------------------------------------------------------- pure helpers (unit-tested)
def pct(vals: list, p: float):
    """Nearest-rank percentile (None for no data)."""
    v = sorted(x for x in vals if x is not None)
    if not v:
        return None
    k = max(0, min(len(v) - 1, int(round(p * (len(v) - 1)))))
    return v[k]


_BARGE_RE = re.compile(r"\[BARGE-IN\] ses kesildi .{0,3}=(\d+) ms")


def summarize(rows: list, lines: list) -> dict:
    """Metrics from a copy's latency rows (src=voice) and its system.log lines."""
    voice = [r for r in rows if r.get("src") == "voice"]
    out: dict = {"voice_turns": len(voice)}
    for lane in ("chat", "tool"):
        fa = [r.get("first_audio_at_ms") for r in voice if r.get("lane") == lane and r.get("first_audio_at_ms")]
        out[lane] = {"n": len(fa), "p50": pct(fa, 0.5), "p90": pct(fa, 0.9),
                     "stt_done_p50": pct([r.get("stt_done_at_ms") for r in voice if r.get("lane") == lane], 0.5)}
    out["notes"] = sorted({str(r.get("note")) for r in voice if r.get("note")})
    out["barge_cut_ms"] = [int(m.group(1)) for ln in lines for m in [_BARGE_RE.search(ln)] if m]
    out["exceptions"] = [ln[:240] for ln in lines if ("Traceback" in ln or " ERROR " in ln or "[ERROR]" in ln
                                                       or "Exception" in ln)][:40]
    out["sleep_events"] = [ln[:200] for ln in lines if "[UYKU]" in ln or "[Uyandı]" in ln or "[Uyku modu" in ln]
    return out


# ---------------------------------------------------------------- safety
def idle_sec() -> float:
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    li = LASTINPUTINFO()
    li.cbSize = ctypes.sizeof(li)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li))
    return (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000.0


def blockers() -> list:
    import psutil
    found = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            name = (p.info.get("name") or "").lower()
            cmd = " ".join(p.info.get("cmdline") or [])
        except (psutil.Error, OSError):
            continue
        if any(g in name for g in GAMES):
            found.append(f"game: {name}")
        args = p.info.get("cmdline") or []
        if any(str(a).replace("\\", "/").endswith("run_all.py") for a in args) and p.info["pid"] != os.getpid():
            found.append(f"test suite: pid {p.info['pid']}")
        if "run_jarvis3d.py" in cmd:
            found.append(f"Lucy running: pid {p.info['pid']}")
    return found


def check() -> bool:
    b, i = blockers(), idle_sec()
    print(f"idle {i:.0f}s; blockers: {b or 'none'}")
    return not b and i >= IDLE_MIN_SEC


# ---------------------------------------------------------------- WAVs
def make() -> None:
    WAVS.mkdir(parents=True, exist_ok=True)
    lst, ps = OUT / "lines.txt", OUT / "tts.ps1"
    lst.write_text("\n".join(f"{k}|{v}" for k, v in {**ADDRESSED, **OVERHEARD, **OUTCOME_LINES}.items()),
                   encoding="utf-8")
    ps.write_text(_TTS_PS, encoding="utf-8-sig")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps), str(lst), str(WAVS)],
                       capture_output=True, text=True, check=False)
    print(r.stdout.strip()[-800:], r.stderr.strip()[-800:])


def volume(set_to: float | None = None) -> float | None:
    ps = OUT / "vol.ps1"
    OUT.mkdir(parents=True, exist_ok=True)
    ps.write_text(_VOL_PS, encoding="utf-8-sig")
    args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps)]
    if set_to is not None:
        args.append(f"{set_to:.4f}")
    r = subprocess.run(args, capture_output=True, text=True, check=False)
    try:
        return float(r.stdout.strip().splitlines()[-1].replace(",", "."))
    except (ValueError, IndexError):
        return None


def folder_windows() -> set:
    """Visible Explorer folder windows (hwnd set)."""
    user32 = ctypes.windll.user32
    found: set = set()
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, _l):
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, buf, 64)
        if buf.value == "CabinetWClass" and user32.IsWindowVisible(hwnd):
            found.add(int(hwnd))
        return True
    user32.EnumWindows(proto(cb), 0)
    return found


# ---------------------------------------------------------------- run
class Abort(RuntimeError):
    pass


class Runner:
    def __init__(self, computer_use: bool = False) -> None:
        from tools import lucy_drive
        self.d = lucy_drive
        self.t_start = time.time()
        self.events: list = []
        self.suite_waits: list = []
        self.computer_use = computer_use
        self.pid: int | None = None

    def _blockers(self) -> list:
        return [b for b in blockers() if self.pid is None or b != f"Lucy running: pid {self.pid}"]

    def guard(self, step: str) -> None:
        b = self._blockers()
        if b and all(x.startswith("test suite") for x in b):
            # another session's suite would skew latency: hold the scenario between steps until it ends (bounded)
            t0 = time.time()
            while b and all(x.startswith("test suite") for x in b) and time.time() - t0 < 1500:
                time.sleep(15)
                b = self._blockers()
            self.suite_waits.append({"step": step, "sec": round(time.time() - t0)})
        if b:
            raise Abort(f"{step}: {b}")
        # GetLastInputInfo also counts Lucy's SendInput. The desktop driver
        # keeps its own physical-input collision guard in computer-use mode.
        if not self.computer_use and idle_sec() < (time.time() - self.t_start) - 3:
            raise Abort(f"{step}: keyboard/mouse input during the run (idle {idle_sec():.0f}s)")

    def act(self, action: str, args: dict | None = None) -> dict:
        return self.d.act(action, args or {})

    def speaking(self) -> bool:
        return bool((self.act("mic_state").get("detail") or {}).get("speaking"))

    def asleep(self):
        try:
            return json.loads(self.d._http("/api/lucy/listening")).get("uyuyor")
        except (OSError, ValueError):
            return None

    def push(self, name: str, step: str) -> dict:
        self.guard(step)
        self.act("presence_hold", {"ttl": 120})
        asleep_before = self.asleep()
        res = self.act("mic_wav", {"path": str(WAVS / f"{name}.wav")})
        if not res.get("ok"):
            raise Abort(f"mic_wav {name}: {res}")
        item = res["detail"]
        ev = {"step": step, "wav": name, "id": item["id"], "sec": item["sec"], "pushed": time.time(),
              "asleep_before": asleep_before}
        self.events.append(ev)
        time.sleep(item["sec"] + item.get("queued_ahead_sec", 0))
        return ev

    def settle(self, max_sec: float = 60.0, quiet_sec: float = 4.0) -> None:
        """Wait until she has not spoken for quiet_sec (or max_sec)."""
        t0, quiet_from = time.time(), time.time()
        while time.time() - t0 < max_sec:
            if self.speaking():
                quiet_from = time.time()
            elif time.time() - quiet_from >= quiet_sec and time.time() - t0 >= quiet_sec + 2:
                return
            time.sleep(0.5)

    def wait_for(self, pred, max_sec: float, step: str) -> bool:
        t0 = time.time()
        while time.time() - t0 < max_sec:
            self.guard(step)
            if pred():
                return True
            time.sleep(1.0)
        return False


def _log_dir() -> Path:
    from tools import lucy_drive
    return Path(lucy_drive._load().get("log_dir") or ROOT / "logs")


def _live_lock() -> bool:
    value = os.getenv(PROVIDER_ENV, "")
    providers = {name.strip().lower() for name in value.split(",") if name.strip()}
    if not providers or "mock" in providers:
        print(f"Canlı ölçüm için {PROVIDER_ENV} gerekli. Çevrimdışı ölçüm için --offline kullan.")
        return False
    return True


def run() -> int:
    if not _live_lock():
        return 3
    if not check():
        print("refuse: safety gate (need idle >= 120 s, no game, no test suite, no running Lucy)")
        return 3
    if not (WAVS / "oh10.wav").exists():
        make()
    os.environ["JARVIS_OZERKLIK_ENABLED"] = "1"
    os.environ["JARVIS_TASK_ENGINE_ENABLED"] = "1"
    vol0, wins0 = volume(), folder_windows()
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    r = Runner()
    res: dict = {"started": stamp, "volume_before": vol0}
    from tools import lucy_drive
    try:
        r.pid = lucy_drive.start(dev=True, fakemic=True)
        st = r.act("mic_state")
        if not (st.get("ok") and st["detail"].get("installed")):
            raise Abort(f"fake mic not installed: {st}")
        # 1) chat + tool lanes, each turn settled before the next
        for name in ("chat_naber", "chat_gun", "tool_ekran", "tool_ses", "tool_klasor", "chat_naber"):
            r.push(name, "lanes")
            r.settle(90)
        # 2) barge-in: a long answer, "dur bi saniye" ~2.5 s after her voice starts
        r.push("long_anlat", "barge")
        if r.wait_for(r.speaking, 60, "barge"):
            time.sleep(2.5)
            ev = r.push("barge_dur", "barge")
            t_end = time.time()
            stop_at = None
            while time.time() - t_end < 15:
                if not r.speaking():
                    stop_at = time.time()
                    break
                time.sleep(0.1)
            ev["speaking_after_dur_sec"] = None if stop_at is None else round(stop_at - t_end, 2)
        r.settle(60)
        # 3) overheard while awake
        for k in OVERHEARD:
            r.push(k, "overheard_awake")
            time.sleep(3.0)
        r.settle(60)
        # 4) asleep on request (the page button): nameless lines are dropped; then her name wakes her
        lucy_drive._http("/api/lucy/listening", {"uyu": True})
        r.wait_for(lambda: r.asleep() is True, 10, "sleep_req")
        for k in OVERHEARD:
            ev = r.push(k, "overheard_sleep_requested")
            time.sleep(3.0)
            ev["asleep_after"] = r.asleep()
        r.push("wake_lucy", "wake")
        r.settle(60)
        # 5) idle sleep (nobody asked): wait for it, then nameless lines go to understanding
        got = r.wait_for(lambda: r.asleep() is True, 330, "idle_sleep")
        res["idle_sleep_reached"] = got
        if got:
            for k in OVERHEARD:
                ev = r.push(k, "overheard_idle_sleep")
                time.sleep(4.0)
                ev["asleep_after"] = r.asleep()
                if ev["asleep_after"] is False:   # woke: let her finish, then wait for sleep again (bounded)
                    r.settle(60)
                    ev["slept_again"] = r.wait_for(lambda: r.asleep() is True, 200, "idle_sleep")
        r.settle(30)
        res["fake_mic"] = r.act("mic_state").get("detail")
    except Abort as exc:
        res["aborted"] = str(exc)
        print(f"ABORT: {exc}")
    finally:
        if r.pid is not None:
            lucy_drive.stop(r.pid)
        time.sleep(2)
        closed = []
        for h in folder_windows() - wins0:
            ctypes.windll.user32.PostMessageW(h, 0x0010, 0, 0)   # WM_CLOSE
            closed.append(h)
        res["closed_folder_windows"] = len(closed)
        vol1 = volume()
        res["volume_after"] = vol1
        if vol0 is not None and vol1 is not None and abs(vol1 - vol0) > 0.005:
            res["volume_restored"] = volume(vol0)
    res["events"] = r.events
    res["suite_waits"] = r.suite_waits
    res["log_dir"] = str(_log_dir())
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"run-{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(path)
    analyze(path)
    return 0


def analyze(path) -> dict:
    res = json.loads(Path(path).read_text(encoding="utf-8"))
    log_dir = Path(res["log_dir"])
    rows = []
    for p in sorted(log_dir.glob("latency_*.jsonl")):
        for ln in p.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(ln))
            except ValueError:
                continue
    lines = []
    for n in range(9, 0, -1):
        p = log_dir / f"system.log.{n}"
        if p.exists():
            lines += p.read_text(encoding="utf-8", errors="replace").splitlines()
    if (log_dir / "system.log").exists():
        lines += (log_dir / "system.log").read_text(encoding="utf-8", errors="replace").splitlines()
    m = summarize(rows, lines)
    m["heard"] = [ln[:200] for ln in lines if "ERAY (SES) >" in ln]
    m["lucy"] = [ln[:200] for ln in lines if "LUCY >" in ln]
    m["canli_soz"] = sum(1 for ln in lines if "canli_soz" in ln)
    print(json.dumps({k: v for k, v in m.items()}, ensure_ascii=False, indent=1)[:12000])
    return m


MILESTONES = ("stt_done", "anlam_done", "first_audio", "answer_audio", "verified_outcome")
DESKTOP_TOOLS = frozenset({"ekranda_yap", "open_app", "launch_app", "run_powershell", "run_cmd",
                           "write_file", "edit_file", "append_file", "open_file", "open_path"})


def outcome_summary(rows: list[dict]) -> dict:
    n = len(rows)
    verified = sum(row.get("verified_outcome_at_ms") is not None for row in rows)
    metrics = {}
    for name in MILESTONES:
        values = [row[f"{name}_at_ms"] for row in rows if row.get(f"{name}_at_ms") is not None]
        metrics[name] = {"n": len(values), "p50_ms": pct(values, 0.50), "p95_ms": pct(values, 0.95)}
    return {"trials": n, "verified": verified, "verified_rate": verified / n if n else 0.0,
            "timeouts": sum(row["timed_out"] for row in rows), "empty_stt": sum(row["empty_stt"] for row in rows),
            "latency": metrics}


def measure_outcome(case: str, item: dict, read_state, verify, record_verified, timeout: float) -> dict:
    """Poll the isolated copy and the independent observer. Both processes use the same monotonic clock."""
    turn_id = item["turn_id"]
    deadline = time.monotonic() + timeout
    trial = {"case": case, "voice_turn_id": turn_id, "timed_out": False, "empty_stt": False}
    verified = False
    while time.monotonic() < deadline:
        state = read_state(turn_id)
        clip = next((h for h in state.get("history", ()) if h["turn_id"] == turn_id), {})
        turn = state.get("turn") or {}
        t0 = clip.get("speech_end_mono")
        trial.update(turn)
        trial["speech_end_mono"] = t0
        if clip.get("stt_done_mono") is not None and t0 is not None and "stt_done_at_ms" not in turn:
            trial["stt_done_at_ms"] = round((clip["stt_done_mono"] - t0) * 1000)
        if clip.get("stt_empty"):
            trial["empty_stt"] = True
            return trial
        ready = ((turn.get("answer_done_at_ms") is not None and turn.get("answer_audio_at_ms") is not None)
                 if case == "chat" else not DESKTOP_TOOLS.isdisjoint(state.get("tools", ())))
        if t0 is not None and ready and not verified:
            ok, detail = verify(state)
            trial["check_detail"] = detail
            if ok is True:
                at = time.monotonic()
                if record_verified(turn_id, at):
                    verified = True
                    trial["verified_outcome_at_ms"] = round((at - t0) * 1000)
        if verified and all(trial.get(f"{milestone}_at_ms") is not None for milestone in MILESTONES):
            return trial
        time.sleep(min(POLL_SEC, max(0.0, deadline - time.monotonic())))
    trial["timed_out"] = True
    return trial


class CalculatorCheck:
    """One in-flight UIA read per run, so a stuck COM query cannot block polling or spawn a thread every tick."""

    def __init__(self):
        self.worker: threading.Thread | None = None
        self.result: str | None = None

    def __call__(self, _state):
        from tools import computer_eval as ce

        if self.worker is not None and self.worker.is_alive():
            return None, "Hesap Makinesi okunuyor"
        ready = ce.calc_has(self.result, "444")
        if ready[0]:
            return ready

        def read():
            self.result = None
            try:
                windows = ce._windows("calc")
                if len(windows) == 1:
                    self.result = ce.calc_target_display(windows[0][0])
            except Exception:  # noqa: BLE001 - a hung or unavailable UIA provider is an inconclusive observation
                return

        self.worker = threading.Thread(target=read, daemon=True, name="voice-calc-check")
        self.worker.start()
        return ready


def _chat_check(state):
    from tools.computer_eval import Ctx, c_answer_has

    ctx = Ctx(None, {}, time.time())
    ctx.answer = state.get("answer", "")
    return c_answer_has(ctx, r"^\s*merhaba[.!?]*\s*$")


def run_outcomes(repeat: int, timeout: float) -> int:
    from tools import computer_eval as ce, lucy_drive

    if not _live_lock() or not check():
        return 3
    if ce._windows("calc") or ce._windows("notepad"):
        print("Ölçüm için Hesap Makinesi ve Not Defteri kapalı olmalı.")
        return 3
    if not all((WAVS / f"{case}.wav").is_file() for case in OUTCOME_LINES):
        make()
    OUT.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="outcomes-", dir=OUT))
    rows: list[dict] = []
    runner = Runner(computer_use=True)
    report = {"mode": "live", "rows": rows}
    owned_windows = set()

    def read_state(turn_id):
        runner.guard("sonuç kontrolü")
        return runner.act("mic_state", {"turn_id": turn_id}).get("detail") or {}

    def record_verified(turn_id, at):
        return runner.act("mic_verified", {"turn_id": turn_id, "at_mono": at}).get("ok", False)

    try:
        runner.pid = lucy_drive.start(dev=True, fakemic=True)
        if not read_state("").get("installed"):
            raise Abort("Sahte mikrofon açık değil.")
        calculator = CalculatorCheck()
        for repetition in range(repeat):
            for case in OUTCOME_LINES:
                runner.guard(case)
                if case == "calculator":
                    if ce._windows("calc"):
                        raise Abort("Hesap Makinesi yeni ölçüm için boş değil.")
                    if calculator.worker and calculator.worker.is_alive():
                        raise Abort("Hesap Makinesi okuması takıldı.")
                    calculator.result = None
                    verify = calculator
                elif case == "notepad":
                    if ce._windows("notepad"):
                        raise Abort("Not Defteri yeni ölçüm için boş değil.")
                    note_path = run_dir / f"lucy_voice_note_{repetition + 1}.txt"
                    note_path.write_text("Sesli ölçüm başlangıcı.\n", encoding="utf-8")
                    error = ce.do_setup(ce.Ctx(None, {}, time.time()), ("launch", "notepad", note_path))
                    if error:
                        raise Abort(error)
                    owned_windows.update(hwnd for hwnd, title, _ in ce._windows("notepad") if note_path.stem in title)
                    verify = lambda _state, path=note_path: ce.file_has(
                        path, ["Sesli ölçüm başlangıcı.\n" + NOTE_TEXT])
                else:
                    verify = _chat_check
                runner.act("presence_hold", {"ttl": 120})
                pushed = runner.act("mic_wav", {"path": str(WAVS / f"{case}.wav")})
                if not pushed.get("ok"):
                    raise Abort(str(pushed.get("detail")))
                rows.append(measure_outcome(case, pushed["detail"], read_state, verify, record_verified, timeout))
                if case == "calculator":
                    owned_windows.update(hwnd for hwnd, _title, _process in ce._windows("calc"))
                if rows[-1]["timed_out"]:
                    raise Abort(f"{case}: süre doldu")
                runner.settle(quiet_sec=1.0)
                if case != "chat":
                    for hwnd in owned_windows:
                        ce._user32().PostMessageW(hwnd, 0x0010, 0, 0)
                    if not runner.wait_for(lambda: not any(ce._windows(app) for app in ("calc", "notepad")), 5, case):
                        raise Abort(f"{case}: ölçüm penceresi kapanmadı.")
                    owned_windows.clear()
    except Abort as exc:
        report["aborted"] = str(exc)
    finally:
        if runner.pid is not None:
            lucy_drive.stop(runner.pid)
        # The note can have unsaved changes after a timeout. Keep it available for inspection.
        report["summary"] = outcome_summary(rows)
        report_path = run_dir / "report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(report_path)
        print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 3 if report.get("aborted") else int(report["summary"]["verified"] != len(rows))


@contextmanager
def _mock_provider_lock():
    previous = os.environ.get(PROVIDER_ENV)
    os.environ[PROVIDER_ENV] = "mock"
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(PROVIDER_ENV, None)
        else:
            os.environ[PROVIDER_ENV] = previous


def run_offline(wav_path: Path | None = None) -> dict:
    """Drive the same observer with a local WAV, stub transcription/brain and a real disk readback."""
    from core import latency
    from tools import computer_eval as ce
    from voice import fake_mic

    with _mock_provider_lock(), tempfile.TemporaryDirectory(prefix="lucy-voice-") as tmp:
        root = Path(tmp)
        if wav_path is None:
            wav_path = root / "fixture.wav"
            with wave.open(str(wav_path), "wb") as wav:
                wav.setparams((1, 2, fake_mic.SAMPLE_RATE, 0, "NONE", "not compressed"))
                wav.writeframes(b"\x00\x20\x00\xe0" * 3200 + b"\0\0" * 4800)
        feed = fake_mic._Feed()
        item = feed.push(fake_mic.load_wav(wav_path), wav_path.stem)
        while feed.snapshot()["queued_sec"]:
            feed.next_frame()
        clip = feed.snapshot()["history"][0]
        steps = []
        note_path = root / "note.txt"
        note_path.write_text("Fixture\n", encoding="utf-8")
        turn_id = item["turn_id"]
        if clip["speech_end_mono"] is not None:
            latency.turn_start(at=clip["speech_end_mono"], src="voice", turn_id=turn_id, persist=False)
            feed.note_stt(turn_id, OUTCOME_LINES["notepad"])
            latency.mark_once("stt_done")
            latency.mark_once("anlam_done")
            latency.audio_started(turn_id=turn_id, kind="status")
            steps.append("ekranda_yap")
            with note_path.open("a", encoding="utf-8") as note:
                note.write(NOTE_TEXT + "\n")
            latency.audio_started(turn_id=turn_id, kind="answer")
            latency.finish()

        def read_state(key):
            return {**feed.snapshot(), "tools": steps, "turn": latency.turn_snapshot(key)}

        rows = [measure_outcome("notepad", item, read_state, lambda _: ce.file_has(note_path, ["Fixture\n", NOTE_TEXT]),
                                latency.verified_outcome, timeout=1.0)]
        return {"mode": "mock", "rows": rows, "summary": outcome_summary(rows)}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "make":
        make()
    elif cmd == "check":
        sys.exit(0 if check() else 3)
    elif cmd == "run" and "--offline" not in sys.argv:
        sys.exit(run())
    elif cmd == "analyze":
        analyze(sys.argv[2])
    elif cmd == "outcomes" or (cmd == "run" and "--offline" in sys.argv):
        parser = argparse.ArgumentParser()
        parser.add_argument("--offline", action="store_true")
        parser.add_argument("wav", nargs="?", type=Path)
        parser.add_argument("--repeat", type=int, default=1)
        parser.add_argument("--timeout", type=float, default=90.0)
        args = parser.parse_args(sys.argv[2:])
        if args.repeat < 1 or args.timeout <= 0 or (args.wav and not args.offline):
            parser.error("positive repeat and timeout required; a custom WAV requires --offline")
        if args.offline:
            result = run_offline(args.wav)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            sys.exit(0 if result["summary"]["verified"] == len(result["rows"]) else 1)
        sys.exit(run_outcomes(args.repeat, args.timeout))
    else:
        print(__doc__)
