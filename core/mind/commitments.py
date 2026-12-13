"""Görev ve söz defteri — Lucy'nin işlerinin TEK otoritesi (canlı test 3 bulgusu, 2026-11-18; tur 7 kök neden).

Eray "masaüstündeki dosyayı sil" dedi; Lucy adı anlamayıp sordu ("körlemesine silmeyeyim"). Eray netleştirince
cevap sohbet sanıldı, Lucy "bakıyorum, bulunca söylerim" deyip işi unuttu. Eray'ın isteği: "her şeyi kaydetsin,
söylediklerini unutmasın, görevler dahil; anlamadığında o anki ruh haline göre sorsun".

Model (tur 7, koordinatör kararı — üç tur nokta düzeltmesinin kök nedeni süren işin defterde olmamasıydı):
- Her araç şeridi turu BAŞINDA kalıcı kimlikli bir iş alır (`begin`, "is7"; durum "çalışıyor"). Devam turu (Eray
  Lucy'nin netleştirme sorusunu cevapladı, `followup_for`) yeni iş AÇMAZ: asıl işin kimliği plan → beyin →
  `on_turn_done` boyunca taşınır ve sonuç YALNIZ o işe yazılır (tur kimliği `task_id` ile; "en son açık iş" ya da
  zaman sezgisi yok).
- Anlama bağlamı açık işleri süren iş dahil listeler (`open_jobs`; süren iş "şu an çalışıyor").
- Vazgeçme yalnız kimlikle (`vazgec_targets`): süren işin kimliği ya da (görev sürerken) kimliksiz vazgec → süren iş
  kapanır; başka işin kimliği → yalnız o; belirsiz (kimliksiz + netleştirme) → hiçbir iş kapanmaz, TEK "hangi iş?"
  sorusu açılır (`ask`), cevap o soruyu kapatır (`settle_answers`) ve yalnız anılan işi kapatır.
Durumlar: çalışıyor · netleştirme bekliyor (Lucy sordu; soru Bekleyen Sorular'da) · açık (söz verdi) · başarısız ·
durduruldu (tur kesildi; iş açık kalır) · yapıldı (doğrulanmış başarılı araç) · vazgeçildi.
CT1 B5: Eray süren işe ek söz katarsa iş sürer ve ek işe yazılır (`extend`); durdurulan işin nedeni doğrulanmış olaydan
yazılır (`stop(neden=)`) — Lucy "neden durdu?" sorusunda sebep uydurmaz.
Adım 4 Görev 10 (S4.3): Lucy'nin KENDİ işi (özerk görev, `core/mind/autonomy`) de kimlikli kalemdir (`begin_own`,
`kaynak="lucy"`, görev motoru kimliği `gorev_id`). Kullanıcı turu onu durdurmaz, `running_id()` (kullanıcı turunun işi)
onu saymaz; sonucu görev motorunun kanıtlı aşamasından yazılır (`finish_own`). Eray "bırak onu" derse Anlama bu kimliği
seçer: `cancel` kalemi kapatır ve görevi durdurur (`autonomy.on_ledger_closed`; ADR-049 — kimliksiz vazgeç kapatmaz).
Step 5 T9 (F4): Eray'ın görev motoruna verdiği iş (`start_background_task` → `core/task_engine/hooks.start`) de
kimlikli kalemdir (`begin_mission`, `kind="gorev"`, `gorev_id` = görev kimliği). Arka planda kendi iş parçacığında sürer:
yeni kullanıcı turu onu durdurmaz, `running_id()` onu saymaz (araya giren "dur" ön plandaki turu durdurur). Durumu görev
kaydından okunur (`open_jobs` canlı ilerleme satırı); sonucu görevin kanıtlı aşamasından yazılır (`set_mission_status`).
Eray kimlikle vazgeçerse `cancel` kalemi kapatır ve görevi durdurur (`hooks.on_ledger_closed`).
Açık işler bilinç bloğunda görünür (en çok 3). Kod cümle yazmaz (ADR-010): yalnız durum bildirir.
Kalıcılık: `data/commitments.json` (son 1 saat; git dışı).
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
from core.data_paths import atomic_write_json, atomic_write_text, data_file  # noqa: E402
STORE = data_file("JARVIS_COMMITMENTS_FILE", "commitments.json")
RUNNING = "çalışıyor"
STOPPED = "durduruldu"
OPEN_STATES = ("netleştirme bekliyor", "açık", "başarısız", STOPPED, RUNNING)
FOLLOWUP_SEC = 5 * 60       # Lucy'nin netleştirme sorusu bu kadar açık kalır
KEEP_OPEN_SEC = 15 * 60     # açık iş bilinç bloğunda bu kadar kalır
KEEP_FILE_SEC = 60 * 60

_ASK_RE = re.compile(r"\?\s*$|(?<![a-zçğıöşü])(hangisi|hangisini|emin misin|onu mu|bunu mu|ne demek istedin)",
                     re.IGNORECASE)
_PROMISE_RE = re.compile(r"(?<![a-zçğıöşü])(bakıyorum|bakayım|bulunca söylerim|hallederim|hemen yapıyorum|ilgileniyorum)",
                         re.IGNORECASE)

_LOCK = threading.Lock()
_ITEMS: list[dict] = []
_LOADED = {"v": False, "unread": False, "readonly": False}


def _now() -> float:
    return time.time()


def _new_id() -> str:
    """Kısa, kalıcı iş kimliği ("is7"): defterdeki en büyük numaranın bir fazlası. Kilit içinde çağrılır."""
    nums = [int(m.group(1)) for x in _ITEMS if (m := re.fullmatch(r"is(\d+)", str(x.get("id") or "")))]
    return f"is{max(nums, default=0) + 1}"


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "gorev_defteri", msg, echo_console=False)
    except (ImportError, OSError):
        pass


def _backup(raw: str, why: str) -> None:
    """Unparseable store: keep the raw text in a unique timestamped `.bak` before the next save replaces the file.
    If the backup itself fails the store goes read-only for this process (the original is never overwritten)."""
    bak = STORE.with_name(f"{STORE.name}.{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.bak")
    try:
        atomic_write_text(bak, raw)
        _log(f"görev defteri okunamadı ({why}); yedek: {bak.name}")
    except OSError:
        _LOADED["readonly"] = True
        _log(f"görev defteri okunamadı ({why}) ve yedeklenemedi; bu süreçte dosyaya yazılmayacak")


def _load() -> None:
    """Reads the store once. `_LOADED` is set only after a real read (or a missing file): a transient OSError
    (AV / backup lock) leaves the store unread, `_save` refuses to overwrite it, and the next access retries; jobs
    opened meanwhile stay in memory and are merged in. Kilit içinde çağrılır."""
    if _LOADED["v"]:
        return
    try:
        raw = STORE.read_text(encoding="utf-8")
    except FileNotFoundError:
        raw = None
    except OSError as exc:
        if not _LOADED["unread"]:
            _log(f"görev defteri okunamadı, yeniden denenecek ({type(exc).__name__}: {exc})"[:300])
        _LOADED["unread"] = True
        return
    pending = list(_ITEMS)   # non-empty only after an unread spell
    _LOADED.update(v=True, unread=False)
    loaded: list[dict] = []
    if raw is not None:
        try:
            data = json.loads(raw)
            items = data.get("items") if isinstance(data, dict) else None
            if not isinstance(items, list):
                raise ValueError("kök sözlük/items listesi değil")
            cutoff = _now() - KEEP_FILE_SEC
            loaded = [x for x in items if isinstance(x, dict) and float(x.get("updated") or 0) >= cutoff]
        except (ValueError, TypeError, AttributeError) as exc:
            _backup(raw, f"{type(exc).__name__}: {exc}"[:160])
            loaded = []
    _ITEMS[:] = loaded
    for x in _ITEMS:   # kimliksiz eski kayıtlar (tur 5 öncesi) kimlik alır
        if not x.get("id"):
            x["id"] = _new_id()
        if x.get("status") == RUNNING:   # önceki süreçte süren iş yarıda kaldı: çalışmıyor, durdurulmuş
            x["status"] = STOPPED
        x.pop("task_id", None)
    if pending:
        # Jobs opened while the file was unread keep their ids (the running turn carries them); a file job whose
        # id collides gets a fresh one (nobody referenced it: the file was never read in this process).
        taken = {str(x.get("id")) for x in pending}
        for x in _ITEMS:
            if str(x.get("id")) in taken:
                x["id"] = _new_id_excluding(taken)
                taken.add(x["id"])
        _ITEMS.extend(pending)
        _trim()
        _save()


def _new_id_excluding(taken: set) -> str:
    nums = [int(m.group(1)) for v in (taken | {str(x.get("id") or "") for x in _ITEMS})
            if (m := re.fullmatch(r"is(\d+)", v))]
    return f"is{max(nums, default=0) + 1}"


def _save() -> None:
    if _LOADED["unread"] or _LOADED["readonly"]:
        return   # never overwrite a store this process could not read
    try:
        atomic_write_json(STORE, {"items": _ITEMS[-20:]}, indent=1)
    except (OSError, TypeError, ValueError) as exc:
        _log(f"görev defteri yazılamadı ({type(exc).__name__}: {exc})"[:300])


def _trim() -> None:
    """Defter en çok 20 iş tutar; süren iş (tur sürüyor) atılmaz. Kilit içinde çağrılır."""
    while len(_ITEMS) > 20:
        drop = next((x for x in _ITEMS if x.get("status") != RUNNING), _ITEMS[0])
        _ITEMS.remove(drop)


def pending(now: float | None = None) -> dict | None:
    """En son açık iş (süren iş hariç), süresi dolmamışsa."""
    t = _now() if now is None else now
    with _LOCK:
        _load()
        return next((dict(x) for x in _open_items(t) if x["status"] != RUNNING), None)


def _close_question(item: dict, outcome: str) -> None:
    qid = str(item.get("soru_id") or "")
    if not qid:
        return
    try:
        from core.mind import pending as _pending

        _pending.resolve(qid, outcome)
    except ImportError:
        pass


def _open_items(t: float) -> list[dict]:
    """Hâlâ açık sayılan işler, en yeni önce: süren iş her zaman; diğerleri KEEP_OPEN_SEC içinde. Kilit içinde."""
    return [x for x in reversed(_ITEMS) if x["status"] == RUNNING
            or (x["status"] in OPEN_STATES and t - float(x.get("updated") or 0) <= KEEP_OPEN_SEC)]


def _job(job_id: str, t: float) -> dict | None:
    return next((x for x in _open_items(t) if str(x.get("id")) == str(job_id or "")), None) if job_id else None


def open_jobs(now: float | None = None) -> list[dict]:
    """Anlama bağlamı için açık işler (en yeni önce; süren iş "şu an çalışıyor"): kısa kalıcı kimlik + hedef metni +
    durum. Eray bir işten vazgeçince hangisi olduğunu anlama modeli bu listeden seçer (ADR-043 — metin eşleştirme yok)."""
    t = _now() if now is None else now
    with _LOCK:
        _load()
        out = [{"is_id": str(x["id"]), "is": str(x.get("goal") or "")[:120],
                "durum": ("şu an çalışıyor" + (" (Lucy'nin kendi işi)" if x.get("kaynak") == "lucy" else ""))
                if x["status"] == RUNNING else x["status"],
                "ne_zaman": _ago(t - float(x.get("updated") or 0)),
                **({"_gorev": str(x.get("gorev_id") or "")} if x.get("kind") == "gorev" else {})}
               for x in _open_items(t)]
    for j in out:   # T9: a mission's status is read from the registry at read time (outside the ledger lock)
        gid = j.pop("_gorev", None)
        if gid is not None and j["durum"].startswith("şu an çalışıyor"):
            j["durum"] = "arka planda sürüyor" + (f": {_mission_line(gid)}" if gid else "")
    return out


def _mission_line(gorev_id: str) -> str:
    """The engine's one-line progress of an Eray mission (single source: `Mission.progress_line`), or ""."""
    try:
        from core.task_engine import hooks

        return str(hooks.progress(gorev_id) or "")[:120]
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        return ""


