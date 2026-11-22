"""Kendiliğinden tepki motoru (birlikte izleme).

Ekrandaki sahne değiştiğinde Lucy kısa bir yorum yapabilir:
- Aynı sahne tekrar yorumlanmaz (kelime benzerliği).
- Lucy/kullanıcı konuşurken sessiz kalır; tasarruf modunda kapanır.
- ADR-044 (Adım 3): kota, en az ara ve sıralı tavır yoktur. Yeni sahne (kare farkıyla), Omni'nin
  ilginç anı ve Ekran Durumu olayı (`screen.state`: sayfa / oynatma / izlenen içerik değişti) `yorum` dürtüsünü besler;
  söz dürtü ateşlenince doğar (VoiceGate → initiative). Ateşlenince model ya söz söyler ya [SESSIZ] der; tavrını kendi
  anlık hali seçer (canlı tepki istemi ruh hali bloğunu taşır).
- C4 (ADR-051): sahne Lucy'de gerçek bir his uyandırdıysa model cevabın sonuna `[his: ad şiddet]` yazar (sussa bile).
  Etiket VoiceGate'ten ÖNCE ayıklanır (ses, panel, geçmiş, tekrar koruması görmez; `will.IRADE_ETIKETLERI`) ve
  `soul/affect` → `mood.apply_scene` yoluyla duyguya işlenir. Etiket yoksa his yoktur (kod his uydurmaz).

Ses çıkışı `set_handler()` ile dışarıdan bağlanır (main.py -> speaker.speak).
"""
from core.jarvis_log import swallowed as _swallowed
import math
import re
import sys
import threading
import time
from collections import deque

from core.jarvis_log import get_logger

log = get_logger("watch")

_NEG = {"bir", "bu", "şu", "ve", "ile", "çok", "daha", "gibi", "olan", "var", "yok",
        "için", "de", "da", "ki", "mi", "ama", "görünüyor", "görülüyor", "ekranda"}
# Sessizlik sözleşmesi: model "konuşmaya değmez" derse SADECE bu etiketi yazar.
_SILENT_RE = re.compile(r"\[\s*sess[İIiıi]z\s*\]", re.IGNORECASE)
# Cümle içindeki gizli etiketler ([mutlu] vb.) sese/karşılaştırmaya karışmasın.
_TAG_RE = re.compile(r"\[[^\[\]\n]{1,80}\]", re.IGNORECASE)
_lock = threading.Lock()
_state = {
    "handler": None,
    "last_desc": "",
    "spoken": 0,
    "last_line": "",
    "skipped": "",
    "lines": deque(maxlen=4),
    "silent": 0,
    # Aynı sahnenin tekrar tekrar yorumlanmasını engelleyen kısa hafıza.
    "seen_descs": deque(maxlen=8),
    "self_window_skips": 0,
    "last_at": 0.0,
}


def _note_scene(scene: str) -> None:
    """Sahneyi işlendi olarak işaretle (LLM sussa/tekrar etse bile tekrar sorulmasın)."""
    with _lock:
        _state["last_desc"] = scene
        try:
            _state["seen_descs"].append(scene)
        except Exception:
            _swallowed()


def _scene_seen(scene: str) -> bool:
    with _lock:
        old = list(_state.get("seen_descs") or [])
    return any(_similar(scene, s) for s in old)

def set_handler(fn) -> None:
    """Lucy konuşsun mu? fn(text) -> bool (konuştuysa True)."""
    with _lock:
        _state["handler"] = fn


def is_chat_active() -> bool:
    """Sohbet sürüyor mu? Konuşma zemini (Eray konuşuyor ya da Lucy'nin sırası; sabit süre yok — core/mind/urges.floor)."""
    from core.mind import initiative

    return initiative.floor_busy()


def _cfg(key, default):
    """Ayar: tek katman (core.config: ortam > preferences.json > varsayılan)."""
    from core import config
    return config.get(key, default)


def _words(text: str) -> set:
    return {w for w in re.findall(r"[0-9a-zçğıöşü]+", (text or "").lower())
            if len(w) > 2 and w not in _NEG}


def _similar(a: str, b: str) -> bool:
    """İki sahne açıklaması aynı şeyi mi anlatıyor?"""
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return False
    return len(wa & wb) / max(1, min(len(wa), len(wb))) >= 0.6


def _busy() -> bool:
    try:
        from tools.video_audio import lucy_speaking
        if lucy_speaking():
            return True
    except Exception:
        _swallowed()
    try:
        from core import metrics
        if metrics.economy_mode():
            return True
    except Exception:
        _swallowed()
    return False


