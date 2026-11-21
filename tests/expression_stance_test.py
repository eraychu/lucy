"""C3 "Duygu" Task 7 — tavır ve küslük yüzde, hafif jestte ve ses tonunda (tasarım §5; ADR-044, ADR-046).

- `will.active_stance(now)`: müzakeredeki isteğin son tavrı (geçiştirmede ukdedeki istek), gücü
  `istek gücü × exp(−yaş / ic_dunya.ifade.tavir_tau_sn)`; anlamlı değilse (irade unutma eşiği) `None`. Salt okunur.
- `choose_stance` will kilidi BIRAKILDIKTAN sonra `will.stance {v, tavir, guc}` yayınlar.
- `AffectSnapshot.expression()` önceliği: şefkat → öfke → tavır → küslük (kazanç `1 − ifade.kus_ses_kisma × kus`) →
  kırgınlık → bugünkü gibi. Tavır eşlemesi tablodan (TTS etiketi `_FISH_TAGS_KEEP` içinden).
- Küslüğe giriş / çıkış mood'da durum kaydıdır (`sulk_start` / `sulk_end`) → `affect.changed`.
- `core/mind/gesture` `affect.changed` ve `will.stance` dinler: yalnız `LIGHT` jest (`send_action`, source="auto") +
  `emotion_sync.push(force=True)`; var olan 20 sn jest aralığı. Duruş / kenar çağrısı yok.
- Bayrak `canlilik.v1` kapalı: tavır yok, olay jesti yok, ifade bugünkü gibi.
Ağ yok; sahte saat; gerçek `data/mood.json` / `data/will.json` / `data/rapport.json`a dokunulmaz.
"""
import ast
import contextlib
import math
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
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="expression_stance_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
try:
    import config.settings  # noqa: F401 — .env'i override=True ile yükler; bayrak ortamı ONDAN SONRA yazılır
except ImportError:
    pass

PASS = 0
BASE = time.mktime((2026, 11, 20, 12, 0, 0, 0, 0, -1))

