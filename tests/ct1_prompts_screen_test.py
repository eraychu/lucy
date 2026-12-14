"""CT1 Task 2 — istem kuralları + ekranın arka plan olması (canlı test 1 bulguları B2, B3, B5, B8).

Kayıt kanıtı (2026-11-20): 20:16:57 "Öpüyorum seni" → "… Uzatma artık." (persona/istemdeki "uzatmazsın" ve "birkaç
tur" kalıbı modelin ağzına tersleme sokuyordu); Claude penceresi 20:03:06, 20:08:37, 20:12:04, 20:20:04 ve açılış
selamlarında "hâlâ Claude'un penceresindesin" (kalıcı pencere her turda yeni gibi); 20:07:57 Lucy işi yapmak yerine
planını anlattı; tek fiyat araştırması 18 `web_search`; yaş doğrulama kapısında "Açtım" dendi.
Ağ yok; yalnız istem metinleri ve Ekran Durumu otoritesi.
"""
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="ct1_prompts_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def uzatma_kalibi_yok():
    """B2: "Öpüyorum seni" → "Uzatma artık" kalıbı; kırgınlık durumdan doğar, sayı ve hazır cümle yok (ADR-044)."""
    from core import brain_prompts as P

    persona_yaml = (ROOT / "config" / "persona.yaml").read_text(encoding="utf-8")
    for name, text in (("BASE_SYSTEM_PROMPT", P.BASE_SYSTEM_PROMPT), ("TOOL_SYSTEM_ADDON", P.TOOL_SYSTEM_ADDON),
                       ("config/persona.yaml", persona_yaml)):
        for bad in ("uzatmazsın", "Uzatma", "birkaç tur"):
            check(bad not in text, f"{name}: kalıp/sayı ifadesi kalmamalı: {bad!r}")
    check("gönlünü alırsa" in P.BASE_SYSTEM_PROMPT, "kırgınlık gönül alınınca yumuşar (durumdan doğan tepki)")
    check("hemen ardından hafifçe tersleyebilirsin" not in P.BASE_SYSTEM_PROMPT
          and "otomatik bir tersleme gelmez" in P.BASE_SYSTEM_PROMPT, "M4: tatlı → tersle kalıbı o anki hale bağlı")


def once_yap_kurali():
    """B5: Eray açık bir iş istediyse Lucy önce yapar; planı uzun anlatmaz; gerçekten eksik bilgi varsa tek kısa soru."""
    from core.brain_prompts import TOOL_SYSTEM_ADDON as A

    low = A.casefold()
    check("önce yap" in low, "TOOL_SYSTEM_ADDON 'önce yap' ilkesini taşır")
    check("kısa soru" in low, "gerçekten eksik bilgi varsa tek kısa soru")
    once = A.split("ÖNCE YAP:")[1].split("ARAŞTIRMA:")[0]
    check("EYLEM GÜVENLİĞİ" in once, "M5: yıkıcı işlerde hedef doğrulama yine geçerli")


def arastirma_plani():
    """B8: birkaç iyi sorgu → en iyi kaynakları oku; aynı konuyu tekrar tekrar arama; YENİ BİLGİ YOK → bırak. Sayı yok."""
    from core.brain_prompts import TOOL_SYSTEM_ADDON as A

    low = A.casefold()
    check("ARAŞTIRMA" in A and "kaynakları aç ve oku" in low, "araştırma ilkesi: kaynakları oku")
    check("tekrar tekrar arama" in low, "aynı konuyu farklı kelimelerle tekrar tekrar arama")
    check("YENİ BİLGİ YOK" in A, "arama sonucu 'YENİ BİLGİ YOK:' derse aramayı bırak (Task 9 öneki)")
    near = re.compile(r"\d[^\n]{0,40}arama|arama[^\n]{0,40}\d")
    check(not near.search(low), f"arama ilkesinde sayı yok (ADR-044): {near.search(low)}")