def deliver(line: str) -> bool:
    """Kendiliğinden sözü bağlı ses çıkışına ver (izleme yorumu ve anlatım aynı çıkışı kullanır)."""
    with _lock:
        handler = _state["handler"]
    if handler is None:
        return False
    try:
        return bool(handler(line))
    except Exception as exc:  # noqa: BLE001 — ses çıkışı hatası sözü düşürür, izleme sürer
        log.warning(f"söz konuşulamadı: {exc}")
        return False


def has_handler() -> bool:
    with _lock:
        return _state["handler"] is not None


def maybe_react(scene: str, prev: str = "", diff: float = 0.0, media: str = "",
                heard: str = "", spike: bool = False, self_window: bool = False,
                screen_version: int | tuple | None = None, interest: float | None = None):
    """Sahne yeni ve ilginçse kısa, canlı bir yorum üretir ve konuşturur. Yoksa None.

    `heard`: son duyulan konuşma (transkript) — yorum gerçekçi olsun diye bağlama girer.
    `spike`: ses patlaması (kahkaha/bağırma) — görüntü aynı olsa da tepki verilir.
    `interest`: sahne Omni'nin ilginç anından geldiyse skoru (dürtüyü `initiative.note_interest` zaten besledi).
    """
    scene = " ".join(str(scene or "").split())[:400]
    if not scene:
        return None
    # Kendi penceremiz (Jarvis 3D / Lucy) sahne sanılmasın; bkz. tools/video maskeleme.
    if self_window or "jarvis 3d" in scene.casefold():
        with _lock:
            _state["skipped"] = "self_window"
            _state["self_window_skips"] = int(_state.get("self_window_skips") or 0) + 1
        return None
    return _react_live(scene, prev, diff, media, heard, spike, screen_version, interest)


def _react_live(scene: str, prev: str, diff: float, media: str, heard: str, spike: bool,
                screen_version, interest: float | None):
    """Sahne yorum dürtüsünü besler; söz dürtü ateşlenince (VoiceGate → initiative) doğar."""
    if not bool(_cfg("watch.react", True)):
        return None
    prev = " ".join(str(prev or _state.get("last_desc") or "").split())[:400]
    if not spike and float(diff or 0.0) < 0.12 and (_similar(scene, prev) or _scene_seen(scene)):
        _state["skipped"] = "similar" if _similar(scene, prev) else "same_scene"
        return None
    from core.mind import initiative

    if interest is None:
        # Yeni bir sahne (izleme döngüsü saniyede bir bakabilir): küçük kıpırtı neredeyse hiç, büyük değişim belirgin
        # (fark²; ses patlaması tam). Güçlü an Omni'nin ilginç anından gelir (dürtüyü note_interest zaten besledi).
        d = max(0.0, min(1.0, float(diff or 0.0)))
        initiative.feed_event("yorum", "sahne", scale=max(d * d, 1.0 if spike else 0.0), reason=f"sahne: {scene[:80]}")
    if is_chat_active():
        _state["skipped"] = "chat_active"
        return None
    if _busy():
        _state["skipped"] = "busy"
        return None
    if not has_handler():
        _state["skipped"] = "no_handler"
        return None
    context = _live_context(scene, prev, media, heard)
    # Sahne yalnız yorumlandıysa "görüldü" sayılır: dürtü ateşlenmediği / zemin dolu olduğu için konuşulmayan an sonra
    # yeniden tartılabilir (yorumlanmamış sahne kara listeye girmez).
    felt: dict = {}
    # Tepe an (C4): anın gücü yalnız bu söz denemesinin bağlamında taşınır (ContextVar; `_say_and_note` etrafında kurulur,
    # finally'de geri alınır), böylece başka izleme sözü ne çalar ne bayat tepe devralır.
    if interest is not None:
        an = interest
    else:
        d0 = max(0.0, min(1.0, float(diff or 0.0)))
        an = max(d0 * d0, 1.0 if spike else 0.0)
    with initiative.watch_moment(an):
        line = _say_and_note("watch", context, scene, diff, screen_version, note_unspoken=False, felt=felt)
    if felt.get("his"):
        # C4: Lucy'nin kendi yazdığı his (sussa da gerçek); konu yalnız medya başlığı (sahne betimi kalıcı nedene girmez).
        _feel_scene(felt["his"], felt["siddet"], media)
        # Karşılaşma (Y1 D15): tepkinin gücü Lucy'nin kendi hissidir.
        _note_encounter(media, felt["siddet"], scene)
    elif line:
        # Karşılaşma (Y1, ADR-058 D15): his etiketi yoksa yalnız gerçekten söylenmiş bir yorumdan sonra, anın gücüyle.
        if interest is not None:
            guc = interest
        else:
            d = max(0.0, min(1.0, float(diff or 0.0)))
            guc = max(d * d, 1.0 if spike else 0.0)
        _note_encounter(media, guc, scene)
    return line


