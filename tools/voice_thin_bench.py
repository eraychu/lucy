"""One isolated Turkish WAV through run_voice_mode. Windows TTS, silent mixer, Deploy 1214 only.

Run in a fresh process with python -m tools.voice_thin_bench --run [--correct | --interrupt | --chat | --aside].
The second WAV arrives during planning or playback respectively. No server, desktop input,
real microphone, data seed or cloud TTS. Times include the local synthesizer's process startup.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from uuid import uuid4


def synth(folder, text):
    from tools.voice_harness import _TTS_PS
    key = uuid4().hex
    script = folder / (key + ".ps1")
    script.write_text(_TTS_PS, encoding="utf-8-sig")
    lines = folder / (key + ".txt")
    lines.write_text(key + "|" + " ".join(text.splitlines()), encoding="utf-8")
    subprocess.run(["powershell", "-NoProfile", "-File", str(script), str(lines), str(folder)],
                   check=True, timeout=20, capture_output=True)
    return folder / (key + ".wav")


def run(correct=False, interrupt=False, chat=False, aside=False):
    root = Path(tempfile.mkdtemp(prefix="lucy_voice_wav_"))
    from tools import intel_eval, latency_pair, voice_harness, work_eval
    if voice_harness.blockers():
        raise RuntimeError("game, test suite or live Lucy running")
    env = os.environ
    env.update(JARVIS_DATA_ROOT=str(root), JARVIS_LOG_DIR=str(root / "logs"),
               JARVIS_DB_PATH=str(root / "jarvis.db"), JARVIS_API_TOKEN_FILE=str(root / "api_token.txt"),
               JARVIS_FAKE_MIC="1", JARVIS_DEV_API="1", JARVIS_SILENT_OUTPUT="1",
               JARVIS_ALLOWED_PROVIDERS="deploy", JARVIS_HANDS_PREREAD="0",
               HF_HUB_OFFLINE="1", SDL_AUDIODRIVER="dummy")
    for key in latency_pair.MODEL_ENVS:
        env[key] = latency_pair.DEPLOY_BRAIN
    home = work_eval._prepare_home(root)
    desktop = home / "Masaustu"
    from voice import fake_mic
    if not fake_mic.install():
        raise RuntimeError("fake microphone unavailable")
    from voice import listener, speaker
    if listener.sd.InputStream is not fake_mic.FakeInputStream:
        raise RuntimeError("unexpected audio input")
    listener.GROQ_API_KEY = ""
    listener.default_context_hint = lambda: ""
    speaker.TTS_PROVIDER = "fish"  # no Cartesia warm-up
    speaker.JarvisSpeaker._synthesize_bytes = lambda self, text, stop: synth(root, text).read_bytes()
    from core import brain, llm_gateway, latency, narration, understanding, inner_monologue
    from core.mind import self_loop
    from perception import omni_watch
    from soul import safety_shield
    from mind import dialog_loop as loop

    if llm_gateway.allowed_providers() != {"deploy"} or not llm_gateway.has_keys("deploy"):
        raise RuntimeError("Deploy unavailable")
    llm_gateway.build_chain = lambda purpose, model=None: [("deploy", latency_pair.DEPLOY_MODEL)]
    intel_eval._install_guards(root)

    def refuse(name, args, scratch):
        if name not in {"write_file", "read_file", "list_dir"}:
            return "isolated file trial"
        return work_eval._work_refusal(name, args, scratch)

    intel_eval._tool_refusal = refuse
    loop._audio_mode = lambda: True
    loop._start_process_ring = loop._start_task_engine = loop._bind_watch_reactor = lambda *a: None
    loop._after_greeting = self_loop.acilis = lambda: None
    loop.pop_remote_command = lambda: None
    omni_watch.start = lambda **kw: True
    inner_monologue.start = safety_shield.start_global_killswitch = lambda *a, **kw: None
    phrase = "Lusi, masaüstünde bir metin dosyası oluştur. İçine sadece mavi kalem yaz."
    if chat:
        phrase = "Lusi, nasılsın?"
    if aside:
        phrase = "Ali, sen pencereyi açar mısın? Ben birazdan geliyorum."
    audio = fake_mic.load_wav(synth(root, phrase))
    extra = None
    if correct or interrupt:
        phrase = ("Hayır, mavi kalem yerine sadece kırmızı kalem yaz." if correct
                  else "Lusi, konuşmayı durdur. Artık konuşma.")
        extra = fake_mic.load_wav(synth(root, phrase))
    jarvis = brain.Jarvis()
    narration.bind(jarvis)
    understanding.bind(jarvis)
    times = {}
    clips = []
    contents = set()
    original_audio = latency.audio_started
    original_mark = latency.mark_once
    original_listen = listener.JarvisListener.listen_once
    original_ask = jarvis.ask

    def mark(name, *a, **kw):
        if name.startswith("voice_draft"):
            times.setdefault(name, time.monotonic())
            if correct and name == "voice_draft_start" and "extra" not in times:
                times["extra"] = time.monotonic()
                fake_mic.FEED.push(extra, "correction", lead_sec=0.15)
        return original_mark(name, *a, **kw)

    def started(*a, **kw):
        times.setdefault("audio", time.monotonic())
        clips.append(kw.get("text", ""))
        if interrupt and len(clips) > 1:
            print("AFTER_CUT", clips[-1][:180])
        if interrupt and "extra" not in times:
            times["extra"] = time.monotonic()
            fake_mic.FEED.push(extra, "stop", lead_sec=0.35)
        return original_audio(*a, **kw)

    def ask(*a, **kw):
        result = original_ask(*a, **kw)
        times.setdefault("answer", time.monotonic())
        if aside and result:
            times.setdefault("nonempty_answer", time.monotonic())
        return result

    def observe():
        while "done" not in times:
            for path in desktop.glob("*.txt"):
                try:
                    value = path.read_text(encoding="utf-8-sig").strip().casefold()
                    if value:
                        contents.add(value)
                    if value == ("kırmızı kalem" if correct else "mavi kalem"):
                        times.setdefault("verified", time.monotonic())
                except (OSError, UnicodeError):
                    continue
            time.sleep(0.02)

    def listen(self, *a, **kw):
        if "feed" not in times:
            times["feed"] = time.monotonic()
            fake_mic.FEED.push(audio, "write", lead_sec=0.35)
        elif aside and "stt" in times and time.monotonic() - times["stt"] > 12:
            raise KeyboardInterrupt
        elif time.monotonic() - times["feed"] > 70 or (
                "answer" in times and "audio" in times and not kw.get("abort_event")
                and not kw["is_speaking_fn"]() and (extra is None or "extra_stt" in times)):
            raise KeyboardInterrupt
        if "stt" in times and kw.get("on_speech_start"):
            cut = kw["on_speech_start"]

            def on_start():
                speaking = kw["is_speaking_fn"]()
                times.setdefault("barge", time.monotonic())
                cut()
                if speaking and not kw["is_speaking_fn"]():
                    times.setdefault("cut", time.monotonic())

            kw["on_speech_start"] = on_start
        text = original_listen(self, *a, **kw)
        if text:
            times.setdefault("extra_stt" if "stt" in times else "stt", time.monotonic())
        return text

    latency.audio_started, latency.mark_once = started, mark
    listener.JarvisListener.listen_once = listen
    jarvis.ask = ask
    threading.Thread(target=observe, daemon=True).start()
    try:
        loop.run_voice_mode(jarvis)
    finally:
        times["done"] = time.monotonic()
        jarvis.close()
    history = fake_mic.FEED.snapshot()["history"]
    t0 = history[0]["speech_end_mono"]
    if len(history) > 1 and history[1]["speech_end_mono"] is not None:
        times["extra_end"] = history[1]["speech_end_mono"]
    metrics = {k: round((t - t0) * 1000) for k, t in times.items() if k not in ("feed", "done")}
    writes = [item for item in intel_eval.REC.tools if item["tool"] == "write_file" and "result" in item]
    stale = correct and ("mavi kalem" in contents or any("mavi kalem" in i["args"].casefold() for i in writes))
    normalized = [" ".join(s.casefold().split()) for s in clips if s.strip()]
    duplicate = any(clip in normalized[:i] or (interrupt and any(clip in prev for prev in normalized[:i]))
                    for i, clip in enumerate(normalized))
    print("VOICE_RESULT", json.dumps(dict(ms=metrics, audio_starts=len(clips), stale=stale,
                                         writes=len(writes), duplicate=duplicate)))
    if aside:
        # ask() also completes for a silent verdict. Check its output, not just its return time.
        return 0 if ("stt" in times and not clips and not intel_eval.REC.tools
                     and "nonempty_answer" not in times and "answer" in times) else 1
    if chat:
        return 0 if {"audio", "answer", "stt"} <= times.keys() and not duplicate and not intel_eval.REC.tools else 1
    required = {"audio", "answer", "stt", "verified"}
    if extra is not None:
        required.update({"barge", "extra_stt"})
    if interrupt:
        required.add("cut")
    return 0 if required <= times.keys() and not stale and not duplicate and len(writes) == 1 else 1


if __name__ == "__main__":
    options = ([], ["--correct"], ["--interrupt"], ["--chat"], ["--aside"])
    if sys.argv[1:2] != ["--run"] or sys.argv[2:] not in options or os.getenv("LUCY_DEV_PAID") != "1":
        raise SystemExit("Requires --run and explicit Deploy opt-in")
    raise SystemExit(run("--correct" in sys.argv, "--interrupt" in sys.argv, "--chat" in sys.argv, "--aside" in sys.argv))
