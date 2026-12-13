"""Değişimde net görme — Ekran Durumu'nun "görülen sahne"si (ADR-043 A4d; plan §6F).

Kanıt (2026-11-19 17:33): video açıldıktan sonra Lucy'nin elinde taze kare yoktu (Omni açıkken eski kare-başı görme
kapalı; kolaj yalnız ilginçlik ≥0.6'da), görme de ana monitörden 512 px / 32 token'dı → sahneyi bilmiyordu.

- Medya sayfası değişince (`page_version`) sayfa yerleştikten ~1,2 sn sonra BİR kez bakılır.
- Tazeleme zamanlayıcısı yok (C4, ADR-051): oynarken sahneyi yeniden görmek MERAKtır (`attention` →
  `initiative.allows_look` → `look("merak")`); başarısız sayfa bakışı yeniden denenmez, yalnız merakı besler
  (`bilinmeyen_sayfa`).
- Bakılan şey ana monitör değil, medya penceresinin KENDİSİ (hangi monitörde olursa; ≤1280 px), Lucy'nin
  pencereleri maskelenir; pencere bulunamazsa bakılmaz. Hızlı görme ≤160 token: sahne + okunabilen yazılar.
- Sonuç `perception/screen_state.set_visual` ile yazılır; bakış sırasında sayfa değiştiyse yazılmaz.
- Eray yokken ya da hassas pencerede (Omni duraklattı) bakılmaz. Bütçe tavanı yok; tek sınır kaçak döngü
  sigortası (`tools/vision._metered_post` → `llm_gateway.fuse_check`).
Konuşmaz; yalnız bilir. Konuşma kararı inisiyatif/arkadaş motorunda.
"""
from __future__ import annotations

import base64
import threading
import time

from core.jarvis_log import swallowed as _swallowed

SETTLE_SEC = 1.2
MEDIA_PAGES = ("youtube", "youtube_ana", "medya")
# Betim Lucy'nin gözüdür, söz değildir: içeriğin NE olduğunu ve havasını düz sözle söyler (açık saçık, komik, gergin,
# üzücü…), sansürlemeden ve yargılamadan; yoksa Lucy duruma kör, nötr bir "sayfa" görür (Eray 2026-11-29).
LOOK_PROMPT = ("Bu, Eray'ın ekranındaki bir pencere; Lucy'ye 'şu an ne var, nasıl bir his veriyor' diye anlatıyorsun. En "
               "fazla iki kısa cümle, günlük Türkçeyle: içeriğin türü ve havası (komik, gergin, romantik, seksi ya da "
               "açık saçık, hüzünlü, huzurlu, sıkıcı, teknik, haber, oyun…) ve neden öyle olduğu, yani sahnede somut ne "
               "gördüğün. Sayfa küçük resim ızgarasıysa en dikkat çekenleri söyle (açık saçık olsa bile). Sansürleme, "
               "yumuşatma, ahlak dersi verme; 'Bu bir … penceresidir', 'ekran görüntüsünde' gibi kalıplar kullanma. "
               "Başlık, skor, altyazı gibi önemli yazıyı tırnak içinde aynen ver. 'Sıradan' diye geçiştirme; emin "
               "olmadığını uydurma, Eray'ın ne yaptığını tahmin etme.")
# Look width: the description is a protected fact she reasons from and the prompt asks for titles/scores/subtitles
# verbatim, so small UI text must stay readable (audit 2026-12-13 D3: 768 px made Flash-Lite guess). Sonnet 5.5 takes up to
# 2576 px; 1280x720 is ~1.2k image tokens.
LOOK_WIDTH = 1280
# Same scene = no new call (engineering: noise floor of the 160x90 gray thumbnail difference, `omni.change_threshold`
# is 0.035 for "the screen changed"; a look is reused below this).
SAME_SCENE_DIFF = 0.05

_STATE: dict = {"pv": -1, "at": 0.0, "hash": None, "looks": 0, "last": "", "error": "", "thread": None,
                "stop": None, "failed": False, "called": False, "thumb": None, "look_pv": -1, "title": "", "reused": 0}
_LOOK_LOCK = threading.Lock()   # tek bakış: eşzamanlı ikinci bakış beklemez, yapılmaz


