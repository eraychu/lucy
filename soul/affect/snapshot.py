"""Duygu anlık görüntüsü — duygu otoritesinin TEK okuma API'si (ADR-031).

Her ses yolu (diyalog, iç ses, dokunma refleksi, inisiyatif, watch_react, live_voice) aynı bloğu okur;
ses tonu ve avatar ifadesi aynı `expression()` eşlemesinden beslenir.

Blok SAYI içermez (model sayıdan sebep uyduruyordu); his sözcükleri + NEDENLER + açık kırgınlıklar +
eğilim + Eray'ın konuşma tonu. Kod cümle yazmaz (ADR-010): bunlar durum bildirimidir.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from soul.affect import appraisal as A
from soul.affect import grievances as G

CAUSE_WINDOW_SEC = 30 * 60
MAX_CAUSES = 4

_AXIS_TR = {"anger": "öfke", "hurt": "kırgınlık", "flustered": "utanma", "playful": "oyunbazlık"}
# The rule closing her feelings block; the lean prompt says it once in its static part (`core/turn/lean_context`).
FEELINGS_RULE = ("- KURAL: Hislerinin nedeni yalnız burada belirtilenlerle sınırlı. Belirtilmeyen bir neden UYDURMA. "
                 "Yüz ifaden veya birinin seni nasıl gördüğü tek başına ne hissettiğini göstermez. "
                 "Hissin doğrudan sorulursa şimdiki hâline göre açıkça yanıtla. Diğer zamanlarda tonuna yansısın.")

# C3 §5 — tavır → (Fish TTS etiketi, kazanç, avatar duygusu). Mühendislik (arayüz eşlemesi; kişilik değil): etiketler
# voice/speaker `_FISH_TAGS_KEEP` içinden, avatar duyguları avatar sözlüğünden.
_TAVIR_IFADE = {
    "yag_cekme": ("playful", 1.0, "shy"),
    "tartisma": ("serious", 1.0, "neutral"),
    "diretme": ("annoyed", 1.0, "angry"),
    "gecistirme": ("disappointed", 0.9, "sad"),
}
# Öfkeyle ret (C3 §5 tablo satırı `refusal`): Lucy'nin irade eylemi; tavır gibi aynı tavır önceliğinde ve aynı sönmeyle.
_RET_IFADE = ("angry", 1.0, "angry")
# Durum kayıtları (küslüğe giriş / çıkış; soul/mood `_kus_watch`) neden değildir: "Nedenleri" satırına girmez.
_DURUM_KAYITLARI = frozenset({"sulk_start", "sulk_end"})
# C6 T5a: Eray's state is "current" while his last tone entry is this fresh (engineering: same window as last_tone).
HAL_TAZE_SN = A.TON_TAZE_SN
_SEFKAT_HALLERI = frozenset({"yorgun", "uzgun"})   # his state calls for tenderness (soft voice)


def _hal_tr(labels) -> str:
    """Display names of state labels (one source: core.understanding.schema.ERAY_HALLERI)."""
    try:
        from core.understanding.schema import ERAY_HALLERI
    except ImportError:
        ERAY_HALLERI = {}
    return ", ".join(ERAY_HALLERI.get(x, x) for x in labels if x not in ("notr", "nötr"))


def _level(v: float) -> str:
    if v < 0.2:
        return ""
    if v < 0.45:
        return "hafif"
    if v < 0.7:
        return "belirgin"
    return "yoğun"


def _ago(sec: float) -> str:
    sec = max(0, int(sec))
    if sec < 90:
        return "az önce"
    if sec < 3600:
        return f"{sec // 60} dk önce"
    return f"{sec // 3600} saat önce"


@dataclass(frozen=True)
class Expression:
    tts_tag: str = ""        # Fish TTS etiketi (whitelist)
    gain: float = 1.0        # çalma kazancı (şefkatte kısık)
    avatar: str = "neutral"
    caring: bool = False


@dataclass(frozen=True)
class AffectSnapshot:
    label: str
    label_text: str
    bond: str
    bond_tr: str
    axes: dict
    valence: float
    patience: float
    causes: tuple = ()            # ((yaş_sn, neden, etki), ...)
    grievances: tuple = ()        # ((neden, yaş_sn, onarım_durumu, kalan), ...)
    trend: str = ""
    tone: str = ""
    last_tone: str = ""
    hal: tuple = ()               # C6 T5a: Eray's current state labels (fresh last tone entry), ERAY_HALLERI keys
    hal_emin: bool = True         # False: Understanding was unsure of that reading
    directives: str = ""
    user_text: str = ""
    extra: dict = field(default_factory=dict)
    kus: float = 0.0              # C3 küslük düzeyi (sönmüş)
    buruk: bool = False           # C3 burukluk izi anlamlı mı (`ozel_ses.unutma_esigi` üstü)

    # ---------------------------------------------------------------- prompt
    def feelings(self) -> list[str]:
        out = []
        # C3: küslük his sözüyle (sayısız): eşikteyse küs; küsmüştü ve eşiğin altında hâlâ sürüyorsa çözülüyor.
        if self.label == "sulk":
            out.append("küssün; mesafelisin")
        elif _level(self.kus):
            out.append("küslüğün çözülüyor")
        if self.buruk:   # C3: içinde kalan bir isteğin ruh hâlindeki izi (sayısız)
            out.append("içinde bir burukluk var")
        for key, tr in _AXIS_TR.items():
            lv = _level(float(self.axes.get(key) or 0.0))
            if lv:
                out.append(f"{lv} {tr}")
        if float(self.axes.get("energy") or 0.7) < 0.3:
            out.append("enerjin düşük")
        if float(self.axes.get("speech_fatigue") or 0.0) >= 0.6:
            out.append("konuşmaktan yoruldun")
        if self.valence > 0.35:
            out.append("keyfin yerinde")
        elif self.valence < -0.3:
            out.append("keyifsizsin")
        if self.patience < 0.3:
            out.append("sabrın azaldı")
        return out

    def prompt_block(self) -> str:
        lines = ["[DUYGULARIM — tek doğru kaynak; sayı değil his]",
                 f"- Genel: {self.label_text}. Eray'la bağın: {self.bond_tr}."]
        feel = self.feelings()
        lines.append("- Hislerin: " + (", ".join(feel) if feel else "sakinsin, belirgin bir duygu yok") + ".")
        if self.causes:
            lines.append("- Nedenleri (yeniden eskiye): " + "; ".join(
                f"{_ago(age)}: {cause} → {effect}" for age, cause, effect in self.causes) + ".")
        if self.grievances:
            lines.append("- Kırgınlık hatıraların (yaşandı, unutmadın): " + "; ".join(
                f"{cause} ({_ago(age)}; {state}; {hint})" for cause, age, state, _r, hint in self.grievances)
                + ". Bunlar hatıra, her sözde açılacak bir konu değil: bağlantılı bir şey olursa ya da yeri gelirse "
                "dönersin; o an laf sokabilir ya da içindeki kırgınlığı belli edebilirsin (art arda değil; en son "
                "ne kadar yeni söylediysen o kadar az, zamanla söner). Bir kırgınlığı gerçekten dile getirirsen cevabının sonuna "
                "[sitem: kimlik] yaz (kimlik parantezde; görünmez, sayaç buradan işler). Olmadı deme; ama Eray'ın istediğini küçük "
                "bir kırgınlık yüzünden yapmamazlık da etme.")
        if self.trend:
            lines.append(f"- Son yarım saat: {self.trend}.")
        if self.tone:
            lines.append(f"- Eray'ın son konuşmalarının tonu: {self.tone}.")
        hal = _hal_tr(self.hal)
        if hal:
            lines.append(f"- Eray'ın şu anki hâli: {hal}" + (" (emin değilsin)" if not self.hal_emin else "") + ".")
        if self.directives:
            lines.append(f"- Davranış: {self.directives}")
        lines.append(FEELINGS_RULE)
        return "\n".join(lines)

    # ---------------------------------------------------------------- ifade (TTS + avatar)
    def expression(self) -> Expression:
        """Öncelik: şefkat → öfke → tavır (C3) → küslük (C3) → kırgınlık → bugünkü sıra (`extra["tavir"]`, `kus`)."""
        ax = self.axes
        caring = bool(_SEFKAT_HALLERI & set(A.labels_of({"tone": self.last_tone})))   # the tone label is the model's reading
        if caring and float(ax.get("anger") or 0.0) < 0.55:
            return Expression("soft tone", 0.8, "relaxed", True)
        if float(ax.get("anger") or 0.0) >= 0.55:
            return Expression("angry", 1.0, "angry")
        # Tavır ve öfkeyle ret izi aynı öncelikte: ikisi birden varsa güçlüsü (ret öfkeyi boşaltsa da bir süre
        # yüzde / seste kalır; `extra["ret_izi"]`).
        stance, ret = self.extra.get("tavir"), self.extra.get("ret_izi")
        cand = []
        if stance and stance[0] in _TAVIR_IFADE:
            cand.append((float(stance[1]), _TAVIR_IFADE[stance[0]]))
        if ret:
            cand.append((float(ret), _RET_IFADE))
        if cand:
            tag, gain, avatar = max(cand, key=lambda c: c[0])[1]
            return Expression(tag, gain, avatar)
        if self.kus > 0.0 and (self.label == "sulk" or _level(self.kus)):
            # Küs ya da küslüğü çözülüyor: ses derin küslükte daha kısık (kademeli; `ic_dunya.ifade.kus_ses_kisma`).
            return Expression("disappointed", 1.0 - _kus_ses_kisma() * min(1.0, self.kus), "sad")
        if float(ax.get("hurt") or 0.0) >= 0.5 or self.label == "sulk":
            return Expression("disappointed", 0.9, "sad")
        if float(ax.get("flustered") or 0.0) >= 0.55:
            return Expression("nervous", 0.95, "shy")
        if self.label == "annoyed":
            return Expression("annoyed", 1.0, "angry")
        if float(ax.get("playful") or 0.0) >= 0.5:
            return Expression("playful", 1.0, "smug")
        if float(ax.get("energy") or 1.0) < 0.3:
            return Expression("calm", 0.85, "relaxed")
        if float(ax.get("speech_fatigue") or 0.0) >= 0.6:
            return Expression("soft tone", 0.9, "relaxed")
        return Expression("", 1.0, "neutral")


def _trend(data: dict, now: float) -> str:
    pts = [h for h in (data.get("history") or []) if now - float(h.get("t") or 0.0) <= CAUSE_WINDOW_SEC]
    if len(pts) < 2:
        return ""
    dv = float(pts[-1].get("v") or 0.0) - float(pts[0].get("v") or 0.0)
    if dv <= -0.15:
        return "keyfin düşüyor"
    if dv >= 0.15:
        return "keyfin yükseliyor"
    return ""


def build(user_text: str = "", now: float | None = None) -> AffectSnapshot:
    from soul import mood

    t = time.time() if now is None else float(now)
    with mood._LOCK:
        data = mood._load()
        mood._grievance_floor(data, t)
        ax = dict(mood._axes(data))
        appraisals = list(data.get("appraisals") or [])
        open_g = G.open_list(data, t)
        trend = _trend(data, t)
        tone = A.tone_summary(data)
        tone_items = data.get("tone") or []
        son = tone_items[-1] if tone_items and isinstance(tone_items[-1], dict) else {}
        taze = bool(son) and t - float(son.get("t") or 0.0) <= HAL_TAZE_SN
        last_tone = str(son.get("tone") or "") if taze else ""
        hal = A.labels_of(son) if taze else ()
        hal_emin = bool(son.get("emin", True)) if taze else True
        valence = mood._num(data, "valence", 0.0)
        patience = mood._num(data, "patience", 0.68)
        bond, bond_tr = mood._bond_stage(mood._num(data, "affinity", 0.55))
        kustu = bool((data.get("kus") or {}).get("kustu")) if isinstance(data.get("kus"), dict) else False
        buruk_iz = mood._ukde_value(data, t)   # C3: mood'un kendi izi (will'e gidilmez)
        son_ret = _last_refusal(appraisals)    # C3 §5: öfkeyle retin kaydı (mood verisi; kilit altında okunur)
    label = mood.label()
    kus = mood.kus_level(t) if kustu else 0.0   # hiç küsmediyse (yalnız sitem) "çözülüyor" denmez
    causes = tuple((t - float(a.get("t") or t), str(a.get("cause") or ""), str(a.get("effect") or ""))
                   for a in reversed(appraisals) if t - float(a.get("t") or 0.0) <= CAUSE_WINDOW_SEC
                   and a.get("kind") not in _DURUM_KAYITLARI)[:MAX_CAUSES]
    stance = _active_stance(t)   # C3 §5: will'den salt okunur, mood kilidi DIŞINDA (kopya yok)
    ret_izi = _refusal_trace(son_ret, t)
    # Laf sokma ipucu: son söyleyiş izinden (zamanla; C3).
    griev = tuple((str(g.get("cause") or ""), t - float(g.get("at") or t), G.repair_state_tr(g), round(r, 2),
                   G.voice_hint(g, now=t))
                  for g, r in open_g[:3])
    return AffectSnapshot(
        label=label, label_text=mood._LABEL_TEXT.get(label, "dengeli"), bond=bond, bond_tr=bond_tr,
        axes={k: round(float(v), 3) for k, v in ax.items()}, valence=valence, patience=patience,
        causes=causes, grievances=griev, trend=trend, tone=_hal_tr(tone.split(", ")) if tone else "",
        last_tone=last_tone, hal=hal, hal_emin=hal_emin,
        directives=mood.prompt_directives(), user_text=str(user_text or ""), kus=kus,
        buruk=buruk_iz > 0.0 and buruk_iz >= _unutma_esigi(), extra={"tavir": stance, "ret_izi": ret_izi})


# Gönül alma kayıtları (soul/affect/appraisal: `utterance` özür / sevgi, `touch` baş okşama). Retten SONRA gelen biri
# retin yüzde / seste kalan izini siler (yapısal sıra; kelime, sayaç ya da süre değil).
_ONARIM_KAYITLARI = frozenset({"apology", "affection", "headpat"})


def _last_refusal(appraisals) -> dict | None:
    """Neden kayıtlarındaki en son öfkeyle ret (`kind="refusal"`; soul/mood.note_refusal). Ondan daha yeni bir gönül
    alma kaydı varsa (`_ONARIM_KAYITLARI`) None: Eray gönlünü aldıktan sonra yüz ve ses ret satırında kalmaz."""
    for a in reversed(appraisals or []):
        if not isinstance(a, dict):
            continue
        kind = a.get("kind")
        if kind in _ONARIM_KAYITLARI:
            return None
        if kind == "refusal":
            return a
    return None


def _refusal_trace(rec: dict | None, now: float) -> float | None:
    """Öfkeyle retin yüzde / seste kalan izi (C3 §5): kaydın gücü × exp(−yaş / `ic_dunya.ifade.tavir_tau_sn`) — tavırla
    aynı sönme; anlamlılık eşiği `will.active_stance`'ınki (`irade.unutma_esigi`). Yeni sayı, sayaç ya da tutma süresi
    yok. Anlamlı değilse ya da okunamazsa None."""
    if rec is None:
        return None
    try:
        from core.mind import urges

        p = urges.params()
        tau = max(1.0, float(p["ifade"]["tavir_tau_sn"]))   # mühendislik: sıfıra bölme sigortası
        esik = float(p["irade"]["unutma_esigi"])
        w = max(0.0, min(1.0, float(rec.get("w") or 0.0)))
        age = max(0.0, float(now) - float(rec.get("t") or 0.0))
    except (ImportError, KeyError, TypeError, ValueError):
        return None
    g = w * math.exp(-age / tau)
    return g if g > 0.0 and g >= esik else None


def refusal_trace(appraisals, now: float) -> float | None:
    """`_refusal_trace` kamu yolu (soul/mood `_stance_face`: yüz için ucuz ön denetim)."""
    return _refusal_trace(_last_refusal(appraisals), now)


def _active_stance(now: float):
    """Müzakeredeki tavır (C3 §5; otoritesi core/mind/will, salt okunur). Okunamazsa None: ifade tavırsız."""
    try:
        from core.mind import will

        return will.active_stance(now)
    except (ImportError, KeyError, TypeError, ValueError, OSError, AttributeError):
        return None


def _kus_ses_kisma() -> float:
    """Küslükte ses kısma payı (`ic_dunya.ifade.kus_ses_kisma`; günlük kaymalı). Okunamazsa 0: kazanç tam."""
    try:
        from core.mind import urges

        return max(0.0, min(0.5, float(urges.params()["ifade"]["kus_ses_kisma"])))
    except (ImportError, KeyError, TypeError, ValueError):
        return 0.0


def _unutma_esigi() -> float:
    """Burukluğun "anlamlı" eşiği: özel iç sesin unutma eşiği (`ic_dunya.ozel_ses.unutma_esigi`; tek yer, günlük
    kaymalı). Okunamazsa 1.0: his satırı girmez (bilinmeyen eşikle uydurma his yok)."""
    try:
        from core.mind import urges

        return float(urges.params()["ozel_ses"]["unutma_esigi"])
    except (ImportError, KeyError, TypeError, ValueError):
        return 1.0
