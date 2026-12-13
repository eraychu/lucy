"""Lucy's own computer work (step 4 S4.3; flag `ozerklik.enabled`, G-SEC) — one mind (ADR-065).

Her own goals are HER decision: the life loop (`core/mind/self_loop`, decision `is`) states the goal, its success
criterion, the first step and the notebook page it belongs to; `own_goal` records it in her will ledger
(`will.desire`, source `alan:eser`: the mission folder lives in her own space) and starts it through the task engine
(`core/task_engine`: mission store, verifiers, backlog review, budget pause all stay). `drop_page` stops the job of a
page when SHE says so. A running job of hers is never cancelled because her attention moved elsewhere (the M60 bug of
the deleted arbiter); only her `birak`, Eray ("bırak onu": `commitments.cancel` -> `on_ledger_closed`, a refusal, K1)
or the kill switch stop it. No dice, ripening or counters live here any more.

Writer of: mission start (task engine), the ledger item (`commitments.begin_own` / `finish_own`), the wish's state
(`will.note_started` / `note_finished`), the activity record (`own_work`), the absence log (a job that finished while
Eray was away). No thread of its own: the initiative tick drives `tick` (closing on evidence, a job Eray accepted).

GATES:
- flag off, task engine off or the single decision gate (`kirmizi_cizgi.v1`) off -> nothing starts (G-SEC: every tool
  call of a job passes the single decision gate);
- kill switch on -> nothing starts;
- a refused wish (K1) never runs, also while Eray is away;
- Eray here and a shared-space job he has not accepted -> does not start (courtesy of the shared space); her own
  space (`alan:*`) never waits for him (Eray 2026-11-28).

LINES: every tool call of a job goes through the single decision gate (`core/task_engine/engine._tek_kapi` ->
`red_line`); K17: while Eray is here a step that leaves a trace on screen (gui / navigation) waits
(`core/brain_exec._k17_bekle`); terminal / file / network steps continue.

Event: `OZERK_IS` `{v, durum: basladi|bitti|beklemede|suruyor, gorev, is_id, will_id, hedef, sonuc, varlik}` —
`beklemede` only when the engine really parked a step for K17 (evidence), `suruyor` when that wait ended.
No durable state here: the mission record is the engine's, the wish's state `will`'s, the item `commitments`'.
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import replace
from typing import Any

from core.jarvis_log import swallowed as _swallowed

ETKINLIK = "own_work"                # core/activity/registry türü
KANIT_KAYNAGI = "core.task_engine"   # etkinliğin kanıt kaynağı: görev motorunun görev kaydı
_ADAY_DURUMLARI = ("acik", "onerildi", "ertelendi", "kabul")
_MOTOR_HATALARI = (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError)

_LOCK = threading.RLock()
# bekleyen: missions seen parked for K17 (event).
_S: dict = {"engine": None, "bekleyen": set()}
KAYNAK = "alan:eser"     # will source of her own goals: the mission folder lives in her own space (`own_works`)
_HEDEF_MAX = 900         # engineering: the goal text handed to the planner


def _now(now: float | None) -> float:
    return time.time() if now is None else float(now)


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "ozerklik", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


# ---------------------------------------------------------------- bayrak, motor, varlık
def enabled() -> bool:
    """G-SEC: `ozerklik.enabled` VE `task_engine.enabled` VE `kirmizi_cizgi.v1`. Biri kapalıysa kendi işi yok."""
    try:
        from core import config

        if not bool(config.get("ozerklik.enabled")):
            return False
        from core import task_engine

        return task_engine.enabled() and task_engine.tek_karar()
    except (ImportError, KeyError, ValueError):
        return False


def set_engine(engine: Any) -> Any:
    """Görev motoru (S5 bağlantısı / testler); None → süreç tekili (`core.task_engine.engine.get()`). Öncekini döndürür."""
    with _LOCK:
        prev, _S["engine"] = _S["engine"], engine
    return prev


def _engine() -> Any:
    e = _S["engine"]
    if e is None:
        from core.task_engine import engine as te

        e = te.get()
    return e


def _varlik() -> str:
    """Varlık otoritesinin durumu (`present` | `idle` | `away`); okunamazsa `present` (Eray burada sayılır: öneri yolu)."""
    try:
        from core import presence

        return "away" if presence.is_away() else str(presence.state() or "present")
    except ImportError:
        return "present"


def _acil_durdurma() -> bool:
    """Acil durdurma (kill switch) açık mı. Okunamazsa açık sayılır (fail-closed: kendi işi başlamaz)."""
    try:
        from soul.safety_shield import is_killed

        return bool(is_killed())
    except ImportError:
        return True


# ---------------------------------------------------------------- 1. adaylar (saf)
def candidates(now: float | None = None) -> list[dict]:
    """Yürütülebilecek kendi işleri — YAN ETKİSİZ (`will.work_view` salt okunurdur). İş tarifi dolu, reddedilmemiş (K1),
    müzakerede olmayan, henüz yürütülmeyen istekler; `kabul` = Eray kabul etti (`may_pursue`). Güçlüden zayıfa.
    Bayrak kapalıyken boş."""
    if not enabled():
        return []
    from core.mind import will

    out = []
    for d in will.work_view(now):
        if d.get("reddedildi") or d.get("durum") not in _ADAY_DURUMLARI:
            continue
        out.append({"id": str(d["id"]), "metin": str(d["metin"]), "is_tanimi": str(d["is_tanimi"]),
                    "guc": float(d["guc"]), "durum": str(d["durum"]), "kabul": bool(d.get("kabul")),
                    "kaynak": str(d.get("kaynak") or "")})
    return out


# ---------------------------------------------------------------- 2. başlatma
def start(aday: dict, now: float | None = None) -> str | None:
    """Kendi işini başlat. Aday TAZE denetlenir (bayat aday, reddedilmiş istek, Eray buradayken kabulsüz iş → None).
    Görev `lucy_hedefi` yetkisiyle (`ref` = istek kimliği, başlangıç varlığı) arka planda koşar. Dönüş: görev kimliği."""
    if not enabled() or not isinstance(aday, dict) or _acil_durdurma():
        return None   # acil durdurma (kill switch) açıkken hiçbir kendi işi başlamaz
    rid = str(aday.get("id") or "")
    t = _now(now)
    from core.mind import commitments, will
    from core.turn import provenance

    with _LOCK:
        d = next((c for c in candidates(t) if c["id"] == rid), None)
        if d is None:
            return None
        varlik = _varlik()
        if varlik != "away" and not d["kabul"] and not _alan_isi(d):
            return None   # Eray burada: kabul edilmemiş iş önerilir, başlamaz (öneri dürtüsü will'den; ADR-048)
        # An own-space work (`alan:*`) never waits for Eray: her own folder is not the shared space (Eray 2026-11-28).
        hedef = d["is_tanimi"]
        istek = hedef if d["metin"] in hedef else f"{hedef} — isteğim: «{d['metin']}»"
        yetki = replace(provenance.lucy(istek, ref=rid), varlik=varlik)
        # SHOULD-3 (review W2-4): started from a look that carried outside content (`self_act._iz_kutusu` traced it into this
        # thread's box)? Her goal words may have come from it, so the goal does not "cover" a target later: the mission's
        # authority text is empty (the engine hands the trace on in `koken`), and a send / path taken from that text goes to
        # the judge. A look without outside content is untouched.
        iz = provenance.handoff()
        if iz.get("icerik") or iz.get("opak"):
            yetki = replace(yetki, istek="")
        # Y2 T4 (critic YÜKSEK 1): an own-space work (`kaynak` alan:*) gets its mission folder inside Lucy's own space,
        # so the work, its verification and its status live in one place. No folder → the work does not start
        # (never silently in LucyProjeleri: two homes for her works).
        ek: dict = {}
        if _alan_isi(d):
            from core.mind import own_works

            ws = own_works.mission_workspace(d["kaynak"], d["metin"], now=t)
            if not ws:
                return None
            ek["workspace"] = ws
        try:
            m = _engine().start(hedef, task_id="", background=True, yetki=yetki, **ek)
        except _MOTOR_HATALARI as exc:
            _log("warning", f"kendi işim başlatılamadı ({type(exc).__name__}): {hedef[:80]}")
            _klasoru_birak(ek)
            return None
        mid = str(getattr(m, "id", "") or "")
        if not mid:
            _klasoru_birak(ek)
            return None
        if not will.note_started(rid, mid, now=t):
            _iptal(mid, "istek aynı anda kapandı (yarış)")   # istek tam o an kapandı (yarış): görev geri alınır
            _klasoru_birak(ek)   # its own-space folder goes too (only while still empty)
            return None
        is_id = commitments.begin_own(hedef, gorev_id=mid, ref=rid, now=t)
        _etkinlik_basla(mid, hedef, d["metin"], is_id, rid)
    _yayinla("basladi", mid, is_id, rid, hedef, varlik=varlik)
    _log("info", f"kendi işime başladım ({mid}, Eray {varlik}): {hedef[:100]}")
    return mid


def _alan_isi(d: dict) -> bool:
    return str(d.get("kaynak") or "").startswith("alan:")


def _bos_klasor(m: Any) -> None:
    """Remove the mission's own-space folder only if it is still empty (never anything with content)."""
    ws = str(getattr(m, "workspace", "") or "")
    if ws:
        _klasoru_birak({"workspace": ws})


