"""Sesli özet hata sınırı: talimatlı `summarize_for_speech` ham veriyi asla seslendirmez.

- Hata / boş / yalnız biçim ya da fenced kod bloğu çıktısında yalnız açıkça verilen güvenli `fallback` (ya da `""`).
- Başarılı özette fenced kod blokları seslendirilmez; çevresindeki düz metin korunur.
- Talimatsız yol ve normal konuşma davranışı değişmez.
Ağ yok: LLM istemcisi sahte; durum dosyaları geçici dizinde, `.env` okunmaz.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="speech_summary_boundary_"))
for _env, _name in {
    "JARVIS_LOG_DIR": "",
    "JARVIS_COMMITMENTS_FILE": "commitments.json",
    "JARVIS_ACTIVITY_FILE": "activity.json",
    "JARVIS_RAPPORT_FILE": "rapport.json",
    "JARVIS_LUCY_STATE_FILE": "lucy_state.json",
    "JARVIS_WILL_FILE": "will.json",
    "JARVIS_MOVED_PATHS_FILE": "moved_paths.json",
    "JARVIS_LIFE_FILE": "life.json",
    "JARVIS_ABSENCE_FILE": "absence.json",
    "JARVIS_TOOL_EFFECTS_FILE": "tool_effects.json",
    "JARVIS_MOOD_FILE": "mood.json",
    "JARVIS_CHARACTER_STATE_FILE": "character_state.json",
    "JARVIS_USAGE_FILE": "usage.json",
}.items():
    os.environ[_env] = str(TMP / _name) if _name else str(TMP)

with patch("dotenv.load_dotenv", return_value=False):   # gerçek .env okunmasın
    import core.brain  # noqa: E402,F401
    from core import live_voice as LV  # noqa: E402
    from core.turn import speech as SP  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


class _FakeLLM:
    def __init__(self, content="", *, error=None, finish_reason="stop", empty_choices=False):
        self.content = content
        self.error = error
        self.finish_reason = finish_reason
        self.empty_choices = empty_choices
        self.calls = []

    def _create(self, **kw):
        self.calls.append(kw)
        if self.error is not None:
            raise self.error
        choices = [] if self.empty_choices else [
            SimpleNamespace(message=SimpleNamespace(content=self.content), finish_reason=self.finish_reason)
        ]
        return SimpleNamespace(choices=choices)

    @property
    def chat(self):
        return SimpleNamespace(completions=SimpleNamespace(create=self._create))


def _call(client, text="Ham gizli veri: GIZLI_HAM_VERI", *, instruction="İşi kısaca anlat.", fallback=None):
    with patch.object(LV, "speech_system", return_value="KİMLİK"), \
            patch("soul.persona.user_name", return_value="Eray"):
        return SP.summarize_for_speech(client, text, instruction=instruction, fallback=fallback)


def main() -> int:
    # 1) Hata / istemci yok / boş choices: açık fallback ya da sessizlik; ham veri yok.
    for name, client in [
        ("exception", _FakeLLM(error=RuntimeError("boom"))),
        ("client None", None),
        ("empty choices", _FakeLLM(empty_choices=True)),
    ]:
        out = _call(client, fallback="Araştırma bitti.")
        check(f"{name} -> explicit fallback", out == "Araştırma bitti.", repr(out))
        check(f"{name} -> no raw leak", "GIZLI_HAM_VERI" not in out, repr(out))
        out = _call(client)
        check(f"{name} without fallback -> silence", out == "", repr(out))

    # 2) Boş / whitespace / None içerik: fallback ya da sessizlik.
    for name, content in [("empty", ""), ("whitespace", "  \n\t "), ("None content", None)]:
        out = _call(_FakeLLM(content=content), fallback="Güvenli yedek.")
        check(f"{name} content -> explicit fallback", out == "Güvenli yedek.", repr(out))
        out = _call(_FakeLLM(content=content))
        check(f"{name} content without fallback -> silence", out == "", repr(out))

    # 3) Yalnız biçim işaretleri: fallback ya da sessizlik.
    for content in ["**", "***", "```", "###", "---", "...", "* * *", "~~~", "###\n---"]:
        out = _call(_FakeLLM(content=content), fallback="Yedek.")
        check(f"format-only {content!r} -> fallback", out == "Yedek.", repr(out))
    out = _call(_FakeLLM(content="** ... ```"), fallback="")
    check("format-only empty fallback -> silence", out == "", repr(out))

    # 4) Yalnız fenced kod bloğu: kod içeriği ve ham veri asla seslendirilmez.
    for name, content in [
        ("backtick", "```python\nprint('GIZLI_HAM_VERI')\n```"),
        ("tilde", "~~~python\nprint('GIZLI_HAM_VERI')\n~~~"),
        ("unclosed only", "```python\nprint('GIZLI_HAM_VERI')"),
    ]:
        out = _call(_FakeLLM(content=content), fallback="Güvenli yedek.")
        check(f"code-only {name} -> explicit fallback", out == "Güvenli yedek.", repr(out))
        check(f"code-only {name} -> no code", "print" not in out and "```" not in out and "GIZLI" not in out, repr(out))
        out = _call(_FakeLLM(content=content))
        check(f"code-only {name} without fallback -> silence", out == "", repr(out))

    # 5) Başarılı özet: fenced blok atılır, çevresindeki düz metin korunur.
    out = _call(
        _FakeLLM(content="İş bitti.\n```python\nprint('GIZLI_HAM_VERI')\n```\nDosya hazır."),
        fallback="Araştırma bitti.",
    )
    check("fenced code removed, surrounding text kept", out == "İş bitti. Dosya hazır.", repr(out))
    check("fenced code content not spoken", "print" not in out and "```" not in out, repr(out))

    out = _call(
        _FakeLLM(content="Sonuç: ```python\nprint('GIZLI_HAM_VERI')\n```\nDevam ediyor."),
        fallback="Araştırma bitti.",
    )
    check("inline opener fenced code removed", out == "Sonuç: Devam ediyor.", repr(out))

    out = _call(
        _FakeLLM(content="~~~python\nprint('GIZLI_HAM_VERI')\n~~~\nDüz metin."),
        fallback="Araştırma bitti.",
    )
    check("tilde fenced code removed", out == "Düz metin.", repr(out))

    out = _call(_FakeLLM(content="Özet:\n```python\nprint('GIZLI_HAM_VERI')"), fallback="Araştırma bitti.")
    check("unclosed fence keeps surrounding text", out == "Özet:", repr(out))
    check("unclosed fence does not speak fallback or code", "Araştırma" not in out and "print" not in out, repr(out))

    # 6) Normal başarılı özet ve uzunluk kesmesi korunur.
    normal = "Fiyatlar geldi, internet araması ile buldum kuzu. En ucuzu RTX 5070."
    out = _call(_FakeLLM(content=normal), fallback="Araştırma bitti.")
    check("normal successful summary unchanged", out == normal, repr(out))

    out = _call(
        _FakeLLM(content="Bu oldukça uzun bir cümledir. Yarım kalan", finish_reason="length"),
        fallback="Araştırma bitti.",
    )
    check("finish_reason length trim preserved", out == "Bu oldukça uzun bir cümledir.", repr(out))

    # 7) Model [SESSIZ] derse sessizlik (açık fallback olsa bile).
    out = _call(_FakeLLM(content="[SESSIZ]"), fallback="Araştırma bitti.")
    check("model [SESSIZ] -> silence", out == "", repr(out))

    # 8) Talimatsız yol ve [SESSIZ] girişi değişmez; LLM çağrılmaz.
    llm = _FakeLLM(content="LLM çağrılmamalı")
    out = _call(llm, text="Kısa normal cevap.", instruction=None, fallback="Yedek.")
    check("uninstructed short answer unchanged", out == "Kısa normal cevap.", repr(out))
    check("uninstructed short path skips LLM", not llm.calls, repr(llm.calls))

    llm = _FakeLLM(content="LLM çağrılmamalı")
    raw_long = "Sonuç:\n```python\nprint('GIZLI_HAM_VERI')\n```\nDosya hazır."
    out = _call(llm, text=raw_long, instruction=None, fallback="Yedek.")
    check("uninstructed long path strips code via _voice_short", out == "Sonuç: Dosya hazır.", repr(out))
    check("uninstructed long path skips LLM", not llm.calls, repr(llm.calls))

    llm = _FakeLLM(content="LLM çağrılmamalı")
    out = _call(llm, text="[SESSIZ]", instruction="İşi anlat.", fallback="Yedek.")
    check("raw [SESSIZ] early path -> silence", out == "", repr(out))
    check("raw [SESSIZ] skips LLM", not llm.calls, repr(llm.calls))

    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    if FAILS:
        print("BAŞARISIZ:")
        for line in FAILS:
            print("  " + line)
    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
