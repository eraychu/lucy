"""Keep simulated tool results out of spoken answers."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="chat_boundary_logs_"))

PASS = 0


def check(cond, msg=""):
    global PASS
    assert cond, msg
    PASS += 1


def test_written_tool_xml_is_detected():
    from core import brain_util as U

    prefix = "Bir bakayım. "
    leaks = (
        "<memory_lookup>Sorgu: dişçi</memory_lookup>",
        '<memory_lookup path="x">Sorgu: dişçi</memory_lookup>',
        "<MEMORY_LOOKUP>Sorgu: dişçi</MEMORY_LOOKUP>",
        "< memory_lookup >Sorgu: dişçi</ memory_lookup >",
        "<memory_lookup/>",
        "</memory_lookup>",
        "<list_dir>\n<path>C:\\x</path>\n</list_dir>",
        '<read_file path="C:/x/a.txt"/>',
        "<need_hands/>",
        "<windows></windows>",
        "<｜DSML｜ calls>\n<｜DSML｜ invoke name=\"list_dir\">",
        "<tool_call>need_hands</tool_call>",
        "<tool_use>memory_lookup</tool_use>",
        "<function_call>need_hands</function_call>",
        "<function_calls>need_hands</function_calls>",
        "<invoke>need_hands</invoke>",
        "<antml:invoke>need_hands</antml:invoke>",
    )
    for leak in leaks:
        text = prefix + leak
        check(U.tool_markup_start(text) == len(prefix), f"tag başlangıcı: {leak!r}")
        check(U.tool_markup_start(leak) == 0, f"başta tag: {leak!r}")
        check(U._clean_dsml_leak(text) == "Bir bakayım.", f"tag öncesi söz kalır: {leak!r}")
        check(U._clean_dsml_leak(leak) == "", f"tag'den önce söz yoksa boş: {leak!r}")

    fake_result = "Cevap.\n<memory_lookup>Sorgu: dişçi</memory_lookup>\n<tool_response>SONUÇ: bulundu</tool_response>"
    check(U.tool_markup_start(fake_result) == len("Cevap.\n"), fake_result)
    check(U._clean_dsml_leak(fake_result) == "Cevap.", "sahte araç sonucu da kesilir")
    check(U.tool_markup_start(fake_result) == U.tool_markup_start(
        "Cevap.\n<memory_lookup>Sorgu: dişçi</memory_lookup>"), "sahte sonuç başlangıç indexini değiştirmez")
    check(U._clean_dsml_leak("Cevap.\n<memory_lookup>x</memory_lookup>\nsonrası") == "Cevap.",
          "kapanıştan sonraki metin de sızmaz")


def test_think_block_is_removed_before_markup_check():
    from core import brain_util as U

    open_t, close_t = "<thi" + "nk>", "</thi" + "nk>"
    text = open_t + "iç planlama" + close_t + "Görünen cevap."
    check(U._clean_dsml_leak(text) == "Görünen cevap.", "_THINK_RE bloğu silinir, sonraki metin kalır")
    hidden = open_t + "içinde <memory_lookup>plan</memory_lookup> var" + close_t + "Görünen cevap."
    check(U._clean_dsml_leak(hidden) == "Görünen cevap.", "think içindeki tag görünen cevabı kesmez")
    after = open_t + "plan" + close_t + "Cevap.\n<memory_lookup>x</memory_lookup>"
    check(U._clean_dsml_leak(after) == "Cevap.", "think sonrası gerçek sızıntı yine kesilir")


def test_chat_does_not_inherit_the_foreground_title():
    import threading
    from unittest.mock import patch
    from types import SimpleNamespace
    from core import brain_context as bc
    from core.turn import lean_context as lc
    from lean_context_test import _lean_env, _fake_lean_sources, fake_state, jarvis_stub

    with _lean_env() as st, fake_state(bc):
        _fake_lean_sources(st)
        st.enter_context(patch.object(bc, "watch_context", return_value=""))
        st.enter_context(patch.object(lc, "_screen_section", return_value="TERMINAL_404"))
        st.enter_context(patch("core.mind.initiative.describe", return_value={
            "activity": "çalışıyor", "title": "TITLE_404"}))
        box = {"ev": threading.Event(), "anlam": None}

        def context(tool=False):
            return "\n".join(lc.build(jarvis_stub(), "İlk denemede oldu.", voice_mode=True,
                                      memory_context="", interrupted_context=None, anlam_box=box, tool=tool))

        def no_title(text):
            return "TERMINAL_404" not in text and "TITLE_404" not in text

        check(no_title(context()), "no title during speculative chat")
        box["anlam"] = SimpleNamespace(kime="lucy", hedefler=(), anlam="şaka", guven=0.9)
        box["ev"].set()
        block = context()
        check(no_title(block) and "çalışıyor" in block, "activity without either title")
        check("TERMINAL_404" in context(True), "tool escalation restores evidence")
        box["anlam"].hedefler = (SimpleNamespace(yetenek="ekran"),)
        check("TERMINAL_404" in context(), "screen request retains evidence")
        box["anlam"].hedefler = ()
        with patch.object(bc, "watch_context", return_value="video"):
            check("TERMINAL_404" in context(), "shared viewing retains evidence")


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok  ", name)
            except Exception as exc:  # noqa: BLE001
                import traceback

                traceback.print_exc()
                fails += 1
                print("FAIL", name, repr(exc))
    print(f"CHAT SOURCE BOUNDARY TESTI {'GECTI' if not fails else 'BASARISIZ'} ({PASS} kontrol)")
    sys.exit(1 if fails else 0)
