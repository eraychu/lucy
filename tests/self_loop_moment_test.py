"""Instant spectator, step 3b: her life loop takes a moment wake (`seyir_ani`) — core/mind/self_loop.

A moment from the fast sense that her own urge roll let through is NEWS: it skips the soft-wake gate (`urges.admit`),
the settle wait and the cheap gate, and her one look carries the moment block plus the two frames as image parts of the
one user message. The decision space is unchanged (her words are her own: `soyle` -> `say_own(composed_at=an.t)`).
Fake model, fake frames, fake authorities; no real capture, no network.
"""
import base64
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env loads first; env below is written after it)

TMP = Path(tempfile.mkdtemp(prefix="self_loop_moment_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_MISSIONS_DIR"] = str(TMP / "missions")
os.environ["JARVIS_LUCY_ALAN_DIR"] = str(TMP / "alan")
os.environ["JARVIS_LUCY_ALAN_INDEX"] = str(TMP / "idx" / "alan_index.json")
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ["JARVIS_AWAY_MODEL_CALLS"] = "1"

from core.mind import self_loop as SL  # noqa: E402
from perception import fast_sense, reflex  # noqa: E402

PASS = 0
T0 = 1795900000.0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


ANI = (("ani_id", "an1"), ("doygunluk", -0.2), ("fark", 0.4), ("guc", 0.8), ("kat", 0.0), ("monitor", "0,0,1920,1080"),
       ("parlaklik", 0.5), ("tur", "ekran"), ("ts", T0))
SES_ANI = (("ani_id", "an2"), ("guc", 0.7), ("kat", 5.4), ("tur", "ses"), ("ts", T0))


def _an(**kw):
    base = dict(id="a1", t=T0, olaylar=(), durtuler=frozenset(), ayrinti=(), varlik="present",
                uzaktan=False, eray_etkinlik="oyun", eray_tonu="", since_chat=4000.0, sikilma=0.1, enerji=0.7)
    base.update(kw)
    return SL.An(**base)


def _moment(**kw):
    return _an(id=kw.pop("id", "m1"), olaylar=("seyir_ani",), durtuler=frozenset({"yorum"}), ani=kw.pop("ani", ANI), **kw)


FIXED = {"ekran": lambda: ("oyun", "oynuyor"), "is": lambda: (), "haber": lambda: (),
         "duygu": lambda: "happy", "defter": lambda: "x", "beden": lambda: "standing|"}
SECS = {k: (lambda an, k=k: f"{k} bölümü") for k, _t, _f in SL.BOLUMLER}
SECS["uyandiran"] = SL._b_uyandiran          # the real wake section: it carries the moment block
DONE: list = []


def _kayit(k, an):
    DONE.append((k.tur, an.id))
    return {"durum": "yapildi", "neden": ""}


class _Model:
    def __init__(self, answer='{"karar": "hic", "neden": "izliyoruz"}'):
        self.answer, self.calls = answer, []

    def __call__(self, msgs):
        self.calls.append(msgs)
        return self.answer, {"prompt_tokens": 100, "completion_tokens": 20}, "claude-sonnet-5-5"


def _fresh(model=None, **kw):
    SL.reset_for_tests()
    log = TMP / f"journal_{uuid.uuid4().hex}.jsonl"
    SL.install_for_tests(llm=model or _Model(), log_path=log, kaynaklar=SECS, yurutucu=kw.pop("yurutucu", _kayit), **kw)
    return log


class _Frames:
    def __init__(self, before=b"\xff\xd8BEFORE", after=b"\xff\xd8AFTER"):
        self.out, self.asked = (before, after), []

    def __call__(self, ani_id, wait=True):
        self.asked.append(ani_id)
        return self.out


def _volatile(msgs):
    """The situation (the system message after the stable prompt: in place after the question for a plain look, right
    behind the stable prompt for a look with pictures)."""
    return str(next(m for m in msgs[1:] if m["role"] == "system")["content"])


def _user(msgs):
    return next(m for m in msgs if m["role"] == "user")


def look_carries_the_moment():
    m = _Model()
    _fresh(m)
    fr = _Frames()
    with patch.object(fast_sense, "frames", fr), patch.object(reflex, "moment_phrase", lambda i: "irkildin, gözün oyuna kaydı"), \
            patch("perception.anticheat.protected_game", lambda fresh=False: "VALORANT"):
        r = SL.isle(_moment(), okuyucular=FIXED)
    check(r["cagri"] and r["kapi"] == "yeni", f"a moment is a look: {r.get('kapi')} {r['yenilik']}")
    msgs = m.calls[0]
    user = msgs[-1]
    check(user["role"] == "user" and isinstance(user["content"], list) and user["content"][0] == {"type": "text", "text": SL.SORU},
          "the fixed question stays the first part of the one user message")
    imgs = [p for p in user["content"] if p.get("type") == "image_url"]
    check(len(imgs) == 2 and all(p["image_url"]["url"].startswith("data:image/jpeg;base64,") for p in imgs),
          "two image parts: before and now")
    check(base64.b64decode(imgs[0]["image_url"]["url"].split(",", 1)[1]) == b"\xff\xd8BEFORE"
          and base64.b64decode(imgs[1]["image_url"]["url"].split(",", 1)[1]) == b"\xff\xd8AFTER", "in that order")
    check(msgs[0]["role"] == "system" and msgs[1]["role"] == "system" and "image_url" not in str(msgs[0]) + str(msgs[1]),
          "images are not in a system block: they close the prompt, after the situation")
    vol = _volatile(msgs)
    for want in ("Az önce Eray'ın ekranında ani bir değişim oldu", "%40", "parlaklık arttı", "renkler soldu",
                 "Bedenin: irkildin, gözün oyuna kaydı.", "Eray şu an kendi oyununu oynuyor: VALORANT",
                 "1. resim: andan hemen önce. 2. resim: şimdi."):
        check(want in vol, f"moment block line present: {want!r}")
    check("no word of a hard limit on her input: the game is a fact only", "çekirdek hile" not in vol
          and "girdin gönderilmez" not in vol)
    check(fr.asked == ["an1"], "the frames are fetched by the moment's id")
    check(r["ani_id"] == "an1" and r["kare"] == 2 and r["t_ani"] == T0 and r["t_kare"], f"journal: {r.get('ani_id')} {r.get('kare')}")
    check(str(r["karar"]["tur"]) == "hic", "the decision space is hers: nothing was forced")
    # an ordinary wake: a plain string user turn, no moment block
    m2 = _Model()
    _fresh(m2)
    with patch.object(fast_sense, "frames", fr):
        r2 = SL.isle(_an(id="o1", olaylar=("sohbet_bitti",)), okuyucular=FIXED)
    check(_user(m2.calls[0])["content"] == SL.SORU and "ani_id" not in r2 and "resim" not in _volatile(m2.calls[0]),
          "an ordinary wake is exactly as before: plain question, no pictures, no moment block")
    check(fr.asked == ["an1"], "the frames were not asked for an ordinary wake")


def partial_pictures():
    for out, n, line in (((None, b"\xff\xd8A"), 1, "1. resim: şimdi."), ((None, None), 0, ""), ((b"\xff\xd8B", None), 1, "1. resim: şimdi.")):
        m = _Model()
        _fresh(m)
        with patch.object(fast_sense, "frames", _Frames(*out)):
            r = SL.isle(_moment(id=f"p{n}{line[:2]}"), okuyucular=FIXED)
        user = _user(m.calls[0])["content"]
        got = len([p for p in user if isinstance(p, dict) and p.get("type") == "image_url"]) if isinstance(user, list) else 0
        check(got == n and r["kare"] == n, f"{n} picture(s) kept -> {got} sent")
        vol = _volatile(m.calls[0])
        check((line in vol) if line else ("resim" not in vol), f"the picture line matches ({line!r})")
        check("Az önce Eray'ın ekranında ani bir değişim oldu" in vol, "the moment block does not depend on the pictures")
    m = _Model()
    _fresh(m)
    with patch.object(fast_sense, "frames", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("sense broke"))):
        r = SL.isle(_moment(id="pb"), okuyucular=FIXED)
    check(r["cagri"] and _user(m.calls[0])["content"] == SL.SORU, "a broken sense never stops her look (no pictures, one call)")


