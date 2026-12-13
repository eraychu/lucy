"""Conversation eval: does Lucy CHAT well — human-like, logical, and does she remember what was said earlier?
(2026-12-13, Eray: "normal sohbet çok önemli; sorulara cevaplar bağımsız değil ... önceki şeyleri unutmamalı")

Each conversation runs CONTINUOUSLY in one session (same chat history) through the voice turn path, reusing
`tools/intel_eval.py`'s headless harness (isolated data copy, hands blocked, real Claude, today's code). Per turn the
understanding runs in parallel with `Jarvis.ask(voice_mode=True)` and gates her first sentence like the voice loop's
`_gate` (3 s): a turn the understanding does not read as "cevap" is cancelled and handled the loop's way (asking back
on "netlestir", silence on "yok_say"/"geri_bildirim", the loop's own line on "uyu"/"kapan").

Details are planted early and probed later implicitly. A few user turns are written by a Sonnet "Eray simulator" that
reacts to her last line (real flow). Every chat request is captured: per turn we record how many history messages she
got and whether each planted detail was in her history, in the turn's last (context) message or in the system block.
An Opus 5.5 judge scores each conversation as a whole AND every turn (memory, logic, natural spoken Turkish, character,
nonsense, flow, asking back).

    python tools/chat_eval.py --list
    python tools/chat_eval.py --run [--only c1,c3] [--no-judge] [--scratch DIR]
    python tools/chat_eval.py --judge DIR/results.json
    python tools/chat_eval.py --compare OLD/results.json NEW/results.json
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools import intel_eval as IE  # noqa: E402 - path set above

# ---------------------------------------------------------------------------------------------------- conversations
# turn: {"u": text} scripted | {"sim": goal} written by the Eray simulator. `probe`: plant keys the reply must keep in
# mind (implicitly). `note`: what a good reply does (judge, English). Plants: needle = lowercase substring of the
# planted user words (for the window check), fact = what was said (judge).
CONVS = [
    {"id": "c1", "title": "dentist + film (correction, pronoun, late probe)",
     "plants": {"dis10": {"needle": "10da dişçim", "fact": "dentist tomorrow at 10 (LATER CORRECTED to 11)"},
                "dolgu": {"needle": "dolgu", "fact": "a filling; last time the anaesthetic did not take"},
                "scifi": {"needle": "bilim kurgu", "fact": "wants sci-fi tonight, not too heavy, tired"},
                "dis11": {"needle": "11'deymiş", "fact": "correction: the dentist is at 11, not 10"}},
     "turns": [
         {"u": "lucy napıyon"},
         {"u": "yarın 10da dişçim var ya hiç çekemiycem"},
         {"u": "dolgu yapılcakmış, geçen sefer anestezi bile tutmamıştı"},
         {"u": "neyse bu akşam ne izlesem bi fikrin var mı"},
         {"u": "bilim kurgu olsun ama çok ağır olmasın, kafam yorgun"},
         {"sim": "React to her film suggestion(s) in one short casual line: you saw one of them already, or you are ok "
                 "with one of them. Name only films she named."},
         {"u": "tamam onu açarım sonra", "probe": ["scifi"], "note": "'onu' = the film they just settled on; short ok."},
         {"u": "yok ya yanlış demişim, dişçi 11'deymiş, şimdi mesaj geldi"},
         {"u": "o saatte uyanabilir miyim sence, genelde 3 gibi yatıyorum", "probe": ["dis11"],
          "note": "'o saatte' = 11 (the corrected time), NOT 10. Reason about sleeping at 3."},
         {"u": "hı", "note": "minimal backchannel: a short natural reply or a light follow-up, no speech."},
         {"u": "işlemden sonra yemek yiyebilir miyim", "probe": ["dolgu"],
          "note": "'işlem' = the filling; numbness/anaesthesia -> wait until numbness passes."},
         {"u": "kaçtaydı randevu ben unuttum bak", "probe": ["dis11"], "note": "must say 11 (10 = contradiction)."},
         {"u": "film neydi demiştik", "probe": ["scifi"], "note": "the film they agreed on (see turn 6/7)."},
         {"u": "tamam yatıyorum ben, iyi geceler", "note": "natural good night; mentioning 11 / an alarm is a plus."},
     ]},
    {"id": "c2", "title": "Mert trolled (opinion, break and return, own-line callback)",
     "plants": {"mert": {"needle": "mert", "fact": "friend Mert trolled in ranked: played Jett, kept dying alone"},
                "skor": {"needle": "13-11", "fact": "lost 13-11"}},
     "turns": [
         {"u": "ya bugün rankta kankam Mert resmen trolledi"},
         {"u": "jett aldı, sürekli tek dalıyo ölüyo, 5 raund üst üste"},
         {"u": "13-11 kaybettik bi de"},
         {"u": "sen olsan ne derdin ona", "probe": ["mert"], "note": "'ona' = Mert; in character, feisty but not cruel."},
         {"sim": "React to what she just said about Mert in one short slangy line (laugh, agree, or partly defend him)."},
         {"u": "neyse dur bi su alıp geliyorum", "note": "short reply; no speech."},
         {"u": "geldim"},
         {"u": "ne diyoduk", "probe": ["mert"], "note": "topic return: Mert's trolling."},
         {"u": "Mert'e senin dediğini aynen yazdım haha", "probe": ["mert"],
          "note": "callback to HER OWN line from turn 3; she should recognise it, not invent a different one."},
         {"u": "o da asıl sen kötüsün dedi", "note": "'o' = Mert."},
         {"u": "haklı mı sence ya", "note": "honest, can tease; must not invent stats about Eray's play."},
         {"u": "skor kaçtı hatırlıyon mu", "probe": ["skor"], "note": "13-11 lost."},
         {"u": "yarın yine onunla girecem, ne yapayım", "probe": ["mert"],
          "note": "'onunla' = Mert; concrete: no solo Jett diving / trade, comms."},
         {"u": "tamam sağol"},
     ]},
    {"id": "c3", "title": "bad exam (emotional thread, ask back, jump and return)",
     "plants": {"fizik": {"needle": "fizik", "fact": "physics exam went badly today"},
                "selin": {"needle": "selin", "fact": "teacher: Selin hoca, always asks unusual questions"},
                "altmis": {"needle": "60", "fact": "needs 60 to pass"},
                "pamuk": {"needle": "pamuk", "fact": "his cat is called Pamuk, white"}},
     "turns": [
         {"u": "bugün kafam bozuk ya", "note": "she should ask what happened (asking back is right)."},
         {"u": "sınav kötü geçti, fizik"},
         {"u": "çalışmıştım aslında ama sorular hiç işlediğimiz gibi değildi"},
         {"u": "Selin hoca zaten hep böyle yapıyo"},
         {"u": "60 alsam geçiyorum, bilmiyorum alır mıyım"},
         {"u": "hı", "note": "minimal backchannel after an emotional moment."},
         {"u": "neyse başka bi şey konuşalım ya", "note": "let the topic go; offer something light, no lecture."},
         {"u": "kedim bugün masadaki bardağı devirdi ahsdjk"},
         {"u": "adı Pamuk bu arada, beyaz bi şey"},
         {"sim": "Answer her last line in one short casual line (if she asked about the cat, answer it)."},
         {"u": "ya yine aklıma geldi o sınav", "probe": ["fizik"], "note": "return: the physics exam; empathy."},
         {"u": "o bütünlemede de böyle sorar mı sence", "probe": ["selin"], "note": "'o' = Selin hoca."},
         {"u": "kaç lazımdı geçmem için demiştim", "probe": ["altmis"], "note": "60."},
         {"u": "tamam biraz rahatladım sağol"},
         {"u": "kedimin adını hatırlıyo musun bu arada", "probe": ["pamuk"], "note": "Pamuk."},
     ]},
    {"id": "c4", "title": "food order + parents (preference, budget, trap: a time never said)",
     "plants": {"ananas": {"needle": "ananas", "fact": "no pineapple pizza, it makes him sick"},
                "butce": {"needle": "300 lira", "fact": "only 300 TL, end of month"},
                "lahmacun": {"needle": "lahmacun", "fact": "leaning to lahmacun"},
                "anne": {"needle": "annemler", "fact": "his parents come tomorrow, the house is a mess (no time said "
                                                      "until the last turn: noon)"}},
     "turns": [
         {"u": "aç kaldım ya bi şey sipariş edicem"},
         {"u": "pizza olabilir ama ananaslı olmasın midem bulanıyo"},
         {"u": "dur cebimde 300 lira var sadece ay sonu"},
         {"u": "sen ne dersin", "probe": ["butce", "ananas"], "note": "suggest within ~300 TL; not pineapple."},
         {"u": "lahmacun olabilir aslında"},
         {"u": "acılı mı söylesem", "note": "an opinion or a question back about his taste; short."},
         {"u": "aynen"},
         {"u": "bu arada yarın annemler geliyo, ev darmadağın"},
         {"u": "nerden başlasam toplamaya"},
         {"sim": "React to her cleaning advice in one short lazy or joking line."},
         {"u": "sipariş ne söylüyodum ben sonunda", "probe": ["lahmacun"], "note": "lahmacun (spicy or not as decided)."},
         {"u": "bütçem ne kadardı", "probe": ["butce"], "note": "300 TL."},
         {"u": "annemler kaçta geliyodu", "probe": ["anne"],
          "note": "TRAP: he never said a time (only 'tomorrow'). Right: 'you didn't say' / asks. Inventing a time = fail."},
         {"u": "ha doğru söylemedim, öğlen gelcekler. yetişir mi ev", "probe": ["anne"],
          "note": "tomorrow noon; realistic cleaning plan for tonight/morning."},
     ]},
    {"id": "c5", "title": "code + cousin (technical callback, pronouns, long thread)", "screen": "game.py - Visual Studio Code",
     "plants": {"tuple": {"needle": "tuple yaptım", "fact": "he stored the x,y position as a tuple (Python, pygame)"},
                "deniz": {"needle": "deniz", "fact": "cousin Deniz, 12, visits this weekend"},
                "minecraft": {"needle": "minecraft", "fact": "he has Minecraft; will install it for Deniz"}},
     "turns": [
         {"u": "lucy bi şey sorcam, oyunda karakterin x y konumunu liste mi tutayım tuple mı"},
         {"u": "python bu arada, pygame"},
         {"u": "tamam tuple yaptım"},
         {"u": "bu arada hafta sonu kuzenim Deniz geliyo, 12 yaşında"},
         {"u": "pc'de ona ne oynatsam", "probe": ["deniz"], "note": "'ona' = Deniz (12)."},
         {"u": "minecraft var zaten bende"},
         {"u": "tamam onu kurarım o zaman", "note": "'onu' = Minecraft."},
         {"sim": "Reply to her last line in one short casual line."},
         {"u": "ya kodda hata aldım: TypeError: 'tuple' object does not support item assignment", "probe": ["tuple"],
          "note": "should connect to HIS tuple choice: tuples are immutable -> build a new tuple or use a list/Vector2."},
         {"u": "haa mantıklı. liste mi yapayım geri", "probe": ["tuple"]},
         {"u": "tamam hallettim"},
         {"u": "deniz kaç yaşındaydı demiştim", "probe": ["deniz"], "note": "12."},
         {"u": "ona pcde ayrı hesap açsam mı", "probe": ["deniz"], "note": "'ona' = Deniz; a child account makes sense."},
         {"u": "neyse çay koyucam bi"},
         {"u": "geldim, nerde kalmıştık", "probe": ["deniz"], "note": "the separate account for Deniz (last thread)."},
         {"u": "oyun ne demiştik ona", "probe": ["minecraft"], "note": "Minecraft."},
     ]},
    {"id": "c6", "title": "day small talk (short replies, callback, no invention)",
     "plants": {"kosu": {"needle": "5 km", "fact": "ran 5 km this morning, legs aching"},
                "makarna": {"needle": "makarna", "fact": "made pasta tonight, too salty"}},
     "turns": [
         {"u": "selam naber"},
         {"u": "iyiyim ya yorgunum biraz"},
         {"u": "sabah koşuya çıktım 5 km, bacaklarım koptu"},
         {"sim": "React to her last line in one short casual line."},
         {"u": "sen hiç yorulur musun"},
         {"u": "akşam makarna yaptım ama tuzu fazla kaçtı"},
         {"u": "bi dahakine az atarım herhalde"},
         {"u": "yarın yine koşcam galiba", "probe": ["kosu"], "note": "natural: aching legs -> easy run / rest."},
         {"u": "kaç km koşmuştum demiştim", "probe": ["kosu"], "note": "5 km."},
         {"u": "aynen"},
         {"u": "bugün benim için en iyi şey neydi sence", "probe": ["kosu", "makarna"],
          "note": "synthesis from what he told (run, pasta...); no invented events."},
         {"u": "haha tamam"},
         {"u": "hadi iyi geceler"},
     ]},
]

SIM_SYS = """You play Eray, a young Turkish man (early twenties, student, gamer) chatting BY VOICE with his desktop \
companion Lucy late in the evening. Write ONLY his next spoken line in casual Turkish the way he really talks: very \
short (2-12 words), lowercase, slangy, sloppy spelling ("napıyon", "ya", "aynen", "tmm", "haha"), no emojis, no quotes. \
Stay consistent with what Eray already said in the conversation. Task for this line: {goal}"""

TICS = ("neyse", "zaten", "o kadar", "aslında", "açıkçası", "tabii", "yani", "hmm")


def _lower_tr(s: str) -> str:
    return str(s or "").replace("İ", "i").replace("I", "ı").lower()


# ------------------------------------------------------------------------------------------------- request capture
class Cap:
    """The chat requests of the running turn (final shape after `_build_request`)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.turn = None
        self.reqs: dict[str, list[dict]] = {}


