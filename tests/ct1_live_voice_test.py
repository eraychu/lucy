"""CT1 Task 1 — tek Lucy sesi (B1, canlı test 1 bulguları 1/5/10).

Kayıtta olay tepkileri ve durum cevapları ikinci, bağlamsız bir sesle konuşuyordu: "içim kıpır kıpır… bir sızı",
"Başlıyorum… (İçimde bir heyecan var, ama yine de çekingen bir sesle)", "Claude'a göz atmak… ne hakkında konuşalım",
"LUCY (CANLI) > … arka planda `get_active_context` üzerinde çalışıyorum". Model:
- `core/live_voice` olay tepkisi ve durum cevabı AYNI kimlik (persona `live_system`) + duygu + kısa ortak bağlamla
  (son konuşma, süren iş, ekran, Lucy'nin etkinliği) konuşur; "…olarak konuşan asistansın" ayrı istemi yok.
- Söylenen söz biçim temizliğinden geçer: sahne yönergesi, ters tırnaklı parça, kayıtlı araç adı söylenmez; Fish TTS
  etiketleri (`[laugh]`) korunur.
- Bayat söz (üretim sürerken tur/epoch değişti) çalınmaz.
- Dolgu sözü yok ("göz atmaya başladın" bekleme tepkisi, onay sonrası "başlıyorum").
- `live` zincirinde 8B yedek yok; durum metni araç adı değil insan dili.
Ağ yok: LLM istemcisi sahte; DB / iş defteri / ekran durumu geçici.
"""
import json
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="ct1_live_voice_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ["JARVIS_ACTIVITY_FILE"] = str(TMP / "activity.json")
os.environ.setdefault("JARVIS_RAPPORT_FILE", str(TMP / "rapport.json"))
os.environ.setdefault("JARVIS_LUCY_STATE_FILE", str(TMP / "lucy_state.json"))

import config.settings  # noqa: E402,F401 — .env'i override=True ile yükler; anahtarlar SONRA temizlenir

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)

PASS = 0
ERAY_SORU = "Kuzu, şu anki ekran kartı fiyatlarını bir araştırır mısın?"


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _src(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _body(path: str, name: str) -> str:
    src = _src(path)
    m = re.search(rf"\n([ \t]*)def {re.escape(name)}\(", src)
    assert m, f"{path}: {name} yok"
    indent = m.group(1)
    rest = src[m.end():]
    end = re.search(rf"\n{indent}(?:def |class |@|[A-Za-z_])", rest)
    return rest[: end.start()] if end else rest


class _FakeLLM:
    """Sahte `_ds`: gönderilen `messages`'ı kaydeder, sıradaki cümleyi döndürür; `on_call` üretim anına kanca."""

    def __init__(self, lines, on_call=None):
        self.lines = list(lines)
        self.calls = []
        self.on_call = on_call

    def _create(self, **kw):
        self.calls.append(kw)
        if self.on_call is not None:
            self.on_call()
        text = self.lines.pop(0) if self.lines else ""
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text), finish_reason="stop")])

    @property
    def chat(self):
        return SimpleNamespace(completions=SimpleNamespace(create=self._create))


def _lv():
    from core import live_voice as LV

    return LV


def _calm():
    return patch.object(_lv(), "_mood_now", lambda: ("neutral", "[RUH HALİ] sakin"))


def _fresh_state():
    """Geçici sohbet geçmişi + boş iş defteri + boş ekran durumu."""
    from core.mind import commitments as C
    from memory import database as DB
    from perception import screen_state as S

    DB.DB_PATH = TMP / f"db_{time.monotonic_ns()}.db"
    DB.initialize()
    C.reset_for_tests(str(TMP / f"c_{time.monotonic_ns()}.json"))
    S.reset_for_tests()
    return C, DB, S


