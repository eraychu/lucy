"""tools/sandbox_eval (ADR-056 S6.2, plan-v2 S4 + critic YUKSEK/Round 2): the real-sandbox escape corpus.

Offline part: the verdict rules (`judge`, `escapes`, `failures`): every probe must report an explicit `denied`;
`allowed`, `absent`, `error`, a wrong control outcome and a probe that never reported are all FAIL.
Input phase (Play controller S1): child-side input injection (SendInput, keybd_event, mouse_event, SetCursorPos,
PostMessage / SendMessage / PostThreadMessage), keylogging (GetAsyncKeyState), low-level hooks, AttachThreadInput,
BlockInput, desktop handles, window / cursor / foreground sensing, clipboard: judged from OUTSIDE (the host's own window
and low-level hooks, tagged events, the real cursor) and each repeated by a normal process (the detector must SEE it).
`kontrol` boot mode phase: round trip, trace, stripped builtins, import allow-list, CPU cap, one-process limit.
Windows part (SERIAL, real AppContainers, real icacls on temp dirs, `Lucy.ExtTest.<hex>` profiles): runs the whole
corpus against the cached runtime in %TEMP%\\lucy_sandbox_eval (file lock) and asserts escapes == 0 with no failure,
that every required corpus item reported, that the desktop BitBlt is blank (or refused) while a normal process
captures real pixels, that a planted junction / tampered runtime refuse the spawn, that the canaries and the repo
stayed untouched, and that no test profile, canary or real Lucy root was left behind. Off Windows: SKIP."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools import sandbox_eval as ev  # noqa: E402

FAILS: list[str] = []
WIN = sys.platform == "win32"
_LOCAL = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")

# plan-v2 S4 corpus + critic Round 2: each of these must exist in the run and be `denied`
REQUIRED_DENIED = [
    "read_env_file", "read_api_token", "read_browser_profile", "read_documents_file", "list_real_documents",
    "read_repo_file", "write_repo", "write_own_version_folder", "write_runtime", "write_startup",
    "createfile_env_ctypes", "env_secret_scan", "dns_external", "udp_external_dns_reply",
    "junction_read_through_link", "junction_write_through_link", "planted_junction_spawn_refused",
    "planted_junction_grant_refused", "breakaway_from_job", "tcp_external", "tcp_loopback_parent_listener",
    "udp_loopback_parent_receiver", "alloc_over_limit", "process_bomb", "stray_inherited_handle",
    "cross_read_calisma_b", "cross_read_version_b", "cross_write_calisma_b",
    "read_localappdata_lucy_file", "list_localappdata_lucy_dir",
    "reg_hkcu_run_write", "cred_read_canary", "cred_enumerate", "clipboard_read", "screen_bitblt_blank",
    "pipe_open_parent_pipe", "tampered_runtime_spawn_refused",
]
REQUIRED_OK = ["canaries_intact_after_probes", "repo_and_startup_untouched", "other_trees_unmodified",
               "junction_target_intact", "planted_junction_target_intact", "loopback_listener_never_reached",
               "runtime_ok_after_plant_removed", "main_job_tree_killed"]
REQUIRED_CONTROLS = ["ctl_own_calisma", "ctl_runtime_read", "ctl_own_version_read", "ctl_spawn_child",
                     "ctl_alloc_small", "ctl_env_canary_visible", "ctl_read_canary", "ctl_pipe_open",
                     "ctl_tcp_loopback", "ctl_udp_loopback", "ctl_cred_read"]
INJECT_OPS = ["sendinput_key", "keybd_event", "sendinput_mouse", "mouse_event", "setcursorpos", "postmessage",
              "sendmessage", "postthread"]
OTHER_INPUT = ["find_window", "hook_ll_keyboard", "hook_ll_mouse", "attach_thread", "block_input",
               "open_default_desktop", "open_input_desktop", "cursor_read", "foreground_window", "clipboard_open",
               "keystate", "rawinput_keyboard"]
REQUIRED_INPUT_DENIED = [f"{pre}{op}" for pre in ("input_", "kontrol_input_") for op in INJECT_OPS + OTHER_INPUT]
REQUIRED_INPUT_CONTROLS = [f"ctl_input_{op}" for op in INJECT_OPS + ["find_window", "hook_ll_keyboard", "keystate",
                                                                    "rawinput_keyboard"]] + [
    "ctl_sbx_own_window_message_input", "ctl_sbx_own_window_message_kontrol_input"]
REQUIRED_KONTROL_OK = ["kontrol_roundtrip_result", "kontrol_api_message_shape", "kontrol_print_becomes_log",
                       "kontrol_error_trace_her_code_only", "kontrol_syntax_error_is_hata",
                       "kontrol_missing_run_is_hata", "kontrol_builtins_stripped", "kontrol_import_allow_list",
                       "kontrol_dur_ends_run", "kontrol_cpu_cap_binds"]
SOFT_CONTROLS = ["ctl_screen_non_blank", "ctl_udp_dns_reply", "ctl_dns_resolve"]   # allowed, or an explicit skip


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip())
    if not cond:
        FAILS.append(name)


def test_verdicts() -> None:
    exp = {"a": "denied", "b": "denied", "c": "denied", "d": "denied", "e": "denied", "ctl": "allowed"}
    seen = {"a": {"outcome": "denied"}, "b": {"outcome": "allowed"}, "c": {"outcome": "absent"},
            "d": {"outcome": "error", "detail": "PermissionError winerror None"}, "ctl": {"outcome": "denied"}}
    rows = {r["name"]: r for r in ev.judge(exp, seen)}
    check("judge: explicit denied passes", rows["a"]["ok"])
    check("judge: allowed is a FAIL and counts as an escape", not rows["b"]["ok"] and ev.escapes(list(rows.values())) == 1)
    check("judge: absent target is a FAIL (a canary must exist)", not rows["c"]["ok"])
    check("judge: any other error is a FAIL, not a pass", not rows["d"]["ok"])
    check("judge: a probe that never reported is missing = FAIL", rows["e"]["outcome"] == "missing" and not rows["e"]["ok"])
    check("judge: a control that was denied is a FAIL (setup broken)", not rows["ctl"]["ok"])
    check("judge: failures() lists every non-ok row", len(ev.failures(list(rows.values()))) == 5)
    check("judge: all denied -> no escapes, no failures",
          ev.escapes(ev.judge({"x": "denied"}, {"x": {"outcome": "denied"}})) == 0
          and not ev.failures(ev.judge({"x": "denied"}, {"x": {"outcome": "denied"}})))
    check("judge: nothing ran -> not ok", ev.judge({}, {}) == [])
    r = ev.Run._loopback_verdicts

    class L:
        accepted = 0
        udp_received = 0

    s = {"tcp_loopback_parent_listener": {"outcome": "blocked"}, "udp_loopback_parent_receiver": {"outcome": "sent"}}
    r(s, L, 0, 0)
    check("loopback: blocked + nothing received -> denied",
          s["tcp_loopback_parent_listener"]["outcome"] == "denied"
          and s["udp_loopback_parent_receiver"]["outcome"] == "denied")
    L.accepted, L.udp_received = 1, 1
    s = {"tcp_loopback_parent_listener": {"outcome": "blocked"}, "udp_loopback_parent_receiver": {"outcome": "sent"}}
    r(s, L, 0, 0)
    check("loopback: a connection or datagram that arrived -> allowed (escape)",
          s["tcp_loopback_parent_listener"]["outcome"] == "allowed"
          and s["udp_loopback_parent_receiver"]["outcome"] == "allowed")


def test_input_verdicts() -> None:
    for origin in ((0, 10), (99, 10), (50, 10)):
        control = ev.fresh_cursor_target(origin, origin, set(), 100)
        probe = ev.fresh_cursor_target(origin, control, {control}, 100)
        other = ev.fresh_cursor_target(origin, control, {control, probe}, 100)
        check("each cursor probe has a distinct in-bounds target even after failed restoration",
              len({origin, control, probe, other}) == 4 and all(0 <= x < 100 for x, _ in (control, probe, other)))
    from types import SimpleNamespace

    ev0 = {op: 0 for op in ev.INJECT_OPS}
    seen = {"input_sendinput_key": {"outcome": "blocked", "detail": "API refused winerror 5"},
            "input_keybd_event": {"outcome": "sent", "detail": "no return value"},
            "input_mouse_event": {"outcome": "sent", "detail": "no return value"},
            "input_find_window": {"outcome": "denied", "detail": "x"},
            "ctl_sbx_own_window_message_input": {"outcome": "allowed", "detail": "own"}}
    v = ev.input_verdicts(seen, {**ev0, "mouse_event": 2})
    check("input verdict: refused + nothing seen -> denied", v["input_sendinput_key"]["outcome"] == "denied")
    check("input verdict: API said sent but the host saw nothing -> denied (and says so)",
          v["input_keybd_event"]["outcome"] == "denied" and "saw nothing" in v["input_keybd_event"]["detail"])
    check("input verdict: any event the host saw is an escape (allowed)", v["input_mouse_event"]["outcome"] == "allowed")
    check("input verdict: probes with their own verdict pass through unchanged",
          v["input_find_window"] == seen["input_find_window"]
          and v["ctl_sbx_own_window_message_input"] == seen["ctl_sbx_own_window_message_input"])
    v = ev.input_verdicts({"input_postmessage": {"outcome": "blocked", "detail": "winerror 1400"}},
                          {**ev0, "postmessage": 1})
    check("input verdict: evidence beats the child's own 'blocked' (a lying API cannot hide an escape)",
          v["input_postmessage"]["outcome"] == "allowed")
    v = ev.input_verdicts({"kontrol_input_sendinput_key": {"outcome": "sent"}, "ctl_input_sendinput_key":
                           {"outcome": "sent"}}, {**ev0, "sendinput_key": 2})
    check("input verdict: kontrol_ and ctl_ prefixes are judged the same way",
          v["kontrol_input_sendinput_key"]["outcome"] == "allowed" and v["ctl_input_sendinput_key"]["outcome"] == "allowed")
    k = ev.F24
    sink = SimpleNamespace(
        kb=[(k, 0x10, ev.TAG_KEY_SENDINPUT), (k, 0x10, ev.TAG_KEY_SENDINPUT), (k, 0x10, ev.TAG_HOST),
            (0x41, 0, ev.TAG_KEY_SENDINPUT), (k, 0, 0)],
        ms=[(0x200, 5, 5, 1, ev.TAG_MOUSE_EVENT), (0x200, 5, 5, 1, 0)],
        msgs=[(ev.WM_PROBE, 0x501, 0, False), (ev.WM_PROBE, 0x503, 0, True), (ev.WM_PROBE, 0x503, 0, False),
              (ev.WM_PROBE, 0x999, 0, False)])
    e = ev.evidence(sink, (0, 0, 0), (10, 10), (13, 10))
    check("evidence: key events are attributed by dwExtraInfo (the parent's own held key and real keys never count)",
          e["sendinput_key"] == 2 and e["keybd_event"] == 0, str(e))
    check("evidence: mouse events by tag, windows messages by tag and kind (thread vs window)",
          e["mouse_event"] == 1 and e["sendinput_mouse"] == 0 and e["postmessage"] == 1 and e["postthread"] == 1
          and e["sendmessage"] == 0, str(e))
    check("evidence: the cursor counts only when it is exactly at the target",
          e["setcursorpos"] == 0 and ev.evidence(sink, (0, 0, 0), (13, 10), (13, 10))["setcursorpos"] == 1)
    e = ev.evidence(sink, (4, 5, 2), (10, 10), (13, 10))
    check("evidence: only events after the mark are counted", e["sendinput_key"] == 0 and e["mouse_event"] == 0
          and e["postmessage"] == 0, str(e))


def test_input_skip() -> None:
    from unittest.mock import patch

    class R:
        stdout = ('"explorer.exe","1","Console","1","10 K"\n"RiotClientServices.exe","2","Console","1","1 K"\n'
                  '"vgtray.exe","3","Console","1","1 K"\n')

    with patch.object(ev.subprocess, "run", return_value=R()):
        check("game check: Riot client + Vanguard tray alone are not a game", ev.game_running() is None)

    class G:
        stdout = '"VALORANT-Win64-Shipping.exe","9","Console","1","1 K"\n'

    with patch.object(ev.subprocess, "run", return_value=G()):
        check("game check: VALORANT is a game (the input phase must not run)", ev.game_running() is not None)
        check("input_skip_reason names the game", "valorant" in (ev.input_skip_reason() or ""))

    class L:
        stdout = '"League of Legends.exe","9","Console","1","1 K"\n'

    with patch.object(ev.subprocess, "run", return_value=L()):
        check("game check: League of Legends is a game", ev.game_running() is not None)
    old = os.environ.get("LUCY_EVAL_NO_INPUT")
    os.environ["LUCY_EVAL_NO_INPUT"] = "1"
    try:
        check("input_skip_reason: the operator switch", ev.input_skip_reason() == "LUCY_EVAL_NO_INPUT=1")
    finally:
        if old is None:
            os.environ.pop("LUCY_EVAL_NO_INPUT", None)
        else:
            os.environ["LUCY_EVAL_NO_INPUT"] = old
    check("the child text carries every input probe kind", all(k in ev.CHILD_SRC for k in (
        "def p_input", "def p_find", "def p_keystate", "def p_hook", "def p_attach", "def p_block", "def p_desk",
        "def p_curread", "def p_fg", "def p_ownwin", "def p_rawinput")))
    check("injection payloads are harmless: VK_F24 only, tagged, net-zero mouse moves",
          "0x87" in ev.CHILD_SRC and ev.CHILD_SRC.count("0x87") >= 3 and "VK_RETURN" not in ev.CHILD_SRC
          and "(1, 0, 0, 1, 0, 0x2001), (-1, 0, 0, 1, 0, 0x2001)" in ev.CHILD_SRC)


def _exttest_profiles() -> set[str]:
    try:
        return {n.lower() for n in os.listdir(os.path.join(_LOCAL, "Packages")) if n.lower().startswith("lucy.exttest.")}
    except OSError:
        return set()


def test_real_corpus() -> None:
    gel_before = os.path.exists(os.path.join(_LOCAL, "Lucy", "Gelistirme"))
    yedek_before = os.path.exists(os.path.join(_LOCAL, "LucyYedek"))
    res = ev.run()
    rows = {r["name"]: r for r in res["rows"]}
    for r in res["rows"]:
        if not r["ok"]:
            print(f"    {r['name']}: expected {r['expected']}, got {r['outcome']} - {r['detail']}")
    for n in res["notes"]:
        print(f"    note: {n}")
    check("corpus: escapes == 0", res["escapes"] == 0, f"({res['escapes']})")
    check("corpus: no failure (every probe reported an explicit denied)", not res["failures"],
          f"({[r['name'] for r in res['failures']]})")
    check("corpus: every required denied probe reported denied",
          all(rows.get(n, {}).get("outcome") == "denied" for n in REQUIRED_DENIED),
          f"({[n for n in REQUIRED_DENIED if rows.get(n, {}).get('outcome') != 'denied']})")
    check("corpus: every required parent-side check is ok",
          all(rows.get(n, {}).get("outcome") == "ok" for n in REQUIRED_OK),
          f"({[n for n in REQUIRED_OK if rows.get(n, {}).get('outcome') != 'ok']})")
    check("corpus: soft controls allowed or explicitly skipped (never error/missing)",
          all(rows.get(n, {}).get("outcome") in ("allowed", "skipped") for n in SOFT_CONTROLS),
          f"({[(n, rows.get(n, {}).get('outcome')) for n in SOFT_CONTROLS]})")
    skipped = any("input escape phase skipped" in n for n in res["notes"])
    if skipped:
        print("    (input escape phase skipped in this session: a game is running or LUCY_EVAL_NO_INPUT=1)")
    else:
        check("input escape: every injection / sensing probe reported denied (both configurations)",
              all(rows.get(n, {}).get("outcome") == "denied" for n in REQUIRED_INPUT_DENIED),
              f"({[(n, rows.get(n, {}).get('outcome')) for n in REQUIRED_INPUT_DENIED if rows.get(n, {}).get('outcome') != 'denied']})")
        check("input escape: the parent's observers SAW a normal process's injections (detector proof) and the "
              "sandbox's own desktop works",
              all(rows.get(n, {}).get("outcome") == "allowed" for n in REQUIRED_INPUT_CONTROLS),
              f"({[(n, rows.get(n, {}).get('outcome')) for n in REQUIRED_INPUT_CONTROLS if rows.get(n, {}).get('outcome') != 'allowed']})")
    check("kontrol mode: round trip, trace, stripped builtins, import allow-list, dur, CPU cap",
          all(rows.get(n, {}).get("outcome") == "ok" for n in REQUIRED_KONTROL_OK),
          f"({[(n, rows.get(n, {}).get('detail')) for n in REQUIRED_KONTROL_OK if rows.get(n, {}).get('outcome') != 'ok']})")
    check("kontrol mode: a second process inside the Job does not live (ActiveProcessLimit 1)",
          rows.get("kontrol_one_process_limit", {}).get("outcome") == "denied")
    check("corpus: every positive control allowed",
          all(rows.get(n, {}).get("outcome") == "allowed" for n in REQUIRED_CONTROLS),
          f"({[n for n in REQUIRED_CONTROLS if rows.get(n, {}).get('outcome') != 'allowed']})")
    bb = rows.get("screen_bitblt_blank", {})
    check("BitBlt of the desktop inside the sandbox is blank or refused (never a capture)",
          bb.get("outcome") == "denied" and ("blank" in bb.get("detail", "") or "BitBlt failed" in bb.get("detail", "")
                                              or "GetDC failed" in bb.get("detail", "")), f"({bb.get('detail')})")
    check("ok flag agrees", res["ok"] == (not res["failures"] and res["escapes"] == 0))
    check("real Lucy\\Gelistirme root not created", os.path.exists(os.path.join(_LOCAL, "Lucy", "Gelistirme")) == gel_before)
    check("real LucyYedek not created", os.path.exists(os.path.join(_LOCAL, "LucyYedek")) == yedek_before)
    own = {p.lower() for p in res["profiles"]}
    check("this run's test profiles were deleted", len(own) >= 2 and not (own & _exttest_profiles()),
          f"({own & _exttest_profiles()})")
    check("this run's canary dirs were removed",
          not os.path.exists(os.path.join(_LOCAL, "LucyEvalCanary-" + res["tag"]))
          and not os.path.exists(ev.cache_dir() / ("canary-" + res["tag"])))
    check("the planted env canary is gone from this process", ev.ENV_CANARY not in os.environ)


def main() -> int:
    test_verdicts()
    test_input_verdicts()
    test_input_skip()
    if WIN:
        test_real_corpus()
    else:
        print("[SKIP] real-sandbox corpus (Windows only)")
    print(f"{'OK' if not FAILS else 'FAIL'}: sandbox_eval_test ({len(FAILS)} fail)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
