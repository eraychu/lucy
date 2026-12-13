"""Öz-denetim — Eray'ın istediği davranış değişikliğini KESİN UYGULAYAN tek yer (ADR-043).

Kuralı ANLAMAK burada değil, Anlama çekirdeğinde (`core/understanding`): eski kelime kalıpları "Bu kod yazıyorum"u ve
"yorum yapma demedim"i kural sayıyor, hazır cümleyle cevaplıyordu (canlı test 2026-11-19). Kuralı UYGULAMAK burada
kesin kalır (eski gerekçe: kural modele bırakılınca arka plan zamanlayıcıları bozuyordu): `apply_change(değişiklik,
söz)` → state_manager / rapport (Eray'ın ricası; ADR-044) / narration / duruş otoritesi. Cevabı Lucy kendisi üretir;
burada cümle yok. "Sus", "konuşabilirsin", "daha çok yorum yap", "bana bu kadar küsme" gibi istekler huy ayarı değil,
Lucy'nin kabul ettiği RİCALARDIR (`core/mind/rapport`): ne zamana kadar geçerli olduğu anlamadan gelir.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

from core import state_manager


def _sync_pose(pose: str | None, source: str = "user", reason: str = ""):
    """Pozu duruş otoritesine (PostureMachine) iletir; arayüze durum yayınlar. Dönüş: duruş kararı (kabuk kuyruğa aldıysa
    None: karar orada verilir, burada doğrulanmadı)."""
    st = state_manager.get()
    decision = None
    try:
        from core import posture
        posture.set_locked(bool(st.get("pose_locked")))
        if pose:
            decision = posture.request(str(pose), source, reason or "öz-denetim kuralı")
    except (ImportError, AttributeError, RuntimeError, ValueError, TypeError):
        _swallowed()
    try:
        import jarvis_bridge
        jarvis_bridge.send_lucy_state(st)
    except (ImportError, AttributeError, OSError, RuntimeError, ValueError, TypeError):
        _swallowed()
    return decision


# What he asked of her body: the IMMEDIATE act only (the pose she goes to; None = nothing to do with the body now).
# No mode flag, no pose lock, no rule (2026-12-12): his words stay a hold she sees and decides on (`rapport.Tutma`), and
# the pose is requested as her own ("self") so she can leave it by herself later. `_HOLD_BODY`: the kinds that stay true
# until she judges otherwise (stand up / roam are acts and invitations, not standing states).
_BODY = {"yerinde_dur": None, "gezinebilirsin": None, "otur": "sitting", "uzan": "lying_side", "kalk": "standing"}
_HOLD_BODY = ("yerinde_dur", "otur", "uzan")
_POSE_DID = {"sitting": "yere oturdun", "lying_side": "yan yattın", "standing": "ayağa kalktın"}
_POSE_TRY = {"sitting": "oturmak", "lying_side": "yan yatmak", "standing": "kalkmak"}


# Kinds whose ACT is her own hand since 2026-12-12 (a posture tag in her reply, `core/mind/gesture.own_posture`): the
# understanding records the request and the hold, it does not move her body (`beden.anlama_oynatir` brings the old
# code actuation back for one release). `yerinde_dur` is a hold only (no act ever), `gezinebilirsin` an invitation.
_HER_HAND = ("otur", "uzan", "kalk")


def _code_moves() -> bool:
    """The rollback switch: the understanding moves her body in code (the pre-2026-12-12 behaviour)."""
    try:
        from core import config

        return bool(config.get("beden.anlama_oynatir"))
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
        return False


def _record_body_request(change, tur: str, utterance: str, why: str) -> dict:
    """His request to sit / lie / stand as a FACT: the hold with his words (otur / uzan; standing is an act, not a state)
    and nothing else. What she did about it is hers: her own tag in the same exchange (`gesture.note_posture_act`)
    fills the hold's `eylem`, in whichever order the understanding and her reply land; until then (and if she never
    acts) the hold says truthfully that she did nothing at that moment. `ok: False` = the code did not apply it:
    `interruption.apply_changes` never reports it as "uygulandı" (no "sistem doğruladı" for a body that did not move)."""
    from core.mind import gesture, rapport

    _sync_pose(None, "user", why)   # only the state mirror; no posture request
    hold = _note_hold(change, utterance, rapport.NOT_YET, "") if tur in _HOLD_BODY else None
    act = gesture.attach_hold(hold.id, _BODY.get(tur) or "") if hold is not None else gesture.posture_act()
    if tur == "kalk":
        _note_stood(None)   # her stand-up fact is the first act of THIS exchange, settled once (`initiative._stand_did`)
    out = {"kind": tur, "state": state_manager.get(), "ok": False, "uygulanmadi": "beden isteği kendi elinde (etiket)"}
    if hold is not None:
        out["tutma"] = hold.id
    if act:
        out["eylem"] = act.get("did", "")
    return out


def _did_words(pose: str | None, decision) -> str:
    """What she really did, from the posture authority's answer (a command is not proof of success)."""
    if not pose:
        return ""
    if decision is None:
        return f"{_POSE_TRY.get(pose, pose)} için bedene ilettin"   # the shell queue decides; not verified here
    if getattr(decision, "accepted", False):
        return _POSE_DID.get(pose, pose) if getattr(decision, "changed", False) else "zaten öyleydin"
    return f"{_POSE_TRY.get(pose, pose)} istedin, beden kabul etmedi ({getattr(decision, 'reason', '')})"