def block_lines():
    with patch.object(reflex, "moment_phrase", lambda i: ""), patch("perception.anticheat.protected_game", lambda fresh=False: ""), \
            patch("perception.scene_since.pace", lambda now=None, ring=None: SimpleNamespace(window_sec=30.0, n=0, last_sec_ago=None)), \
            patch("perception.hand_sense.since", lambda t0: SimpleNamespace(available=False)), \
            patch("perception.hand_sense.now", lambda: 0.0):
        b = SL._ani_blogu(_moment())
        check("Bedenin" not in b and "hile" not in b and "belirgin değişti" not in b and "resim" not in b,
              f"only the lines that exist: {b!r}")
        ses = SL._ani_blogu(_moment(ani=SES_ANI, id="s"))
        check("Ani, yüksek bir ses geldi" in ses and "5 katı" in ses and "ekranında" not in ses, f"a sound moment: {ses!r}")
        check(SL._ani_blogu(_an()) == "", "no moment: no block")
    with patch.object(reflex, "moment_phrase", lambda i: ""), patch("perception.anticheat.protected_game", lambda fresh=False: ""), \
            patch("perception.scene_since.pace", lambda now=None, ring=None: SimpleNamespace(window_sec=30.0, n=7, last_sec_ago=1.0)), \
            patch("perception.hand_sense.since", lambda t0: SimpleNamespace(available=True)), \
            patch("perception.hand_sense.fact_line", lambda h: "Bu sırada Eray'ın eli: fareyi oynattı."), \
            patch("perception.hand_sense.now", lambda: 0.0):
        b = SL._ani_blogu(_moment())
        check("Ekran son 30 sn'de 7 kez belirgin değişti." in b and "fareyi oynattı" in b, f"pace and hands: {b!r}")
    src = Path(SL.__file__).read_text(encoding="utf-8")
    body = src.split("def _ani_blogu", 1)[1].split("\ndef ", 1)[0]
    check("lütfen" not in body.casefold() and "yapmalısın" not in body and "söyle" not in body.split('"""', 2)[2],
          "facts only: no order, no suggested line")


