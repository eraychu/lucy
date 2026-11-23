"""Karakterin gerçek fiziksel durumu + eylem günlüğü: `data/character_state.json`.

Amaç: LLM'in "yaptım/ettim" diye uydurmasını engellemek. Her gerçek
`set_state` / `set_emotion` / `send_action` / tamamlanan görev buraya yazılır ve
`logs/system.log`'a da loglanır. `snippet()` her turda sistem bağlamına enjekte
edilir; model yalnızca burada kayıtlı olanı sahiplenmelidir.

Erişim:
    from core import self_state
    self_state.record_state("thinking")
    self_state.record_emotion("happy")
    self_state.record_action("wave", {"side": "right"})
    self_state.record_task("ekran görüntüsü alındı", ok=True)
    self_state.snippet()   # prompt'a eklenecek metin
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import atexit
import json
import copy
import threading
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
# JARVIS_CHARACTER_STATE_FILE: testler gerçek data/character_state.json'a yazmasın.
from core.data_paths import data_file as _data_file  # noqa: E402
STATE_PATH = _data_file("JARVIS_CHARACTER_STATE_FILE", "character_state.json")

_LOCK = threading.RLock()
_WRITE_LOCK = threading.Lock()
_MAX_LIST = 20

# RAM cache + debounced disk yazımı. Amaç: headpat/poke POST'larında
# art arda 7-8 kez JSON okuma/yazma yapıp arayüzü 479 ms bloklamamak.
_CACHE: dict | None = None
_CACHE_PATH: str | None = None
_DIRTY = False
_PENDING_LOGS: list[str] = []
_FLUSH_WAKE = threading.Event()
_FLUSH_STOP = threading.Event()
_FLUSH_THREAD: threading.Thread | None = None
_FLUSH_INTERVAL = 0.75          # son değişiklikten sonra bekleme (sn)
_MAX_FLUSH_DELAY = 2.0          # en geç bu kadar sonra yaz
_FIRST_DIRTY_AT = 0.0
_LAST_DIRTY_AT = 0.0

_DEFAULT = {
    "updated_at": None,
    "state": "idle",
    "emotion": "neutral",
    "animation": "idle",
    "wind": 0.0,
    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
    "pose": "standing",
    "screen": {"x": 0, "y": 0},
    "place": {"screen": "", "monitors": 0},
    "window": {"w": 300, "h": 450},
    "affection": 0.5,
    "annoyance": 0.0,
    "mood": "neutral",
    "physical": {"headpats": 0, "pokes": 0, "shakes": 0, "last": None},
    "ledge": {"title": "", "top": 0, "hwnd": 0},
    "last_contacts": [],
    "last_actions": [],
    "completed_tasks": [],
}


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log
        system_log("info", "selfstate", msg)
    except Exception:
        _swallowed()


def _load_disk() -> dict:
    from core import state_schema

    out = copy.deepcopy(_DEFAULT)
    out.update(state_schema.read_json(STATE_PATH, "character_state"))
    return state_schema.stamp("character_state", out)


def _load() -> dict:
    """RAM cache'ten kopya döndür; yol değiştiyse (testler) diskten yeniden yükle."""
    global _CACHE, _CACHE_PATH
    path = str(STATE_PATH)
    if _CACHE is not None and _CACHE_PATH == path:
        return copy.deepcopy(_CACHE)
    data = _load_disk()
    _CACHE, _CACHE_PATH = data, path
    return copy.deepcopy(data)


def _save(data: dict) -> None:
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        data["updated_at"] = _now()
        from core import state_schema
        state_schema.stamp("character_state", data)
        # Tek ortak atomik yazım (benzersiz geçici ad + Windows dosya kilidinde yeniden deneme): sabit ".tmp" +
        # tek `os.replace` antivirüs/dizinleyici kilidinde PermissionError ile düşüyordu (swallowed.log 11-22, stab1).
        from core.data_paths import atomic_write_json
        atomic_write_json(STATE_PATH, data, indent=2)
    except Exception:
        _swallowed()


def _queue_log(msg: str | None) -> None:
    if not msg:
        return
    with _LOCK:
        _PENDING_LOGS.append(str(msg))
        if len(_PENDING_LOGS) > 30:
            del _PENDING_LOGS[:-30]