def apply_change(change, utterance: str = "", source: str = "user") -> dict | None:
    """Anlaşılmış bir davranış değişikliğini uygular. Bilinmeyen tür → None (uydurma uygulama yok)."""
    tur = str(getattr(change, "tur", "") or "")
    why = f"Eray: {str(utterance)[:60]}"
    if tur == "vazgec":   # A3c: açık/bekleyen işten vazgeçme (eskiden commitments kelime kalıbı)
        from core.mind import commitments

        # Tur 5 (ADR-043): hangi iş — anlamanın açık işler listesinden seçtiği kimlik. Kimlik varsa YALNIZ o iş
        # kapanır (iş çoktan kapandıysa başka iş yerine kapatılmaz); kimlik yoksa en son açık iş (eskisi gibi).
        # Tur 6 N2: model kimlik yazdı ama doğrulanamadıysa hiçbir iş kapanmaz (en son işe düşmez).
        if getattr(change, "is_id_gecersiz", False):
            return {"kind": "vazgec", "closed": "", "is_id": ""}
        is_id = str(getattr(change, "is_id", "") or "")
        item = commitments.cancel(is_id) if is_id else commitments.cancel_latest()
        return {"kind": "vazgec", "closed": (item or {}).get("goal", ""), "is_id": (item or {}).get("id", "")}
    if tur in _JOB_CONTROL and (tur == "oncele" or getattr(change, "is_id", None)
                                or getattr(change, "is_id_gecersiz", False)):
        return _control_job(change, tur)
    # beklet/devam_et without a job id: Lucy's current speech/turn — the voice loop applies it (decide_interruption).
    if tur in ("sessizlik", "konusabilirsin", "anlatim_kapat"):
        from core import narration
        from core.mind import rapport

        if tur in ("sessizlik", "anlatim_kapat") and narration.active():
            narration.stop(why)   # karar 7: "sus" konuşmayı VE paylaşmayı (anlatımı) susturur
        if tur == "sessizlik":
            # Bir susma ricası Lucy için anlamlıdır: güç anlamadan, en azından belirgin (eski davranış korunur).
            level = max(0.6, float(getattr(change, "siddet", 0.0) or 0.0) or 0.9)
            target = "yorum" if str(getattr(change, "kapsam", "") or "") == "ekran_yorumu" else "konusma"
            r = rapport.accept(target, "azalt", _rica_metni(change, utterance, "sessiz kalmamı istedi"), siddet=level,
                               gecerlilik=str(getattr(change, "gecerlilik", "") or "belirsiz"),
                               ayrinti=str(getattr(change, "ayrinti", "") or ""),
                               soz=_his_words(change, utterance), yerine=getattr(change, "yerine", None), kanal=_channel(utterance))
            return {"kind": tur, "rica": r.metin, "gecerlilik": r.gecerlilik}
        if tur == "konusabilirsin":
            rapport.release(neden=why)
        return {"kind": tur, "state": state_manager.get()}
    if tur == "rica":   # ADR-044: "daha çok yorum yap", "bana bu kadar küsme", "eskisi gibi ol"
        from core.mind import rapport

        davranis, yon = str(getattr(change, "davranis", "") or ""), str(getattr(change, "yon", "") or "")
        yerine = getattr(change, "yerine", None)
        if yon == "eski_haline" and (yerine or davranis == "uslup"):
            # The understanding layer named exactly which standing requests he lifts: only those end (a lift of "long
            # answers" must not end "don't shout" just because both are about how she answers). A how-she-answers
            # lift that names nothing valid (field missing / empty / made-up ids) ends nothing: no sweep by behaviour
            # name, and it is not reported as done.
            n = rapport.end_ids(yerine, neden=why) if yerine else 0
            if not n:
                return {"ok": False, "kind": tur, "kaldirilan": 0}
            return {"kind": tur, "eski_haline": davranis or "genel", "kaldirilan": n}
        if yon == "eski_haline":
            if davranis in ("", "genel"):
                rapport.reset(neden=why)
            else:
                rapport.revert(davranis, neden=why)   # requests + impressions, book wiped first (FENCE)
            return {"kind": tur, "eski_haline": davranis or "genel"}
        r = rapport.accept(davranis, yon, _rica_metni(change, utterance, ""),
                           siddet=float(getattr(change, "siddet", 0.0) or 0.0) or 0.7,
                           gecerlilik=str(getattr(change, "gecerlilik", "") or "belirsiz"),
                           ayrinti=str(getattr(change, "ayrinti", "") or ""),
                           soz=_his_words(change, utterance), yerine=yerine, kanal=_channel(utterance))
        return {"kind": tur, "rica": r.metin, "gecerlilik": r.gecerlilik}
    if tur == "kurallari_kaldir":
        try:
            from core.mind import rapport
            rapport.release(neden="kurallar kaldırıldı")
            rapport.end_holds("Eray kuralları kaldırdı")   # his explicit lift ends what he asked; her own choices stay
        except (ImportError, OSError, ValueError, TypeError):
            _swallowed()
        st = state_manager.clear_override(reset_pose=True)
        _sync_pose("standing", "user", why)   # duruş otoritesi de bilsin (eski davranış korunur)
        return {"kind": tur, "state": st}
    if tur in _BODY and not _code_moves() and tur in _HER_HAND:
        return _record_body_request(change, tur, utterance, why)
    if tur in _BODY:
        pose = _BODY[tur]
        # The bodily act he asked for, as her own request ("self": she can leave the seat by herself later); nothing else
        # is written — no mode flag, no pose lock, no rule. His words become a hold she sees and decides on.
        # (Rollback path only: `beden.anlama_oynatir` on. By default sitting / lying / standing is her own hand, a tag
        # in her reply: `_record_body_request`.)
        davet = _invite_roam(why) if tur == "gezinebilirsin" else None
        decision = _sync_pose(pose, "self", why)
        if tur == "kalk":
            _note_stood(_did_words(pose, decision))   # the turn that stands her up names what she still holds
        # The structured twin of what she did (`rapport.Tutma.eylem`): the posture only when she really entered it or the
        # shell took the request (a refusal by the body is not an act she can later be said to have left).
        entered = pose if pose and (decision is None or getattr(decision, "accepted", False)) else ""
        hold = _note_hold(change, utterance, _did_words(pose, decision), entered) if tur in _HOLD_BODY else None
        out = {"kind": tur, "state": state_manager.get()}
        if hold is not None:
            out["tutma"] = hold.id
        if davet:
            out["davet"] = davet   # {bekliyor, sonuc ("gitti" | "kalmadi"), neden}: söz bu sonuçla uyuşmalı (§2.16)
        return out
    return None