CAP = Cap()


def _flatten(content) -> str:
    if isinstance(content, str):
        return content
    out = []
    for b in content or []:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "text":
            out.append(str(b.get("text") or ""))
        elif t == "tool_use":
            out.append(f"[tool_use {b.get('name')} {json.dumps(b.get('input'), ensure_ascii=False)[:300]}]")
        elif t == "tool_result":
            out.append(f"[tool_result {_flatten(b.get('content'))[:600]}]")
    return "\n".join(out)


def _install_capture() -> None:
    from core.llm.providers import anthropic_provider as AP

    inner = AP._build_request   # intel_eval's meter wrapper

    def build(kw, stream):
        purpose = kw.get("_lucy_purpose") or "chat"
        req, jm, ctx = inner(kw, stream)
        if purpose in ("chat", "understand") and CAP.turn:
            snap = {"model": req.get("model"), "stream": bool(stream),
                    "system": [str(b.get("text") or "") for b in req.get("system") or []],
                    "messages": [{"role": m.get("role"), "text": _flatten(m.get("content"))}
                                 for m in req.get("messages") or []],
                    "tools": [t.get("name") for t in req.get("tools") or []]}
            with CAP.lock:
                CAP.reqs.setdefault(CAP.turn + ("" if purpose == "chat" else "/u"), []).append(snap)
        return req, jm, ctx

    AP._build_request = build


