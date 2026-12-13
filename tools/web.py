import json as _json
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from core.jarvis_log import swallowed as _swallowed
import threading
import time
import warnings
from typing import Optional
import httpx
from core import config

warnings.filterwarnings("ignore")
try:
    from ddgs import DDGS
except ImportError:
    from duckduckgo_search import DDGS


WMO_WEATHER_CODES = {
    0: "Açık / Güneşli",
    1: "Çoğunlukla açık",
    2: "Parçalı bulutlu",
    3: "Çok bulutlu / Kapalı",
    45: "Sisli",
    48: "Kırağılı sis",
    51: "Hafif çisenti",
    53: "Orta çisenti",
    55: "Yoğun çisenti",
    61: "Hafif yağmurlu",
    63: "Yağmurlu",
    65: "Şiddetli yağmurlu",
    71: "Hafif kar yağışlı",
    73: "Kar yağışlı",
    75: "Yoğun kar yağışlı",
    80: "Hafif sağanak yağış",
    81: "Sağanak yağış",
    82: "Şiddetli sağanak",
    95: "Gök gürültülü fırtına",
    96: "Dolu ve gök gürültülü fırtına",
    99: "Şiddetli dolu fırtınası",
}


# Engineering budget (ADR-044: timeouts, not behaviour) for ONE `web_search`: the live FX line, the weather lookup and the
# search engine used to add up sequentially (FX 3 s, weather 3 x 4 s, two engine tries 2 x 8 s: ~16 s for the engine alone,
# review 2026-12-08 #17). Everything below shares one deadline; the weather lookup may use only the first part of it, so
# the engine always gets its turn; a second engine try (no region) starts only if a whole try still fits.
SEARCH_BUDGET_SEC = 12.0
WEATHER_BUDGET_SEC = 5.0
SEARCH_TRY_SEC = 8.0   # one engine try (the ddgs client timeout)


def _left(deadline, cap: float, floor: float = 1.0) -> float:
    """Seconds a call may still use: `cap`, or what is left until `deadline` (never below `floor`). No deadline: `cap`."""
    if deadline is None:
        return cap
    return max(floor, min(cap, deadline - time.monotonic()))


def _past(deadline) -> bool:
    return deadline is not None and time.monotonic() >= deadline