# ---------------------------------------------------------------- tepki bağlam taşır
def tepki_baglam_tasir():
    C, DB, S = _fresh_state()
    DB.save_message("user", ERAY_SORU)
    C.begin("ekran kartı fiyatları", task_id="ct1-t1")
    S.update(now=time.time(), fg="Claude")
    LV = _lv()
    blk = LV.context_block()
    check(ERAY_SORU in blk and "ekran kartı fiyatları" in blk and "Claude" in blk,
          f"context_block son konuşma + süren iş + ekranı taşır: {blk}")
    fake = _FakeLLM(["Tamam, bakıyorum fiyatlara."])
    with patch.object(LV, "_ds", fake), _calm():
        LV.generate_live_reaction("Eray onay verdi; ekran kartı fiyatlarını araştırmaya başlıyorsun.")
    sys_txt = "\n".join(m["content"] for m in fake.calls[0]["messages"] if m["role"] == "system")
    check(ERAY_SORU in sys_txt, f"tepki son konuşmayı bilir: {sys_txt}")
    check("ekran kartı fiyatları" in sys_txt, f"tepki süren işi bilir: {sys_txt}")
    check("Claude" in sys_txt, f"tepki ekranı bilir: {sys_txt}")
    from core.brain_context import SCREEN_BACKGROUND_NOTE
    check(LV._screen_part().endswith(SCREEN_BACKGROUND_NOTE) and SCREEN_BACKGROUND_NOTE in sys_txt,
          f"ekran satırı beyinle aynı 'ekran arka plandır' ilkesiyle (tek kaynak): {LV._screen_part()!r}")
    check(LV._voice_identity() in sys_txt and "[RUH HALİ] sakin" in sys_txt,
          "tepki aynı kimlik (persona kimliği (tek ses kaynağı)) + duygu bloğuyla konuşur")

    # Parça okunamazsa sessizce atlanır: geçmiş tablosu yok → kalan bağlam yine gelir.
    import memory.database as DBm
    DBm.DB_PATH = TMP / "yok" / "olmayan.db"
    blk2 = LV.context_block()
    check("ekran kartı fiyatları" in blk2 and ERAY_SORU not in blk2,
          f"okunamayan parça atlanır, kalanlar gelir: {blk2}")
    _fresh_state()
    from core import wardrobe as _wd
    with patch.object(_wd, "fact_line", lambda *_a, **_k: ""):   # her own wardrobe is a known fact since the wardrobe slice
        # (`_self_part` is her standing self-knowledge — e.g. how his voice reaches her — so it is never empty; the
        # conversation, work, screen, activity, promises and her own lines are what is "known" here.)
        check(all(not f() for f in (LV._history_part, LV._said_part, LV._work_part, LV._screen_part, LV._activity_part,
                                    LV._bond_part)), "bilinen hiçbir şey yokken konuşma/iş/ekran/söz parçaları boş")
    long = "çok uzun bir söz " * 40
    DB2 = _fresh_state()[1]
    DB2.save_message("assistant", "[ifade: mutlu] " + long)
    blk3 = LV.context_block()
    check("[ifade" not in blk3, f"geçmişteki etiketler temizlenir: {blk3[:120]}")
    line = next(x for x in blk3.splitlines() if "çok uzun" in x)
    check(len(line.split(": ", 1)[1]) <= 200, f"geçmiş mesajı kısa tutulur: {len(line)}")
    # chat eval 2026-12-14: a clarifying question asked mid-chat must see what he said a few exchanges ago (it said
    # "bende kayıt yok" while "kuzenim Deniz 12 yaşında" sat 8 messages up)
    DB3 = _fresh_state()[1]
    DB3.save_message("user", "bu arada kuzenim Deniz geliyo, 12 yaşında")
    for i in range(4):
        DB3.save_message("assistant", f"cevap {i}")
        DB3.save_message("user", f"başka bir laf {i}")
    check("Deniz geliyo, 12 yaşında" in LV._history_part(), "canlı söz sekiz mesaj önceki sözü de görür")


