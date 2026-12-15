"""CT1 B3 — tarayıcıyla açılan sayfanın GERÇEK durumu + engel sınıflandırması (canlı test 1, bulgu 3).

Kayıt (2026-11-20 20:05:12–20:05:34): `youtube_find` + `browser_tab` sonrası Lucy "açtım" dedi; sayfada yaş doğrulama
vardı. Araç sonucu gezinmenin bittiğini söylüyordu, videonun oynadığını değil. Eray'ın kararı (spec B3): "çözebileceği
her şeyi çözsün … Lucy bebek değil" — engel iki sınıftır: `cozulur` (Lucy kendi elleriyle çözer) / `eray_gerekir`
(durur, söyler, alternatif önerir). Sınıflandırma görme modelinde (anlama), kelime listesinde değil.

Ağ / gerçek pencere / gerçek görme yok: SMTC, ses, pencere görüntüsü ve görme çağrısı sahte.
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="ct1_page_check_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))

import config.settings  # noqa: E402,F401 — .env'i override=True ile yükler; anahtarlar SONRA temizlenir
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "0"   # final wave I1: legacy (flag-off) expectations; the new path has its own tests


for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)

PASS = 0

YT_TITLE = "Elraenn GTA 6 Fragman Tepki - YouTube - Opera"


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class Spy:
    """Çağrı sayan sahte işlev (görme/yakalama)."""

    def __init__(self, ret=None, exc=None):
        self.ret, self.exc, self.calls = ret, exc, []

    def __call__(self, *a, **k):
        self.calls.append((a, k))
        if self.exc is not None:
            raise self.exc
        return self.ret


def _no_smtc():
    return None


def _no_audio(_t0=0.0):
    return False


def _grab(_title):
    return object()   # görüntü nesnesi (sahte); görme sahte olduğu için içeriği okunmaz


def oynuyorsa_dogrulandi():
    from tools import page_check as PC

    vision = Spy(ret="{}")
    smtc = {"status": "oynuyor", "title": "Elraenn GTA 6 Fragman Tepki", "app": "Opera"}
    st = PC.check(YT_TITLE, expect_media=True, wait_sec=0, vision_fn=vision, smtc_fn=lambda: dict(smtc),
                  audio_fn=_no_audio, grab_fn=Spy(ret=object()))
    check(st.oynuyor is True and st.dogrulandi is True, f"SMTC oynuyor + pencere eşleşir → doğrulandı: {st}")
    r = PC.render(st)
    check(r.startswith("SAYFA DURUMU: video oynuyor (kanıt: "), f"render 'video oynuyor': {r}")
    check(vision.calls == [], "oynatma kanıtı varken görme ÇAĞRILMAZ (§19A israf yok)")

    # Sistem sesi kanıtı da yeter (SMTC yoksa).
    vision2 = Spy(ret="{}")
    st2 = PC.check(YT_TITLE, expect_media=True, wait_sec=0, vision_fn=vision2, smtc_fn=_no_smtc,
                   audio_fn=lambda _t0: True, grab_fn=_grab)
    check(st2.dogrulandi and st2.oynuyor is True and vision2.calls == [], f"ses kanıtı → doğrulandı: {st2}")


def baska_sekme_smtc_sayilmaz():
    """Arka plandaki başka bir sekmenin/uygulamanın oynayan SMTC oturumu bu sayfanın kanıtı değildir."""
    from tools import page_check as PC

    vision = Spy(ret=json.dumps({"gorunen": "YouTube oynatıcısı duraklatılmış", "engel": "oynatıcı durmuş",
                                 "sinif": "cozulur"}))
    smtc = {"status": "oynuyor", "title": "Spotify — Lo-fi beats", "app": "Spotify"}
    st = PC.check(YT_TITLE, expect_media=True, wait_sec=0, vision_fn=vision, smtc_fn=lambda: dict(smtc),
                  audio_fn=_no_audio, grab_fn=_grab)
    check(st.dogrulandi is False and len(vision.calls) == 1, f"eşleşmeyen SMTC kanıt sayılmaz, sayfaya bakılır: {st}")
    # Spotify çalarken duyulan sistem sesi Spotify'ındır; yaş kapısında takılı videonun kanıtı olamaz.
    st2 = PC.check(YT_TITLE, expect_media=True, wait_sec=0, vision_fn=Spy(ret="{}"), smtc_fn=lambda: dict(smtc),
                   audio_fn=lambda _t0: True, grab_fn=_grab)
    check(st2.dogrulandi is False and st2.oynuyor is not True, f"başka oturumun sesi kanıt sayılmaz: {st2}")


def yas_dogrulama_eray_gerekir():
    from tools import page_check as PC

    out = json.dumps({"gorunen": "YouTube oynatıcısı",
                      "engel": "Bu video yaş kısıtlamalı; yaşını doğrulamak için kimlik ya da kredi kartı istiyor",
                      "sinif": "eray_gerekir"}, ensure_ascii=False)
    vision = Spy(ret=out)
    st = PC.check(YT_TITLE, expect_media=True, wait_sec=0, vision_fn=vision, smtc_fn=_no_smtc, audio_fn=_no_audio,
                  grab_fn=_grab)
    check(st.engel_sinifi == "eray_gerekir" and st.dogrulandi is False and st.oynuyor is not True,
          f"yaş/kimlik doğrulaması → eray_gerekir: {st}")
    check(len(vision.calls) == 1, f"TEK görme çağrısı: {len(vision.calls)}")
    prompt = " ".join(str(x) for x in vision.calls[0][0]) + " ".join(str(v) for v in vision.calls[0][1].values())
    check("cozulur" in prompt and "eray_gerekir" in prompt and "JSON" in prompt,
          "istem iki sınıfı anlamıyla tarif eder ve JSON ister")
    r = PC.render(st)
    check("geçmeye ÇALIŞMA" in r and "alternatif" in r, f"render: geçmeye çalışma + alternatif öner: {r}")
    check("kendin çözebilirsin" not in r, "kimlik engeli asla 'kendin çöz' diye sunulmaz")
    check("kimlik" in r and "yaş kısıtlamalı" in r, f"engel metni aynen taşınır: {r}")


def cerez_cozulur():
    from tools import page_check as PC

    out = json.dumps({"engel": "Çerez izni penceresi: Tümünü kabul et / Reddet", "sinif": "cozulur"},
                     ensure_ascii=False)
    st = PC.check("Haber sitesi - Opera", expect_media=False, wait_sec=0, vision_fn=Spy(ret=out), smtc_fn=_no_smtc,
                  audio_fn=_no_audio, grab_fn=_grab)
    check(st.engel_sinifi == "cozulur" and st.dogrulandi is False, f"çerez penceresi → cozulur: {st}")
    r = PC.render(st)
    check("kendin çözebilirsin" in r and "gizliliği koruyan" in r, f"render: kendin çöz + gizlilik: {r}")
    check("page_state" in r and "Çözmeden 'açtım' deme" in r, f"render: yeniden doğrula, 'açtım' deme: {r}")
    check("screen_click" in r and "see_screen" in r, f"I3: render gerçekten kullanılabilir elleri anar: {r}")

    # Biçim: model JSON'u kod çiti içinde verirse de okunur (biçim işi, karar değil).
    fenced = "```json\n" + out + "\n```"
    st2 = PC.check("Haber sitesi - Opera", expect_media=False, wait_sec=0, vision_fn=Spy(ret=fenced),
                   smtc_fn=_no_smtc, audio_fn=_no_audio, grab_fn=_grab)
    check(st2.engel_sinifi == "cozulur", f"kod çitli JSON okunur: {st2}")


def sinif_disi_bilinmiyor():
    from tools import page_check as PC

    for raw in (json.dumps({"gorunen": "bir sayfa", "engel": "bir şey var", "sinif": "belki"}),
                "Sayfada bir çerez penceresi var gibi.",
                json.dumps({"gorunen": "x", "engel": "", "sinif": ["cozulur"]}),
                json.dumps(["cozulur"])):
        st = PC.check(YT_TITLE, expect_media=True, wait_sec=0, vision_fn=Spy(ret=raw), smtc_fn=_no_smtc,
                      audio_fn=_no_audio, grab_fn=_grab)
        check(st.engel_sinifi == "bilinmiyor" and st.dogrulandi is False, f"sınıf dışı / JSON değil → bilinmiyor: {raw!r} {st}")
        r = PC.render(st)
        check(r.startswith("SAYFA DURUMU: doğrulanamadı") and "'Açtım/oynuyor' deme" in r, f"dürüst render: {r}")
        check("kendin çözebilirsin" not in r, "bilinmeyen engel 'kendin çöz' diye sunulmaz")


def gorme_yoksa_dogrulanamadi():
    from tools import page_check as PC

    st = PC.check(YT_TITLE, expect_media=True, wait_sec=0, vision_fn=Spy(exc=RuntimeError("anahtar yok")),
                  smtc_fn=_no_smtc, audio_fn=_no_audio, grab_fn=_grab)
    check(st.dogrulandi is False and st.gorunen == "" and st.engel_sinifi == "bilinmiyor", f"görme hatası: {st}")
    r = PC.render(st)
    check("doğrulanamadı" in r and "Açtım" in r, f"render 'doğrulanamadı', 'açtım' deme: {r}")

    # Pencere yakalanamazsa da görmeye boş görüntü gitmez; aynı dürüst sonuç.
    vision = Spy(ret="{}")
    st2 = PC.check(YT_TITLE, expect_media=True, wait_sec=0, vision_fn=vision, smtc_fn=_no_smtc,
                   audio_fn=_no_audio, grab_fn=lambda _t: None)
    check(st2.dogrulandi is False and st2.engel_sinifi == "bilinmiyor" and vision.calls == [],
          f"yakalama yok → görme çağrılmaz, doğrulanamadı: {st2}")

    # SMTC / ses okuyucusu hata verirse araç çökmez.
    def boom(*_a):
        raise OSError("winsdk yok")

    st3 = PC.check(YT_TITLE, expect_media=True, wait_sec=0, vision_fn=Spy(exc=RuntimeError("x")), smtc_fn=boom,
                   audio_fn=boom, grab_fn=_grab)
    check(st3.dogrulandi is False, f"kanıt okuyucusu hatası → doğrulanamadı: {st3}")


def sadece_okur():
    """Kod (ad/öznitelik/içe aktarma) girdi olayı göndermez. Dize sabitleri sayılmaz: render metni Lucy'ye çözmek için
    elinin adını (`screen_click`) söyler — denetçi Ruling'i (I3); el beyindedir, bu modülde değil."""
    import ast

    tree = ast.parse((ROOT / "tools" / "page_check.py").read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.alias):
            names.add(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.arg)):
            names.add(getattr(node, "name", "") or getattr(node, "arg", ""))
    blob = " ".join(names).casefold()
    for tok in ("click", "sendkeys", "send_keys", "press", "type_", "hotkey", "sendinput", "pyautogui"):
        check(tok not in blob, f"page_check yalnız OKUR (kodda {tok!r} yok)")


