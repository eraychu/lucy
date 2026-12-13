"""Lucy davranış/izin/poz durumunun TEK merkezi (kalıcı JSON).

Neden: proaktif yorum, otonom yürüme, video izleme ve pozlar farklı
zamanlayıcılardan tetikleniyordu; kullanıcı "yorum yapma / yürüme / yan yat"
dediğinde hiçbiri bunu bilmiyordu. Bu modül tüm bu kararların tek kaynağıdır.

Dosya: data/lucy_state.json (atomik yazım). Testler STATE_PATH'i geçici
dosyaya çevirip reset() çağırır.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import copy
import json
import os
import threading
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
from core.data_paths import data_file  # noqa: E402
# JARVIS_LUCY_STATE_FILE: testler gerçek kullanıcı modlarından (sessiz mod vb.) yalıtılsın.
STATE_PATH = data_file("JARVIS_LUCY_STATE_FILE", "lucy_state.json")

VALID_POSES = {
    "standing", "walking", "sitting", "ledge_sitting", "lying_side", "sleeping", "sulking",
    "grabbed", "falling", "landing",
}

DEFAULT_MODES = {
    "screen_comments": True,
    "autonomous_movement": True,
    "proactive_chat": True,
    "pet_interactions": True,
    "quiet_mode": False,
    "override_lock": False,
}

DEFAULTS = {
    "schema": 3,  # core.state_schema.CURRENT["lucy_state"]
    "rev": 1,
    "updated_at": None,
    "pose": "standing",
    "pose_locked": False,
    "modes": dict(DEFAULT_MODES),
    "rule": {"text": "", "source": "", "created_at": None, "expires_at": None},
    "quiet_hours": {"enabled": False, "start": "23:30", "end": "08:00"},
    "veto": {"used": False, "used_at": None, "reason": "", "anger_at": 0.0},
    # Kullanıcının "sus/yorum yapma" ricası: bayrak değil, etkinliğe bağlı yumuşak kısıtlama
    # (karar core.mind.initiative'de). {level, activity, at, reason}
    "restraint": {},
}

_ACTION_MODES = {
    "watch": "screen_comments",
    "screen_comment": "screen_comments",
    "screen_comments": "screen_comments",
    "roam": "autonomous_movement",
    "movement": "autonomous_movement",
    "autonomous_movement": "autonomous_movement",
    "proactive": "proactive_chat",
    "proactive_chat": "proactive_chat",
    "pet": "pet_interactions",
    "interaction": "pet_interactions",
}

_PROACTIVE = {"screen_comments", "autonomous_movement", "proactive_chat"}

_LOCK = threading.RLock()
_STATE = None
_STATE_PATH = None
_SUBSCRIBERS: list = []


def _now() -> float:
    return round(time.time(), 3)


def _schema_version() -> int:
    from core.state_schema import CURRENT

    return CURRENT["lucy_state"]


def _merge_defaults(raw: dict) -> dict:
    data = copy.deepcopy(DEFAULTS)
    data.update({k: v for k, v in (raw or {}).items() if k in DEFAULTS})
    modes = dict(DEFAULT_MODES)
    if isinstance(raw.get("modes"), dict):
        modes.update({k: bool(v) for k, v in raw["modes"].items() if k in DEFAULT_MODES})
    data["modes"] = modes
    qh = dict(DEFAULTS["quiet_hours"])
    if isinstance(raw.get("quiet_hours"), dict):
        qh.update({k: raw["quiet_hours"].get(k, v) for k, v in qh.items()})
    data["quiet_hours"] = qh
    veto = dict(DEFAULTS["veto"])
    if isinstance(raw.get("veto"), dict):
        veto.update(raw["veto"])
    data["veto"] = veto
    rule = dict(DEFAULTS["rule"])
    if isinstance(raw.get("rule"), dict):
        rule.update(raw["rule"])
    data["rule"] = rule
    data["restraint"] = dict(raw.get("restraint") or {}) if isinstance(raw.get("restraint"), dict) else {}
    if data.get("pose") not in VALID_POSES:
        data["pose"] = "standing"
    data.pop("version", None)
    data["schema"] = _schema_version()
    try:
        data["rev"] = max(1, int(data.get("rev") or 1))
    except (TypeError, ValueError):
        data["rev"] = 1
    return data


def _load() -> dict:
    global _STATE, _STATE_PATH
    with _LOCK:
        if _STATE is not None and _STATE_PATH == str(STATE_PATH):
            return _STATE
        from core import state_schema
        raw = state_schema.read_json(STATE_PATH, "lucy_state", encoding="utf-8-sig")
        data = _merge_defaults(raw)
        _STATE, _STATE_PATH = data, str(STATE_PATH)
        _convert_legacy(data)
        return data


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "kural", msg, echo_console=False)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


def _backup_state() -> str:
    """A copy of the state file next to it, verified (same size, parses as JSON). Its name, or "" when it could not be
    made — then nothing is converted (the file is never rewritten without a good copy)."""
    src = Path(STATE_PATH)
    try:
        raw = src.read_bytes()
        bak = src.with_name(f"{src.name}.{time.strftime('%Y%m%d-%H%M%S')}.bak")
        bak.write_bytes(raw)
        if bak.stat().st_size != len(raw):
            return ""
        json.loads(bak.read_text(encoding="utf-8-sig"))
        return bak.name
    except (OSError, ValueError):
        _swallowed()
        return ""


def _release_posture_lock() -> None:
    """The pose lock a stored rule had set is gone: the posture authority must know (the state file alone is not enough)."""
    try:
        from core import posture

        posture.set_locked(False)
    except (ImportError, AttributeError, RuntimeError, ValueError):
        _swallowed()


def _convert_legacy(data: dict) -> bool:
    """A rule stored before holds (Eray's words turned by code into a movement flag + pose lock, e.g. «yere otur, biraz
    öyle kal», source user, no end) is no longer a rule: the flags and the lock THAT rule set are reset, the words become
    an open hold with their original date (core/mind/rapport) that she sees as his old request and decides on herself.
    The state file is copied and the copy verified BEFORE anything is saved; no copy / no hold = nothing changes.
    Flags she set herself (`set_behavior_mode`, source llm) and his UI settings are never touched. Caller holds `_LOCK`."""
    rule = data.get("rule") or {}
    text = " ".join(str(rule.get("text") or "").split())
    if not text or str(rule.get("source") or "") != "user":
        return False
    keys = [k for k in (rule.get("keys") or []) if k in DEFAULT_MODES and k != "override_lock"] \
        if isinstance(rule.get("keys"), list) and rule.get("keys") else ["autonomous_movement"]   # old records: all `_BODY` could set
    undone = [k for k in keys if not data["modes"].get(k, True)]
    locked = bool(data.get("pose_locked"))
    bak = _backup_state()
    if not bak:
        _log("eski kural dönüştürülemedi: durum dosyasının doğrulanmış yedeği alınamadı")
        return False
    did = []
    if "autonomous_movement" in undone:
        did.append("gezinmen kapalıydı")
    if locked:
        did.append("duruşun kilitliydi")
    try:
        from core.mind import rapport

        hold = rapport.note_legacy_rule(text, float(rule.get("created_at") or 0.0) or time.time(),
                                        "eski kayıt: kural olarak saklanmıştı" + (f"; {', '.join(did)} (şimdi açıldı)" if did else ""))
    except (ImportError, OSError, ValueError, TypeError, RuntimeError):
        _swallowed()
        hold = None
    if hold is None:
        _log("eski kural dönüştürülemedi: istek tutma kaydına yazılamadı")
        return False
    for key in undone:
        data["modes"][key] = DEFAULT_MODES[key]
    if locked:
        data["pose_locked"] = False
    data["rule"] = copy.deepcopy(DEFAULTS["rule"])
    _refresh_lock(data)
    _save(data, notify=False)
    _log(f"eski kural tutma kaydına çevrildi ({hold.id}; açılan: {', '.join(undone + (['poz kilidi'] if locked else [])) or '-'}); yedek: {bak}")
    if locked:
        _release_posture_lock()
    return True


def _notify(snapshot: dict) -> None:
    for fn in list(_SUBSCRIBERS):
        try:
            fn(copy.deepcopy(snapshot))
        except Exception:  # noqa: BLE001 — a subscriber's failure never breaks the state write
            _swallowed()


_TRACED_POSE: str | None = None


def _trace_pose(data: dict) -> None:
    """Faz 0 poz izi: kaydedilen poz önceki kayıttan farklıysa çağıranla birlikte logla."""
    global _TRACED_POSE
    new = data.get("pose")
    if new == _TRACED_POSE:
        return
    old, _TRACED_POSE = _TRACED_POSE, new
    try:
        import sys

        from core import pose_trace

        caller = sys._getframe(2).f_code.co_name
        pose_trace.trace("state_manager", old, new, caller)
    except (ImportError, AttributeError, ValueError, OSError, TypeError):
        _swallowed()


def _save(data: dict, notify: bool = True) -> dict:
    global _STATE, _STATE_PATH
    _trace_pose(data)
    try:
        path = Path(STATE_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        data["schema"] = _schema_version()
        data["rev"] = max(1, int(data.get("rev") or 1) + 1)
        data["updated_at"] = _now()
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
        _STATE, _STATE_PATH = data, str(path)
        if notify:
            _notify(data)
        return data
    except (OSError, TypeError, ValueError, OverflowError):
        _STATE, _STATE_PATH = data, str(STATE_PATH)
        return data


def get() -> dict:
    """Durumun kopyası (dışarıdan mutasyona karşı)."""
    with _LOCK:
        return copy.deepcopy(_load())


def snapshot() -> dict:
    return get()


def subscribe(fn):
    """Durum her değiştiğinde fn(snapshot) çağrılır. Aboneliği bırakmak için dönen fonksiyonu çağır."""
    with _LOCK:
        _SUBSCRIBERS.append(fn)

    def _unsubscribe():
        with _LOCK:
            try:
                _SUBSCRIBERS.remove(fn)
            except ValueError:
                pass

    return _unsubscribe


def _clamp_time(value: str, default: str) -> str:
    text = str(value or "").strip()
    try:
        hh, mm = text.split(":", 1)
        h, m = int(hh), int(mm)
        if 0 <= h <= 23 and 0 <= m <= 59:
            return f"{h:02d}:{m:02d}"
    except ValueError:
        _swallowed()
    return default


def _refresh_lock(data: dict) -> None:
    """override_lock'u modlardan türet: herhangi bir proaktif mod kapalıysa kilit var."""
    modes = data.get("modes") or {}
    restricted = any(not modes.get(k, True) for k in
                     ("screen_comments", "autonomous_movement", "proactive_chat", "pet_interactions"))
    modes["override_lock"] = bool(restricted or modes.get("quiet_mode"))


