"""Ekran Durumu — "ekranda şu an ne var" sorusunun TEK otoritesi (ADR-043 A4; plan §6F, ADR-042 §3.1).

Kanıt (2026-11-19 17:32–17:34): Eray videoya tıkladıktan 27 sn sonra Lucy "hâlâ ana sayfadasın / medya oturumu yok,
video görünmüyor" dedi. Algı vardı (Omni saniyede bir yakalıyor) ama zihne tek ve zaman damgalı bir kaynaktan
akmıyordu; "medya oturumu yok" "video yok" sanılıyordu; yalnız ana monitör görülüyordu.

- **Tek yazar:** Omni tick'i (`perception/omni_watch._update_screen`, 1 Hz). Okuyanlar `snapshot()`, `prompt_line()`,
  `media_line()`, `stale()` kullanır; kopya tutmaz.
- **Kanallar (0 token):** ön plan başlığı, iki monitörde görünen pencereler, sistem sesi düzeyi, Windows medya oturumu
  (SMTC, `winsdk`; ayrı yoklayıcı).
- **Medya durumu:** `oynuyor` | `duraklatildi` | `bilinmiyor` | `gorunmuyor` + kanıt. "Bilinmiyor" asla "yok" sayılmaz.
- **Sürüm:** `version` her anlamlı değişimde (odak değişimi dahil), `page_version` yalnız medya ile ilgili sayfa
  kimliği değişince (medya penceresi varsa onun sayfası/başlığı, yoksa ön plandakinin) artar → tazelik bekçisi
  (`core/mind/voice_gate.say(screen_version=…)`) ve görülen sahnenin geçerliliği buna bakar.
- **SMTC:** `oynuyor` güvenilir; `duraklatildi` yalnız görünen bir medya penceresiyle eşleşiyorsa (arka plan sekmesi
  ekrandaki medya değildir).
- **Olay:** `screen.state` (`page_changed`, `title_changed`, `playback_started`, `playback_paused`, `media_changed`).
Başlıktan sayfa türü okumak BİÇİM işidir (anlam yorumu değil).
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field, replace

from core.jarvis_log import swallowed as _swallowed

AUDIO_ON = 0.002
PLAY_START_SEC = 3.0     # oynamaya başladı demek için son ses en fazla bu kadar eski olabilir
PLAY_KEEP_SEC = 20.0     # oynuyorken bu kadar sessizlik oynamayı bitirmez (sessiz sahne; watching düşüp kalkmasın)
SMTC_MAX_AGE = 5.0
SMTC_POLL_SEC = 1.5

_BROWSER_SUFFIX_RE = re.compile(
    r"\s+[-—–]\s+(?:opera gx|opera|google chrome|chrome|microsoft[​ ]?edge|mozilla firefox|firefox|brave|"
    r"vivaldi|yandex)\s*$", re.IGNORECASE)
_COUNT_PREFIX_RE = re.compile(r"^\(\d+\)\s*")
_YT_SUFFIX_RE = re.compile(r"\s+[-—–]\s+youtube\s*$", re.IGNORECASE)
_PAGE_TR = {"youtube_ana": "YouTube ana sayfası", "youtube": "YouTube sayfası (video ya da arama)",
            "medya": "medya penceresi", "diger": "", "": ""}
_DURUM_TR = {"oynuyor": "oynuyor", "duraklatildi": "duraklatıldı", "bilinmiyor": "bilinmiyor",
             "gorunmuyor": "medya görünmüyor"}


@dataclass(frozen=True)
class Medya:
    durum: str = "gorunmuyor"
    baslik: str = ""
    kanit: str = ""
    kaynak: str = ""        # smtc | ses+baslik | baslik | ses | ""


@dataclass(frozen=True)
class Gorsel:
    metin: str
    ts: float
    page_version: int


@dataclass(frozen=True)
class Snapshot:
    version: int = 0
    page_version: int = 0
    ts: float = 0.0
    fg: str = ""
    monitors: tuple = ()
    page: str = ""
    page_title: str = ""
    media_window: str = ""
    medya: Medya = field(default_factory=Medya)
    gorsel: Gorsel | None = None
    changed_at: float = 0.0
    page_changed_at: float = 0.0   # page_version'ın son arttığı an (yerleşme ve kolaj kareleri buna bakar)
    # Tur 2 N3: ana monitörün / odağın kimliği (kareler ana monitörden alınır). Sayfa değişiminde ya da ön plan veya
    # ana monitördeki pencere değişince artar; medya sayfasını göstermeyen bir kolajın tazeliği buna bakar.
    view_version: int = 0
    view_changed_at: float = 0.0
    # D-2 / tur 3 #2: görünen pencerelerden SAHİBİ başka bir YZ uygulaması süreci olanların başlıkları (kimlik
    # `tools/window_state.other_ai_titles`'tan: süreç adı; başlıktaki "Claude" kelimesi YZ penceresi demek değildir).
    ai_windows: tuple = ()
    # CT1 B2: ön plan penceresinin ekranda kesintisiz görünür olduğu ilk an (ön planda ya da herhangi bir monitörde;
    # biçim işaretleri atılmış başlık anahtarıyla). Uzun süredir açık pencere (Eray'ın geliştirme penceresi) her turda
    # "yeni" gibi vurgulanmasın. `fg_at_start`: pencere Lucy'nin ilk gözleminden beri görünür (gerçek süre bilinmiyor).
    fg_since: float = 0.0
    fg_at_start: bool = True


FG_SETTLED_SEC = 120.0   # bu kadar süre aynı kalan ön plan penceresi "yeni değil" (biçim eşiği, davranış sayacı değil)


_LOCK = threading.Lock()
_S: dict = {"snap": Snapshot(), "audio_at": -1e9}


def _is_media_title(title: str) -> bool:
    try:
        from core.activity.feeders.media import is_media_title

        return is_media_title(title)
    except ImportError:
        return False


def page_of(title: str) -> tuple[str, str]:
    """Pencere başlığından (sayfa türü, sayfa başlığı) — biçim okuması."""
    t = " ".join(str(title or "").split())
    if not t:
        return "", ""
    for _ in range(2):
        t = _BROWSER_SUFFIX_RE.sub("", t)
    t = _COUNT_PREFIX_RE.sub("", t).strip()
    if t.casefold() == "youtube":
        return "youtube_ana", ""
    if _YT_SUFFIX_RE.search(t):
        return "youtube", _YT_SUFFIX_RE.sub("", t).strip()
    if _is_media_title(title):
        return "medya", t
    return "diger", t


# Yayın servisinin kendi sekme biçimi: "<başlık> - YouTube", "<başlık> | Netflix", "<başlık> - Twitch" (biçim okuması).
# Yerel oynatıcılar (VLC/MPC) yok: onların başlığı Eray'ın dosya adıdır, kalıcı depoya konu olarak girmez.
_SERVICE_SUFFIX_RE = re.compile(
    r"\s+[-—–|]\s+(?:youtube|netflix|prime video|disney\+|twitch|blutv|exxen|mubi|crunchyroll|tabii|gain)\s*$",
    re.IGNORECASE)


def media_title_of(title: str) -> str:
    """Kesin tanınmış bir yayın sayfasının içerik başlığı; değilse "" (biçim okuması, kalıcı kayıt için katı yol).
    `page_of`'un "medya" dalı geniş etkinlik kalıbına dayanır (posta/sohbet/belge başlığındaki "film" kelimesi);
    kalıcı depoya giden konu yalnız servisin kendi sekme sonekinden gelir."""
    t = " ".join(str(title or "").split())
    for _ in range(2):
        t = _BROWSER_SUFFIX_RE.sub("", t)
    t = _COUNT_PREFIX_RE.sub("", t).strip()
    m = _SERVICE_SUFFIX_RE.search(t)
    if not m:
        return ""
    return t[:m.start()].strip()


_TITLE_NOISE_RE = re.compile(r"[^\w\s]|[\d_]")


def _title_key(title: str) -> str:
    """Görünürlük anahtarı (biçim işi): dönen simge, "(3)" sayacı, "●" gibi işaretler ve rakamlar atılmış başlık."""
    return " ".join(_TITLE_NOISE_RE.sub(" ", str(title or "").casefold()).split())


def _fold(s: str) -> str:
    return " ".join(str(s or "").casefold().split())


def _smtc_matches_window(smtc_title: str, media_window: str) -> bool:
    """SMTC oturumunun başlığı görünen medya penceresinin başlığıyla örtüşüyor mu (biçim karşılaştırması)."""
    a, b = _fold(smtc_title), _fold(page_of(media_window)[1] or media_window)
    return bool(a and b) and (a in b or b in a)


def _smtc_trusted(now: float, smtc: dict | None, media_window: str) -> bool:
    """Hata avı C2: arka plandaki duraklatılmış bir oturum (eski sekme, Spotify) "ekrandaki medya" değildir. SMTC
    `oynuyor` ise güvenilir; `duraklatildi` yalnız başlığı görünen bir medya penceresiyle eşleşiyorsa."""
    if not smtc or now - float(smtc.get("at") or 0) > SMTC_MAX_AGE:
        return False
    status = smtc.get("status")
    if status == "oynuyor":
        return True
    return status == "duraklatildi" and bool(media_window) and _smtc_matches_window(str(smtc.get("title") or ""),
                                                                                     media_window)


def page_label(page: str) -> str:
    """Sayfa türünün okunur adı ("" = medya değil)."""
    return _PAGE_TR.get(page, "")


def _medya(now: float, prev: Medya, media_window: str, audio_at: float, smtc: dict | None) -> Medya:
    if smtc is not None and _smtc_trusted(now, smtc, media_window):
        app = str(smtc.get("app") or "")
        return Medya(durum=smtc["status"], baslik=str(smtc.get("title") or ""), kaynak="smtc",
                     kanit=f"Windows medya oturumu{f' ({app})' if app else ''}")
    since_audio = now - audio_at
    playing_window = PLAY_KEEP_SEC if prev.durum == "oynuyor" else PLAY_START_SEC
    if media_window:
        if since_audio <= playing_window:
            return Medya(durum="oynuyor", baslik=page_of(media_window)[1], kaynak="ses+baslik",
                         kanit="medya penceresi + sistem sesi çalıyor")
        return Medya(durum="bilinmiyor", baslik=page_of(media_window)[1], kaynak="baslik",
                     kanit="medya penceresi açık ama ses yok (duraklatılmış, sessizde ya da sayfa henüz oynatmıyor "
                           "olabilir)")
    if since_audio <= PLAY_START_SEC:
        return Medya(durum="bilinmiyor", kaynak="ses", kanit="sistem sesi var ama görünen bir medya penceresi yok")
    return Medya(durum="gorunmuyor", kaynak="", kanit="görünen medya penceresi ve sistem sesi yok")


def _publish(kind: str, snap: Snapshot) -> None:
    try:
        from core import bus

        bus.publish(bus.SCREEN_STATE, kind=kind, version=snap.version, page_version=snap.page_version,
                    page=snap.page, page_title=snap.page_title, durum=snap.medya.durum)
    except Exception:  # noqa: BLE001 — olay yayınlanamazsa durum yine güncel kalır
        _swallowed()


def update(*, now: float, fg: str, monitors=(), audio_level: float = 0.0, smtc: dict | None = None,
           ai_windows=()) -> list[str]:
    """Omni tick'inden (tek yazar). Değişim türlerini döndürür ve `screen.state` olarak yayınlar. `ai_windows`: sahibi
    başka bir YZ uygulaması süreci olan görünen pencerelerin başlıkları (süreç kimliğinden; başlıktan çıkarılmaz)."""
    fg = " ".join(str(fg or "").split())[:200]
    mons = tuple((str(n), " ".join(str(t or "").split())[:200]) for n, t in (monitors or ()))
    ai = tuple(" ".join(str(t or "").split())[:200] for t in (ai_windows or ()) if str(t or "").strip())
    media_window = fg if _is_media_title(fg) else next((t for _n, t in mons if _is_media_title(t)), "")
    page, page_title = page_of(media_window or fg)
    events: list[str] = []
    with _LOCK:
        prev: Snapshot = _S["snap"]
        if float(audio_level or 0.0) >= AUDIO_ON:
            _S["audio_at"] = now
        medya = _medya(now, prev.medya, media_window, _S["audio_at"], smtc)
        version, page_version = prev.version, prev.page_version
        page_changed_at = prev.page_changed_at
        view_version, view_changed_at = prev.view_version, prev.view_changed_at
        # Hata avı C1: sayfa sürümü yalnız MEDYA ile ilgili kimlik değişince artar (medya penceresi varsa onun sayfası,
        # yoksa ön plandakinin). 2. monitörde aynı video sürerken odak değişimi ya da başlığı sürekli değişen bir ön
        # plan penceresi (terminal spinner) sayfayı bayatlatmaz; o değişimler yalnız `version`'ı artırır.
        if (page, page_title, bool(media_window)) != (prev.page, prev.page_title, bool(prev.media_window)):
            page_version += 1
            page_changed_at = now
            events.append("page_changed")
        elif (fg, media_window) != (prev.fg, prev.media_window):
            events.append("title_changed")
        if (medya.durum, medya.baslik) != (prev.medya.durum, prev.medya.baslik):
            if medya.durum == "oynuyor" and prev.medya.durum != "oynuyor":
                events.append("playback_started")
            elif prev.medya.durum == "oynuyor" and medya.durum != "oynuyor":
                events.append("playback_paused")
            else:   # oynarken parça/video değişimi de buraya (hata avı C10: "duraklatıldı" değil)
                events.append("media_changed")
        if mons != prev.monitors and not events:
            events.append("monitors_changed")
        if "page_changed" in events or _view_id(fg, mons) != _view_id(prev.fg, prev.monitors):
            view_version += 1
            view_changed_at = now
        if events:
            version += 1
        gorsel = prev.gorsel if (prev.gorsel and prev.gorsel.page_version == page_version) else None
        # CT1 I1: ön plan "ne zamandır" = başlığın ekranda (ön plan ya da herhangi bir monitör) kesintisiz görünür
        # olduğu ilk an. Geri dönülen ama zaten görünür olan pencere ve kıpırdayan başlık (spinner, sayaç) sıfırlamaz.
        _S.setdefault("first_ts", now)
        seen_prev: dict = _S.get("seen") or {}
        visible = {_title_key(t) for t in (fg, *(t for _n, t in mons))} - {""}
        seen = {k: seen_prev.get(k, now) for k in visible}
        fg_key = _title_key(fg)
        if fg_key:
            _S["fg_key"] = fg_key
            fg_since = seen.get(fg_key, now)
            fg_at_start = fg_since <= float(_S.get("first_ts", now))
        else:
            # CT1 final: boş ya da yalnız rakam/işaret başlık (yükleniyor, odak yok) pencere değişimi kanıtı değildir:
            # önceki yaş korunur, son adlı ön plan penceresi görünür sayılmaya devam eder.
            last_key = _S.get("fg_key", "")
            if last_key in seen_prev:
                seen.setdefault(last_key, seen_prev[last_key])
            fg_since, fg_at_start = prev.fg_since, prev.fg_at_start
        _S["seen"] = seen
        snap = Snapshot(version=version, page_version=page_version, ts=now, fg=fg, monitors=mons, page=page,
                        page_title=page_title, media_window=media_window, medya=medya, gorsel=gorsel,
                        changed_at=now if events else prev.changed_at, page_changed_at=page_changed_at,
                        view_version=view_version, view_changed_at=view_changed_at, ai_windows=ai,
                        fg_since=fg_since, fg_at_start=fg_at_start)
        _S["snap"] = snap
        appeared = tuple(t for t in ai if t not in prev.ai_windows)
        gone = tuple(t for t in prev.ai_windows if t not in ai)
    for kind in events:
        _publish(kind, snap)
    if appeared or gone:
        _publish_rival(appeared, gone, ai)
    return events


def _publish_rival(appeared: tuple, gone: tuple, visible: tuple) -> None:
    """Başka bir YZ uygulamasının penceresi belirdi / görünmez oldu (sayfa/sürüm değişimi değildir; `screen.state`'e
    karışmaz)."""
    try:
        from core import bus

        bus.publish(bus.SCREEN_RIVAL_AI, titles=appeared, gone=gone, all=visible)
    except (ImportError, ValueError):   # abone hataları bus'ın kendi hata kanalında; burada yalnız yayın hatası
        _swallowed()


def snapshot() -> Snapshot:
    with _LOCK:
        return _S["snap"]


def media_window() -> str:
    return snapshot().media_window


def empty_monitor_count(total: int, snap: Snapshot | None = None) -> int:
    """Kaç monitör boş (CT1 B9; biçim işi): `monitors` her monitörde en üstte görünen pencereyi taşır — listede
    olmayan ya da en üstünde yalnız masaüstü / Lucy'nin kendi penceresi olan monitör boştur. `total`: sistemdeki
    monitör sayısı. Ekran Durumu henüz hiç yazılmadıysa 0 (bilinmeyen boş sayılmaz)."""
    s = snap or snapshot()
    if not s.ts:
        return 0
    from tools.window_state import is_own_title

    dolu = sum(1 for _n, t in s.monitors if t and not is_own_title(t) and t.casefold() != "program manager")
    return max(0, int(total) - dolu)


def _primary_title(fg: str, mons) -> str:
    """Ana monitörde en üstte görünen pencere (kareler oradan alınır); monitör bilgisi yoksa ön plan."""
    return next((t for n, t in (mons or ()) if n == "ana monitör"), "") or fg


def _view_id(fg: str, mons) -> tuple:
    return fg, _primary_title(fg, mons)


def frame_stamp(snap: Snapshot | None = None) -> tuple:
    """Ana monitör karelerinden yapılan bir gözlemin (dikkat kolajı, kare örnekleme) tazelik damgası (tur 2 N3).

    Döner: (damga, sayfayı_gösteriyor, kare_başlangıcı). Kareler medya sayfasını gösteriyorsa (ana monitördeki pencere
    sayfanın kendisi) damga `page_version`'dır: 2. monitörde odak değişimi bayatlatmaz (C1) ve sahne o sayfaya
    yazılabilir. Göstermiyorsa (video 2. monitörde, ana monitörde VS Code) damga `("view", view_version)`: Eray o
    ekrandan ayrılınca söz bayatlar ve kolaj videonun "görülen sahnesi" diye yazılmaz."""
    s = snap or snapshot()
    if not s.ts:
        return s.page_version, True, 0.0
    on_page = page_of(_primary_title(s.fg, s.monitors)) == (s.page, s.page_title)
    if on_page:
        return s.page_version, True, s.page_changed_at
    return ("view", s.view_version), False, max(s.page_changed_at, s.view_changed_at)


def stale(since) -> bool:
    """Bu sürüme dayanan bir söz/gözlem artık bayat mı? `since`: `page_version` (sayfa ya da başlık değişti mi) ya da
    `frame_stamp`'in `("view", n)` damgası (ana monitör / odak değişti mi)."""
    if since is None:
        return False
    if isinstance(since, tuple):
        return len(since) != 2 or since[0] != "view" or snapshot().view_version != int(since[1])
    return snapshot().page_version != int(since)