def _ensure_flusher() -> None:
    """Tek daemon flusher thread'ini tembel başlat."""
    global _FLUSH_THREAD
    if _FLUSH_THREAD is not None and _FLUSH_THREAD.is_alive():
        return
    with _LOCK:
        if _FLUSH_THREAD is not None and _FLUSH_THREAD.is_alive():
            return
        _FLUSH_STOP.clear()
        _FLUSH_THREAD = threading.Thread(
            target=_flusher_loop, name="self-state-flusher", daemon=True
        )
        _FLUSH_THREAD.start()


def _flusher_loop() -> None:
    """Debounce'lu tek yazıcı: son değişiklik + 0.75 sn, en geç +2 sn."""
    while not _FLUSH_STOP.is_set():
        with _LOCK:
            dirty = _DIRTY
            first = _FIRST_DIRTY_AT
            last = _LAST_DIRTY_AT
        if not dirty:
            _FLUSH_WAKE.wait(timeout=0.5)
            _FLUSH_WAKE.clear()
            continue
        now = time.monotonic()
        if first <= 0.0:
            first = now
        if last <= 0.0:
            last = now
        due = min(first + _MAX_FLUSH_DELAY, last + _FLUSH_INTERVAL)
        delay = max(0.01, due - now)
        # Yeni bir güncelleme gelirse uyanıp süreyi yeniden hesapla.
        if _FLUSH_WAKE.wait(timeout=delay):
            _FLUSH_WAKE.clear()
            continue
        flush_now()


def _schedule_flush() -> None:
    """RAM'i anında bırak; disk yazımını tek arka plan flusher'a devret."""
    global _FIRST_DIRTY_AT, _LAST_DIRTY_AT
    now = time.monotonic()
    with _LOCK:
        _LAST_DIRTY_AT = now
        if _FIRST_DIRTY_AT <= 0.0:
            _FIRST_DIRTY_AT = now
    _ensure_flusher()
    _FLUSH_WAKE.set()


def flush_now() -> None:
    """Bekleyen değişiklikleri tek atomik yazımla diske aktar."""
    global _DIRTY, _FIRST_DIRTY_AT, _LAST_DIRTY_AT
    try:
        if not _WRITE_LOCK.acquire(timeout=2.0):
            return
    except Exception:
        return
    try:
        with _LOCK:
            if not _DIRTY or _CACHE is None:
                return
            data = copy.deepcopy(_CACHE)
            logs = list(_PENDING_LOGS)
            _PENDING_LOGS.clear()
            _DIRTY = False
            _FIRST_DIRTY_AT = 0.0
            _LAST_DIRTY_AT = 0.0
        _save(data)
        if logs:
            _log(" | ".join(logs[-30:]))
    finally:
        _WRITE_LOCK.release()


# Geriye dönük/test uyumu için kısa ad.
flush = flush_now


def _update(mutator, log_msg: str | None = None, flush: bool = False) -> dict:
    """RAM'de anında uygula; disk yazımını varsayılan olarak debounce et."""
    global _CACHE, _CACHE_PATH, _DIRTY
    with _LOCK:
        data = _load()
        _pose_before = data.get("pose")
        mutator(data)
        _pose_after = data.get("pose")
        _CACHE = copy.deepcopy(data)
        _CACHE_PATH = str(STATE_PATH)
        _DIRTY = True
    if _pose_before != _pose_after:
        try:
            from core import pose_trace

            pose_trace.trace("self_state", _pose_before, _pose_after, log_msg or "")
        except Exception:
            _swallowed()
    _queue_log(log_msg)
    _schedule_flush()
    if flush:
        flush_now()
    return data


atexit.register(flush_now)


def record_state(state: str) -> None:
    _update(lambda d: d.__setitem__("state", str(state or "idle")), f"state={state}")


def record_emotion(emotion: str) -> None:
    _update(lambda d: d.__setitem__("emotion", str(emotion or "neutral")), f"emotion={emotion}")


def record_action(action: str, params: dict | None = None) -> None:
    def _m(d):
        d["animation"] = str(action)
        d.setdefault("last_actions", []).append({
            "action": str(action),
            "params": params or {},
            "ts": _now(),
        })
        d["last_actions"] = d["last_actions"][-_MAX_LIST:]
    _update(_m, f"action={action}")


def record_task(task: str, ok: bool = True) -> None:
    def _m(d):
        d.setdefault("completed_tasks", []).append({
            "task": str(task)[:200],
            "ok": bool(ok),
            "ts": _now(),
        })
        d["completed_tasks"] = d["completed_tasks"][-_MAX_LIST:]
    _update(_m, f"task={'ok' if ok else 'fail'}: {str(task)[:80]}")