def not_soft_not_settled_not_gated():
    from core.mind import urges

    admits = []

    def fake_admit(neden, ozellik, now=None, rng=None):
        admits.append(neden)
        return False, 0.0

    m = _Model()
    _fresh(m, egilim=True, yerlesme=2.0, kapi=lambda msgs: ('{"dikkat": false, "neden": "bir şey yok"}', None, "t"))
    orig = SL.durum_imzasi
    with patch.object(SL, "durum_imzasi", lambda an, okuyucular=None, onceki=None: orig(an, FIXED, onceki)), \
            patch.object(SL, "gecmis_imzasi", lambda okuyucular=None: "h"), \
            patch.object(urges, "admit", fake_admit), patch.object(fast_sense, "frames", _Frames()):
        SL.isle(_an(id="base", olaylar=("sohbet_bitti",)), okuyucular=FIXED)       # the standing look
        n0 = len(m.calls)
        # a soft wake of the same situation: asked of the learned gate, which says no -> nothing reaches the model
        SL.uyandir("duygu")
        time.sleep(0.4)
        check(admits and len(m.calls) == n0, f"a soft wake goes through urges.admit and is held ({admits})")
        admits.clear()
        t = time.time()
        SL.uyandir("seyir_ani", durtu="yorum", ani={"ani_id": "an7", "tur": "ekran", "guc": 0.9, "fark": 0.3, "ts": t})
        deadline = time.time() + 6
        while time.time() < deadline and len(m.calls) == n0:
            time.sleep(0.02)
        took = time.time() - t
        check(len(m.calls) == n0 + 1, "the moment reached the model (the cheap gate that says no was skipped)")
        check(took < 1.2, f"no settle wait: the look began {took:.2f}s after the moment although the burst wait is 2 s")
        check(admits == [], f"a moment is news, not a soft wake: urges.admit was not asked ({admits})")
        # a second moment in the SAME situation is news again: an edge, never "the same situation"
        n1 = len(m.calls)
        SL.uyandir("seyir_ani", durtu="yorum", ani={"ani_id": "an8", "tur": "ekran", "guc": 0.9, "fark": 0.3, "ts": time.time()})
        deadline = time.time() + 6
        while time.time() < deadline and len(m.calls) == n1:
            time.sleep(0.02)
        check(len(m.calls) == n1 + 1, "the next moment is another look")
        # control: an ordinary news wake still waits for its burst to settle
        t = time.time()
        n2 = len(m.calls)
        SL.uyandir("sohbet_bitti")
        deadline = time.time() + 8
        while time.time() < deadline and len(m.calls) == n2:
            time.sleep(0.02)
        check(len(m.calls) == n2 + 1 and time.time() - t >= 1.8, f"control: an ordinary wake keeps the burst wait ({time.time() - t:.2f}s)")
    SL.reset_for_tests()
    check(SL._KENAR_OLAYLARI >= {"seyir_ani"} and "olay:seyir_ani" in SL._KAPI_ATLA and "seyir_ani" not in SL._YUMUSAK_OLAYLAR,
          "constants: an edge event, never through the cheap gate, never soft")