# ---------------------------------------------------------------- biçim temizliği
def sahne_yonergesi_temizlenir():
    LV = _lv()
    _fresh_state()
    fake = _FakeLLM(["Başlıyorum… (İçimde bir heyecan var, ama yine de çekingen bir sesle)",
                     "[laugh] Yersin tabii.", "Dosya (2).txt hazır", "*derin bir nefes alır* Peki, bakalım."])
    with patch.object(LV, "_ds", fake), _calm():
        a = LV.generate_live_reaction("Eray onay verdi.")
        b = LV.generate_live_reaction("Eray şaka yaptı.")
        c = LV.generate_live_reaction("Dosya hazırlandı.")
        d = LV.generate_live_reaction("Eray bir şey istedi.")
    check(a == "Başlıyorum…", f"parantez içi sahne yönergesi silinir: {a!r}")
    check(b == "[laugh] Yersin tabii.", f"Fish TTS etiketi korunur: {b!r}")
    check(c == "Dosya (2).txt hazır", f"rakamlı parantez (dosya adı) korunur: {c!r}")
    check(d == "Peki, bakalım.", f"yıldızlı sahne yönergesi silinir: {d!r}")
    check(LV.clean_spoken("Tamam, (gülerek ve kaşını kaldırarak) olur.") == "Tamam, olur.",
          "cümle ortasındaki yönerge silinir, boşluk toparlanır")
    check(LV.clean_spoken("[sigh] Of... [brief_sigh] neyse.") == "[sigh] Of... [brief_sigh] neyse.",
          "köşeli tek sözcüklük etiketler aynen kalır")
    # Kayıttaki soru-yönerge silinir; kısa açıklama, vurgu ve surat ifadesi kalır (M-4 daraltma).
    check(LV.clean_spoken("Claude'a göz atmak… (Şimdi ne hakkında konuşmak istersin?)") == "Claude'a göz atmak…",
          "kayıttaki parantezli soru-yönerge silinir")
    for keep in ("Opera'yı (Opera GX) kapatayım mı?", "Sonra bakarız (yani cuma günü).", "Bu *çok tatlı* ama.",
                 "Hmm :( çok kötü :)", "Hmm :( bugün gerçekten çok kötü geçti :)"):
        check(LV.clean_spoken(keep) == keep, f"kısa açıklama / vurgu / surat ifadesi kalır: {LV.clean_spoken(keep)!r}")


def arac_adi_sizmaz():
    LV = _lv()
    _fresh_state()
    fake = _FakeLLM(["Şu an arka planda `get_active_context` üzerinde çalışıyorum"])
    with patch.object(LV, "_ds", fake), _calm():
        out = LV.generate_live_reaction("Eray iş sürerken seslendi.")
    check("get_active_context" not in out and "`" not in out and out, f"araç adı söylenmez: {out!r}")
    # Temizleyici SON güvencedir (asıl kural istemde, aşağıda testli): araç adı söze girmez, sözün geri kalanı yutulmaz;
    # yerine giren ad öbeğinin harfi harfine metni kilitlenmez.
    check(out.startswith("Şu an arka planda ") and out.endswith(" üzerinde çalışıyorum") and "_" not in out,
          f"araç adı insan diline döner, sözün geri kalanı yutulmaz: {out!r}")
    kim = LV._voice_identity()
    check("fonksiyon adı" in kim and "sahne yönergesi" in kim and "iç ses" in kim,
          f"istem kuralı: araç/fonksiyon adı, sahne yönergesi, parantezli iç ses söylenmez: {kim[-200:]!r}")
    out2 = LV.clean_spoken("Şimdi see_screen ile ekrana bakıyorum, sonra web_search'ü deneyeceğim.")
    check(out2 == "Şimdi ekran bakışı ile ekrana bakıyorum, sonra internet araması deneyeceğim.",
          f"ters tırnaksız araç adı da okunur ada döner, yan cümleler korunur: {out2!r}")
    out3 = LV.clean_spoken("Şu an `see_screen`.")
    check(out3 == "Şu an ekrana bakıyorum.", f"süren işte yan cümlenin son öğesi olan ad etkinliğe döner: {out3!r}")
    out4 = LV.clean_spoken("Az önce web_search ile baktım ama bir şey çıkmadı.")
    check(out4 == "Az önce internet araması ile baktım ama bir şey çıkmadı.",
          f"ongoing yolunda da yan cümle sonrası bilgi korunur: {out4!r}")
    # N-1: sesli özet (bitmiş/takılmış iş) — ad zamansız ad öbeği olur; "şu an yapıyorum" yalanı ve bilgi kaybı yok.
    ozet = {
        "Fiyat araştırması takıldı, web_search zaman aşımına uğradı.":
            "Fiyat araştırması takıldı, internet araması zaman aşımına uğradı.",
        "Kusura bakma, read_file dosyayı bulamadı.": "Kusura bakma, dosya okuma dosyayı bulamadı.",
        "Az önce web_search ile baktım ama bir şey çıkmadı.": "Az önce internet araması ile baktım ama bir şey çıkmadı.",
        "Fiyatlar geldi, `web_search` ile buldum kuzu. En ucuzu RTX 5070.":
            "Fiyatlar geldi, internet araması ile buldum kuzu. En ucuzu RTX 5070.",
        "Kullandığım araç `see_screen`.": "Kullandığım araç ekran bakışı.",
    }
    for src, want in ozet.items():
        got = LV.clean_spoken(src, ongoing=False)
        check(got == want, f"özet yolunda ad öbeği, cümle aynen: {src!r} → {got!r}")
    for o in (out, out2, out3, out4, *ozet.values()):
        check("  " not in o and not re.search(r"\s[,.;:!?…]", o) and not re.search(r"\b(\w+) \1\b", o),
              f"temizlenen sözde boşluk deliği / yinelenen sözcük yok: {o!r}")
    check(LV._first_sentence("Dr. Ahmet geldi. Sonra gitti.") == "Dr. Ahmet geldi.",
          "kısaltma noktası cümle sonu sayılmaz")


