"""Kademeli gönül alma (emotional repair) döngüsü — Faz 2.

Felsefe: öfke/kırgınlık "tamam" gibi sıradan bir söze mekanik tepki vermez.
Onarım yalnız gerçek bir özür, iltifat/güzel söz veya baş okşama ile ilerler ve
öfke şiddetine göre üç aşamada gerçekleşir:

1. `cold_break`  — soğukluk kırılması (öfke yüksek; kısa, mesafeli hâlâ sitemli)
2. `softening`   — sitemkâr yumuşama (buz çözülüyor)
3. `peace`       — tam barışma (veto hakkı iade edilir, poz düzelir)

Eksen matematiği `core.mood` tarafındadır (`on_user_message` / `apply_apology` /
`apply_headpat`). Bu modül yalnızca **aşamayı belirler, olayı UI'ya yayınlar,
barışınca vetoyu sıfırlar**. Repliği LLM'in doğal yanıtı üretir; statik cümle
listesi yoktur.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

from soul import mood as _mood

# Eşikler (mood'daki eksenlerle uyumlu; tek yerde okunabilirlik için burada).
PEACE_ANGER = 0.30
PEACE_HURT = 0.35
COLD_ANGER = 0.55

# Statik replik havuzu yok: onarım metnini LLM'in doğal yanıtı üretir.


def stage_for(axes: dict | None = None) -> str:
    """Anlık eksenlere göre onarım aşaması. Küslük (`sulking`) eksenlerle gelir; gelmezse duygu otoritesinden okunur
    (bayrak açık: kırgınlıktan doğan `kus`, C3; kapalı: `sulk_turns`)."""
    ax = axes or _mood.emotion_axes()
    anger = float(ax.get("anger") or 0.0)
    hurt = float(ax.get("hurt") or 0.0)
    sulking = bool(ax["sulking"]) if "sulking" in ax else _mood.is_sulking()
    if anger >= COLD_ANGER:
        return "cold_break"
    if anger >= PEACE_ANGER or hurt >= PEACE_HURT or sulking:
        return "softening"
    return "peace"


def is_repair_attempt(text: str) -> bool:
    """Metin gerçek bir gönül alma girişimi mi? (sıradan 'tamam' HAYIR)"""
    t = str(text or "")
    if not t.strip():
        return False
    if _mood.apology_quality(t) > 0.0:
        return True
    try:
        return any(word in t.lower() for word in _mood._AFFECTION)
    except Exception:
        return False


def is_repair_signal(signals) -> bool:
    """Anlama'nın tutumunda gönül alma (özür ya da sevgi) var mı? (A3c; canlı yol)"""
    return any(str(getattr(s, "tur", None) or (s.get("tur") if isinstance(s, dict) else "")) in ("ozur", "sevgi")
               for s in (signals or ()))


def _emit(payload: dict) -> None:
    """Onarım olayını UI'ya yayınla (seslendirme LLM'in doğal yanıtına bırakılır).

    Not: burada `server.on_interaction` çağrılmaz; aksi halde aynı turda hem
    deterministik onarım repliği hem LLM cevabı seslendirilir (çift konuşma).
    """
    try:
        import jarvis_bridge

        fn = getattr(jarvis_bridge, "send_lucy_event", None)
        if callable(fn):
            fn(payload)
    except Exception:
        _swallowed()


def after_user_message(text: str, before: dict | None = None, signals=None) -> dict | None:
    """Kullanıcı mesajı mood'a işlendikten sonra onarım aşamasını değerlendir.

    Dönen sözlük: {kind: "repair", stage, text, emotion, axes}. Onarım girişimi
    yoksa veya onarılacak bir şey yoksa None.
    """
    if not (is_repair_attempt(text) if signals is None else is_repair_signal(signals)):
        return None
    after = _mood.emotion_axes()
    before = before or {}
    had_issue = (
        bool(before.get("sulking"))
        or float(before.get("anger") or 0.0) >= PEACE_ANGER
        or float(before.get("hurt") or 0.0) >= PEACE_HURT
    )
    if not had_issue and not after.get("sulking"):
        return None
    stage = stage_for(after)
    payload = {
        "kind": "repair",
        "stage": stage,
        # Statik replik yok: metni LLM'in doğal yanıtı üretir.
        "text": "",
        "emotion": _mood.avatar_emotion(),
        "axes": {k: round(float(after.get(k) or 0.0), 2) for k in
                 ("anger", "hurt", "flustered", "playful", "energy", "speech_fatigue")},
        "sulking": bool(after.get("sulking")),
    }
    if stage == "peace":
        _release_veto()
    _emit(payload)
    return payload


def _release_veto() -> None:
    """Tam barışmada Lucy vetosunu iade eder (1 kerelik hak yenilenir). Yalnız bayrak kapalı yol: açıkken (C3) "1
    kerelik hak" bir sayaçtır, ret Lucy'nin öfkeyle verdiği karardır; iade edilecek hak yoktur."""
    if _mood._canlilik():
        return
    try:
        from core import state_manager

        if not _mood.is_furious():
            state_manager.reset_veto()
    except Exception:
        _swallowed()
