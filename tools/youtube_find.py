"""YouTube adayları — araç SEÇMEZ, Lucy anlamla seçer (ADR-043 plan §6B).

Kök neden (canlı test 2026-11-19 20:41): "Elraenn GTA 6 videosu aç" → eski `open_youtube_latest`, STT'nin yazımıyla
("Elrenin") alaka sıralamasındaki ilk sonucu açtı: başka bir kanaldan eski fragman klibi. "En son" diyordu ama alaka
sırasıydı; kanal/tür/tarih doğrulaması yoktu. Bu araç adayları üst bilgiyle (kanal, süre, izlenme, yükleme tarihi,
canlı yayın kaydı mı, bugünün tarihi) döndürür; Eray'ın isteğine (kanal kendi mi, oynanış mı fragman mı, bugünkü mü)
uyanı Lucy seçer ve `browser_tab` ile açar. yt-dlp ayrı süreçte çalışır (çökse Lucy etkilenmez).
"""
from __future__ import annotations

import datetime as _dt
import json
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote_plus

from core.jarvis_log import swallowed as _swallowed

SEARCH_TIMEOUT = 45
DETAIL_TIMEOUT = 25
_TITLES: dict[str, str] = {}
_LOCK = threading.Lock()


def _run_ytdlp(args: list[str], timeout: float) -> str:
    out = subprocess.run([sys.executable, "-m", "yt_dlp", *args], capture_output=True, text=True, encoding="utf-8",
                         errors="replace", timeout=timeout)
    return out.stdout or ""


def _lines(text: str) -> list[dict]:
    items = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict):
                items.append(d)
    return items


def _dur(sec) -> str:
    try:
        s = int(sec)
    except (TypeError, ValueError):
        return "süre ?"
    h, m = divmod(s // 60, 60)
    return f"{h} sa {m} dk" if h else f"{m} dk {s % 60} sn"


def _views(n) -> str:
    try:
        v = float(n)
    except (TypeError, ValueError):
        return "izlenme ?"
    if v >= 1e6:
        return f"{v / 1e6:.1f} M izlenme".replace(".", ",")
    if v >= 1e3:
        return f"{v / 1e3:.0f} B izlenme"
    return f"{int(v)} izlenme"


def _date(d: str, today: str) -> str:
    d = str(d or "")
    if len(d) != 8 or not d.isdigit():
        return "yükleme tarihi ?"
    iso = f"{d[:4]}-{d[4:6]}-{d[6:]}"
    return f"yüklendi: {iso}" + (" (bugün)" if iso == today else "")


def title_for(url: str) -> str:
    """Son aramada görülen videonun başlığı (sekme doğrulaması için); bilinmiyorsa ""."""
    vid = str(url or "").rsplit("v=", 1)[-1].split("&")[0]
    with _LOCK:
        return _TITLES.get(vid, "")


def find(sorgu: str, kanal: str = "", siralama: str = "yeni", adet: int = 8, ayrinti: int = 3, runner=None,
         today: str | None = None) -> str:
    """Adayları üst bilgiyle döndür. siralama: "yeni" (yükleme tarihi) | "alaka". Seçim yapılmaz."""
    q = " ".join(f"{kanal} {sorgu}".split()) if kanal and kanal.casefold() not in str(sorgu).casefold() else \
        " ".join(str(sorgu or "").split())
    if not q:
        return "HATA: arama metni yok."
    run = runner or _run_ytdlp
    today = today or _dt.date.today().isoformat()
    url = f"https://www.youtube.com/results?search_query={quote_plus(q)}" + ("&sp=CAI%3D" if siralama == "yeni" else "")
    try:
        items = [d for d in _lines(run(["--flat-playlist", "--dump-json", "--no-warnings",
                                        "--playlist-end", str(int(adet)), url], SEARCH_TIMEOUT)) if d.get("id")]
    except Exception as exc:  # noqa: BLE001 — ağ/zaman aşımı: dürüst hata (uydurma aday yok)
        return f"HATA: YouTube araması yapılamadı ({type(exc).__name__})."
    items = items[: int(adet)]
    if not items:
        return f"SONUÇ YOK: '{q}' için video bulunamadı."

    def _detail(d):
        try:
            return _lines(run(["-j", "--skip-download", "--no-warnings",
                               f"https://www.youtube.com/watch?v={d['id']}"], DETAIL_TIMEOUT))[:1]
        except Exception:  # noqa: BLE001 — ayrıntı alınamazsa aday yine listelenir (tarih "?")
            _swallowed()
            return []

    with ThreadPoolExecutor(max_workers=max(1, int(ayrinti))) as ex:
        details = list(ex.map(_detail, items[: int(ayrinti)]))
    for d, extra in zip(items, details):
        if extra:
            d.update({k: v for k, v in extra[0].items() if k in ("upload_date", "live_status", "was_live")})
    lines: list[str] = []
    with _LOCK:
        for i, d in enumerate(items, 1):
            title = str(d.get("title") or "").strip()
            _TITLES[str(d["id"])] = title
            vod = " | canlı yayın kaydı" if d.get("live_status") == "was_live" or d.get("was_live") else ""
            lines.append(f"{i}. «{title}» | kanal: {str(d.get('channel') or d.get('uploader') or '?').strip()} | "
                         f"{_dur(d.get('duration'))} | {_views(d.get('view_count'))} | "
                         f"{_date(d.get('upload_date'), today)}{vod} | https://www.youtube.com/watch?v={d['id']}")
    # Adım 4 Görev 8: başlığın yönergesi aracın kendi metni (veri sınırının dışında; KURAL: rehber sabit dizedir);
    # arama metni / tarih / sıralama değerdir → veri; adaylar üçüncü kişinin (başlık/kanal adı) → veri. `Parcali` düz
    # str gibi davranır; metin aynen eskisi.
    from core.redline.icerik import birlestir, rehber, veri

    return birlestir(
        rehber("YOUTUBE ADAYLARI (bugün "), veri(f"{today}; arama: '{q}', sıralama: {siralama}"),
        rehber("). Seçimi sen yap: Eray'ın isteğine (kanal kendisi mi, tür — oynanış/fragman/tepki —, güncellik) uyanı "
               "seç; hiçbiri uymuyorsa bunu söyle ya da farklı arama yap. Açmak için browser_tab(eylem='ac', url=..., "
               "baslik=<başlık>, nerede='ayni' — Eray önceki videonun yerine istiyorsa — ya da 'yeni').\n"),
        veri("\n".join(lines)))