def _clean_query(query: str) -> str:
    if not query:
        return ""
    cleaned = re.sub(r"([a-zA-ZğüşıöçĞÜŞİÖÇ])\1{2,}", r"\1", query)
    fillers = r"\b(aşkım|canım|lucy|jarvis|baksana|lütfen|internetten|internette|google'da|araştır|bak)\b"
    cleaned = re.sub(fillers, "", cleaned, flags=re.IGNORECASE).strip()
    if re.search(r"\blar\s+kaç\b", cleaned, re.IGNORECASE):
        cleaned = re.sub(r"\blar\s+kaç\b", "dolar kaç", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", cleaned).strip()


def _fetch_live_fx(query: str, deadline=None) -> Optional[str]:
    q = query.lower()
    try:
        if "dolar" in q or "usd" in q:
            resp = httpx.get("https://open.er-api.com/v6/latest/USD", timeout=_left(deadline, 3.0))
            if resp.status_code == 200:
                rate = resp.json().get("rates", {}).get("TRY")
                if rate:
                    return f"[CANLI DÖVİZ PİYASASI]: 1 USD = {rate:.2f} TL"
        elif "euro" in q or "eur" in q:
            resp = httpx.get("https://open.er-api.com/v6/latest/EUR", timeout=_left(deadline, 3.0))
            if resp.status_code == 200:
                rate = resp.json().get("rates", {}).get("TRY")
                if rate:
                    return f"[CANLI DÖVİZ PİYASASI]: 1 EUR = {rate:.2f} TL"
    except Exception:
        _swallowed()
    return None


def _extract_city_for_weather(query: str) -> str:
    q = re.sub(
        r"\b(hava\s*durumu|hava|durumu|nasıl|kaç\s*derece|derece|sıcaklık|"
        r"bugün|şu\s*an|şimdi|yarın|yağmur\s*var\s*mı|yağmur|soğuk\s*mu|sıcak\s*mı)\b",
        "",
        query,
        flags=re.IGNORECASE,
    )
    q = re.sub(r"['’](?:da|de|ta|te|dan|den|ın|in|un|ün)\b", "", q, flags=re.IGNORECASE)
    q = re.sub(r"[?!.,:;]+", " ", q)
    q = re.sub(r"\s+", " ", q).strip()
    return q


def _fetch_live_weather(query: str, deadline=None) -> Optional[str]:
    if not re.search(r"\b(hava|derece|sıcaklık|yağmur|kar)\b", query, re.IGNORECASE):
        return None

    city = _extract_city_for_weather(query)
    if not city or len(city) < 2:
        return None

    try:
        geo = httpx.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "tr", "format": "json"},
            timeout=_left(deadline, 4.0),
        )
        if geo.status_code != 200:
            return None
        results = geo.json().get("results") or []
        if not results and " " in city and not _past(deadline):
            # Örneğin "Hatay İskenderun" gibi çift isimde son kelimeyi dene
            geo = httpx.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city.split()[-1], "count": 1, "language": "tr", "format": "json"},
                timeout=_left(deadline, 4.0),
            )
            results = (geo.json().get("results") or []) if geo.status_code == 200 else []
        if not results:
            return None

        if _past(deadline):
            return None
        loc = results[0]
        lat, lon = loc["latitude"], loc["longitude"]
        place_name = loc.get("name", city)
        admin = loc.get("admin1", "")
        label = f"{place_name}, {admin}".strip(", ")

        wx = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m,weather_code",
                "timezone": "auto",
            },
            timeout=_left(deadline, 4.0),
        )
        if wx.status_code != 200:
            return None

        cur = wx.json().get("current") or {}
        temp = cur.get("temperature_2m")
        feels = cur.get("apparent_temperature")
        hum = cur.get("relative_humidity_2m")
        wind = cur.get("wind_speed_10m")
        code = cur.get("weather_code")
        desc = WMO_WEATHER_CODES.get(code, "Bilinmiyor")

        return (
            f"[CANLI HAVA DURUMU — {label}]:\n"
            f"- Durum: {desc}\n"
            f"- Sıcaklık: {temp}°C (Hissedilen: {feels}°C)\n"
            f"- Nem: %{hum} | Rüzgar: {wind} km/s"
        )
    except Exception:
        return None


# CT1 B8 (kayıt: tek fiyat araştırması 18 arama, 166k token): aynı kaynakları getiren arama YENİ BİLGİ taşımaz. Sayaç
# değil (ADR-044, sayı sınırı yok): yalnız yenilik kanıtı — model "aramayı tekrarla"yı değil "oku ya da yaz"ı seçsin.
# Kapsam: tur/görev kutusu (`core.turn.provenance.scope_memo`: kullanıcı turu, paralel havuz, iç düzeltme turu, arka plan
# görevi — görevler arasında paylaşılmaz). Hiçbir kapsam yoksa önek eklenmez (yanlış "elindekiyle yaz" denmez).
NO_NEW_INFO = ("YENİ BİLGİ YOK: bu arama öncekilerle aynı kaynakları getirdi. Aramayı tekrarlama; bir kaynağı oku ya "
               "da elindekiyle cevabı yaz.\n")
_seen_lock = threading.Lock()


def _scope_seen():
    """Bu tur/görevin görülen-kaynak kümesi ya da None (kapsam yok)."""
    try:
        from core.turn import provenance
    except ImportError:
        return None
    return provenance.scope_memo("web_seen_urls", set)


def _note_sources(urls: list) -> bool:
    """Kaynakları bu kapsamda görüldü say; hepsi bu tur/görevde zaten dönmüşse True (yeni bilgi yok)."""
    urls = [u for u in urls if u]
    seen = _scope_seen()
    if not urls or seen is None:
        return False
    with _seen_lock:
        stale = all(u in seen for u in urls)
        seen.update(urls)
        return stale


_NO_RESULTS_MARK = "no results found"   # the ddgs library's own text when every engine answered with nothing (no error)