RESUMABLE = ("açık", "başarısız", STOPPED)


def _resumable_item(item: dict) -> bool:
    return (item["status"] in RESUMABLE and item.get("kind") != "gorev" and not item.get("gorev_id")
            and item.get("kaynak") != "lucy")


def resumable(is_id: str, now: float | None = None) -> dict | None:
    """Eray's open job `is_id` that an ordinary tool turn can pick up again, or None. An inline job (a turn Lucy ran
    herself: it ended failed / open / cut short) has no mission behind it, so `hooks.kontrol` can never resume it; the
    ledger item itself (goal + her last report) is all there is to continue. Not resumable here: a mission-backed
    item (the task engine owns it), Lucy's own job (autonomy owns it), one that is running or waiting for Eray's
    answer to a question (followup_for owns that), a closed or expired one."""
    if not is_id:
        return None
    t = _now() if now is None else now
    with _LOCK:
        _load()
        item = _job(is_id, t)
        return dict(item) if item is not None and _resumable_item(item) else None


def resumable_jobs(now: float | None = None) -> list[dict]:
    """All of Eray's open jobs a tool turn can pick up (`resumable`), newest first."""
    t = _now() if now is None else now
    with _LOCK:
        _load()
        return [dict(x) for x in _open_items(t) if _resumable_item(x)]