# ---------------------------------------------------------------- durum cevabı tek ses
def durum_cevabi_tek_ses():
    LV = _lv()
    _fresh_state()
    fake = _FakeLLM(["Şu an see_screen ile ekrana bakıyorum bebiş, birazdan söylerim."])
    with patch.object(LV, "_ds", fake), _calm():
        out = LV.status_reply("Ne üzerinde çalışıyorsun bebiş?", "see_screen uygulanıyor")
    msgs = fake.calls[0]["messages"]
    sys_txt = "\n".join(m["content"] for m in msgs if m["role"] == "system")
    every = " ".join(m["content"] for m in msgs)
    check("asistansın" not in sys_txt and "asistan olarak" not in sys_txt,
          f"durum cevabı 'asistan' kimliğiyle konuşmaz: {sys_txt[:200]}")
    check(LV._voice_identity() and LV._voice_identity() in sys_txt,
          "durum cevabı persona kimliği (tek ses kaynağı) kimliğiyle konuşur")
    check("see_screen" not in every, f"model araç adını görmez (insan dili durum): {every}")
    check("ekrana bakıyorum" in every and "Ne üzerinde çalışıyorsun bebiş?" in every,
          "model Eray'ın sorusunu ve işin insan dilindeki halini görür")
    check("see_screen" not in out and "ekrana bakıyorum" in out, f"sonuçta araç adı yok: {out!r}")

    # review A13 (2026-12-08): no word list drops her line; the truth is in the prompt (the job's answer is not ready).
    fake_done = _FakeLLM(["Tamamdır, hallettim bile."])
    with patch.object(LV, "_ds", fake_done), _calm():
        done = LV.status_reply("Bitti mi?", "see_screen uygulanıyor")
    every_done = " ".join(m["content"] for m in fake_done.calls[0]["messages"] if isinstance(m["content"], str))
    check(not hasattr(LV, "claims_done") and done == "Tamamdır, hallettim bile.",
          f"kelime listesi sözü ayıklamaz (söz modelin): {done!r}")
    check("ekrana bakıyorum" in every_done, f"işin gerçek durumu istemde: {every_done[-300:]}")
    # her own choice to say nothing is kept: no fallback is spoken over a [SESSIZ] (the silence case)
    with patch.object(LV, "_ds", _FakeLLM(["[SESSIZ]"])), _calm():
        quiet = LV.status_reply("Bitti mi?", "see_screen uygulanıyor")
    check(quiet == "", f"[SESSIZ] sessizlik olarak kalır, yedek söz konmaz: {quiet!r}")
    with patch.object(LV, "_ds", _FakeLLM([""])), _calm():
        empty = LV.status_reply("Ne yapıyorsun?", "get_active_context uygulanıyor")
    check(empty == "Şu an açık pencereye bakıyorum.", f"model susarsa bilgi taşıyan tek yedek söz: {empty!r}")
    # Gerçek yol: beyin durum metnine `activity_label.label(t_name)` yazar → yedek düzgün cümle (M-2).
    from core.turn import activity_label as AL

    with patch.object(LV, "_ds", _FakeLLM([""])), _calm():
        real = LV.status_reply("Ne yapıyorsun?", AL.label("see_screen"))
    check(real == "Şu an ekrana bakıyorum.", f"insan dilindeki durum düzgün cümleyle söylenir: {real!r}")
    prog = ("Önce fiyat sitelerini açıyorum. Sonra karşılaştırıp tabloya dökeceğim, en son da sana kısa bir özet "
            "geçeceğim.")
    fake_prog = _FakeLLM(["Bakıyorum, birazdan söylerim."])
    with patch.object(LV, "_ds", fake_prog), _calm():
        spoke = LV.status_reply("Ne yapıyorsun?", prog)
    seen = " ".join(m["content"] for m in fake_prog.calls[0]["messages"] if isinstance(m["content"], str))
    check("fiyat sitelerini açıyorum" not in seen and spoke == "Bakıyorum, birazdan söylerim.",
          f"beynin serbest ara metni (yarım bulgu taşıyabilir) istemde durum olarak yer almaz: {seen[-300:]}")
    with patch.object(LV, "_ds", _FakeLLM([""])), _calm():
        first = LV.status_reply("Ne yapıyorsun?", prog)
    check(first == "", f"serbest ara metin yedek söz de olmaz (gerçek durum değil): {first!r}")
    with patch.object(LV, "_ds", _FakeLLM([""])), _calm():
        think = LV.status_reply("Ne yapıyorsun?", "Düşünüyorum")
    check(think == "", f"hiçbir araç çalışmıyorsa yedek söz de yok (yanlış 'şu an' demez): {think!r}")

    qs = _body("core/brain.py", "quick_status_reply")
    check("status_reply" in qs and "asistan" not in qs, "beyin durum cevabını live_voice'a devreder (tek ses)")
    brain = _src("core/brain.py")
    check('f"{t_name} uygulanıyor"' not in brain and "activity_label.label(t_name)" in brain,
          "beyin durum metnine ham araç adı yazmaz")


