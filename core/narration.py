"""Anlatım otoritesi — birlikte izleme yorumu / "devamlı anlat" kipi AÇIK mı, nasıl durur.

Kök nedenler: canlı test 3b (model durdurma aracını çağırmadan "kestim" dedi) ve 2026-11-19 (anlatım SQLite'ta kalıcı
42 sn'lik işti; uzun cümledeki "anlatmanı istemiyorum" durdurmadı).

Bu modül anlatımı ANLAMAZ, yalnız durumunu tutar ve kesin uygular (ADR-043):
- `active()` — tek doğru kaynak: anlatım kipi açık mı (oturum ömürlü RAM kipi + Eray'ın ricası sürüyor; ya da eski
  kalıntı: zamanlayıcıda bekleyen ya da çalışan "Video yorumu" işi).
- `stop()` — garantili durdurma (kip + zamanlı işler + çalışan görevler + bekleyen anlatım dürtüsü); durdurmadan ÖNCE
  başlamış yorum sonradan biterse söylenmez (`stopped_after`). Durdurma isteğini Anlama çekirdeği anlar
  (`anlatim_kapat` / `sessizlik`) ve `soul/self_control.apply_change` buraya iletir — kelime kalıbı YOK.
- `clear_leftovers()` — anlatım oturum ömürlü: açılışta önceki oturumdan kalan iş iptal (Dilim 0).
- `prompt_line()` — bilinç bloğu için gerçek durum (Lucy açık anlatımı "kapattım" diyemesin).

ADR-044 (Adım 3): "sürekli anlat" zamanlayıcı işi KURMAZ. `start()` kipi açar, Eray'ın
ricasını `rapport`'a yazar (`anlatim` `artir`, o etkinlik boyunca) ve anlatım dürtüsünü besler. Ekran Durumu sürümü
değiştikçe (`screen.state`) ve yeni sahne görüldükçe (`scene.observed`) dürtü birikir; ateşlenince (initiative tick ya
da sahne anı) söz VoiceGate'ten geçer. Sabit aralık yoktur. Rica biterse (Eray başka işe geçti) kip de biter.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from core.jarvis_log import swallowed as _swallowed

TITLE = "Video yorumu"
_STATE: dict[str, Any] = {"jarvis": None, "stopped_at": 0.0,
                          "kip": "", "note": "", "started_at": 0.0, "origin": "", "anchor": "",
                          # Kip kuşağı: her başlatma/durdurmada artar; üretimi başka kuşakta başlamış söz söylenmez.
                          "gen": 0}
_LOCK = threading.RLock()
# kip → rapport davranışı (Eray'ın ricası bu davranışa yazılır; kip bu rica sürdükçe açıktır).
_KIP_DAVRANIS = {"anlatim": "anlatim", "yorum": "yorum"}


def bind(jarvis: Any) -> None:
    _STATE["jarvis"] = jarvis


def _j():
    return _STATE.get("jarvis")


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "narration", msg)
    except ImportError:
        _swallowed()


def _away_blocked() -> bool:
    """The one away switch (`presence.away_calls_blocked`): no model call for a commentary while Eray is away."""
    try:
        from core import presence

        return bool(presence.away_calls_blocked())
    except (ImportError, AttributeError):
        _swallowed()
        return False


def _legacy_active() -> bool:
    j = _j()
    if j is None:
        return False
    try:
        if any(str(job.get("title") or "").startswith(TITLE) for job in j.scheduler.list_jobs(limit=100)):
            return True
        return any((t.title or "").startswith(TITLE) and t.status in ("running", "waiting_approval")
                   for t in j.tasks.list_tasks())
    except (AttributeError, RuntimeError):
        return False


def _kip() -> str:
    """Açık kip ("anlatim" | "yorum" | ""). Eray istediyse kip onun ricası sürdükçe açıktır (başka işe geçti, gün
    döndü → biter); Lucy kendisi açtıysa (rica yok) başladığı etkinlik sürdükçe."""
    with _LOCK:
        kip, origin, anchor = str(_STATE.get("kip") or ""), _STATE.get("origin"), str(_STATE.get("anchor") or "")
    if not kip:
        return ""
    try:
        from core.mind import rapport

        if origin == "user":
            alive = rapport.tilt(_KIP_DAVRANIS[kip]) > 0.0
        else:
            cur = str(rapport.situation().get("tur") or "")
            alive = not (anchor and cur and cur not in ("lucy_ile", "boşta") and cur != anchor)
    except (ImportError, KeyError, OSError, ValueError):
        alive = True   # okunamadıysa kip kendiliğinden kapanmaz; durdurma yine garantili
    if alive:
        return kip
    with _LOCK:
        if _STATE.get("kip") == kip:
            _STATE["kip"] = ""
            _STATE["gen"] = int(_STATE.get("gen") or 0) + 1
    _log(f"anlatım kipi bitti ({kip}): {'Eray ricası' if origin == 'user' else 'etkinlik'} sona erdi")
    return ""


def active() -> bool:
    return bool(_kip()) or _legacy_active()


def narrating() -> bool:
    """Sürekli anlatım kipi (yalnız `anlatim`; birlikte izleme yorumu değil) açık mı?"""
    return _kip() == "anlatim"


def start(narrate: bool, note: str = "", origin: str = "user") -> str:
    """Anlatım / birlikte izleme kipini aç (zamanlayıcı işi YOK). Araç sonucu metnini döndürür.
    `origin`: "user" YALNIZ Eray'ın turunda (Eray istedi → ricası `rapport`'a yazılır); "self" Lucy'nin kendi kararı
    (rica yazılmaz; kip başladığı etkinlik sürdükçe)."""
    origin = "user" if origin == "user" else "self"
    try:
        from tools.video import start_listening

        start_listening(origin=origin)   # tur 2 N2: "user" yalnız Eray'ın açık isteğinde
    except (ImportError, RuntimeError, OSError):
        _swallowed()
    j = _j()
    if j is not None:
        try:
            j.scheduler.cancel_matching(TITLE)   # eski yoldan kalan iş çiftlenmesin
        except (AttributeError, RuntimeError):
            _swallowed()
    kip = "anlatim" if narrate else "yorum"
    from core.mind import initiative, rapport

    sit = rapport.situation()
    anchor = str(sit.get("tur") or "")
    if anchor in ("", "lucy_ile", "boşta"):
        anchor = initiative.work_activity()
    if origin == "user":
        metin = ("Eray izlediğimizi sürekli anlatmamı istedi" if narrate
                 else "Eray izlerken yorum yapmamı istedi")
        # Rica izlenen etkinliğe çapalanır (tek bir videoya değil): Eray izlemeyi bırakıp başka işe geçince biter.
        rapport.accept(_KIP_DAVRANIS[kip], "artir", metin, gecerlilik="bu_etkinlik",
                       ayrinti=" ".join(str(note or "").split())[:160], current={"tur": sit.get("tur", ""), "medya": ""})
    with _LOCK:
        _STATE.update(kip=kip, note=" ".join(str(note or "").split())[:200], started_at=time.time(), stopped_at=0.0,
                      origin=origin, anchor=anchor, gen=int(_STATE.get("gen") or 0) + 1)
    if narrate:
        initiative.feed_event("anlatim", "anlatim_istegi",
                              reason="Eray sürekli anlatmamı istedi" if origin == "user" else "anlatmak istedim")
    _log(f"anlatım kipi açıldı ({kip}, {'Eray istedi' if origin == 'user' else 'kendim açtım'})")
    if narrate:
        return ("Sürekli anlatım başladı (zamanlayıcı yok): ekranda yeni bir şey oldukça kısaca anlatacaksın; ilk "
                "anlatım birkaç saniye içinde. Eray 'anlatma/bırak/yeter' derse sistem kendisi durdurur.")
    return ("Birlikte izleme yorumları açık (zamanlayıcı yok): içinden geldikçe yorum yapacaksın. Eray "
            "'yorum yapma/bırak/yeter' derse sistem kendisi durdurur.")


def stop(reason: str = "") -> dict:
    """Garantili durdurma. Dönen: {"jobs": iptal edilen zamanlı iş, "tasks": durdurulan çalışan görev,
    "mode": kapatılan anlatım kipi (0/1)}."""
    j = _j()
    out = {"jobs": 0, "tasks": 0, "mode": 0}
    _STATE["stopped_at"] = time.time()
    with _LOCK:
        kip, origin = str(_STATE.get("kip") or ""), _STATE.get("origin")
        _STATE["kip"] = ""
        _STATE["gen"] = int(_STATE.get("gen") or 0) + 1   # üretimi sürmekte olan söz artık söylenmez
    if kip:
        out["mode"] = 1
        why = reason or "anlatım durduruldu"
        try:
            from core.mind import initiative, rapport

            if origin == "user":
                rapport.end(_KIP_DAVRANIS[kip], neden=why)
            initiative.drop_urge("anlatim", why)
            if kip == "yorum":
                initiative.drop_urge("yorum", why)   # birlikte izleme yorumu: hazır yorum isteği de söner
        except (ImportError, KeyError, OSError, ValueError):
            _swallowed()
    if j is not None:
        try:
            out["jobs"] = int(j.scheduler.cancel_matching(TITLE) or 0)
            for t in j.tasks.list_tasks():
                if (t.title or "").startswith(TITLE) and j.tasks.cancel(t.id):
                    out["tasks"] += 1
        except (AttributeError, RuntimeError):
            return out
    if j is not None or kip:
        _log(f"anlatım durduruldu ({reason or '-'}): {out}")
    return out


def stopped_after(created_at: float | None) -> bool:
    """Bu yorum işi durdurmadan önce mi başladı? (Öyleyse sonucu söylenmez.)"""
    at = float(_STATE.get("stopped_at") or 0.0)
    return bool(at) and float(created_at or 0.0) <= at


def clear_leftovers() -> int:
    """Açılış temizliği: anlatım oturum ömürlüdür. Önceki oturumdan zamanlayıcıda kalan "Video yorumu" işleri iptal.

    Kök neden (2026-11-19): 3b testinde kurulan 42 sn'lik iş SQLite'ta kalıcıydı; `_recover_missed` her açılışta
    sürdürdü ve Lucy Eray yokken bile "hâlâ video yok" dedi.
    """
    j = _j()
    if j is None:
        return 0
    # Açılış sınırı: zamanlayıcı bu temizlikten önceki birkaç saniyede kalıntı işi bir kez tetiklemiş olabilir;
    # o yorumun sonucu söylenmez (`stopped_after`) ve görevi iptal edilir.
    _STATE["stopped_at"] = time.time()
    try:
        n = int(j.scheduler.cancel_matching(TITLE) or 0)
        for t in j.tasks.list_tasks():
            if (t.title or "").startswith(TITLE) and t.status in ("running", "waiting_approval"):
                j.tasks.cancel(t.id)
    except (AttributeError, RuntimeError):
        return 0
    if n:
        try:
            from core.system_log import system_log

            system_log("info", "narration", f"açılış: önceki oturumdan kalan {n} anlatım işi iptal edildi")
        except ImportError:
            pass
    return n


def prompt_line() -> str:
    kip = _kip()
    if kip == "anlatim":
        return ("- Anlatım kipi AÇIK (Eray sürekli anlatmanı istedi; ekranda yeni bir şey oldukça kısaca anlatırsın). "
                "Eray bırakmanı isterse sistem durdurur; kapanmadan 'kapattım/sustum' deme.")
    if kip == "yorum":
        return ("- Birlikte izleme yorumları AÇIK (Eray izlerken yorum yapmanı istedi). Eray bırakmanı isterse sistem "
                "durdurur; kapanmadan 'kapattım/sustum' deme.")
    if not _legacy_active():
        return ""
    return "- Anlatım kipi AÇIK. Kapanmadan 'kapattım/sustum' deme."


# ---------------------------------------------------------------- anlatım dürtüsü
def _feed(scale: float, reason: str) -> None:
    """Anlatım kipi açıkken ekrandaki yeni durum anlatım dürtüsünü besler; kapalıyken (durdurulduysa) BESLEMEZ."""
    if not narrating():
        return
    from core.mind import initiative

    initiative.feed_event("anlatim", "anlatim", scale=scale, reason=reason)


def _on_screen_state(kind: str = "", version: int = 0, page_title: str = "", **_p) -> None:
    """Ekran Durumu sürümü değişti (`screen.state`): anlatılacak yeni bir durum."""
    _feed(1.0, f"ekran: {kind} {str(page_title or '')[:60]}".strip())


def on_scene(scene: str = "", diff: float = 0.0, spike: bool = False, screen_version=None, self_window: bool = False,
             **_p) -> bool:
    """Yeni sahne görüldü (`scene.observed`): ne kadar değiştiyse dürtü o kadar birikir; ateşlenirse anlatır."""
    if self_window or not str(scene or "").strip() or not narrating():
        return False
    _feed(min(1.0, max(float(diff or 0.0), 1.0 if spike else 0.0)), f"sahne: {str(scene)[:80]}")
    return _attempt(screen_version)


def tick() -> bool:
    """initiative tick'i: anlatım kipi açıksa dürtü ateşlenirse anlatır."""
    if not narrating():
        return False
    return _attempt(None)