def _why_failed(exc: BaseException) -> str:
    """Plain reason of a failed search attempt, or "" when the engines simply returned nothing. ddgs raises a plain
    `DDGSException("No results found.")` for an EMPTY answer (not a failure): that must not be reported as a
    connection error (2026-12-08 11:06 "Arama bağlantı hatası: No results found." — and the region-less retry below
    never ran because the raise skipped it)."""
    name = type(exc).__name__
    text = " ".join(str(exc).split())
    if text.lower().rstrip(". ") == _NO_RESULTS_MARK:
        return ""
    if "Timeout" in name or "timed out" in text.lower():
        return "zaman aşımı"
    if "Ratelimit" in name or "429" in text:
        return "arama motoru istek sınırına takıldı"
    return f"{name}: {text}"[:160]


def _ddg_text(ddgs, query: str, max_results: int, deadline=None, try_sec: float = SEARCH_TRY_SEC) -> tuple[list, str]:
    """Search with the Turkish region first, then without a region (the library raises on an empty answer, so each
    attempt is isolated). Returns (results, why): `why` is "" when nothing failed (an empty answer is not a failure),
    else the first real failure's plain reason (it may be why the answer is empty). `deadline` (`time.monotonic`): the
    second try starts only if a whole try (`try_sec`) still fits before it, so a slow first try (a timeout) is not
    followed by a second one of the same length; the first try's reason ("zaman aşımı" ...) is what is reported."""
    why = ""
    for i, kw in enumerate(({"region": "tr-tr"}, {})):
        if i and deadline is not None and time.monotonic() + try_sec > deadline:
            break
        try:
            items = list(ddgs.text(query, max_results=max_results, **kw))
        except Exception as exc:  # noqa: BLE001 — ddgs raises its own and httpx error types
            why = why or _why_failed(exc)
            continue
        if items:
            return items, ""
    return [], why


def _search_nothing(query: str, why: str) -> str:
    """The tool result when a search gave no results — the reason is stated so Lucy can retry or say so truthfully.
    Prefixes follow `core.tool_result` (`SONUÇ YOK` → empty, `ARAMA HATASI` → error, `... ZAMAN AŞIMI` → timeout)."""
    if not why:
        return (f"SONUÇ YOK — «{query}» için arama motoru hata vermeden boş döndü (Türkiye bölgesiyle; süre yettiyse "
                "bölgesiz de denendi); bağlantı sorunu değil, sonuç gelmedi (geçici de olabilir). Aynı sorguyu ya da daha "
                "kısa, daha genel sözcüklerle yeniden arayabilirsin.")
    head = "ARAMA ZAMAN AŞIMI" if why == "zaman aşımı" else "ARAMA HATASI"
    return (f"{head} — «{query}» aranamadı: {why}. Bu, aranan şeyin olmadığı anlamına gelmez; arama yapılamadı. "
            "Biraz sonra yeniden denenebilir.")


def search_web_live(query: str, max_results: int = 4) -> str:
    clean_query = _clean_query(query) or query.strip()
    output_lines = []

    deadline = time.monotonic() + SEARCH_BUDGET_SEC   # one budget for FX + weather + engine (review 2026-12-08 #17)
    fx_data = _fetch_live_fx(clean_query, deadline=deadline)
    if fx_data:
        output_lines.append(fx_data)

    weather_data = _fetch_live_weather(clean_query, deadline=min(deadline, time.monotonic() + WEATHER_BUDGET_SEC))
    if weather_data:
        output_lines.append(weather_data)
        return "\n\n".join(output_lines)

    results, why = [], ""
    try:
        try_sec = _left(deadline, SEARCH_TRY_SEC, floor=2.0)
        with DDGS(timeout=try_sec) as ddgs:
            results, why = _ddg_text(ddgs, clean_query, max_results, deadline=deadline, try_sec=try_sec)
    except Exception as error:  # noqa: BLE001 — the client itself could not start (network down, proxy…)
        why = _why_failed(error)
    if results:
        if not output_lines:
            output_lines.append("[CANLI İNTERNET ARAMA SONUÇLARI]:")
        for i, item in enumerate(results, 1):
            title = item.get("title", "").strip()
            snippet = item.get("body", "").strip()
            href = item.get("href", "").strip()
            output_lines.append(f"{i}) {title}\n   {snippet}\n   Kaynak: {href}")

    if not output_lines:
        return _search_nothing(clean_query, why)

    text = "\n\n".join(output_lines)
    stale = bool(results) and _note_sources([str(item.get("href", "")).strip() for item in results])
    if stale and not fx_data:   # canlı kur satırı her seferinde yenidir → önek yok
        # sınıflandırma `ok` kalır (bilgi verilir; yalnız yenilik yok kanıtı). Adım 4 Görev 8: önek aracın kendi
        # yönergesi → veri sınırının dışında ve sonucun başında (düz str gibi davranır).
        from core.redline.icerik import birlestir, rehber

        return birlestir(rehber(NO_NEW_INFO), text)
    return text


