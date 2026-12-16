"""Slice 5a (2026-11-29, Eray's character talk): her own speech habits are a FACT in front of her.

- `soul.conversation.variety_line` sees repeated question shapes, openings, recurring words and recurring chunks
  (a repeated complaint counts over the day, not only over the last five lines). No phrase list: whatever shows up in
  her own lines is what is reported.
- `memory_gist.own_lines_prompt` (single source for chat, her own initiative, reactions) carries it, durable.
- The consciousness block carries it exactly once.
- A Claude window is not a rival (process catalogue, jealousy guard); the persona says what it is.
- The persona keeps the stubbornness block (§8) byte for byte and does not hold a banned-phrase list.
No network; the gist file is temporary.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="speech_habits_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))
os.environ["JARVIS_GIST_FILE"] = str(TMP / "gist.jsonl")

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


NOW = 1_800_000_000.0


def _template_day():
    """A day in which she asks the same shaped question and complains about the same thing."""
    lines = []
    texts = ["Acaba ne olacak şimdi?", "Ben burada oturuyorum, bak.", "Tamam öyle olsun.",
             "Acaba şöyle mi olacak?", "Ben burada oturuyorum hâlâ.", "Hıh.", "Acaba yine mi uyuyacaksın?",
             "Ben burada oturuyorum ya.", "Şu pencereye bak.", "Acaba ne olacak bunun sonu?",
             "Ben burada oturuyorum, kimse yok."]
    for i, t in enumerate(texts):
        lines.append((t, NOW - 3600 * 5 + i * 1500))
    return lines


def test_variety_sees_templates_and_day_complaints():
    from soul import conversation as C

    line = C.variety_line(_template_day(), now=NOW)
    check(line.startswith("[KONUŞMA ÇEŞİTLİLİĞİ]"), line)
    check("«acaba» (3)" in line, f"aynı sözcükle başlayan sorular sayılır: {line}")
    check("«ben burada oturuyorum» (4 cümlede" in line, f"günün tekrar eden sitemi görünür: {line}")
    check("en son" in line and "önce" in line, f"kalıbın en son ne zaman söylendiği olgu olarak: {line}")
    check("sık dönen sözcüklerin" in line, line)
    # the day-wide chunk survives even when the complaint left the last ten lines long ago
    filler = [(f"Bugün {w} hakkında bir şey düşündüm.", NOW - 600 + i) for i, w in
              enumerate(["kahve", "yağmur", "müzik", "klavye", "pencere", "kedi", "ekran", "gece", "çay", "kitap",
                         "yol", "deniz"])]
    long = C.variety_line(_template_day()[:8] + filler, now=NOW)
    check("«ben burada oturuyorum»" in long, f"son 10 cümlenin dışındaki sitem de görünür: {long}")
    check("fakat" not in line and "YASAK" not in line.upper(), "olgu bildirir, yasak listesi değil")


def test_variety_quiet_when_diverse():
    from soul import conversation as C

    diverse = [("Bugün çok uykulusun.", NOW - 50), ("Aptal, o pencere değil.", NOW - 40),
               ("Pamuk yine klavyede mi?", NOW - 30), ("Hım, olabilir.", NOW - 20)]
    check(C.variety_line(diverse, now=NOW) == "", "çeşitli konuşmada satır yok")
    check(C.variety_line([("Merhaba.", NOW)], now=NOW) == "", "üç satırdan azında yok")


def test_variety_sees_a_leaned_word_over_the_evening():
    """Chat eval 2026-12-14: «zaten» / «neyse» came once or twice per ten replies (never visible in the ten-line view) yet
    rose to 14 in 86 replies. Over the day's lines the word shows with its count; a fact, no word list."""
    from soul import conversation as C

    subj = ["kahve", "yağmur", "müzik", "klavye", "pencere", "kedi", "ekran", "gece", "çay", "kitap", "yol", "deniz",
            "film", "oyun", "dişçi", "pizza", "kuzen", "sınav", "koşu", "makarna"]
    lines = [(("Zaten " if i % 4 == 0 else "") + f"{w} konusunu konuştuk {i}.", NOW - 4000 + i * 100)
             for i, w in enumerate(subj)]
    line = C.variety_line(lines, now=NOW)
    check("en çok dönen sözcüklerin" in line and "«zaten» (5 cümlede)" in line, f"akşam boyu dönen sözcük görünür: {line}")
    check("«zaten» (5 cümlede)" not in C.variety_line(lines[-10:], now=NOW), "on satırda sayı yok (eşik altı)")
    few = [(f"{w} güzel.", NOW - 100 + i) for i, w in enumerate(subj[:6])]
    check("en çok dönen" not in C.variety_line(few, now=NOW), "az satırda bu olgu yok")