def _klasoru_birak(ek: dict) -> None:
    """The mission never started: the empty own-space folder made for it goes (only if still empty)."""
    if ek.get("workspace"):
        from core.mind import own_works

        own_works.discard_workspace(ek["workspace"])


# ---------------------------------------------------------------- 3. tick (closing + Eray's accepted job)


def tick(now: float | None = None) -> str | None:
    """The initiative tick: (a) finished jobs close on evidence (`sweep`); (b) a job Eray accepted starts — his request,
    not a spontaneous one. Returns the started mission or None."""
    if not enabled():
        return None
    t = _now(now)
    with _LOCK:
        sweep(t)
        kabul = [a for a in candidates(t) if a["kabul"]]
        if kabul:
            return start(kabul[0], t)
    return None


# ---------------------------------------------------------------- 4. her own goal (life loop decision `is`)
def _norm(text: object) -> str:
    return " ".join(str(text or "").split()).casefold()


def page_of(rec: dict) -> str:
    """The notebook page of a running own job (her goals are recorded under their page name), else ""."""
    return str(rec.get("metin") or "") if str(rec.get("kaynak") or "") == KAYNAK else ""


def _running_for(sayfa: str) -> dict | None:
    from core.mind import will

    key = _norm(sayfa)
    return next((r for r in will.running_work() if _norm(page_of(r)) == key and key), None)


