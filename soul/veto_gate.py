"""Veto kapısı + söylenerek yapma (grudging compliance) — Faz 2.

Kurallar:
- Öfke kritik eşiğin (mood.ANGER_FURIOUS / is_furious) üzerindeyse ve gelen istek
  **kritik/acil bir sistem işlemi değilse**, Lucy 1 kereliğine isteği reddeder.
  Red anında hak tüketilir (`state_manager.mark_veto`). Aynı istek tekrar gelirse
  sistem kilitlenmez: Lucy söylenerek/surat asarak yerine getirir.
- Kritik sistem işlemleri (kapatma, silme, powershell, format...) **asla veto
  edilmez**; gerekirse yalnız tonu sertleşir.
- Sohbet/soru istekleri veto edilmez; bunun yerine "soğuk/kısa cevap" moduna
  geçilir (tam red yok). LLM bunu `[RUH HALİ]` direktifiyle uygular.
- Hazır veto / söylenme cümlesi YOK (vizyon §3 "Sıfır yapaylık", Adım 3 Task 4): bu modül yalnız kip kararını
  verir; reddediş ya da söylenerek yapış sözü o anki ruh haliyle modelden doğar.

Yukarıdaki `check` / `tone_mode` / `classify` / 1 kerelik veto ESKİ yoldur (bayrak `canlilik.v1` kapalı; barışınca hak
iadesi `soul/repair_loop._release_veto`). Bayrak açıkken (C3 Duygu, tasarım §2) öfkeyle ret Lucy'nin KARARIDIR:
`offer` / `prompt_line` / `note_reply` (aşağıda). Kelime yolu (`_CRITICAL_RE`, `_CMD_RE`, `classify`) orada yoktur.

Performans: tamamı sözlük/regex; LLM yok (≪ 1 ms).
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import re

from soul import mood as _mood
from core import state_manager as _sm

_FOLD = str.maketrans("çğıöşü", "cgiosu")
_PREFIX_RE = re.compile(r"^(?:hey\s+|tamam\s+)?(?:lucy|jarvis)[,\s]+", re.I)

# Kritik / onay gerektiren işlemler: veto edilmez.
_CRITICAL_RE = re.compile(
    r"\b(bilgisayar[ıi]?\s*(kapat|yeniden\s*ba[sş]lat|uykuya)|"
    r"format|bi[cç]imlendir|disk|regedit|kay[ıi]t\s*defteri|"
    r"powershell|terminal|komut\s*[cç]al[ıi][sş]t[ıi]r|"
    r"sil|siler\s*misin|kald[ıi]r|temizle|"
    r"g[öo]rev\s*y[öo]neticisi|sistem\s*ayarlar[ıi]|"
    r"acil|hemen\s*yap|kritik)\b"
)

# Komut (PC işlemi) fiilleri — sohbetten ayrım için.
_CMD_RE = re.compile(
    r"\b(a[cç]|kapa|kapat|[cç]al|oynat|ba[sş]lat|[cç]al[ıi][sş]t[ıi]r|indir|kur|"
    r"yaz|t[ıi]kla|g[öo]ster|getir|bul|ara|[cç]o[kğ]alt|kopyala|yap[ıi][sş]t[ıi]r|"
    r"d[üu]zenle|listele|olu[sş]tur|de[gğ]i[sş]tir|g[üu]ncelle|kaydet|g[öo]nder|"
    r"hat[ıi]rlat|zamanla|a[cç]\s*bana|sesi|m[üu]zi[gğ]i|[sş]ark[ıi]y[ıi]|"
    r"ekran\s*g[öo]r[üu]nt[üu]s[üu])\b"
)

_YES_NO_QUESTION_RE = re.compile(r"\b(misin|mısın|musun|müsün)\b", re.I)


def _norm(text: str) -> str:
    t = (text or "").replace("İ", "i").replace("I", "ı").casefold().translate(_FOLD)
    t = _PREFIX_RE.sub("", t)
    return re.sub(r"\s+", " ", t).strip(" .,!?…")


def is_critical(text: str) -> bool:
    """İstek kritik/onay gerektiren bir sistem işlemi mi?"""
    return bool(_CRITICAL_RE.search(_norm(text)))


def classify(text: str) -> str:
    """'command' (PC işlemi) | 'chat' (sohbet/soru)."""
    t = _norm(text)
    if not t:
        return "chat"
    if _CRITICAL_RE.search(t):
        return "command"
    if _CMD_RE.search(t) and (re.search(r"^(?:\w+\s+){0,4}(a[cç]|kapa|kapat|[cç]al|ba[sş]lat|[cç]al[ıi][sş]t[ıi]r)\b", t)
                              or _YES_NO_QUESTION_RE.search(t) or len(t.split()) <= 8):
        return "command"
    return "chat"


def _veto_used() -> bool:
    try:
        return bool((_sm.get().get("veto") or {}).get("used"))
    except Exception:
        return False


def check(text: str, is_cmd: bool | None = None, critical: bool | None = None) -> dict:
    """Veto/ton kararını verir.

    Dönen: {allowed, mode, is_command, critical, reason}
      mode: normal | cold | grudging | veto
    `veto` dönerse hak **burada** tüketilir; çağıran isteği uygulamamalıdır.
    """
    t = str(text or "")
    cmd = classify(t) == "command" if is_cmd is None else bool(is_cmd)
    crit = is_critical(t) if critical is None else bool(critical)
    furious = _mood.is_furious()
    sulking = _mood.is_sulking()
    annoyed = _mood.label() in ("annoyed", "angry", "sulk")

    if crit:
        # Asla veto yok; ton yalnızca sertleşebilir.
        mode = "grudging" if (furious or sulking or annoyed) else "normal"
        return {"allowed": True, "mode": mode, "is_command": True, "critical": True, "reason": "critical"}

    if furious and cmd and not _veto_used():
        try:
            ax = _mood.emotion_axes()
            _sm.mark_veto(reason=t[:160], anger=float(ax.get("anger") or 0.0))
        except Exception:
            _swallowed()
        return {"allowed": False, "mode": "veto", "is_command": True, "critical": False, "reason": "furious_veto"}

    if furious or sulking or annoyed:
        return {
            "allowed": True,
            "mode": "grudging" if cmd else "cold",
            "is_command": cmd,
            "critical": False,
            "reason": "angry" if furious else "sulking",
        }
    return {"allowed": True, "mode": "normal", "is_command": cmd, "critical": False, "reason": "ok"}


def tone_mode(text: str, is_cmd: bool | None = None) -> str:
    """Yalnızca ton modu (yan etkisiz): normal | cold | grudging.

    `check()`'ten farkı: veto hakkını **tüketmez**; hızlı yol cevaplarını
    biçimlendirmek için güvenle çağrılabilir.
    """
    cmd = classify(text) == "command" if is_cmd is None else bool(is_cmd)
    furious = _mood.is_furious()
    sulking = _mood.is_sulking()
    annoyed = _mood.label() in ("annoyed", "angry", "sulk")
    if furious or sulking or annoyed:
        return "grudging" if cmd else "cold"
    return "normal"


# ---------------------------------------------------------------- C3: öfkeyle ret (yalnız bayrak canlilik.v1 açık)
# Ret Lucy'nin kararıdır: `offer` yalnız "bu isteği reddetmek senin elinde" der; kararı brain turunda model verir
# (cevabın sonunda `[ret: kısa neden]`). Korunan iş ayrımı YAPISALDIR (ADR-043 arayüz adları; kelime değil, K2): her
# `durum_degisikligi` (sus, dur, uyu, programı kapat, vazgeç…), `REDDEDILEBILIR` dışındaki her yetenek ailesi (yeni bir
# aile de varsayılan olarak korunur), ailesi reddedilebilir olmayan hızlı iş ve Anlama'nın `ciddi` okuması. Sayaç yok
# (K3): üst üste reddetmeyi ret sonrası öfkenin boşalması (`ic_dunya.ofke.ret_bosalma`, soul/mood.note_refusal) ve
# Eray'ın gönül alması doğal olarak frenler. Öfke bandı modelin duygu bloğunda gördüğü his bandıdır (yeni sayı yok).
REDDEDILEBILIR = frozenset({"video", "sekme", "uygulama", "medya", "ekran", "anlatim", "web", "tarayici"})
KORUNAN_YETENEKLER = frozenset({"sistem", "silme", "unutma", "geri_getirme", "is_yonetimi", "zamanlama", "dosya",
                                "bellek", "arka_plan", "diger"})
# Reddedilebilir ailedeki DURDURMA / KISMA hızlı işleri (şema `HIZLI_EYLEMLER` adları; yapısal): çalanı duraklatmak ya
# da sesi kısmak bir "dur / sus"tur, öfkede de hiç reddedilmez. Hedef düzeyindeki durdurma/kapatmanın yapısal işareti
# yoktur; onu teklif satırındaki koşulla model anlar (Eray'ın sözünde kelime listesi yok).
KORUNAN_HIZLI = frozenset({"medya_oynat_duraklat", "ses_kis"})
_OFKE_BANTLARI = ("belirgin", "yoğun")   # soul/affect/snapshot._level his bantları
# Biçim işi (ADR-043: yalnız Lucy'nin kendi yazdığı etiket); kapanmamış etiket satır sonuna kadar.
_RET_RE = re.compile(r"\[\s*ret\s*:\s*([^\[\]\n]*)\]?", re.IGNORECASE)


def _protected(anlam) -> bool:
    """Korunan iş mi? Yapısal: durum değişikliği, korunan aile (karışık istek dahil), hızlı işin ailesi, durdurma/kısma
    hızlı işi (`KORUNAN_HIZLI`), `ciddi`."""
    if bool(getattr(anlam, "ciddi", False)) or tuple(getattr(anlam, "durum_degisikligi", ()) or ()):
        return True
    if any(str(getattr(h, "yetenek", "")) not in REDDEDILEBILIR for h in getattr(anlam, "hedefler", ()) or ()):
        return True
    from core.understanding.capabilities import HIZLI_AILE

    ads = [str(getattr(q, "ad", "")) for q in getattr(anlam, "hizli_eylem", ()) or ()]
    return any(ad in KORUNAN_HIZLI or HIZLI_AILE.get(ad) not in REDDEDILEBILIR for ad in ads)


def offer(anlam, axes: dict | None = None) -> dict | None:
    """Ret teklifi: {"istek", "ofke"} ya da None. None: bayrak kapalı, anlam yok, söz Lucy'ye değil, iş yok, korunan
    iş, öfke duygu bloğunda "belirgin" bandın altında. `axes` verilmezse duygu otoritesinden okunur (salt okunur)."""
    if anlam is None or not _mood._canlilik():
        return None
    if getattr(anlam, "kime", "") != "lucy" or not (getattr(anlam, "hedefler", ()) or getattr(anlam, "hizli_eylem", ())):
        return None
    if _protected(anlam):
        return None
    try:
        ax = _mood.emotion_axes() if axes is None else axes
        anger = float(ax.get("anger") or 0.0)
    except (OSError, ValueError, TypeError, AttributeError):
        _swallowed()
        return None
    from soul.affect.snapshot import _level

    his = _level(anger)
    if his not in _OFKE_BANTLARI:
        return None
    return {"istek": str(getattr(anlam, "anlam", "") or "")[:120], "ofke": f"{his} öfke"}


def prompt_line(anlam) -> str:
    """Brain dinamik bloğu için tek satır (teklif yoksa ""). Sayı içermez; söz ve karar modelin. Toplamdır: duygu ya da
    anlam okunamazsa "" döner, brain turuna hiçbir istisna sızmaz."""
    try:
        o = offer(anlam)
    except (ImportError, AttributeError, TypeError, ValueError, KeyError, OSError):
        _swallowed()
        return ""
    if o is None:
        return ""
    return (f"[ÖFKEYLE RET — senin kararın]: İçinde {o['ofke']} var. Eray senden şunu istiyor: «{o['istek']}». Yapıp "
            "yapmamak senin kararın. Yaparsan söylenerek yap. Yapmazsan hiçbir araç çağırma ve cevabının en sonuna "
            "[ret: kısa neden] yaz (sesli okunmaz). Ama istek bir şeyi durdurmak, susturmak, sesini kısmak ya da "
            "kapatmaksa reddetme, hemen yap. Eray gerçekten ihtiyacı olduğunu söylerse inat etme. Bundan sonra gelen "
            "bir ön arama sonucu (ÖN SONUÇ) da kararın senin olduğunu değiştirmez.")


def note_reply(raw: str, acted: bool, now: float | None = None) -> str:
    """Lucy'nin cevabındaki `[ret: …]`: o turda araç çağrılmadıysa (`acted` False) ret kaydı (`state_manager.mark_veto`)
    + öfkenin bir kısmı boşalır ve neden kaydı (`mood.note_refusal`). Araç çağrıldıysa, etiket yoksa ya da bayrak
    kapalıysa hiçbir şey yazılmaz (""). Dönüş: etiketin nedeni (boşsa "ret"). Hiçbir kilit tutulmadan çağrılır."""
    if acted or not _mood._canlilik():
        return ""
    m = _RET_RE.search(str(raw or ""))
    if not m:
        return ""
    reason = " ".join(m.group(1).split())[:160]
    try:
        anger = float(_mood.emotion_axes().get("anger") or 0.0)
    except (OSError, ValueError, TypeError):
        _swallowed()
        anger = 0.0
    _sm.mark_veto(reason=reason, anger=anger)
    _mood.note_refusal(reason, now=now)
    return reason or "ret"