def engel_kurali():
    """B3 (Eray'ın kararı): `cozulur` engelini Lucy kendisi çözer; `eray_gerekir` engelinde durur, geçmeye çalışmaz."""
    from core.brain_prompts import TOOL_SYSTEM_ADDON as A

    low = A.casefold()
    check("`cozulur`" in A and "`eray_gerekir`" in A, "iki engel sınıfı adıyla")
    check("SAYFA DURUMU" in A, "araç sonucundaki SAYFA DURUMU satırına atıf (Task 7 sözleşmesi)")
    check("geçmeye çalışma" in low, "eray_gerekir engelini geçmeye çalışmaz")
    for w in ("çerez", "captcha", "parola", "ödeme", "kimlik", "yeniden doğrula", "alternatif"):
        check(w in low, f"engel kuralı içeriği: {w}")
    check("açtım" in low and "oynuyor" in low, "engel çözülmeden 'açtım/oynuyor' demez")
    check("CAPTCHA/2FA'da kullanıcıdan yardım iste" not in A, "eski CAPTCHA cümlesi engel kuralıyla birleşti")


def ekran_arka_plan():
    """B2: ekran arka plandır; Eray sormadıkça ya da yeni bir şey olmadıkça pencereleri lafa sokma."""
    from core import brain_context as C

    note = C.SCREEN_BACKGROUND_NOTE
    low = note.casefold()
    check("arka plan" in low and "lafa sokma" in low and "sormadıkça" in low and "yeni" in low,
          f"ilke cümlesi: {note}")
    # behaviour, not source text (review 2026-12-08): build the turn's dynamic context with a screen line and read what the
    # model would get - the principle sits beside the screen line, and the line survives a context that is far too big.
    from types import SimpleNamespace
    from unittest.mock import patch

    from core.brain_context import ContextMixin

    class Ctx(ContextMixin):
        available_tools: list = []
        mcp_tool_names: set = set()
        tool_definitions: list = []
        scheduler = SimpleNamespace(list_jobs=lambda limit=6: [])

    ekran = "Ekranda: Opera - YouTube; Visual Studio Code - brain_exec.py"
    for mem in ("", "eski bir anı. " * 20000):
        with patch("perception.screen_state.prompt_line", return_value=ekran):
            _parts, dyn = Ctx()._build_context("selam", needs_tools=False, manage_only=False, memory_context=mem,
                                               voice_mode=False, interrupted_context=None, routed_query="")
        joined = " ".join(str(d) for d in dyn)
        from core.turn import lean_context
        if lean_context.use(False, False):   # lean (intentional): the principle is said ONCE in the static prompt, the screen line stays per turn
            check(ekran in joined, f"lean: ekran satırı dinamik bağlamda kalır (bellek {len(mem)}): {joined[:200]}")
            check(note in " ".join(str(p) for p in _parts), "lean: ilke cümlesi statik istemde (bir kez)")
        else:
            check(f"{ekran} {note}" in joined, f"ilke ekran satırının yanında dinamik bağlama girer (bellek {len(mem)}): "
                  f"{joined[:200]}")


def fg_since_korunur():
    """B2: ön plan penceresinin ne zamandır önde olduğu bilinir; kalıcı pencere 'yeni değil' diye işaretlenir."""
    from perception import screen_state as S

    S.reset_for_tests()
    S.update(now=1000.0, fg="Claude")
    check(S.snapshot().fg_since == 1000.0, "ilk gözlemde fg_since = now")
    S.update(now=2500.0, fg="Claude")
    check(S.snapshot().fg_since == 1000.0, "aynı başlık sürdükçe fg_since korunur")
    line = S.prompt_line(now=2500.0)
    check("25 dk'dır önde" in line and "yeni değil" in line, f"uzun süredir önde: {line}")
    S.update(now=2600.0, fg="YouTube - Opera")
    check(S.snapshot().fg_since == 2600.0, "başlık değişince fg_since = now")
    line = S.prompt_line(now=2600.0)
    check("az önce öne geldi" in line and "yeni değil" not in line, f"yeni öne gelen: {line}")


CLAUDE = "Claude"
VIDEO = "(3) Elraenn GTA VI BÖLÜM 2 - YouTube - Opera GX"