def _yarim_kalan(sayfa: str) -> tuple[Any, bool]:
    """(mission, still running) of her unfinished own mission of this same wish (page): a closed wish record of the
    page whose mission is cut (`yarıda_kaldı`) or paused without a thread - or was resumed meanwhile (the backlog
    review) and runs - and the mission's own authority points back at that record. (None, False) if none."""
    from core.mind import will

    for rec in will.past_work(sayfa, KAYNAK):
        mid = str(rec.get("gorev") or "")
        m = _gorev(mid)
        yetki = getattr(m, "yetki", None)
        if m is None or str(getattr(yetki, "ref", "") or "") != str(rec.get("id") or ""):
            continue
        if _suruyor(mid, m):
            return m, True
        if getattr(m, "phase", "") in ("yarıda_kaldı", "duraklatıldı", "onay_bekliyor"):
            return m, False   # onay_bekliyor: her own job parked on an approval (resume_own releases it): no copy mission
    return None, False


def _surdur(m: Any) -> bool:
    try:
        from core.task_engine import hooks

        return bool(hooks.resume_own(m))
    except (ImportError, ValueError, OSError, RuntimeError):
        _swallowed()
        return False


def _kaldigi_yerden(sayfa: str, d: dict, m: Any, now: float | None) -> tuple[bool, str]:
    """Resume her unfinished mission of this page under the wish just re-born (`d`): the wish runs again, her ledger
    and activity reopen on the same mission. No copy mission."""
    from core.mind import commitments, will

    mid, rid, t = str(m.id), str(d["id"]), _now(now)
    with _LOCK:
        if not will.note_started(rid, mid, now=t):
            return False, "isteğin yeniden açılamadı"
        if not _surdur(m):
            will.note_finished(rid, "yeniden başlatılamadı", now=t, yapildi=False)
            return False, f"yarım kalan işin ({mid}) yeniden başlatılamadı"
        hedef = str(getattr(m, "goal", "") or d.get("is_tanimi") or sayfa)
        is_id = commitments.begin_own(hedef, gorev_id=mid, ref=rid, now=t)
        _etkinlik_basla(mid, hedef, d["metin"], is_id, rid)
    _yayinla("basladi", mid, is_id, rid, hedef)
    _log("info", f"yarım kalan kendi işimi sürdürüyorum ({mid}): {hedef[:100]}")
    return True, f"kaldığın yerden sürdürdün ({mid})"


