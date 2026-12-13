"""Slice 6d — cost round two (2026-11-29).

1. "Do I act?" is decided by her inner state: the learned wake propensity (`urges.egilim*` / `admit`), the soft-wake gate
   in `self_loop.uyandir` (hard news always reaches her; a pull nobody could voice does not wake the model).
2. Decided is delivered: her own line is not dropped by a presence clock; the fact "can my voice reach him" is in the
   snapshot BEFORE she decides.
3. The volatile block: slow segment (marks + slow sections) behind a cache breakpoint chosen from real gaps, the
   provider renders it, other providers never see the mark, TTL per purpose from real call gaps.
4. The one real ledger: a standalone process's spend goes through the journal into the ledger exactly once; per-model
   token columns; an unknown Claude id is booked at the dearest rate with a warning, never $0.
5. The week's budget: period line / own-work share / month turn inside it / dollar fuse.
6. The `giy` act parses. Gemini is the first route of a look.
No network: every model is an injected fake, every store lives under a temp dir.
"""
import json
import os
import random
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401

TMP = Path(tempfile.mkdtemp(prefix="wake_cost_6d_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
os.environ["JARVIS_USAGE_FILE"] = str(TMP / "usage.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_MISSIONS_DIR"] = str(TMP / "missions")
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ["JARVIS_LLM_PERIOD_BUDGET_USD"] = "35"
os.environ["JARVIS_LLM_PERIOD_START"] = "2026-11-30"
os.environ["JARVIS_LLM_PERIOD_DAYS"] = "7"
os.environ["JARVIS_LLM_PERIOD_OWN_WORK_USD"] = "8"

from core import llm_gateway as gw  # noqa: E402
from core import metrics  # noqa: E402
from core.llm.providers import anthropic_provider as AP  # noqa: E402
from core.mind import self_loop as SL  # noqa: E402
from core.mind import urges  # noqa: E402

PASS = 0
T0 = 1795900000.0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _an(**kw):
    base = dict(id="a1", t=T0, olaylar=(), durtuler=frozenset(), ayrinti=(), varlik="present", uzaktan=False,
                eray_etkinlik="video", eray_tonu="", since_chat=4000.0, sikilma=0.1, enerji=0.7)
    base.update(kw)
    return SL.An(**base)


# ---------------------------------------------------------------- 1. the learned propensity
def propensity_from_evidence():
    urges.reset_for_tests()
    oz = ("present", "video", "g", "happy")
    check(urges.egilim("durtu:yorum", oz, now=T0) == 1.0, "no evidence -> every wake reaches the model (as before)")
    for i in range(30):
        urges.egilim_not("durtu:yorum", oz, False, now=T0 + i)
    p_hic = urges.egilim("durtu:yorum", oz, now=T0 + 30)
    check(p_hic < 0.3, f"30 wakes the model answered 'nothing' to lower the chance: {p_hic}")
    for i in range(30):
        urges.egilim_not("durtu:yorum", oz, True, now=T0 + 40 + i)
    p_act = urges.egilim("durtu:yorum", oz, now=T0 + 70)
    check(p_act > p_hic + 0.2, f"acts raise it again: {p_hic} -> {p_act}")
    check(urges.egilim("durtu:yorum", oz, now=T0 + 70 + 10 * 86400) > 0.97, "evidence decays: ten days later it is 1 again")
    # a thin fine-grained key leans on the coarse kind's evidence (backoff), a rich one on its own
    other = ("present", "oyun", "c", "angry")
    check(abs(urges.egilim("durtu:yorum", other, now=T0 + 70) - urges.egilim("durtu:yorum", (), now=T0 + 70)) < 0.2,
          "an unseen situation follows the kind's own evidence")
    urges.reset_for_tests()
    for i in range(40):
        urges.egilim_not("durtu:yorum", ("present", "video", "z", "bored"), False, now=T0 + i)
        urges.egilim_not("durtu:yorum", ("present", "video", "c", "bored"), True, now=T0 + i)
    weak = urges.egilim("durtu:yorum", ("present", "video", "z", "bored"), now=T0 + 41)
    strong = urges.egilim("durtu:yorum", ("present", "video", "c", "bored"), now=T0 + 41)
    check(strong > 0.8 and weak < 0.25, f"strength of the pull is part of the situation: weak {weak} / strong {strong}")
    rng = random.Random(7)
    hits = sum(urges.admit("durtu:yorum", ("present", "video", "z", "bored"), now=T0 + 41, rng=rng)[0] for _ in range(400))
    check(abs(hits / 400 - weak) < 0.07, f"admission is probabilistic with the learned chance: {hits / 400} vs {weak}")
    check(urges.snapshot()["egilim"]["durtu:yorum"]["sessiz"] > 0, "the diagnostics count the wakes that stayed inside her")
    urges.reset_for_tests()


def soft_wake_gate():
    urges.reset_for_tests()
    got: list = []
    with patch.object(SL, "_kuyruga", lambda an: got.append(an)), patch.object(SL, "_duygu_etiketi", lambda: "happy"):
        SL.install_for_tests(llm=lambda m: "{}", egilim=True, tohum=3)
        oz = ("present", "video", "-", "happy")
        for i in range(60):   # the model said "nothing" to every one of her activity-kind flips
            urges.egilim_not("olay:etkinlik_degisti", oz, False, now=T0 - 600 + i)
        n_soft = 0
        for i in range(80):
            before = len(got)
            SL.uyandir("etkinlik_degisti", "etkinlik a→b", now=T0 + i)
            n_soft += len(got) - before
        check(n_soft < 20, f"'activity changed' (all 'nothing') no longer wakes the model on its own: {n_soft}/80")
        got.clear()
        for ev in ("davet", "durtme", "sohbet_bitti", "acilis", "okudu", "varlik", "etkinlik_bitti", "is_haber"):
            SL.uyandir(ev, "x", now=T0 + 100)
        check(len(got) == 8, "Eray's / the world's news always reaches her: " + str([a.olaylar for a in got]))
        got.clear()
        for i in range(30):
            SL.uyandir("durtu", durtu="jest", now=T0 + 200 + i)
        check(len(got) == 30, "the body's gesture pull is resolved locally and is never thinned")
        got.clear()
        # the urge to SPEAK while nobody can hear her stays inside her; her own activities still wake
        with patch("core.presence.voice_reach", lambda now=None: {"yol": "yok", "ulasir": False, "neden": "x"}):
            for i in range(10):
                SL.uyandir("durtu", durtu="yorum", now=T0 + 300 + i)
                SL.uyandir("durtu", durtu="seslenme", now=T0 + 300 + i)
            check(not got, "no one can hear: the urge to speak does not wake the model")
            SL.uyandir("durtu", durtu="dalma", now=T0 + 320)
            check(len(got) == 1, "a silent inner pull (drifting into a thought) is not about being heard: it wakes her")
        got.clear()
        with patch("core.presence.voice_reach", lambda now=None: {"yol": "telefon", "ulasir": True, "neden": "x"}):
            SL.uyandir("durtu", durtu="yorum", now=T0 + 330)
            check(len(got) == 1, "reachable by the phone: the urge to speak wakes her")
        # the evidence is the journal: a restart seeds it, old records included
        jr = TMP / "seed.jsonl"
        rows = [{"t": T0 - 100 + i, "cagri": True, "tetik": ["etkinlik_degisti"], "karar": {"tur": "hic"},
                 "ozet": {"varlik": "present", "eray": "video"}} for i in range(40)]
        jr.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        urges.reset_for_tests()
        SL._S["egilim_tohum"] = False
        n = SL._egilim_tohumla(jr, now=T0)
        check(n == 40 and urges.egilim("olay:etkinlik_degisti", ("present", "video"), now=T0) < 0.3,
              f"a restart seeds the propensity from the journal: {n}")
    SL.reset_for_tests()
    urges.reset_for_tests()


def evidence_after_a_look():
    urges.reset_for_tests()
    seen = []
    with patch.object(urges, "egilim_not", lambda neden, oz, eylem, now=None, agirlik=1.0: seen.append((neden, eylem))):
        an = _an(egilim=(("durtu:yorum", ("present", "video", "g", "happy")),))
        SL._egilim_not(an, SL.Karar("hic"))
        SL._egilim_not(an, SL.Karar("soyle", soz="x"))
        SL._egilim_not(an, None)
    check(seen == [("durtu:yorum", False), ("durtu:yorum", True)], f"the model's own answer is the evidence: {seen}")
    urges.reset_for_tests()


# ---------------------------------------------------------------- 2. decided is delivered
def decided_is_delivered():
    from core import presence
    from core.mind import initiative, self_act

    with patch.object(presence, "audible_ok", lambda: (False, "Eray bir süredir bilgisayara dokunmuyor")), \
            patch.object(presence, "remote_reachable", lambda now=None: False), \
            patch.object(initiative, "_yasam_acik", lambda: True), patch.object(initiative, "_lucy_audible", lambda: False):
        urges.reset_for_tests()
        ok, why = initiative.allows_speech(initiative.OWN_INTENT)
        check(ok, f"her own decided line is not dropped by the idle clock: {why}")
        ok2, why2 = initiative.allows_speech("narration")
        check(not ok2 and "dokunmuyor" in why2, f"other self-initiated speech still needs a reachable Eray: {why2}")
        urges.floor_set("eray")
        ok3, _w = initiative.allows_speech(initiative.OWN_INTENT)
        check(not ok3, "talking over Eray stays impossible (floor)")
        urges.reset_for_tests()
    # the fact she reads before deciding
    m = presence.PresenceMachine(born=0.0, observed=False)
    with patch.object(presence, "_M", m), patch.object(presence, "_enabled", lambda: True), \
            patch.object(presence, "remote_reachable", lambda now=None: False):
        m.state = "present"
        check(presence.voice_reach(T0)["yol"] == "masaustu" and "ulaşır" in presence.voice_reach_line(T0), "at the desk")
        m.state, m.since = "idle", T0 - 400
        check(presence.voice_reach(T0)["yol"] == "masaustu_belki", "idle: maybe near")
        m.state, m.since = "away", T0 - 4000
        check(not presence.voice_reach(T0)["ulasir"] and "boş odada" in presence.voice_reach_line(T0), "away: nobody")
        with patch.object(presence, "remote_reachable", lambda now=None: True):
            check(presence.voice_reach(T0)["yol"] == "telefon", "away but on the phone path: it reaches him")
    # self_act: no clock, only "he spoke while I was deciding"
    with patch("core.mind.initiative.last_chat_at", lambda: T0 - 5), patch.object(SL, "acilis_tamam", lambda: True), \
            patch("core.inner_monologue.say_own", lambda text, intent="kendi", **_k: type("R", (), {
                "spoken": True, "text": text, "reason": ""})()), \
            patch.object(initiative, "engaged", lambda *a, **k: None), \
            patch.object(initiative, "note_callout_unanswered", lambda: None):
        out = self_act.yurut(SL.Karar("soyle", soz="x"), _an(t=T0, since_chat=10.0))
        check(out["durum"] == "yapildi", f"a conversation 10 s ago is no clock veto after the decision: {out}")
    SL.reset_for_tests()


# ---------------------------------------------------------------- 3. the volatile block and the cache
def slow_segment_and_ttl():
    secs = {"simdi": "t", "eray": "e", "defter": "page A", "iliski": "bond", "ilgiler": "curious", "sozler": "«x» (3 dk önce)",
            "isler": "jobs $1.00", "uyandiran": "why", "haber": ""}
    with patch("soul.persona.marks_section", lambda: "### Eray'ın işaretleri\n- «bir söz»"):
        yavas, degisken = SL.bolumle(secs)
    check("işaretleri" in yavas and "page A" in yavas and "bond" in yavas and "curious" in yavas, f"slow segment: {yavas!r}")
    check("sozler" not in yavas and "dk önce" not in yavas and "jobs" not in yavas and "t" in degisken,
          "her recent lines (with ages) and the day's numbers stay OUT of every cached segment")
    check("dk önce" in degisken and "jobs $1.00" in degisken and "page A" not in degisken, "the volatile part keeps them")
    sabit = SL.sabit_istem()
    with patch("soul.persona.marks_section", lambda: "### MARKS-LINE"):
        check("MARKS-LINE" not in SL.sabit_istem() and sabit == SL.sabit_istem(), "Eray's marks are NOT in the 1 h prefix")
    # TTL from real gaps
    check(SL._ttl_secimi([20.0] * 10) == "5m", "calls seconds apart: a 5 m entry")
    check(SL._ttl_secimi([1200.0] * 10) == "1h", "calls ~20 min apart: the 1 h entry")
    check(SL._ttl_secimi([9000.0] * 10) == "", "calls hours apart: caching costs more than it saves")
    # a breakpoint only once the slow segment repeats
    SL.reset_for_tests()
    SL.install_for_tests(llm=lambda m: "{}", onbellek=True)
    check(SL.onbellek_karari("seg A", T0) == "", "first time: inline (a change must not cost a write nobody reads)")
    check(SL.onbellek_karari("seg A", T0 + 20) in ("5m", "1h"), "unchanged since the last look: breakpoint")
    check(SL.onbellek_karari("seg B", T0 + 40) == "", "changed: inline again")
    # the message the model gets
    seen: list = []
    SL.install_for_tests(llm=lambda msgs: seen.append(msgs) or '{"karar":"hic","neden":"x"}')
    SL.karar_ver("S", "V", "SLOW", "5m")
    c = seen[0][2]["content"]
    check(isinstance(c, list) and c[0] == {"type": "text", "text": "SLOW", "_lucy_cache": "5m"} and c[1]["text"] == "V",
          f"slow | volatile blocks with the mark: {c}")
    SL.karar_ver("S", "V", "SLOW", "")
    check(seen[1][2]["content"] == "SLOW\n\nV", "no breakpoint: plain text (byte-compatible with before)")
    SL.reset_for_tests()


def provider_renders_the_segments():
    msgs = [{"role": "system", "content": "STABLE"}, {"role": "user", "content": "q"},
            {"role": "system", "content": [{"type": "text", "text": "SLOW", "_lucy_cache": "1h"},
                                           {"type": "text", "text": "VOLATILE"}]}]
    system, out, _r = AP._convert_messages(msgs, "claude-sonnet-5-5")
    check(system == ["STABLE"] and out[-1]["role"] == "system", f"in-place message kept: {out}")
    blocks = out[-1]["content"]
    check(blocks[0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"} and "cache_control" not in blocks[1],
          f"breakpoint after the slow part only: {blocks}")
    with patch.object(AP, "purpose_ttl", lambda p: "5m"):
        req, _j, _c = AP._build_request({"model": "claude-sonnet-5-5", "messages": msgs, "_lucy_purpose": "yasam"}, False)
    sblocks = req["messages"][-1]["content"]
    check(sblocks[0]["cache_control"] == {"type": "ephemeral"}, f"a 1 h segment never follows a 5 m prefix: {sblocks[0]}")
    check(req["system"][0]["cache_control"] == {"type": "ephemeral"}, "the prefix takes the purpose's TTL")
    with patch.object(AP, "purpose_ttl", lambda p: ""):
        req, _j, _c = AP._build_request({"model": "claude-sonnet-5-5", "messages": msgs, "_lucy_purpose": "kirmizi_cizgi"}, False)
    check("cache_control" not in req["system"][0], "a purpose not worth caching sends no breakpoint")
    # top-level system segments (the live voice's marks block)
    msgs2 = [{"role": "system", "content": "KIM"}, {"role": "system", "content": [{"type": "text", "text": "MARKS",
                                                                                   "_lucy_cache": "1h"}]},
             {"role": "system", "content": "CHANGING"}, {"role": "user", "content": "go"}]
    with patch.object(AP, "purpose_ttl", lambda p: "1h"):
        req, _j, _c = AP._build_request({"model": "claude-sonnet-5-5", "messages": msgs2, "_lucy_purpose": "live"}, False)
    sb = req["system"]
    check([b["text"] for b in sb] == ["KIM", "MARKS", "CHANGING"] and sb[1].get("cache_control", {}).get("ttl") == "1h"
          and "cache_control" not in sb[2], f"marks are their own cached block: {sb}")
    # per-purpose TTL from the real gaps
    AP._CALL_T.clear()
    check(AP.purpose_ttl("x") == "5m", "no history: the cheap 5 m write")
    AP._CALL_T["burst"] = [T0 + 10 * i for i in range(10)]
    check(AP.purpose_ttl("burst") == "5m", "called in bursts: 5 m")
    AP._CALL_T["slowish"] = [T0 + 1500 * i for i in range(10)]
    check(AP.purpose_ttl("slowish") == "1h", "every ~25 min: 1 h")
    AP._CALL_T["rare"] = [T0 + 20000 * i for i in range(10)]
    check(AP.purpose_ttl("rare") == "", "a few times a day: no cache (the red-line judge wrote 5012 tokens and read 0)")
    AP._CALL_T.clear()
    # other providers never see the private mark
    out2 = gw._strip_cache_marks(msgs)
    check(out2[2]["content"] == "SLOW\n\nVOLATILE" and msgs[2]["content"][0].get("_lucy_cache") == "1h",
          f"stripped for other providers, the original untouched: {out2[2]}")


# ---------------------------------------------------------------- 4. the one ledger
def ledger_everything():
    day = "2026-11-29"
    metrics._usage = {"days": {day: {}}}
    metrics._dirty = False
    ext = TMP / "usage_extern.jsonl"
    rows = [{"t": 1.0, "gun": day, "amac": "mission_worker", "model": "claude-sonnet-5-5", "usd": 0.5,
             "tok": {"uncached": 1000, "cache_write_5m": 200, "cache_write_1h": 0, "cache_read": 5000, "out": 300},
             "kaynak": "tools/x.py"},
            {"t": 2.0, "gun": day, "amac": "?", "model": "claude-opus-5-5", "usd": 0.25, "tok": {"out": 50}, "kaynak": "y"}]
    ext.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    with patch.object(metrics, "extern_path", lambda: ext), patch.object(metrics, "_is_ledger_owner", lambda: True), \
            patch.object(metrics, "_today", lambda: day):
        n = metrics.extern_merge(force=True)
        n2 = metrics.extern_merge(force=True)
        with ext.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": 3.0, "gun": day, "amac": "yasam", "model": "claude-sonnet-5-5", "usd": 0.1, "tok": {}}) + "\n")
        n3 = metrics.extern_merge(force=True)
        d = metrics._usage["days"][day]
        check(n == 2 and n2 == 0 and n3 == 1, f"each line is merged exactly once: {n} {n2} {n3}")
        check(abs(d["maliyet"]["toplam_usd"] - 0.85) < 1e-9 and abs(d["maliyet"]["dis_usd"] - 0.85) < 1e-9,
              f"their dollars are in the day total: {d['maliyet']}")
        check("dev:mission_worker" in d["amaç_ayrım"] and d["amaç_ayrım"]["dev:mission_worker"]["cache_read"] == 5000,
              "tagged dev:<purpose> with its token split")
        check(d["model_tokens"]["claude-sonnet-5-5"]["cache_write_5m"] == 200, "per-model token columns")
        check(abs(metrics._usage["aylar"][day[:7]]["toplam_usd"] - 0.85) < 1e-9, "and in the month")
    # who writes the journal: only a non-test, non-owner process
    check(not metrics.extern_writer(), "a test never writes the real journal")
    # an unknown Claude id is booked at the dearest rate with a warning, never $0
    metrics._usage = {"days": {day: {}}}
    seen: list = []
    gw._WARNED.clear()
    usage = {"prompt_tokens": 1000, "completion_tokens": 100, "prompt_cache_hit_tokens": 0}
    with patch.object(metrics, "_today", lambda: day), patch.object(gw.log, "warning", lambda m, *a, **k: seen.append(m)):
        gw._record_cost("anthropic", "claude-sonnet-5", usage, "chat")
        gw._record_cost("anthropic", "claude-sonnet-5", usage, "chat")
        usd = metrics._usage["days"][day]["maliyet"]["toplam_usd"]
    want = (1000 * 4.0 + 100 * 20.0) / 1e6 * 2
    check(abs(usd - want) < 1e-9, f"unknown Claude id priced at the dearest rate, not $0: {usd} vs {want}")
    check(len([m for m in seen if "UNPRICED MODEL" in m]) == 1, f"one warning line per id: {seen}")
    # the SERVED model (server-side fallback) is what is billed
    metrics._usage = {"days": {day: {}}}
    resp = type("R", (), {"usage": usage, "model": "claude-sonnet-5"})()
    slot = type("S", (), {"provider": "anthropic", "calls": 0, "key_id": "1", "errors": 0, "disabled": False,
                          "cooldown": 0.0})()
    gw._WARNED.clear()
    with patch.object(metrics, "_today", lambda: day), patch.object(gw.log, "warning", lambda m, *a, **k: seen.append(m)):
        gw._record(slot, "chat", "claude-sonnet-5-5", time.monotonic(), resp)
        mods = metrics._usage["days"][day]["maliyet"]["model"]
    check("claude-sonnet-5" in mods and any("SERVED MODEL DIFFERS" in m for m in seen),
          f"the API answered with another model: priced as that one and shown: {mods}")


# ---------------------------------------------------------------- 5. the week's budget
def period_budget():
    def with_days(today, days):
        metrics._usage = {"days": {d: {"maliyet": {"toplam_usd": u, "kendi_is_usd": o}} for d, (u, o) in days.items()}}
        return patch.object(metrics, "_today", lambda: today)

    with with_days("2026-11-29", {"2026-11-29": (9.46, 0.2)}):
        check(metrics.period()["durum"] == "once" and abs(metrics.daily_limit_usd() - 5.0) < 1e-9,
              "before the period: its even daily share, not the monthly $63")
    with with_days("2026-11-30", {}):
        check(abs(metrics.daily_limit_usd() - 5.0) < 1e-9, "day one: $35 / 7")
    with with_days("2026-12-01", {"2026-11-30": (9.0, 1.0), "2026-12-01": (1.0, 0.0)}):
        per = metrics.period()
        check(per["durum"] == "surer" and per["kalan_gun"] == 6 and abs(per["harcanan_bugunden_once"] - 9.0) < 1e-9,
              f"the month turning inside the week resets nothing: {per}")
        check(abs(metrics.daily_limit_usd() - (35 - 9.0) / 6) < 1e-9, f"floating line: {metrics.daily_limit_usd()}")
        f = metrics.budget_facts()
        check(f["donem_harcanan"] == 10.0 and f["donem_tavan"] == 35.0 and f["donem_kalan_gun"] == 6, f"facts: {f}")
        gw._budget.update(month=None, own_tripped=False, ceiling_tripped=False)
        left, pool, days = gw.own_work_pool()
        check(abs(left - 7.0) < 1e-9 and pool == 8.0 and days == 6, f"her share inside the week: {(left, pool, days)}")
        check(not gw.own_work_paused(), "inside the budget nothing pauses")
    with with_days("2026-12-02", {"2026-11-30": (20.0, 8.0), "2026-12-01": (14.0, 0.0), "2026-12-02": (2.0, 0.0)}):
        gw._budget.update(month=None, own_tripped=False, ceiling_tripped=False)
        check(gw.own_work_paused() and gw.over_ceiling(), "week money spent / her share spent: only her OWN work pauses")
        check(metrics.daily_limit_usd() == 0.0 or metrics.daily_limit_usd() < 0.5, "the line is ~0: economy all the time")
        gw.budget_gate("yasam")   # her mind is not paused by the ceiling (only the dollar fuse pauses it)
        gw.budget_gate("chat")
    with with_days("2026-12-07", {"2026-11-30": (20.0, 0.0)}):
        check(metrics.period()["durum"] == "bitti", "after the period the old monthly logic is back")
    # the dollar fuse
    with with_days("2026-12-01", {"2026-11-30": (9.0, 1.0)}):
        metrics._BG_SPEND.clear()
        metrics._FUSE_USD.update(atti=False, since=0.0)
        thr = metrics.fuse_usd_threshold()
        check(thr is not None and abs(thr - max(1.0, 8 * metrics.daily_limit_usd() / 24)) < 1e-9, f"threshold: {thr}")
        for i in range(5):
            metrics.note_background_spend(0.1, now=T0 + i)
        check(not metrics.fuse_usd_state(now=T0 + 10)["atti"], "normal living does not trip it")
        for i in range(40):   # a slow leak: one call every few seconds
            metrics.note_background_spend(0.1, now=T0 + 20 + i * 5)
        with patch.object(metrics, "background_spend_hour", lambda now=None: 6.0):
            check(metrics.fuse_usd_state(now=T0 + 300)["atti"], "a leak of ~$6/h trips the dollar fuse")
            check(gw.fuse_tripped(), "the gateway reads the same fuse")
            for purpose in ("yasam", "live", "tanima"):
                try:
                    gw.budget_gate(purpose)
                    check(False, f"{purpose} must pause")
                except gw.BudgetPaused:
                    check(True, "")
            for purpose in ("chat", "understand", "kirmizi_cizgi"):
                gw.budget_gate(purpose)   # never raises: Eray's turns and the judge go on
            check(metrics.budget_facts().get("dolar_sigortasi", {}).get("atti"), "her snapshot / the digest can say it")
            txt = SL._gun_rakamlari(False)
            check("DOLAR SİGORTASI" in txt and "Eray'la konuşman" in txt, f"she knows: {txt}")
        check(not metrics.fuse_usd_state(now=T0 + 99999)["atti"], "it lifts by itself as the spend leaves the hour")
    metrics._BG_SPEND.clear()
    metrics._FUSE_USD.update(atti=False, since=0.0)


# ---------------------------------------------------------------- 6. giy, vision
def giy_act_and_vision_route():
    k = SL.coz('{"karar":"giy","giy":"Lucy Home","neden":"üşüdüm"}')
    check(k is not None and k.tur == "giy" and k.kiyafet == "Lucy Home", f"giy parses: {k}")
    check(SL.coz('{"karar":"giy","neden":"x"}') is None, "giy without an outfit name is not an act")
    check("giy" in SL.KARARLAR and SL._ozet_karar(k) == "Lucy Home", "labelled")
    from tools import vision as V

    calls: list = []
    # The outage route (D3, 2026-12-13: the Claude look answers first; these two cases are "Claude gave nothing").
    with patch.object(V, "_look_with_claude", lambda *a, **kw: None), \
            patch.object(V, "GEMINI_API_KEY", "k"), patch.object(V, "OPENROUTER_API_KEY", "k"), \
            patch.object(V, "_send_vision_request", lambda *a, **kw: calls.append("gemini") or "Ekranda bir video."), \
            patch.object(V, "_openrouter_vision", lambda *a, **kw: calls.append("openrouter") or "x"):
        V.reset_dead_for_tests()
        out = V.analyze_frame_fast("AAAA", "ne var?", max_tokens=32)
    check(out == "Ekranda bir video." and calls == ["gemini"],
          f"a small caption goes to the route that answers (Gemini key) first, OpenRouter (no credit) is not tried: {calls}")
    with patch.object(V, "_look_with_claude", lambda *a, **kw: None), \
            patch.object(V, "GEMINI_API_KEY", "k"), patch.object(V, "OPENROUTER_API_KEY", "k"), \
            patch.object(V, "_send_vision_request", lambda *a, **kw: calls.append("gemini") or "EKRAN ANALİZ HATASI: x"), \
            patch.object(V, "_openrouter_vision", lambda *a, **kw: calls.append("openrouter") or "yedek"):
        V.reset_dead_for_tests()
        calls.clear()
        out = V.analyze_frame_fast("AAAA", "ne var?", max_tokens=32)
    check(out == "yedek" and calls[0] == "gemini" and "openrouter" in calls, f"Gemini failing -> OpenRouter is the fallback: {calls}")


def run():
    for fn in (propensity_from_evidence, soft_wake_gate, evidence_after_a_look, decided_is_delivered,
               slow_segment_and_ttl, provider_renders_the_segments, ledger_everything, period_budget,
               giy_act_and_vision_route):
        fn()
        print(f"  ok  {fn.__name__}")
    print(f"WAKE COST 6D TESTS PASSED ({PASS} checks)")


if __name__ == "__main__":
    run()