# =========================================================================== page reading (step 5 T7a)
# `web_read(url, bolum)`: one page as readable text, split into sections (never truncated). HTML → stdlib parser;
# a script-drawn page (weak static text) → Lucy's own headless browser (`tools.browser.render_page`, which also runs
# the page_check blocker pass); PDF → pypdf if installed; plain text/JSON as is. The result is a `Parcali`: Lucy's
# own labels are `rehber`, everything the page wrote (title, date, text, links) is `veri` (external content is data).

SAYFA_BOLUM_KARAKTER = config.get("web.section_chars")      # engineering limit (ADR-044): section size; long pages are split, never cut
OKUMA_ZAMAN_ASIMI_SN = config.get("web.read_timeout_sec")      # engineering limit (ADR-044): HTTP read timeout
OKUMA_AZAMI_BAYT = config.get("web.max_bytes")   # engineering limit (ADR-044): response size guard (memory)
ZAYIF_METIN_KARAKTER = config.get("web.weak_text_chars")       # engineering limit (ADR-044): static HTML thinner than this → render in a browser
BELGE_ONBELLEK = config.get("web.doc_cache")              # engineering limit (ADR-044): recently read documents kept for bolum=1,2,… reads
# Generic browser client string; no personal data (privacy rule).
OKUYUCU_AJANI = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                 "Chrome/130.0 Safari/537.36")

_ATLA = frozenset({"script", "style", "nav", "footer", "noscript", "svg", "template", "iframe", "head", "canvas"})
_BLOK = frozenset({"p", "div", "section", "article", "main", "header", "aside", "blockquote", "pre", "ul", "ol",
                   "table", "figure", "figcaption", "dl", "dt", "dd", "form", "fieldset", "details", "summary"})
_BASLIK = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_TARIH_META = frozenset({"article:published_time", "article:modified_time", "og:updated_time", "date", "dc.date",
                         "dcterms.date", "pubdate", "publish-date", "last-modified"})


@dataclass
class Fetched:
    """One HTTP answer (the default fetcher's result; tests inject fakes)."""
    status: int
    content_type: str
    body: bytes
    url: str
    headers: dict = field(default_factory=dict)


@dataclass
class Rendered:
    """A page rendered by Lucy's browser (`tools.browser.render_page`). `engel_sinifi` is page_check's class:
    "" (no blocker, or dismissed) | "cozulur" (still there after dismissal) | "eray_gerekir" | "bilinmiyor"."""
    url: str
    baslik: str = ""
    metin: str = ""
    tarih: str = ""
    engel_sinifi: str = ""
    engel: str = ""
    hata: str = ""


@dataclass
class Belge:
    url: str
    baslik: str = ""
    tarih: str = ""
    tur: str = ""            # html | pdf | metin | json
    bolumler: list = field(default_factory=list)
    engel_sinifi: str = ""
    engel: str = ""
    hata: str = ""
    kaynak: str = "http"     # http | tarayici