def running_id(task_id: str | None = None) -> str:
    """Şu an süren işin kimliği (Lucy bir araç turunda) ya da "". `task_id`: kesilen kullanıcı turunun kimliği
    (`lane.turn_task`) → YALNIZ o turun işi hâlâ çalışıyorsa onun kimliği (tur 8 N1; "" → o turda iş yok). None →
    en yeni süren iş (araç turu yalnız kullanıcı turunda iş açtığından tek). Lucy'nin kendi işi (Görev 10) kullanıcı
    turunun işi değildir: sayılmaz (araya giren "dur" onu kimliksiz durdurmaz)."""
    with _LOCK:
        _load()
        if task_id is not None:
            return next((str(x["id"]) for x in _ITEMS if task_id and x.get("task_id") == task_id
                         and x["status"] == RUNNING), "")
        return next((str(x["id"]) for x in reversed(_ITEMS) if x["status"] == RUNNING and x.get("kaynak") != "lucy"
                     and x.get("kind") != "gorev"), "")   # T9 F4: a background mission is not the turn's job


def _running(is_id: str) -> dict | None:
    """Kilit içinde: kimliği verilen "çalışıyor" iş."""
    return next((x for x in _ITEMS if is_id and str(x.get("id")) == str(is_id) and x["status"] == RUNNING), None)