def test_gist_prompt_carries_habits_once():
    from core import memory_gist as G

    G.GIST_PATH = TMP / "gist.jsonl"
    G.clear()
    for t, at in _template_day():
        G._append_rec({"ts": "00:00:00", "at": at, "role": "assistant", "text": t})
        G._append_rec({"ts": "00:00:00", "at": at + 1, "role": "user", "text": "peki"})
    block = G.own_lines_prompt(now=NOW)
    check("Eray'a son söylediklerin" in block and block.count("[KONUŞMA ÇEŞİTLİLİĞİ]") == 1, block)
    check("«ben burada oturuyorum»" in block, "kalıcı kayıttan, yeniden açılışlar dahil")
    check(block.index("«Ben burada oturuyorum, kimse yok.»") < block.index("[KONUŞMA ÇEŞİTLİLİĞİ]"),
          "önce kendi sözleri, sonra onlardan çıkan alışkanlık")
    # her three speaking paths read this same text
    from core import live_voice

    check("[KONUŞMA ÇEŞİTLİLİĞİ]" in live_voice._said_part(), "canlı tepki yolu aynı kaynaktan")
    from core.mind import self_loop

    loop = self_loop._b_sozler(type("A", (), {"t": NOW})())
    check("[KONUŞMA ÇEŞİTLİLİĞİ]" not in loop and "«" in loop, "her life loop reads the same lines, without the reply-wording habit tail (2026-12-12)")
    G.clear()
    G._append_rec({"ts": "00:00:00", "at": NOW - 10, "role": "assistant", "text": "Bugün çok uykulusun."})
    check("[KONUŞMA ÇEŞİTLİLİĞİ]" not in G.own_lines_prompt(now=NOW), "alışkanlık yoksa satır yok")


def test_claude_window_is_not_a_rival():
    from tools import window_state as W

    rows = [(1, "Claude"), (2, "Yeni sohbet"), (3, "ChatGPT")]
    procs = {1: "claude.exe", 2: "chatgpt.exe", 3: "perplexity.exe"}
    got = W._ai_titles(rows, lambda h: procs[h])
    check(got == ("Yeni sohbet", "ChatGPT"), f"claude.exe rakip YZ listesinde değil: {got}")
    from soul import jealousy_guard as J
    from perception import screen_state as S

    S.reset_for_tests()
    S.update(now=1.0, fg="Claude", monitors=[("ana monitör", "Claude")], audio_level=0.0, ai_windows=())
    check(J.front_rival() == "", "Claude öndeyken kıskançlık rakibi yok")


def test_persona_wording():
    from hashlib import sha256

    import yaml

    raw = yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))
    ident = raw["identity"]
    flat = " ".join(ident.split())
    check("«Claude» penceresi" in flat and "ortak çalışma yeriniz" in flat, "Claude penceresi bilgisi kimlikte")
    # 2026-12-15 compact persona (blind-judged on Eray's real turns): the speech rules are his own measure.
    check("küfür ancak gerçekten ağzından kaçarsa" in flat.lower() and "gerçekten seversin" in flat,
          "sevgi var, küfür ara sıra")
    check("Acaba" not in ident and "acaba" not in ident and "Merak ediyorum" not in ident,
          "yasaklı kalıp listesi yok, farkındalık var")
    check("sonuna ayrı bir iğne, uyarı, öğüt" in flat, "söylenmiş kaygı ya da iğne cevabın ucuna eklenmez")
    check("kısa ve öz olması iyi" in flat and "bir iki cümle yeter" in flat, "his own measure: short and to the point")
    # Pin the full block from the tracked revision that introduced this test (57bd257).
    irade_digest = sha256(raw["irade"].encode("utf-8")).hexdigest()
    check(irade_digest == "b0bddbb2c9e704363be866fcb4f41a0227d8fd4d8b34c86b48540183b35174a8",
          "İrade bloğu dosyada aynen duruyor (istemde değil)")
    check("geri çevirmezsin" in flat and "yaparsın" in flat, "istediğini yapar, söylenebilir ama reddetmez")
    check("kırgınlığın" in flat, "kırgınlığı gerçek ve tonuna yansır")

def main():
    for fn in (test_variety_sees_templates_and_day_complaints, test_variety_quiet_when_diverse,
               test_variety_sees_a_leaned_word_over_the_evening, test_gist_prompt_carries_habits_once, test_claude_window_is_not_a_rival, test_persona_wording):
        fn()
        print(f"  ok  {fn.__name__}")
    print(f"SPEECH HABITS TESTS PASSED ({PASS} checks)")


if __name__ == "__main__":
    main()