def _scene_seen_at() -> float | None:
    """Wall-clock (time.time) moment of the frame the watch context quotes (same pick as `tools.video._scene_line`:
    a fresh screen-state look of this page, else the last auto frame). None when unknown (canli_soz then uses now)."""
    try:
        from perception import screen_state
        from tools import video

        s = screen_state.snapshot()
        if s.gorsel and s.gorsel.page_version == s.page_version:
            return float(s.gorsel.ts)
        v = getattr(video, "_vision", {}) or {}
        if v.get("desc") and float(v.get("at") or 0.0) > 0.0:
            return time.time() - max(0.0, time.monotonic() - float(v["at"]))
    except (ImportError, AttributeError, TypeError, ValueError, RuntimeError, OSError):
        _swallowed()
    return None


def _attempt(screen_version) -> bool:
    """Tek anlatım denemesi: VoiceGate (dürtü + zemin + tekrar + tazelik) → teslimden hemen önce durdurulmadı mı."""
    from core import mind, watch_react

    if not watch_react.has_handler():
        return False
    if _away_blocked():
        return False   # he is away and her background calls are off: the mode stays open and resumes when he is back
    with _LOCK:
        note, gen = str(_STATE.get("note") or ""), int(_STATE.get("gen") or 0)

    seen_at: list = [None]   # when the frame she narrates from was taken (living speech re-checks against the screen since)

    def _produce(avoid: str) -> str:
        try:
            from tools.video import get_watch_context
            from core.live_voice import generate_live_reaction

            seen = get_watch_context()
            seen_at[0] = _scene_seen_at()
        except (ImportError, RuntimeError, OSError) as exc:
            _log(f"anlatım bağlamı alınamadı: {type(exc).__name__}")
            return ""
        ctx = ("Eray senden izlediğiniz şeyi SÜREKLİ ANLATMANI istedi. Son anlatımından bu yana gerçekten NE "
               "OLDUĞUNU kısaca anlat; yalnız gördüğün/duyduğun şeyi söyle, tahmin ya da uydurma yok. Ekrandaki kedi "
               "kulaklı karakter senin kendi bedenin. Anlatacak yeni bir şey yoksa SADECE [SESSIZ] yaz.\n"
               f"{seen}" + (f"\nAnlatım tarzı: {note}." if note else "") + (f" {avoid}." if avoid else ""))
        return (generate_live_reaction(ctx, fallback="") or "").strip()

    def _deliver(line: str) -> bool:
        # Eray üretim sürerken durdurduysa / yeniden başlattıysa ya da kip bittiyse söz söylenmez (canlı test 3b).
        with _LOCK:
            same = int(_STATE.get("gen") or 0) == gen
        if not same or not narrating():
            return False
        if not watch_react.deliver(line, composed_at=seen_at[0]):
            return False
        try:
            from tools.video import record_comment

            record_comment(line)
        except ImportError:
            _swallowed()
        return True

    res = mind.say("narration", _produce, _deliver, screen_version=screen_version)
    if res.spoken:
        _log(f"anlattı: {res.text[:80]}")
    return bool(res.spoken)


try:
    from core import bus as _bus

    _bus.subscribe(_bus.SCREEN_STATE, _on_screen_state, module="narration")
    _bus.subscribe(_bus.SCENE_OBSERVED, on_scene, module="narration")
except ImportError:
    _swallowed()