def stop(is_id: str, now: float | None = None, neden: str = "") -> dict | None:
    """Döngü süren işi durdurdu (Eray "dur"/"bırak"; `cancel_event`): iş ŞİMDİ "durduruldu" olur — işçisi uzun bir
    araçta takılı kalsa da (tur 8 N4). Yalnız "çalışıyor" iş değişir (kapanmış iş öyle kalır). Geç dönen işçi sonucunu
    yine tur kimliğiyle kendi işine yazar (iptal → durduruldu). `neden` (CT1 B5): neden durduğu, doğrulanmış olay
    ("Eray'ın araya giren yeni isteği: «…»"); bilinç satırında görünür — Lucy olmayan bir sebep uydurmasın."""
    t = _now() if now is None else now
    with _LOCK:
        _load()
        item = _running(is_id)
        if item is None:
            return None
        item.update(status=STOPPED, updated=t)
        if neden:
            item["neden"] = str(neden)[:160]
        _save()
        return dict(item)


def extend(is_id: str, text: str) -> bool:
    """CT1 B5: Eray süren işe bir şey ekledi (iş sürer; söz turun ek kutusunda, `core/turn/addenda`). Hedef
    "…; ek: …" olur (≤ 160; ek görünür kalsın diye gerekirse asıl hedef kısalır), söz `ekler`e yazılır. Yalnız
    "çalışıyor" iş."""
    said = " ".join(str(text or "").split())
    with _LOCK:
        _load()
        item = _running(is_id)
        if item is None or not said:
            return False
        item.setdefault("ana", str(item.get("goal") or ""))   # asıl istek (bilinç satırı ekleri ayrı gösterir)
        item.setdefault("ekler", []).append(said[:160])
        item["goal"] = _compose_goal(item["ana"], item["ekler"])
        item["updated"] = _now()
        _save()
        return True


def _compose_goal(ana: str, ekler: list) -> str:
    """Asıl istek + ekler → hedef metni (≤ 160): her ek "; ek: …" olarak eklenir; ek görünür kalsın diye gerekirse
    önceki kısım kısalır."""
    goal = str(ana or "")
    for said in ekler:
        tail = f"; ek: {said}"
        goal = (goal[:max(0, 160 - len(tail))] + tail)[:160]
    return goal


def unextend(is_id: str, text: str) -> bool:
    """CT1 B5: tur bitti ama ek o turda yapılmadı (beyin son cevabından sonra geldi; sonraki tur kendi işi olur): ek
    işin defterinden düşer — iş "…; ek: …" ile "yapıldı" görünmesin. İşin durumu ne olursa olsun; asıl istek (`ana`)
    korunur. Ek yoksa False."""
    said = " ".join(str(text or "").split())[:160]
    with _LOCK:
        _load()
        item = next((x for x in _ITEMS if is_id and str(x.get("id")) == str(is_id)), None)
        if item is None or said not in (item.get("ekler") or []):
            return False
        item["ekler"].remove(said)
        item["goal"] = _compose_goal(item.get("ana", ""), item["ekler"])
        if not item["ekler"]:
            item.pop("ekler")
            item.pop("ana", None)
        _save()
        return True


def begin(goal: str, *, task_id: str, job_id: str = "", now: float | None = None) -> str:
    """Araç şeridi turu BAŞLADI: iş deftere şimdi yazılır ("çalışıyor"). `job_id`: devam edilen işin kimliği (Eray
    Lucy'nin sorusunu cevapladı; plandan) — yeni iş açılmaz; o iş artık açık değilse (Eray vazgeçti) hiçbir iş
    çalışmaz. Yeni kullanıcı turu başladıysa hâlâ "çalışıyor" görünen önceki tur kesilmiştir (durduruldu); işçisi geç
    biterse sonucunu yine kendi işine yazar. Dönüş: işin kimliği ya da ""."""
    t = _now() if now is None else now
    with _LOCK:
        _load()
        for x in _ITEMS:
            # Lucy'nin kendi işi (Görev 10) ve Eray'ın arka plan görevi (T9 F4, `kind="gorev"`) görev motorunda kendi iş
            # parçacığında sürer: Eray'ın yeni turu onları durdurmaz.
            if x["status"] == RUNNING and x.get("task_id") != task_id and x.get("kaynak") != "lucy" \
                    and x.get("kind") != "gorev":
                x.update(status=STOPPED, updated=t, neden="yeni bir isteğe geçildi")   # CT1 B5: doğrulanmış neden
        if job_id:
            item = _job(job_id, t)
            if item is None:
                _save()
                return ""
        else:
            item = {"id": _new_id(), "goal": str(goal or "")[:160], "created": t, "yeni": True}
            _ITEMS.append(item)
        item.update(status=RUNNING, updated=t, task_id=str(task_id or ""))
        item.pop("neden", None)   # iş yeniden çalışıyor: eski durdurma nedeni geçersiz
        _trim()
        _save()
        return str(item["id"])


