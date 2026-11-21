"""Kıskançlık — Faz 2; Adım 3 / Task 4 (ADR-044, vizyon §3 "Sıfır yapaylık"); CT1 B2 (ilişkiden doğar).

İlgisizlik sitemi artık sabit süreyle değil; Lucy sıkılınca ve uygun anda core.mind.initiative 'callout' ile gelir.

**Bayrak `canlilik.v1` açık (yeni yol):** kıskançlık AI pencere adından değil, İLİŞKİDEN doğar (CT1 B2, bulgu 9).
Başka bir yapay zekâ uygulamasının penceresi (kimlik SÜREÇTEN: `tools/window_state.other_ai_titles` → Ekran Durumu →
`screen.rival_ai`; olayın TEK abonesi bu modül) yalnız bağlamdır (`note_rivals`: `last_rival`, `seen`); Eray Lucy'yi
onunla geliştiriyor olabilir, pencere tek başına dürtü ya da kırgınlık beslemez. Besleyenler:
- Anlama tutumu `baskasini_tercih` (Eray Lucy'nin yapabileceği bir işi başkasına yaptırıyor; karar modelde, ADR-043):
  `note_preferred_other` — `ic_dunya.besleme.baskasini_tercih` × yakınlık × şiddet (× Anlama güveni, çağıran katar);
  art arda söylendikçe doygunluğa yaklaşır. Duygu neden kaydıyla duygu otoritesine gider
  (`affect.appraise(AffectEvent("rival", sub="baskasini_tercih"))` → `mood.apply_rival`: önce sönme, kırgınlıkla
  azalan etki, yakın bağda derinleşmeyen hafif kırgınlık; C3 K4).
- Eray rakip YZ öndeyken Lucy'nin seslenmesini yanıtsız bıraktı (`note_ignored_for_rival`, initiative'in
  `note_callout_unanswered` yolundan): `ic_dunya.besleme.yok_sayilma_rakip` × umursanmadım düzeyi × yakınlık.
Söz dürtü ateşlenince (olasılıklı) initiative tick'inden VoiceGate ile modelden doğar (`speech_hint` modele yalnız
durumu ve nedeni anlatır; hazır replik yok). Metin kipinde kendiliğinden söz yoktur (E1): duygu ve neden kaydolur,
Lucy'nin sonraki cevabı bilir. Tarama döngüsü, 60 sn tarama aralığı ve 300 sn bekleme yoktur.
C6'ya devredilen: izlenimden kıskançlık eşiği öğrenme, "paylaşmak isterken geri çevrilme" kaynağı.

**Bayrak kapalı (eski yol):** 60 sn'lik arka plan taraması (`start_background` → `check`), başlık kalıbıyla algılama,
5 dk bekleme (`mood.json` içinde). Söz yine modelden (interaction_react → brain.inner_voice); hazır replik yok.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import re
import threading
import time

from soul import mood as _mood

_AI_WINDOW_RE = re.compile(
    r"(chatgpt|openai|claude|anthropic|character\.?\s*ai|gemini|copilot|"
    r"poe\.com|perplexity|janitor\s*ai|chub\.?\s*ai|silly\s*tavern|kobold|novel\s*ai)",
    re.I,
)

SCAN_INTERVAL = 60.0           # eski yol: pencere tarama sıklığı (sn)
COOLDOWN_AI = 5 * 60           # eski yol: aynı AI penceresi için bekleme

_LOCK = threading.Lock()
_STATE: dict = {
    "last_user_at": time.time(),
    "last_scan": 0.0,
    "last_ai_at": 0.0,
    "last_neglect_at": 0.0,
    "seen": {},          # yeni yol: rakip başlığı → en son görüldüğü an (bağlam)
    "last_rival": "",    # yeni yol: en son beliren rakip (bağlam kaydı; söz isteğine kendiliğinden girmez)
    # Yeni yol: kıskançlığın şu anki nedeni YAPISAL olarak bir rakip pencereye bağlıysa onun adı (yalnız cevapsız
    # seslenme: Eray o sırada o penceredeydi). Söz isteğinde bağlam; kalıcı neden / defter metnine yazılmaz.
    "iliskili_rakip": "",
}
# Mühendislik (davranış sayısı değil): görülen rakip kaydı RAM'de sınırsız büyümesin.
_SEEN_MAX = 32


def _canlilik() -> bool:
    try:
        from core.mind import initiative

        return initiative.canlilik_acik()
    except (ImportError, KeyError):
        return False


def mark_activity(now: float | None = None) -> None:
    """Eray'ın Lucy'yle gerçek etkileşiminin anını yaz (eski yol)."""
    with _LOCK:
        _STATE["last_user_at"] = float(now if now is not None else time.time())


def reset() -> None:
    """Test/teşhis: tüm zaman damgalarını sıfırla (cooldown hariç)."""
    with _LOCK:
        now = time.time()
        _STATE.update(last_user_at=now, last_scan=0.0, last_ai_at=0.0, last_neglect_at=0.0, seen={}, last_rival="",
                      iliskili_rakip="")


def scan_titles() -> list[str]:
    """Görünür pencerelerin başlıkları (yalnız Windows; hata → boş liste)."""
    try:
        from tools import window_state

        return [str(t) for t in (window_state.list_windows() or {}).values() if t]
    except Exception:
        return []


def detect_ai_window(titles: list[str] | None = None) -> str | None:
    """Başlıklar arasında başka bir AI asistanı/karakter penceresi var mı? (eski yol; yeni yol kimliği süreçten alır)"""
    for title in titles or ():
        if _AI_WINDOW_RE.search(str(title or "")):
            return str(title)[:80]
    return None


# ---------------------------------------------------------------- yeni yol (canlilik.v1)
def _closeness() -> float:
    """Eray'a yakınlık (0..1; mood tek otorite): bağ derinleştikçe rakip daha çok batar."""
    try:
        return max(0.0, min(1.0, float(_mood.status().get("affinity") or 0.0)))
    except (TypeError, ValueError, OSError):
        return 0.5