def own_goal(sayfa: str, ne: str, olcut: str = "", ilk_adim: str = "", now: float | None = None) -> tuple[bool, str]:
    """Her decision `is basla|surdur`: start (or resume) the job of notebook page `sayfa`. She states what (`ne`), how
    she will know it is done (`olcut`) and the first step (`ilk_adim`); the planner gets them with the page's own
    record (why she wants it, what she tried, what did not work). A job of that page already running keeps running.
    Returns (started, honest reason in Turkish)."""
    sayfa, ne = " ".join(str(sayfa or "").split())[:120], " ".join(str(ne or "").split())
    if not sayfa or not ne:
        return False, "işin adı ya da ne yapacağın boştu"
    if not enabled():
        return False, "kendi bilgisayar işlerin (özerklik / görev motoru) şu an kapalı"
    if _acil_durdurma():
        return False, "acil durdurma açık"
    cur = _running_for(sayfa)
    if cur is not None:
        return False, f"bu işin zaten sürüyor ({cur.get('gorev')})"
    from core.mind import notebook, will

    sayfa_kaydi = ""
    try:
        sayfa_kaydi = notebook.oku(sayfa)
    except (OSError, ValueError, TypeError):
        _swallowed()
    parts = [ne]
    if olcut:
        parts.append(f"Başarı ölçütü: {' '.join(str(olcut).split())}")
    if ilk_adim:
        parts.append(f"İlk adım: {' '.join(str(ilk_adim).split())}")
    if sayfa_kaydi and not sayfa_kaydi.startswith(("DEFTERDE YOK", "DEFTER OKUNAMADI")):
        parts.append(f"Defterimdeki sayfası «{sayfa}» (neden istediğim, önceki denemeler):\n{sayfa_kaydi[:1500]}")
    hedef = "\n".join(parts)[:_HEDEF_MAX * 3]
    d = will.desire(sayfa, 1.0, kaynak=KAYNAK, is_tanimi=hedef[:_HEDEF_MAX], now=now)
    if not d:
        return False, "isteğin kaydedilemedi"
    if d.get("reddedildi"):
        return False, "Eray bu işi reddetmişti; o kabul etmeden yürütmezsin"
    yarim, canli = _yarim_kalan(sayfa)
    if yarim is not None and canli:   # resumed meanwhile: the re-born wish follows that mission (closed on evidence)
        will.note_started(str(d["id"]), str(yarim.id), now=now)
        return False, f"bu işin zaten sürüyor ({yarim.id})"
    if yarim is not None:
        return _kaldigi_yerden(sayfa, d, yarim, now)
    mid = start({"id": str(d["id"])}, now)
    if not mid:
        return False, "görev başlatılamadı (kendi alanın kapalı ya da görev motoru kabul etmedi)"
    return True, f"başladın ({mid})"


_SONUC_BAKIS_SN = 2 * 86400.0   # engineering: how far back a finished own job still waits for her own look


