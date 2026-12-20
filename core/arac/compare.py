"""Collect visible evidence from independent URLs without carrying stale action references."""
from contextlib import nullcontext
from urllib.parse import urlsplit

from core.arac.kayit import Arac


def _valid(url):
    if not isinstance(url, str) or not url.startswith(("https://", "http://")):
        return False
    if any(c.isspace() or ord(c) < 32 or c == "\\" for c in url):
        return False
    try:
        parsed = urlsplit(url)
        return bool(parsed.hostname and parsed.username is None and parsed.port != 0)
    except ValueError:
        return False


def _compare(args, b):
    from core.turn.voice_draft import may_dispatch
    from tools import browser

    urls = args.get("urls")
    wait = args.get("wait_text", "")
    if (not isinstance(urls, list) or not 2 <= len(urls) <= 4 or not all(map(_valid, urls))
            or len(set(urls)) != len(urls) or not isinstance(wait, str)):
        return "HATA: İki ila dört farklı HTTP(S) adresi gerekli."
    cancel = getattr(b, "cancel_event", None)

    def allowed():
        return not (cancel and cancel.is_set()) and may_dispatch()

    results = []
    with getattr(b.beyin, "_browser_lock", None) or nullcontext():
        for url in urls:
            if not allowed():
                results.append("İptal veya yeni talimat nedeniyle okumayı kestim.")
                break
            state = browser.browser_open(url, new_tab=True, cancel_event=cancel)
            if not state.startswith("[TARAYICI]"):
                results.append(f"{url} — Açılış doğrulanamadı. {state[:400]}")
                break
            marker = "[GÖRÜNÜR METİN ÖZETİ]:"
            if wait and wait not in state.partition(marker)[2]:
                if not allowed():
                    results.append("Yeni gözlem iptal edildi.")
                    break
                state = browser.browser_state(wait_text=wait, cancel_event=cancel)
                if not state.startswith("[TARAYICI]"):
                    results.append(f"{url} — Gözlem doğrulanamadı. {state[:400]}")
                    break
            header = state.partition("[ETKİLEŞİMLİ ÖĞELER]")[0].strip()
            body = state.partition(marker)[2].strip()
            excerpt = body[:3000] + ("… (kısaltıldı)" if len(body) > 3000 else "")
            if wait and wait not in body:
                excerpt += "\nBeklenen ifade doğrulanamadı."
            results.append(f"İstenen {url}\n{header[:800]}\n{excerpt or 'Görünür metin yok.'}")
    return "\n\n".join(results)


ARACLAR = (
    Arac(ad="browser_compare", sira=1460, etki="gezinme", aileler=("tarayici", "web"),
         tarif=("İki ila dört farklı HTTP(S) adresini ayrı yönetilen sekmelerde sırayla açıp görünür "
                "metinleri tek çağrıda getirir. Verilen adresleri karşılaştırmaya uygundur. "
                "Dinamik içerikte her sayfada bulunması gereken ifadeyi wait_text ile bekleyebilirsin."),
         yurut=_compare, sema={"type": "object", "properties": {
             "urls": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 4},
             "wait_text": {"type": "string"}}, "required": ["urls"]}),
)