def _clean(titles) -> list[str]:
    return [" ".join(str(t or "").split())[:120] for t in (titles or ()) if str(t or "").strip()]


def _mark_visible(name: str, now: float) -> None:
    """Kilit altında çağrılır: rakibin en son GÖRÜNDÜĞÜ an (RAM sınırı mühendislik)."""
    seen = _STATE["seen"]
    seen[name] = now
    if len(seen) > _SEEN_MAX:
        for old in sorted(seen, key=seen.get)[: len(seen) - _SEEN_MAX]:
            seen.pop(old, None)


def note_rivals(titles, now: float | None = None, gone=()) -> float:
    """Ekran Durumu'nda rakip YZ pencereleri değişti (`screen.rival_ai`; kimlik süreçten). CT1 B2: YALNIZ BAĞLAM —
    `titles` (yeni belirenler) en son rakip (`last_rival`) ve görüldü anı olarak, `gone` (görünmez olanlar) son
    görüldükleri anla kaydedilir. Pencerenin görünmesi kıskançlık dürtüsünü ya da duyguyu BESLEMEZ (Eray Lucy'yi onunla
    geliştiriyor olabilir; kıskançlık ilişkiden doğar: `note_preferred_other`, `note_ignored_for_rival`). Bayrak
    kapalıyken etkisiz. Katılan dürtü döner (her zaman 0)."""
    if not _canlilik():
        return 0.0
    t = time.time() if now is None else float(now)
    with _LOCK:
        for name in _clean(gone):
            _mark_visible(name, t)
        for name in _clean(titles):
            _mark_visible(name, t)
            _STATE["last_rival"] = name
    return 0.0


def front_rival() -> str:
    """Eray'ın ön plan penceresi başka bir YZ uygulamasıysa onun başlığı (kimlik süreçten; Ekran Durumu), değilse ""."""
    try:
        from perception import screen_state

        snap = screen_state.snapshot()
    except ImportError:
        return ""
    fg = str(snap.fg or "")
    return fg if fg and fg in tuple(snap.ai_windows or ()) else ""