def unjudged_results(now: float | None = None) -> list[str]:
    """Her own jobs that ended but whose result she has not looked at and judged yet (2026-11-29: "done" meant "a
    file exists"). A job counts as judged once she wrote on its notebook page after it ended. Facts for her snapshot:
    the page, how it ended, where its folder is."""
    t = _now(now)
    from core.mind import notebook, will

    try:
        sayfalar = {_norm(p.get("baslik")): float(p.get("mtime") or 0.0) for p in notebook.sayfalar()}
    except (OSError, ValueError, TypeError):
        _swallowed()
        sayfalar = {}
    out, seen = [], set()
    for rec in will.closed_work(KAYNAK, t - _SONUC_BAKIS_SN):
        sayfa, mid = str(rec.get("metin") or ""), str(rec.get("gorev") or "")
        if _norm(sayfa) in seen:
            continue
        seen.add(_norm(sayfa))
        bitis = float(rec.get("son") or 0.0)
        if sayfalar.get(_norm(sayfa), 0.0) >= bitis:
            continue   # she wrote on its page after it ended: judged
        m = _gorev(mid)
        ws = str(getattr(m, "workspace", "") or "")
        yer = ""
        if ws:
            try:
                from core import own_space

                kok = own_space.root()
                yer = os.path.relpath(ws, kok).replace("\\", "/") if kok is not None else ws
            except (ImportError, ValueError, OSError):
                yer = ws
        nasil = str(rec.get("kapanis") or getattr(m, "phase", "") or "bitti")[:120]
        out.append(f"Biten kendi işin «{sayfa}» ({mid}: {nasil}): sonucuna henüz kendin bakıp karar vermedin"
                   + (f"; klasörü kendi alanında «{yer}»" if yer else "") + ".")
    return out[:4]


def drop_page(sayfa: str, neden: str = "") -> tuple[bool, str]:
    """Her decision `is birak`: stop the running job of page `sayfa` (not a refusal: the wish does not fall into
    negotiation)."""
    cur = _running_for(sayfa)
    if cur is None:
        return False, "o sayfaya ait yürüyen bir işin yoktu"
    mid = str(cur.get("gorev") or "")
    return (True, f"bıraktın ({mid})") if durdur(mid, neden or "kendi kararım") else (False, "iş durdurulamadı")


def durdur(mid: str, neden: str = "") -> bool:
    """Lucy stops her own job by her own decision (`drop_page`): the mission is cancelled — NOT a refusal (the wish
    does not fall into negotiation, `will.note_stopped` is not called). Closing on evidence through `sweep` (ledger,
    wish `vazgecti`, activity, `OZERK_IS bitti`). Did the mission stop."""
    mid = str(mid or "")
    if not mid:
        return False
    with _LOCK:
        durdu = _iptal(mid, f"Lucy kendi işini bıraktı: {str(neden or 'başka bir şeye geçti')[:120]}")
        sweep()
    _log("info", f"kendi işimi bıraktım ({mid}): {str(neden or '')[:120]}")
    return durdu


# ---------------------------------------------------------------- bitiş (kanıtla), varlık, "bırak"
def _gorev(mid: str) -> Any:
    try:
        return _engine().get(mid) if mid else None
    except _MOTOR_HATALARI:
        _swallowed()
        return None


def mission(mid: str) -> Any:
    """The engine's record of mission `mid` (read-only view for own-space status; None if unknown)."""
    return _gorev(str(mid or ""))


def _suruyor(mid: str, m: Any) -> bool:
    """Görev gerçekten sürüyor mu (kanıt: görev motorunun kaydı). Kalıcı onay bekleyişi (F12/K18) sürmek değildir.
    Gerçek motorda görevin bu süreçte canlı bir iş parçacığı olmalı (yeniden başlatmadan kalan kayıt sürmüyor)."""
    if m is None or not getattr(m, "active", False):
        return False
    if getattr(m, "phase", "") == "onay_bekliyor" and getattr(m, "bekleyen_onaylar", None):
        return False
    threads = getattr(_engine(), "_threads", None)
    if isinstance(threads, dict):
        th = threads.get(mid)
        return th is not None and th.is_alive()
    return True   # iş parçacığı kaydı tutmayan (enjekte) motor: görevin aşaması kanıttır


