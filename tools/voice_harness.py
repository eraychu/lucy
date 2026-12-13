"""Voice harness: drive a copy's REAL voice path (VAD, Groq STT, understanding, reply, TTS, barge-in, sleep hearing) with
synthesized Turkish WAVs through the dev fake microphone (`voice/fake_mic.py`), without a live mic.

  python tools/voice_harness.py make             # synthesize the WAVs (Windows OneCore tr-TR voice, offline)
  python tools/voice_harness.py check            # safety gate only (idle, games, test suite, running Lucy)
  python tools/voice_harness.py run              # gate, start a --dev --fakemic copy, run the scenario, stop, report
  python tools/voice_harness.py analyze RUN.json # re-read a run's copy logs into the metrics

The copy is silent (JARVIS_SILENT_OUTPUT): clips are synthesized and "played" as zeros with real timing, so latency
first_audio_at_ms is "end of speech -> first clip started". WAVs and run results live under logs/voice_harness/.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT = ROOT / "logs" / "voice_harness"
WAVS = OUT / "wavs"
IDLE_MIN_SEC = 120.0
GAMES = ("valorant", "league of legends", "leagueclient")   # the game / its client; the Riot launcher alone is not a game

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
    lst.write_text("\n".join(f"{k}|{v}" for k, v in {**ADDRESSED, **OVERHEARD}.items()), encoding="utf-8")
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
    def __init__(self) -> None:
        from tools import lucy_drive
        self.d = lucy_drive
        self.t_start = time.time()
        self.events: list = []
        self.suite_waits: list = []

    def guard(self, step: str) -> None:
        b = [x for x in blockers() if not x.startswith("Lucy running")]
        if b and all(x.startswith("test suite") for x in b):
            # another session's suite would skew latency: hold the scenario between steps until it ends (bounded)
            t0 = time.time()
            while b and all(x.startswith("test suite") for x in b) and time.time() - t0 < 1500:
                time.sleep(15)
                b = [x for x in blockers() if not x.startswith("Lucy running")]
            self.suite_waits.append({"step": step, "sec": round(time.time() - t0)})
        if b:
            raise Abort(f"{step}: {b}")
        if idle_sec() < (time.time() - self.t_start) - 3:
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


def run() -> int:
    if not check():
        print("refuse: safety gate (need idle >= 120 s, no game, no test suite, no running Lucy)")
        return 3
    if not (WAVS / "oh10.wav").exists():
        make()
    os.environ["JARVIS_LLM_BRAIN"] = "claude"
    os.environ["JARVIS_OZERKLIK_ENABLED"] = "1"
    os.environ["JARVIS_TASK_ENGINE_ENABLED"] = "1"
    vol0, wins0 = volume(), folder_windows()
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    r = Runner()
    res: dict = {"started": stamp, "volume_before": vol0}
    from tools import lucy_drive
    try:
        lucy_drive.start(dev=True, fakemic=True)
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
        lucy_drive.stop()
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


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "make":
        make()
    elif cmd == "check":
        sys.exit(0 if check() else 3)
    elif cmd == "run":
        sys.exit(run())
    elif cmd == "analyze":
        analyze(sys.argv[2])
    else:
        print(__doc__)
