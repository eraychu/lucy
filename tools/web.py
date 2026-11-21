import re
from core.jarvis_log import swallowed as _swallowed
import threading
import warnings
from typing import Optional
import httpx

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


def _clean_query(query: str) -> str:
    if not query:
        return ""
    cleaned = re.sub(r"([a-zA-ZğüşıöçĞÜŞİÖÇ])\1{2,}", r"\1", query)
    fillers = r"\b(aşkım|canım|lucy|jarvis|baksana|lütfen|internetten|internette|google'da|araştır|bak)\b"
    cleaned = re.sub(fillers, "", cleaned, flags=re.IGNORECASE).strip()
    if re.search(r"\blar\s+kaç\b", cleaned, re.IGNORECASE):
        cleaned = re.sub(r"\blar\s+kaç\b", "dolar kaç", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", cleaned).strip()


def _fetch_live_fx(query: str) -> Optional[str]:
    q = query.lower()
    try:
        if "dolar" in q or "usd" in q:
            resp = httpx.get("https://open.er-api.com/v6/latest/USD", timeout=3.0)
            if resp.status_code == 200:
                rate = resp.json().get("rates", {}).get("TRY")
                if rate:
                    return f"[CANLI DÖVİZ PİYASASI]: 1 USD = {rate:.2f} TL"
        elif "euro" in q or "eur" in q:
            resp = httpx.get("https://open.er-api.com/v6/latest/EUR", timeout=3.0)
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


def _fetch_live_weather(query: str) -> Optional[str]:
    if not re.search(r"\b(hava|derece|sıcaklık|yağmur|kar)\b", query, re.IGNORECASE):
        return None

    city = _extract_city_for_weather(query)
    if not city or len(city) < 2:
        return None

    try:
        geo = httpx.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "tr", "format": "json"},
            timeout=4.0,
        )
        if geo.status_code != 200:
            return None
        results = geo.json().get("results") or []
        if not results and " " in city:
            # Örneğin "Hatay İskenderun" gibi çift isimde son kelimeyi dene
            geo = httpx.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city.split()[-1], "count": 1, "language": "tr", "format": "json"},
                timeout=4.0,
            )
            results = (geo.json().get("results") or []) if geo.status_code == 200 else []
        if not results:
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
            timeout=4.0,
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


def search_web_live(query: str, max_results: int = 4) -> str:
    clean_query = _clean_query(query) or query.strip()
    output_lines = []

    fx_data = _fetch_live_fx(clean_query)
    if fx_data:
        output_lines.append(fx_data)

    weather_data = _fetch_live_weather(clean_query)
    if weather_data:
        output_lines.append(weather_data)
        return "\n\n".join(output_lines)

    results = []
    try:
        with DDGS(timeout=8) as ddgs:
            results = list(ddgs.text(clean_query, region="tr-tr", max_results=max_results))
            if not results:
                results = list(ddgs.text(clean_query, max_results=max_results))

        if results:
            if not output_lines:
                output_lines.append("[CANLI İNTERNET ARAMA SONUÇLARI]:")
            for i, item in enumerate(results, 1):
                title = item.get("title", "").strip()
                snippet = item.get("body", "").strip()
                href = item.get("href", "").strip()
                output_lines.append(f"{i}) {title}\n   {snippet}\n   Kaynak: {href}")
    except Exception as error:
        if not output_lines:
            return f"Arama bağlantı hatası: {error}"

    if not output_lines:
        return "İnternet aramasında sonuç bulunamadı."

    text = "\n\n".join(output_lines)
    stale = bool(results) and _note_sources([str(item.get("href", "")).strip() for item in results])
    if stale and not fx_data:   # canlı kur satırı her seferinde yenidir → önek yok
        # sınıflandırma `ok` kalır (bilgi verilir; yalnız yenilik yok kanıtı). Adım 4 Görev 8: önek aracın kendi
        # yönergesi → veri sınırının dışında ve sonucun başında (düz str gibi davranır).
        from core.redline.icerik import birlestir, rehber

        return birlestir(rehber(NO_NEW_INFO), text)
    return text