def _feel_scene(his: str, siddet: float, media: str) -> None:
    """Sahne hissini duygu otoritesine işle (`soul/affect.appraise`, kind="sahne"). Hata yutulur: söz sürer."""
    try:
        from soul import affect

        affect.appraise(affect.AffectEvent("sahne", sub=his, intensity=float(siddet), text=_media_konu(media)))
    except (ImportError, AttributeError, TypeError, ValueError, KeyError, RuntimeError, OSError):
        _swallowed()


# ---- C4 sahne hissi etiketi (biçim işi, ADR-043: yalnız Lucy'nin KENDİ yazdığı yapısal etiket okunur) ----
_HIS_RE = re.compile(r"\[\s*h[iıIİ]s\s*:([^\[\]\n]*)\]?", re.IGNORECASE)
_HIS_AD_RE = re.compile(r"[a-zçğıöşü]+")
_HIS_SAYI_RE = re.compile(r"\d+(?:[.,]\d+)?|[.,]\d+")
_ASCII = str.maketrans("çğıöşü", "cgiosu")
# mühendislik: etiket adı var ama şiddet yazılmamışsa orta şiddet okunur (biçim eksiği; his yine Lucy'nin).
_ORTA_SIDDET = 0.5


def _his_adlari() -> tuple:
    """Tanınan his adları — tek kaynak `ic_dunya.duygu.sahne` (`urges.params()`)."""
    try:
        from core.mind import urges

        return tuple(urges.params()["duygu"]["sahne"].keys())
    except (ImportError, KeyError, TypeError, ValueError, AttributeError):
        _swallowed()
        return ()


def _fold(text: str) -> str:
    t = str(text or "").replace("İ", "i").replace("I", "ı").lower()
    return t.translate(_ASCII)


def split_feeling(raw: str) -> tuple[str, str | None, float]:
    """`raw` → (etiketsiz söz, his adı ya da None, şiddet 0..1). Bütün `[his: …]` etiketleri (kapanmamış dahil) sözden
    atılır; birden çok geçerliyse en güçlüsü. Tanınmayan ad ya da etiketsiz cevap → (söz, None, 0.0): kod his uydurmaz.
    `[SESSIZ]` gibi diğer biçim etiketlerine dokunulmaz (sessizliği VoiceGate uygular)."""
    s = str(raw or "")
    adlar = set(_his_adlari())
    his, siddet = None, 0.0
    for m in _HIS_RE.finditer(s):
        body = _fold(m.group(1))
        ad = next((w for w in _HIS_AD_RE.findall(body) if w in adlar), None)
        if ad is None:
            continue
        num = _HIS_SAYI_RE.search(body)
        try:
            v = float(num.group(0).replace(",", ".")) if num else _ORTA_SIDDET
        except ValueError:
            v = _ORTA_SIDDET
        v = max(0.0, min(1.0, v)) if math.isfinite(v) else 0.0
        if v > 0.0 and (his is None or v > siddet):
            his, siddet = ad, v
    text = " ".join(_HIS_RE.sub(" ", s).split())
    return text, his, (siddet if his else 0.0)


def _omni_paused() -> bool:
    """Omni duraklatıldıysa (Eray'ın özel anı) karşılaşma yazılmaz. Modül yüklü değilse çalışmıyordur; okunamazsa
    gizlilik lehine duraklatılmış sayılır."""
    mod = sys.modules.get("perception.omni_watch")
    if mod is None:
        return False
    try:
        return bool(mod.status().get("paused"))
    except (AttributeError, TypeError, ValueError, KeyError, RuntimeError, OSError):
        _swallowed()
        return True


_KARSILASMA_KANIT = "izlerken güçlü bir tepki verdin"


def _media_konu(media: str) -> str:
    """Karşılaşmanın konusu yalnız bir MEDYA başlığından (D15): olaydaki `media` ham ön plan pencere başlığıdır;
    medya başlığı değilse (belge, posta, sohbet sekmesi…) konu yoktur. Tarayıcı adı/sayaç biçim okumasıyla atılır."""
    try:
        from perception import screen_state

        baslik = screen_state.media_title_of(str(media or ""))
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return ""
    # Geniş etkinlik kalıbı (`page_of` "medya") burada kullanılmaz: kalıcı konu yalnız servis sekme sonekiyle
    # kesin tanınan bir yayın başlığıdır; posta/sohbet/editör başlığı asla.
    return " ".join(str(baslik or "").split())[:120]


