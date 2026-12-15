"""core/living_speech + live_voice.mid_line: the facts she gets, how her answer is read, the call shape (fakes only)."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env first; the keys are cleared AFTER

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)

from core import live_voice as LV  # noqa: E402
from core import living_speech as LS  # noqa: E402
from perception import scene_since as SS  # noqa: E402
from perception.frame_ring import Frame  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _frame(ts, jpeg=b"\xff\xd8abc", title="Belge A") -> Frame:
    return Frame(ts=ts, jpeg=jpeg, thumb=bytes([120]) * 64, dhash=0, title=title, diff=0.0)


def _change(**kw) -> SS.Change:
    base = dict(ham=20, frac=0.42, title_then="Belge A", title_now="Belge A", basis_jpeg=b"\xff\xd8one", now_jpeg=b"\xff\xd8two",
                age_s=7.0, visual=True, title_changed=False, black=False, threshold=12, now_frame=_frame(1.0), stamp_now=1)
    base.update(kw)
    return SS.Change(**base)


SPOKEN = ["Merhaba Eray."]
CURRENT = "Şimdi sana ekranda gördüğüm videoyu anlatacağım."
UNSAID = ["Önce kedi uyuyordu.", "Sonra uyandı ve yürüdü."]


class _Fake:
    """Fake `_ds`: records the call, answers with the next line (or raises)."""

    def __init__(self, lines=(), boom=False, model="claude-haiku-5-5", usage=None):
        self.lines, self.boom, self.calls, self.model = list(lines), boom, [], model
        self.usage = usage if usage is not None else {"prompt_tokens": 10_000, "prompt_cache_hit_tokens": 8_000,
                                                      "completion_tokens": 50}

    def _create(self, **kw):
        self.calls.append(kw)
        if self.boom:
            raise RuntimeError("down")
        text = self.lines.pop(0) if self.lines else ""
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text), finish_reason="stop")],
                               model=self.model, usage=self.usage)

    @property
    def chat(self):
        return SimpleNamespace(completions=SimpleNamespace(create=self._create))


def _quiet():
    """No persona / DB / mood reads: the voice parts are stubbed, the call shape is what is tested."""
    return (patch.object(LV, "_voice_identity", lambda marks=True: "KIMLIK"),
            patch.object(LV, "_mood_now", lambda: ("neutral", "[RUH HALİ] sakin")),
            patch.object(LV, "context_block", lambda job_running=False: "[ŞU ANKİ BAĞLAM]\nekran: Belge A"))


def _with_voice(fake):
    from contextlib import ExitStack

    st = ExitStack()
    for p in _quiet():
        st.enter_context(p)
    st.enter_context(patch.object(LV, "_ds", fake))
    return st


def test_facts_turkish_lines() -> None:
    pace = SS.Pace(window_sec=30.0, n=3, last_sec_ago=4.0)
    txt = LS.facts(SPOKEN, CURRENT, UNSAID, _change(), pace, 6.0, {"sahne": "Bir kedi uyuyor.", "yas_sn": 3.0})
    for want in ("Şu an sesli konuşuyorsun; sözün sürerken ekran değişti.", "Söylediğin (duyuldu): «Merhaba Eray.»",
                 f"Şu an söylemekte olduğun cümle (sonuna kadar söylenecek): «{CURRENT}»",
                 "Sırada, henüz söylenmedi: «Önce kedi uyuyordu. Sonra uyandı ve yürüdü.»",
                 "Bu sözü kurduğundan beri geçen: 7,0 sn.", "Ekran o andan beri: görüntünün %42 kadarı farklı.",
                 "Gözlerinin son gördüğü (3,0 sn önce): «Bir kedi uyuyor.»", "Sırada kalan sözün sesli yaklaşık 6,0 sn sürer.",
                 "Ekran son 30 sn'de 3 kez belirgin değişti; son değişim 4,0 sn önce.",
                 "1. resim: sözü kurduğun andaki ekran. 2. resim: şimdiki ekran.",
                 "Bu cümleden sonra sesli ne söylersin? Yalnız söyleyeceğin sözü yaz. Sıradaki sözü aynen yazarsan o söylenir; "
                 "hiçbir şey yazmazsan susarsın."):
        check(f"facts line: {want[:48]}", want in txt, txt if want not in txt else "")
    check("no title line while the title is the same", "Pencere başlığı" not in txt)
    # only lines that exist
    bare = LS.facts("", "", [], None)
    check("no spoken / current / unsaid / change: only the opening and the question",
          "Söylediğin" not in bare and "Sırada" not in bare and "resim" not in bare and "kurduğundan" not in bare
          and bare.startswith("Şu an sesli konuşuyorsun") and "Sıradaki sözü aynen" not in bare, bare)
    nojpeg = LS.facts(SPOKEN, CURRENT, UNSAID, _change(basis_jpeg=b"", now_jpeg=b""))
    check("no image line without both JPEGs", "1. resim" not in nojpeg)
    titled = LS.facts(SPOKEN, CURRENT, UNSAID, _change(title_then="Belge A", title_now="Belge B", frac=None, visual=False,
                                                         title_changed=True))
    check("title change line, no pixel line when nothing readable",
          "Pencere başlığı değişti: «Belge A» → «Belge B»." in titled and "görüntünün" not in titled, titled)
    black = LS.facts(SPOKEN, CURRENT, UNSAID, _change(frac=None, black=True, visual=False, title_changed=True,
                                                        title_then="Oyun", title_now="Menü"))
    check("black frames line", "Ekranın görüntüsü alınamıyor (siyah); yalnız başlığı biliniyor." in black, black)
    old = LS.facts(SPOKEN, CURRENT, UNSAID, _change(age_s=7.0), None, None, {"sahne": "Eski sahne", "yas_sn": 20.0})
    check("a scene seen before the composition is not her latest news", "Gözlerinin son gördüğü" not in old, old)
    still = LS.facts(SPOKEN, CURRENT, UNSAID, _change(), SS.Pace(30.0, 0, None))
    check("a still screen is said as a fact", "Ekran son 30 sn'de belirgin değişmedi." in still, still)
    # the prompt decides nothing for her: no order words, no menu
    check("no instruction that decides for her", all(w not in txt.casefold() for w in ("sus ", "devam et", "değiştir", "mutlaka")), txt)


def test_split_kept_prefix() -> None:
    k, new = LS.split_kept(UNSAID, "Önce kedi uyuyordu. Sonra uyandı ve yürüdü.")
    check("verbatim repeat of all unsaid: keep all, nothing new", (k, new) == (2, []), str((k, new)))
    k, new = LS.split_kept(UNSAID, "önce KEDİ uyuyordu   sonra uyandı ve yürüdü")
    check("case / spacing / punctuation do not matter", (k, new) == (2, []), str((k, new)))
    k, new = LS.split_kept(UNSAID, "Önce kedi uyuyordu. Aa, ekran kızardı! Ne oldu böyle?")
    check("first kept, the rest is hers and new", k == 1 and new == ["Aa, ekran kızardı!", "Ne oldu böyle?"], str((k, new)))
    k, new = LS.split_kept(UNSAID, "Dur, ekran kızardı. Önce kedi uyuyordu.")
    check("a repeat that is not at the front is not kept", k == 0 and len(new) == 2, str((k, new)))
    k, new = LS.split_kept(UNSAID, "Önce kedi uyuyordu.Sonra uyandı ve yürüdüler.")
    check("a sentence continued inside its last word is not kept (only the first is)", k == 1 and new == ["Sonra uyandı ve yürüdüler."],
          str((k, new)))
    k, new = LS.split_kept(["Merhaba."], "Merhabalar herkese.")
    check("a longer word is not a repeat", k == 0 and new == ["Merhabalar herkese."], str((k, new)))
    k, new = LS.split_kept(UNSAID, "Hiç alakasız yeni bir söz.")
    check("nothing repeated: all new", (k, new) == (0, ["Hiç alakasız yeni bir söz."]), str((k, new)))
    k, new = LS.split_kept(["[laugh] Hadi bakalım."], "Hadi bakalım!")
    check("control tags are not words", (k, new) == (1, []), str((k, new)))
    k, new = LS.split_kept(["İyi misin?", "Bana bak."], "iyi misin? Bana bak. Bir de şu var.")
    check("Turkish capital I / dotted İ compare equal to their lower case", k == 2 and new == ["Bir de şu var."], str((k, new)))
    check("no unsaid, new words: all new", LS.split_kept([], "Yeni söz. İki.") == (0, ["Yeni söz.", "İki."]))


def test_silent_tag_is_empty() -> None:
    check("empty text -> (0, [])", LS.split_kept(UNSAID, "") == (0, []))
    check("whitespace -> (0, [])", LS.split_kept(UNSAID, "   \n ") == (0, []))
    check("[SESSIZ] -> (0, [])", LS.split_kept(UNSAID, "[SESSIZ]") == (0, []))
    check("[sessiz] with spaces -> (0, [])", LS.split_kept(UNSAID, " [ Sessiz ] ") == (0, []))
    check("only punctuation -> (0, [])", LS.split_kept(UNSAID, "...") == (0, []))
    fake = _Fake(["[SESSIZ]"])
    with _with_voice(fake):
        d = LS.decide(SPOKEN, CURRENT, UNSAID, _change())
    check("decide: [SESSIZ] is a Decision with empty text", d is not None and d.text == "" and LS.split_kept(UNSAID, d.text) == (0, []), str(d))


def test_decide_error_is_none() -> None:
    with _with_voice(_Fake(boom=True)):
        check("a failing call -> None", LS.decide(SPOKEN, CURRENT, UNSAID, _change()) is None)
    with _quiet()[0], _quiet()[1], _quiet()[2], patch.object(LV, "_ds", None):
        check("no client -> None", LS.decide(SPOKEN, CURRENT, UNSAID, _change()) is None)
    with _with_voice(_Fake()), patch.object(LV, "mid_line_full", side_effect=ValueError("x")):
        check("anything raising inside -> None", LS.decide(SPOKEN, CURRENT, UNSAID, _change()) is None)
    with _with_voice(_Fake(["Aa, ekran kızardı."])):
        d = LS.decide(SPOKEN, CURRENT, UNSAID, _change())
    check("an answer -> Decision with her text, model, price and seconds",
          d is not None and d.text == "Aa, ekran kızardı." and d.model == "claude-haiku-5-5" and d.usd > 0 and d.sec >= 0.0, str(d))
    # Haiku 5.5: 2k uncached in at 0.10 + 8k cached at 0.01 + 50 out at 0.50 per million
    check("the estimate follows the price table", d is not None and abs(d.usd - (2000 * 0.10 + 8000 * 0.01 + 50 * 0.50) / 1e6) < 1e-9,
          str(d and d.usd))
    with _with_voice(_Fake(["Bak, [tavir: saskin] ekran değişti."])):
        d2 = LS.decide(SPOKEN, CURRENT, UNSAID, _change())
    check("control tags leave the spoken text but stay in `raw`", d2 is not None and "[" not in d2.text and "[tavir: saskin]" in d2.raw
          and d2.text == "Bak, ekran değişti.", str(d2))


def test_mid_line_builds_image_parts() -> None:
    fake = _Fake(["Bak şuna."])
    content = LS.user_content(LS.facts(SPOKEN, CURRENT, UNSAID, _change()), _change())
    with _with_voice(fake):
        out = LV.mid_line(content)
    check("mid_line returns her cleaned answer", out == "Bak şuna.", out)
    msgs = fake.calls[0]["messages"]
    check("system: identity first, then mood + context", msgs[0] == {"role": "system", "content": "KIMLIK"}
          and any(m["role"] == "system" and "[RUH HALİ] sakin" in str(m["content"]) and "[ŞU ANKİ BAĞLAM]" in str(m["content"])
                  for m in msgs[1:]), str(msgs[:3]))
    user = msgs[-1]
    parts = user["content"]
    check("one user message whose content is a list: text + two data-URI images",
          user["role"] == "user" and isinstance(parts, list) and [p["type"] for p in parts] == ["text", "image_url", "image_url"]
          and all(p["image_url"]["url"].startswith("data:image/jpeg;base64,") for p in parts[1:]), str(user)[:300])
    check("the facts are the text part", "Sırada, henüz söylenmedi" in parts[0]["text"])
    check("fuse and temperature as the other live paths", fake.calls[0]["max_tokens"] == LV._KACAK_SIGORTA_TOKEN)
    no_img = LS.user_content("yalnız metin", _change(basis_jpeg=b"", now_jpeg=b""))
    check("no JPEGs -> text part only", [p["type"] for p in no_img] == ["text"])
    # the picture parts survive the real provider conversion
    from core.llm.providers import anthropic_provider as ap

    blocks = ap._content_blocks(parts)
    check("the Claude provider turns them into text + two image blocks", [b["type"] for b in blocks] == ["text", "image", "image"],
          str([b["type"] for b in blocks]))
    # a real gateway client takes its timeout at construction: mid_line builds one with canli_soz.timeout_sec
    from core.llm_gateway import GatewayClient

    seen = {}

    def fake_make(purpose, timeout=None):
        seen["purpose"], seen["timeout"] = purpose, timeout
        return _Fake(["tamam"])

    with _quiet()[0], _quiet()[1], _quiet()[2], patch.object(LV, "_ds", GatewayClient("live")), patch.object(LV, "make_client", fake_make):
        got = LV.mid_line_full("x")
    check("gateway client: a client with the per-call timeout on the `live` purpose",
          got is not None and got.text == "tamam" and seen == {"purpose": "live", "timeout": 4.0}, str(seen))
    with _with_voice(_Fake(["x"])):
        got = LV.mid_line_full("x", timeout=2.5)
    check("a fake client is used as it is", got is not None and got.text == "x")
    with _with_voice(_Fake(boom=True)):
        check("mid_line on an error is empty text", LV.mid_line("x") == "")


def main() -> int:
    import traceback

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    for fn in (test_facts_turkish_lines, test_split_kept_prefix, test_silent_tag_is_empty, test_decide_error_is_none,
               test_mid_line_builds_image_parts):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            check(f"{fn.__name__} crashed", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST(S) FAILED.")
        return 1
    print(f"\nALL {len(RESULTS)} CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