class FakeOS:
    """browser_tabs_test kalıbı: tarayıcı penceresi aktif sekmenin başlığını gösterir."""

    def __init__(self, titles_by_url):
        self.win = {1: ["Visual Studio Code", "code.exe"], 2: ["YouTube - Opera", "opera.exe"]}
        self.fg = 1
        self.t = 0.0
        self.opened = []
        self.titles_by_url = titles_by_url

    def windows(self):
        return [(h, t, p) for h, (t, p) in self.win.items()]

    def foreground(self):
        return self.fg

    def focus(self, hwnd):
        self.fg = hwnd
        return True

    def hotkey(self, *keys):
        pass

    def write(self, text):
        return True

    def press(self, key):
        pass

    def open_url(self, url):
        self.opened.append(url)
        self.win[2][0] = self.titles_by_url.get(url, "Yeni sayfa") + " - Opera"
        self.fg = 2
        return f"Açıldı: {url}"

    def sleep(self, sec):
        self.t += sec

    def now(self):
        return self.t


def browser_tab_sonucu_durum_tasir():
    from tools import browser_tabs as T
    from tools import page_check as PC

    url = "https://www.youtube.com/watch?v=x"
    os_ = FakeOS({url: "Elraenn GTA 6 Fragman Tepki - YouTube"})
    T.reset_for_tests(os_impl=os_)
    calls = []

    def fake_check(window_title, expect_media, wait_sec=6.0, **kw):
        calls.append((window_title, expect_media))
        return PC.PageState(oynuyor=None, kanit="", gorunen="YouTube oynatıcısı",
                            engel="Yaş doğrulaması kimlik istiyor", engel_sinifi="eray_gerekir", dogrulandi=False)

    with patch.object(PC, "check", fake_check):
        r = T.ac(url, nerede="yeni", baslik="Elraenn GTA 6 Fragman Tepki")
    check(r.startswith("YENİ SEKMEDE AÇILDI") and "\nSAYFA DURUMU:" in r, f"açma sonucu sayfa durumunu taşır: {r}")
    check("geçmeye ÇALIŞMA" in r, f"engel sınıfı sonuçta: {r}")
    check(calls and calls[0][1] is True and "Elraenn" in calls[0][0],
          f"YouTube izleme adresi → medya beklenir, Lucy'nin sekmesinin penceresi okunur: {calls}")

    # Açılmayan iş (URL yok) sayfa durumu taşımaz — bakılacak sayfa yok.
    with patch.object(PC, "check", fake_check):
        r2 = T.ac("", nerede="yeni")
    check("SAYFA DURUMU" not in r2, f"açılmayan sayfa için kontrol yok: {r2}")