def set_pose(pose: str, locked: bool | None = None) -> dict:
    with _LOCK:
        data = _load()
        clean = str(pose or "standing").strip().lower()
        if clean not in VALID_POSES:
            clean = "standing"
        data["pose"] = clean
        if locked is not None:
            data["pose_locked"] = bool(locked)
        _refresh_lock(data)
        return _save(data)


def set_restraint(restraint: dict | None) -> dict:
    """İnisiyatif motorunun yumuşak kısıtlamasını kalıcı yaz ({} = yok)."""
    with _LOCK:
        data = _load()
        data["restraint"] = dict(restraint or {})
        return _save(data, notify=False)


def set_modes(**modes) -> dict:
    with _LOCK:
        data = _load()
        for key, value in (modes or {}).items():
            if key in DEFAULT_MODES:
                data["modes"][key] = bool(value)
        if data["modes"].get("quiet_mode"):
            data["modes"]["screen_comments"] = False
            data["modes"]["proactive_chat"] = False
        _refresh_lock(data)
        return _save(data)


def set_quiet_hours(enabled: bool | None = None, start: str | None = None, end: str | None = None) -> dict:
    with _LOCK:
        data = _load()
        qh = data["quiet_hours"]
        if enabled is not None:
            qh["enabled"] = bool(enabled)
        if start is not None:
            qh["start"] = _clamp_time(start, qh.get("start") or "23:30")
        if end is not None:
            qh["end"] = _clamp_time(end, qh.get("end") or "08:00")
        return _save(data)


