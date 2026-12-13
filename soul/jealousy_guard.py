"""Kıskançlık — Faz 2; Adım 3 / Task 4 (ADR-044, vizyon §3 "Sıfır yapaylık"); CT1 B2 (ilişkiden doğar).

İlgisizlik sitemi artık sabit süreyle değil; Lucy sıkılınca ve uygun anda core.mind.initiative 'callout' ile gelir.

Kıskançlık AI pencere adından değil, İLİŞKİDEN doğar (CT1 B2, bulgu 9).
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
Lucy'nin sonraki cevabı bilir.
- C6: Lucy'nin önerisini Eray reddetti (`will.on_answer` ret) VE o anda yapısal bir neden var: ön planda başka bir YZ
  (`front_rival`) ya da Eray'ın aklı başka bir işte (`initiative.work_activity` ∈ oyun / izliyor / odaklı iş):
  `note_turned_down` — `ic_dunya.besleme.geri_cevrilme` × yakınlık × Anlama güveni. Neden yoksa beslemez (ret
  kırgınlığı zaten will'in ukde yolunda; aynı olay iki kez sayılmaz). Söz metni okunmaz (ADR-043).
Duyarlılık (C6): Lucy'nin `kiskanclik` hedefli izlenimi (`rapport.tilt("kiskanclik")`, −1..1) her beslemeyi
(1 + eğim) ile çarpar — "Eray kıskanmamdan hoşlanmıyor" izlenimi azaltır.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import threading
import time

from soul import mood as _mood

_LOCK = threading.Lock()
_STATE: dict = {
    "last_user_at": time.time(),
    "seen": {},          # rakip başlığı → en son görüldüğü an (bağlam)
    "last_rival": "",    # en son beliren rakip (bağlam kaydı; söz isteğine kendiliğinden girmez)
    # Kıskançlığın şu anki nedeni YAPISAL olarak bir rakip pencereye bağlıysa onun adı (yalnız cevapsız
    # seslenme: Eray o sırada o penceredeydi). Söz isteğinde bağlam; kalıcı neden / defter metnine yazılmaz.
    "iliskili_rakip": "",
}
# Mühendislik (davranış sayısı değil): görülen rakip kaydı RAM'de sınırsız büyümesin.
_SEEN_MAX = 32


def mark_activity(now: float | None = None) -> None:
    """Eray'ın Lucy'yle gerçek etkileşiminin anını yaz."""
    with _LOCK:
        _STATE["last_user_at"] = float(now if now is not None else time.time())


def reset() -> None:
    """Test/teşhis: zaman damgasını ve rakip bağlamını sıfırla."""
    with _LOCK:
        now = time.time()
        _STATE.update(last_user_at=now, seen={}, last_rival="",
                      iliskili_rakip="")


# ---------------------------------------------------------------- ilişkiden doğan kıskançlık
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
    geliştiriyor olabilir; kıskançlık ilişkiden doğar: `note_preferred_other`, `note_ignored_for_rival`). Katılan
    dürtü döner (her zaman 0)."""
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


def _sensitivity() -> float:
    """C6: jealousy sensitivity from Lucy's `kiskanclik` impression (rapport is the single authority): 1 + tilt."""
    try:
        from core.mind import rapport

        return max(0.0, 1.0 + float(rapport.tilt("kiskanclik")))
    except (ImportError, TypeError, ValueError, OSError):
        _swallowed()
        return 1.0


# Eray's own activity that structurally takes his attention away from Lucy (initiative catalog; meetings excluded).
_DIKKAT_BASKA = ("oyun", "izliyor", "odaklı_iş")


def _attention_elsewhere() -> str:
    """Eray's current real work (screen classification, chat ignored) if it is an absorbing one, else ""."""
    try:
        from core.mind import initiative

        work = str(initiative.work_activity() or "")
    except (ImportError, AttributeError):
        return ""
    return work if work in _DIKKAT_BASKA else ""