def merge_keeps_the_moment():
    a = _moment(id="x1")
    b = _an(id="x2", olaylar=("duygu",))
    one = SL.birlestir([a, b])
    check(dict(one.ani).get("ani_id") == "an1" and one.olaylar == ("seyir_ani", "duygu") and one.id == "x2",
          "a later ordinary moment in the burst does not lose the moment's facts")
    c = _moment(id="x3", ani=SES_ANI)
    two = SL.birlestir([a, c])
    check(dict(two.ani).get("ani_id") == "an2", "the newest moment's facts ride on")
    check(SL.an_al(("seyir_ani",), frozenset({"yorum"}), (), T0, {"ani_id": "k", "guc": 0.5, "junk": {"a": 1}, "n": None}).ani
          == (("ani_id", "k"), ("guc", 0.5)), "only plain facts are kept on the moment")
    check(SL.an_al(("durtu",), frozenset({"yorum"}), (), T0).ani == (), "an ordinary wake carries no moment")


def her_words_are_hers():
    from core import inner_monologue
    from core.mind import self_act

    said = []
    m = _Model('{"karar": "soyle", "soz": "Vay, o ne öyle!", "neden": "ekran patladı"}')
    _fresh(m, yurutucu=None)
    res = SimpleNamespace(spoken=True, text="Vay, o ne öyle!", reason="")
    with patch.object(fast_sense, "frames", _Frames()), patch.object(self_act, "_sessiz_saat", lambda an: False), \
            patch.object(inner_monologue, "say_own", lambda text, intent=None, composed_at=None, **k: (said.append((text, composed_at, k)) or res)):
        r = SL.isle(_moment(), okuyucular=FIXED)
    check(said and said[0][0] == "Vay, o ne öyle!" and said[0][1] == T0, f"`soyle` -> say_own(composed_at=an.t): {said}")
    pic = said[0][2].get("picture_at") if said else None
    check(pic and pic >= time.time() - 60, f"a scene moment also names when the picture she looked at was taken: {said}")
    check(r["sonuc"]["durum"] == "yapildi", f"executed once: {r['sonuc']}")
    # and she may say nothing
    m = _Model('{"karar": "hic", "neden": "sıradan"}')
    _fresh(m, yurutucu=None)
    said.clear()
    with patch.object(fast_sense, "frames", _Frames()), \
            patch.object(inner_monologue, "say_own", lambda *a, **k: said.append(1) or res):
        r = SL.isle(_moment(id="q"), okuyucular=FIXED)
    check(not said and r["sonuc"] is None, "she may stay quiet: nothing is said, nothing is forced")
    # an ordinary wake (no moment, no picture) names no picture time: the line's basis stays the composition time
    m = _Model('{"karar": "soyle", "soz": "Bir şey diyeyim.", "neden": "canım istedi"}')
    _fresh(m, yurutucu=None)
    said.clear()
    with patch.object(self_act, "_sessiz_saat", lambda an: False), \
            patch.object(inner_monologue, "say_own", lambda text, intent=None, composed_at=None, **k: (said.append(k) or res)):
        SL.isle(_an(id="plain1", olaylar=("duygu",)), okuyucular=FIXED)
    check(said and "picture_at" not in said[0], f"an ordinary wake passes no picture time: {said}")