def medya_olmayan_sayfa():
    from tools import browser_tabs as T
    from tools import page_check as PC

    check(PC.is_media_url("https://www.youtube.com/watch?v=x") and PC.is_media_url("https://youtu.be/abc")
          and PC.is_media_url("https://www.twitch.tv/elraenn") and PC.is_media_url("https://vimeo.com/123"),
          "medya adresi biçimleri")
    check(not PC.is_media_url("https://openrouter.ai") and not PC.is_media_url("https://www.youtube.com/"),
          "medya olmayan adresler")

    url = "https://openrouter.ai"
    os_ = FakeOS({url: "OpenRouter"})
    T.reset_for_tests(os_impl=os_)
    seen = []
    real_check = PC.check
    vision = Spy(ret=json.dumps({"gorunen": "OpenRouter ana sayfası, model listesi", "engel": "", "sinif": "yok"},
                                ensure_ascii=False))
    smtc = Spy(ret={"status": "oynuyor", "title": "OpenRouter", "app": "Opera"})
    audio = Spy(ret=True)

    def spy_check(window_title, expect_media, wait_sec=6.0, **kw):
        seen.append(expect_media)
        check("title_fn" in kw and kw.get("onceki"), f"açma yolu başlık işlevi + açmadan önceki başlıkları geçer: {kw}")
        return real_check(window_title, expect_media, wait_sec=0, vision_fn=vision, smtc_fn=smtc, audio_fn=audio,
                          grab_fn=_grab, **kw)

    with patch.object(PC, "check", spy_check):
        r = T.ac(url, nerede="yeni", baslik="OpenRouter")
    check(seen == [False], f"openrouter.ai → medya beklenmez: {seen}")
    check(len(vision.calls) == 1 and smtc.calls == [] and audio.calls == [],
          f"medya beklenmiyorsa oynatma kanıtı aranmaz, görme TEK kez: {len(vision.calls)} {smtc.calls} {audio.calls}")
    check("SAYFA DURUMU:" in r and "video oynuyor" not in r and "OpenRouter ana sayfası" in r,
          f"engelsiz sayfa: görüneni söyler, 'oynuyor' demez: {r}")