def begin_own(goal: str, *, gorev_id: str, ref: str = "", now: float | None = None) -> str:
    """Lucy'nin KENDİ işi başladı (özerk görev; `core/mind/autonomy`): deftere kimlikli kalem ("çalışıyor",
    `kaynak="lucy"`, `gorev_id` = görev motoru kimliği, `ref` = istek kimliği). Başka işi durdurmaz. Dönüş: kimlik."""
    t = _now() if now is None else now
    with _LOCK:
        _load()
        item = {"id": _new_id(), "goal": str(goal or "")[:160], "created": t, "status": RUNNING, "updated": t,
                "kaynak": "lucy", "gorev_id": str(gorev_id or ""), "ref": str(ref or "")}
        _ITEMS.append(item)
        _trim()
        _save()
        return str(item["id"])


def finish_own(is_id: str, status: str, last: str = "", now: float | None = None) -> dict | None:
    """Lucy'nin kendi işinin sonucu — görev motorunun KANITLI aşamasından (`autonomy`; işçinin cümlesi değil). Yalnız
    hâlâ çalışan / durdurulmuş kendi işi değişir: Eray kimlikle vazgeçtiyse (vazgeçildi) öyle kalır."""
    t = _now() if now is None else now
    with _LOCK:
        _load()
        item = next((x for x in _ITEMS if str(x.get("id")) == str(is_id or "") and x.get("kaynak") == "lucy"), None)
        if item is None or item["status"] not in (RUNNING, STOPPED):
            return None
        item.update(status=str(status), updated=t, last=" ".join(str(last or "").split())[:160])
        item.pop("neden", None)
        _save()
        return dict(item)


def own_job(gorev_id: str) -> dict | None:
    """Görev motoru kimliğiyle Lucy'nin kendi işinin kalemi (en yenisi; kopya) ya da None."""
    with _LOCK:
        _load()
        item = next((x for x in reversed(_ITEMS) if gorev_id and x.get("kaynak") == "lucy"
                     and str(x.get("gorev_id") or "") == str(gorev_id)), None)
        return dict(item) if item is not None else None


# ---------------------------------------------------------------- T9: Eray's engine missions (`kind="gorev"`)
def begin_mission(goal: str, *, now: float | None = None) -> str:
    """Eray's background mission was accepted: a ledger item ("çalışıyor", `kind="gorev"`; `gorev_id` attached by
    `attach_mission` once the engine created it). It stops no other job (F4). Returns the is_id."""
    t = _now() if now is None else now
    with _LOCK:
        _load()
        item = {"id": _new_id(), "goal": str(goal or "")[:160], "created": t, "status": RUNNING, "updated": t,
                "kind": "gorev", "gorev_id": ""}
        _ITEMS.append(item)
        _trim()
        _save()
        return str(item["id"])


def attach_mission(is_id: str, gorev_id: str) -> bool:
    with _LOCK:
        _load()
        item = next((x for x in _ITEMS if str(x.get("id")) == str(is_id or "") and x.get("kind") == "gorev"), None)
        if item is None:
            return False
        item["gorev_id"] = str(gorev_id or "")
        _save()
        return True


def mission_item(key: str) -> dict | None:
    """A mission's ledger item (copy) by its is_id or its engine mission id (newest), or None."""
    key = str(key or "")
    with _LOCK:
        _load()
        item = next((x for x in reversed(_ITEMS) if key and x.get("kind") == "gorev"
                     and (str(x.get("id")) == key or str(x.get("gorev_id") or "") == key)), None)
        return dict(item) if item is not None else None


def mission_items() -> list[dict]:
    with _LOCK:
        _load()
        return [dict(x) for x in _ITEMS if x.get("kind") == "gorev"]


def job_item(is_id: str) -> dict | None:
    """Any ledger item (copy) by its is_id, or None (T9 `hooks.kontrol` resolves the job's kind and engine id)."""
    with _LOCK:
        _load()
        item = next((x for x in _ITEMS if is_id and str(x.get("id")) == str(is_id)), None)
        return dict(item) if item is not None else None


def set_mission_status(is_id: str, status: str, last: str = "", neden: str = "",
                       now: float | None = None) -> dict | None:
    """A mission's ledger status from the engine's verified phase (`hooks`; never the worker's sentence). RUNNING
    again after a resume; "durduruldu" with `neden` when a restart cut it."""
    t = _now() if now is None else now
    with _LOCK:
        _load()
        item = next((x for x in _ITEMS if str(x.get("id")) == str(is_id or "") and x.get("kind") == "gorev"), None)
        if item is None:
            return None
        item.update(status=str(status), updated=t)
        if last:
            item["last"] = " ".join(str(last).split())[:160]
        if neden:
            item["neden"] = str(neden)[:160]
        else:
            item.pop("neden", None)
        _save()
        return dict(item)


def _kendi_isi_kapandi(item: dict | None) -> None:
    """Kapanan kalem Lucy'nin kendi işiyse görevi de durur (`autonomy.on_ledger_closed`; kilit DIŞINDA çağrılır).
    T9: Eray'ın görev motoru işi (`kind="gorev"`) ise görev de durur (`hooks.on_ledger_closed`)."""
    if item and item.get("kind") == "gorev":
        try:
            from core.task_engine import hooks

            hooks.on_ledger_closed(dict(item))
        except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
            pass   # ledger closed; the mission keeps its own record (the engine stays the authority)
        return
    if not item or item.get("kaynak") != "lucy":
        return
    try:
        from core.mind import autonomy

        autonomy.on_ledger_closed(dict(item))
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
        pass   # defter kapandı; görev durdurulamadıysa autonomy kendi süpürmesinde kalemi kapalı görür


