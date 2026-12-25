"""Lean context, slice 1 (design `.superpowers/sdd/2026-12-14-lean-context/DESIGN.md` §1).

What this proves, on a fixed fake state (no network, no live process):
- switch OFF (`JARVIS_PROMPT_LEAN=0`; default ON): `_build_context` output is byte-identical to the one recorded before the change
  (`tests/fixtures/lean_off_golden.json`, produced by the pre-change code; the full path and the tool lane are unchanged);
- switch ON (default), chat lane: the per-turn block is within `prompt.lean_budget_chars`, holds / screen / presence survive a cut,
  a non-"lucy" reading is stated as a fact, the profile is NOT in the per-turn block but IS in the static prompt (the Eray
  card, with the moved fixed rules added once), no new cache breakpoint; the tool lane keeps the full block and a lean chat
  turn that escalates is rebuilt as the full tool-lane block.
Regenerate the golden from the pre-change code with `python tests/lean_context_test.py --regen-golden <old brain_context.py>`.
"""
import contextlib
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="lean_ctx_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ.pop("JARVIS_PROMPT_LEAN", None)

GOLDEN = ROOT / "tests" / "fixtures" / "lean_off_golden.json"
PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


# ------------------------------------------------------------------ the fixed fake state
SCREEN = ("[EKRAN DURUMU] Ekranda şu an (4 sn önce doğrulandı, pencere başlıklarından): ön plandaki pencerenin başlığı "
          "«brain.py - Jarvis - Visual Studio Code» — 25 dk'dır önde, yeni değil; monitörler: 1 «Opera - YouTube»; "
          "medya: oynuyor «Elraenn GTA VI» (kanıt); ekranın içi: görülmedi (bunlar yalnız başlık; içini görmek için bakman gerekir). "
          "Ekranla ilgili soruda BU satır geçmişteki eski gözlemlerden önce gelir; burada olmayan sahneyi uydurma ve "
          "'bilinmiyor'u 'yok' diye söyleme.")
FACTS = "Tuttukların:\n- ab12 «sakin, kısık sesle» — Eray, 5 gün önce\n" + "Tutma eli: ..."
OVERHEARD = ("[SANA SÖYLENMEYEN, DUYDUĞUN SÖZLER]: Mikrofon son dakikalarda şunları da duydu: «Almyra gel şuraya» (14:02, "
             "başkasına). Bunların hiçbiri sana verilmiş bir istek değildir.")
MOOD = "\n".join([
    "[DUYGULARIM — tek doğru kaynak; sayı değil his]",
    "- Genel: keyifli. Eray'la bağın: yakın arkadaş.",
    "- Hislerin: hafif oyunbazlık, keyfin yerinde.",
    "- Nedenleri (yeniden eskiye): 10 dk önce: Eray şakalaştı → keyfin arttı.",
    "- Kırgınlık hatıraların (yaşandı, unutmadın): " + "Eray bir akşam sözünü kesti (3 gün önce; sönüyor; geçti). " * 4,
    "- Son yarım saat: yükselen.",
    "- Eray'ın son konuşmalarının tonu: neşeli.",
    "- Eray'ın şu anki hâli: oyun oynuyor.",
    "- KURAL: Hislerinin nedeni yalnız burada ve bilinç bloğunda yazanlardır. Burada olmayan bir sebep UYDURMA.",
])
BLOCK = "\n".join(["## LUCY BİLİNÇ ANLIK GÖRÜNTÜSÜ (tek doğru kaynak)", "- Beden: duruş=ayakta | yüz ifaden=happy",
                   "- Eray şu an: oyun", "- Eray hakkında izlenimlerin: «oyun oynarken az konuşur»."] + ["- uzun satır " * 40] * 20)
LONG_DESC = "Eray Hatay İskenderun'da yaşıyor ve orada çok uzun zamandır bir arkadaş grubuyla düzenli buluşuyor. " * 6