def open_target_url_kontrol():
    """`open_target` URL açtığında aynı kontrol; uygulama/klasör açmada yok."""
    from tools import local as L
    from tools import page_check as PC

    calls = []

    def fake_check(window_title, expect_media, wait_sec=6.0, **kw):
        calls.append(expect_media)
        return PC.PageState(oynuyor=True, kanit="SMTC", gorunen="", engel="", engel_sinifi="", dogrulandi=True)

    with patch.object(PC, "check", fake_check), \
            patch.object(L, "open_url", lambda url, browser="": f"Opera açıldı: {url}"), \
            patch.object(PC, "browser_titles", lambda: frozenset()), \
            patch.object(PC, "resolve_title", lambda hint="": "Video - YouTube - Opera"):
        r = L.open_target("https://www.youtube.com/watch?v=abc")
    check("\nSAYFA DURUMU: video oynuyor" in r and calls == [True], f"open_target URL → sayfa durumu: {r} {calls}")
    calls.clear()
    with patch.object(PC, "check", fake_check), patch.object(PC, "browser_titles", lambda: frozenset()), \
            patch.object(L, "open_url", lambda url, browser="": "TARAYICI AÇMA HATASI: yok"):
        r2 = L.open_target("https://www.youtube.com/watch?v=abc")
    check("SAYFA DURUMU" not in r2 and calls == [], f"açılamayan sayfaya bakılmaz: {r2}")
    with patch.object(PC, "check", fake_check):
        r3 = L.open_target("")
    check("SAYFA DURUMU" not in r3 and calls == [], "hedef yoksa kontrol yok")


