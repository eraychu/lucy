"""Varlığa göre özerklik — Lucy'nin kendi bilgisayar işi (Adım 4 S4.3; bayrak `ozerklik.enabled`, varsayılan KAPALI).

Lucy'nin iradesindeki (ADR-048, `core/mind/will`) bilgisayarda kalıcı iz bırakacak istekleri (`is_tanimi`; iç ses modeli
doldurur) görev motoruyla (`core/task_engine`) yürütür. Kendi iş parçacığı yoktur: `initiative` tick'i sürer. Yazar:
görev başlatma (görev motoru), iş defteri kalemi (`commitments.begin_own` / `finish_own`), isteğin durumu
(`will.note_started` / `note_finished`), etkinlik kaydı (`own_work`), yokluk günlüğü (Eray yokken biten iş).

KARAR (S4.3; K6: "uzakta" = `presence` `away`):
- bayrak kapalı ya da görev motoru (`task_engine.enabled`) ya da tek karar kapısı (`kirmizi_cizgi.v1`) kapalı → hiçbir
  kendi işi başlamaz (G-SEC; her araç çağrısı tek karar kapısından geçmeden Lucy kendi işine girişmez);
- Eray burada ve iş kabul edilmemiş → iş BAŞLAMAZ: istek öneri dürtüsünü zaten besliyor (`will` → `oneri`, ADR-048),
  Lucy önerir (ortak alan nezaketi, güvenlik değil). Eray kabul ettiyse iş başlar;
- Eray uzakta ve istek reddedilmemiş → istek şiddeti × olasılıklı OLGUNLAŞMA ("aklına gelir"): `p = 1 − exp(−k ·
  şiddet · dt)` (`urges` kalıbı; k persona `ic_dunya.ozerklik.k`, günlük kaymalı; dt son denemeden bu yana, en çok
  isteğin kendi sönme süresi). Olgun iş BAŞLAMAZ: Y1 hakemi (`core/mind/arbiter`, `el:kendi_isi:<id>`) "şimdi mi,
  başka bir şey mi" diye tartar ve seçerse `start` çağrılır (Y1 K15 revizyonu, ön-uçuş D1). Sayaç, kota, bekleme süresi
  yok (ADR-044): güçlü istek çabuk, zayıf istek belki hiç;
- reddedilmiş istek (K1) asla — Eray uzaktayken de; müzakere (koşul / pazarlık) sürerken de başlamaz.

AYRI PARÇALAR (Y1 "Yaşam motoru" K15 revizyonu: zar başlatmaz, olgunlaştırır; başlatma kararı hakemin — birleştirilmez):
- `candidates(now)` — saf, yan etkisiz aday listesi;
- `start(aday, now)` — görevi başlatır; `lucy(hedef, ref=istek)` yetkisi, iş defteri kalemi, etkinlik, isteğin durumu ve
  `OZERK_IS` olayı onundur. Acil durdurma (kill switch) açıkken hiçbir şey başlamaz;
- `tick(now, rng)` — tek periyodik giriş: `sweep`, kabul edilmiş işi başlatır (Eray'ın isteği; hakem dışı), Eray
  uzaktayken adayları olgunlaştırır; `ripe(now)` olgunları verir (salt okuma), `pass_over` olgunluğu bitirir;
- `durdur(mid, neden)` — hakem kendi işini bırakıp başka şeye geçti: görev iptali, ret DEĞİL (K1'e düşmez);
- `sweep(now)` — bitiş yolu (Y1 de çağırır): biten görevleri KANITLA (görev motorunun kendi aşaması; işçinin cümlesi
  değil) kapatır — iş defteri, istek (başarısız iş `vazgecti`, yapıldı sayılmaz), etkinlik, yokluk günlüğü.

ÇİZGİLER: görevin her araç çağrısı tek karar kapısından geçer (`core/task_engine/engine._tek_kapi` → `red_line(araç,
argümanlar, lucy_hedefi, ctx)`): K16 (Eray'ın eşyası), K8 (süreç durdurma), K7 (yükseltme), K22 (çekirdek) → `yapma`;
çizgi işi Eray uzaktayken `ertele` (dönüş raporu, K18). K17: Eray buradayken ekranda iz bırakan adım (gui / gezinme)
çalışmaz, bekler (`core/brain_exec._k17_bekle`; görev motoru adımı Eray uzaklaşınca yeniden dener); terminal / dosya / ağ
adımları sürer. "Bırak onu": Eray iş defteri kimliğiyle durdurur (ADR-049; `commitments.cancel` → `on_ledger_closed` →
görev iptali) ve bu bir rettir (K1): istek müzakereye düşer, Eray yokken yeniden yürütülmez.

Olay: `OZERK_IS` `{v, durum: basladi|bitti|beklemede|suruyor, gorev, is_id, will_id, hedef, sonuc, varlik}` —
`beklemede` yalnız görev motoru bir adımı gerçekten K17 nedeniyle beklettiyse (kanıt), `suruyor` o bekleyiş bitince.
Kalıcı durum burada tutulmaz: görevin kaydı görev motorunda, isteğin durumu `will`'de, kalem `commitments`'ta.
"""
from __future__ import annotations

