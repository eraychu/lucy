"""Görev → araç politikası: doğru aracı ilk denemede seçmek.

Sorun: model 60+ araç şeması arasında dolaşıp basit işi 15 araçla yapıyor
(ör. "kanalın son videosunu aç" -> 43 sn). Çözüm:
1. Basit/kısa ifadelerde modele **yalnız ilgili araçlar** gönderilir (allowlist).
2. Sistem istemine "en uygun araç X, tek çağrı yeterli" ipucu eklenir.
3. Tamamen deterministik işlerde (YouTube son video) araç **önceden** çalıştırılır,
   model yalnız sonucu cümleye döker (tek LLM turu).

Kapatma: config/agents.json -> scope.tool_policy.enabled = false
"""
import re

from core.semantic_router import tokens as _tokens
from core.understanding.capabilities import CORE_TOOLS

# Çekirdek araç kümesi: tek kaynak yetenek kataloğu (ADR-043 A3b). Eray'ın sözü için araç seçimi artık anlamdan
# (`core/understanding/capabilities.plan_for`); buradaki kelime kuralları yalnız Lucy'nin kendi görev metinleri
# (arka plan görevi, düzeltme turu) ve anlam kutusu olmayan eski çağıranlar için kalır.
ALWAYS = set(CORE_TOOLS)

_MULTI_RE = re.compile(r"\b(ve\s+sonra|ard[ıi]ndan|sonra\s+da|ayr[ıi]ca|bir\s+de|hem\s+\w+\s+hem)\b", re.I)
_SIMPLE_MAX = 110