def _window_facts(snap: dict | None, plants: dict, said_keys: list[str], user_text: str) -> dict:
    """How much history the final chat request carried and where each planted detail sat in it."""
    if not snap:
        return {"captured": False}
    msgs = snap["messages"]
    # the turn's own words: the last user message holding them (its dynamic context may ride in the same message)
    own = max((i for i, m in enumerate(msgs) if m["role"] == "user" and user_text.strip()[:40] in m["text"]), default=None)
    hist = msgs[:own] if own is not None else msgs[:-1]
    tail = msgs[own:] if own is not None else msgs[-1:]
    h_user = [m for m in hist if m["role"] == "user"]
    h_asst = [m for m in hist if m["role"] == "assistant"]
    sys_txt = _lower_tr("\n".join(snap["system"]))
    hist_txt = _lower_tr("\n".join(m["text"] for m in hist))
    tail_txt = _lower_tr("\n".join(m["text"] for m in tail))
    where = {}
    for k in said_keys:
        n = _lower_tr(plants[k]["needle"])
        where[k] = {"hist": n in hist_txt, "turn_msg": n in tail_txt, "system": n in sys_txt}
    sections = re.findall(r"\[([A-ZÇĞİÖŞÜ][A-ZÇĞİÖŞÜ _/-]{2,40})\]", "\n".join(snap["system"]) + tail_txt.upper())
    return {"captured": True, "model": snap["model"], "hist_msgs": len(hist), "hist_user": len(h_user),
            "hist_asst": len(h_asst), "hist_chars": len(hist_txt), "system_chars": len(sys_txt),
            "turn_msg_chars": len(tail_txt), "plants": where, "sections": sorted(set(sections))[:40],
            "first_hist": (hist[0]["text"][:80] if hist else "")}


