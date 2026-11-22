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


# tür → (modlar, poz, poz kilidi). Yeni yetenek = `core/understanding/schema.DURUM_TURLERI`'ne ad + buraya satır.
_BODY = {
    "yerinde_dur": ({"autonomous_movement": False}, None, None),
    "gezinebilirsin": ({"autonomous_movement": True}, None, None),
    "otur": ({"autonomous_movement": False}, "sitting", True),
    "uzan": ({"autonomous_movement": False}, "lying_side", True),
    "kalk": ({"autonomous_movement": True}, "standing", False),
}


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

        if tur in ("sessizlik", "anlatim_kapat"):
            _deneyimi_kes()
        if tur in ("sessizlik", "anlatim_kapat") and narration.active():
            narration.stop(why)   # karar 7: "sus" konuşmayı VE paylaşmayı (anlatımı) susturur
        if tur == "sessizlik":
            # Bir susma ricası Lucy için anlamlıdır: güç anlamadan, en azından belirgin (eski davranış korunur).
            level = max(0.6, float(getattr(change, "siddet", 0.0) or 0.0) or 0.9)
            target = "yorum" if str(getattr(change, "kapsam", "") or "") == "ekran_yorumu" else "konusma"
            r = rapport.accept(target, "azalt", _rica_metni(change, utterance, "sessiz kalmamı istedi"), siddet=level,
                               gecerlilik=str(getattr(change, "gecerlilik", "") or "belirsiz"),
                               ayrinti=str(getattr(change, "ayrinti", "") or ""))
            return {"kind": tur, "rica": r.metin, "gecerlilik": r.gecerlilik}
        if tur == "konusabilirsin":
            rapport.release(neden=why)
        return {"kind": tur, "state": state_manager.get()}
    if tur == "rica":   # ADR-044: "daha çok yorum yap", "bana bu kadar küsme", "eskisi gibi ol"
        from core.mind import rapport

        davranis, yon = str(getattr(change, "davranis", "") or ""), str(getattr(change, "yon", "") or "")
        if yon == "eski_haline":
            if davranis in ("", "genel"):
                rapport.reset(neden=why)
            else:
                rapport.revert(davranis, neden=why)   # requests + impressions, book wiped first (FENCE)
            return {"kind": tur, "eski_haline": davranis or "genel"}
        r = rapport.accept(davranis, yon, _rica_metni(change, utterance, ""),
                           siddet=float(getattr(change, "siddet", 0.0) or 0.0) or 0.7,
                           gecerlilik=str(getattr(change, "gecerlilik", "") or "belirsiz"),
                           ayrinti=str(getattr(change, "ayrinti", "") or ""))
        return {"kind": tur, "rica": r.metin, "gecerlilik": r.gecerlilik}
    if tur == "kurallari_kaldir":
        try:
            from core.mind import rapport
            rapport.release(neden="kurallar kaldırıldı")
        except Exception:
            _swallowed()
        st = state_manager.clear_override(reset_pose=True)
        _sync_pose("standing", "user", why)   # duruş otoritesi de bilsin (eski davranış korunur)
        try:
            from tools import video
            video.start_auto_watch()
        except Exception:
            _swallowed()
        return {"kind": tur, "state": st}
    if tur in _BODY:
        modes, pose, locked = _BODY[tur]
        st = state_manager.apply_rule(utterance or tur, source, modes=modes, pose=pose, pose_locked=locked)
        if tur in ("gezinebilirsin", "kalk") and not st["modes"].get("override_lock"):
            st = state_manager.clear_rule()
        davet = _invite_roam(why) if tur == "gezinebilirsin" else None
        _sync_pose(pose, "user", why)
        out = {"kind": tur, "state": st}
        if davet:
            out["davet"] = davet   # {bekliyor, sonuc ("gitti" | "kalmadi"), neden}: söz bu sonuçla uyuşmalı (§2.16)
        return out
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


def _deneyimi_kes() -> None:
    """Y1 (ADR-058 Task 6): Eray susturdu / anlatımı kapattı → Lucy'nin açık söz deneyimi "kesildi" olarak kapanır
    (keyif eksi). Sözün metni gitmez: susturma kararı Anlama'da verildi. Hakem yüklenmemişse açık deneyim de yoktur."""
    import sys

    arbiter = sys.modules.get("core.mind.arbiter")
    if arbiter is None:
        return
    try:
        arbiter.note_silenced()
    except (AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()


def _invite_roam(why: str) -> dict | None:
    """Eray gezinmeye davet etti / izin verdi: hareket dürtüsü beslenir ve davet HEMEN tartılır
    (`initiative.invite_move`): gidecekse şimdi yürür, gitmeyecekse sonucu bilinç bloğuna yazılır — "bir tur atayım"
    deyip 47 sn sonra yürümek ya da hiç yürümemek yok (Eray 2026-11-22, §2.16). Gitmek yine isteğe bağlıdır (iç
    dünyanın tartısı). Dönüş: davetin sonucu (okunamazsa None)."""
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


def _rica_metni(change, utterance: str, varsayilan: str) -> str:
    """Ricanın düz cümlesi: anlamanın ayrıntısı ya da Eray'ın sözü (Lucy'nin hatırlayacağı biçim)."""
    ayrinti = " ".join(str(getattr(change, "ayrinti", "") or "").split())
    if ayrinti:
        return f"Eray: {ayrinti}"
    soz = " ".join(str(utterance or "").split())
    return f"Eray «{soz[:120]}» dedi" if soz else f"Eray {varsayilan}".strip()


def set_behavior_mode(**kwargs) -> dict:
    """LLM'in öz-denetim aracı: mod ve/veya poz ayarlar (cevap cümlesini model kendisi söyler)."""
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
    return {"kind": "mode", "state": st}