def record_position(x: float, y: float, z: float) -> None:
    def _m(d):
        d["position"] = {"x": float(x), "y": float(y), "z": float(z)}
    _update(_m)


def _clamp01(v) -> float:
    try:
        x = float(v)
    except Exception:
        return 0.0
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def _mood_from(affection: float, annoyance: float) -> str:
    if annoyance >= 0.75:
        return "angry"
    if annoyance >= 0.50:
        return "annoyed"
    if affection >= 0.72 and annoyance < 0.30:
        return "happy"
    if affection >= 0.62:
        return "shy"
    return "neutral"


def _apply_physical(d: dict, kind: str, region: str, intensity: float,
                    add_contact: bool = True) -> None:
    """Fiziksel sayaçları + son teması tek mutasyonda işle (record_* ve batch ortak)."""
    k = str(kind or "touch").lower()
    r = str(region or "?")
    inten = _clamp01(intensity if intensity is not None else 0.5)
    phys = d.get("physical")
    if not isinstance(phys, dict):
        phys = {"headpats": 0, "pokes": 0, "shakes": 0, "last": None}
        d["physical"] = phys
    key = {"headpat": "headpats", "poke": "pokes", "shake": "shakes", "harsh_shake": "shakes"}.get(k)
    if key:
        phys[key] = int(phys.get(key, 0) or 0) + 1
    phys["last"] = {"kind": k, "region": r, "intensity": round(inten, 2), "ts": _now()}
    if add_contact:
        d.setdefault("last_contacts", []).append({"region": r, "kind": k, "ts_ms": _now_ms()})
        d["last_contacts"] = d["last_contacts"][-_MAX_LIST:]
    aff = _clamp01(d.get("affection", 0.5))
    ann = _clamp01(d.get("annoyance", 0.0))
    d["mood"] = _mood_from(aff, ann)


def record_ledge(title: str = "", top: int = 0, hwnd: int = 0) -> None:
    """Pencere kenarına oturduğu pencere bilgisi."""
    def _m(d):
        d["ledge"] = {"title": str(title or "")[:120], "top": int(top or 0), "hwnd": int(hwnd or 0)}
    _update(_m, f"ledge sit title={str(title or '')[:60]!r} top={top}")


def clear_ledge() -> None:
    _update(lambda d: d.__setitem__("ledge", {"title": "", "top": 0, "hwnd": 0}), "ledge cleared")


def _now_ms() -> int:
    return int(time.time() * 1000)


def record_pose(pose: str) -> None:
    _update(lambda d: d.__setitem__("pose", str(pose or "standing")), f"pose={pose}")


def record_screen(x, y) -> None:
    def _m(d):
        d["screen"] = {"x": int(x), "y": int(y)}
    _update(_m)


def record_body(x, y, w, h, place: dict | None = None) -> None:
    """C5 C1: screen xy, window size and position telemetry in ONE mutation (was three deep copies).

    `place` (monitor description) is passed only when it changed; None keeps the stored one."""
    def _m(d):
        d["screen"] = {"x": int(x), "y": int(y)}
        d["window"] = {"w": int(w), "h": int(h)}
        d["position"] = {"x": float(x), "y": float(y), "z": 0.0}
        if place is not None:
            d["place"] = {"screen": str(place.get("screen") or "")[:60],
                          "monitors": int(place.get("monitors") or 0)}
    _update(_m)


def record_window(w, h) -> None:
    def _m(d):
        d["window"] = {"w": int(w), "h": int(h)}
    _update(_m)


def record_contact(region: str, kind: str = "touch") -> None:
    def _m(d):
        d.setdefault("last_contacts", []).append({
            "region": str(region or "?"),
            "kind": str(kind or "touch"),
            "ts_ms": _now_ms(),
        })
        d["last_contacts"] = d["last_contacts"][-_MAX_LIST:]
    _update(_m, f"contact={kind}:{region}")


def _mood_mirror(d: dict) -> None:
    """affection/annoyance/mood = duygu otoritesinin aynası (yazılamaz)."""
    try:
        from soul import mood

        st = mood.status()
        d["affection"] = round(_clamp01(st.get("affinity", 0.5)), 3)
        d["annoyance"] = round(_clamp01((st.get("axes") or {}).get("anger", 0.0)), 3)
        d["mood"] = str(st.get("label") or "neutral")
    except ImportError:
        d["mood"] = _mood_from(_clamp01(d.get("affection", 0.5)), _clamp01(d.get("annoyance", 0.0)))