def _cfg(key: str, default):
    try:
        from core import config

        return config.get(key, default)
    except Exception:  # noqa: BLE001 — ayar okunamazsa varsayılan
        return default


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "ekran", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def due(now: float, snap, st: dict, latest_hash: int | None = None) -> str:
    """Zamanlayıcısız bakış nedeni: yalnız medya sayfası değişince ("sayfa değişti", yerleştikten sonra) ya da ""
    (saf fonksiyon). Oynarken tazeleme ve hata sonrası yeniden deneme merakın işidir (`attention`)."""
    if not snap.ts or snap.page not in MEDIA_PAGES or snap.page_version == st.get("pv"):
        return ""
    # Yerleşme sayfa değişiminden sayılır (hata avı C1: odak/başlık kıpırtısı yerleşmeyi sonsuza ertelemesin).
    settled = float(getattr(snap, "page_changed_at", 0.0) or snap.changed_at or 0.0)
    return "sayfa değişti" if now - settled >= SETTLE_SEC else ""


def _norm_title(t: str) -> str:
    """Ekran Durumu'nun sakladığı biçim (`screen_state.update`): boşluklar teke, en fazla 200 karakter."""
    return " ".join(str(t or "").split())[:200]


def grab_window(title: str, max_width: int = 1280):
    """Başlığı verilen pencerenin kendisi (hangi monitörde olursa), Lucy'nin pencereleri maskeli. Pencere bulunamazsa
    None: ana monitörü "medya sahnesi" diye yazmak yanlış sahne uydurmaktır (hata avı C7)."""
    try:
        import mss
        from PIL import Image

        from body import pet_windows
        from tools import video
        from tools.window_state import list_windows

        want = _norm_title(title)
        hwnd = next((h for h, t in list_windows().items() if _norm_title(t) == want), None) if want else None
        r = pet_windows.get_window_rect(int(hwnd)) if hwnd else None
        if r is None or int(r.right) - int(r.left) <= 50 or int(r.bottom) - int(r.top) <= 50:
            _STATE["error"] = "medya penceresi bulunamadı (bakılmadı)"
            return None
        region = {"left": int(r.left), "top": int(r.top), "width": int(r.right) - int(r.left),
                  "height": int(r.bottom) - int(r.top)}
        with mss.mss() as sct:
            raw = sct.grab(region)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        video._mask_own_windows(img, region)
        if img.width > max_width:
            img = img.resize((max_width, max(1, int(img.height * max_width / img.width))),
                             Image.Resampling.BILINEAR)
        return img
    except Exception as exc:  # noqa: BLE001 — pencere yakalanamazsa bakış yapılmaz (uydurma sahne yok)
        _STATE["error"] = f"yakalama: {type(exc).__name__}: {exc}"[:120]
        return None


def _thumb(img):
    return img.convert("L").resize((160, 90))


def _same_scene(img, snap) -> bool:
    """True when nothing meaningful changed since the last real look: same page, same window, a last description for
    this page exists, and the pixel difference is under the noise floor. Pure local signals, no model."""
    last = _STATE.get("thumb")
    if last is None or not snap.gorsel or snap.gorsel.page_version != snap.page_version:
        return False
    if _STATE.get("look_pv") != snap.page_version or _STATE.get("title") != _norm_title(snap.media_window or snap.fg):
        return False
    from core.screen_watcher import compute_frame_diff

    limit = float(_cfg("screen.look_same_diff", SAME_SCENE_DIFF) or SAME_SCENE_DIFF)
    return compute_frame_diff(last, _thumb(img)) < limit


def _remember_look(img, snap) -> None:
    _STATE.update(thumb=_thumb(img), look_pv=snap.page_version, title=_norm_title(snap.media_window or snap.fg))


def _prompt(snap) -> str:
    """Caption prompt + the facts already known locally (window title, media state), so the model does not guess them."""
    facts = []
    if snap.media_window or snap.fg:
        facts.append(f"Pencere başlığı: «{_norm_title(snap.media_window or snap.fg)[:120]}».")
    if snap.medya.durum in ("oynuyor", "duraklatildi", "durdu"):
        facts.append(f"Medya durumu: {snap.medya.durum}.")
    return LOOK_PROMPT + (" " + " ".join(facts) if facts else "")


def look(reason: str, now: float | None = None, force: bool = False) -> bool:
    """Bir bakış: medya penceresinin karesi → hızlı görme → Ekran Durumu. Yazıldıysa True. Tek bakış kilidi: başka bir
    bakış sürüyorsa beklemeden False döner (görme çağrılmaz; `status()["called"]` False)."""
    if not _LOOK_LOCK.acquire(blocking=False):
        _STATE["called"] = False
        return False
    try:
        return _look(reason, now, force)
    finally:
        _LOOK_LOCK.release()