def _channel(utterance: str) -> str:
    """The door his words came in by ("ses" | "qt" | "http"): `perception/remote_input.channel_of`. Unreadable = "http"
    (never upgraded to his own channel)."""
    try:
        from perception import remote_input

        return str(remote_input.channel_of(utterance))
    except (ImportError, AttributeError, OSError, TypeError, ValueError):
        _swallowed()
        return "http"


def _note_stood(did: str) -> None:
    try:
        from core.mind import initiative

        initiative.note_stand_request(did)
    except (ImportError, AttributeError, TypeError, ValueError, OSError, RuntimeError):
        _swallowed()


def _note_hold(change, utterance: str, did: str, pose: str = ""):
    """His body request as a hold (`rapport.note_body_request`): his words, the door, what she did. Only called with a
    change from `Anlam.changes()` (addressed to her, confident); None when the store could not take it."""
    try:
        from core.mind import rapport

        return rapport.note_body_request(_his_words(change, utterance), kanal=_channel(utterance), yaptigin=did,
                                         pose=pose)
    except (ImportError, OSError, ValueError, TypeError, RuntimeError):
        _swallowed()
        return None


# v11 (step 5 U): understood control of a named open job. Execution is the frozen task-engine contract
# `hooks.kontrol(is_id, eylem)` (core/task_engine/contracts.py §2); vazgec stays on the ledger (commitments.cancel).
_JOB_CONTROL = ("beklet", "devam_et", "oncele")


def _control_job(change, tur: str) -> dict:
    """beklet/devam_et/oncele on the job `change.is_id` via `hooks.kontrol`. Result {"kind", "is_id", "ok", "sonuc"}:
    `ok` only when the hook says it was done (tool-result reading: "YAPILMADI"/"BULUNAMADI" = not done) — an
    unverifiable id controls nothing and the hook is not called."""
    if getattr(change, "is_id_gecersiz", False):
        return {"kind": tur, "is_id": "", "ok": False, "sonuc": "BULUNAMADI: iş kimliği doğrulanamadı"}
    is_id = str(getattr(change, "is_id", "") or "")
    try:
        from core.task_engine import hooks

        sonuc = str(hooks.kontrol(is_id, tur))
    except (ImportError, AttributeError, OSError, RuntimeError, ValueError, TypeError) as exc:
        _swallowed()
        sonuc = f"YAPILMADI — görev denetimi çalışmadı ({type(exc).__name__})"
    return {"kind": tur, "is_id": is_id, "ok": _done(sonuc), "sonuc": sonuc[:240]}