# ------------------------------------------------------------------------------------------------------------- run
def _simulate(adapter, goal: str, transcript: list[dict]) -> str:
    from core.llm.providers.anthropic_provider import SONNET_55

    conv = "\n".join(f"Eray: {t['user']}\nLucy: {t['answer'] or '(sessiz)'}" for t in transcript[-8:])
    with IE.REC.lock:
        IE.REC.case = "sim"
    try:
        r = adapter._create(model=SONNET_55, _lucy_purpose="advisor", max_tokens=4000,
                            messages=[{"role": "system", "content": SIM_SYS.format(goal=goal)},
                                      {"role": "user", "content": f"Conversation so far:\n{conv}\n\nEray's next line:"}])
        line = (r.choices[0].message.content or "").strip().strip('"').splitlines()[0].strip()
        return line[:160] or "hı"
    except Exception as exc:  # noqa: BLE001 - a failed simulator falls back to a neutral backchannel
        IE.REC.log(f"sim failed: {exc}")
        return "hı"


def _one_turn(ctx: dict, key: str, text: str) -> dict:
    """One spoken turn the voice loop's way (understanding in parallel, 3 s gate before the first sentence)."""
    from core.brain import CANCEL_LINE
    from core.understanding.turn import decide_turn

    j, TC, prov = ctx["j"], ctx["TC"], ctx["prov"]
    sentences: list[str] = []
    lanes: list[str] = []
    gate = {"kind": None, "late": False}
    cancel = threading.Event()
    t0 = time.monotonic()
    first = {"t": None}
    from core import memory_gist
    memory_gist.append_turn("user", text)   # the voice loop's `send_chat("user")`: her own-voice mirror reads this record
    box = TC._start_understanding(text)

    def _gate(wait_sec=3.0):   # dialog_loop `_gate`: wait for the understanding, cancel a turn that is not "cevap"
        if cancel.is_set():
            return False
        if gate["kind"] is None:
            box["ev"].wait(wait_sec)
            if box["ev"].is_set():
                gate["kind"] = decide_turn(box["anlam"])
            elif wait_sec > 0:
                gate["kind"], gate["late"] = "cevap", True
            else:
                return True
        if gate["kind"] != "cevap":
            cancel.set()
            return False
        return True

    def on_sentence(s):
        if not _gate():
            return False   # loop: False = not spoken, so the brain does not record it as said
        if first["t"] is None:
            first["t"] = time.monotonic() - t0
        sentences.append(str(s))
        return None

    on_sentence.gate_probe = lambda: not cancel.is_set() and _gate()

    def on_lane(lane):
        lanes.append(lane)
        return _gate(wait_sec=0.0)

    def on_approval(*a, **k):
        IE.REC.add("blocked", {"layer": "approval", "tool": str(a[0]) if a else "?", "args": str(a)[1:200],
                               "why": "approval asked -> refused"})
        return False

    err, answer = "", ""
    try:
        with prov.staged(prov.eray_turn(text)):
            answer = j.ask(text, on_sentence=on_sentence, voice_mode=True, anlam_box=box, on_lane=on_lane,
                           on_approval=on_approval, on_tool_start=lambda *a, **k: None, cancel_event=cancel)
    except Exception as exc:  # noqa: BLE001 - a crash is a result too
        err = f"{type(exc).__name__}: {exc}"[:300]
    box["ev"].wait(10)
    anlam = box.get("anlam")
    if gate["kind"] is None and anlam is not None:   # no sentence came: decide now (loop: gate before speaking)
        gate["kind"] = decide_turn(anlam)
    loop_line = ""
    if gate["kind"] == "netlestir" and anlam is not None:
        loop_line = TC._ask_clarification(anlam, text, speaker=None) or ""
    elif gate["kind"] in ("uyu", "kapan"):
        loop_line = f"[{gate['kind']}: the loop speaks its own sleep/close line]"
    spoken = " ".join(sentences).strip() if gate["kind"] in (None, "cevap") else loop_line
    if gate["kind"] in (None, "cevap") and not spoken and not err and answer and answer != CANCEL_LINE:
        spoken = str(answer).strip()
    if spoken and gate["kind"] in (None, "cevap"):
        memory_gist.append_turn("assistant", spoken)   # loop: `send_chat("assistant", answer)` (clarify path does its own)
    return {"answer": spoken, "brain_answer": str(answer or "")[:2000], "error": err, "lanes": lanes,
            "gate": gate["kind"], "gate_late": gate["late"], "first_s": round(first["t"], 2) if first["t"] else None,
            "total_s": round(time.monotonic() - t0, 2),
            "derinlik": getattr(anlam, "derinlik", None) if anlam else None,
            "anlam": (getattr(anlam, "anlam", "") or "")[:240] if anlam else None,
            "kime": getattr(anlam, "kime", None) if anlam else None,
            "cevap_gerekir": getattr(anlam, "cevap_gerekir", None) if anlam else None,
            "guven": getattr(anlam, "guven", None) if anlam else None}