def note_turned_down(guven: float = 1.0, now: float | None = None) -> float:
    """C6 (CT1 handoff): Eray turned down Lucy's proposal (`will.on_answer` ret, not urgent). Jealousy is fed only on a
    structural cause: another AI app is in front, or Eray is absorbed in his own activity. Otherwise 0 (the refusal's
    hurt stays on will's path). `besleme.geri_cevrilme × closeness × guven × sensitivity`, saturating like
    `note_preferred_other`; firing stays probabilistic. Returns the amount fed."""
    try:
        g = max(0.0, min(1.0, float(guven)))
    except (TypeError, ValueError):
        return 0.0
    rival = front_rival()
    elsewhere = "" if rival else _attention_elsewhere()
    if g <= 0.0 or not (rival or elsewhere):
        return 0.0
    from core.mind import initiative, urges

    try:
        tavan = float(urges.params()["besleme"]["geri_cevrilme"])
    except (KeyError, TypeError, ValueError):
        return 0.0
    if tavan <= 0.0:
        return 0.0
    doyum = max(0.0, 1.0 - urges.level("kiskanclik", now=now) / tavan)
    with _LOCK:
        _STATE["iliskili_rakip"] = rival[:60] if rival else ""
    reason = ("Eray önerini geri çevirdi, başka bir yapay zekâyla meşguldü" if rival
              else "Eray önerini geri çevirdi, aklı kendi işindeydi")
    fed = initiative.feed_event("kiskanclik", "geri_cevrilme", scale=_closeness() * g * _sensitivity() * doyum,
                                reason=reason)
    if fed > 0.0:
        _log_reason(f"kıskançlık beslendi (geri çevrilme, {'rakip' if rival else elsewhere})")
    return fed


def _log_reason(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "kiskanclik", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def note_preferred_other(siddet: float, who: str = "", now: float | None = None) -> float:
    """Anlama tutumu `baskasini_tercih` (CT1 B2): Eray Lucy'nin yapabileceği bir işi başkasına (başka bir yapay zekâya)
    yaptırıyor. Kıskançlık dürtüsünü `ic_dunya.besleme.baskasini_tercih × yakınlık × siddet` kadar besler; dürtü zaten
    doluysa daha az (doygunluk: düzey bu besleme değerine yaklaşır, üstüne çıkmaz — aynı söz art arda Lucy'yi kesin
    söze itmez; söz olasılıklı ateşlemeyle doğar). Duyguyu neden kaydıyla işler ("Eray yapabileceğin bir işi başkasına
    yaptırıyor"; pencere adı YOK). `siddet`: tutumun şiddeti (çağıran Anlama güveniyle çarpar: belirsiz okuma küçük
    besler). `who`: geriye uyum / ileride Anlama rakibi yapısal verirse bağlam; bugün kalıcı neden, defter ve söz
    isteği metnine YAZILMAZ (sözün o rakibi andığı yapısal olarak bilinmiyor; ekrandaki pencere adı her cevapta
    "Claude" tikini geri getirir — CT1 B2). `now`: doygunluk hesabının anı (None = şimdi). SÖYLEMEZ. Katılan dürtü döner."""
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
    strength = min(1.0, _closeness() * s * _sensitivity())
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
    bağlı). Katılan dürtü döner."""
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
    return initiative.feed_event("kiskanclik", "yok_sayilma_rakip", scale=_closeness() * lv * _sensitivity(),
                                 reason="Eray seslenmeni yanıtsız bıraktı, başka bir yapay zekâyla meşguldü")


def _on_rival_ai(titles=(), gone=(), **_p) -> None:
    """Olay girişi (`screen.rival_ai`; perception/screen_state, Omni açıkken): kıskançlığın sahibi burası (tek
    abonelik). CT1 B2: rakip penceresi yalnız bağlam olarak kaydolur, beslemez. Claude penceresi rakip sayılmaz
    (`tools/window_state.OTHER_AI_PROCS`; Eray 2026-11-29): Lucy'nin geliştirildiği yerdir, bilgisi `core/self_knowledge`."""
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


# Rakip YZ olayının tek abonesi (modül yüklenince). Metin kipinde `mind.dialog_loop`, sesli
# kipte `core.mind.initiative` bu modülü yükler.
try:
    from core import bus as _bus

    _bus.subscribe(_bus.SCREEN_RIVAL_AI, _on_rival_ai, module="jealousy_guard")
except (ImportError, ValueError):
    _swallowed()