# (id, desen, izinli araçlar, ipucu)
_RULES = [
    (
        # "Devamlı / sürekli anlat" = kalıcı talimat: kanıtlı anlatım işi başlar (canlı test 3).
        "narrate",
        re.compile(r"(?<![a-zçğıöşü])(devaml[ıi]|s[üu]rekli|durmadan|soluksuz)\b.*(anlat|yorumla|konu[şs])|"
                   r"(anlat|yorumla)\w*\s+(devaml[ıi]|s[üu]rekli|durmadan)", re.I),
        {"start_video_commentary", "stop_video_commentary", "watch_context", "see_screen"},
        "Eray sürekli anlatım istiyor: `start_video_commentary` çağır, mode=\"anlatim\" (sık ve hemen başlar). "
        "Anlatım yalnız `watch_context`/`see_screen` kanıtına dayanır; görmediğini anlatma.",
    ),
    (
        # İzlerken içerik sorusu: önce gerçekten bak.
        "watch_question",
        re.compile(r"(?<![a-zçğıöşü])(videoda|ekranda|ne oluyor|neler oluyor|ne yap[ıi]yor(?:lar)?|kim bu|anlat)", re.I),
        {"watch_context", "see_screen"},
        "Önce `watch_context`; görsel ayrıntı gerekiyorsa `see_screen`. Gördüğün/duyduğun dışında sahne uydurma; "
        "göremiyorsan bunu söyle.",
    ),
    (
        # Geri getirme: geri dönüşüm kutusundan özgün yerine (R1). Canlı test 3b: araç yoktu, PowerShell COM yazılıp
        # iki kez onay soruluyordu. "sil" kuralından ÖNCE: "geri getir" cümlesinde "sildiğin" geçebilir.
        "restore_file",
        re.compile(r"geri\s+(getir|al|yükle|yukle|koy)|çöpten|copten|geri\s+dönüşüm\w*\s+kutusundan", re.I),
        {"restore_file", "list_dir"},
        "Geri getirmek için `restore_file` kullan (ad yeter; özgün yerine döner, doğrular). Birden fazla eşleşme ya da "
        "BULUNAMADI dönerse tahmin etme, Eray'a sor.",
    ),
    (
        # Silme: geri dönüşüm kutusuna taşıyan, doğrulayan araç (ADR-036 R1). Eskiden silme istekleri araçsız
        # sohbete düşüyor, Lucy "sildim" diye uyduruyordu (canlı test 3, 2026-11-18).
        "delete_file",
        re.compile(r"(?<![a-zçğıöşü])sil(?:er|ebilir|sene|sin|iver|mek|me)?(?![a-zçğıöşü])|"
                   r"(?<![a-zçğıöşü])sil(?:er|ebilir)\s+mi", re.I),
        {"delete_file", "list_dir", "search_files"},
        "Silmek için `delete_file` kullan (geri dönüşüm kutusu; geri alınabilir). Dosya bulunamazsa tahminle başka "
        "dosya silme; `list_dir` ile benzerlerine bakıp Eray'a hangisi olduğunu sor.",
    ),
    (
        # ADR-030: pencere/uygulama kapatma R1 → close_app (onaysız + doğrulamalı). run_powershell
        # Stop-Process'e düşerse onay istiyordu ("Operayı kapatır mısın?" → onay, 2026-11-18).
        "close_app",
        # "sekme" geçen istek bu kurala girmez: close_app TÜM tarayıcıyı kapatır.
        re.compile(r"^(?!.*sekme)(?!.*tab\b).*?(?<![a-zçğıöşü])(kapat|kapa\b|sonland[ıi]r|[çc][ıi]k[ıi][şs] yap)",
                   re.I | re.S),
        {"close_app", "browser_close", "media_control", "browser_tab"},
        "Bir sekmeyi/videoyu kapatmak için `browser_tab` (eylem='kapat'); uygulamanın TAMAMI için `close_app` kullan "
        "(run_powershell Stop-Process ya da tıklama DEĞİL). "
        "Sonuç 'DOĞRULANAMADI' ise 'kapattım' deme.",
    ),
    (
        "youtube_latest",
        re.compile(r"(?:(son|en\s+son|yeni)\s+(video|yay[ıi]n|vlog))", re.I),
        {"youtube_find", "browser_tab", "watch_context", "media_control"},
        "`youtube_find` ile adaylara bak (kanal doğru adla, güncel istekte siralama='yeni'), Eray'ın isteğine uyanı "
        "SEÇ ve `browser_tab` ile aç (öncekinin yerine ise nerede='ayni').",
    ),
    (
        "vision",
        re.compile(r"(ekranda\s+(ne|neler)|ne\s+g[öo]r[üu]yorsun|ekran[ıi]\s+(oku|g[öo]r|incele)|"
                   r"ekran\s+g[öo]r[üu]nt[üu]s[üu]|bu\s+hata\s+ne)", re.I),
        {"see_screen"},
        "Bu soru için YALNIZCA `see_screen` yeterlidir (gerekirse monitor=2). `windows`/`ui_tree`/"
        "`read_text` çağırma; dönen analizi yorumla.",
    ),
    (
        "media",
        re.compile(r"(ne\s+[çc]al[ıi]yor|[çc]alan\s+[şs]ark[ıi]|m[üu]zi[ğg]i|sesi\s+(a[çc]|k[ıi]s)|"
                   r"[şs]ark[ıi]y[ıi]\s+(a[çc]|de[ğg]i[şs]tir)|sonraki\s+[şs]ark[ıi])", re.I),
        {"media_control"},
        "Medya işleri için `media_control` kullan; pencere/ekran araçlarıyla dolaşma.",
    ),
    (
        "web",
        re.compile(r"(hava\s+durumu|dolar|euro|alt[ıi]n|kripto|bitcoin|haber|skor|"
                   r"ara[şs]t[ıi]r|internette\s+ara|g[üu]ncel\s+bilgi)", re.I),
        {"web_search"},
        "Güncel bilgi için `web_search` kullan. Tarayıcı otomasyonuna gerek yok.",
    ),
    (
        "browser",
        re.compile(r"(t[ıi]kla|form\s+doldur|giri[şs]\s+yap|sepete|indir|sayfada\s+|"
                   r"siteye\s+gir|kaydol)", re.I),
        {"browser_open", "browser_state", "browser_click", "browser_type",
         "browser_scroll", "browser_back", "browser_close"},
        "Sayfa içinde işlem gerekiyor: `browser_open` + `browser_state` ile başla, "
        "her adımda tek araç çağır.",
    ),
    (
        "file",
        re.compile(r"(dosya|klas[öo]r|masa[üu]st[üu]|desktop|belgeler|oku|yaz|d[üu]zenle|kaydet|listele|sil|ta[şs][ıi])", re.I),
        {"list_dir", "read_file", "write_file", "edit_file", "search_files",
         "run_powershell"},
        "Dosya işlerinde `list_dir`/`read_file`/`write_file`/`edit_file`/`search_files` kullan; "
        "`browser_*` ve `see_screen` çağırma.",
    ),
    (
        "schedule",
        re.compile(r"(hat[ıi]rlat|zamanla|yar[ıi]n|saat\s+\d|alarm)", re.I),
        {"schedule_job", "list_scheduled_jobs", "cancel_scheduled_job"},
        "Zamanlama için `schedule_job` (veya liste/iptal) kullan.",
    ),
    (
        "background",
        re.compile(r"(arka\s+planda|sen\s+hallederken|uzun\s+s[üu]recek)", re.I),
        {"start_background_task"},
        "İş uzun sürecek: `start_background_task` ile arka plana at, ön yüzde sohbeti kesme.",
    ),
]

_YT_TRIGGER_RE = re.compile(r"(son|en\s+son|yeni)\s+(video\w*|yay[ıi]n\w*|vlog\w*)", re.I)
_YT_VERB_RE = re.compile(r"\b(a[çc]|oynat|izle|g[öo]ster|bul)\b", re.I)
_YT_NOISE_RE = re.compile(
    r"\b(l[üu]tfen|bana|bir|jarvis|lucy|kanal[ıi]n[ıi]?n?|kanal[ıi]|"
    r"video\w*|yay[ıi]n\w*|vlog\w*|son|en|yeni|a[çc]|oynat|izle|g[öo]ster|bul)\b",
    re.I,
)