# Tasarım §5 tablosu (arayüz; mühendislik) — testin beklediği değerler.
TAVIR_TABLO = {
    "yag_cekme": ("playful", "shy", "bashful"),
    "tartisma": ("serious", "neutral", "nod"),
    "diretme": ("annoyed", "angry", "angry_gesture"),
    "gecistirme": ("disappointed", "sad", "relieved_sigh"),
}
OLAY_JEST = {"sulk_start": "look_away", "sulk_end": "relieved_sigh", "refusal": "angry_gesture",
             "rival": "look_away"}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _fish_tags() -> set:
    """`voice/speaker._FISH_TAGS_KEEP` (modülü yüklemeden: pygame / ses aygıtı açılmasın)."""
    tree = ast.parse((ROOT / "voice" / "speaker.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "_FISH_TAGS_KEEP" for t in node.targets):
            return set(ast.literal_eval(node.value))
    raise AssertionError("_FISH_TAGS_KEEP bulunamadı")


@contextlib.contextmanager
def ortam(name: str, flag: bool = True):
    """Geçici mood / will / rapport / pending, sahte saat, tohumlu günlük kayma, bayrak, sahte beden çıkışı."""
    import jarvis_bridge
    from core import emotion_sync
    from core.mind import gesture, pending as P, rapport, urges, will as W
    from soul import mood
    from soul.affect import appraisal

    old_flag = os.environ.get("JARVIS_CANLILIK_V1")
    old = (mood.MOOD_PATH, mood._STATE, mood._STATE_PATH)
    clock = [BASE]
    sent, pushes = [], []
    mood.flush()
    os.environ["JARVIS_CANLILIK_V1"] = "1" if flag else "0"
    urges.set_seed_for_tests(name)
    try:
        with patch.object(time, "time", lambda: clock[0]), patch.object(W, "_eray_away", lambda: False), \
                patch.object(rapport, "situation", lambda: {"tur": "", "medya": ""}), \
                patch.object(jarvis_bridge, "send_action",
                             lambda g, params=None, source="auto": sent.append((g, dict(params or {}), source))), \
                patch.object(emotion_sync, "push", lambda *a, **kw: pushes.append(kw)):
            mood.MOOD_PATH = TMP / f"mood_{name}_{int(flag)}.json"
            mood._STATE = None
            mood._STATE_PATH = None
            mood.reset()
            rapport.reset_for_tests(str(TMP / f"rapport_{name}_{int(flag)}.json"))
            W.reset_for_tests(str(TMP / f"will_{name}_{int(flag)}.json"))
            if hasattr(P, "reset_for_tests"):
                P.reset_for_tests()
            gesture.reset_for_tests()
            appraisal.drain()
            yield SimpleNamespace(mood=mood, will=W, gesture=gesture, clock=clock, sent=sent, pushes=pushes)
            mood.flush()
    finally:
        mood.MOOD_PATH, mood._STATE, mood._STATE_PATH = old
        urges.set_seed_for_tests(None)
        if old_flag is None:
            os.environ.pop("JARVIS_CANLILIK_V1", None)
        else:
            os.environ["JARVIS_CANLILIK_V1"] = old_flag


def _cevap(tur, alinti="olmaz", guven=0.9, ciddi=False):
    from core.understanding.schema import OneriCevabi

    return OneriCevabi(soru_id="", tur=tur, alinti=alinti, guven=guven, ciddi=ciddi)


def _muzakere(e, metin: str, siddet: float = 0.9) -> str:
    """İstek doğar, önerilir, Eray reddeder → müzakere. İstek kimliği döner."""
    W, t = e.will, e.clock[0]
    d = W.desire(metin, siddet, "ic_ses", now=t)
    W.propose(d["id"], soz="Biraz film izleyelim mi?", now=t)
    W.on_answer(d["id"], _cevap("ret"), now=t)
    return d["id"]


def _tutum(tur: str, siddet: float):
    from core.understanding.schema import Tutum

    return [Tutum(tur=tur, siddet=siddet)]


def _hakaret(mood):
    return mood.on_user_message("sen aptalsın", signals=_tutum("hakaret", 0.8))


def _snap():
    import importlib

    return importlib.import_module("soul.affect.snapshot").build()


def _snapshot_cls():
    import importlib

    return importlib.import_module("soul.affect.snapshot").AffectSnapshot


def _ifade() -> dict:
    from core.mind import urges

    return urges.params()["ifade"]


# ------------------------------------------------------------------------------------------------ tavır tablosu
def tavir_tablosu():
    tags = _fish_tags()
    for tavir, (tts, avatar, _jest) in TAVIR_TABLO.items():
        with ortam(f"tablo_{tavir}") as e:
            rid = _muzakere(e, f"Eray'la bir şey yapmak ({tavir})")
            check(e.will.active_stance(now=e.clock[0]) is None, f"{tavir}: tavır seçilmeden aktif tavır yok")
            e.will.choose_stance(rid, tavir, now=e.clock[0])
            st = e.will.active_stance(now=e.clock[0])
            check(st is not None and st[0] == tavir and 0.0 < st[1] <= 1.0, f"{tavir}: aktif tavır {st}")
            snap = _snap()
            check(snap.extra.get("tavir") and snap.extra["tavir"][0] == tavir, f"{tavir}: snapshot extra {snap.extra}")
            ex = snap.expression()
            check(ex.tts_tag == tts and ex.avatar == avatar, f"{tavir}: ifade {ex}")
            check(ex.tts_tag in tags, f"{tavir}: etiket Fish beyaz listesinde ({ex.tts_tag})")
            if tavir == "gecistirme":
                check(abs(ex.gain - 0.9) < 1e-9, f"geçiştirme kazancı 0.9: {ex.gain}")
            else:
                check(ex.gain == 1.0, f"{tavir}: kazanç tam: {ex.gain}")
            check(e.mood.avatar_emotion() == avatar, f"{tavir}: yüz tavrı gösterir ({e.mood.avatar_emotion()})")
    # Tablonun bütün etiketleri beyaz listede, jestler LIGHT içinde.
    from core.mind import gesture

    for tavir, (tts, _a, jest) in TAVIR_TABLO.items():
        check(tts in tags and gesture.STANCE_GESTURES[tavir] == jest and jest in gesture.LIGHT, f"tablo {tavir}")
    for kind, jest in OLAY_JEST.items():
        check(gesture.AFFECT_GESTURES[kind] == jest and jest in gesture.LIGHT, f"olay tablosu {kind}")
    check(not (set(gesture.STANCE_GESTURES.values()) | set(gesture.AFFECT_GESTURES.values()))
          & (gesture.BODY | gesture.DRAMATIC), "tabloda BODY / DRAMATIC jest yok")


# ------------------------------------------------------------------------------------------------ tavır söner
def tavir_soner():
    with ortam("soner") as e:
        rid = _muzakere(e, "birlikte oyun oynamak")
        e.will.choose_stance(rid, "tartisma", now=e.clock[0])
        g0 = e.will.active_stance(now=e.clock[0])[1]
        tau = float(_ifade()["tavir_tau_sn"])
        e.clock[0] += tau
        g1 = e.will.active_stance(now=e.clock[0])
        istek = next(d for d in e.will.view(now=e.clock[0]) if d["id"] == rid)["guc"]
        check(g1 is not None and abs(g1[1] - istek * math.exp(-1.0)) < 1e-6,
              f"güç = istek gücü × exp(−yaş/tau): {g1} / {istek:.4f}")
        check(g1[1] < g0, "tavır gücü zamanla azalır")
        e.clock[0] += 5 * tau
        check(e.will.active_stance(now=e.clock[0]) is None, "anlamsızlaşan tavır yok")
        snap = _snap()
        check(snap.extra.get("tavir") is None, "snapshot: tavır yok")
        check(snap.expression().tts_tag == "", f"tavır sönünce ifade nötr: {snap.expression()}")
    with ortam("soner_kus") as e:
        _hakaret(e.mood)
        check(e.mood.label() == "sulk", "hakaret → küs")
        rid = _muzakere(e, "şarkı söylemek")
        e.will.choose_stance(rid, "yag_cekme", now=e.clock[0])
        check(_snap().expression().tts_tag == "playful", "tavır küslüğü ezer (öncelik 3 > 4)")
        tau = float(_ifade()["tavir_tau_sn"])
        e.clock[0] += 4 * tau
        snap = _snap()
        ex = snap.expression()
        check(snap.extra.get("tavir") is None, "tavır söndü")
        if snap.label == "sulk" or snap.kus > 0.2:
            check(ex.tts_tag == "disappointed" and ex.avatar == "sad", f"tavır sönünce küslük döner: {ex}")
        else:
            check(ex.tts_tag in ("disappointed", ""), f"tavır sönünce kırgınlık ya da nötr: {ex}")


# ------------------------------------------------------------------------------------------------ öncelik
def oncelik():
    S = _snapshot_cls()
    base = dict(label="neutral", label_text="dengeli", bond="close", bond_tr="yakın", valence=0.0, patience=0.6)
    ax0 = {"anger": 0.0, "hurt": 0.0, "flustered": 0.0, "playful": 0.0, "energy": 0.72, "speech_fatigue": 0.0}
    with ortam("oncelik"):
        tavir = {"canlilik": True, "tavir": ("diretme", 0.6)}
        ex = S(**base, axes={**ax0, "anger": 0.8}, extra=tavir).expression()
        check(ex.tts_tag == "angry" and ex.avatar == "angry", f"yoğun öfke tavrı ezer: {ex}")
        ex = S(**base, axes=dict(ax0), last_tone="yorgun", extra=tavir).expression()
        check(ex.caring and ex.tts_tag == "soft tone", f"şefkat (Eray yorgun) tavrı ezer: {ex}")
        ex = S(**{**base, "label": "sulk"}, axes={**ax0, "hurt": 0.7}, kus=0.8, last_tone="yorgun",
               extra=tavir).expression()
        check(ex.caring, f"şefkat küslüğü ve kırgınlığı da ezer: {ex}")
        ex = S(**base, axes={**ax0, "anger": 0.8}, last_tone="yorgun", extra=tavir).expression()
        check(ex.tts_tag == "angry", f"öfke yoğunken şefkat ezmez: {ex}")
        ex = S(**{**base, "label": "sulk"}, axes={**ax0, "hurt": 0.7}, kus=0.8,
               extra={"canlilik": True, "tavir": ("tartisma", 0.5)}).expression()
        check(ex.tts_tag == "serious", f"tavır küslüğü ve kırgınlığı ezer: {ex}")
        ex = S(**base, axes={**ax0, "hurt": 0.7}, extra={"canlilik": True, "tavir": None}).expression()
        check(ex.tts_tag == "disappointed" and ex.gain == 0.9, f"tavır yokken kırgınlık bugünkü gibi: {ex}")


# ------------------------------------------------------------------------------------------------ küslük kademeli
def kus_kademeli():
    S = _snapshot_cls()
    base = dict(label_text="küs", bond="close", bond_tr="yakın", valence=-0.2, patience=0.5,
                axes={"anger": 0.2, "hurt": 0.4, "flustered": 0.0, "playful": 0.0, "energy": 0.7,
                      "speech_fatigue": 0.0})
    with ortam("kademe") as e:
        k = float(_ifade()["kus_ses_kisma"])
        derin = S(label="sulk", kus=0.95, extra={"canlilik": True}, **base).expression()
        cozulen = S(label="neutral", kus=0.3, extra={"canlilik": True}, **base).expression()
        check(derin.tts_tag == "disappointed" and derin.avatar == "sad", f"derin küslük ifadesi: {derin}")
        check(abs(derin.gain - (1.0 - k * 0.95)) < 1e-9, f"kazanç = 1 − kus_ses_kisma × kus: {derin.gain}")
        check(derin.gain < cozulen.gain, f"derin küslük daha kısık: {derin.gain} < {cozulen.gain}")
        check(0.5 <= derin.gain <= 1.0 and 0.5 <= cozulen.gain <= 1.0, "kazançlar [0.5, 1] içinde")
        # Gerçek yol: hakaret → küs; özür küslüğü çözer → kazanç yükselir.
        _hakaret(e.mood)
        g_derin = _snap().expression().gain
        e.clock[0] += 60
        e.mood.on_user_message("özür dilerim, haklısın", signals=_tutum("ozur", 0.9))
        snap = _snap()
        check(snap.kus > 0.0 and snap.expression().gain > g_derin,
              f"çözülen küslükte kazanç yükselir: {g_derin:.3f} → {snap.expression().gain:.3f} (kus {snap.kus:.3f})")
    with ortam("kademe_kapali", flag=False):
        ex = S(label="sulk", kus=0.0, extra={"canlilik": False}, **base).expression()
        check(ex.tts_tag == "disappointed" and ex.gain == 0.9, f"bayrak kapalı küs bugünkü gibi: {ex}")


# ------------------------------------------------------------------------------------------------ olay → jest
def olay_jest():
    from core import bus

    with ortam("jest") as e:
        seen = []
        h0 = lambda **p: seen.append(p.get("kind"))   # noqa: E731
        bus.subscribe(bus.AFFECT_CHANGED, h0, module="expression_stance_test")
        try:
            _hakaret(e.mood)
        finally:
            bus.unsubscribe(bus.AFFECT_CHANGED, h0)
        kinds = [a.get("kind") for a in e.mood._load()["appraisals"]]
        check("sulk_start" in kinds and "sulk_start" in seen, f"küslüğe giriş durum kaydı → affect.changed: {kinds}")
        check([g for g, _p, _s in e.sent] == ["look_away"], f"küstü → look_away: {e.sent}")
        check(e.sent[0][2] == "auto" and e.sent[0][1] == {}, f"source=auto, parametresiz: {e.sent[0]}")
        check(e.pushes and all(p.get("force") is True for p in e.pushes), f"emotion_sync.push(force=True): {e.pushes}")
        # Öfkeyle ret (kendi kararı) → angry_gesture.
        e.clock[0] += 30
        e.mood.note_refusal("canım istemiyor")
        check(e.sent[-1][0] == "angry_gesture", f"öfkeyle ret → angry_gesture: {e.sent}")
        # Kıskançlık (ilişkiden; pencere adı yok) → look_away.
        e.clock[0] += 30
        e.mood.apply_rival(0.8, "", kaynak="baskasini_tercih")
        check(e.sent[-1][0] == "look_away", f"kıskançlık → look_away: {e.sent}")
        # Tavır: gönülsüz geçiştirme → relieved_sigh.
        e.clock[0] += 30
        rid = _muzakere(e, "beraber dizi izlemek")
        e.clock[0] += 30
        n = len(e.sent)
        e.will.choose_stance(rid, "gecistirme", now=e.clock[0])
        check([g for g, _p, _s in e.sent[n:]] == ["relieved_sigh"], f"geçiştirme → relieved_sigh: {e.sent[n:]}")
        # Küslük geçti (zamanla) → sulk_end → relieved_sigh.
        e.clock[0] += 6 * 3600
        n = len(e.sent)
        e.mood.note_spoken("hmm")
        kinds = [a.get("kind") for a in e.mood._load()["appraisals"]]
        check("sulk_end" in kinds, f"küslükten çıkış durum kaydı: {kinds}")
        check([g for g, _p, _s in e.sent[n:]] == ["relieved_sigh"], f"küslük geçti → relieved_sigh: {e.sent[n:]}")
        check(all(g in e.gesture.LIGHT for g, _p, _s in e.sent), f"hepsi LIGHT: {e.sent}")
        check(not any(g in e.gesture.BODY | e.gesture.DRAMATIC for g, _p, _s in e.sent), "BODY / DRAMATIC hiç yok")
        # Durum kayıtları "neden" değildir: duygu bloğunun nedenler satırına girmez.
        check("sulk_" not in _snap().prompt_block(), "durum kaydı neden listesine girmez")
    # Olay yükü: kind + intensity (AFFECT_CHANGED); will.stance {v, tavir, guc}.
    with ortam("yuk") as e:
        got, st = [], []
        h1 = lambda **p: got.append(p)   # noqa: E731
        h2 = lambda **p: st.append(p)    # noqa: E731
        bus.subscribe(bus.AFFECT_CHANGED, h1, module="expression_stance_test")
        bus.subscribe(bus.WILL_STANCE, h2, module="expression_stance_test")
        try:
            e.mood.note_refusal("istemiyorum")
            rid = _muzakere(e, "resim çizmek")
            e.will.choose_stance(rid, "diretme", now=e.clock[0])
        finally:
            bus.unsubscribe(bus.AFFECT_CHANGED, h1)
            bus.unsubscribe(bus.WILL_STANCE, h2)
        ref = [p for p in got if p.get("kind") == "refusal"]
        check(ref and isinstance(ref[0].get("intensity"), float), f"affect.changed yükünde intensity: {ref}")
        check(len(st) == 1 and st[0].get("tavir") == "diretme" and st[0].get("v") == 1
              and 0.0 < float(st[0].get("guc")) <= 1.0, f"will.stance yükü: {st}")


# ------------------------------------------------------------------------------------------------ öfkeyle ret izi
def ret_izi():
    """Ret öfkeyi boşaltır (anger × (1 − ret_bosalma)); yine de ret bir irade eylemidir ve tavır gibi yüzde / seste
    kalır, aynı `tavir_tau_sn` ile söner (tablo satırı `refusal`: angry / angry)."""
    with ortam("ret_izi") as e:
        e.mood.set_axes(anger=0.6)
        e.mood.note_refusal("canım istemiyor")
        anger = float(e.mood._load()["axes"]["anger"])
        check(anger < 0.55, f"ret öfkeyi öfke bandının altına boşalttı: {anger:.3f}")
        snap = _snap()
        ex = snap.expression()
        check(snap.extra.get("ret_izi"), f"ret izi anlamlı: {snap.extra}")
        check(ex.tts_tag == "angry" and ex.avatar == "angry", f"retten hemen sonra angry / angry: {ex}")
        check(e.mood.avatar_emotion() == "angry", f"yüz (emotion_sync yolu) angry: {e.mood.avatar_emotion()}")
        check(e.sent and e.sent[-1][0] == "angry_gesture", f"jest angry_gesture: {e.sent}")
        e.clock[0] += 4 * float(_ifade()["tavir_tau_sn"])
        snap = _snap()
        check(snap.extra.get("ret_izi") is None, "birkaç tavir_tau_sn sonra ret izi söndü")
        check(snap.expression().tts_tag != "angry", f"ret satırı artık yok: {snap.expression()}")
        check(e.mood.avatar_emotion() != "angry", f"yüz de döndü: {e.mood.avatar_emotion()}")
    # Tavır ile ret izi aynı öncelikte: güçlüsü kazanır; şefkat ve yoğun öfke ikisini de ezer.
    S = _snapshot_cls()
    base = dict(label="neutral", label_text="dengeli", bond="close", bond_tr="yakın", valence=0.0, patience=0.6)
    ax0 = {"anger": 0.3, "hurt": 0.0, "flustered": 0.0, "playful": 0.0, "energy": 0.72, "speech_fatigue": 0.0}
    with ortam("ret_oncelik"):
        ex = S(**base, axes=dict(ax0), extra={"canlilik": True, "tavir": ("tartisma", 0.3), "ret_izi": 0.5}).expression()
        check(ex.tts_tag == "angry", f"ret izi güçlüyse ret satırı: {ex}")
        ex = S(**base, axes=dict(ax0), extra={"canlilik": True, "tavir": ("tartisma", 0.6), "ret_izi": 0.2}).expression()
        check(ex.tts_tag == "serious", f"tavır güçlüyse tavır satırı: {ex}")
        ex = S(**base, axes=dict(ax0), last_tone="yorgun", extra={"canlilik": True, "ret_izi": 0.5}).expression()
        check(ex.caring, f"şefkat ret izini ezer: {ex}")
    with ortam("ret_kapali", flag=False) as e:
        e.mood.set_axes(anger=0.6)
        e.mood.note_refusal("istemiyorum")
        snap = _snap()
        check(snap.extra.get("ret_izi") is None and snap.expression().tts_tag == "angry",
              f"bayrak kapalı: ret izi yok, ifade bugünkü gibi (öfke boşalmadı): {snap.expression()}")


def ret_izi_ofke_ve_ozur():
    """I-3: ret izinin gücü retten hemen önceki gerçek öfkedir (sabit ağırlık yok); retten sonra gelen gönül alma
    (özür / sevgi / baş okşama kaydı) izi siler — yüz ve ses artık ret satırında kalmaz."""
    izler = {}
    for anger in (0.5, 0.9):
        with ortam(f"ret_guc_{anger}") as e:
            e.mood.set_axes(anger=anger)
            e.mood.note_refusal("canım istemiyor")
            rec = [a for a in e.mood._load()["appraisals"] if a.get("kind") == "refusal"][-1]
            check(abs(float(rec["w"]) - anger) < 0.011, f"ret kaydının gücü retten önceki öfke: {rec} / {anger}")
            izler[anger] = float(_snap().extra.get("ret_izi") or 0.0)
    check(izler[0.5] < izler[0.9], f"belirgin öfkeyle ret izi yoğun öfkeninkinden zayıf: {izler}")
    with ortam("ret_ozur") as e:
        e.mood.set_axes(anger=0.6)
        e.mood.note_refusal("canım istemiyor")
        check(_snap().extra.get("ret_izi"), "retten hemen sonra iz var")
        e.clock[0] += 30
        e.mood.on_user_message("özür dilerim, haklısın", signals=_tutum("ozur", 0.9))
        snap = _snap()
        ex = snap.expression()
        check(snap.extra.get("ret_izi") is None, f"özürden sonra ret izi yok: {snap.extra}")
        check(not (ex.tts_tag == "angry" and ex.avatar == "angry"), f"özürden sonra ifade ret satırı değil: {ex}")
        check(e.mood.avatar_emotion() != "angry", f"yüz de ret satırında kalmaz: {e.mood.avatar_emotion()}")
        # Özürden SONRA yeni bir ret yine iz bırakır (sıra yapısaldır, sayaç değil).
        e.clock[0] += 30
        e.mood.set_axes(anger=0.7)
        e.mood.note_refusal("yine istemiyorum")
        check(_snap().extra.get("ret_izi"), "özürden sonraki yeni ret iz bırakır")


# ------------------------------------------------------------------------------------------------ aralık
def aralik():
    from core.mind import gesture

    with ortam("aralik") as e:
        e.mood.note_refusal("hayır")
        e.clock[0] += 5
        e.mood.apply_rival(0.8, "", kaynak="baskasini_tercih")
        check([g for g, _p, _s in e.sent] == ["angry_gesture"], f"20 sn içinde ikinci jest yok: {e.sent}")
        check(gesture.react("rival", now=e.clock[0]) is None, "react: aralık kuralı")
        e.clock[0] += gesture.MIN_GAP_SEC + 1
        check(gesture.react("rival", now=e.clock[0]) == "look_away", "aralık dolunca jest")
        check(gesture.react("bilinmeyen", now=e.clock[0] + 100) is None, "tabloda olmayan olay jest üretmez")
        check(gesture.react("ukde", now=e.clock[0] + 200) is None, "ukde / ignored jest üretmez (tabloda yok)")


# ------------------------------------------------------------------------------------------------ duruş yok
def durus_yok():
    import jarvis_bridge
    from core import posture

    calls = []
    with ortam("durus") as e, \
            patch.object(posture, "request", lambda *a, **k: calls.append(("request", a))), \
            patch.object(posture, "set_overlay", lambda *a, **k: calls.append(("overlay", a))), \
            patch.object(jarvis_bridge, "window_command", lambda *a, **k: calls.append(("ledge", a))):
        _hakaret(e.mood)
        e.clock[0] += 30
        e.mood.note_refusal("hayır")
        e.clock[0] += 30
        rid = _muzakere(e, "dans etmek")
        e.clock[0] += 30
        e.will.choose_stance(rid, "diretme", now=e.clock[0])
        check(e.sent, "jestler gönderildi")
        check(not calls, f"olaylar duruş / kenar çağrısı üretmez: {calls}")
        check(all(posture.posture_for_action(g) is None for g, _p, _s in e.sent), "gönderilen jest duruş değildir")
    tablo = set(e.gesture.STANCE_GESTURES.values()) | set(e.gesture.AFFECT_GESTURES.values())
    check(tablo and all(posture.posture_for_action(g) is None for g in tablo),
          f"tablodaki hiçbir jest duruş değildir: {sorted(g for g in tablo if posture.posture_for_action(g))}")


# ------------------------------------------------------------------------------------------------ kilit sırası
def _held_elsewhere(lock) -> bool:
    got = []

    def probe():
        ok = lock.acquire(timeout=1.0)
        got.append(ok)
        if ok:
            lock.release()

    th = threading.Thread(target=probe)
    th.start()
    th.join()
    return not got[0]


def kilit_sirasi():
    from core import bus

    with ortam("kilit") as e:
        held = []
        h = lambda **p: held.append(_held_elsewhere(e.will._LOCK))   # noqa: E731
        bus.subscribe(bus.WILL_STANCE, h, module="expression_stance_test")
        try:
            rid = _muzakere(e, "bir şiir yazmak")
            e.will.choose_stance(rid, "tartisma", now=e.clock[0])
            rid2 = _muzakere(e, "bir oyun kurmak")
            with e.will._LOCK:   # dış çağıran kilidi tutuyorsa yayın kilit bırakılınca olur
                e.will.choose_stance(rid2, "yag_cekme", now=e.clock[0])
                check(len(held) == 1, f"kilit tutulurken will.stance yayınlanmaz: {held}")
            e.will._flush_feelings()
        finally:
            bus.unsubscribe(bus.WILL_STANCE, h)
        check(len(held) == 2 and not any(held), f"will.stance will kilidi bırakıldıktan sonra: {held}")
        # snapshot.build will'i mood kilidi DIŞINDA okur.
        seen = []
        real = e.will.active_stance

        def spy(now=None):
            seen.append(_held_elsewhere(e.mood._LOCK))
            return real(now)

        with patch.object(e.will, "active_stance", spy):
            _snap()
            e.mood.avatar_emotion()
        check(seen and not any(seen), f"will.active_stance mood kilidi altında çağrılmadı: {seen}")


# ------------------------------------------------------------------------------------------------ bayrak kapalı
def bayrak_kapali():
    from core import bus

    with ortam("kapali", flag=False) as e:
        st = []
        h = lambda **p: st.append(p)   # noqa: E731
        bus.subscribe(bus.WILL_STANCE, h, module="expression_stance_test")
        try:
            rid = _muzakere(e, "Eray'la bir film izlemek")
            e.will.choose_stance(rid, "diretme", now=e.clock[0])
        finally:
            bus.unsubscribe(bus.WILL_STANCE, h)
        check(e.will.active_stance(now=e.clock[0]) is None, "bayrak kapalı: aktif tavır yok")
        check(not st, f"bayrak kapalı: will.stance yayınlanmaz: {st}")
        snap = _snap()
        check(snap.extra.get("tavir") is None, "bayrak kapalı: snapshot tavırsız")
        check(snap.expression().tts_tag == "", f"bayrak kapalı: ifade bugünkü gibi: {snap.expression()}")
        _hakaret(e.mood)
        kinds = [a.get("kind") for a in e.mood._load()["appraisals"]]
        check("sulk_start" not in kinds, f"bayrak kapalı: küslük durum kaydı yok: {kinds}")
        check(not e.sent, f"bayrak kapalı: olay jesti yok: {e.sent}")
        check(e.mood.avatar_emotion() == "sad", "bayrak kapalı: yüz eski eşlemeyle (küs → sad)")


# ------------------------------------------------------------------------------------------------ yedek + kayma
def yedek_ve_kayma():
    from core.mind import urges
    from soul import persona

    out = urges._compute({}, "a")
    check(out["ifade"] == urges._YEDEK_IFADE, f"persona yoksa yedek (kaymasız): {out['ifade']}")
    a = urges._compute({"gunluk_kayma": 0.15}, "tohum-1")["ifade"]
    b = urges._compute({"gunluk_kayma": 0.15}, "tohum-2")["ifade"]
    check(a != b, f"iki tohumda farklı değer: {a} / {b}")
    raw = dict(persona.ic_dunya() or {})
    eski = {k: v for k, v in raw.items() if k != "ifade"}
    full, onceki = urges._compute(raw, "dizi"), urges._compute(eski, "dizi")
    check({k: v for k, v in full.items() if k != "ifade"} == {k: v for k, v in onceki.items() if k != "ifade"},
          "persona ic_dunya.ifade önceki bölümlerin kaymasını değiştirmez")
    check(set(raw.get("ifade") or {}) >= {"tavir_tau_sn", "kus_ses_kisma"}, f"persona ifade: {raw.get('ifade')}")
    urges.set_seed_for_tests("canli")
    try:
        p = urges.params()["ifade"]
        check(p["tavir_tau_sn"] > 0 and 0 < p["kus_ses_kisma"] <= 0.5, f"params ifade: {p}")
    finally:
        urges.set_seed_for_tests(None)


def gercek_dosyalar_dokunulmadi(before: dict):
    from soul import mood

    mood.flush()
    time.sleep(mood.FLUSH_DELAY_SEC + 0.3)
    for path, mt in before.items():
        now = path.stat().st_mtime_ns if path.exists() else None
        check(now == mt, f"gerçek {path.name} dokunulmadı")


if __name__ == "__main__":
    real = {ROOT / "data" / n: None for n in ("mood.json", "will.json", "rapport.json")}
    real = {p: (p.stat().st_mtime_ns if p.exists() else None) for p in real}
    for fn in (tavir_tablosu, tavir_soner, oncelik, kus_kademeli, olay_jest, ret_izi, ret_izi_ofke_ve_ozur, aralik,
               durus_yok, kilit_sirasi, bayrak_kapali, yedek_ve_kayma):
        fn()
        print(f"OK {fn.__name__}")
    gercek_dosyalar_dokunulmadi(real)
    print(f"expression_stance_test: {PASS} kontrol geçti")