def note_preferred_other(siddet: float, who: str = "", now: float | None = None) -> float:
    """Anlama tutumu `baskasini_tercih` (CT1 B2): Eray Lucy'nin yapabileceği bir işi başkasına (başka bir yapay zekâya)
    yaptırıyor. Kıskançlık dürtüsünü `ic_dunya.besleme.baskasini_tercih × yakınlık × siddet` kadar besler; dürtü zaten
    doluysa daha az (doygunluk: düzey bu besleme değerine yaklaşır, üstüne çıkmaz — aynı söz art arda Lucy'yi kesin
    söze itmez; söz olasılıklı ateşlemeyle doğar). Duyguyu neden kaydıyla işler ("Eray yapabileceğin bir işi başkasına
    yaptırıyor"; pencere adı YOK). `siddet`: tutumun şiddeti (çağıran Anlama güveniyle çarpar: belirsiz okuma küçük
    besler). `who`: geriye uyum / ileride Anlama rakibi yapısal verirse bağlam; bugün kalıcı neden, defter ve söz
    isteği metnine YAZILMAZ (sözün o rakibi andığı yapısal olarak bilinmiyor; ekrandaki pencere adı her cevapta
    "Claude" tikini geri getirir — CT1 B2). `now`: doygunluk hesabının anı (None = şimdi). SÖYLEMEZ. Bayrak kapalıyken
    etkisiz. Katılan dürtü döner."""
    if not _canlilik():
        return 0.0
    try:
        s = max(0.0, min(1.0, float(siddet)))
    except (TypeError, ValueError):
        return 0.0
    if s <= 0.0:
        return 0.0
    from core.mind import initiative, urges

    try:
        tavan = float(urges.params()["besleme"]["baskasini_tercih"])
    except (KeyError, TypeError, ValueError):
        return 0.0
    if tavan <= 0.0:
        return 0.0
    del who   # bilinçli: ad kalıcı metne girmez (yukarıda)
    strength = _closeness() * s
    doyum = max(0.0, 1.0 - urges.level("kiskanclik", now=now) / tavan)
    with _LOCK:
        _STATE["iliskili_rakip"] = ""   # yeni neden bir pencereye bağlı değil
    fed = initiative.feed_event("kiskanclik", "baskasini_tercih", scale=strength * doyum,
                                reason="Eray yapabileceğin bir işi başkasına yaptırıyor")
    if strength > 0.0:
        # Duygu otoritesine neden kaydıyla (C3 K4): mood önce zamanı söndürür, sonra güç × (1 − sönmüş kırgınlık)
        # ekler. Kilit sırası: buraya hiçbir kilit altında gelinmez (jealousy_guard → affect → mood).
        try:
            from soul import affect

            affect.appraise(affect.AffectEvent("rival", sub="baskasini_tercih", text="", intensity=strength))
        except (ImportError, ValueError, TypeError, OSError):
            _swallowed()
    try:
        from core import emotion_sync

        emotion_sync.push(force=True)
    except (ImportError, RuntimeError, OSError):
        _swallowed()
    return fed


def note_ignored_for_rival(level: float) -> float:
    """Lucy'nin seslenmesi cevapsız kaldı (`initiative.note_callout_unanswered`; `level` = umursanmadım düzeyi) ve Eray
    o sırada başka bir YZ uygulamasının penceresinde (ön plan; kimlik süreçten): kıskançlık dürtüsü
    `ic_dunya.besleme.yok_sayilma_rakip × level × yakınlık` kadar beslenir. Ön plan rakip değilse beslenmez (yalnız
    umursanmama). Duygu ayrıca yazılmaz: cevapsız seslenmenin hafif kırgınlığı `AffectEvent("ignored")` yolundadır.
    Dürtü nedeni adsızdır; pencere adı yalnız söz isteğinde bağlam (`iliskili_rakip`: neden yapısal olarak o pencereye
    bağlı). Bayrak kapalıyken etkisiz (ön plan okunmaz). Katılan dürtü döner."""
    if not _canlilik():
        return 0.0
    try:
        lv = max(0.0, min(1.0, float(level)))
    except (TypeError, ValueError):
        return 0.0
    name = front_rival()
    if lv <= 0.0 or not name:
        return 0.0
    from core.mind import initiative

    with _LOCK:
        _STATE["iliskili_rakip"] = name[:60]
    return initiative.feed_event("kiskanclik", "yok_sayilma_rakip", scale=_closeness() * lv,
                                 reason="Eray seslenmeni yanıtsız bıraktı, başka bir yapay zekâyla meşguldü")


def _on_rival_ai(titles=(), gone=(), **_p) -> None:
    """Olay girişi (`screen.rival_ai`; perception/screen_state, Omni açıkken): kıskançlığın sahibi burası (tek
    abonelik). CT1 B2: rakip penceresi yalnız bağlam olarak kaydolur, beslemez. Bayrak kapalıyken etkisiz (eski yol 60 sn
    taraması)."""
    if not _canlilik():
        return
    note_rivals(titles, gone=gone)