def _enabled() -> bool:
    try:
        from core.model_policy import scope_settings
        cfg = scope_settings().get("tool_policy") or {}
        return bool(cfg.get("enabled", True)) if isinstance(cfg, dict) else True
    except Exception:
        return True


def is_simple(message: str) -> bool:
    """Kısa ve tek cümlelik istek mi? (karmaşık görevlerde filtre uygulanmaz)"""
    msg = (message or "").strip()
    if not msg or len(msg) > _SIMPLE_MAX:
        return False
    return not bool(_MULTI_RE.search(msg))


def youtube_query(message: str) -> str:
    """'X kanalının son videosunu aç' -> 'X'."""
    q = _YT_NOISE_RE.sub(" ", message or "")
    q = re.sub(r"['’]?(?:n[ıi]n|in|un|ün|nin|nun)?\s*(?:s[ıi]|si|su|sü)?$", " ", q.strip())
    q = re.sub(r"\s+", " ", q).strip(" .,!?:;-'’\"")
    return q if len(q) >= 2 else ""


def advice(message: str) -> dict | None:
    """Mesaj için araç politikası önerisi.

    Dönen: {"rule", "tools": set|None, "hint": str, "prefetch": {"name","args"}|None}
    """
    if not _enabled():
        return None
    msg = (message or "").strip()
    if not msg:
        return None
    rule_id, allowed, hint = "", None, ""
    for rid, pattern, tools, h in _RULES:
        if pattern.search(msg):
            rule_id, allowed, hint = rid, set(tools), h
            break
    simple = is_simple(msg)
    prefetch = None
    if simple and rule_id == "youtube_latest" and _YT_VERB_RE.search(msg):
        query = youtube_query(msg)
        if query:
            # A2 (ADR-043): ön çalıştırma yalnız ADAY arar (R0); seçip açmayı Lucy yapar. Eskiden ilk sonucu
            # körlemesine açıyordu (2026-11-19: başka kanaldan fragman klibi açıldı).
            prefetch = {"name": "youtube_find", "args": {"sorgu": query, "siralama": "yeni"}}
    # Kural eşleşmese bile basit istekte 50 şema yerine çekirdek araçlar gönderilir.
    # Karmaşık görevlerde filtre uygulanmaz (görev çok araç gerektirebilir).
    tools = (set(ALWAYS) | (allowed or set())) if simple else None
    return {
        "rule": rule_id,
        "tools": tools,
        "hint": hint if (simple and hint) else "",
        "prefetch": prefetch,
    }


def filter_definitions(defs: list[dict], plan: dict | None) -> list[dict]:
    """Politika varsa araç şemalarını süzer; sonuç boş kalırsa hepsini bırakır."""
    allowed = (plan or {}).get("tools")
    if not allowed:
        return defs
    kept = [d for d in defs if ((d.get("function") or {}).get("name") in allowed)]
    return kept or defs


def _roots(text: str) -> set[str]:
    """Kaba Türkçe kök toleransı: dosyayı/dosya, okur/oku eşleşsin."""
    out = set()
    for t in _tokens(text):
        out.add(t)
        if len(t) >= 4:
            out.add(t[:4])
        if len(t) >= 5:
            out.add(t[:5])
        if len(t) >= 4:
            out.add(t[:3])
    return out


def rank_definitions(defs: list[dict], query: str, k: int = 4) -> list[dict] | None:
    """Tool RAG: sorguya en yakın k araç + çekirdek (ALWAYS).

    Hiçbir araç eşleşmezse None döner; çağıran taraf tüm şemaları bırakır.
    Böylece yanlış eleme riski, eşleşme yokken güvenli tarafa düşer.
    """
    q = _roots(query)
    if not q or not defs:
        return None

    scored = []
    for d in defs:
        fn = d.get("function") or {}
        name = str(fn.get("name") or "")
        desc = str(fn.get("description") or "")
        prof = _roots(name.replace("_", " ") + " " + desc)
        if not prof:
            continue
        overlap = len(q & prof)
        if not overlap:
            continue
        coverage = overlap / float(len(q))
        name_tokens = _roots(name.replace("_", " "))
        name_bonus = 0.20 * (len(q & name_tokens) / float(max(1, len(q))))
        scored.append((coverage + name_bonus, d))

    if not scored:
        return None
    scored.sort(key=lambda item: item[0], reverse=True)
    if scored[0][0] < 0.10:
        return None

    keep = []
    seen = set()
    by_name = {
        (d.get("function") or {}).get("name"): d
        for d in defs
        if (d.get("function") or {}).get("name")
    }
    for name in ALWAYS:
        d = by_name.get(name)
        if d is not None and name not in seen:
            keep.append(d)
            seen.add(name)
    for _score, d in scored:
        name = (d.get("function") or {}).get("name")
        if name and name not in seen:
            keep.append(d)
            seen.add(name)
        if len(keep) >= len(ALWAYS) + max(0, k):
            break
    return keep or None


def hint_block(plan: dict | None) -> str:
    if not plan or not plan.get("hint"):
        return ""
    return f"[ARAÇ POLİTİKASI] {plan['hint']}"