def pictures_keep_the_cache_breakpoint():
    """Gap 5: with the pictures in front of the slow segment it was never read from cache (the look sent it inline). The
    pictures now close the prompt, so the slow segment keeps its breakpoint like any other look."""
    seen = []
    orig = SL.karar_ver

    def spy(sabit, degisken, yavas="", ttl="", kareler=()):
        seen.append((ttl, len(kareler)))
        return orig(sabit, degisken, yavas, ttl, kareler)

    m = _Model()
    _fresh(m)
    with patch.object(SL, "karar_ver", spy), patch.object(SL, "onbellek_karari", lambda yavas, now: "5m"), \
            patch.object(fast_sense, "frames", _Frames()):
        SL.isle(_moment(), okuyucular=FIXED)
        SL.isle(_an(id="o9", olaylar=("sohbet_bitti",)), okuyucular=FIXED)
    check(seen[0] == ("5m", 2) and seen[1] == ("5m", 0), f"a look with pictures keeps the slow-segment breakpoint ({seen})")
    img, plain = m.calls[0], m.calls[1]
    marked = [b for b in img[1]["content"] if isinstance(b, dict) and b.get("_lucy_cache")] if isinstance(img[1]["content"], list) else []
    check(marked and marked[0]["_lucy_cache"] == "5m" and img[-1]["role"] == "user", "the breakpoint block sits in front of the pictures")
    check(plain[1]["role"] == "user" and plain[-1]["role"] == "system", "a plain look keeps its layout (question, then situation)")
    # the adapter turns the picture layout into: system blocks (stable | slow with a breakpoint | volatile), then the user turn
    from core.llm.providers import anthropic_provider as AP

    system, out, _rec = AP._convert_messages(img, "claude-sonnet-5-5")
    cached = [b for b in system if getattr(b, "ttl", "")]
    check(out and out[0]["role"] == "user" and len(out) == 1 and cached and cached[0].ttl == "5m"
          and isinstance(system[0], str) and not isinstance(system[-1], AP._Cached),
          "adapter: system = stable prompt | slow segment (breakpoint) | volatile, then the pictures as the user turn")


def a_moment_passes_the_conversation_hold():
    """Gap 3: a scene moment used to be dropped for 90 s after an exchange (`sohbet_suruyor`). It now reaches her with the
    fact; an ordinary wake keeps the hold."""
    chat = dict(since_chat=20.0)
    m = _Model()
    _fresh(m)
    with patch.object(fast_sense, "frames", _Frames()):
        r = SL.isle(_moment(id="c1", **chat), okuyucular=FIXED)
    check(r["cagri"] and r["kapi"] == "yeni" and len(m.calls) == 1, f"mid-conversation, a moment is a look: {r.get('kapi')}")
    vol = _volatile(m.calls[0])
    check("Eray seninle 20 sn önce konuştu; sohbetiniz sürüyor olabilir." in vol or "önce konuştu; sohbetiniz sürüyor olabilir" in vol,
          f"she gets the fact that he just talked to her: {vol[-300:]!r}")
    m2 = _Model()
    _fresh(m2)
    r2 = SL.isle(_an(id="c2", olaylar=("duygu",), **chat), okuyucular=FIXED)
    check(not r2["cagri"] and r2["kapi"] == "sohbet_suruyor" and not m2.calls, "an ordinary wake keeps the hold")
    with patch("perception.scene_since.pace", lambda now=None, ring=None: SimpleNamespace(window_sec=30.0, n=0, last_sec_ago=None)):
        quiet = SL._ani_blogu(_moment(id="c3", since_chat=4000.0))
    check("sohbetiniz" not in quiet, "not mid-conversation: no such line")


def spoke_during_the_look_is_a_fact():
    """Gap 3b: he spoke WHILE she was deciding: her line is still dropped (talking over him), but never silently."""
    from core.mind import initiative, self_act

    logs = []
    k = SimpleNamespace(soz="Vay!", oneri="", gosterilen="", anlatilan=())
    an = _moment(id="d1")
    with patch.object(initiative, "last_chat_at", lambda: T0 + 1.0), \
            patch.object(self_act, "_log", lambda msg: logs.append(msg)):
        out = self_act._soyle(k, an)
    check(out["durum"] == "olmadi" and "düşünürken konuştu" in out["neden"], f"dropped as a result she reads next look: {out}")
    check(logs and "soz birakildi" in logs[0], f"and logged: {logs}")