def apply_rule(
    text: str,
    source: str = "user",
    *,
    modes: dict | None = None,
    pose: str | None = None,
    pose_locked: bool | None = None,
    expires_at: float | None = None,
    scope: str | None = None,   # kept so old callers still bind; nothing reads it (his words no longer make rules)
) -> dict:
    """Modları/pozu yazar, kural metnini saklar. Eray'ın sözü artık buradan geçmez (o bir tutma: `core/mind/rapport`);
    yalnız Lucy'nin kendi aracı (`set_behavior_mode`, source "llm") ve eski çağıranlar kullanır."""
    with _LOCK:
        data = _load()
        for key, value in (modes or {}).items():
            if key in DEFAULT_MODES:
                data["modes"][key] = bool(value)
        if any(k in (modes or {}) for k in DEFAULT_MODES):
            data["rule"] = {
                "text": str(text or "")[:240],
                "source": str(source or "user")[:32],
                "created_at": _now(),
                "expires_at": float(expires_at) if expires_at else None,
            }
        if pose is not None:
            clean = str(pose).strip().lower()
            if clean in VALID_POSES:
                data["pose"] = clean
        if pose_locked is not None:
            data["pose_locked"] = bool(pose_locked)
        if data["modes"].get("quiet_mode"):
            data["modes"]["screen_comments"] = False
            data["modes"]["proactive_chat"] = False
        _refresh_lock(data)
        return _save(data)