def _entities():
    return [
        {"id": 1, "name": "Valorant", "entity_type": "habit", "description": LONG_DESC, "updated_at": "2026-12-12 10:00:00",
         "status": "active", "_meta": {}, "score": 9.0},
        {"id": 2, "name": "Dişçi randevusu", "entity_type": "event", "description": "Yarın 11:00 dişçi.",
         "updated_at": "2026-12-13 10:00:00", "status": "active", "_meta": {}, "score": 6.5},
        {"id": 3, "name": "Koşu", "entity_type": "habit", "description": "Haftada iki kez koşuyor.",
         "updated_at": "2026-12-01 10:00:00", "status": "active", "_meta": {}, "score": 4.0},
        {"id": 4, "name": "Makarna", "entity_type": "other", "description": "Tuzlu sever.",
         "updated_at": "2026-12-01 10:00:00", "status": "active", "_meta": {}, "score": 3.2},
        {"id": 5, "name": "Gürültü", "entity_type": "other", "description": "Alakasız.",
         "updated_at": "2026-12-01 10:00:00", "status": "active", "_meta": {}, "score": 1.5},
        {"id": 6, "name": "Komşu", "entity_type": "other", "description": "Bir komşu.", "updated_at": "2026-12-01 10:00:00",
         "status": "active", "_meta": {}, "is_neighbor": True},
    ]


PROFILE = [
    {"id": 10, "name": "Eray", "entity_type": "person", "description": "Hatay İskenderun'da yaşıyor, yazılımcı.",
     "updated_at": "2026-12-01 10:00:00", "status": "active", "_meta": {}},
    {"id": 11, "name": "Valorant", "entity_type": "habit", "description": "Oynuyor.", "updated_at": "2026-12-01 10:00:00",
     "status": "active", "_meta": {}},
]


@contextlib.contextmanager
def fake_state(mod, *, history_len=2):
    """Every leaf the turn block reads is fixed; `mod` is the brain_context module under test."""
    from core import brain_context  # noqa: F401  (the new module: other patches target shared leaves)
    g = SimpleNamespace(avoid_hint=lambda: "«hay hay» hitabını art arda kullanma")
    fake_hist = [{"role": "user", "content": "x"}] * history_len
    with contextlib.ExitStack() as st:
        st.enter_context(patch("soul.persona.identity", return_value="IDENTITY"))
        st.enter_context(patch("soul.persona.modes", return_value={"voice": "VOICE MODE"}))
        st.enter_context(patch.object(mod, "directive_instruction", return_value="DIRECTIVE"))
        st.enter_context(patch.object(mod, "_now_context", return_value="[ŞU AN]: 14 Aralık 2026 Pazartesi, 08:00 (yerel saat)."))
        st.enter_context(patch.object(mod, "_fmt_when", return_value="T"))
        st.enter_context(patch.object(mod, "format_session_context", return_value="[ÖNCEKİ KONUŞMALARIN ÖZETİ]\nözet metni " * 30))
        st.enter_context(patch("core.consciousness.prompt_block", return_value=BLOCK))
        st.enter_context(patch("perception.screen_state.prompt_line", return_value=SCREEN))
        st.enter_context(patch("core.understanding.turn_facts.turn_facts", return_value=FACTS))
        st.enter_context(patch("core.memory_gist.snippet", return_value="[SON KONUŞMA ÖZETİ]\nEray: selam\nsen: merhaba"))
        st.enter_context(patch("memory.database.get_history", return_value=fake_hist))
        st.enter_context(patch("core.mind.guard", return_value=g))
        st.enter_context(patch("core.self_awareness.load_manifest", return_value={"version": "9.9", "capabilities": {"tested": [1, 2]}}))
        st.enter_context(patch("core.self_awareness._chat_model_label", return_value="eu.anthropic.claude-sonnet-4-6 (beyin: claude)"))
        st.enter_context(patch("core.self_awareness._first_model", return_value="eu.anthropic.claude-sonnet-4-6"))
        st.enter_context(patch("core.self_awareness.get_memory_stats", return_value=(0, 0)))
        st.enter_context(patch("core.task_engine.hooks.list_lines", return_value=["- görev A: sürüyor"]))
        yield