def page_state_araci_kayitli():
    from core import brain_policy
    from core.brain_exec import ToolExecutorMixin
    from core.brain_tools import BUILTIN_TOOL_DEFINITIONS, EXTRA_AUTONOMOUS_DEFS, SEE_SCREEN_DEF
    from core.redline import effects
    from core.turn import provenance
    from core.understanding.capabilities import CATALOG

    defs = list(BUILTIN_TOOL_DEFINITIONS) + list(EXTRA_AUTONOMOUS_DEFS) + [SEE_SCREEN_DEF]
    names = [d["function"]["name"] for d in defs]
    check(names.count("page_state") == 1, "page_state şeması modele sunulur (tek kez)")
    d = next(d for d in defs if d["function"]["name"] == "page_state")
    check("baslik" in d["function"]["parameters"]["properties"], "isteğe bağlı başlık parametresi")

    class Ex(ToolExecutorMixin):
        pass

    x = Ex()
    provenance.begin_turn(None)
    check(x._needs_approval("page_state", {}) is False, "temiz turda onaysız (yalnız okuma)")
    provenance.note_content("web_search", "")
    check(x._needs_approval("page_state", {"baslik": "x"}) is False, "kirli turda da onaysız (yalnız okuma)")
    provenance.begin_turn(None)
    check("page_state" not in brain_policy.RISKY_AFTER_UNTRUSTED, "riskli araç değil")
    check("page_state" in brain_policy.UNTRUSTED_SOURCE_TOOLS,
          "sayfa içeriği okur → dış içerik kaynağı (sonraki yazma/zamanlama işaretlenir)")
    check(effects.of("page_state", {}) == "okuma", "etki sınıfı: okuma")
    for fam in ("video", "sekme", "tarayici", "uygulama"):
        check("page_state" in (CATALOG[fam].araclar or ()), f"{fam} ailesinde page_state")

    with patch("tools.page_check.page_state", lambda baslik="": f"SAYFA DURUMU: test {baslik}"):
        out = x._dispatch_tool("page_state", {"baslik": "Elraenn"}, "")
    check(out == "SAYFA DURUMU: test Elraenn", f"dağıtım page_check.page_state'e gider: {out!r}")


def page_state_isleyici():
    """Başlık verilmezse Lucy'nin son açtığı sekme okunur (adres → medya beklentisi)."""
    from tools import browser_tabs as T
    from tools import page_check as PC

    url = "https://www.youtube.com/watch?v=x"
    os_ = FakeOS({url: "Elraenn GTA 6 Fragman Tepki - YouTube"})
    T.reset_for_tests(os_impl=os_)
    with patch.object(PC, "check", lambda *a, **k: PC.PageState(None, "", "", "", "bilinmiyor", False)):
        T.ac(url, nerede="yeni", baslik="Elraenn GTA 6 Fragman Tepki")
    seen = []

    def fake_check(window_title, expect_media, wait_sec=6.0, **kw):
        seen.append((window_title, expect_media))
        return PC.PageState(oynuyor=True, kanit="SMTC: Opera oynuyor", gorunen="", engel="", engel_sinifi="",
                            dogrulandi=True)

    with patch.object(PC, "check", fake_check), patch.object(PC, "resolve_title", lambda hint="": hint):
        r = PC.page_state()
    check(r == "SAYFA DURUMU: video oynuyor (kanıt: SMTC: Opera oynuyor)", f"page_state render döner: {r!r}")
    check(seen and "Elraenn" in seen[0][0] and seen[0][1] is True, f"son sekme + medya beklentisi: {seen}")