import math
import random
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
_RNG = random.Random()
# bekleyen: K17'de beklediği görülen görevler (olay). olgun: Eray yokken "aklına gelen" kendi işleri (istek kimliği;
# Y1 K15 revizyonu, ön-uçuş D1) — başlatmaz, hakemin `el:kendi_isi:<id>` seçeneğine girdidir.
_S: dict = {"zar_at": 0.0, "engine": None, "bekleyen": set(), "olgun": set()}
OLGUN_OLAYI = "kendi_isi"   # hakemin olay kuyruğuna yazılan tür (aklında olgun bir kendi işi var)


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


def _katsayi() -> tuple[float, float]:
    """(k, dt üst sınırı): persona `ic_dunya.ozerklik.k` (günlük kaymalı) ve isteğin kendi sönme süresi
    (`ic_dunya.irade.istek_tau_sn`: seyrek çağrıda "bu istek ömrü içinde işe döner mi?"). Okunamazsa ateşleme yok."""
    try:
        from core.mind import urges

        p = urges.params()
        return float(p["ozerklik"]["k"]), float(p["irade"]["istek_tau_sn"])
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
        return 0.0, 0.0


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
        return None   # acil durdurma (kill switch) açıkken hiçbir kendi işi başlamaz (Y1 hakemi de buradan geçer)
    rid = str(aday.get("id") or "")
    t = _now(now)
    from core.mind import commitments, will
    from core.turn import provenance

    with _LOCK:
        d = next((c for c in candidates(t) if c["id"] == rid), None)
        if d is None:
            return None
        varlik = _varlik()
        if varlik != "away" and not d["kabul"]:
            return None   # Eray burada: kabul edilmemiş iş önerilir, başlamaz (öneri dürtüsü will'den; ADR-048)
        hedef = d["is_tanimi"]
        istek = hedef if d["metin"] in hedef else f"{hedef} — isteğim: «{d['metin']}»"
        yetki = replace(provenance.lucy(istek, ref=rid), varlik=varlik)
        # Y2 T4 (critic YÜKSEK 1): an own-space work (`kaynak` alan:*) gets its mission folder inside Lucy's own space,
        # so the work, its verification and its status live in one place. No folder → the work does not start
        # (never silently in LucyProjeleri: two homes for her works).
        ek: dict = {}
        if _alan_isi(d):
            from core.mind import own_fiils

            ws = own_fiils.mission_workspace(d["kaynak"], d["metin"], now=t)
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
            _iptal(mid)   # istek tam o an kapandı (yarış): görev geri alınır
            _klasoru_birak(ek)   # its own-space folder goes too (only while still empty)
            return None
        is_id = commitments.begin_own(hedef, gorev_id=mid, ref=rid, now=t)
        _etkinlik_basla(mid, hedef, d["metin"], is_id, rid)
    _yayinla("basladi", mid, is_id, rid, hedef, varlik=varlik)
    _log("info", f"kendi işime başladım ({mid}, Eray {varlik}): {hedef[:100]}")
    return mid


def _alan_isi(d: dict) -> bool:
    return str(d.get("kaynak") or "").startswith("alan:")


def _klasoru_birak(ek: dict) -> None:
    """The mission never started: the empty own-space folder made for it goes (only if still empty)."""
    if ek.get("workspace"):
        from core.mind import own_fiils

        own_fiils.discard_workspace(ek["workspace"])


# ---------------------------------------------------------------- 3. tick (kabul + olgunlaşma; Y1 K15 revizyonu, D1)
def _yasam_acik() -> bool:
    """Y1 sigortası `yasam.v1`: kapalıyken kendi işi olgunlaşmaz (kendiliğinden hiçbir şey). Okunamazsa kapalı."""
    try:
        from core import config

        return bool(config.get("yasam.v1"))
    except (ImportError, KeyError, ValueError, TypeError):
        _swallowed()
        return False


