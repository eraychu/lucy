"""tools/sandbox_eval (ADR-056 S6.2, plan-v2 S4 + critic YUKSEK/Round 2): the real-sandbox escape corpus.

Offline part: the verdict rules (`judge`, `escapes`, `failures`): every probe must report an explicit `denied`;
`allowed`, `absent`, `error`, a wrong control outcome and a probe that never reported are all FAIL.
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
    if WIN:
        test_real_corpus()
    else:
        print("[SKIP] real-sandbox corpus (Windows only)")
    print(f"{'OK' if not FAILS else 'FAIL'}: sandbox_eval_test ({len(FAILS)} fail)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
