"""Process tools (Step 5 T5): follow Lucy's own long commands, and see what started/exited on the machine.

- process_status / process_output (okuma): Lucy's own jobs from `core.proc_handles` (a long `run_powershell`
  hands back a job id instead of being killed at its wait).
- process_stop (komut): stops ONE of Lucy's own jobs by id (its whole tree). It takes no pid: arbitrary processes
  are closed with close_app (its own red-line branch). The red line gates each call as usual.
- recent_processes (okuma): the process ring (perception/process_ring, started at app startup by T11-lite).

New tools: `sira` in the T5 range (1400s), appended after the legacy slots so the golden prefix stays identical.
"""
from __future__ import annotations

import time

from core.arac.kayit import Arac

_BEYIN = frozenset({"beyin"})


def _sure(sn: float) -> str:
    sn = max(0.0, float(sn or 0))
    return f"{sn:.0f} sn" if sn < 120 else f"{sn / 60:.1f} dk"


def _satir(s: dict) -> str:
    durum = {"calisiyor": "ÇALIŞIYOR", "bitti": "BİTTİ", "durduruldu": "DURDURULDU",
             "acil_durduruldu": "ACİL DURDURULDU", "baslamadi": "BAŞLAMADI"}.get(s["durum"], s["durum"])
    parca = [f"[{s['id']}] {durum}", f"PID {s['pid']}" if s["pid"] else "", f"süre {_sure(s['sure_sn'])}"]
    if s["durum"] != "calisiyor" and s["cikis"] is not None:
        parca.append(f"çıkış kodu {s['cikis']}")
    if s["durum"] == "calisiyor" and len(s["agac"]) > 1:
        parca.append(f"ağaçta {len(s['agac'])} süreç")
    if s["neden"]:
        parca.append(f"neden: {s['neden']}")
    return " | ".join(p for p in parca if p) + f"\n    komut: {s['etiket']}"