def _look(reason: str, now: float | None, force: bool = False) -> bool:
    from PIL import Image

    from perception import screen_state
    from perception.frame_ring import RING as FRAMES

    _STATE["called"] = False
    snap = screen_state.snapshot()
    pv = snap.page_version
    latest = FRAMES.latest()
    # `failed` başarıyla yazılana dek True (durum bilgisi; yeniden deneme zamanlayıcısı YOK, C4).
    _STATE.update(pv=pv, at=time.time() if now is None else now, hash=getattr(latest, "dhash", None), failed=True)
    img = grab_window(snap.media_window or snap.fg, 1280)
    if img is None:
        return False
    if not force and _same_scene(img, snap):
        _STATE.update(failed=False, called=False, reused=int(_STATE["reused"]) + 1)   # last description stays, with its age
        _log("info", f"bakış ({reason}) → sahne değişmedi, son tarif geçerli ({int(time.time() - (snap.gorsel.ts if snap.gorsel else 0.0))} sn önce)")
        return True
    _remember_look(img, snap)
    width = int(_cfg("screen.look_width", LOOK_WIDTH) or LOOK_WIDTH)
    if img.width > width:
        img = img.resize((width, max(1, int(img.height * width / img.width))), Image.Resampling.BILINEAR)
    _STATE["called"] = True
    try:
        import io

        from tools import vision

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80)
        text = vision.analyze_frame_fast(base64.b64encode(buf.getvalue()).decode("ascii"), _prompt(snap),
                                         max_tokens=int(_cfg("screen.vision_max_tokens", 160) or 160))
    except Exception as exc:  # noqa: BLE001 — görme çağrısı başarısızsa sahne "bilinmiyor" kalır
        _STATE["error"] = f"görme: {type(exc).__name__}: {exc}"[:120]
        return False
    _STATE["looks"] = int(_STATE["looks"]) + 1
    if not text:
        _STATE["error"] = "görme boş döndü"
        return False
    ok = screen_state.set_visual(text, pv)
    _STATE.update(last=text[:200], error="" if ok else "bakarken sayfa değişti (yazılmadı)", failed=not ok)
    _log("info", f"bakış ({reason}) → {'yazıldı' if ok else 'bayat, atıldı'}: {text[:120]}")
    return ok


def _allowed() -> bool:
    if not bool(_cfg("screen.vision_on_change", True)):
        return False
    try:
        from perception import omni_watch

        if omni_watch._state.get("paused"):
            return False   # görüşme / hassas pencere: bakılmaz
    except ImportError:
        return False
    try:
        from core import presence

        return not presence.is_away()
    except ImportError:
        return True


def tick(now: float | None = None) -> str:
    """Bir denetim adımı (işçi döngüsü). Bakıldıysa nedeni, yoksa ""."""
    from perception import screen_state
    from perception.frame_ring import RING as FRAMES

    now = time.time() if now is None else now
    latest = FRAMES.latest()
    reason = due(now, screen_state.snapshot(), _STATE, getattr(latest, "dhash", None))
    if not reason or not _allowed():
        return ""
    if not look(reason, now=now):
        try:   # başarısız sayfa bakışı: yeniden denenmez; "bu sayfa neydi?" merakı beslenir
            from core.mind import initiative

            initiative.feed_event("merak", "bilinmeyen_sayfa", reason="sayfa bakışı başarısız")
        except (ImportError, KeyError, ValueError, TypeError, OSError):
            _swallowed()
    return reason


def _loop(stop: threading.Event) -> None:
    while not stop.wait(0.5):
        try:
            tick()
        except Exception as exc:  # noqa: BLE001 — bakış hatası döngüyü durdurmasın; görünür kalsın
            _log("warning", f"bakış hatası: {type(exc).__name__}: {exc}")


def start() -> bool:
    th = _STATE.get("thread")
    if th is not None and th.is_alive():
        return True
    stop = threading.Event()
    th = threading.Thread(target=_loop, args=(stop,), name="screen-vision", daemon=True)
    _STATE.update(thread=th, stop=stop)
    th.start()
    return True


def stop() -> None:
    ev = _STATE.get("stop")
    if ev is not None:
        ev.set()


def status() -> dict:
    return {k: _STATE[k] for k in ("looks", "last", "error", "called", "reused")}


def reset_for_tests() -> None:
    _STATE.update(pv=-1, at=0.0, hash=None, looks=0, last="", error="", failed=False, called=False, thumb=None, look_pv=-1, title="",
                  reused=0)
