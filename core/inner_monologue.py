"""Otonom iç monolog: Lucy uzun süre sessiz kalınca veya ekran değişince
kendi içinden kısa, özgün bir cümle söyler.

Statik replik yoktur; metin `Jarvis.inner_voice` üzerinden LLM'den gelir.
Konuşma sırasında, kullanıcı konuşurken, sohbet kilidi varken ve proaktif
mod kapalıyken susar.

`canlilik.v1` açık (ADR-044, Adım 3): "düşünmek" ile "söylemek" ayrıdır. Ekran değişimi ya da inisiyatif tetiği bir
DÜŞÜNCE doğurur (`think`): düşünce özel iç sese (`core/mind/private_voice`) yazılır ve gücü oranında `ic_ses`
dürtüsünü besler. Söz yalnız o dürtü ateşlenince doğar (`speak` → VoiceGate; söylenen düşünce işaretlenir). En az ara,
saatlik tavan ve izleme yorumundan sonraki blok yoktur. Bayrak kapalıyken eski yol aynen.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import math
import random
import threading
import time
from collections import deque

_lock = threading.Lock()
_state = {
    "started": False,
    "thread": None,
    "stop": threading.Event(),
    "speaker": None,
    "listener": None,
    "brain": None,
    "last_user": 0.0,
    "last_spoke": 0.0,
    "last_screen": 0.0,
    "screen_dirty": False,
    # Bayrak açık: Ekran Durumu'ndan son ANLAMLI değişim (sayfa / izlenen içerik) — (an, yenilik, tür, kimlik).
    "meaningful": None,
    "seen_pages": deque(maxlen=32),   # mühendislik (RAM sınırı): yenilik için son görülen sayfa kimlikleri
    "times": deque(maxlen=32),
    "lines": deque(maxlen=12),
    "skipped": "",
    "spoken": 0,
}

LOOP_SEC = 5.0
MIN_GAP_SEC = 45.0
MIN_USER_QUIET_FOR_SCREEN = 20.0
SCREEN_SETTLE_SEC = 8.0
MAX_PER_HOUR = 12


def _canlilik() -> bool:
    from core.mind import initiative

    return initiative.canlilik_acik()


def _busy() -> bool:
    """Konuşmacı / dinleyici / proaktif kip / sohbet. Bayrak kapalıyken eski "izleme yorumundan sonra 30 sn" bloğu da
    (bayrak açıkken yok: zemin ve dürtü karar verir; `initiative.canlilik_acik`)."""
    live = _canlilik()
    sp = _state.get("speaker")
    li = _state.get("listener")
    try:
        if sp is not None and sp.is_speaking():
            return True
    except Exception:
        return True
    try:
        if li is not None and li.is_user_speaking():
            return True
    except Exception:
        return True
    try:
        from core import state_manager
        if not state_manager.can("proactive"):
            _state["skipped"] = "state_locked"
            return True
    except Exception:
        _swallowed()
    try:
        from core import watch_react
        if watch_react.is_chat_active():
            _state["skipped"] = "chat_active"
            return True
        if live:
            return False
        last_watch = float((watch_react.status() or {}).get("last_at") or 0.0)
        if last_watch and (time.monotonic() - last_watch) < 30.0:
            _state["skipped"] = "watch_recent"
            return True
    except Exception:
        _swallowed()
    return False


def _own_window_active() -> bool:
    try:
        from body import pet_windows
        own = pet_windows.get_own_hwnds()
        if not own:
            return False
        import ctypes
        return int(ctypes.windll.user32.GetForegroundWindow() or 0) in own
    except Exception:
        return False


def _context() -> str:
    parts = []
    # Tekil bilinç snapshot'ı: ruh hali + duruş aynı kaynaktan.
    try:
        from core import consciousness

        snap = consciousness.snapshot()
        parts.append(f"Ruh hali: {snap.get('label')}")
        parts.append(f"Duruş: {snap.get('pose')}")
    except Exception:
        _swallowed()
    try:
        from core.screen_watcher import get_screen_change_status
        ev = get_screen_change_status() or {}
        if ev.get("changed") and (time.time() - float(ev.get("ts") or 0.0)) < 120:
            parts.append(f"Ekranda son değişim: {ev.get('active_window') or 'bilinmiyor'}")
    except Exception:
        _swallowed()
    try:
        from tools.window_state import foreground_title
        fg = foreground_title()
        if fg and not _own_window_active():
            parts.append(f"Ön plan penceresi: {fg}")
    except Exception:
        _swallowed()
    try:
        from tools import video
        if video.is_listening():
            desc = video.last_frame_desc()
            if desc:
                parts.append(f"İzlenen sahne: {desc}")
    except Exception:
        _swallowed()
    if _own_window_active():
        parts.append("Ön planda kendi penceren var; bunu sahne sanma.")
    return "\n".join(parts)


def note_user_activity() -> None:
    with _lock:
        _state["last_user"] = time.monotonic()


def note_screen_change(ev=None) -> None:
    try:
        if isinstance(ev, dict) and ev.get("changed") is False:
            return
        active = str((ev or {}).get("active_window") or "").casefold()
        if "jarvis" in active or _own_window_active():
            return  # kendi penceremizin hareketi sahne değişimi sayılmasın
    except Exception:
        _swallowed()
    with _lock:
        _state["last_screen"] = time.monotonic()
        _state["screen_dirty"] = True


def note_lucy_spoke(text: str = "") -> None:
    with _lock:
        _state["last_spoke"] = time.monotonic()
        _state["times"].append(time.monotonic())
        if text:
            _state["lines"].append(str(text)[:180])
    if text:
        try:
            from core import consciousness

            consciousness.note_line(str(text))
        except Exception:
            _swallowed()


def recent_lines(limit: int = 8) -> list[str]:
    """İç monologun son cümleleri (bilinç snapshot'ı için)."""
    with _lock:
        return list(_state["lines"])[-max(1, int(limit)):]


def _should_try(now: float) -> tuple[bool, str]:
    """Ekran değişimi olayı (sahne oturdu, kullanıcı bir süredir sessiz) iç sese uygun mu?
    Sessizlik/sıkılma tetikleri artık core.mind.initiative'de (rastgele zamanlayıcı yok)."""
    with _lock:
        if now - float(_state["last_spoke"] or 0.0) < MIN_GAP_SEC:
            return False, "min_gap"
        recent = [t for t in _state["times"] if now - t <= 3600]
        if len(recent) >= MAX_PER_HOUR:
            return False, "hour_limit"
        screen_due = (
            bool(_state["screen_dirty"])
            and (now - float(_state["last_screen"] or 0.0)) >= SCREEN_SETTLE_SEC
            and (now - float(_state["last_user"] or 0.0)) >= MIN_USER_QUIET_FOR_SCREEN
        )
        return screen_due, ("screen" if screen_due else "not_due")


# Ekran Durumu olaylarından izlenen / bakılan şeyin KENDİSİNİN değiştiği anlar (biçim: olay türü). Başlık kıpırtısı
# (terminal spinner, sekme sayacı, odak değişimi) düşünce doğurmaz.
_ANLAMLI_EKRAN = ("page_changed", "media_changed", "playback_started")
# Düşünme kararının zarı (testte tohumlanır).
_RNG = random.Random()


def _ozel_ses() -> dict:
    from core.mind import urges

    return urges.params()["ozel_ses"]


def _drive() -> float:
    """İç dürtü (0..1): sıkılma ya da oyunbazlık (merak dürtüsü C4'te gelir; o zamana dek oyunbazlık onun yerine)."""
    try:
        from soul import mood
        from core.mind import initiative

        playful = float((mood.emotion_axes() or {}).get("playful", 0.0))
        return max(0.0, min(1.0, max(playful, initiative.boredom())))
    except (ImportError, TypeError, ValueError):
        return 0.0


def _input_idle() -> float:
    """Eray'ın klavye/fare girdisinden bu yana geçen süre (initiative algısının son değeri; tek kaynak)."""
    try:
        from core.mind import initiative

        return float(initiative.last_context().idle_sec)
    except (ImportError, AttributeError, TypeError, ValueError):
        return 0.0


def _quiet() -> float:
    """Eray'ın şu an sessizliği (0..1): konuşuyorsa / sohbet canlıysa (zemin canlılığı) ve yazıyorsa (girdi canlılığı,
    `ozel_ses.girdi_tau_sn` ile söner) düşünce bastırılır — sabit "N sn sessiz kal" kapısı yok."""
    try:
        from core.mind import urges

        z = urges.floor_state()
        if z["holder"] == "eray":
            return 0.0
        live = float(z["liveliness"])
    except (ImportError, KeyError, TypeError, ValueError):
        live = 0.0
    typing = math.exp(-max(0.0, _input_idle()) / float(_ozel_ses()["girdi_tau_sn"]))
    return max(0.0, (1.0 - live) * (1.0 - typing))


def _wants_to_think(novelty: float) -> bool:
    """İçinden bir düşünce geçer mi? Olasılıklı: `p = 1 - exp(-dusunme · yenilik · iç dürtü · sessizlik)`. Kota yok."""
    p = 1.0 - math.exp(-float(_ozel_ses()["dusunme"]) * max(0.0, float(novelty)) * _drive() * _quiet())
    return _RNG.random() < p


def _should_think(now: float) -> bool:
    """Bayrak açık: ANLAMLI bir ekran değişimi (sayfa / izlenen içerik) yerleştiyse (mühendislik: `SCREEN_SETTLE_SEC`,
    kare oturmadan bakılmaz) düşünme kararı verilebilir. Söz değil; en az ara ya da saatlik tavan yok."""
    with _lock:
        m = _state.get("meaningful")
        return bool(m) and (now - float(m[0])) >= SCREEN_SETTLE_SEC


def note_screen_state(kind: str = "", page_title: str = "", page: str = "", now: float | None = None) -> None:
    """Ekran Durumu olayı (bayrak açık): anlamlı değişimi yeniliğiyle kaydet (görülmüş sayfa daha az yeni)."""
    if kind not in _ANLAMLI_EKRAN:
        return
    key = " ".join(str(page_title or page or "").casefold().split())[:120]
    if "jarvis" in key:
        return   # kendi penceremiz sahne sayılmaz
    with _lock:
        seen = key in _state["seen_pages"]
        _state["seen_pages"].append(key)
    novelty = float(_ozel_ses()["tekrar_yenilik"]) if seen else 1.0
    with _lock:
        _state["meaningful"] = (time.monotonic() if now is None else float(now), novelty, kind, key)


def _thought_strength() -> float:
    """Düşüncenin ne kadar "söylenmek istediği" (0..1): bir taban + iç durum (oyunbazlık ya da sıkılma arttıkça içinden
    geçen şey dışa taşmak ister). Katsayılar `ozel_ses.guc_taban` / `guc_ic_durum`."""
    p = _ozel_ses()
    return max(0.0, min(1.0, float(p["guc_taban"]) + float(p["guc_ic_durum"]) * _drive()))


def consider(reason: str = "", novelty: float = 1.0) -> str:
    """Bayrak açık: bir an (anlamlı ekran değişimi, inisiyatif tetiği) içinden bir düşünce geçirir mi? Karar iç
    durumdan (yenilik × iç dürtü × Eray'ın sessizliği), olasılıklı; geçerse `think`."""
    if not _canlilik() or not _wants_to_think(novelty):
        with _lock:
            _state["skipped"] = "dusunmedi"
        return ""
    return think(reason)


def _screen_stamp():
    try:
        from perception import screen_state

        snap = screen_state.snapshot()
        return snap.page_version if snap.ts else None
    except ImportError:
        return None


def _fresh_thought(item: dict) -> bool:
    """Düşünce hâlâ geçerli mi? Dayandığı sayfa değiştiyse bayattır (ADR-043 A4; söylenmez, kendiliğinden söner)."""
    stamp = item.get("ekran")
    if stamp is None:
        return True
    try:
        from perception import screen_state

        return not screen_state.stale(stamp)
    except ImportError:
        return True


# Tek düşünce, tek çağrı (mühendislik): aynı anda iki kaynak (inisiyatif tetiği + sayfa değişimi) düşünce isterse
# ikinci istek, süren düşünceye katılır — aynı an için iki LLM çağrısı ve iki paralel istek doğmaz.
_THINKING = threading.Lock()


def think(reason: str = "", extra: str = "") -> str:
    """Bayrak açık: içinden bir düşünce geçir — SÖYLEMEZ. Düşünce özel iç sese yazılır, `ic_ses` dürtüsünü besler."""
    if not _canlilik() or _busy():
        return ""
    if not _THINKING.acquire(blocking=False):
        _state["skipped"] = "zaten_dusunuyor"
        return ""
    try:
        return _think(reason, extra)
    finally:
        _THINKING.release()


def _desire_context() -> str:
    """İçinde yaşayan istekler (salt okunur görünüm): model aynı isteği yeniden duyuyorsa aynı metni yazar — aynı
    isteğin farklı ifadesi paralel istek açmaz (eşleme modelde, anlayarak; kelime kuralı yok)."""
    try:
        from core.mind import will

        items = will.view()[:3]
    except (ImportError, OSError, KeyError, TypeError, ValueError):
        return ""
    free = [str(d["metin"])[:120] for d in items if not (d.get("reddedildi") or d.get("durum") == "muzakere")]
    refused = [str(d["metin"])[:120] for d in items if d.get("reddedildi") or d.get("durum") == "muzakere"]
    parts = []
    if free:
        parts.append("İçinde zaten şu istekler var: " + "; ".join(f"«{m}»" for m in free)
                     + ". Bunlardan biri yeniden içinden geçiyorsa etikete onun metnini aynen yaz.")
    if refused:
        parts.append("Eray şunları reddetti: " + "; ".join(f"«{m}»" for m in refused)
                     + ". Israr etmek istiyorsan kendi tavrınla söylersin; ama aynı isteği yeniden [istek:] olarak "
                       "doğurma.")
    return " ".join(parts)


def _think(reason: str, extra: str) -> str:
    brain = _state.get("brain")
    if brain is None:
        _state["skipped"] = "no_brain"
        return ""
    stamp = _screen_stamp()
    ctx_extra = "\n".join(x for x in (
        _context(), extra, f"Az önce: {reason}" if reason else "",
        "Bu düşünce şimdilik içinde kalacak; söyleyip söylememeye sonra kendin karar vereceksin.",
        _istek_istemi(), _desire_context()) if x)
    tags: list[str] = []   # yapısal çıktı: modelin isteğe bağlı [istek: şiddet | ne istediği] etiketi (biçim)
    try:
        try:
            raw = brain.inner_voice("spontaneous", extra=ctx_extra, tags=tags)
        except TypeError:   # `tags` bilmeyen beyin (eski arayüz): istek alanı yok
            raw = brain.inner_voice("spontaneous", extra=ctx_extra)
        text = " ".join(str(raw or "").split())
    except (AttributeError, RuntimeError, TypeError, ValueError):
        text = ""
    if not text:
        _state["skipped"] = "no_thought"
        return ""
    from core.mind import initiative, private_voice, will

    strength = _thought_strength()
    private_voice.note_thought(text, "dusunce", strength, screen_version=stamp)
    initiative.feed_event("ic_ses", "dusunce", scale=strength, reason=f"düşünce: {text[:60]}")
    try:
        will.desire_from_tags(tags, kaynak="ic_ses")   # isteğin doğuşu: modelin kendi düşüncesi (kelime kuralı yok)
    except (OSError, ValueError, TypeError):
        _swallowed()
    with _lock:
        _state["thoughts"] = int(_state.get("thoughts") or 0) + 1
        _state["skipped"] = ""
    return text


_ISTEK_ISTEMI = ("İçinden somut bir istek geçiyorsa (Eray'la birlikte ya da kendin için yapmak istediğin bir şey), "
                 "düşüncenin sonuna [istek: ne kadar istediğin 0-1 | ne istediğin] etiketini ekle; yoksa ekleme.")
# Adım 4 S4.3 (yalnız `ozerklik.enabled` açıkken; kapalıyken istem birebir eski): isteğin isteğe bağlı iş tarifi
# (`will.is_tanimi`). Salt bakmak/okumak iş değildir. Etiket kısa kalır (beyin köşeli etiketi 200 karaktere dek yakalar).
_IS_ISTEMI = ("Bilgisayarda kalıcı iz bırakacak bir iş istiyorsan (dosya yazmak, kod yazıp denemek, bir şey kurmak gibi) "
              "tarif et: etikete üçüncü alan ekle — [istek: 0-1 | ne istediğin | iş: bilgisayarda ne yapacağın, tek kısa "
              "cümle]. Salt bakmak ya da okumak iş değildir; o zaman üçüncü alanı yazma.")


def _istek_istemi() -> str:
    try:
        from core.mind import autonomy

        on = autonomy.enabled()
    except (ImportError, KeyError, ValueError):
        on = False
    return f"{_ISTEK_ISTEMI} {_IS_ISTEMI}" if on else _ISTEK_ISTEMI
_INTENT_HINT = {
    "inner_monologue": "",
    # Final dalga: ipucu dürtünün nedenini UYDURMAZ (seslenme sıkılmadan da, özlemden de, meraktan da doğar).
    "callout": ("Şu an içinden Eray'a doğrudan seslenmek geliyor. Onun o an yaptığı şeye uygun, kısa ve doğal bir "
                "şey söyle (soru, takılma ya da öneri); onu bölmeyecek bir tonda."),
}


def _after_spoken(text: str, intent: str, now: float) -> None:
    note_lucy_spoke(text)
    from core import bus

    bus.publish(bus.CHAT_ACTIVE, hold_sec=10)
    try:
        import jarvis_bridge
        jarvis_bridge.send_chat("assistant", text)
    except Exception:
        _swallowed()
    with _lock:
        _state["spoken"] = int(_state.get("spoken") or 0) + 1
        _state["skipped"] = ""
        _state["times"].append(now)
        _state["last_user"] = time.monotonic()
    print(f"\n[{ {'callout': 'LAF ATTI', 'jealousy': 'KISKANÇLIK', 'proposal': 'ÖNERİ'}.get(intent, 'İÇ SES') }] {text}")


def _speak_live(intent: str, extra: str) -> bool:
    """Bayrak açık: dürtü ateşlendi (initiative). İç seste içinden geçen en güçlü taze düşünce söylenir; tekrar
    çıkarsa düşünce tohum olarak yeniden söze dökülür. En az ara / saatlik tavan yok."""
    now = time.monotonic()
    if _busy():
        _state["skipped"] = "busy"
        return False
    brain = _state.get("brain")
    speaker = _state.get("speaker")
    if brain is None or speaker is None:
        _state["skipped"] = "no_brain"
        return False
    from core import mind
    from core.mind import private_voice

    chosen = private_voice.strongest_unspoken(usable=_fresh_thought) if intent == "inner_monologue" else None
    ctx_extra = "\n".join(x for x in (_context(), extra, _INTENT_HINT.get(intent, "")) if x)

    def _produce(avoid: str) -> str:
        if chosen and not avoid:
            return str(chosen["metin"])
        seed = f"\nİçinden geçen düşünce: {chosen['metin']}" if chosen else ""
        try:
            return brain.inner_voice("spontaneous", extra=ctx_extra + seed, avoid=avoid)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return ""

    def _deliver(line: str) -> bool:
        # speak() o an başka ses çalıyorsa False döner: söz söylenmiş sayılmaz (dürtü kısmen harcanır, kayda girmez).
        return speaker.speak(line, block=False, interrupt=False) is not False

    res = mind.say(intent, _produce, _deliver, screen_version=chosen.get("ekran") if chosen else None)
    if not res.spoken:
        _state["skipped"] = res.reason or "empty"
        return False
    if chosen:
        private_voice.mark_spoken(str(chosen["id"]))
    _after_spoken(res.text, intent, now)
    return True


def speak(intent: str = "inner_monologue", extra: str = "") -> bool:
    """Kendiliğinden tek cümle (iç ses ya da kullanıcıya laf atma). İzin kararı VoiceGate→initiative."""
    if _canlilik():
        return _speak_live(intent, extra)
    now = time.monotonic()
    if _busy():
        _state["skipped"] = "busy"
        return False
    with _lock:
        if now - float(_state["last_spoke"] or 0.0) < MIN_GAP_SEC:
            _state["skipped"] = "min_gap"
            return False
        if len([x for x in _state["times"] if now - x <= 3600]) >= MAX_PER_HOUR:
            _state["skipped"] = "hour_limit"
            return False
    brain = _state.get("brain")
    speaker = _state.get("speaker")
    if brain is None or speaker is None:
        _state["skipped"] = "no_brain"
        return False
    from core import mind

    ctx_extra = "\n".join(x for x in (_context(), extra, _INTENT_HINT.get(intent, "")) if x)

    def _produce(avoid: str) -> str:
        try:
            return brain.inner_voice("spontaneous", extra=ctx_extra, avoid=avoid)
        except Exception:
            return ""

    def _deliver(line: str) -> bool:
        # speak() o an başka ses çalıyorsa False döner: söz söylenmiş sayılmaz (dürtü harcanmaz, kayda girmez).
        return speaker.speak(line, block=False, interrupt=False) is not False

    res = mind.say(intent, _produce, _deliver)
    if not res.spoken:
        _state["skipped"] = res.reason or "empty"
        return False
    _after_spoken(res.text, intent, now)
    return True


def tick() -> str:
    """Döngü adımı: önce inisiyatif motoru (tetik varsa davranış seçer), sonra ekran-değişimi iç sesi."""
    try:
        from core.mind import initiative
        initiative.tick()
    except Exception:
        _swallowed()
    # Etkinlik kanıtlarını kaynağına sor (bayat kanıt → etkinlik biter; core/activity).
    try:
        from core import activity
        activity.tick()
    except (ImportError, RuntimeError, OSError, ValueError):
        _swallowed()
    if _canlilik():
        return _tick_live()
    now = time.monotonic()
    if _busy():
        return ""
    ok, why = _should_try(now)
    if not ok:
        _state["skipped"] = why
        return ""
    with _lock:
        _state["screen_dirty"] = False
    return "screen" if speak("inner_monologue") else ""


def _tick_live() -> str:
    """Bayrak açık: anlamlı bir ekran değişimi yerleştiyse içinden bir düşünce geçebilir (olasılıklı; söz değil — söz
    initiative tick'inde, `ic_ses` dürtüsü ateşlenince)."""
    now = time.monotonic()
    if _busy():
        return ""
    if not _should_think(now):
        _state["skipped"] = "not_due"
        return ""
    with _lock:
        _at, novelty, kind, key = _state["meaningful"]
        _state["meaningful"] = None
    return "think" if consider(f"ekranda {key or kind} açıldı", novelty) else ""


def _loop() -> None:
    stop = _state["stop"]
    while not stop.wait(LOOP_SEC):
        try:
            tick()
        except Exception:
            _state["skipped"] = "error"


def start(speaker=None, listener=None, brain=None) -> None:
    with _lock:
        _state.update(speaker=speaker, listener=listener, brain=brain)
        _state["last_user"] = time.monotonic()
        _state["last_spoke"] = 0.0
        if _state["started"]:
            return
        _state["started"] = True
        try:
            from core.mind import initiative
            initiative.register(speak=speak, think=consider)
        except Exception:
            _swallowed()
        _state["stop"] = threading.Event()
        _state["thread"] = threading.Thread(target=_loop, daemon=True)
        _state["thread"].start()


def stop() -> None:
    with _lock:
        _state["started"] = False
        _state["stop"].set()
        _state["thread"] = None


def status() -> dict:
    with _lock:
        return {
            "started": bool(_state["started"]),
            "spoken": int(_state.get("spoken") or 0),
            "skipped": _state.get("skipped", ""),
            "last_at": float(_state.get("last_spoke") or 0.0),
            "lines": list(_state["lines"]),
        }


# ---- Modül sözleşmesi + olay abonelikleri (Faz 3) ----
from core import bus as _bus  # noqa: E402
from core import modules as _modules  # noqa: E402

MANIFEST = _modules.register(_modules.Manifest(
    name="inner_monologue",
    summary="Sessizlikte/ekran değişince kendi içinden kısa cümle (iç ses)",
    reads=("mood", "posture", "consciousness", "screen"),
    writes=("voice", "inner_lines"),
    subscribes=(_bus.USER_ACTIVITY, _bus.SCREEN_CHANGED, _bus.SCREEN_STATE),
    publishes=(),
    flag="JARVIS_MODULE_INNER_MONOLOGUE",
    shutdown=stop,
))


def _on_user_activity(**_payload) -> None:
    note_user_activity()


def _on_screen_changed(event=None, **_payload) -> None:
    if MANIFEST.enabled():
        note_screen_change(event)


_bus.subscribe(_bus.USER_ACTIVITY, _on_user_activity, module="inner_monologue")
_bus.subscribe(_bus.SCREEN_CHANGED, _on_screen_changed, module="inner_monologue")


def _on_screen_state(kind="", page_title="", page="", **_payload) -> None:
    if MANIFEST.enabled() and _canlilik():
        note_screen_state(kind, page_title=page_title, page=page)


_bus.subscribe(_bus.SCREEN_STATE, _on_screen_state, module="inner_monologue")