def eski_ses_kanit_degil():
    """I1: izleme kipinde önceki videonun son 20 sn'lik sesi ya da Lucy'nin kendi sesi yeni (yaş kapılı, sessiz) sayfayı
    "oynuyor" yapmaz; yalnız kontrol başladıktan SONRA, Lucy konuşmuyorken gelen ses kanıttır."""
    import time
    from types import SimpleNamespace

    from tools import page_check as PC
    from tools import video

    out = json.dumps({"gorunen": "YouTube oynatıcısı", "engel": "Yaş doğrulaması kimlik istiyor",
                      "sinif": "eray_gerekir"}, ensure_ascii=False)
    saved = dict(video._state)
    try:
        with patch.object(video, "is_listening", lambda: True):
            video._state["audio_at"] = time.monotonic() - 3          # eski video 3 sn önce çalıyordu
            video._state["foreign_audio_at"] = time.monotonic() - 3
            check(video.is_playing() is True, "eski is_playing 20 sn penceresiyle hâlâ 'çalıyor' der (hatanın kökü)")
            vision = Spy(ret=out)
            st = PC.check(YT_TITLE, expect_media=True, wait_sec=0, vision_fn=vision, smtc_fn=_no_smtc, grab_fn=_grab)
            check(st.oynuyor is not True and st.engel_sinifi == "eray_gerekir" and len(vision.calls) == 1,
                  f"I1: eski ses + yeni sayfa sessiz → 'oynuyor' DEĞİL, sayfaya bakılır: {st}")
            video._state["foreign_audio_at"] = time.monotonic() + 1000   # kontrol başladıktan sonra gelen ses
            st2 = PC.check(YT_TITLE, expect_media=True, wait_sec=0, vision_fn=Spy(ret=out), smtc_fn=_no_smtc,
                           grab_fn=_grab)
            check(st2.oynuyor is True and st2.dogrulandi, f"I1: açıldıktan sonra gelen ses kanıttır: {st2}")
        # Lucy'nin kendi sesi yabancı ses zamanını tazelemez.
        video._state.update(origin="user", audio_at=0.0, foreign_audio_at=0.0)
        with patch.object(video, "_omni_paused", lambda: False), patch.object(video, "_lucy_speaking", lambda: True), \
                patch("core.activity.touch", lambda *_a, **_k: True):
            video._note_audio(SimpleNamespace(level=0.2))
        check(video._state["audio_at"] > 0 and video._state["foreign_audio_at"] == 0.0,
              f"I1: Lucy konuşurken duyulan ses sayfa kanıtı olmaz: {video._state.get('foreign_audio_at')}")
        with patch.object(video, "_omni_paused", lambda: False), patch.object(video, "_lucy_speaking", lambda: False), \
                patch("core.activity.touch", lambda *_a, **_k: True):
            video._note_audio(SimpleNamespace(level=0.2))
        check(video._state["foreign_audio_at"] > 0, "Lucy susarken gelen ses kaydedilir")
    finally:
        video._state.clear()
        video._state.update(saved)