# ---------------------------------------------------------------- bayat tepki
def bayat_tepki_calinmaz():
    LV = _lv()
    _fresh_state()
    ep = [0]
    spoken = []
    speaker = SimpleNamespace(get_epoch=lambda: ep[0],
                              speak=lambda text, block=False, interrupt=True, **k: spoken.append(text))

    def eray_konustu():
        ep[0] += 1

    with patch.object(LV, "_ds", _FakeLLM(["Hmm, bakıyorum."], on_call=eray_konustu)), _calm():
        LV.speak_live_event(speaker, "Eray onay verdi.", block=True)
    check(spoken == [], f"üretim sürerken epoch değişti: bayat söz çalınmaz: {spoken}")
    with patch.object(LV, "_ds", _FakeLLM(["Hmm, bakıyorum."])), _calm():
        LV.speak_live_event(speaker, "Eray onay verdi.", block=True)
    check(spoken == ["Hmm, bakıyorum."], f"epoch aynıysa söz söylenir: {spoken}")
    done = threading.Event()
    speaker2 = SimpleNamespace(get_epoch=lambda: ep[0],
                               speak=lambda text, block=False, interrupt=True, **k: (spoken.append(text), done.set()))
    workers, started = [], threading.Event()

    def eray_konustu_bg():
        workers.append(threading.current_thread())   # üretimi yapan iş parçacığı (bekleme uyku değil, join)
        started.set()
        eray_konustu()

    with patch.object(LV, "_ds", _FakeLLM(["Geldim."], on_call=eray_konustu_bg)), _calm():
        LV.speak_live_event(speaker2, "Uyandın.")
        check(started.wait(timeout=5.0), "arka plan üretimi başladı")
        workers[0].join(timeout=5.0)
    check(workers[0] is not threading.main_thread() and not workers[0].is_alive(), "arka plan iş parçacığı bitti")
    check(not done.is_set(), "arka plan iş parçacığında da bayat söz çalınmaz")


# ---------------------------------------------------------------- dolgu, zincir, etiket
def dolgu_sozu_yok():
    dl = _src("mind/dialog_loop.py")
    check("Ekrana veya dosyaya göz atmaya başladın" not in dl, "ekrana bakarken dolgu bekleme sözü yok")
    check("İşi ŞİMDİ başlatıyorsun" not in dl, "onay sonrası 'başlıyorum' dolgu sözü yok")
    body = _body("mind/dialog_loop.py", "on_tool_start")
    check("speak(" not in body and "speak_live_event(" not in body, f"araç başlarken hiçbir söz yok: {body}")


