"""Duygu anlık görüntüsü — duygu otoritesinin TEK okuma API'si (ADR-031).

Her ses yolu (diyalog, iç ses, dokunma refleksi, inisiyatif, watch_react, live_voice) aynı bloğu okur;
ses tonu ve avatar ifadesi aynı `expression()` eşlemesinden beslenir.

Blok SAYI içermez (model sayıdan sebep uyduruyordu); his sözcükleri + NEDENLER + açık kırgınlıklar +
eğilim + Eray'ın konuşma tonu. Kod cümle yazmaz (ADR-010): bunlar durum bildirimidir.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from soul.affect import appraisal as A
from soul.affect import grievances as G

CAUSE_WINDOW_SEC = 30 * 60
MAX_CAUSES = 4

_AXIS_TR = {"anger": "öfke", "hurt": "kırgınlık", "flustered": "utanma", "playful": "oyunbazlık"}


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
    directives: str = ""
    user_text: str = ""
    extra: dict = field(default_factory=dict)
    kus: float = 0.0              # C3 küslük düzeyi (bayrak açık; sönmüş)

    # ---------------------------------------------------------------- prompt
    def feelings(self) -> list[str]:
        out = []
        # C3: küslük his sözüyle (sayısız): eşikteyse küs; küsmüştü ve eşiğin altında hâlâ sürüyorsa çözülüyor.
        if self.extra.get("canlilik"):   # yalnız bayrak açık yol (kapalıyken istem birebir eskisi)
            if self.label == "sulk":
                out.append("küssün; mesafelisin")
            elif _level(self.kus):
                out.append("küslüğün çözülüyor")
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
            lines.append("- Açık kırgınlıkların: " + "; ".join(
                f"{cause} ({_ago(age)}; {state}; {hint})" for cause, age, state, _r, hint in self.grievances)
                + ". Bunları yok sayma, \"kızmadım\" deme; ama abartıp büyütme de. Kırgınlık sürer, aynı lafı "
                "üst üste sokmak ise kalıptır.")
        if self.trend:
            lines.append(f"- Son yarım saat: {self.trend}.")
        if self.tone:
            lines.append(f"- Eray'ın son konuşmalarının tonu: {self.tone}.")
        if self.directives:
            lines.append(f"- Davranış: {self.directives}")
        lines.append("- KURAL: Hislerinin nedeni yalnız burada ve bilinç bloğunda yazanlardır. Burada olmayan bir "
                     "sebep (yanağın yanıyor, sallanıyorsun, biri dürttü…) UYDURMA. Duygunu etiketleme; "
                     "tonunla ve kelime seçiminle belli et.")
        return "\n".join(lines)

    # ---------------------------------------------------------------- ifade (TTS + avatar)
    def expression(self) -> Expression:
        ax = self.axes
        caring = self.last_tone == "yorgun" or self._distress()
        if caring and float(ax.get("anger") or 0.0) < 0.55:
            return Expression("soft tone", 0.8, "relaxed", True)
        if float(ax.get("anger") or 0.0) >= 0.55:
            return Expression("angry", 1.0, "angry")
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

    def _distress(self) -> bool:
        if not self.user_text:
            return False
        try:
            from soul import conversation

            return conversation.tease_license(self.user_text, bond=self.bond)[0] == "kapalı"
        except ImportError:
            return False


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
        last_tone = (str(tone_items[-1].get("tone")) if tone_items
                     and t - float(tone_items[-1].get("t") or 0.0) <= 600 else "")
        valence = mood._num(data, "valence", 0.0)
        patience = mood._num(data, "patience", 0.68)
        bond, bond_tr = mood._bond_stage(mood._num(data, "affinity", 0.55))
        kustu = bool((data.get("kus") or {}).get("kustu")) if isinstance(data.get("kus"), dict) else False
    label = mood.label()
    kus = mood.kus_level(t) if kustu else 0.0   # hiç küsmediyse (yalnız sitem) "çözülüyor" denmez
    causes = tuple((t - float(a.get("t") or t), str(a.get("cause") or ""), str(a.get("effect") or ""))
                   for a in reversed(appraisals) if t - float(a.get("t") or 0.0) <= CAUSE_WINDOW_SEC)[:MAX_CAUSES]
    live = mood._canlilik()
    replies = int(data.get("reply_count") or 0)
    # Laf sokma ipucu — bayrak açık: son söyleyiş izinden (zamanla; C3); kapalı: cevap sırasından (eski yol).
    griev = tuple((str(g.get("cause") or ""), t - float(g.get("at") or t), G.repair_state_tr(g), round(r, 2),
                   G.voice_hint(g, now=t) if live else G.voice_hint(g, replies))
                  for g, r in open_g[:3])
    return AffectSnapshot(
        label=label, label_text=mood._LABEL_TEXT.get(label, "dengeli"), bond=bond, bond_tr=bond_tr,
        axes={k: round(float(v), 3) for k, v in ax.items()}, valence=valence, patience=patience,
        causes=causes, grievances=griev, trend=trend, tone=tone, last_tone=last_tone,
        directives=mood.prompt_directives(), user_text=str(user_text or ""), kus=kus,
        extra={"canlilik": live})