def _result(answer: str, statuses: list[str]) -> str | None:
    """Turun sonucu (cevap + araç sonuçları) → iş durumu; belirsizse None."""
    if _ASK_RE.search(answer):
        return "netleştirme bekliyor"
    ok = any(s == "ok" for s in statuses)
    bad = [s for s in statuses if s in ("error", "empty", "unverified", "timeout", "blocked", "denied")]
    if "denied" in statuses:
        return "vazgeçildi"
    if "deferred" in statuses and not bad:
        return "açık"   # Adım 4: çizgi işi Eray yokken ertelendi (Eray dönünce sorulur) — başarısız değil, bekliyor
    if ok and not bad:
        return "yapıldı"
    if bad:
        return "başarısız"
    return "açık" if _PROMISE_RE.search(answer) else None


def on_turn_done(goal: str, answer: str, statuses: list[str], *, lane: str = "", task_id: str = "",
                 cancelled: bool = False, now: float | None = None, unrun: bool = False) -> dict | None:
    """Araç şeridi turu bitti: sonucu işe yaz. `task_id`: turun kimliği (`begin`) — sonuç YALNIZ o turun işine
    yazılır (devam turunda asıl iş). Tur sürerken iş kapandıysa (Eray vazgeçti) iş yeniden açılmaz. `cancelled`: tur
    kesildi → iş "durduruldu" (açık kalır). Sonuçsuz yeni iş (araç yok, soru yok, söz yok) defterde kalmaz.
    `task_id` yoksa (tur başında açılmamış kayıt) `lane == "tool"` ise yeni bir iş yazılır — "devam" sezgisi yok.
    `unrun`: denetimin son itirazı yalnız "çalıştırılıp görülmedi" (iş var, denenmedi): "yapıldı" kalır, `denenmedi`
    işaretlenir (okuma tarafı "doğrulandı" demez)."""
    t = _now() if now is None else now
    from core.turn.lane import CANCEL_MARK   # the cancelled-turn mark is a marker, not words: it is never a job's "last"

    ans = " ".join(str(answer or "").replace(CANCEL_MARK, "").split())
    status = STOPPED if cancelled else _result(ans, list(statuses))
    with _LOCK:
        _load()
        if task_id:
            target = next((x for x in reversed(_ITEMS) if x.get("task_id") == task_id), None)
            if target is None:
                return None
            target.pop("task_id", None)
            if target["status"] not in (RUNNING, STOPPED):   # tur sürerken kapandı (vazgeçildi): öyle kalır
                _save()
                return dict(target)
            if status is None:
                if target.pop("yeni", False):
                    _ITEMS.remove(target)
                    _save()
                    return None
                status = "açık"   # devam turu sonuçsuz bitti: iş yapılmadı, açık kalır
        elif lane != "tool" or status is None:
            return None
        else:
            target = {"id": _new_id(), "goal": str(goal or "")[:160], "created": t}
            _ITEMS.append(target)
        target.pop("yeni", None)
        if target.get("soru_id"):   # önceki soru kapanır (iş bitti ya da Lucy yeniden soruyor)
            _close_question(target, status)
        target.update(status=status, updated=t, last=ans[:160], tools=list(statuses)[-6:])
        if unrun and status == "yapıldı":
            target["denenmedi"] = True
        else:
            target.pop("denenmedi", None)
        if status != STOPPED:
            target.pop("neden", None)   # durdurma nedeni yalnız durmuş işte anlamlı (geç dönen iptal onu korur)
        if status == "netleştirme bekliyor":
            # Lucy'nin sorusu Bekleyen Sorular'a açılır: Eray'ın sonraki sözü bu bağlamla anlaşılır (ADR-043 A3c).
            try:
                from core.mind import pending as _pending

                q = _pending.open("netlestirme", f"\"{target['goal'][:100]}\" işi için Lucy sordu: {ans[:140]}",
                                  details={"goal": target["goal"], "is_id": target["id"]}, ttl_sec=FOLLOWUP_SEC)
                target["soru_id"] = q.id
            except ImportError:
                pass
        _trim()
        _save()
        return dict(target)


def _drops(anlam) -> list:
    return [d for d in anlam.changes() if getattr(d, "tur", "") == "vazgec"]