def record_batch(payload: dict, flush_after: bool = False) -> dict:
    """Frontend character-state POST'unu TEK mutasyon + (varsayılan) RAM işlemiyle işle.

    Eski akış her alan için ayrı `_load`/`_save`/`system_log` yapıyordu (479 ms).
    Burada alanlar RAM'de birlikte uygulanır; disk yazımı arka plan flusher'ına
    bırakılır. `flush_after=True` yalnız test/atexit gibi özel durumlar içindir.
    """
    if not isinstance(payload, dict):
        return get()
    ph = payload.get("physical") if isinstance(payload.get("physical"), dict) else None
    ct = payload.get("contact") if isinstance(payload.get("contact"), dict) else None
    keys = [k for k in ("pose", "screen", "window", "contact", "physical", "mood",
                        "affection", "annoyance", "ledge", "position", "wind")
            if k in payload]

    def _m(d):
        sc = payload.get("screen")
        if isinstance(sc, dict):
            d["screen"] = {"x": int(sc.get("x", 0) or 0), "y": int(sc.get("y", 0) or 0)}
        wn = payload.get("window")
        if isinstance(wn, dict):
            d["window"] = {"w": int(wn.get("w", 0) or 0), "h": int(wn.get("h", 0) or 0)}
        pst = payload.get("position")
        if isinstance(pst, dict):
            d["position"] = {
                "x": float(pst.get("x", 0) or 0),
                "y": float(pst.get("y", 0) or 0),
                "z": float(pst.get("z", 0) or 0),
            }
        # Fiziksel temas: contact ile aynı (kind, region) ise çift kayıt yapma.
        if ph:
            _apply_physical(
                d,
                str(ph.get("kind") or "touch"),
                str(ph.get("region") or "?"),
                float(ph.get("intensity") or 0.5),
                add_contact=not (
                    ct and str(ct.get("kind") or "") == str(ph.get("kind") or "")
                    and str(ct.get("region") or "") == str(ph.get("region") or "")
                ),
            )
        same_contact = bool(
            ct and ph
            and str(ct.get("kind") or "") == str(ph.get("kind") or "")
            and str(ct.get("region") or "") == str(ph.get("region") or "")
        )
        if ct and not same_contact:
            d.setdefault("last_contacts", []).append({
                "region": str(ct.get("region") or "?"),
                "kind": str(ct.get("kind") or "touch"),
                "ts_ms": _now_ms(),
            })
            d["last_contacts"] = d["last_contacts"][-_MAX_LIST:]
        # Ruh hali ALANLARI salt okunur aynadır (ADR-001/031): frontend POST'u affection/annoyance/mood
        # YAZAMAZ; değerler duygu otoritesinden (soul/mood) türetilir. Eskiden frontend'in yerel
        # tahmini mood.json ile çelişen ikinci bir "duygu" üretiyordu.
        _mood_mirror(d)
        led = payload.get("ledge")
        if isinstance(led, dict):
            if led.get("title"):
                d["ledge"] = {
                    "title": str(led.get("title") or "")[:120],
                    "top": int(led.get("top") or 0),
                    "hwnd": int(led.get("hwnd") or 0),
                }
            else:
                d["ledge"] = {"title": "", "top": 0, "hwnd": 0}
        if payload.get("wind") is not None:
            d["wind"] = round(float(payload.get("wind")), 3)

    return _update(_m, "batch:" + ",".join(keys), flush=flush_after)


def get() -> dict:
    with _LOCK:
        return _load()


def get_for_client() -> dict:
    """İstemci hidrasyonu (`GET /api/character-state`): ruh hali aynası okuma anında duygu otoritesinden tazelenir.
    Kayıtlı ayna önceki oturumun son yazımıdır; açılışta bayat öfke ("hydrate annoyance=0.93") gösterilmesin (stab1)."""
    d = get()
    _mood_mirror(d)
    return d


def _posture_now(d: dict) -> str:
    """Duruşun tek kaynağı PostureMachine; buradaki `pose` yalnız kayıt/aynadır."""
    try:
        from core import posture

        return posture.current()
    except Exception:
        return str(d.get("pose") or "standing")


# ---- Temasın prompt dili (ADR-033 hijyeni) ----
REGION_TR = {"head": "baş", "ear": "kulak", "cheek": "yanak", "face": "yüz", "chest": "göğüs",
             "shoulder": "omuz", "waist": "bel", "legs": "bacaklar", "body": "beden", "ledge": "pencere kenarı"}