def baslik_yarisi():
    """I2: açmadan hemen sonra pencere eski sayfayı gösterebilir. Başlık her yoklamada yeniden okunur; açma öncesi
    başlıklardan biri olarak kalırsa eski sayfaya bakılmaz → doğrulanamadı."""
    from tools import page_check as PC

    old = "YouTube - Opera"
    new = "Elraenn GTA 6 Fragman Tepki - YouTube - Opera"
    seq = iter([old, old, new])
    grabbed = []
    vision = Spy(ret=json.dumps({"gorunen": "oynatıcı", "engel": "oynatıcı durmuş", "sinif": "cozulur"}))
    with patch.object(PC, "_POLL", 0.01):
        st = PC.check("", expect_media=False, wait_sec=2.0, vision_fn=vision, smtc_fn=_no_smtc, audio_fn=_no_audio,
                      grab_fn=lambda t: grabbed.append(t) or object(), title_fn=lambda: next(seq, new), onceki=[old])
    check(grabbed == [new] and st.engel_sinifi == "cozulur", f"I2: gecikmeli değişen başlıkla yeni sayfa okunur: {grabbed} {st}")

    # Medya beklenirken SMTC yeni başlıkla eşleşir (ilk yoklamada eski başlık eşleşmezdi).
    seq2 = iter([old, new])
    smtc = {"status": "oynuyor", "title": "Elraenn GTA 6 Fragman Tepki", "app": "Opera"}
    with patch.object(PC, "_POLL", 0.01):
        st2 = PC.check("", expect_media=True, wait_sec=2.0, vision_fn=Spy(ret="{}"), smtc_fn=lambda: dict(smtc),
                       audio_fn=_no_audio, grab_fn=_grab, title_fn=lambda: next(seq2, new), onceki=[old])
    check(st2.dogrulandi and st2.oynuyor is True, f"I2: yeni başlık yüklenince SMTC eşleşir: {st2}")

    vision3 = Spy(ret="{}")
    grabbed.clear()
    with patch.object(PC, "_POLL", 0.01):
        st3 = PC.check("", expect_media=True, wait_sec=0.05, vision_fn=vision3, smtc_fn=_no_smtc,
                       audio_fn=lambda _t0: True, grab_fn=lambda t: grabbed.append(t) or object(),
                       title_fn=lambda: old, onceki=[old])
    check(st3.dogrulandi is False and st3.engel_sinifi == "bilinmiyor" and vision3.calls == [] and grabbed == [],
          f"I2: başlık hiç değişmezse eski sayfa doğrulanmaz (ses de sayılmaz), görüntü alınmaz: {st3}")
    check(PC.render(st3).startswith("SAYFA DURUMU: doğrulanamadı"), PC.render(st3))


def soguk_bos_baslik_beklenir():
    """CT1 final 8: soğuk başlatma (açmadan önce tarayıcı yok → `onceki` boş) ve ilk yoklamada pencere başlığı boş →
    "yüklendi" SAYILMAZ, beklemeye devam edilir; başlık gelince yeni sayfa okunur. Hiç gelmezse doğrulanamadı."""
    from tools import page_check as PC

    seq = iter(["", "", YT_TITLE])
    grabbed = []
    vision = Spy(ret=json.dumps({"gorunen": "video sayfası", "engel": "", "sinif": "yok"}))
    with patch.object(PC, "_POLL", 0.01):
        st = PC.check("", expect_media=False, wait_sec=2.0, vision_fn=vision, smtc_fn=_no_smtc, audio_fn=_no_audio,
                      grab_fn=lambda t: grabbed.append(t) or object(), title_fn=lambda: next(seq, YT_TITLE), onceki=())
    check(grabbed == [YT_TITLE] and st.dogrulandi, f"boş başlıkta beklenir, gelen başlık okunur: {grabbed} {st}")

    vision2 = Spy(ret="{}")
    with patch.object(PC, "_POLL", 0.01):
        st2 = PC.check("", expect_media=False, wait_sec=0.05, vision_fn=vision2, smtc_fn=_no_smtc, audio_fn=_no_audio,
                       grab_fn=_grab, title_fn=lambda: "", onceki=())
    check(not st2.dogrulandi and st2.engel_sinifi == "bilinmiyor" and vision2.calls == [],
          f"başlık hiç gelmezse boş sayfaya bakılmaz, doğrulanamadı: {st2}")
    check("«»" not in st2.gorunen and "başlığı" in st2.gorunen, f"boş başlıkta dürüst tarif: {st2.gorunen}")
    check("bilinmiyor" in PC.VISION_PROMPT and "yükleniyor" in PC.VISION_PROMPT,
          "görme istemi: boş/yüklenen sayfada 'yok' denmez")


def cozme_elleri_var():
    """I3: 'kendin çöz' diyen ailelerde masaüstü tıklaması (screen_click) ve bakış (see_screen) sunulur; onay kararı aynı."""
    from core.brain_exec import ToolExecutorMixin
    from core.turn import provenance
    from core.understanding.capabilities import CATALOG, CORE_TOOLS

    for fam in ("video", "sekme", "uygulama", "tarayici"):
        tools = set(CATALOG[fam].araclar or ()) | set(CORE_TOOLS)
        check({"screen_click", "see_screen", "page_state"} <= tools, f"I3: {fam} ailesinde çözme elleri: {sorted(tools)}")

    class Ex(ToolExecutorMixin):
        pass

    provenance.begin_turn(None)
    check(Ex()._needs_approval("screen_click", {"x": 10, "y": 10}) is False, "screen_click onay kararı değişmedi (onaysız)")