def followup_for(anlam, now: float | None = None, peek: bool = False) -> dict | None:
    """Eray'ın sözü (Anlama) Lucy'nin bir iş için sorduğu netleştirme sorusunu cevaplıyor mu? Öyleyse işin kendisi
    (kimliğiyle) + Eray'ın bilgisi (`ek`) döner: tur o işin DEVAMIDIR (yeni iş açılmaz) ve soru kapanır. Sözü kelimeyle
    değil anlamdan değerlendirir (zorunlu `ilgili`). Cevap bu işten vazgeçiyorsa (kimliğiyle ya da kimliksiz) devam
    yoktur; başka bir işten vazgeçmesi isteği düşürmez (tur 7 R7-3). Defter kaydı olmayan "hangi iş?" sorusu iş
    değildir (`settle_answers` kapatır). `peek`: yalnız bak (soru kapanmaz; yazılı mod şerit seçimi)."""
    if anlam is None or getattr(anlam, "kime", "") != "lucy":
        return None
    try:
        from core.mind import pending as _pending
    except ImportError:
        return None
    t = _now() if now is None else now
    drops = _drops(anlam)
    for b in anlam.bekleyen_sorular:
        q = _pending.get(b.soru_id)
        said = " ".join(str(b.eray_ne_diyor or "").split())
        if q is None or q.kind != "netlestirme" or q.status != "acik" or not b.ilgili or not said:
            continue
        with _LOCK:
            _load()
            item = next((x for x in _open_items(t) if x.get("soru_id") == q.id), None)
            if item is None or item["status"] != "netleştirme bekliyor":
                continue
            if any(not d.is_id or d.is_id == item["id"] for d in drops):
                continue   # Eray bu işten vazgeçiyor (ya da hangisinden belli değil): devam yok
            if not peek:
                _pending.resolve(q.id, "cevaplandı")
            return {**item, "ek": said}
    return None


def vazgec_targets(changes, *, running: str | None = None, clarifying: bool = False) -> tuple[list[str], str]:
    """Anlamın vazgec öğelerinden hangi işler kapanır — YALNIZ kimlikle (ADR-043; metin eşleştirme yok).

    `running`: None → Lucy boşta; "" → araya girildi ama süren iş yok (yalnız konuşuyordu); "isN" → süren işin
    kimliği. `clarifying`: anlam netleştirme istiyor. Dönüş (kapanacak kimlikler, kip): kip "sor" = belirsiz (hiçbir iş
    kapanmaz, hangi iş sorulur), "son" = boşta kimliksiz vazgec (en son açık iş). Kimlikli vazgec her zaman o işi
    kapatır (netleştirme ilgisiz bir şeyi sorabilir); kimlikli varken kimliksiz kopya yok sayılır. Görev sürerken
    doğrulanamayan kimlik başka işi adlandırmaz: kimliksiz sayılır (süren iş; tur 7 R7-5); boşta hiçbir işi kapatmaz."""
    vz = [d for d in changes if getattr(d, "tur", "") == "vazgec"]
    ids: list[str] = []
    for d in vz:
        if d.is_id and d.is_id not in ids:
            ids.append(d.is_id)
    vague = any(not d.is_id and (running is not None or not d.is_id_gecersiz) for d in vz)
    if ids or not vague:
        return ids, ""
    if clarifying:
        return [], "sor"
    if running:
        return [running], ""
    return [], "son" if running is None else ""


def cancel(is_id: str, now: float | None = None) -> dict | None:
    """Eray TAM bu işten vazgeçti (Anlama `vazgec.is_id`): iş hâlâ açıksa (süren iş dahil) kapanır, açık sorusu da
    kapanır. İş yoksa, çoktan kapandıysa ya da KEEP_OPEN_SEC dışındaysa None — başka bir iş yerine kapatılmaz."""
    t = _now() if now is None else now
    with _LOCK:
        _load()
        item = _job(str(is_id or ""), t)
        out = _close(item, t) if item is not None else None
    _kendi_isi_kapandi(out)   # Görev 10: Lucy'nin kendi işi → görevi de durur
    return out


def _close(item: dict, t: float) -> dict:
    item.update(status="vazgeçildi", updated=t)
    _save()
    _close_question(item, "vazgeçildi")
    return dict(item)


def cancel_latest(now: float | None = None) -> dict | None:
    """Lucy boştayken Eray vazgeçti ama anlama belirli bir işi seçmedi (ve sormadı): en son açık iş kapanır — en son
    GÜNCELLENEN (az önce durdurulan devam işi defterde önde dursa da; tur 8 N4). Süren iş burada kapanmaz (o kimlikle
    kapanır); Eray'ın anmadığı eski (pencere dışı) iş de kapanmaz."""
    t = _now() if now is None else now
    with _LOCK:
        _load()
        items = [x for x in _open_items(t) if x["status"] != RUNNING]
        out = _close(max(items, key=lambda x: float(x.get("updated") or 0)), t) if items else None
    _kendi_isi_kapandi(out)
    return out


def _which_questions(_pending) -> list:
    return [q for q in _pending.get_open() if q.kind == "netlestirme" and "vazgec_sozu" in q.details]