def _sonuc(m: Any) -> tuple[str, str, bool | None]:
    """(sonuç metni, iş defteri durumu, başarı) — görevin kanıtlı aşamasından."""
    if m is None:
        return "görev kaydı bulunamadı", "başarısız", False
    phase = str(getattr(m, "phase", "") or "")
    if phase == "tamamlandı":
        return f"bitti, doğrulandı: {getattr(m, 'summary', '') or 'ölçütler geçti'}", "yapıldı", True
    if phase == "başarısız":
        return f"başarısız: {getattr(m, 'failure_reason', '') or 'bilinmeyen neden'}", "başarısız", False
    if phase == "vazgeçildi":
        return "durduruldu", "durduruldu", None
    if phase == "onay_bekliyor":
        return "bir kısmı Eray'ın onayını bekliyor (kendiliğinden yeniden başlamaz)", "açık", None
    return "yarıda kaldı", "durduruldu", None


def _yokken(m: Any, t: float) -> bool:
    """İş Eray yokken mi bitti: Eray şu an uzakta ya da bitiş anı bu sürecin gördüğü son yoklukta (dönüş anı)."""
    if _varlik() == "away":
        return True
    try:
        from core.presence import absence

        return bool(absence.fired_while_away(getattr(m, "updated", None) or t))
    except (ImportError, AttributeError):
        return False


def _yokluk_kaydi(rec: dict, m: Any, sonuc: str, basarili: bool | None, t: float) -> None:
    """S4.4: Eray yokken biten iş yokluk günlüğüne — somut çıktı + doğrulama kanıtı varsa `lucy_eseri` (kendi eseri),
    yoksa `is_sonucu`."""
    from core.presence import absence

    mid = str(rec.get("gorev") or "")
    phase = str(getattr(m, "phase", "") or "kayıp")
    hedef = str(rec.get("is_tanimi") or rec.get("metin") or "")
    ozet = f"Kendi isteğimle ({rec.get('metin', '')}): {hedef} — {sonuc}"
    kanit = [f"{e.get('check')}: {e.get('detail')}" for e in (getattr(m, "evidence", None) or [])
             if isinstance(e, dict) and e.get("ok") is True][-6:]
    ws = str(getattr(m, "workspace", "") or "")
    at = getattr(m, "updated", None)
    at = float(at) if isinstance(at, (int, float)) else t
    try:
        if phase == "tamamlandı" and ws and kanit:
            absence.record("lucy_eseri", ozet, kanit=kanit, ref=ws, now=at, basarili=True)
        else:
            absence.record("is_sonucu", ozet, kanit=[f"görev {mid}: {phase}"], ref=mid, now=at, basarili=basarili)
    except (ValueError, OSError, TypeError):
        _swallowed()


def _bitir(rec: dict, m: Any, t: float) -> None:
    from core.mind import commitments, will

    mid, rid = str(rec.get("gorev") or ""), str(rec.get("id") or "")
    sonuc, defter, basarili = _sonuc(m)
    item = commitments.own_job(mid)
    is_id = str((item or {}).get("id") or "")
    if is_id:
        commitments.finish_own(is_id, defter, last=sonuc, now=t)
    # Başarısız / süresi dolmuş / yarıda kalmış / iptal edilmiş iş istek için YAPILMADI: `vazgecti` ile kapanır. Kalıcı
    # onay bekleyişi (F12/K18) Lucy'nin yapabileceği kadarı bitmiş iştir (kalanı Eray'ın kararı): `yapildi`.
    phase = str(getattr(m, "phase", "") or "") if m is not None else ""
    will.note_finished(rid, sonuc, now=t, yapildi=phase in ("tamamlandı", "onay_bekliyor"))
    _S["bekleyen"].discard(mid)
    _etkinlik_bitir(mid, phase or "kayıp")
    if phase not in ("tamamlandı", "onay_bekliyor", "yarıda_kaldı", "duraklatıldı"):
        _bos_klasor(m)   # a job that ended with nothing in its folder leaves no numbered empty folder behind
    if phase != "onay_bekliyor":   # the matter is settled (done / failed / dropped): its approval questions are no news
        try:
            from core.presence import absence

            absence.resolve([rid, mid], neden=defter, now=t)
        except (ImportError, AttributeError, ValueError, TypeError, OSError):
            _swallowed()
    if _yokken(m, t):
        _yokluk_kaydi(rec, m, sonuc, basarili, t)
    _yayinla("bitti", mid, is_id, rid, rec.get("is_tanimi") or rec.get("metin"), sonuc=sonuc)
    _log("info", f"kendi işim bitti ({mid}): {sonuc[:120]}")