def jarvis_stub():
    job = {"id": 7, "kind": "reminder", "title": "çamaşır", "run_at": 4102444800, "interval_sec": 0}
    task = SimpleNamespace(id="t1", status="running", title="araştırma", result="", error="", progress="yarı")
    return SimpleNamespace(available_tools=[], mcp_tool_names=set(), tool_definitions=[1, 2, 3],
                           scheduler=SimpleNamespace(list_jobs=lambda limit=6: [job]),
                           tasks=SimpleNamespace(list_tasks=lambda: [task]), _session_min_id=None)


CASES = {
    "chat": dict(needs_tools=False, manage_only=False, memory_context="FULL MEMORY " * 50, voice_mode=False,
                 interrupted_context=None, routed_query=""),
    "tool": dict(needs_tools=True, manage_only=False, memory_context="FULL MEMORY " * 50, voice_mode=True,
                 interrupted_context=None, routed_query="fiyat ara"),
    "manage": dict(needs_tools=True, manage_only=True, memory_context="", voice_mode=False,
                   interrupted_context=None, routed_query=""),
    "chat_voice_cut": dict(needs_tools=False, manage_only=False, memory_context="m", voice_mode=True,
                           interrupted_context={"remaining": "kalan söz", "cut_word": "şey"}, routed_query=""),
}


def run_cases(mod, **extra):
    out = {}
    for name, kw in CASES.items():
        with fake_state(mod):
            parts, dyn = mod.ContextMixin._build_context(jarvis_stub(), "selam naber", **kw, **extra)
        out[name] = {"parts": list(parts), "dyn": list(dyn)}
    return out