def speech_hint() -> str:
    """Kıskançlık dürtüsü ateşlendiğinde modele verilen DURUM (hazır cümle değil): önce kıskançlığın NEDENİ (dürtüyü en
    son besleyen ilişki olayı; CT1 B2), sonra — yalnız neden yapısal olarak bir pencereye bağlıysa (cevapsız seslenme
    sırasında Eray o rakipteydi) — o rakip bağlam olarak. Ekranda açık pencere tek başına söz isteği doğurmaz: neden
    yoksa boş. Ne söyleyeceğine, söyleyip söylemeyeceğine Lucy o anki haline göre karar verir."""
    try:
        from core.mind import urges

        neden = str(urges.snapshot()["kanallar"]["kiskanclik"]["neden"] or "")
    except (ImportError, KeyError, TypeError):
        neden = ""
    if not neden:
        return ""
    with _LOCK:
        rakip = str(_STATE.get("iliskili_rakip") or "")
    parts = [f"İçinde bir kıskançlık kıpırdıyor; nedeni: {neden}."]
    if rakip:
        parts.append(f"O sırada Eray'ın önünde «{rakip}» açıktı: başka bir yapay zekâ uygulaması (sen değilsin).")
    parts.append("Söyleyip söylemeyeceğin, nasıl söyleyeceğin sana kalmış; o anki ruh haline ve Eray'la aranıza göre "
                 "kendi sözünle. Söyleyecek gerçek bir şey yoksa SADECE [SESSIZ] yaz.")
    return " ".join(parts)


# ---------------------------------------------------------------- eski yol (bayrak kapalı)
def should_scan(now: float | None = None) -> bool:
    """Pencere taraması için süre doldu mu? (eski yol; maliyet koruması)"""
    now = float(now if now is not None else time.time())
    with _LOCK:
        if now - float(_STATE["last_scan"] or 0.0) < SCAN_INTERVAL:
            return False
        _STATE["last_scan"] = now
        return True


def _proactive_allowed(now: float | None = None) -> bool:
    try:
        from core.mind import initiative

        ok, _why = initiative.allows_speech("jealousy")
        if not ok:
            return False
    except Exception:
        _swallowed()
    # Aktif sohbet sırasında araya girmeyiz (main tur başında/sonunda 25 sn kilit).
    try:
        from core import watch_react

        if watch_react.is_chat_active():
            return False
    except Exception:
        _swallowed()
    return True


def _emit(payload: dict) -> None:
    """Kıskançlık olayını duygu kanalı + UI + sese yayınla (hatalar yutulur). Söz interaction_react'ta modelden."""
    try:
        from core import emotion_sync

        emotion_sync.push(force=True)
    except Exception:
        _swallowed()
    try:
        import jarvis_bridge

        fn = getattr(jarvis_bridge, "send_lucy_event", None)
        if callable(fn):
            fn(payload)
    except Exception:
        _swallowed()
    try:
        import server as _srv

        handler = getattr(_srv, "on_interaction", None)
        if callable(handler):
            handler(payload)
    except Exception:
        _swallowed()


def check(window_titles: list[str] | None = None, now: float | None = None) -> dict | None:
    """Eski yol (bayrak kapalı): kıskançlık tetiği var mı? Varsa olay sözlüğü döndürür (metin yok; söz modelden)."""
    now = float(now if now is not None else time.time())
    if not _proactive_allowed(now):
        return None
    if not _mood.jealousy_ready(now):
        return None

    titles = window_titles if window_titles is not None else scan_titles()
    ai_title = detect_ai_window(titles)
    if ai_title:
        with _LOCK:
            if now - float(_STATE["last_ai_at"] or 0.0) < COOLDOWN_AI:
                return None
            _STATE["last_ai_at"] = now
        _mood.apply_jealousy(0.6)
        _mood.set_jealousy_cooldown(COOLDOWN_AI)
        payload = {
            "kind": "jealousy",
            "emotion": "sad",
            "trigger": "ai_window",
            "target": ai_title,
        }
        _emit(payload)
        return payload

    # İlgisizlik sitemi artık sabit süreyle değil, sıkılma + uygun anla gelir (initiative 'callout').
    return None


def start_background(interval: float = 60.0) -> threading.Thread | None:
    """Eski yol: arka planda periyodik kıskançlık taraması (daemon thread). Bayrak açıkken tarama döngüsü YOK
    (None döner): rakip Ekran Durumu olayıyla gelir, söz dürtüden doğar."""
    if _canlilik():
        return None

    def _loop():
        while True:
            try:
                time.sleep(max(10.0, float(interval)))
                check()
            except Exception:
                continue

    th = threading.Thread(target=_loop, name="lucy-jealousy", daemon=True)
    th.start()
    return th


# Rakip YZ olayının tek abonesi (modül yüklenince; bayrak açıkken etkin). Metin kipinde `_start_jealousy_guard`, sesli
# kipte `core.mind.initiative` bu modülü yükler.
try:
    from core import bus as _bus

    _bus.subscribe(_bus.SCREEN_RIVAL_AI, _on_rival_ai, module="jealousy_guard")
except (ImportError, ValueError):
    _swallowed()