def set_visual(text: str, page_version: int, now: float | None = None) -> bool:
    """Görülen sahne (screen-vision işçisi). Bakış sırasında sayfa değiştiyse yazılmaz (False)."""
    t = " ".join(str(text or "").split())[:600]
    if not t:
        return False
    with _LOCK:
        snap: Snapshot = _S["snap"]
        if snap.page_version != int(page_version):
            return False
        _S["snap"] = replace(snap, gorsel=Gorsel(metin=t, ts=time.time() if now is None else now,
                                                  page_version=snap.page_version))
    return True


def _age(now: float, ts: float) -> str:
    return f"{max(0, int(round(now - ts)))} sn önce"


def _fg_age(now: float, s: Snapshot) -> str:
    """Ön plan penceresinin ne zamandır önde olduğu (CT1 B2): kalıcı pencere "yeni değil" diye işaretlenir."""
    if not s.fg_since:   # hiç adlı ön plan görülmedi: yaş bilinmez, uydurulmaz
        return "ne zamandır önde olduğu bilinmiyor"
    sec = max(0.0, now - s.fg_since)
    if sec >= FG_SETTLED_SEC:
        mins = int(sec // 60)
        dur = f"{mins // 60} sa {mins % 60} dk" if mins >= 60 else f"{mins} dk"
        # İlk gözlemden beri açıksa öncesi bilinmez: süre uydurulmaz, alt sınır söylenir (M1).
        return f"{'en az ' if s.fg_at_start else ''}{dur}'dır önde (olağan, yeni değil)"
    if s.fg_at_start:
        return "sen açıldığında zaten açıktı (yeni değil)"
    return "az önce öne geldi"


def prompt_line(now: float | None = None) -> str:
    """Bağlam satırı (beyin bunu KIRPMAZ). Yalnız gerçekten bilinen; bilinmeyen 'bilinmiyor' olarak."""
    s = snapshot()
    if not s.ts:
        return ""
    now = time.time() if now is None else now
    # Titles are not sight (eval 2026-12-13 f3: "ekranda sadece Valorant görüyorum" from a title): the line says what
    # each fact is: window titles from the system; the screen's content only through a look (`görülen sahne`).
    parts = [f"[EKRAN DURUMU] Ekranda şu an ({_age(now, s.ts)} doğrulandı, pencere başlıklarından): ön plandaki "
             f"pencerenin başlığı «{s.fg[:90] or '?'}» — {_fg_age(now, s)}"]
    if len(s.monitors) > 1:
        parts.append("monitörler: " + "; ".join(f"{n} «{t[:70]}»" for n, t in s.monitors))
    label = _PAGE_TR.get(s.page, "")
    if label:
        parts.append(f"sayfa: {label}" + (f" «{s.page_title[:90]}»" if s.page_title else ""))
    m = s.medya
    parts.append(f"medya: {_DURUM_TR.get(m.durum, m.durum)}" + (f" «{m.baslik[:70]}»" if m.baslik else "")
                 + (f" ({m.kanit})" if m.kanit else ""))
    if s.gorsel and s.gorsel.page_version == s.page_version:
        parts.append(f"görülen sahne ({_age(now, s.gorsel.ts)}): {s.gorsel.metin[:300]}")
    else:
        parts.append("ekranın içi: görülmedi (bunlar yalnız başlık; içini görmek için bakman gerekir)")
    if s.ai_windows:   # kimlik süreçten (window_state.other_ai_titles), başlık kelimesinden değil (tur 3 #2)
        names = " ve ".join(f"«{t[:40]}»" for t in s.ai_windows[:2])
        # CT1 (bulgu 9): kimlik karışmasın diye söylenir ama nötr — olağan bir araç, rakip değil; Eray sormadıkça anılmaz.
        who = ("başka yapay zekâ uygulamalarının pencereleri" if len(s.ai_windows) > 1
               else "başka bir yapay zekâ uygulamasının penceresi")
        parts.append(f"{names} {who}: sen değilsin; Eray'ın kullandığı olağan bir araç, rakibin değil")
    return ("; ".join(parts) + ". Ekranla ilgili soruda BU satır geçmişteki eski gözlemlerden önce gelir; burada "
            "olmayan sahneyi uydurma ve 'bilinmiyor'u 'yok' diye söyleme.")


def media_line() -> str:
    """`watch_context` için medya satırı (eski PowerShell sorgusu + 45 sn önbellek yerine)."""
    s = snapshot()
    if not s.ts:
        return "Medya: Ekran Durumu henüz hazır değil (bilinmiyor)."
    m = s.medya
    out = f"Medya: {_DURUM_TR.get(m.durum, m.durum)}" + (f" «{m.baslik[:80]}»" if m.baslik else "") + f" — {m.kanit}"
    label = _PAGE_TR.get(s.page, "")
    if label:
        out += f" | Sayfa: {label}" + (f" «{s.page_title[:80]}»" if s.page_title else "")
    if s.fg:
        out += f" | Odaktaki (klavye) pencere: {s.fg[:80]}"
    if len(s.monitors) > 1:
        out += " | Monitörlerde görünen: " + "; ".join(f"{n}: {t[:60]}" for n, t in s.monitors)
    return out


# ------------------------------------------------------------------ Windows medya oturumu (SMTC) yoklayıcısı
_SMTC: dict = {"data": None, "thread": None, "error": ""}
_SMTC_STATUS = {4: "oynuyor", 5: "duraklatildi"}


def _app_label(aumid: str) -> str:
    a = str(aumid or "").casefold()
    for key, label in (("operagx", "Opera GX"), ("opera", "Opera"), ("chrome", "Chrome"), ("msedge", "Edge"),
                       ("edge", "Edge"), ("firefox", "Firefox"), ("spotify", "Spotify"), ("brave", "Brave"),
                       ("vlc", "VLC")):
        if key in a.replace(" ", ""):
            return label
    return str(aumid or "")[:30]


async def _read_smtc():
    from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager

    mgr = await Manager.request_async()
    best = None
    for sess in mgr.get_sessions():
        status = int(sess.get_playback_info().playback_status)
        if status in _SMTC_STATUS and (best is None or (status == 4 and best[0] != 4)):
            best = (status, sess)
    if best is None:
        return None
    props = await best[1].try_get_media_properties_async()
    return {"status": _SMTC_STATUS[best[0]], "title": str(getattr(props, "title", "") or ""),
            "app": _app_label(best[1].source_app_user_model_id)}


def _smtc_loop() -> None:
    import asyncio

    loop = asyncio.new_event_loop()
    while True:
        try:
            data = loop.run_until_complete(asyncio.wait_for(_read_smtc(), timeout=3.0))
            _SMTC["data"] = dict(data, at=time.time()) if data else {"status": "", "at": time.time()}
            _SMTC["error"] = ""
        except Exception as exc:  # noqa: BLE001 — SMTC okunamazsa medya durumu ses+başlıktan çıkar (bilinmiyor≠yok)
            _SMTC["error"] = f"{type(exc).__name__}: {exc}"[:120]
        time.sleep(SMTC_POLL_SEC)


def start_smtc() -> bool:
    """Yoklayıcıyı başlat (bir kez). `winsdk` yoksa False → medya durumu ses + başlıktan."""
    th = _SMTC.get("thread")
    if th is not None and th.is_alive():
        return True
    try:
        import winsdk.windows.media.control  # noqa: F401
    except ImportError:
        _SMTC["error"] = "winsdk kurulu değil"
        return False
    th = threading.Thread(target=_smtc_loop, name="smtc", daemon=True)
    _SMTC["thread"] = th
    th.start()
    return True


def smtc_now(max_age: float = SMTC_MAX_AGE) -> dict | None:
    d = _SMTC.get("data")
    if not d or not d.get("status") or time.time() - float(d.get("at") or 0) > max_age:
        return None
    return dict(d)


def reset_for_tests() -> None:
    with _LOCK:
        _S["snap"] = Snapshot()
        _S["audio_at"] = -1e9
        _S.pop("seen", None)
        _S.pop("first_ts", None)
        _S.pop("fg_key", None)
