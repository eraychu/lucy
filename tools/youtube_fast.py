"""YouTube'da kanal/arama için en son videoyu yt-dlp ile bulup doğrudan açar (UI tıklama zinciri yerine)."""
import json
import subprocess
import sys
import time

from core.jarvis_log import get_logger

log = get_logger("youtube")


def _search(query: str, limit: int = 6):
    """ytsearch ile video listesi döndürür: [{'id','title','channel','duration','upload_date'}]"""
    # yt-dlp'yi ayrı süreçte çalıştır: kütüphane çökse bile Jarvis etkilenmesin, süre sınırı konabilsin.
    cmd = [
        sys.executable, "-m", "yt_dlp", "--flat-playlist", "--dump-json", "--no-warnings",
        f"ytsearch{limit}:{query}",
    ]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45)
    items = []
    for line in (out.stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        if d.get("id"):
            items.append({
                "id": d.get("id"),
                "title": d.get("title") or "",
                "channel": d.get("channel") or d.get("uploader") or "",
                "duration": d.get("duration"),
            })
    if not items and out.returncode != 0:
        log.warning(f"yt-dlp hata: {(out.stderr or '')[:200]}")
    return items


def find_latest(query: str) -> str:
    """Sorgu/kanal için en uygun videoyu bulur; (url, açıklama) metni döndürür."""
    q = (query or "").strip()
    if not q:
        return "HATA: Kanal veya arama metni belirtilmedi."
    t0 = time.monotonic()
    try:
        items = _search(q)
    except subprocess.TimeoutExpired:
        return "HATA: YouTube araması zaman aşımına uğradı (45 sn)."
    except Exception as exc:
        return f"HATA: YouTube araması yapılamadı: {exc}"
    if not items:
        return f"SONUÇ YOK: '{q}' için video bulunamadı."

    # Kanal adı verildiyse o kanalın videolarını öne al, yoksa ilk sonuç.
    low = q.casefold()
    by_channel = [i for i in items if i["channel"] and i["channel"].casefold() in low]
    best = (by_channel or items)[0]
    url = f"https://www.youtube.com/watch?v={best['id']}"
    secs = time.monotonic() - t0
    log.info(f"YouTube '{q}' -> {url} ({secs:.1f} sn)")
    dur = ""
    if isinstance(best.get("duration"), (int, float)):
        dur = f" | {int(best['duration']) // 60} dk {int(best['duration']) % 60} sn"
    return f"BULUNDU: {url}\nBaşlık: {best['title']}\nKanal: {best['channel']}{dur}\n(Arama {secs:.1f} sn)"


def open_latest(query: str) -> str:
    """En son videoyu bulur ve varsayılan tarayıcıda açar."""
    from tools.local import open_target
    res = find_latest(query)
    if not res.startswith("BULUNDU:"):
        return res
    url = res.splitlines()[0].replace("BULUNDU:", "").strip()
    opened = open_target(url)
    return f"{res}\n{opened}"