def _gorsel_bekliyor(m: Any) -> bool:
    """Görev ŞU AN K17 yüzünden bekliyor mu — kanıt: görev motoru görevi duraklattı ve nedeni görsel adım bekleyişi."""
    if m is None or getattr(m, "phase", "") != "duraklatıldı":
        return False
    from core.brain_exec import GORSEL_BEKLIYOR   # tek kaynak (görev motorunun duraklatma nedeni bu metinden)

    hist = getattr(m, "history", None) or []
    son = hist[-1] if hist and isinstance(hist[-1], dict) else {}
    return GORSEL_BEKLIYOR in str(son.get("reason") or "")


def _bekleme_olayi(rec: dict, mid: str, m: Any) -> str:
    """K17 bekleyişi kanıtla başladıysa `beklemede`, bittiyse `suruyor` yayınlanır (aynı durum iki kez değil)."""
    simdi, once = _gorsel_bekliyor(m), mid in _S["bekleyen"]
    if simdi == once:
        return ""
    durum = "beklemede" if simdi else "suruyor"
    (_S["bekleyen"].add if simdi else _S["bekleyen"].discard)(mid)
    try:
        from core.mind import commitments

        is_id = str((commitments.own_job(mid) or {}).get("id") or "")
    except ImportError:
        is_id = ""
    _yayinla(durum, mid, is_id, str(rec.get("id") or ""), rec.get("is_tanimi") or rec.get("metin"),
             sonuc="Eray burada; görsel adım bekliyor (K17)" if simdi else "görsel adım yeniden deneniyor")
    return durum


def _sweep(t: float) -> tuple[list[str], list[str]]:
    from core.mind import will

    done, olay = [], []
    for rec in will.running_work():
        mid = str(rec.get("gorev") or "")
        m = _gorev(mid)
        if _suruyor(mid, m):
            if _bekleme_olayi(rec, mid, m):
                olay.append(mid)
            continue
        _bitir(rec, m, t)
        done.append(mid)
    return done, olay


def sweep(now: float | None = None) -> list[str]:
    """Bitiş yolu: yürütülen her isteğin görevini yokla; bitenleri KANITLA kapat — iş
    defteri (`finish_own`), istek (`will.note_finished`), etkinlik, Eray yokken bittiyse yokluk günlüğü, `OZERK_IS
    bitti`. Süren görevin K17 bekleyişi kanıtla başlayınca / bitince `beklemede` / `suruyor`. Dönüş: kapatılan
    görevler."""
    with _LOCK:
        return _sweep(_now(now))[0]


def _iptal(mid: str, neden: str = "") -> bool:
    try:
        return bool(_engine().cancel(mid, neden))
    except _MOTOR_HATALARI:
        _swallowed()
        return False