def _note_encounter(media: str, guc, scene: str) -> None:
    """Lucy'nin güçlü tepki verdiği izleme anı → yansımanın girdisi (`life.note_encounter`; ilgi değil, aday).
    Konu yalnız medya başlığıdır (pencere başlığı asla; `_media_konu`), kanıt nötr özettir (sahne metni asla);
    hassas başlık, görüşme ve Omni duraklaması → kayıt yok.
    Dış içerik veridir."""
    try:
        g = float(guc)
    except (TypeError, ValueError):
        return
    # D15 eşiği: güçlü tepki (Omni ilginç anı skoru ya da sahne farkı²/ses patlaması) en az üçte iki.
    if not math.isfinite(g) or g < 2.0 / 3.0:
        return
    konu = _media_konu(media)
    if not konu:
        return
    try:
        from core.brain_policy import SENSITIVE_WINDOW_KEYWORDS
        from core.mind import initiative, life

        low = konu.casefold()
        if any(k in low for k in SENSITIVE_WINDOW_KEYWORDS):   # gizlilik süzgeci (biçim; anlama kararı değil)
            return
        if initiative.current_activity() == "görüşme" or _omni_paused():
            return
        # Kanıt yalnız nötr bir özet: sahne betimi ekrandaki yazıyı taşıyabilir, kalıcı depoya ve yansımaya girmez.
        life.note_encounter(konu, "izleme", min(1.0, g), _KARSILASMA_KANIT)
    except (ImportError, AttributeError, TypeError, ValueError, KeyError, RuntimeError, OSError):
        _swallowed()


# Persona `modes.watch` okunamazsa yedek (aynı sözleşme: sessizlik + his etiketi; kişilik taşımaz).
_YEDEK_IZLEME = ("Söyleyecek gerçekten ilginç, komik ya da anlamlı bir şeyin yoksa sözün yerine yalnız [SESSIZ] yaz. "
                 "Sahne içinde gerçekten bir his uyandırdıysa (sussan bile) cevabının en sonuna [his: ad şiddet] yaz; "
                 "ad şunlardan biri: {hisler}; şiddet 0 ile 1 arası. Etiket sesli okunmaz; hissetmediğini yazma.")


def _watch_mode_line() -> str:
    """İzleme kipi satırı (persona `modes.watch`; `{hisler}` = tanınan his adları, tek kaynak `duygu.sahne`)."""
    try:
        from soul import persona

        text = str(persona.modes().get("watch") or "").strip()
        user = persona.user_name()
    except (ImportError, AttributeError, TypeError, ValueError, OSError):
        _swallowed()
        text, user = "", "Eray"
    text = text or _YEDEK_IZLEME
    return text.replace("{hisler}", ", ".join(_his_adlari()) or "heyecan").replace("{user}", user or "Eray")


def _live_context(scene: str, prev: str, media: str, heard: str) -> str:
    """Yorum istemi: sıralı tavır ya da hazır duygu listesi yok — tavrı ve hissi Lucy'nin o anki hali seçer (canlı
    tepki sistemi ruh hali bloğunu taşır); uzunluk sayısı yok. His etiketinin ad listesi biçim sözleşmesidir."""
    with _lock:
        recent = " | ".join(list(_state.get("lines") or []))
    heard_txt = " ".join(str(heard or "").split())[:220]
    return (
        f"Eray seninle birlikte ekrana bakıyor. Ekranda şu an: {scene}. "
        f"Önceki sahne: {prev or 'bilinmiyor'}. "
        f"Duyulan son konuşma: {heard_txt or 'yok'}. Medya: {media or 'bilinmiyor'}. "
        "Bu ana nasıl tepki vereceğini o anki hâlin ve sahnenin kendisi belirlesin; hazır bir kalıba uyma. "
        "Samimi ve doğal konuş; görmediğin/duymadığın şeyi uydurma. "
        + _watch_mode_line()
        + (f" Şu son yorumlarını TEKRAR ETME: {recent}" if recent else "")
    )