def geri_donus_yeni_degil():
    """I1: Claude ana monitörde bir saattir açık; Eray sol monitördeki videoya tıklayıp geri döner → 'az önce' DEĞİL."""
    from perception import screen_state as S

    S.reset_for_tests()
    S.update(now=1000.0, fg="Masaüstü", monitors=[("ana monitör", "Masaüstü")])
    mons = [("ana monitör", CLAUDE), ("diğer monitör", VIDEO)]
    S.update(now=1100.0, fg=CLAUDE, monitors=mons)
    check("az önce öne geldi" in S.prompt_line(now=1100.0), "gerçekten yeni gelen Claude penceresi")
    S.update(now=4700.0, fg=VIDEO, monitors=mons)
    S.update(now=4710.0, fg=CLAUDE, monitors=mons)
    line = S.prompt_line(now=4710.0)
    check("az önce" not in line and "yeni değil" in line and "1 sa 0 dk'dır önde" in line and "en az" not in line,
          f"görünür kalan pencereye dönüş yeni değil; saat biçimi: {line}")


def kipirdayan_baslik_sifirlamaz():
    """I1: dönen simge, "(3)" sayacı, "●" işareti ve rakam değişimi başlığı 'yeni' yapmaz; gerçekten yeni pencere yapar."""
    from perception import screen_state as S

    S.reset_for_tests()
    S.update(now=1000.0, fg="Masaüstü", monitors=[("ana monitör", "Masaüstü")])
    S.update(now=1010.0, fg="⠋ claude-code build 12", monitors=[("ana monitör", "⠋ claude-code build 12")])
    S.update(now=1200.0, fg="(3) ● ⠙ claude-code build 13", monitors=[("ana monitör", "(3) ● ⠙ claude-code build 13")])
    line = S.prompt_line(now=1200.0)
    check(S.snapshot().fg_since == 1010.0 and "3 dk'dır önde" in line and "yeni değil" in line,
          f"kıpırdayan başlık sıfırlamaz: {S.snapshot().fg_since} {line}")
    S.update(now=1300.0, fg="Hesap Makinesi", monitors=[("ana monitör", "Hesap Makinesi")])
    check("az önce öne geldi" in S.prompt_line(now=1300.0), "gerçekten yeni pencere 'az önce öne geldi'")
    S.update(now=1301.0, fg="claude-code build 14", monitors=[("ana monitör", "claude-code build 14")])
    check("az önce öne geldi" in S.prompt_line(now=1301.0), "hiçbir yerde görünmeyen anahtar sözlükten düşer")


def acilista_sure_uydurulmaz():
    """M1/M3: ilk gözlemden beri açık pencerenin öncesi bilinmez → 'en az N dk'; az süre geçtiyse 'zaten açıktı'."""
    from perception import screen_state as S

    S.reset_for_tests()
    S.update(now=1000.0, fg=CLAUDE, monitors=[("ana monitör", CLAUDE)])
    line = S.prompt_line(now=1030.0)
    check(S.snapshot().fg_at_start and "sen açıldığında zaten açıktı" in line and "yeni değil" in line
          and "az önce" not in line, f"açılışta 'az önce' denmez: {line}")
    S.update(now=2500.0, fg=CLAUDE, monitors=[("ana monitör", CLAUDE)])
    line = S.prompt_line(now=2500.0)
    check("en az 25 dk'dır önde" in line, f"süre uydurulmaz, alt sınır: {line}")
    S.update(now=6400.0, fg=CLAUDE, monitors=[("ana monitör", CLAUDE)])
    check("en az 1 sa 30 dk'dır önde" in S.prompt_line(now=6400.0), "saat biçimi")