def load_old(path):
    spec = importlib.util.spec_from_file_location("old_brain_context", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# ------------------------------------------------------------------ checks
def off_path_identical():
    """Switch OFF (`JARVIS_PROMPT_LEAN=0`): every lane's (parts, dyn) equals what the code produced before this change."""
    from core import brain_context as bc

    old = os.environ.get("JARVIS_PROMPT_LEAN")
    os.environ["JARVIS_PROMPT_LEAN"] = "0"
    try:
        golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
        got = run_cases(bc)
        for name in CASES:
            check(got[name]["parts"] == golden[name]["parts"], f"{name}: static parts byte-identical with the switch off")
            check(got[name]["dyn"] == golden[name]["dyn"], f"{name}: dynamic block byte-identical with the switch off: "
                  f"{[i for i, (a, b) in enumerate(zip(got[name]['dyn'], golden[name]['dyn'])) if a != b]}")
        from core import config

        os.environ.pop("JARVIS_PROMPT_LEAN", None)
        check(config.get("prompt.lean") is True and config.get("prompt.lean_budget_chars") == 4000,
              "defaults: on unless JARVIS_PROMPT_LEAN=0, 4000")
        # an explicit `lean=False` is today's path even with the switch on, on every lane (the tool-lane rebuild)
        os.environ["JARVIS_PROMPT_LEAN"] = "1"
        got2 = run_cases(bc)
        check(got2["manage"] == golden["manage"], "switch on: the manage lane is unchanged")
        check(got2["tool"] != golden["tool"], "switch on: the tool lane is lean (tool_lane_lean)")
        check(run_cases(bc, lean=False)["tool"] == golden["tool"], "lean=False forces today's tool block")
        check(run_cases(bc, lean=False)["chat"] == golden["chat"], "lean=False forces today's chat block")
        os.environ["JARVIS_PROMPT_LEAN"] = "0"
        from core.understanding import turn_facts

        kw = dict(anlam="Eray akşam yemeğini soruyor", guven=0.7)
        check(turn_facts.meaning_line(SimpleNamespace(kime="baska", **kw)) == "", "off: a non-lucy reading is hidden (as before)")
        check("[ANLAMA]" in turn_facts.meaning_line(SimpleNamespace(kime="lucy", **kw)), "the lucy reading is as before")
        check(turn_facts.meaning_line(SimpleNamespace(kime="lucy", **kw)) == turn_facts.meaning_line(SimpleNamespace(kime="lucy", **kw), lean=True),
              "the lucy reading is the same line on and off")
    finally:
        if old is None:
            os.environ.pop("JARVIS_PROMPT_LEAN", None)
        else:
            os.environ["JARVIS_PROMPT_LEAN"] = old


def _lean_env():
    os.environ["JARVIS_PROMPT_LEAN"] = "1"
    return contextlib.ExitStack()


def _fake_lean_sources(st, anlam_box=None):
    """Realistic fake state for the lean block: consciousness snapshot, holds, presence, memory retrieval."""
    from core.mind import rapport
    from core.nervous_system import consciousness as ns
    from memory import retrieval

    snap = ns.ConsciousnessSnapshot(pose="standing", emotion_label="happy", mood_line=MOOD, bond_stage="friend",
                                    raw={"emotion": "happy", "place": {"screen": "1"}}, lucy_activity={})
    st.enter_context(patch.object(ns, "snapshot", return_value=snap))
    st.enter_context(patch("core.mind.initiative.describe", return_value={"activity": "diğer", "title": "Opera"}))
    st.enter_context(patch("core.presence.prompt_line", return_value="- Eray bilgisayarın başında."))
    st.enter_context(patch("core.understanding.overheard.fact_line", return_value=OVERHEARD))
    st.enter_context(patch("core.understanding.overheard.quoted_texts", return_value=""))
    st.enter_context(patch("core.understanding.overheard.texts", return_value=""))
    st.enter_context(patch("core.understanding.turn_facts.unread_texts", return_value=""))
    st.enter_context(patch("core.understanding.turn_facts.unread_line", return_value=""))
    st.enter_context(patch("core.understanding.turn_facts.reading_for", return_value=""))
    st.enter_context(patch("core.nervous_system.consciousness.failures_line", return_value=""))
    st.enter_context(patch("memory.sessions.get_recent_summaries", return_value=[
        {"summary": "- Valorant antrenmanı konuşuldu. Sonra dişçi. " + "Uzun özet. " * 80, "created_at": "2026-12-05 10:00:00",
         "ilk": "2026-12-05 09:00:00", "son": "2026-12-05 10:00:00"}]))
    rapport.reset_for_tests(str(TMP / f"rapport_{time.monotonic_ns()}.json"))
    now = time.time()
    for i in range(8):
        rapport.note_legacy_rule(f"bir dakika susar mısın {i}", now - (5 + i) * 86400)
    st.enter_context(patch.object(retrieval, "retrieve_memory", return_value={"entities": _entities(), "relations": [
        {"source_name": "Eray", "relation_type": "oynar", "target_name": "Valorant"}]}))
    st.enter_context(patch.object(retrieval, "profile_entities", return_value=PROFILE))


def lean_block():
    from core import brain_context as bc
    from memory import retrieval

    box = {"ev": threading.Event(), "anlam": SimpleNamespace(kime="baska", anlam="Eray Almyra'ya sesleniyor", guven=0.7)}
    box["ev"].set()
    try:
        with _lean_env() as st, fake_state(bc):
            _fake_lean_sources(st)
            message = "valorant oynayalım mı"
            full_mem = retrieval.format_memory_context(message)   # the full text is built as ever; the lean one is stored beside
            parts, dyn = bc.ContextMixin._build_context(
                jarvis_stub(), message, needs_tools=False, manage_only=False, memory_context=full_mem, voice_mode=False,
                interrupted_context=None, routed_query="", lean=None, anlam_box=box)
            block = "\n\n".join(dyn)
            static = "\n\n".join(parts)
            # --- size
            check(len(block) <= 4000, f"lean block within the budget: {len(block)}")
            check(len(block) < 0.4 * len("\n\n".join(run_cases_chat_full(bc))), "…and far smaller than the full block")
            # --- protected: the screen line, the presence section and the holds are whole
            check(SCREEN in block, "screen line whole")
            check("[ORTAM]" in block and OVERHEARD in block and "- Eray bilgisayarın başında." in block, "presence section whole")
            holds = [ln for ln in block.splitlines() if ln.startswith("- ") and "«bir dakika susar mısın" in ln]
            check(len(holds) == 5 and all(len(ln) < 130 for ln in holds), f"holds: 5 short lines: {holds[:2]}")
            check("(+3 eski tutma" in block, "the rest of the holds is one count line")
            # --- non-lucy reading as a fact
            check("[ANLAMA]" in block and "başka birine söylenmiş" in block and "güveni 0.70" in block
                  and "cevap verip vermemek senin" in block, "a non-lucy reading is stated as a fact")
            # --- memory: top 3 above the floor, trimmed, no profile / relations
            check("[HAFIZA" in block and block.count("\n- Valorant (") + block.count("\n- Dişçi randevusu (") + block.count("\n- Koşu (") == 3,
                  "memory: the three best records")
            check("Makarna" not in block and "Gürültü" not in block and "Komşu" not in block, "memory: 4th, below-floor and neighbour records left out")
            check("Bağlantılar" not in block and "oynar" not in block, "memory: no relations")
            check("İskenderun'da yaşıyor, yazılımcı" not in block, "the profile is not in the per-turn block")
            check(all(len(ln) <= 330 for ln in block.splitlines() if ln.startswith("- Valorant (")), "memory descriptions cut")
            # --- body + feelings, no rules
            check("- Beden: duruş=ayakta" in block and "- Genel: keyifli" in block and "- Hislerin:" in block, "body and feelings lines")
            check("KURAL" not in block and "Kırgınlık hatıraların" not in block, "the rule and the long feelings lines are gone")
            # --- the last conversation: a bounded dated digest (no pointer duplicate) + the gist tail
            check("[ÖNCEKİ KONUŞMALARIN ÖZETİ — tarihli hatıra" in block and "konuşma: 05.12" in block
                  and "Valorant antrenmanı konuşuldu." in block, "digest: dated summary in the block")
            check("Son konuşmanız:" not in block, "no separate pointer duplicating the digest")
            check("[SON KONUŞMA ÖZETİ]" in block, "the gist tail while the session is young")
            check(block.rstrip().endswith("içinde Eray'a söylediğin öğüt, uyarı ve hatırlatmaları o duydu. Şimdi onun bu sözüne cevap veriyorsun: "
                                          "söylenmiş bir kaygıyı bu cevaba yeniden eklemen için konuyu onun açması ya da yeni bir şey olması gerekir.")
                  or "[SOHBET AKIŞI]" in dyn[-1], "[SOHBET AKIŞI] is last")
            check("[YETENEK ENVANTERİ" not in block and "KESİN KURAL" not in block and "Ekran arka plandır" not in block
                  and "konuşma tanıma sisteminin" not in block and "Bırakmak senin elinde" not in block, "the fixed rules are not repeated per turn")
            # --- static: the card and the moved rules, once, in the existing parts (no new breakpoint)
            check("[ERAY KARTI" in static and "İskenderun'da yaşıyor, yazılımcı" in static, "the profile is in the static prompt (Eray card)")
            check(retrieval.profile_card() and len(retrieval.profile_card()) <= retrieval.CARD_MAX_CHARS + 120, "card bounded")
            check("Alışkanlıkları" in static and "Oynuyor." not in static, "card: a habit is named, its day-note description is not")
            for needle in ("KESİN KURAL", "Hislerinin nedeni yalnız burada", "Bırakmak senin elinde", "konuşma tanıma sisteminin",
                           "Ekran arka plandır", "Köşeli başlıklı notlar"):
                check(static.count(needle) == 1, f"static says once: {needle}")
            # 2026-12-15 talk tuning: no version/tool count, no machine sentence ("yetkim yok") in what she reads
            check("[YETENEK ENVANTERİ" not in static and "yetkim yok" not in static, "static: no inventory, no machine sentence")
            from core import brain
            with patch("soul.persona.marks_section", return_value="MARKS"):
                msg = brain._system_message(parts)
            check(isinstance(msg["content"], list) and len(msg["content"]) == 3
                  and sum(1 for b in msg["content"] if b.get("_lucy_cache")) == 2, "static prompt keeps 3 blocks / the same 2 cache marks")
            check(len(parts) == len(json.loads(GOLDEN.read_text(encoding="utf-8"))["chat"]["parts"]) + 1, "exactly one added static part")
            sizes = (len(block), len("\n\n".join(run_cases_chat_full(bc))), len(static))
            print(f"  sizes: lean block {sizes[0]}, full block {sizes[1]}, static {sizes[2]}")
    finally:
        os.environ.pop("JARVIS_PROMPT_LEAN", None)


def run_cases_chat_full(bc):
    """The full chat block with the heavy fake sections of today (what the lean block replaces)."""
    with fake_state(bc):
        _p, dyn = bc.ContextMixin._build_context(jarvis_stub(), "x", **{**CASES["chat"], "memory_context": "M" * 7000}, lean=False)
    return dyn


def protected_under_pressure():
    """A tiny budget cuts the long sections; screen, presence and holds stay whole."""
    from core import brain_context as bc
    from memory import retrieval

    try:
        with _lean_env() as st, fake_state(bc):
            _fake_lean_sources(st)
            st.enter_context(patch("core.config.get", side_effect=lambda k, *a: 600 if k == "prompt.lean_budget_chars" else
                                   __import__("core.config", fromlist=["x"]).SETTINGS[k].default))
            full_mem = retrieval.format_memory_context("valorant oynayalım mı")
            _p, dyn = bc.ContextMixin._build_context(jarvis_stub(), "valorant oynayalım mı", needs_tools=False, manage_only=False,
                                                     memory_context=full_mem, voice_mode=False, interrupted_context=None,
                                                     routed_query="", lean=True)
            block = "\n\n".join(dyn)
            check(SCREEN in block and OVERHEARD in block, "tiny budget: screen and presence untouched")
            check(sum(1 for ln in block.splitlines() if "«bir dakika susar mısın" in ln) == 5, "tiny budget: holds untouched")
    finally:
        os.environ.pop("JARVIS_PROMPT_LEAN", None)


def pieces():
    """The helpers on their own."""
    from core.mind import rapport as R
    from core.nervous_system import consciousness as ns
    from memory import retrieval
    from core.understanding import turn_facts

    # retrieval: the lean text of one retrieval
    text = retrieval._lean_text(_entities())
    lines = text.splitlines()
    check(len(lines) == 4 and lines[0].startswith("[HAFIZA"), f"lean memory: header + 3 records: {len(lines)}")
    check(lines[1].startswith("- Valorant (") and len(lines[1]) < 330 and lines[1].endswith("…"), "best first, description cut")
    check(retrieval._lean_text([e for e in _entities() if e.get("score", 0) < 3 or e.get("is_neighbor")]) == "", "nothing above the floor: no section")
    retrieval._stash_lean("q", "L")
    check(retrieval.take_lean("q") == "L" and retrieval.take_lean("other") == "", "take_lean is keyed by the query")
    # holds, short form
    R.reset_for_tests(str(TMP / f"rapport_{time.monotonic_ns()}.json"))
    now = time.time()
    R.note_legacy_rule("sakin, kısık sesle", now - 5 * 86400)
    short = R.standing_lines(short=True)
    check(short[0] == "Tuttukların:" and short[1].startswith("- ") and "«sakin, kısık sesle» (Eray, 5 gün önce" in short[1], short)
    check(R.HOLD_HANDS not in short and sum(len(x) for x in short) < 250, "short holds: no drop instruction (static), compact")
    check(R.standing_lines()[-1] == R.HOLD_HANDS or R.HOLD_HANDS in R.standing_lines(), "the full form is as before")
    R.reset_for_tests(str(TMP / f"rapport_{time.monotonic_ns()}.json"))
    check(R.standing_lines(short=True) == [], "no holds: nothing")
    # consciousness lean lines
    snap = ns.ConsciousnessSnapshot(pose="sitting", emotion_label="happy", mood_line=MOOD, raw={"emotion": "happy"})
    lines = snap.lean_lines()
    check(lines[0].startswith("- Beden: duruş=yerde oturuyor") and any(ln.startswith("- Genel") for ln in lines)
          and not any("KURAL" in ln or "Kırgınlık" in ln for ln in lines)
          and any("izlenimin: neşeli." in ln for ln in lines)
          and any("izlenimin: oyun oynuyor." in ln for ln in lines), lines)
    # reading line
    r = turn_facts.meaning_line(SimpleNamespace(kime="kendi", anlam="Eray kendi kendine konuşuyor", guven=0.8), lean=True)
    check("kendi kendine" in r and "0.80" in r, r)
    check(turn_facts.meaning_line(SimpleNamespace(kime="baska", anlam="x", guven=0.9), lean=True) != "", "baska stated when lean")
    check(turn_facts.meaning_line(SimpleNamespace(kime="baska", anlam="", guven=0.9), lean=True) == "", "an empty reading says nothing")


def tool_lane_rebuild():
    """A lean chat turn that escalates is rebuilt as the tool lane's lean block (+ what the caller added after the build)."""
    from core import brain_context as bc
    from core.turn import lean_context
    from core.turn.reply_context import ReplyContext

    box = {"ev": threading.Event(), "anlam": SimpleNamespace(kime="lucy", anlam="Eray ekranı soruyor", guven=0.9)}
    box["ev"].set()
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    kw = dict(memory_context="FULL MEMORY " * 50, voice_mode=True, interrupted_context=None, routed_query="fiyat ara")
    try:
        with _lean_env() as st, fake_state(bc):
            _fake_lean_sources(st)
            jar = jarvis_stub()
            jar._build_context = lambda message, **k: bc.ContextMixin._build_context(jar, message, **k)
            tools = False
            def build():
                return jar._build_context("selam naber", needs_tools=tools, manage_only=False, anlam_box=box, **kw)
            view = ReplyContext(build, box, voice_mode=False, lean=True, test=False, plan=None)
            parts, dyn = view.assemble()
            dyn.append("[VETO]")
            tools = True
            view.enter_tools(parts, None)
            check(parts[1] == bc.TOOL_SYSTEM_ADDON.strip() and parts[:1] == golden["tool"]["parts"][:1], "escalation: the static prompt is the tool lane's")
            check("LUCY BİLİNÇ ANLIK" not in "\n".join(dyn) and "[SİSTEM DURUMU" in "\n".join(dyn), "escalation: the lean tool-lane block")
            check(dyn[-2].startswith("[ANLAMA]") and dyn[-1] == "[VETO]", f"escalation: the reading and the caller's lines follow: {dyn[-3:]}")
            line = lean_context.chat_lane_line(True)
            check(line.count(lean_context.CHAT_ACK_FACT) == 1 and bc.PAST_WORK_FACT in line,
                  "chat lane line: chat ack fact once, past-work evidence still present")
            check(lean_context.CHAT_ACK_FACT not in lean_context.chat_lane_line(False),
                  "chat lane line without escape: no chat ack fact")
    finally:
        os.environ.pop("JARVIS_PROMPT_LEAN", None)


def tool_lane_lean():
    """Switch on, tool lane: the chat lane's lean block + the tool facts; none of the full block's bulk (slice 5)."""
    from core import brain_context as bc
    from memory import retrieval

    box = {"ev": threading.Event(), "anlam": SimpleNamespace(kime="lucy", anlam="Eray fiyat soruyor", guven=0.9)}
    box["ev"].set()
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    try:
        with _lean_env() as st, fake_state(bc):
            _fake_lean_sources(st)
            message = "valorant oynayalım mı"
            full_mem = retrieval.format_memory_context(message)
            parts, dyn = bc.ContextMixin._build_context(
                jarvis_stub(), message, needs_tools=True, manage_only=False, memory_context=full_mem, voice_mode=True,
                interrupted_context=None, routed_query="fiyat ara", lean=None, anlam_box=box)
            block, static = "\n\n".join(dyn), "\n\n".join(parts)
            full = "\n\n".join(golden["tool"]["dyn"])
            check(len(block) < 0.4 * len(full), f"tool lane: far smaller than the full block ({len(block)} vs {len(full)})")
            check(parts[1] == bc.TOOL_SYSTEM_ADDON.strip() and parts[0] == golden["tool"]["parts"][0], "tool lane: the same persona and addon")
            check(parts[2:4] == golden["tool"]["parts"][2:4] and parts[4].startswith("[SABİT BİLGİLER"), "voice part, directive, then the fixed facts")
            check(static.count("KESİN KURAL") == 1 and "[ERAY KARTI" in static and "[YETENEK ENVANTERİ" not in static, "rules, card: static, once; no inventory")
            for needle in ("LUCY BİLİNÇ ANLIK", "[ÖNCEKİ KONUŞMALARIN ÖZETİ]", "KESİN KURAL", "[YETENEK ENVANTERİ", "Bağlantılar",
                           "İskenderun'da yaşıyor, yazılımcı"):
                check(needle not in block, f"tool lane block leaves out: {needle}")
            check(SCREEN in block and "[ORTAM]" in block and "«bir dakika susar mısın" in block, "the screen, presence and holds stay")
            check("[SİSTEM DURUMU" in block and "[NİYET İPUCU]: Temiz görev/arama odağı -> fiyat ara" in block
                  and bc.VOICE_TOOL_ANSWER_NOTE in block, "the tool facts: runtime, intent, spoken-answer note")
            check("[ZAMANLANMIŞ İŞLER]" in block and "çamaşır" in block and "araştırma" in block, "open jobs and tasks stay")
            check("[HAFIZA" in block and "Bağlantılar" not in block, "the best records, no profile and relations")
            more = [dict(_entities()[0], id=20 + i, name=f"Kayıt{i}", score=5.0 - i * 0.1) for i in range(4)] + _entities()
            check(retrieval._lean_text(more).count("\n- ") == 3 and retrieval._lean_text(more, retrieval.LEAN_TOP_TOOL).count("\n- ") == 5
                  and "Makarna" not in retrieval._lean_text(more, 9), "the tool lane's text holds 5 records, the chat lane's 3; none below the floor")
            retrieval._stash_lean("q2", "L3", "L5")
            check(retrieval.take_lean("q2") == "L3" and retrieval.take_lean("q2", True) == "L5" and retrieval.take_lean("zz", True) == "",
                  "take_lean: the chat text, or the tool lane's longer one")
            check("[ANLAMA]" not in block, "the reading of the sentence is the brain's to add (once)")
            check(dyn[-1].startswith("[SOHBET AKIŞI]"), "[SOHBET AKIŞI] is last")
            check(len(parts) == len(json.loads(GOLDEN.read_text(encoding="utf-8"))["tool"]["parts"]) + 1, "one added static part")
            os.environ["JARVIS_PROMPT_LEAN"] = "0"
            _p, _d = bc.ContextMixin._build_context(
                jarvis_stub(), message, needs_tools=True, manage_only=False, memory_context=full_mem, voice_mode=True,
                interrupted_context=None, routed_query="fiyat ara", lean=None)
            check(not any("[SOHBET AKIŞI]" in d for d in _d) or len("\n\n".join(_d)) > 4000, "switch off: the full tool block")
    finally:
        os.environ.pop("JARVIS_PROMPT_LEAN", None)


def brain_wiring():
    """Both speculative paths honour a real change in requested reasoning."""
    src = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    check(len(src.splitlines()) <= 1600, f"core/brain.py stays under its 1600-line guardrail: {len(src.splitlines())}")
    check("gate.effort = messages[_dyn_idx]" in src and "view=view" in src, "the gate uses the actual initial effort and context")
    check("view.enter_tools(parts, cap_plan)" in src and "lean=_lean_turn or None" in src,
          "lean: tool-lane rebuild + the tool lane decides its own block")
    # the gate cannot trip on a rethink without an effort level (lane.py: `_rethink` is set only for a known effort)
    from core.turn import lane
    gate = lane.LaneGate.__new__(lane.LaneGate)
    gate.effort = ""
    gate._rethink = None
    check(gate.take_rethink() is None, "no effort -> nothing to redo")


def main():
    if "--regen-golden" in sys.argv:
        old = load_old(sys.argv[sys.argv.index("--regen-golden") + 1])
        from core import brain_context as new

        a, b = run_cases(old), run_cases(new)
        assert a == b, "the refactored builder differs from the old one"
        GOLDEN.write_text(json.dumps(a, ensure_ascii=False, indent=1), encoding="utf-8")
        print("golden written", GOLDEN)
        return 0
    for fn in (off_path_identical, pieces, lean_block, protected_under_pressure, tool_lane_rebuild, tool_lane_lean, brain_wiring):
        fn()
        print(f"ok  {fn.__name__}")
    print(f"lean_context_test: {PASS} checks passed")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as e:
        print(f"FAIL: {e}")
        sys.exit(1)