# ---------------------------------------------------------------- sesli özet tek ses
def ozet_tek_ses():
    """I-1: `brain.summarize_for_speech` (ana cevap ve arka plan sonuçları) da aynı kimlik + bağlamla konuşur."""
    from core import brain as B

    LV = _lv()
    C, DB, S = _fresh_state()
    DB.save_message("user", ERAY_SORU)
    fake = _FakeLLM(["(Heyecanla ellerini birbirine sürterek bakar) Fiyatlar geldi, `web_search` ile buldum "
                     "kuzu. En ucuzu RTX 5070."])
    jarvis = SimpleNamespace(_status_client=fake)
    with _calm():
        out = B.Jarvis.summarize_for_speech(jarvis, "RTX 5070: 21.999 TL; RX 9070: 24.500 TL",
                                            instruction="Arka plan araştırması bitti; sonucu Eray'a sesli söyle.")
    sys_txt = "\n".join(m["content"] for m in fake.calls[0]["messages"] if m["role"] == "system")
    check(LV._voice_identity() in sys_txt and "[RUH HALİ] sakin" in sys_txt,
          "sesli özet persona kimliği (tek ses kaynağı) + duygu bloğuyla konuşur")
    check("asistansın" not in sys_txt and "asistan olarak" not in sys_txt,
          f"sesli özet 'asistan' kimliği taşımaz: {sys_txt[:200]}")
    check(ERAY_SORU in sys_txt, "sesli özet ortak bağlamı (son konuşma) bilir")
    check("Arka plan araştırması bitti" in sys_txt and "21.999" in fake.calls[0]["messages"][1]["content"],
          "talimat sistemde, içerik veri olarak kalır (imza/anlam aynı)")
    check(out == "Fiyatlar geldi, internet araması ile buldum kuzu. En ucuzu RTX 5070.",
          f"sesli özet çıktısı temizlenir; bitmiş iş 'şu an yapıyorum'a dönmez: {out!r}")
    check("fonksiyon adı" in sys_txt, "sesli özet istemi araç/fonksiyon adı söyleme kuralını taşır")
    check(B.Jarvis.summarize_for_speech(jarvis, "Kısa cevap.") == "Kısa cevap." and len(fake.calls) == 1,
          "talimatsız kısa cevap LLM'siz aynen döner")
    broken = SimpleNamespace(_status_client=None)
    with _calm():
        fb = B.Jarvis.summarize_for_speech(broken, "x", instruction="Haber ver.", fallback="Araştırma bitti.")
    check(fb == "Araştırma bitti.", f"model yoksa çağıranın yedeği korunur: {fb!r}")


def canli_zincir_8b_yok():
    cfg = json.loads(_src("config/agents.json"))
    live = cfg["purposes"]["live"]
    check(not any("llama-3.1-8b" in str(m) for _p, m in live), f"live zincirinde 8B yedek yok: {live}")
    check([p for p, _m in live] == ["anthropic", "deepseek", "openrouter", "gemini", "groq"],
          f"live sırası anthropic → deepseek → openrouter → gemini → groq: {live}")
    check(live[2] == ["openrouter", "deepseek/deepseek-v4.1-flash-1017"] and live[3] == ["gemini", "gemini-3.5-flash-lite"]
          and live[4] == ["groq", "openai/gpt-oss-120b"], f"yedek modeller: {live}")


def durum_etiketi_insan_dili():
    from core.turn import activity_label as AL

    lab = AL.label("get_active_context")
    check(lab and "get_active_context" not in lab and "_" not in lab, f"araç adı yerine insan dili: {lab!r}")
    check(AL.label("see_screen") == "ekrana bakıyorum", AL.label("see_screen"))
    check(AL.label("web_search") == "internette arıyorum", AL.label("web_search"))
    check(AL.label("write_file") == "dosyaya yazıyorum", AL.label("write_file"))
    check(AL.label("close_app") == "uygulamayı kapatıyorum", AL.label("close_app"))
    check(AL.label("hic_bilinmeyen_arac") == "bir iş yapıyorum", AL.label("hic_bilinmeyen_arac"))
    from core import brain_tools as BT

    names = [d["function"]["name"] for d in BT.BUILTIN_TOOL_DEFINITIONS + [BT.SEE_SCREEN_DEF] + BT.EXTRA_AUTONOMOUS_DEFS]
    leaks = [(n, AL.label(n)) for n in names if "_" in AL.label(n) or n in AL.label(n)]
    check(not leaks, f"hiçbir şema aracının etiketi araç adı taşımaz: {leaks}")
    nleaks = [(n, AL.noun(n)) for n in names if "_" in AL.noun(n) or AL.noun(n) == "bir araç"]
    check(not nleaks, f"her şema aracının zamansız ad öbeği var, adı taşımaz: {nleaks}")
    check(AL.noun("web_search") == "internet araması" and AL.noun("read_file") == "dosya okuma"
          and AL.noun("see_screen") == "ekran bakışı" and AL.noun("hic_bilinmeyen_arac") == "bir araç",
          "ad öbeği eşlemesi")


def main():
    tepki_baglam_tasir()
    sahne_yonergesi_temizlenir()
    arac_adi_sizmaz()
    durum_cevabi_tek_ses()
    bayat_tepki_calinmaz()
    dolgu_sozu_yok()
    ozet_tek_ses()
    canli_zincir_8b_yok()
    durum_etiketi_insan_dili()
    print(f"CT1 TEK LUCY SESI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