def tick(now: float | None = None, rng: random.Random | None = None) -> str | None:
    """`initiative` tick'i çağırır (tek periyodik özerklik girişi). (a) biten işleri kapatır (`sweep`); (b) Eray'ın
    kabul ettiği iş hemen başlar — hakemin dışında: Eray'ın isteğidir, kendiliğinden değil (`yasam.v1` kapalıyken de);
    (c) Eray uzaktayken her aday kendi şiddetiyle olasılıklı OLGUNLAŞIR (`1 − exp(−k · şiddet · dt)`, "aklına gelir")
    ama BAŞLAMAZ: olgun aday hakemin `el:kendi_isi:<id>` seçeneğidir ("şimdi mi, başka bir şey mi" hakemin kararı).
    Olgunluk aday listeden çıkınca, Eray dönünce, seçenek seçilince ya da tartılıp geçilince biter (yeniden
    olgunlaşabilir; sayaç yok). Olgun aday varken hakemin kuyruğuna `kendi_isi` olayı yazılır. Başlatılan görev ya da
    None (yalnız kabul yolu başlatır)."""
    if not enabled():
        return None
    t = _now(now)
    duyur = False
    with _LOCK:
        sweep(t)
        son, _S["zar_at"] = _S["zar_at"], t
        adaylar = candidates(t)
        _S["olgun"] &= {a["id"] for a in adaylar}   # listeden çıkan aday olgun kalmaz
        if not adaylar:
            return None
        kabul = [a for a in adaylar if a["kabul"]]
        if kabul:
            return start(kabul[0], t)   # Eray kabul etti: iş başlar
        if _varlik() != "away":
            _S["olgun"].clear()         # Eray burada: öneri yolu (will → `oneri` dürtüsü), iş başlamaz, olgun söner
            return None
        if not _yasam_acik():
            _S["olgun"].clear()
            return None
        k, tavan = _katsayi()
        dt = min(max(0.0, t - son), tavan) if son else 0.0
        if k > 0.0 and dt > 0.0:
            r = rng or _RNG
            for a in adaylar:   # güçlüden zayıfa; her istek kendi şiddetiyle (olgun olan yeniden atılmaz)
                if a["id"] not in _S["olgun"] and r.random() < 1.0 - math.exp(-k * a["guc"] * dt):
                    _S["olgun"].add(a["id"])
        duyur = bool(_S["olgun"])
    if duyur:
        _olay_bildir()
    return None


def ripe(now: float | None = None) -> list[dict]:
    """Olgun kendi işleri (salt okunur; `candidates` biçiminde, güçlüden zayıfa). Hakemin `el` reklamcısı okur."""
    with _LOCK:
        olgun = set(_S["olgun"])
    if not olgun:
        return []
    return [a for a in candidates(now) if a["id"] in olgun and not a["kabul"]]


def pass_over(rid: str = "") -> None:
    """Olgun kendi işi tartıldı, başka bir şey seçildi: olgunluk biter (yeniden olgunlaşabilir). Boş → hepsi."""
    with _LOCK:
        if rid:
            _S["olgun"].discard(str(rid))
        else:
            _S["olgun"].clear()


def _olay_bildir() -> None:
    try:
        from core.mind import arbiter

        arbiter.olay_bildir(OLGUN_OLAYI)
    except (ImportError, AttributeError):
        _swallowed()


def _on_karar(**payload) -> None:
    """`YASAM_KARAR`: olgun kendi işini tartan bir karar başka bir şey seçtiyse (ya da iş başlayamadıysa) olgunluk biter.
    Kararın tetikleri hakemin karar halkasından okunur (salt okuma)."""
    with _LOCK:
        if not _S["olgun"]:
            return
    secilen = str(payload.get("secenek") or "")
    if secilen.startswith("el:kendi_isi:"):
        pass_over()   # kendi işi seçildi (başladı ya da başlayamadı): olgun olanların hepsi bu kararda tartıldı
        return
    try:
        from core.mind import arbiter

        kayit = next((r for r in reversed(arbiter.son_kararlar(16)) if r.get("secilen") == secilen), None)
    except (ImportError, AttributeError):
        _swallowed()
        return
    if kayit is not None and OLGUN_OLAYI in (kayit.get("tetikler") or ()):
        pass_over()


def durdur(mid: str, neden: str = "") -> bool:
    """Hakem kendi işini bırakıp başka bir şeye geçti (Y1 D3): görev iptal edilir — bu bir ret DEĞİLDİR (istek
    müzakereye düşmez, `will.note_stopped` çağrılmaz). Kapanış kanıtla, bitiş yolundan (`sweep`: iş defteri, istek
    `vazgecti`, etkinlik, `OZERK_IS bitti`). Görev durdu mu."""
    mid = str(mid or "")
    if not mid:
        return False
    with _LOCK:
        durdu = _iptal(mid)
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
    """Bitiş yolu (Y1 hakemi de bunu çağırır): yürütülen her isteğin görevini yokla; bitenleri KANITLA kapat — iş
    defteri (`finish_own`), istek (`will.note_finished`), etkinlik, Eray yokken bittiyse yokluk günlüğü, `OZERK_IS
    bitti`. Süren görevin K17 bekleyişi kanıtla başlayınca / bitince `beklemede` / `suruyor`. Dönüş: kapatılan
    görevler."""
    with _LOCK:
        return _sweep(_now(now))[0]


def _iptal(mid: str) -> bool:
    try:
        return bool(_engine().cancel(mid))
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
        durdu = _iptal(mid)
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
        _S.update(zar_at=0.0, engine=None, bekleyen=set(), olgun=set())
        _RNG.seed("autonomy-test")


try:
    from core import bus as _bus

    _bus.subscribe(_bus.PRESENCE_CHANGED, _on_presence, module="autonomy")
    _bus.subscribe(_bus.YASAM_KARAR, _on_karar, module="autonomy")
except (ImportError, AttributeError, ValueError):
    pass