def kucukler():
    """M2/M3/M6."""
    import time

    from tools import browser_tabs as T
    from tools import page_check as PC

    # M6: "yok" + dolu engel çelişkidir → bilinmiyor; medya sayfası + "yok" → doğrulanmadı (engel yok ≠ oynuyor).
    st = PC.check("Haber - Opera", expect_media=False, wait_sec=0, smtc_fn=_no_smtc, audio_fn=_no_audio, grab_fn=_grab,
                  vision_fn=Spy(ret=json.dumps({"gorunen": "haber", "engel": "çerez penceresi", "sinif": "yok"})))
    check(st.engel_sinifi == "bilinmiyor" and not st.dogrulandi, f"M6: yok + dolu engel → bilinmiyor: {st}")
    st = PC.check(YT_TITLE, expect_media=True, wait_sec=0, smtc_fn=_no_smtc, audio_fn=_no_audio, grab_fn=_grab,
                  vision_fn=Spy(ret=json.dumps({"gorunen": "oynatıcı", "engel": "", "sinif": "yok"})))
    check(st.engel_sinifi == "" and st.dogrulandi is False and "doğrulanamadı" in PC.render(st),
          f"M6: medya sayfası + yok → doğrulanmadı: {st} {PC.render(st)}")
    # M6: gizlilik kalkanı — hassas pencerenin görüntüsü buluta gitmez.
    vision = Spy(ret="{}")
    grabbed = []
    st = PC.check("Garanti BBVA İnternet Bankacılığı - Opera", expect_media=False, wait_sec=0, smtc_fn=_no_smtc,
                  audio_fn=_no_audio, grab_fn=lambda t: grabbed.append(t) or object(), vision_fn=vision)
    check(vision.calls == [] and grabbed == [] and st.dogrulandi is False and "gizlilik" in PC.render(st),
          f"M6: gizlilik kalkanı: {st}")

    # M3: hiçbir kanıt kaynağı yoksa (SMTC yoklayıcısı başlamıyor, ses dinlenmiyor) medya beklemesi atlanır.
    from perception import screen_state
    from tools import video

    vision = Spy(ret=json.dumps({"gorunen": "oynatıcı", "engel": "", "sinif": "yok"}))
    with patch.object(screen_state, "start_smtc", lambda: False), patch.object(video, "is_listening", lambda: False):
        t = time.monotonic()
        PC.check(YT_TITLE, expect_media=True, wait_sec=5.0, vision_fn=vision, grab_fn=_grab)
        took = time.monotonic() - t
    check(took < 1.0 and len(vision.calls) == 1, f"M3: kanıt kaynağı yoksa boşa beklenmez: {took:.2f} sn")

    # M2: adres biliniyorsa medya beklentisi adresten (kanal sayfası '- YouTube' başlığıyla beklemez).
    url = "https://www.youtube.com/@elraenn"
    T.reset_for_tests(os_impl=FakeOS({url: "Elraenn - YouTube"}))
    with patch.object(PC, "check", lambda *a, **k: PC.PageState(None, "", "", "", "bilinmiyor", False)):
        T.ac(url, nerede="yeni", baslik="Elraenn - YouTube")
    seen = []
    with patch.object(PC, "check", lambda t, expect_media, **k: seen.append(expect_media) or
                      PC.PageState(None, "", "", "", "bilinmiyor", False)):
        PC.page_state("Elraenn - YouTube")
    check(seen == [False], f"M2: kanal sayfası medya beklemez: {seen}")


def main():
    oynuyorsa_dogrulandi()
    baska_sekme_smtc_sayilmaz()
    yas_dogrulama_eray_gerekir()
    cerez_cozulur()
    sinif_disi_bilinmiyor()
    gorme_yoksa_dogrulanamadi()
    sadece_okur()
    browser_tab_sonucu_durum_tasir()
    medya_olmayan_sayfa()
    open_target_url_kontrol()
    page_state_araci_kayitli()
    page_state_isleyici()
    eski_ses_kanit_degil()
    baslik_yarisi()
    soguk_bos_baslik_beklenir()
    cozme_elleri_var()
    kucukler()
    print(f"CT1 SAYFA DURUMU TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