def clear_rule(keep_modes: bool = True) -> dict:
    """Kural metnini temizle; modlar korunur ve kilit yeniden hesaplanır."""
    with _LOCK:
        data = _load()
        data["rule"] = {"text": "", "source": "", "created_at": None, "expires_at": None}
        if not keep_modes:
            data["modes"] = dict(DEFAULT_MODES)
        _refresh_lock(data)
        return _save(data)


def clear_override(reset_pose: bool = True) -> dict:
    with _LOCK:
        data = _load()
        data["modes"] = dict(DEFAULT_MODES)
        data["rule"] = {"text": "", "source": "", "created_at": None, "expires_at": None}
        if reset_pose:
            data["pose"] = "standing"
            data["pose_locked"] = False
        return _save(data)


# Thin stubs for callers that still ask about "his rule" (worker B removes the callers): his words are no longer a rule
# that refuses her; they are holds she sees and decides on (`core/mind/rapport.holds`).
def rule_info() -> dict | None:
    return None


def rule_words() -> str:
    return ""


def lift_for_request(now: float | None = None) -> dict | None:
    return None


def ended_fact(rec: dict | None = None, now: float | None = None) -> str:
    return ""


def mark_veto(reason: str = "", anger: float = 0.0) -> dict:
    # Yalnız denetim kaydı: öfkeli retin izi; hiçbir karar buradan okumaz (ret kaydı mood'da).
    with _LOCK:
        data = _load()
        data["veto"] = {"used": True, "used_at": _now(), "reason": str(reason)[:200], "anger_at": float(anger or 0.0)}
        return _save(data)


def _parse_hhmm(value: str) -> int:
    try:
        hh, mm = str(value).split(":", 1)
        return int(hh) * 60 + int(mm)
    except ValueError:
        return 0


def in_quiet_hours(now: float | None = None) -> bool:
    data = _load()
    qh = data.get("quiet_hours") or {}
    if not qh.get("enabled"):
        return False
    cur = time.localtime(now if now is not None else time.time())
    minutes = cur.tm_hour * 60 + cur.tm_min
    start = _parse_hhmm(qh.get("start") or "23:30")
    end = _parse_hhmm(qh.get("end") or "08:00")
    if start == end:
        return True
    if start < end:
        return start <= minutes < end
    return minutes >= start or minutes < end


def can(action: str, now: float | None = None) -> bool:
    """Bir davranış türüne izin var mı? (kritik işlemler bu kapıya takılmaz)"""
    key = _ACTION_MODES.get(str(action or "").strip().lower())
    if not key:
        return True
    data = _load()
    rule = data.get("rule") or {}
    expires = rule.get("expires_at")
    if expires and float(expires) > 0 and time.time() > float(expires):
        clear_rule(keep_modes=False)  # süresi dolan kural modlarıyla birlikte kalkar
        data = _load()
    modes = data.get("modes") or {}
    if not modes.get(key, True):
        return False
    if key in _PROACTIVE and in_quiet_hours(now):
        return False
    return True


def reason(action: str, now: float | None = None) -> str:
    """can() false ise kısa neden (log/teşhis)."""
    key = _ACTION_MODES.get(str(action or "").strip().lower())
    if not key:
        return "unknown_action"
    data = _load()
    modes = data.get("modes") or {}
    if not modes.get(key, True):
        return f"mode_off:{key}"
    if key in _PROACTIVE and modes.get("quiet_mode"):
        return "quiet_mode"
    if key in _PROACTIVE and in_quiet_hours(now):
        return "quiet_hours"
    return "allowed"


def reset() -> dict:
    with _LOCK:
        data = copy.deepcopy(DEFAULTS)
        data["updated_at"] = _now()
        return _save(data)


if __name__ == "__main__":
    import sys

    cmd = (sys.argv[1] if len(sys.argv) > 1 else "status").lower()
    if cmd == "reset":
        print(reset())
    elif cmd == "clear":
        print(clear_override())
    else:
        print(json.dumps(get(), ensure_ascii=False, indent=2))
