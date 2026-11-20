"""Kıskançlık — Faz 2; Adım 3 / Task 4 (ADR-044, vizyon §3 "Sıfır yapaylık").

Tetikleyici: ekranda başka bir yapay zekâ uygulamasının penceresi (ChatGPT, Claude, Character.AI, Gemini, Copilot…).
İlgisizlik sitemi artık sabit süreyle değil; Lucy sıkılınca ve uygun anda core.mind.initiative 'callout' ile gelir.

**Bayrak `canlilik.v1` açık (yeni yol):** rakibin kimliği SÜREÇTEN gelir (`tools/window_state.other_ai_titles` →
Ekran Durumu → `screen.rival_ai` olayı; başlıktaki "Claude" kelimesi rakip demek değildir). Olayın TEK abonesi bu
modüldür (yüklenince; C3 — duygunun sahibi). Yeni beliren rakip `kiskanclik` dürtüsünü ve duyguyu besler
(`note_rivals`): miktar persona `ic_dunya.besleme.rakip_ai` × Eray'a yakınlık × yenilik (rakibin son GÖRÜNDÜĞÜ andan bu
yana, kanalın kendi sönme süresiyle: başka pencerenin arkasında kalıp dönen rakip yeni değildir). Duygu neden kaydıyla
duygu otoritesine gider (`affect.appraise(AffectEvent("rival"))` → `mood.apply_rival`: önce sönme, mevcut kırgınlıkla
azalan etki, yakın bağda derinleşmeyen hafif kırgınlık; C3 K4). Söz dürtü ateşlenince initiative tick'inden
VoiceGate ile modelden doğar (`speech_hint` modele yalnız durumu anlatır; hazır replik yok). Metin kipinde
kendiliğinden söz yoktur (E1): duygu ve neden kaydolur, Lucy'nin sonraki cevabı bilir. Omni kapalıysa olay yoktur,
kıskançlık da (K5).
Tarama döngüsü, 60 sn tarama aralığı ve 300 sn bekleme yoktur.

**Bayrak kapalı (eski yol):** 60 sn'lik arka plan taraması (`start_background` → `check`), başlık kalıbıyla algılama,
5 dk bekleme (`mood.json` içinde). Söz yine modelden (interaction_react → brain.inner_voice); hazır replik yok.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import math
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
    "seen": {},          # yeni yol: rakip başlığı → en son görüldüğü an (yenilik hesabı)
    "last_rival": "",    # yeni yol: en son beliren rakip (söz isteği için)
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
    """Eray'ın Lucy'yle gerçek etkileşimini kaydet (ilgisizlik sayacını sıfırlar)."""
    with _LOCK:
        _STATE["last_user_at"] = float(now if now is not None else time.time())


def reset() -> None:
    """Test/teşhis: tüm zaman damgalarını sıfırla (cooldown hariç)."""
    with _LOCK:
        now = time.time()
        _STATE.update(last_user_at=now, last_scan=0.0, last_ai_at=0.0, last_neglect_at=0.0, seen={}, last_rival="")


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


def _novelty(name: str, now: float, tau: float) -> float:
    """Kilit altında çağrılır. Rakip ne kadar yeni? Hiç görülmediyse 1; en son GÖRÜNDÜĞÜ andan (belirdiği andan değil)
    bu yana geçen sürenin kanalın kendi sönme süresine oranıyla yeniden yenidir: başka bir pencerenin arkasında kalıp
    geri gelen rakip yeni değildir. Sayaç ya da bekleme süresi değil: dürtünün kendi akışı."""
    last = _STATE["seen"].get(name)
    if last is None:
        return 1.0
    return 1.0 - math.exp(-max(0.0, now - float(last)) / max(1.0, tau))


def note_rivals(titles, now: float | None = None, gone=()) -> float:
    """Ekran Durumu'nda rakip YZ pencereleri değişti (`screen.rival_ai`; kimlik süreçten). `titles`: yeni belirenler —
    kıskançlık dürtüsünü ve duyguyu yenilikleri kadar besler; `gone`: görünmez olanlar — son görüldükleri an kaydedilir.
    SÖYLEMEZ (söz dürtü ateşlenince initiative tick'inden). Bayrak kapalıyken etkisiz. Katılan dürtü döner."""
    if not _canlilik():
        return 0.0
    t = time.time() if now is None else float(now)
    with _LOCK:
        for name in _clean(gone):
            _mark_visible(name, t)
    names = _clean(titles)
    if not names:
        return 0.0
    from core.mind import initiative, urges

    tau = float(urges.params()["kanallar"]["kiskanclik"]["tau_sn"])
    yakinlik = _closeness()
    total = 0.0
    for name in names:
        with _LOCK:   # yenilik okuması ve "görüldü" yazımı tek kilitte (aynı anda iki olay aynı rakibi iki kez saymaz)
            scale = yakinlik * _novelty(name, t, tau)
            _mark_visible(name, t)
            _STATE["last_rival"] = name
        total += initiative.feed_event("kiskanclik", "rakip_ai", scale=scale, reason=f"rakip YZ: {name[:60]}")
        if scale > 0.0:
            # Duygu otoritesine neden kaydıyla (C3 K4): mood önce zamanı söndürür, sonra güç × (1 − sönmüş kırgınlık)
            # ekler (zaten kırgınken yeni rakip kırgınlığı daha az büyütür; alt-tab doyurmaz). Kilit sırası: buraya
            # hiçbir kilit altında gelinmez (jealousy_guard → affect → mood; dürtü beslemesi de mood kilidi dışında).
            try:
                from soul import affect

                affect.appraise(affect.AffectEvent("rival", text=name, intensity=scale))
            except (ImportError, ValueError, TypeError, OSError):
                _swallowed()
    try:
        from core import emotion_sync

        emotion_sync.push(force=True)
    except (ImportError, RuntimeError, OSError):
        _swallowed()
    return total


def _on_rival_ai(titles=(), gone=(), **_p) -> None:
    """Olay girişi (`screen.rival_ai`; perception/screen_state, Omni açıkken): duygunun sahibi burası (tek abonelik,
    tek besleme). Bayrak kapalıyken etkisiz (eski yol 60 sn taraması). Omni kapalıysa olay yoktur, kıskançlık da yoktur
    (K5: Lucy görmediği şeyi kıskanmaz)."""
    if not _canlilik():
        return
    note_rivals(titles, gone=gone)


def speech_hint() -> str:
    """Kıskançlık dürtüsü ateşlendiğinde modele verilen DURUM (hazır cümle değil): rakip kim, şu an görünüyor mu.
    Ne söyleyeceğine, söyleyip söylemeyeceğine Lucy o anki haline göre karar verir."""
    try:
        from perception import screen_state

        visible = tuple(screen_state.snapshot().ai_windows)
    except ImportError:
        visible = ()
    with _LOCK:
        last = str(_STATE.get("last_rival") or "")
    if visible:
        names = " ve ".join(f"«{t[:60]}»" for t in visible[:2])
        where = f"Ekranda şu an {names} açık: başka bir yapay zekâ uygulaması (sen değilsin)."
    elif last:
        where = f"Az önce ekranda «{last[:60]}» açıktı: başka bir yapay zekâ uygulaması (sen değilsin)."
    else:
        return ""
    return (f"{where} İçinde bir kıskançlık kıpırdıyor. Söyleyip söylemeyeceğin, nasıl söyleyeceğin sana kalmış; "
            "o anki ruh haline ve Eray'la aranıza göre kendi sözünle. Söyleyecek gerçek bir şey yoksa SADECE "
            "[SESSIZ] yaz.")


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