class _HtmlText(HTMLParser):
    """Readable text from HTML (formatting work, not a decision): headings, paragraphs, list items, table rows and a
    link list survive; script/style/nav/footer and similar page chrome are dropped."""

    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.out: list[str] = []
        self.title = ""
        self.tarih = ""
        self.links: list[tuple[str, str]] = []
        self._skip = 0
        self._in_title = False
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._link: tuple[str, list[str]] | None = None

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "title":
            self._in_title = True
            return
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if not self.tarih and key in _TARIH_META and a.get("content"):
                self.tarih = a["content"].strip()
            return
        if tag == "time" and not self.tarih and a.get("datetime"):
            self.tarih = a["datetime"].strip()
        if tag in _ATLA:
            self._skip += 1
            return
        if self._skip:
            return
        if tag in _BASLIK:
            self.out.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag == "br":
            self.out.append("\n")
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag in _BLOK:
            self.out.append("\n\n")
        if tag == "a" and a.get("href"):
            self._link = (urljoin(self.base, a["href"]), [])
        if tag == "img" and a.get("alt"):
            self.out.append(f" [görsel: {a['alt'].strip()}] ")

    def handle_startendtag(self, tag, attrs):
        if tag in _ATLA:   # <iframe/> and friends: nothing to skip
            return
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
            return
        if tag in _ATLA:
            self._skip = max(0, self._skip - 1)
            return
        if self._skip:
            return
        if tag in ("td", "th") and self._row is not None and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            cells = [c for c in self._row if c]
            if cells:
                self.out.append("\n| " + " | ".join(cells) + " |")
            self._row = None
        elif tag == "a" and self._link is not None:
            href, parts = self._link
            text = " ".join("".join(parts).split())
            if href.startswith(("http://", "https://")) and (text, href) not in self.links:
                self.links.append((text, href))
            self._link = None
        elif tag in _BLOK or tag in _BASLIK:
            self.out.append("\n\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self._skip:
            return
        if self._link is not None:
            self._link[1].append(data)
        if self._cell is not None:
            self._cell.append(data)
            return
        self.out.append(data)

    def text(self) -> str:
        lines: list[str] = []
        for line in "".join(self.out).splitlines():
            line = " ".join(line.split())
            if line or (lines and lines[-1]):
                lines.append(line)
        return "\n".join(lines).strip()


def html_to_text(html: str, base: str = "") -> tuple[str, str, str, list]:
    """(title, text, date, links) from an HTML string."""
    p = _HtmlText(base)
    try:
        p.feed(html)
        p.close()
    except (AssertionError, ValueError):   # malformed markup: keep what was parsed
        _swallowed()
    return " ".join(p.title.split()), p.text(), p.tarih, p.links


def bolumle(text: str, size: int = 0) -> list[str]:
    """Split `text` into consecutive slices of at most `size` chars; cut points prefer a paragraph break, then a line
    break, then a space. Nothing is dropped: "".join(result) == text."""
    size = int(size or SAYFA_BOLUM_KARAKTER)
    text = str(text or "")
    if len(text) <= size:
        return [text]
    out, i, n = [], 0, len(text)
    while i < n:
        if n - i <= size:
            out.append(text[i:])
            break
        window = text[i:i + size]
        cut = 0
        for sep in ("\n\n", "\n", " "):
            k = window.rfind(sep)
            if k > size // 4:
                cut = k + len(sep)
                break
        cut = cut or size
        out.append(text[i:i + cut])
        i += cut
    return out


def _pdf_text(body: bytes) -> tuple[str, str]:
    """(text, error). pypdf is optional: without it the honest answer says so (Lucy can install it)."""
    try:
        import pypdf
    except ImportError:
        return "", "PDF: pypdf kurulu değil"
    import io

    try:
        reader = pypdf.PdfReader(io.BytesIO(body))
        pages = [(pg.extract_text() or "").strip() for pg in reader.pages]
    except Exception as exc:  # noqa: BLE001 — pypdf raises many parser error types on broken files
        return "", f"PDF okunamadı: {type(exc).__name__}"
    return "\n\n".join(p for p in pages if p), ""


def _default_fetch(url: str) -> Fetched:
    headers = {"User-Agent": OKUYUCU_AJANI, "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8"}
    with httpx.Client(follow_redirects=True, timeout=OKUMA_ZAMAN_ASIMI_SN, headers=headers) as c:
        with c.stream("GET", url) as r:
            chunks, total = [], 0
            for part in r.iter_bytes():
                total += len(part)
                if total > OKUMA_AZAMI_BAYT:
                    break
                chunks.append(part)
            return Fetched(status=r.status_code, content_type=r.headers.get("content-type", ""),
                           body=b"".join(chunks), url=str(r.url), headers={k.lower(): v for k, v in r.headers.items()})


def _default_render(url: str) -> Rendered:
    from tools import browser

    return browser.render_page(url)


def _normalize_url(url: str) -> str:
    u = str(url or "").strip()
    if u and "://" not in u:
        u = "https://" + u
    return u


def _decode(body: bytes, content_type: str) -> str:
    low = content_type.lower()
    enc = low.split("charset=", 1)[1].split(";")[0].strip().strip('"') if "charset=" in low else ""
    for e in (enc, "utf-8", "cp1254"):
        if not e:
            continue
        try:
            return body.decode(e)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", errors="replace")


_belge_lock = threading.Lock()
_belgeler: OrderedDict[str, "Belge"] = OrderedDict()


def belge_from_rendered(url: str, r: Rendered) -> Belge:
    return Belge(url=r.url or url, baslik=r.baslik, tarih=r.tarih, tur="html", bolumler=bolumle(r.metin or ""),
                 engel_sinifi=r.engel_sinifi, engel=r.engel, hata=r.hata, kaynak="tarayici")


def _safe_render(render, url: str) -> Rendered:
    try:
        r = render(url)
    except Exception as exc:  # noqa: BLE001 — the browser fallback must never break a plain HTTP read
        _swallowed()
        return Rendered(url=url, hata=f"tarayıcı yedeği çalışmadı: {type(exc).__name__}")
    return r if isinstance(r, Rendered) else Rendered(url=url, hata=f"tarayıcı yedeği: {str(r)[:200]}")


def read_document(url: str, *, fetcher=None, renderer=None, use_cache: bool = True) -> Belge:
    """Read one URL into a `Belge` (sections, title, date, blocker class). Never raises for network/page errors.
    Only the default (real) fetcher/renderer results are cached, so `bolum=1,2,…` does not re-download."""
    url = _normalize_url(url)
    if urlparse(url).scheme.lower() not in ("http", "https"):
        return Belge(url=url, hata="yalnız http/https adresleri okunur")
    cacheable = use_cache and fetcher is None and renderer is None
    if cacheable:
        with _belge_lock:
            hit = _belgeler.get(url)
            if hit is not None:
                _belgeler.move_to_end(url)
                return hit
    fetch = fetcher or _default_fetch
    render = renderer or _default_render
    got, err = None, ""
    try:
        got = fetch(url)
    except (httpx.HTTPError, OSError, ValueError) as exc:
        err = f"bağlantı hatası: {type(exc).__name__}"
    if got is None:
        r = _safe_render(render, url)
        doc = belge_from_rendered(url, r) if not r.hata else Belge(url=url, hata=err)
    elif got.status >= 400:
        # 403/429/503 are often bot walls a real browser passes; 404/410 are final.
        r = Rendered(url=url, hata="yok") if got.status in (404, 410) else _safe_render(render, url)
        doc = belge_from_rendered(url, r) if not r.hata else Belge(url=got.url or url, hata=f"HTTP {got.status}")
    else:
        doc = _parse_fetched(url, got, render)
    if cacheable and not doc.hata and doc.engel_sinifi in ("", "bilinmiyor"):
        with _belge_lock:
            _belgeler[url] = doc
            while len(_belgeler) > BELGE_ONBELLEK:
                _belgeler.popitem(last=False)
    return doc


def _parse_fetched(url: str, got: Fetched, render) -> Belge:
    ctype = (got.content_type or "").lower()
    final = got.url or url
    tarih = str((got.headers or {}).get("last-modified") or "")
    if "pdf" in ctype or got.body[:5] == b"%PDF-":
        text, err = _pdf_text(got.body)
        if err:
            return Belge(url=final, tur="pdf", hata=err)
        return Belge(url=final, tur="pdf", tarih=tarih, bolumler=bolumle(text), baslik=final.rsplit("/", 1)[-1])
    if "json" in ctype:
        raw = _decode(got.body, ctype)
        try:
            raw = _json.dumps(_json.loads(raw), ensure_ascii=False, indent=1)
        except ValueError:
            _swallowed()
        return Belge(url=final, tur="json", tarih=tarih, bolumler=bolumle(raw))
    if ctype.startswith("text/") and "html" not in ctype:
        return Belge(url=final, tur="metin", tarih=tarih, bolumler=bolumle(_decode(got.body, ctype)))
    if "html" in ctype or "xml" in ctype or not ctype:
        title, text, meta_date, links = html_to_text(_decode(got.body, ctype), final)
        if len(text) < ZAYIF_METIN_KARAKTER:
            r = _safe_render(render, final)
            if not r.hata and (len(r.metin or "") > len(text) or r.engel_sinifi):
                return belge_from_rendered(final, r)
        if links:
            text += "\n\n[BAĞLANTILAR]\n" + "\n".join(f"- {t or '(yazısız)'} → {h}" for t, h in links)
        return Belge(url=final, baslik=title, tarih=meta_date or tarih, tur="html", bolumler=bolumle(text))
    return Belge(url=final, hata=f"desteklenmeyen içerik türü: {ctype} (dosyayı browser_download ile indir)")


def belge_metni(doc: Belge, bolum: int = 0):
    """The tool text of one section (Parcali; header `[SAYFA url | başlık | bölüm i/n | tarih]`)."""
    from core.redline.icerik import birlestir, rehber, veri

    # KURAL: rehber(...) takes literal strings only; values go through veri(...) (quarantine_test AST scan).
    if doc.hata:
        return birlestir(rehber("SAYFA OKUNAMADI: "), veri(f"{doc.url} — {doc.hata}"))
    if doc.engel_sinifi == "eray_gerekir":
        return birlestir(rehber("SAYFA OKUNAMADI — engel: «"), veri(doc.engel or "tarif yok"), rehber(
            "» — bu Eray'ın yapması gereken bir şey (kimlik/CAPTCHA/parola/ödeme); geçmeye ÇALIŞMA. Okudum deme; "
            "Eray'a kısa ve dürüst söyle ya da başka bir kaynak dene."))
    n = len(doc.bolumler) or 1
    try:
        i = int(bolum or 0)
    except (TypeError, ValueError):
        i = 0
    if i < 0 or i >= n:
        return birlestir(rehber("BÖLÜM YOK: bu sayfanın bölüm sayısı "), veri(str(n)),
                         rehber("; bolum 0'dan başlar."))
    body = doc.bolumler[i] if doc.bolumler else ""
    parts = [rehber("[SAYFA "),
             veri(f"{doc.url} | {doc.baslik or 'başlıksız'} | bölüm {i + 1}/{n} | {doc.tarih or 'tarih yok'}"),
             rehber("]\n"), veri(body.strip() or "(sayfada okunur metin yok)")]
    if doc.engel_sinifi == "cozulur":
        parts += [rehber("\n[UYARI: sayfadaki engel kapatılamadı, metin eksik olabilir — engel: «"),
                  veri(doc.engel or "tarif yok"), rehber("»]")]
    elif doc.engel_sinifi == "bilinmiyor" and doc.kaynak == "tarayici":
        parts.append(rehber("\n[NOT: sayfanın engel durumu doğrulanamadı]"))
    if i < n - 1:
        parts += [rehber("\n[DEVAMI VAR: sonraki bölüm bolum="), veri(str(i + 1)), rehber("]")]
    return birlestir(*parts)


def web_read(url: str, bolum: int = 0, *, fetcher=None, renderer=None):
    """Tool handler: read one page section (see `read_document`, `belge_metni`)."""
    return belge_metni(read_document(url, fetcher=fetcher, renderer=renderer), bolum)


def search_results(query: str, max_results: int = 8, *, ddgs_factory=None) -> list[dict]:
    """Structured web search for research: [{title, snippet, href}] (empty on error). Same backend as
    `search_web_live`, without the live FX/weather side lines."""
    q = _clean_query(query) or str(query or "").strip()
    if not q:
        return []
    factory = ddgs_factory or (lambda: DDGS(timeout=SEARCH_TRY_SEC))
    try:
        with factory() as ddgs:
            items, _why = _ddg_text(ddgs, q, max_results, deadline=time.monotonic() + SEARCH_BUDGET_SEC)   # the region-less retry now runs after a raising first try
    except Exception:  # noqa: BLE001 — ddgs raises its own and httpx error types
        _swallowed()
        return []
    out = []
    for it in items:
        href = str(it.get("href", "") or "").strip()
        if href:
            out.append({"title": str(it.get("title", "") or "").strip(),
                        "snippet": str(it.get("body", "") or "").strip(), "href": href})
    return out
