"""Kullanıcının davranış kurallarını LLM'den ÖNCE deterministik uygular.

Neden: "film izliyorum yorum yapma", "sağa sola yürüme", "yan yat ve öyle kal"
gibi cümleler modelin insafına bırakıldığında arka plan zamanlayıcıları kuralı
bozuyordu. Bu modül kısa komutları regex ile tanır, `state_manager`'a yazar ve
pencereye poz komutu gönderir. LLM'e yalnızca burada karşılanmayan niyetler kalır.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import re

from core import state_manager

_FOLD = str.maketrans("çğıöşü", "cgiosu")
_PREFIX_RE = re.compile(r"^(?:hey\s+|tamam\s+)?(?:lucy|jarvis)[,\s]+", re.I)

_RE_CLEAR = re.compile(
    r"\b(devam et|serbestsin|kural[i]? kaldir|normal moda don|eski haline don|artik serbestsin)\b"
)
_RE_SCREEN_OFF = re.compile(
    r"\b(yorum(lar)?[i]? (yapma(?:yi|ni)?|kapat|durdur|birak)|ekran[i]? yorumlama|sessiz izle|"
    r"film izliyorum|video izliyorum|kod yaz[i]?yorum|cal[i]?s[i]?yorum|toplant[i]?day[i]?m)\b"
)
_RE_SCREEN_ON = re.compile(
    r"\b(yorum(lar)?[i]? (yapabilirsin|ac|baslat)|yorum yap(?!\s*ma)|konusabilirsin)\b"
)
# "Konuşsana / artık konuşabilirsin / niye konuşmuyorsun / susma" → kısıtlama kalkar.
_RE_RELEASE = re.compile(
    r"\b(konussana|konus artik|artik konus|biraz konus|konusabilirsin|konusmuyo\w*|susma|"
    r"sessiz(?:lik)? (?:bitti|yeter)|sessiz moddan cik|cenen dusmesin)\b"
)
_RE_QUIET = re.compile(
    r"\b(sessiz ol|sus|konusma|rahatsiz etme|beni rahatsiz etme|do not disturb)\b"
)
_RE_ROAM_OFF = re.compile(
    r"\b(saga sola yurume|yurume|gezinme|dolasma|kipirdama|yerinde dur|sabit kal|hareket etme)\b"
)
_RE_ROAM_ON = re.compile(
    r"\b(yuruyebilirsin|gezinebilirsin|dolasar?bilirsin|hareket edebilirsin)\b"
)
_RE_LIE = re.compile(r"\b(yan yat|yere yat|uzan|uzanip kal|yat ve kal)\b")
# "Pencereye otur" bir kural değil eylemdir (kabuk pencere kenarına oturtur) → lucy_presence'a kalsın.
_RE_WINDOW_SEAT = re.compile(r"\b(pencere\w*|ustune|kenarina)\s+(otur|cik)")
_RE_SIT = re.compile(r"\b(otur|otur ve kal|otur oyle)\b")
_RE_STAND = re.compile(r"\b(ayaga kalk|kalk|toparlan)\b")

_ACK = {
    "screen_off": "Tamam, yorum yapmıyorum. Keyfine bak.",
    "screen_on": "Tamam, yine yorum yaparım.",
    "quiet": "Tamam, susuyorum. İhtiyacın olursa buradayım.",
    "roam_off": "Peki, yerimde duruyorum.",
    "roam_on": "Tamam, biraz gezinirim.",
    "lie": "Uzandım işte. Rahatımı bozma.",
    "sit": "Oturdum.",
    "stand": "Kalktım.",
    "clear": "Tamam, serbestsin. Yine konuşurum.",
    "release": "Tamam, konuşurum o zaman.",
    "mode": "Tamam, ayarladım.",
}


def _norm(text: str) -> str:
    t = (text or "").replace("İ", "i").replace("I", "ı").casefold().translate(_FOLD)
    t = _PREFIX_RE.sub("", t)
    return re.sub(r"\s+", " ", t).strip(" .,!?…")


def _word_count(norm: str) -> int:
    return len([w for w in re.split(r"\s+", norm) if w])


def ack_for(kind: str) -> str:
    """Kısa, nötr onay cümlesi.

    Ruh hali tonu buraya sabit önek ("Hıh.", "Peki canım,") olarak EKLENMEZ:
    sabit önekler her onayda aynı kalıbı tekrar ettiriyordu. Ton, Lucy'nin
    sonraki doğal cümlelerinden (LLM) gelir.
    """
    return _ACK.get(kind, _ACK["mode"])


def _narration_stopped_reply() -> str:
    """Anlatım GERÇEKTEN durdu: Lucy bunu kendi sözüyle kabul eder (hazır replik yalnız üretilemezse)."""
    try:
        from core.live_voice import generate_live_reaction

        return generate_live_reaction(
            "Eray anlatmayı bırakmanı istedi; anlatımı durdurdun (sistem doğruladı, artık anlatmıyorsun). "
            "Çok kısa, doğal bir kabul; özür dileme, açıklama yapma.", fallback=ack_for("quiet"))
    except ImportError:
        return ack_for("quiet")


def interpret(text: str) -> dict | None:
    """Kısa komutu kural setine çevirir; kural değilse None."""
    norm = _norm(text)
    if not norm:
        return None
    # Uzun sohbet içinde geçen "yorum yapma" kural sayılmasın.
    if _word_count(norm) > 12 and not re.search(r"\b(kural|serbestsin)\b", norm):
        return None

    if _RE_RELEASE.search(norm):
        return {"kind": "release", "modes": None, "pose": None, "pose_locked": None}
    if _RE_CLEAR.search(norm):
        return {"kind": "clear", "modes": None, "pose": "standing", "pose_locked": False}
    if _RE_SCREEN_ON.search(norm):
        return {"kind": "release", "modes": None, "pose": None, "pose_locked": None}
    if _RE_SCREEN_OFF.search(norm):
        return {"kind": "screen_off", "modes": None, "pose": None, "pose_locked": None}
    if _RE_QUIET.search(norm):
        return {"kind": "quiet", "modes": None, "pose": None, "pose_locked": None}
    if _RE_ROAM_OFF.search(norm):
        return {
            "kind": "roam_off",
            "modes": {"autonomous_movement": False},
            "pose": None, "pose_locked": None,
        }
    if _RE_LIE.search(norm):
        return {
            "kind": "lie",
            "modes": {"autonomous_movement": False},
            "pose": "lying_side", "pose_locked": True,
        }
    if _RE_SIT.search(norm) and not _RE_WINDOW_SEAT.search(norm):
        return {
            "kind": "sit",
            "modes": {"autonomous_movement": False},
            "pose": "sitting", "pose_locked": True,
        }
    if _RE_STAND.search(norm):
        return {
            "kind": "stand",
            "modes": {"autonomous_movement": True},
            "pose": "standing", "pose_locked": False,
        }
    if _RE_ROAM_ON.search(norm):
        return {
            "kind": "roam_on",
            "modes": {"autonomous_movement": True},
            "pose": None, "pose_locked": None,
        }
    return None


def _sync_pose(pose: str | None, source: str = "user", reason: str = "") -> None:
    """Pozu duruş otoritesine (PostureMachine) iletir; arayüze durum yayınlar."""
    st = state_manager.get()
    try:
        from core import posture
        posture.set_locked(bool(st.get("pose_locked")))
        if pose:
            posture.request(str(pose), source, reason or "öz-denetim kuralı")
    except Exception:
        _swallowed()
    try:
        import jarvis_bridge
        jarvis_bridge.send_lucy_state(st)
    except Exception:
        _swallowed()


def apply(text: str, source: str = "user") -> dict | None:
    """Kuralı uygular; uygulandıysa {reply, kind, state} döndürür."""
    # "Her şeyi unut" (iki adımlı onay) LLM'e gitmeden burada yakalanır.
    try:
        from memory import retention
        forget_reply = retention.handle_command(text)
    except Exception:
        forget_reply = None
    if forget_reply:
        return {"reply": forget_reply, "kind": "forget", "state": state_manager.get()}
    # Anlatım açıkken "anlatma / bırak / yeter / sus" → model beklenmeden GERÇEKTEN durdurulur (canlı test 3b:
    # model aracı çağırmadan "kestim" dedi, anlatım ~40 sn'de bir sürdü).
    from core import narration
    stopped = narration.handle(text)
    if stopped is not None:
        return {"reply": _narration_stopped_reply(), "kind": "narration_stop", "state": state_manager.get()}
    parsed = interpret(text)
    if not parsed:
        return None
    kind = parsed["kind"]
    if kind in ("quiet", "screen_off") and narration.active():
        narration.stop(f"kural: {kind}")   # karar 7: "sus artık" konuşmayı VE paylaşımı (anlatımı) susturur
    pose = parsed.get("pose")
    modes = parsed.get("modes") or {}

    if kind in ("quiet", "screen_off", "release"):
        # Bayrak yok: o anki etkinliğe bağlı, zamanla çözülen rica (core.mind.initiative).
        try:
            from core.mind import initiative
            if kind == "release":
                initiative.release(f"kullanıcı: {str(text)[:40]}")
            else:
                initiative.restrain(0.9 if kind == "quiet" else 0.8, f"kullanıcı: {str(text)[:40]}")
        except Exception:
            _swallowed()
        return {"reply": ack_for(kind), "kind": kind, "state": state_manager.get()}
    if kind == "clear":
        try:
            from core.mind import initiative
            initiative.release("kural temizlendi")
        except Exception:
            _swallowed()
        st = state_manager.clear_override(reset_pose=True)
    else:
        st = state_manager.apply_rule(
            text, source,
            modes=modes or None,
            pose=pose,
            pose_locked=parsed.get("pose_locked"),
        )
        if kind in ("screen_on", "roam_on", "stand") and not st["modes"].get("override_lock"):
            st = state_manager.clear_rule()
    _sync_pose(pose, "user", f"kullanıcı kuralı: {str(text)[:60]}")
    if kind == "clear":
        try:
            from tools import video
            video.start_auto_watch()
        except Exception:
            _swallowed()
    return {"reply": ack_for(kind), "kind": kind, "state": st}


def set_behavior_mode(**kwargs) -> dict:
    """LLM'in öz-denetim aracı: mod ve/veya poz ayarlar."""
    valid = ("screen_comments", "autonomous_movement", "proactive_chat", "pet_interactions", "quiet_mode")
    modes = {k: bool(v) for k, v in kwargs.items() if k in valid and v is not None}
    pose = kwargs.get("pose")
    locked = kwargs.get("pose_locked")

    st = state_manager.get()
    if modes:
        st = state_manager.set_modes(**modes)
    if pose:
        st = state_manager.set_pose(str(pose), locked=locked)
    if not st["modes"].get("override_lock"):
        st = state_manager.clear_rule()
    else:
        st = state_manager.apply_rule("llm:self-control", "llm", modes=modes or None)
    _sync_pose(pose, "rule", "LLM öz-denetim aracı")
    return {"reply": ack_for("mode"), "kind": "mode", "state": st}