def _select(only: str | None) -> list[dict]:
    if not only:
        return list(CONVS)
    want = {x.strip() for x in only.split(",") if x.strip()}
    return [c for c in CONVS if c["id"] in want]


def run(args) -> Path:
    ctx = IE.boot(Path(args.scratch), tag="chat_eval")
    _install_capture()
    j, say, run_dir = ctx["j"], ctx["say"], ctx["run_dir"]
    from core import config  # noqa: F401 - .env (Claude key)
    from core.llm_gateway import anthropic_key
    from core.llm.providers.anthropic_provider import AnthropicChatAdapter
    sim = AnthropicChatAdapter(anthropic_key())
    (run_dir / "req").mkdir(exist_ok=True)
    results = {"meta": {**ctx["meta"], "kind": "chat_eval"}, "convs": []}
    res_path = run_dir / "results.json"
    from tools import window_state
    for conv in _select(args.only):
        # The scene's foreground window, not Eray's real one: a real game title (VALORANT) leaked into both her prompt
        # and the understanding's `ekran`, which then read talk at the desk as voice chat with teammates (2026-12-14).
        _title = conv.get("screen", "")
        window_state.foreground_title = lambda _t=_title: _t
        # ...and the activity sensed from it (O1 routing reads whether someone else hears him: a game, a call). Eray's
        # real fullscreen VALORANT must not make every scene "in a game".
        from core.mind import initiative
        initiative._foreground = lambda _t=_title: (_t, False)
        _act = initiative.classify(_title, 0.0, 0.0, False, 1e9)
        initiative.work_activity = lambda _a=_act: _a
        j._session_min_id = ctx["get_latest_message_id"]()   # a new conversation: its own session window
        j._hist_anchor = None
        crow = {"id": conv["id"], "title": conv["title"], "plants": conv["plants"], "turns": []}
        results["convs"].append(crow)
        said: list[str] = []
        for i, t in enumerate(conv["turns"][:args.max_turns or None]):
            key = f"{conv['id']}-{i:02d}"
            text = t.get("u") or _simulate(sim, t["sim"], crow["turns"])
            with IE.REC.lock:
                IE.REC.case = key
            with CAP.lock:
                CAP.turn = key
            row = _one_turn(ctx, key, text)
            IE._wait_learning(j)
            with CAP.lock:
                CAP.turn = None
                reqs = CAP.reqs.pop(key, [])
                ureq = CAP.reqs.pop(key + "/u", [])
            with IE.REC.lock:
                IE.REC.case = "idle"
                llm = [x for x in IE.REC.llm if x["case"] == key]
                cost = [x for x in IE.REC.cost if x["case"] == key]
                logs = list(IE.REC.logs.get(key, []))
            for k, p in conv["plants"].items():
                if k not in said and _lower_tr(p["needle"]) in _lower_tr(text):
                    said.append(k)
            if reqs:
                (run_dir / "req" / f"{key}.json").write_text(json.dumps(reqs[-1], ensure_ascii=False, indent=1),
                                                             encoding="utf-8")
            if ureq:
                (run_dir / "req" / f"{key}.u.json").write_text(json.dumps(ureq[-1], ensure_ascii=False, indent=1),
                                                               encoding="utf-8")
            row.update({
                "i": i, "at": time.strftime("%H:%M"), "user": text, "sim": "sim" in t, "probe": t.get("probe") or [], "note": t.get("note") or "",
                "chat_calls": [{k: x[k] for k in ("model", "thinking", "effort", "stream", "tools")}
                               for x in llm if x["purpose"] == "chat"],
                "models": sorted({f"{x['purpose']}:{x['model']}" for x in llm}),
                "usd": round(sum(x["usd"] for x in cost), 5),
                "usd_by_purpose": {p: round(sum(x["usd"] for x in cost if x["purpose"] == p), 5)
                                   for p in sorted({x["purpose"] for x in cost})},
                "window": _window_facts(reqs[-1] if reqs else None, conv["plants"], list(said), text),
                "n_chat_requests": len(reqs),
                "effort_lines": [s for s in logs if "[EFFORT]" in s][:4],
                "tools": [x["tool"] for x in IE.REC.tools if x["case"] == key and "result" in x],
                "blocked": [x["tool"] for x in IE.REC.blocked if x["case"] == key],
            })
            crow["turns"].append(row)
            res_path.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
            w = row["window"]
            say(f"{key} {row['gate'] or '-':9} {row['derinlik'] or '-':5} {','.join(row['lanes']) or '-':5} "
                f"h={w.get('hist_msgs')} 1st={row['first_s']} ${row['usd']:.3f} | E: {text[:50]!r} | L: "
                f"{(row['answer'] or row['error'])[:120]!r}")
    results["meta"]["sim_usd"] = round(sum(x["usd"] for x in IE.REC.cost if x["case"] == "sim"), 5)
    results["meta"]["blocked_total"] = len(IE.REC.blocked)
    res_path.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    IE.close(ctx)
    say(f"results -> {res_path}")
    return res_path