def bos_baslik_yasi_korur():
    """CT1 final 7: ön plan başlık anahtarı boş ya da yalnız rakam/işaret ("", "12", "●") → önceki `fg_since` korunur
    (gerileme: anahtar boşken her tik "az önce öne geldi" yazıyordu); soğuk başlangıçta yaş uydurulmaz."""
    from perception import screen_state as S

    S.reset_for_tests()
    S.update(now=1000.0, fg="Masaüstü", monitors=[("ana monitör", "Masaüstü")])
    S.update(now=1010.0, fg=CLAUDE, monitors=[("ana monitör", CLAUDE)])
    for t, fg in ((2500.0, ""), (2510.0, "12"), (2520.0, "● 3")):
        S.update(now=t, fg=fg, monitors=[("ana monitör", fg)])
        line = S.prompt_line(now=t)
        check(S.snapshot().fg_since == 1010.0 and "az önce öne geldi" not in line,
              f"boş/rakam başlık ({fg!r}) yaşı sıfırlamaz: {S.snapshot().fg_since} {line}")
    S.update(now=2530.0, fg=CLAUDE, monitors=[("ana monitör", CLAUDE)])
    check(S.snapshot().fg_since == 1010.0, f"boş başlık kıpırtısından dönen pencere yeni değil: {S.snapshot().fg_since}")

    S.reset_for_tests()
    S.update(now=1000.0, fg="", monitors=[])
    line = S.prompt_line(now=1000.0)
    check("az önce öne geldi" not in line and "zaten açıktı" not in line and "bilinmiyor" in line,
          f"soğuk başlangıçta boş başlık: yaş uydurulmaz: {line}")


def rakip_yz_notr():
    """Bulgu 9: başka YZ penceresi kimlik için söylenir ama nötr ve kısa: sen değilsin, olağan araç, rakip değil."""
    from perception import screen_state as S

    S.reset_for_tests()
    S.update(now=1000.0, fg=CLAUDE, monitors=[("ana monitör", CLAUDE)], ai_windows=(CLAUDE,))
    line = S.prompt_line(now=1001.0)
    check("sen değilsin" in line and "olağan bir araç" in line and "rakibin değil" in line,
          f"nötr kimlik cümlesi: {line}")
    check("senin kendi pencerelerin" not in line, "uzun açıklama kalktı")


def sohbet_akisi_notu():
    """Chat eval 2026-12-14: once the session has an exchange, the turn's dynamic block ENDS with the conversation-flow
    fact (a worry she already voiced is not added to an unrelated reply); a first turn has no conversation to point at."""
    from types import SimpleNamespace

    from core import brain_context as C
    from memory import database as DB

    class Ctx(C.ContextMixin):
        available_tools: list = []
        mcp_tool_names: set = set()
        tool_definitions: list = []
        scheduler = SimpleNamespace(list_jobs=lambda limit=6: [])

    DB.initialize()
    ctx = Ctx()
    ctx._session_min_id = DB.get_latest_message_id()
    kw = dict(needs_tools=False, manage_only=False, memory_context="", voice_mode=True, interrupted_context=None,
              routed_query="")
    _p, dyn = ctx._build_context("selam", **kw)
    check(C.CONVERSATION_FLOW_NOTE not in dyn, "ilk turda sohbet akışı notu yok")
    # O3 (chat eval 2026-12-14): a new session's opener dragged the last conversation's worry; its own fact, last
    check(dyn and dyn[-1] == C.OPENING_FLOW_NOTE, f"ilk turda açılış notu en sonda: {str(dyn[-1])[:80]}")
    DB.save_message("user", "yarın dişçim var")
    DB.save_message("assistant", "Erken yat o zaman.")
    _p, dyn = ctx._build_context("Mert bugün trolledi", **kw)
    check(dyn and dyn[-1] == C.CONVERSATION_FLOW_NOTE, f"süren sohbette not en sonda: {str(dyn[-1])[:80]}")
    check(C.OPENING_FLOW_NOTE not in dyn, "süren sohbette açılış notu yok")
    check("duydu" in C.CONVERSATION_FLOW_NOTE and "konuyu onun açması" in C.CONVERSATION_FLOW_NOTE, "not bir olgu")


def main():
    uzatma_kalibi_yok()
    once_yap_kurali()
    arastirma_plani()
    engel_kurali()
    ekran_arka_plan()
    sohbet_akisi_notu()
    fg_since_korunur()
    geri_donus_yeni_degil()
    kipirdayan_baslik_sifirlamaz()
    acilista_sure_uydurulmaz()
    bos_baslik_yasi_korur()
    rakip_yz_notr()
    print(f"CT1 ISTEM + EKRAN TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