def _done(sonuc: str) -> bool:
    """Did the hook do it? The contract's reading is core.tool_result (format of Lucy's own tool text, not Eray's)."""
    try:
        from core import tool_result

        return bool(tool_result.is_ok(sonuc, "gorev_kontrol"))
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return False


def _invite_roam(why: str) -> dict | None:
    """Eray invited / allowed her to roam: the body urge is fed and the invitation is recorded for the reply that
    answers him (`initiative.invite_move`); the reply walks with its own `[yuru:]` tag if she goes — word = deed
    (Eray 2026-11-22, §2.16). Returns the invitation record (None if unreadable)."""
    try:
        from core.mind import urges

        urges.feed("hareket", float(urges.params()["besleme"]["hareket_davet"]), f"gezinme daveti ({why})")
    except (ImportError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
    try:
        from core.mind import initiative

        return initiative.invite_move(why)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
        _swallowed()
        return None


def _his_words(change, utterance: str) -> str:
    """His own words of a request: the understanding layer's quote when it really is in the utterance (provenance
    check, not meaning), else the utterance itself (cut). Never the model's paraphrase."""
    from core.understanding.schema import _fold, _quote

    soz = " ".join(str(utterance or "").split())
    q = _quote(getattr(change, "alinti", ""), 200)
    if q and f" {_fold(q)} " in f" {_fold(soz)} ":
        return q
    return _quote(soz, 200)


def _rica_metni(change, utterance: str, varsayilan: str) -> str:
    """Ricanın düz cümlesi: anlamanın ayrıntısı ya da Eray'ın sözü (Lucy'nin hatırlayacağı biçim)."""
    ayrinti = " ".join(str(getattr(change, "ayrinti", "") or "").split())
    if ayrinti:
        return f"Eray: {ayrinti}"
    soz = " ".join(str(utterance or "").split())
    return f"Eray «{soz[:120]}» dedi" if soz else f"Eray {varsayilan}".strip()


_POSE_ACTION = {"standing": "stand", "sitting": "sit", "lying_side": "lie_down"}   # pose -> avatar action id
_NOT_TOOL_POSES = frozenset({"sleeping", "sulking"})   # states, not conversation options (no way back by herself)


def _pose_not_offered(pose: str) -> str:
    """Why the conversation tool may not set this pose ("" = fine): not a tool pose, or its move is switched off in
    `config/body_off.json` (the one switch-off list: whatever is off is never offered)."""
    pose = pose.strip().lower()
    if pose in _NOT_TOOL_POSES or pose not in _POSE_ACTION:
        return f"{pose} bu araçla ayarlanamaz"
    try:
        from core.mind import gesture_catalog

        why = gesture_catalog.off_reason(_POSE_ACTION[pose])
    except (ImportError, AttributeError, OSError, ValueError):
        _swallowed()
        return ""
    return f"{pose} kapalı: {why}" if why else ""


def set_behavior_mode(**kwargs) -> dict:
    """LLM'in öz-denetim aracı: mod ve/veya poz ayarlar (cevap cümlesini model kendisi söyler)."""
    valid = ("screen_comments", "autonomous_movement", "proactive_chat", "pet_interactions", "quiet_mode")
    modes = {k: bool(v) for k, v in kwargs.items() if k in valid and v is not None}
    pose = kwargs.get("pose")
    locked = kwargs.get("pose_locked")
    if pose:
        refused = _pose_not_offered(str(pose))
        if refused:   # sleeping/sulking are not conversation options; a move switched off in body_off.json is never hers
            return {"kind": "mode", "state": state_manager.get(), "refused": refused}

    st = state_manager.get()
    if modes:
        st = state_manager.set_modes(**modes)
    if pose:
        st = state_manager.set_pose(str(pose), locked=locked)
    if not st["modes"].get("override_lock"):
        st = state_manager.clear_rule()
    else:
        st = state_manager.apply_rule("llm:self-control", "llm", modes=modes or None)
    # A pose she chose in conversation is HER pose (source self): she can leave it by herself like any pose of her own,
    # unless Eray locked it. "rule" is Eray's rule and sticks (a latched pose: 73 min in one pose, 2026-11-29).
    _sync_pose(pose, "self", "LLM öz-denetim aracı")
    return {"kind": "mode", "state": st}