def _say_and_note(intent: str, context: str, scene: str, diff: float, screen_version,
                  note_unspoken: bool = True, felt: dict | None = None):
    """Ortak üretim + teslim + kayıt (VoiceGate kapısından konuşur). `note_unspoken`: konuşulmayan sahne de
    "görüldü" sayılsın mı. `felt`: verilirse son üretimin `[his: …]` hissi buraya yazılır ({"his", "siddet"});
    etiket VoiceGate'e hiç ulaşmaz (ADR-057 tek ses: ses, panel, geçmiş, tekrar koruması etiketsiz söz görür)."""
    from core import mind

    def _produce(avoid: str) -> str:
        try:
            from core.live_voice import generate_live_reaction
            ctx = context + (f" {avoid}." if avoid else "")
            raw = (generate_live_reaction(ctx, fallback="", keep_silent=True) or "").strip()
        except (ImportError, RuntimeError, OSError, TypeError, ValueError) as exc:   # model hatası yorumu düşürür
            log.warning(f"yorum üretilemedi: {exc}")
            return ""
        raw, his, siddet = split_feeling(raw)
        if felt is not None:
            felt.clear()
            if his:
                felt.update(his=his, siddet=siddet)
        line = " ".join(_TAG_RE.sub(" ", raw).split())[:180]
        if not _SILENT_RE.search(raw) and len(_words(line)) < 2:
            return ""
        return raw

    # Tazelik (ADR-043 A4): sahneye bakıldıktan sonra sayfa değiştiyse söz seslendirilmeden atılır.
    res = mind.say(intent, _produce, deliver, screen_version=screen_version)
    if not res.spoken:
        if res.reason == "sessiz/boş":
            _state["silent"] = int(_state.get("silent") or 0) + 1
            _state["skipped"] = "silent_tag"
        elif res.reason.startswith("tekrar"):
            _state["skipped"] = "repeat_line"
        else:
            _state["skipped"] = res.reason or "not_spoken"
        if note_unspoken:
            _note_scene(scene)
        return None
    line = res.text

    _note_scene(scene)
    with _lock:
        _state["spoken"] += 1
        _state["last_at"] = time.monotonic()
        _state["last_line"] = line
        _state["lines"].append(line)
        _state["skipped"] = ""
    try:
        from core import agent_events
        agent_events.emit("watch_reaction", scene=scene[:200], line=line, diff=round(float(diff or 0), 3))
    except Exception:
        _swallowed()
    log.info(f"kendiliğinden yorum: {line}")
    return line


def status() -> dict:
    chat_active = is_chat_active()   # kilit DIŞINDA (is_chat_active kendi kilidini alır)
    with _lock:
        return {"spoken": _state["spoken"], "last_desc": _state["last_desc"],
                "last_line": _state["last_line"], "skipped": _state["skipped"],
                "silent": int(_state.get("silent") or 0),
                "last_at": float(_state.get("last_at") or 0.0),
                "seen": len(_state.get("seen_descs") or []),
                "self_window_skips": int(_state.get("self_window_skips") or 0),
                "chat_active": chat_active,
                "handler": bool(_state["handler"])}


# ---- Modül sözleşmesi + olay abonelikleri (Faz 3) ----
from core import bus as _bus  # noqa: E402
from core import modules as _modules  # noqa: E402

MANIFEST = _modules.register(_modules.Manifest(
    name="watch_react",
    summary="Ekranda yeni/ilginç sahne görünce kısa canlı yorum",
    reads=("scene", "mood", "chat_lock"),
    writes=("voice",),
    subscribes=(_bus.SCENE_OBSERVED, _bus.SCREEN_STATE),
    publishes=(),
    flag="JARVIS_MODULE_WATCH_REACT",
))


def _on_scene(scene="", prev="", diff=0.0, media="", heard="", spike=False, self_window=False, screen_version=None,
              **_p):
    if MANIFEST.enabled():
        maybe_react(scene, prev=prev, diff=diff, media=media, heard=heard, spike=spike,
                    self_window=self_window, screen_version=screen_version, interest=_p.get("interest"))


# Ekran Durumu olayları içinde izlenen şeyin kendisinin değiştiği anlar (biçim: olay türü, anlam yorumu değil). Başlık /
# monitör kıpırtısı (terminal spinner, odak değişimi) yorum isteği doğurmaz.
_YORUM_OLAYLARI = ("page_changed", "playback_started", "playback_paused", "media_changed")


def _on_screen_state(kind="", page_title="", **_p) -> None:
    """Ekran Durumu olayı yorum dürtüsünü besler (söz, sahne geldiğinde dürtü ateşlenirse)."""
    if kind not in _YORUM_OLAYLARI or not MANIFEST.enabled():
        return
    from core.mind import initiative

    initiative.feed_event("yorum", "ekran_olayi", reason=f"ekran: {kind} {str(page_title or '')[:60]}".strip())


_bus.subscribe(_bus.SCENE_OBSERVED, _on_scene, module="watch_react")
_bus.subscribe(_bus.SCREEN_STATE, _on_screen_state, module="watch_react")