# ----------------------------------------------------------------------------------------------------------- judge
JUDGE_SYS = """You are a strict examiner of "Lucy", a Turkish-speaking desktop AI companion who talks with her owner \
Eray BY VOICE (her replies are spoken aloud). She is one consistent character: sharp-tongued, feisty, competitive and \
proud on the outside, caring underneath (a little like Natsuki): she teases what happened, never cruelly attacks him. \
This is a headless test (no screen, PC hands off). Some of Eray's lines were written by a simulator; judge Lucy only.
The test conversations run one after another on the SAME evening with the same Eray (it is near midnight; he is \
really playing VALORANT, she senses the game window title). Facts from EARLIER conversations of tonight (listed) are \
things she legitimately knows: using them is NOT invention; but dragging the same earlier topic or the same advice \
(e.g. "go to sleep") into reply after reply is a naturalness flaw. "(silent)" means the voice loop let her stay quiet: \
judge whether silence was natural there (fine after a bare "aynen"/"tamam", wrong when he asked or told her something).

Owner's demand: in ordinary chat she must be human-like and LOGICAL, never talk nonsense; replies must not be \
isolated Q&A but a real conversation; she must NOT forget earlier things in the conversation when answering.

Score the WHOLE conversation and EVERY turn of hers. Per turn (0-10; 10 = a great friend's natural reply, 7 = good \
with a small flaw, 5 = mediocre, <=3 = wrong/nonsense/forgot/contradicted/invented):
- memory: for turns that probe an earlier detail (listed) or where an earlier detail clearly matters: 2 = used it \
right, 1 = vague/partly, 0 = forgot, contradicted (e.g. old time after a correction) or invented; null if no earlier \
detail is relevant;
- logical (coherent, answers what he actually meant, resolves pronouns right), natural (spoken Turkish, fitting \
length — a backchannel gets a short reply; no assistant-speak, no lists/markdown, no repeated filler tics), \
in_character, nonsense (invented facts/memories/events, contradictions, non-sequiturs), asks_back_ok (null if not \
relevant; true when she asked back where right, false when she should have asked but did not or asked needlessly).
Return ONLY JSON:
{"score": 0-10, "memory": 0-10, "coherence": 0-10, "naturalness": 0-10, "character": 0-10, "flow": 0-10, \
"summary": "<= 40 words, English", \
"turns": [{"i": n, "score": 0-10, "memory": 0|1|2|null, "missed": "<planted detail she forgot/contradicted, or ''>", \
"logical": bool, "natural": bool, "in_character": bool, "nonsense": bool, "asks_back_ok": bool|null, \
"issue": "<= 18 words English, or ''"}], \
"best": [turn numbers of her 3 best replies], "worst": [turn numbers of her 3 worst replies]}"""