def on_ledger_closed(item: dict) -> bool:
    """Eray Lucy'nin kendi işini iş defteri KİMLİĞİYLE kapattı ("bırak onu"; ADR-049): görev durur ve bu bir rettir (K1 —
    istek müzakereye düşer, Eray yokken yeniden yürütülmez). Bayraktan bağımsız (durdurmak güvenli yön). Görev durdu mu."""
    if not isinstance(item, dict):
        return False
    mid, rid = str(item.get("gorev_id") or ""), str(item.get("ref") or "")
    if not mid:
        return False
    from core.mind import will

    with _LOCK:
        durdu = _iptal(mid, "Eray durdurdu (iş defterini kapattı)")
        if rid:
            will.note_stopped(rid)
        _S["bekleyen"].discard(mid)
        _etkinlik_bitir(mid, "Eray durdurdu")
    _yayinla("bitti", mid, str(item.get("id") or ""), rid, item.get("goal"), sonuc="Eray durdurdu")
    _log("info", f"Eray kendi işimi durdurdu ({mid})")
    return durdu


def on_presence_change(old: str, new: str, now: float | None = None) -> list[str]:
    """Varlık değişti (`PRESENCE_CHANGED`) — yokluk sınırı geçilince hemen bir süpürme (`sweep`): Eray yokken biten
    işler dönüş raporundan önce yokluk günlüğüne kapatılır. K17 kararı her araç çağrısında varlık otoritesinden taze
    verilir (`brain_exec._k17_bekle`); `OZERK_IS beklemede` YALNIZ görev motoru bir adımı gerçekten K17 nedeniyle
    beklettiyse (kanıt), `suruyor` bekleyiş bitince yayınlanır — varlık değişti diye bekleme iddiası yok. Dönüş: bu
    süpürmede bekleme olayı yayınlanan görevler."""
    if not enabled() or (old == "away") == (new == "away"):
        return []
    with _LOCK:
        return _sweep(_now(now))[1]


def _on_presence(**payload) -> None:
    at = payload.get("at")
    on_presence_change(str(payload.get("old") or ""), str(payload.get("new") or ""),
                       now=float(at) if isinstance(at, (int, float)) else None)


# ---------------------------------------------------------------- etkinlik ve olay
def _etkinlik_basla(mid: str, hedef: str, metin: str, is_id: str, rid: str) -> None:
    """Etkinlik kanıtla başlar: görev motorunun görev kaydı; kanıt bayatlayınca kaynağına sorulur (`_suruyor`)."""
    try:
        from core import activity

        activity.start(ETKINLIK, key=f"ozerk:{mid}", origin="self", evidence_source=KANIT_KAYNAGI,
                       evidence_detail=f"{mid} görev motorunda başladı", goal=hedef, why=f"kendi isteğim: {metin}",
                       label=f"Kendi isteğimle bilgisayarda bir iş yapıyorum: {hedef[:80]}",
                       resources={"gorev_id": mid, "is_id": is_id, "will_id": rid},
                       probe=lambda: _suruyor(mid, _gorev(mid)))
    except (ImportError, OSError, ValueError, TypeError, RuntimeError):
        _swallowed()


def _etkinlik_bitir(mid: str, sonuc: str) -> None:
    try:
        from core import activity

        activity.end(f"ozerk:{mid}", outcome=sonuc)
    except (ImportError, OSError, ValueError, TypeError, RuntimeError):
        _swallowed()


def _yayinla(durum: str, mid: str, is_id: str, rid: str, hedef: Any, sonuc: str = "", varlik: str = "") -> None:
    try:
        from core import bus

        bus.publish(bus.OZERK_IS, v=1, durum=durum, gorev=mid, is_id=is_id, will_id=rid,
                    hedef=str(hedef or "")[:160], sonuc=str(sonuc or "")[:200], varlik=varlik or _varlik())
    except (ImportError, AttributeError, ValueError):
        _swallowed()


# ---------------------------------------------------------------- teşhis / test
def describe(now: float | None = None) -> dict:
    """debugPanel / teşhis: bayrak, adaylar, yürütülen işler."""
    from core.mind import will

    return {"acik": enabled(), "adaylar": candidates(now), "suren": [r.get("gorev") for r in will.running_work()]}


def reset_for_tests() -> None:
    with _LOCK:
        _S.update(engine=None, bekleyen=set())


try:
    from core import bus as _bus

    _bus.subscribe(_bus.PRESENCE_CHANGED, _on_presence, module="autonomy")
except (ImportError, AttributeError, ValueError):
    pass