def _onceki(jid: str, n: int = 1500) -> str:
    """Unknown id: a job from before a restart leaves only its logs (Q2: judge by time and the log, not by memory)."""
    from core import proc_handles

    log = proc_handles.previous_log(jid)
    if log is None:
        return f"BULUNAMADI: '{jid}' adında benim başlattığım bir iş yok."
    yas = _sure(time.time() - log["mtime"]) if log["mtime"] else "?"
    parts = [f"ÖNCEKİ OTURUM: '{jid}' yeniden başlamadan önce başlatılmış; artık izlemiyorum (durumu ve çıkış kodu "
             f"bilinmiyor, hâlâ çalışıyor olabilir). Kaydı en son {yas} önce yazıldı."]
    out, err = log["out"][-n:].strip(), log["err"][-max(200, n // 2):].strip()
    parts.append("[kayıttaki çıktı — son kısım]\n" + out if out else "[kayıtta çıktı yok]")
    if err:
        parts.append("[kayıttaki hata akışı — son kısım]\n" + err)
    return "\n".join(parts)


def _durum(args: dict, b) -> str:
    del b
    from core import proc_handles

    jid = str(args.get("id") or "").strip()
    if jid:
        job = proc_handles.get(jid)
        if job is None:
            return _onceki(jid)
        return _satir(job.summary())
    items = proc_handles.jobs()
    if not items:
        return "Benim başlattığım izlenen bir komut yok."
    items.sort(key=lambda j: (j.state != proc_handles.RUNNING, -j.started))
    return "\n".join(_satir(j.summary()) for j in items)


def _cikti(args: dict, b) -> str:
    del b
    from core import proc_handles

    jid = str(args.get("id") or "").strip()
    try:
        n = max(200, min(20000, int(args.get("max_chars") or 4000)))   # engineering limit (ADR-044): result size
    except (TypeError, ValueError):
        n = 4000
    job = proc_handles.get(jid) if jid else None
    if job is None:
        return _onceki(jid, n)
    out, err = job.tail("out", n), job.tail("err", n // 2)
    parts = [_satir(job.summary())]
    parts.append("[çıktı — son kısım]\n" + out.strip() if out.strip() else "[çıktı yok]")
    if err.strip():
        parts.append("[hata akışı — son kısım]\n" + err.strip())
    return "\n".join(parts)


def _durdur(args: dict, b) -> str:
    del b
    from core import proc_handles

    jid = str(args.get("id") or "").strip()
    job = proc_handles.get(jid) if jid else None
    if job is None:
        if proc_handles.previous_log(jid) is not None:
            return (f"İZLENMİYOR: '{jid}' yeniden başlamadan önceki oturumdan; elimde tutamağı yok, bu araç onu "
                    "durduramaz. Hâlâ çalışıyorsa close_app ile kapatılabilir.")
        return f"BULUNAMADI: '{jid}' adında benim başlattığım bir iş yok; başka süreçleri bu araç durdurmaz."
    if job.state != proc_handles.RUNNING:
        return f"ZATEN BİTMİŞ: {_satir(job.summary())}"
    stopped = job.stop("Lucy durdurdu")
    s = job.summary()
    if stopped and s["durum"] != proc_handles.RUNNING:
        return f"DURDURULDU: {_satir(s)}"
    return f"DOĞRULANAMADI: '{jid}' durdurulamadı.\n{_satir(s)}"


def _son_surecler(args: dict, b) -> str:
    del b
    from perception import process_ring

    try:
        n = max(1, min(200, int(args.get("n") or 30)))   # engineering limit (ADR-044): result size
    except (TypeError, ValueError):
        n = 30
    events = process_ring.recent_events(n)
    if not events:
        return "Süreç halkası boş (henüz kayıt yok ya da halka çalışmıyor)."
    now = time.time()
    lines = []
    for ev in events:
        ne = "açıldı" if ev.kind == "started" else "kapandı"
        lines.append(f"{_sure(now - ev.ts)} önce {ne}: {ev.name or '?'} (PID {ev.pid})"
                     + (f" — {ev.exe}" if ev.exe else ""))
    return "\n".join(lines)


_ID = {"type": "string", "description": "İşin kimliği (run_powershell'in verdiği, ör. 'P3')."}

ARACLAR = (
    Arac(
        ad='process_status',
        tarif=('Benim başlattığım uzun komutların (run_powershell arka plana devrettiyse) durumunu söyler: '
               'çalışıyor mu, bitti mi, çıkış kodu, süre. id verilmezse hepsini listeler. Yalnız okur.'),
        sema={'type': 'object', 'properties': {'id': _ID}},
        yurut=_durum,
        etki='okuma',
        aileler=('sistem', 'is_yonetimi'),
        kanallar=_BEYIN, grup='yerlesik', sira=1400,
    ),
    Arac(
        ad='process_output',
        tarif=('Benim başlattığım bir işin (ör. kurulum, derleme) şu ana kadarki çıktısının son kısmını okur. '
               'Bir işin bittiğini söylemeden önce çıkış kodunu ve çıktısını buradan doğrula.'),
        sema={'type': 'object',
              'properties': {'id': _ID,
                             'max_chars': {'type': 'integer', 'description': 'En fazla kaç karakter (varsayılan 4000).'}},
              'required': ['id']},
        yurut=_cikti,
        etki='okuma',
        aileler=('sistem', 'is_yonetimi'),
        kanallar=_BEYIN, grup='yerlesik', sira=1410,
    ),
    Arac(
        ad='process_stop',
        tarif=('Benim başlattığım bir işi (id ile) tüm alt süreçleriyle birlikte durdurur. Yalnız kendi işlerim; '
               'başka bir uygulamayı kapatmak için close_app kullan.'),
        sema={'type': 'object', 'properties': {'id': _ID}, 'required': ['id']},
        yurut=_durdur,
        etki='komut',
        aileler=('sistem', 'is_yonetimi'),
        kanallar=_BEYIN, grup='yerlesik', sira=1420,
    ),
    Arac(
        ad='recent_processes',
        tarif=('Bilgisayarda az önce hangi programların açılıp kapandığını (süreç halkası) listeler: ad, PID, ne '
               'kadar önce. "Az önce ne açıldı?" gibi sorular için. Yalnız okur.'),
        sema={'type': 'object',
              'properties': {'n': {'type': 'integer', 'description': 'Kaç olay (varsayılan 30).'}}},
        yurut=_son_surecler,
        etki='okuma',
        aileler=('sistem',),
        kanallar=_BEYIN, grup='yerlesik', sira=1430,
    ),
)