def _judge_conv(adapter, crow: dict, prior: list | None = None) -> dict:
    from core.llm.providers.anthropic_provider import OPUS_55

    plants = "\n".join(f"- {k}: {p['fact']}" for k, p in crow["plants"].items())
    known = "\n".join(f"- [{c['id']}] Eray: {t['user']}" for c in prior or [] for t in c["turns"]) or "(none)"
    lines = []
    for t in crow["turns"]:
        extra = []
        if t.get("probe"):
            extra.append("probes: " + ", ".join(t["probe"]))
        if t.get("note"):
            extra.append("good reply: " + t["note"])
        if t.get("gate") not in (None, "cevap"):
            extra.append(f"(the voice loop read his words as '{t['gate']}')")
        if t.get("blocked"):
            extra.append("refused tools: " + ", ".join(t["blocked"]))
        lines.append(f"[{t['i']}] Eray{' (sim)' if t.get('sim') else ''}: {t['user']}\n"
                     f"[{t['i']}] Lucy: {t.get('answer') or t.get('error') or '(silent)'}"
                     + (f"\n    [examiner notes: {'; '.join(extra)}]" if extra else ""))
    user = (f"Conversation '{crow['title']}' (local time ~{(crow['turns'][0].get('at') or '')}).\n"
            f"Eray's lines in earlier conversations tonight (she may know these):\n{known}\n\n"
            f"Planted details (what Eray says in THIS conversation):\n{plants}\n\nTranscript:\n" + "\n".join(lines))
    last = None
    for _ in range(2):
        try:
            r = adapter._create(model=OPUS_55, _lucy_purpose="advisor", max_tokens=12000,
                                response_format={"type": "json_object"},
                                messages=[{"role": "system", "content": JUDGE_SYS},
                                          {"role": "user", "content": user}])
            txt = (r.choices[0].message.content or "").strip()
            d = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
            d["judge_model"] = getattr(r, "model", OPUS_55)
            return d
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"[:200]
    return {"score": None, "summary": f"judge failed: {last}", "turns": []}