def a_seen_scene_and_her_watching_lines():
    """Audit 12-13 cause 2: a looping video. Her look gets the scene-memory fact (the settled reading wins over the
    published one) and her own spoken lines of this watching session; the life-loop prompt carries the body truth."""
    quiet = (patch.object(reflex, "moment_phrase", lambda i: ""), patch("perception.anticheat.protected_game", lambda fresh=False: ""),
             patch("perception.scene_since.pace", lambda now=None, ring=None: SimpleNamespace(window_sec=30.0, n=0, last_sec_ago=None)),
             patch("perception.hand_sense.since", lambda t0: SimpleNamespace(available=False)),
             patch("perception.hand_sense.now", lambda: 0.0))
    for p in quiet:
        p.start()
    try:
        m = _Model('{"karar": "soyle", "soz": "Maviden bir anda kapkaraya döndü.", "neden": "kesme"}')
        _fresh(m)
        with patch.object(fast_sense, "frames", _Frames()), patch.object(fast_sense, "session_started", lambda: T0 - 600.0), \
                patch.object(fast_sense, "moment_info", lambda i: {"sahne": {"kez": 1}}):
            r = SL.isle(_moment(id="l1"), okuyucular=FIXED)
        check(r["cagri"] and "kez görüyorsun" not in _volatile(m.calls[0]), "first sighting: no recurrence line")
        check("Bu izlemede son söylediklerin" not in _volatile(m.calls[0]), "nothing said yet in this session: no such line")
        check(list(SL._S["seyir_sozleri"]) == [(T0, "Maviden bir anda kapkaraya döndü.")], "her spoken line is kept")
        m2 = _Model()
        SL.install_for_tests(llm=m2, log_path=TMP / f"j_{uuid.uuid4().hex}.jsonl", kaynaklar=SECS, yurutucu=_kayit)
        with patch.object(fast_sense, "frames", _Frames()), patch.object(fast_sense, "session_started", lambda: T0 - 600.0), \
                patch.object(fast_sense, "moment_info", lambda i: {"sahne": {"kez": 3, "ilk_sn": 120.0, "sira": True}}):
            SL._S["seyir_sozleri"].append((T0 - 30.0, "Maviden bir anda kapkaraya döndü."))
            SL._S["seyir_sozleri"].append((T0 - 9000.0, "eski bir izlemeden"))
            SL.isle(_moment(id="l2", t=T0 + 40.0, ani=ANI + (("sahne_kez", 1),)), okuyucular=FIXED)
        vol = _volatile(m2.calls[0])
        check("Bu görüntüyü bu izlemede 3. kez görüyorsun" in vol and "video başa sarıyor olabilir" in vol,
              f"the settled scene fact reaches her look: {vol[-600:]!r}")
        check("Bu izlemede son söylediklerin: «Maviden bir anda kapkaraya döndü.»" in vol and "eski bir izlemeden" not in vol,
              "her own lines of THIS watching session ride beside the pictures")
        with patch.object(fast_sense, "moment_info", lambda i: None), patch.object(fast_sense, "session_started", lambda: None):
            b = SL._ani_blogu(_moment(id="l3", ani=ANI + (("sahne_kez", 2), ("sahne_sira", 0), ("sahne_ilk_sn", 50.0))))
        check("2. kez görüyorsun" in b and "başa sarıyor" not in b and "son söylediklerin" not in b,
              f"published fact when the sense kept nothing; no sequence -> no loop clause: {b!r}")
    finally:
        for p in quiet:
            p.stop()
    check("bedensel bir duyun yok" in SL.TALIMAT and "gözüm yandı" in SL.TALIMAT, "the life loop knows her body has no such senses")


def main():
    for fn in (look_carries_the_moment, partial_pictures, block_lines, not_soft_not_settled_not_gated, merge_keeps_the_moment,
               her_words_are_hers, pictures_keep_the_cache_breakpoint, a_moment_passes_the_conversation_hold,
               spoke_during_the_look_is_a_fact, a_seen_scene_and_her_watching_lines):
        fn()
    print(f"SELF LOOP MOMENT TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