KIND_TR = {"headpat": "okşama", "poke": "dürtme", "shake": "sarsma", "harsh_shake": "sert sarsma",
           "grab": "elle tutup kaldırma", "drop": "bırakma", "sit": "pencere kenarına oturma"}
CONTACT_MAX_AGE_SEC = 120


def _age_tr(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec} sn önce" if sec < 90 else f"{sec // 60} dk önce"


def recent_contacts_tr(max_age_sec: float = CONTACT_MAX_AGE_SEC, n: int = 4, now_ms: int | None = None) -> str:
    """Son TAZE temaslar Türkçe ve yaşıyla: "dürtme → göğüs (40 sn önce)". Yoksa ""."""
    now = _now_ms() if now_ms is None else int(now_ms)
    out = []
    for c in (get().get("last_contacts") or [])[::-1]:
        try:
            age = (now - int(c.get("ts_ms") or 0)) / 1000.0
        except (TypeError, ValueError):
            continue
        kind = KIND_TR.get(str(c.get("kind") or "").lower())
        if not kind or age < 0 or age > max_age_sec:
            continue
        reg = REGION_TR.get(str(c.get("region") or "").lower(), "")
        out.append(f"{kind}{' → ' + reg if reg else ''} ({_age_tr(age)})")
        if len(out) >= n:
            break
    return "; ".join(out)


def ledge_title_if_sitting(d: dict | None = None) -> str:
    """Oturduğu pencere ancak duruş GERÇEKTEN ledge_sitting iken (eski kayıt "hâlâ kenardayım" dedirtiyordu)."""
    d = get() if d is None else d
    if _posture_now(d) != "ledge_sitting":
        return ""
    return str((d.get("ledge") or {}).get("title") or "")


def snippet() -> str:
    """Prompt'a eklenecek gerçek-durum bloğu (kesin dürüstlük kuralıyla)."""
    d = get()
    acts = d.get("last_actions") or []
    tasks = d.get("completed_tasks") or []
    act_txt = "; ".join(f"{a.get('action')}@{a.get('ts', '')}" for a in acts[-5:]) or "yok"
    task_txt = "; ".join(f"{t.get('task')}@{t.get('ts', '')}" for t in tasks[-5:]) or "yok"
    pos = d.get("position") or {}
    led_title = ledge_title_if_sitting(d)
    contacts = recent_contacts_tr()
    # Ham dict, İngilizce bölge adı ve ömür boyu sayaçlar prompta girmez (ADR-033 hijyeni; "pokenin
    # anlamı ne" ve saatler sonra "hâlâ sallanıyor" bunlardan geliyordu).
    return (
        "## BEDEN VE EYLEM KAYDIN (character_state.json — beden/eylem için doğru kaynak; ruh halin yukarıda)\n"
        f"- beden/durum: state={d.get('state')} | yüz ifaden={d.get('emotion')} | animasyon={d.get('animation')}\n"
        f"- konum: x={pos.get('x', 0)}, y={pos.get('y', 0)}, z={pos.get('z', 0)}\n"
        f"- duruş: {_posture_now(d)}\n"
        + (f"- şu an oturduğun pencere kenarı: {led_title}\n" if led_title else "")
        + f"- son 2 dakikadaki fiziksel temaslar: {contacts or 'yok (şu an kimse sana dokunmuyor)'}\n"
        f"- son GERÇEK eylemler: {act_txt}\n"
        f"- tamamlanan GERÇEK işler: {task_txt}\n"
        "KESİN KURAL: Yalnızca yukarıda GERÇEKTEN kayıtlı eylemleri ve durumları sahiplen. "
        "Yapmadığın, kayıtta olmayan veya yetkin/yetkinliğin dışındaki bir şeyi, kullanıcı ısrar etse bile "
        "'yaptım/ettim/hallettim' diye UYDURMA. Emin değilsen açıkça 'bunu yapmadım' veya 'bu konuda yetkim yok' de. "
        "Kendi bedeninin, konumunun ve sınırlarının bilincinde konuş."
    )


if __name__ == "__main__":
    record_state("idle")
    record_emotion("neutral")
    record_action("wave", {"side": "right"})
    record_task("selftest görevi", ok=True)
    print("STATE:", json.dumps(get(), ensure_ascii=False, indent=2))
    print("\nSNIPPET:\n", snippet())