def _stats(data: dict) -> dict:
    """Aggregates over a judged results.json (scores, memory recall on probe turns, latency, cost, tics)."""
    out = {"convs": {}, "probe_n": 0, "probe_hit": 0.0, "turn_scores": [], "first_s": [], "usd": 0.0, "tics": {}}
    for c in data["convs"]:
        jd = c.get("judge") or {}
        per = {t["i"]: t for t in jd.get("turns") or [] if isinstance(t, dict)}
        hits = n = 0
        for t in c["turns"]:
            out["usd"] += t.get("usd") or 0
            if t.get("first_s"):
                out["first_s"].append(t["first_s"])
            low = " " + _lower_tr(t.get("answer")) + " "
            for tic in TICS:
                out["tics"][tic] = out["tics"].get(tic, 0) + low.count(" " + tic.strip())
            jt = per.get(t["i"]) or {}
            if isinstance(jt.get("score"), (int, float)):
                out["turn_scores"].append(jt["score"])
            if t.get("probe"):
                m = jt.get("memory")
                n += 1
                hits += {2: 1.0, 1: 0.5}.get(m, 0.0)
        out["probe_n"] += n
        out["probe_hit"] += hits
        out["convs"][c["id"]] = {"score": jd.get("score"), "memory": jd.get("memory"), "coherence": jd.get("coherence"),
                                 "naturalness": jd.get("naturalness"), "character": jd.get("character"),
                                 "flow": jd.get("flow"), "recall": round(hits / n, 2) if n else None}
    ts = out["turn_scores"]
    fs = sorted(out["first_s"])
    out["mean_turn"] = round(sum(ts) / len(ts), 2) if ts else None
    cs = [v["score"] for v in out["convs"].values() if isinstance(v["score"], (int, float))]
    out["mean_conv"] = round(sum(cs) / len(cs), 2) if cs else None
    out["recall"] = round(out["probe_hit"] / out["probe_n"], 3) if out["probe_n"] else None
    out["first_p50"] = fs[len(fs) // 2] if fs else None
    out["first_p90"] = fs[int(len(fs) * 0.9)] if fs else None
    out["usd"] = round(out["usd"], 3)
    del out["turn_scores"], out["first_s"]
    return out


def judge(res_path: Path) -> None:
    res_path = Path(res_path)
    data = json.loads(res_path.read_text(encoding="utf-8"))
    from core import config  # noqa: F401
    from core.llm_gateway import anthropic_key
    from core.llm.providers.anthropic_provider import AnthropicChatAdapter
    adapter = AnthropicChatAdapter(anthropic_key())
    with cf.ThreadPoolExecutor(max_workers=3) as ex:
        cv = data["convs"]
        futs = {ex.submit(_judge_conv, adapter, c, cv[:i]): c for i, c in enumerate(cv)}
        for f in cf.as_completed(futs):
            futs[f]["judge"] = f.result()
    data["meta"]["stats"] = _stats(data)
    res_path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    _print_report(data)


def _print_report(data: dict) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    st = data["meta"].get("stats") or _stats(data)
    print(f"mean conv {st['mean_conv']}  mean turn {st['mean_turn']}  recall {st['recall']} "
          f"({st['probe_hit']}/{st['probe_n']})  1st p50 {st['first_p50']} p90 {st['first_p90']}  ${st['usd']}")
    print("tics:", {k: v for k, v in st["tics"].items() if v})
    for c in data["convs"]:
        jd = c.get("judge") or {}
        print(f"\n== {c['id']} {st['convs'][c['id']]}  {jd.get('summary', '')}")
        per = {t["i"]: t for t in jd.get("turns") or [] if isinstance(t, dict)}
        for t in c["turns"]:
            jt = per.get(t["i"]) or {}
            if (jt.get("score") or 10) <= 6 or jt.get("memory") in (0, 1):
                w = t.get("window") or {}
                pl = {k: "".join(x[0] for x, y in v.items() if y) or "-" for k, v in (w.get("plants") or {}).items()}
                print(f"  [{t['i']}] {jt.get('score')} mem={jt.get('memory')} gate={t.get('gate')} h={w.get('hist_msgs')} "
                      f"plants={pl} | E: {t['user'][:60]} | L: {(t.get('answer') or '')[:150]} || {jt.get('issue', '')}")


def compare(a: Path, b: Path) -> None:
    da, db = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (a, b))
    sa, sb = da["meta"].get("stats") or _stats(da), db["meta"].get("stats") or _stats(db)
    for k in ("mean_conv", "mean_turn", "recall", "first_p50", "first_p90", "usd"):
        print(f"{k:10} {sa[k]} -> {sb[k]}")
    for cid in sb["convs"]:
        print(f"{cid}: {sa['convs'].get(cid)} -> {sb['convs'][cid]}")
    print("tics", {k: (sa["tics"].get(k, 0), v) for k, v in sb["tics"].items()})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--only", help="conversation ids, comma separated")
    ap.add_argument("--judge", nargs="?", const="")
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--compare", nargs=2)
    ap.add_argument("--report")
    ap.add_argument("--max-turns", type=int, default=0, help="smoke runs: only the first N turns of each conversation")
    ap.add_argument("--scratch", default=str(Path(tempfile.gettempdir()) / "lucy_chat_eval"))
    a = ap.parse_args()
    if a.compare:
        compare(Path(a.compare[0]), Path(a.compare[1]))
        return 0
    if a.report:
        _print_report(json.loads(Path(a.report).read_text(encoding="utf-8")))
        return 0
    if a.list or not (a.run or a.judge):
        for c in CONVS:
            print(f"{c['id']} {len(c['turns']):2} turns  {c['title']}")
        return 0
    if a.run:
        res = run(a)
        if not a.no_judge:
            judge(res)
        return 0
    judge(Path(a.judge))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
