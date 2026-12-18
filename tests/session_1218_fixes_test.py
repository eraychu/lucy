"""Regressions for the 2026-12-18 02:24-02:48 live voice session bugs.

1. STT prompt no longer leaks foreground window titles ('Yaratıcı Bir İsim', '🎮Masa-1🎮', 'Dissord')
   and drops severe low-logprob / repeated-token Whisper hallucinations.
2. Internal read tools (`list_background_tasks`, `list_scheduled_jobs`, `durumum`, `list_moves`,
   `run_self_diagnosis`) do not taint the turn as external content and falsely quarantine task tools.
3. Deploy DeepSeek mission planner uses bounded reasoning effort (not 'max'), retries with 'none' on
   empty `finish_reason=='length'`, and skips redundant `_deepen` when both planners share one model.
4. Voice loop starts `start_mic_hotkey` alongside `start_global_killswitch`.
5. `apps.clear_choice` prefers the single non-protocol app when `mspaint [app_paths]` and
   `ms-paint [protokol]` both score 1.0.
6. `browser_tabs.ac` forwards explicit `tarayici` to `open_url`.
7. `gesture._own_clip` honors flip-family requests (`flip_forward` asked -> `[anim: flip_back]` gets
   `WHY_REQUESTED` / user authority).
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def check(name: str, cond: bool, detail: str = "") -> None:
    msg = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" ({detail})" if detail and not cond else "")
    print(msg)
    if not cond:
        raise AssertionError(msg)


def test_stt_no_window_title_hallucination() -> None:
    from voice import listener as L

    with patch.object(L, "get_foreground_title", lambda: "🎮Masa-1🎮 | Yaratıcı Bir İsim - Discord"):
        check("default_context_hint does not inject window title", L.default_context_hint() == "")
    check("WHISPER_PROMPT omits Discord/Opera brand noise", "Discord" not in L.WHISPER_PROMPT and "Opera" not in L.WHISPER_PROMPT)
    check("embedded hint echo dropped ('Yaratıcı Bir İsim')",
          L._is_hint_echo("Yaratıcı Bir İsim", "🎮Masa-1🎮 | Yaratıcı Bir İsim - Discord"))
    check("repeated token hallucination dropped", L._is_hallucination("🎮Masa-1🎮 🎮Masa-1🎮 🎮Masa-1🎮"))
    check("repeated decorated token hallucination dropped with punctuation",
          L._is_hallucination("🎮Masa-1🎮! 🎮Masa-1🎮! 🎮Masa-1🎮!"))
    check("repeated digit/hyphen token hallucination dropped",
          L._is_hallucination("Masa-1! Masa-1! Masa-1!"))
    check("confident repeated 'dur!' kept", not L._is_hallucination("dur! dur! dur!"))
    check("confident repeated 'dur' kept", not L._is_hallucination("dur dur dur"))
    check("confident repeated token with mixed punctuation kept", not L._is_hallucination("dur. dur? dur!"))
    check("severe low-logprob garbage dropped ('Dissord' -1.62)",
          L._segment_is_noise({"avg_logprob": -1.621, "no_speech_prob": 0.015, "compression_ratio": 1.0}))
    check("normal Turkish speech kept (-0.30)",
          not L._segment_is_noise({"avg_logprob": -0.30, "no_speech_prob": 0.01, "compression_ratio": 1.2}))


def test_internal_tools_do_not_taint_quarantine() -> None:
    from core.redline import effects, icerik, red_line

    for tool in ("list_background_tasks", "list_scheduled_jobs", "durumum", "list_moves", "run_self_diagnosis"):
        check(f"{tool} not tainted as external content", not icerik.not_edilir(effects.of(tool), tool))
    check("web_search still tainted as external content", icerik.not_edilir(effects.of("web_search"), "web_search"))
    check("read_file still tainted as external content", icerik.not_edilir(effects.of("read_file"), "read_file"))
    # cancel_background_task summary text is accurate
    k = red_line("cancel_background_task", {"task_id": "M47"}, {"kaynak": "eray_istegi", "istek": "iptal et"},
                 ctx={"kokler": {"eray": r"C:\Users\E"}})
    check("cancel_background_task is allowed on clean turn", k.eylem == "serbest", str(k))


def test_mission_planner_deploy_budget() -> None:
    from core import llm_gateway
    from core.task_engine import planner

    prep = llm_gateway._prepare("deploy", "mission_planner", {"messages": []})
    check("deploy mission_planner does not use max effort", prep["reasoning_effort"] == "low", str(prep))
    prep_deep = llm_gateway._prepare("deploy", "mission_planner_deep", {"messages": []})
    check("deploy mission_planner_deep uses medium effort", prep_deep["reasoning_effort"] == "medium", str(prep_deep))

    # Empty finish=length retries with 'low', then 'none' if 'low' also truncates
    calls = []

    def fake_create(purpose, **kw):
        calls.append(dict(kw))
        if len(calls) <= 2:
            return SimpleNamespace(
                model="deepseek-ai/deepseek-v4.1-flash-1214",
                choices=[SimpleNamespace(finish_reason="length",
                                         message=SimpleNamespace(content="", reasoning_content="thinking..."))],
            )
        return SimpleNamespace(
            model="deepseek-ai/deepseek-v4.1-flash-1214",
            choices=[SimpleNamespace(finish_reason="stop",
                                     message=SimpleNamespace(content='{"ok": true}', reasoning_content=""))],
        )

    with patch("core.llm_gateway.create", fake_create):
        out = planner._default_llm([{"role": "user", "content": "plan"}])
    check("empty length retry escalates low -> none",
          [c.get("reasoning_effort") for c in calls] == [None, "low", "none"] and out == '{"ok": true}', str(calls))

    # _deepen skips redundant pass when both planners point at identical model
    ran = []
    res = planner.PlanResult(plan={"difficulty": "hard"}, raw='{"difficulty": "hard"}', calls=1, difficulty="hard")
    with patch.object(planner, "_same_deep_model", lambda: True):
        planner._deepen(res, [], planner.deep_llm, False)
    check("_deepen skips when primary and deep models are identical", res.calls == 1 and not ran)


def test_voice_loop_starts_mic_hotkey() -> None:
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    check("start_mic_hotkey called in both text and voice loops", src.count("start_mic_hotkey()") >= 2)


def test_apps_clear_choice_mspaint() -> None:
    from tools import apps

    cands = [
        apps.Aday("mspaint", "app_paths", r"C:\Windows\System32\mspaint.exe", 1.0),
        apps.Aday("ms-paint", "protokol", "ms-paint:", 1.0),
        apps.Aday("Paint", "baslat", "Microsoft.Paint", 0.72),
    ]
    pick = apps.clear_choice(cands)
    check("mspaint app_paths beats ms-paint protokol", pick is not None and pick.ad == "mspaint", str(pick))


def test_browser_tab_forwards_tarayici() -> None:
    from tools import browser_tabs

    opened = []

    class FakeOS:
        def windows(self):
            return [(1, "Test Video - YouTube", "opera.exe")]
        def foreground(self):
            return 1
        def open_url(self, url, browser=""):
            opened.append((url, browser))
            return f"{browser or 'default'} açıldı"
        def sleep(self, _s):
            pass
        def now(self):
            return 1.0

    browser_tabs.reset_for_tests(FakeOS())
    try:
        res, _tab = browser_tabs._ac("https://youtube.com", nerede="yeni", baslik="Test Video", tarayici="opera")
        check("browser_tabs forwards explicit tarayici", opened == [("https://youtube.com", "opera")], str(opened))
        check("browser_tabs reports opened browser", "opera açıldı" in res, res)
    finally:
        browser_tabs.reset_for_tests()


def test_gesture_flip_family_requested() -> None:
    from core.mind import gesture

    check("flip_back matches requested flip_forward",
          gesture._matches_requested("flip_back", frozenset({"flip_forward"})))
    check("wave does not match requested flip_forward",
          not gesture._matches_requested("wave", frozenset({"flip_forward"})))


def test_conversation_prompt_and_truth_guards() -> None:
    import yaml

    persona = " ".join(yaml.safe_load(
        (ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))["identity"].split())
    from core.prompt_tail import _SPEECH
    from core.turn.lean_context import TRUTH_NOTE

    speech = _SPEECH
    truth = TRUTH_NOTE

    check("persona drops absolute one-breath ban",
          "bir soluk kadar" not in persona and "Konuşma bir soluk kadar" not in speech)
    check("persona allows natural extra sentence in social chat",
          "bir cümle daha ekleme isteği geldiğinde" not in persona)
    check("persona does not force an opinion or invent shared context",
          "kendi görüşünü içeren" not in persona
          and "aranızdaki ortak bağlama yaslanan" not in persona
          and "kendi görüşünü söyleyen" not in speech
          and "aranızdaki ortak bağlama yaslanan" not in speech)
    check("persona and truth note do not assert mic is closed without state info",
          "mikrofonunun kapalı olduğunu" not in persona and "mikrofonunun kapalı olduğunu" not in truth)
    check("persona and truth note keep mic open/closed uncertainty",
          "mikrofonunun açık ya da kapalı olduğunu" in persona
          and "mikrofonunun açık ya da kapalı olduğunu" in truth)
    check("prompt tail softens length/context without forcing opinions",
          "kendi görüşünü söyleyen" not in speech and "yoksa uydurma" in speech)


def test_understanding_high_confidence_goal_is_not_clarified() -> None:
    import json

    from core.understanding import schema as S
    from core.understanding.turn import decide_turn

    def parse(guven: float):
        return S.parse(json.dumps({
            "kime": "lucy", "anlam": "notları temizle", "guven": guven, "cevap_gerekir": True,
            "netlestir": "Hangi notlar?", "hedefler": [{"eylem": "sil"}],
        }, ensure_ascii=False))

    high = parse(0.9)
    check("high-confidence goal is not sent to clarify",
          high is not None and decide_turn(high) == "cevap", str(high))
    low = parse(0.5)
    check("low-confidence goal with clarify question asks",
          low is not None and decide_turn(low) == "netlestir", str(low))


if __name__ == "__main__":
    test_stt_no_window_title_hallucination()
    test_internal_tools_do_not_taint_quarantine()
    test_mission_planner_deploy_budget()
    test_voice_loop_starts_mic_hotkey()
    test_apps_clear_choice_mspaint()
    test_browser_tab_forwards_tarayici()
    test_gesture_flip_family_requested()
    test_conversation_prompt_and_truth_guards()
    test_understanding_high_confidence_goal_is_not_clarified()
    print("ALL SESSION 12-18 FIX CHECKS PASSED")