def ask(text: str, about: str, *, istek: bool, vazgec: bool, now: float | None = None, kanal: str = ""):
    """Lucy netleştirme soruyor (iş yapılmadı). Her zaman TEK soru: aynı söz için açık "hangi iş?" sorusu varsa o
    kullanılır; başka bir sözün "hangi iş?" sorusu yerini yenisine bırakır. `istek`: söz bir iş isteği → iş deftere
    "netleştirme bekliyor" olarak açılır (cevap o işin devamıdır, `followup_for`). `vazgec`: hangi işten vazgeçildiği
    belli değil (cevap işi kimliğiyle kapatır, `settle_answers` soruyu kapatır). `kanal`: the door the asked-about words came
    in by ("ses" | "qt" | "http"); it stays on the ledger item, so the follow-up turn (the answer to the question) runs
    under the STRICTER of its own door and this one: an HTTP request cannot continue under the voice's door (review S1).
    Dönüş: soru."""
    from core.mind import pending as _pending

    t = _now() if now is None else now
    text = str(text or "")
    q = None
    if vazgec:
        for old in _which_questions(_pending):
            if old.details.get("vazgec_sozu") == text and q is None:
                q = old
            else:
                _pending.resolve(old.id, "yeniden soruldu")
    if q is None:
        details = {"vazgec_sozu": text} if vazgec else {}
        q = _pending.open("netlestirme", about, details=details, ttl_sec=FOLLOWUP_SEC)
    else:
        q.about = about
    if istek:
        q.details["istek"] = text
        with _LOCK:
            _load()
            if not any(x.get("soru_id") == q.id for x in _ITEMS):
                item = {"id": _new_id(), "goal": text[:160], "created": t, "status": "netleştirme bekliyor",
                        "updated": t, "soru_id": q.id}
                if kanal:
                    item["kanal"] = str(kanal)
                _ITEMS.append(item)
                _trim()
                _save()
    return q


def settle_answers(anlam, closed: bool) -> None:
    """Eray'ın sözü Lucy'nin "hangi iş?" sorusunu cevapladıysa (anlam: ilgili) soru kapanır — sözün bir işi kapatıp
    kapatmadığı (`closed`) sonuçtur. İş isteği taşıyan soru `followup_for`'da kapanır (cevap o işin devamı). Ses ve
    yazılı yol aynı yerden geçer (değişiklikler uygulanırken; tur 7 R7-4)."""
    try:
        from core.mind import pending as _pending
    except ImportError:
        return
    for b in getattr(anlam, "bekleyen_sorular", ()):
        q = _pending.get(b.soru_id)
        if q is None or q.status != "acik" or not b.ilgili or "vazgec_sozu" not in q.details or "istek" in q.details:
            continue
        _pending.resolve(q.id, "vazgeçildi" if closed else "cevaplandı")


def _ago(sec: float) -> str:
    sec = max(0, int(sec))
    return "az önce" if sec < 90 else f"{sec // 60} dk önce"


def _goal_text(x: dict) -> str:
    """Bilinç satırında işin adı: asıl istek + (CT1 B5) Eray'ın sonradan eklediği sözler."""
    if not x.get("ekler"):
        return f"\"{x['goal'][:70]}\""
    return f"\"{str(x.get('ana') or x['goal'])[:70]}\" (Eray'ın ekleri: " + "; ".join(x["ekler"])[:90] + ")"


def _state_text(x: dict) -> str:
    if x["status"] == RUNNING:
        if x.get("kind") == "gorev":
            return "arka planda görev olarak sürüyor"
        return "kendi işin olarak şu an sürüyor" if x.get("kaynak") == "lucy" else "şu an çalışıyor"
    if x["status"] == STOPPED and x.get("neden"):
        return f"durduruldu — neden: {x['neden']}"
    if x["status"] == "başarısız" and x.get("last"):
        # a status word alone once made her retract real work: the line carries what her last report said happened
        return f"başarısız (son raporun: «{str(x['last'])[:110]}»)"
    return x["status"]


def prompt_line(now: float | None = None) -> str:
    """Bilinç bloğu satırı: açık işler (durum bildirimi, cümle değil)."""
    t = _now() if now is None else now
    with _LOCK:
        _load()
        items = list(reversed(_open_items(t)))[-3:]
        done = [x for x in _ITEMS if x["status"] == "yapıldı" and t - float(x["updated"]) <= 600][-2:]
    if not items and not done:
        return ""
    parts = [f"{_goal_text(x)} → {_state_text(x)} ({_ago(t - float(x['updated']))})" for x in items]
    parts += [f"\"{x['goal'][:50]}\" → " + ("yapıldı ama çalıştığı denenmedi/görülmedi" if x.get("denenmedi")
                                             else "yapıldı, doğrulandı") + f" ({_ago(t - float(x['updated']))})"
              for x in done]
    return ("- İşlerin (görev defteri): " + "; ".join(parts) + ". Açık işi unutma: Eray'ın şimdiki sözü onun devamı "
            "olabilir; bitirince ya da yapamazsan sonucu kendin söyle. Yapılmamış işi yapıldı gibi anlatma.")


def reset_for_tests(path: str | None = None) -> None:
    global STORE
    with _LOCK:
        _ITEMS.clear()
        _LOADED.update(v=True, unread=False, readonly=False)
        if path:
            STORE = Path(path)
