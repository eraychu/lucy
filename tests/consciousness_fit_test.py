"""The consciousness block fits its fuse on a heavy turn without dropping a section (live 2026-12-13: `bilinç bloğu
sığmadı` in driven copies, once with her own space, memories and body record gone).

The fixture mirrors the logged turn (section sizes read from the driven copies' data): her durable lines (7 sentences +
the habit line), 6 impressions, feelings, memories, the body record, own space, failures, an absence section, a long
self-knowledge list, and her last ten sentences. The cause was a sum of bounded sections plus one duplicate: her recent
sentences were paid twice (the guard's list in the tail AND the durable "Eray'a son söylediklerin" line), and the body
record restated pose, window edge and raw coordinates the lines above already hold.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from core import self_state  # noqa: E402
from core.nervous_system import consciousness as C  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip())
    if not cond:
        FAILS.append(name)


def _sentences(n: int) -> list[str]:
    base = ("Evet, video açık ve duraklatılmış, yağmurlu pencere görüntüsü ekranda donmuş duruyor ve ben de ona bakıp "
            "bir şey söylemek istedim ama sustum çünkü sen yazıyordun. ")
    return [f"{i:02d} {base}" for i in range(n)]      # > 120 characters each, like her real lines


def _said(sentences: list[str]) -> str:
    items = [f"«{s[:119].rstrip()}…» ({i + 1} dk önce, önceki açılışta, cevap)" for i, s in enumerate(sentences)]
    return ("Eray'a son söylediklerin (kalıcı kayıt, yeniden açılışlar dahil; en yenisi sonda). Kendi sesini bununla "
            "duyuyorsun; aynı kalıba düştüğünü görürsen kır, gerekirse bunlara dayanabilirsin: " + " / ".join(items)
            + "\n- [KONUŞMA ÇEŞİTLİLİĞİ] sık dönen sözcüklerin: «ekrandaki» (5), «videosu» (4), «yağmur» (4); son 14 gün "
            "içinde tekrarladığın kalıplar: «bir kademe» (9 cümlede), «başka bir» (7 cümlede). Susmak da bir cevaptır.")


def _heavy_block() -> tuple[str, list, C.ConsciousnessSnapshot, str]:
    sent = _sentences(10)                       # eskiden yeniye (guard.recent order); the 7 newest are durable too
    said = _said(list(reversed(sent[-7:])))
    impressions = ("- Eray hakkında izlenimlerin: " + "; ".join(
        f"«izlenim {i}: " + "x" * 150 + "» (henüz emin değilsin)" for i in range(6)) + ". Davranışına yansıt.")
    mood = ("[DUYGULARIM — tek doğru kaynak; sayı değil his]\n- Genel: dengeli ve sıcak. Eray'la bağın: özel.\n"
            "- Hislerin: sakinsin, belirgin bir duygu yok.\n- Eray'ın son konuşmalarının tonu: meraklı, şakacı.\n"
            "- Davranış: Eray'a yakınsın; onunla rahatsın.\n- KURAL: Hislerinin nedeni yalnızca burada yazanlardır. "
            "Burada olmayan bir sebep UYDURMA. Duygunu etiketleme; tonunla ve kelime seçimle belli et.")
    knowledge = [f"- {'k' * n}" for n in (197, 244, 210, 261, 176, 330, 260, 220)]   # wardrobe, moves, models, ASR, audio ...
    state = {"state": "idle", "emotion": "neutral", "animation": "celebrate", "position": {"x": -301.0, "y": 876.0},
             "last_actions": [{"action": a, "ts": "2026-12-08 11:18:26"} for a in
                              ("angry_gesture", "nod", "relieved_sigh", "look_away", "celebrate")],
             "completed_tasks": [], "last_contacts": [], "ledge": {"title": "Visual Studio Code"}}
    fails = [{"id": "tool_x", "reason": "r" * 60}, {"id": "tool_y", "reason": "q" * 60}]
    snap = C.ConsciousnessSnapshot(pose="sitting", emotion_label="neutral", mood_line=mood, bond_stage="partner",
                                   recent_lines=tuple(sent), inner_lines=("i" * 90, "j" * 90, "k" * 90))
    dropped: list = []
    C._DROP_SEEN[0] = None

    def absence(rutin, limit=None):
        return ("- Sen yokken olan işler:\n<dis_veri kaynak=\"yokluk_gunlugu\">\n" + "a" * 1200 + "\n</dis_veri>")[:min(700, limit or 700)]

    with patch.object(C, "_said_line", return_value=said), \
            patch.object(C, "_absence_lines", side_effect=absence), \
            patch.object(C, "_note_dropped", side_effect=lambda d, *a, **k: dropped.extend(d)), \
            patch("core.self_knowledge.prompt_lines", return_value=knowledge), \
            patch("core.mind.rapport.prompt_line", return_value=impressions), \
            patch("core.mind.private_voice.prompt_lines", return_value=["- " + "p" * 478]), \
            patch("core.mind.will.prompt_line", return_value="- " + "w" * 418), \
            patch("core.mind.self_loop.prompt_line", return_value="Az önce kendiliğinden yürüdün (" + "z" * 60 + ")."), \
            patch("memory.hatiralar.prompt_section", return_value="- Hatırladıkların (Eray'la yaşadıkların): " + "m" * 360), \
            patch("memory.curation.prompt_line", return_value=""), \
            patch("core.mind.actions.recent_failures", return_value=fails), \
            patch("core.own_space.prompt_line", return_value="- Kendi alanın (" + "C:\\Users\\x\\" * 12 + "): henüz boş"), \
            patch("core.gelistirme.line.prompt_line", return_value="- Kendi eklentilerin: " + "g" * 300), \
            patch.object(self_state, "get", return_value=state):
        block = snap.prompt_block()
    return block, dropped, snap, said


def test_heavy_turn_fits_without_a_drop() -> None:
    block, dropped, snap, said = _heavy_block()
    check("heavy turn: nothing dropped", not dropped, " | ".join(ln[:30] for ln in dropped))
    check("heavy turn: block within the fuse", len(block) <= C.BLOCK_MAX, str(len(block)))
    for name, needle in (("feelings", "[DUYGULARIM"), ("time", "[ZAMAN VE BAĞ]"), ("her durable lines", "Eray'a son söylediklerin"),
                         ("habit line", "[KONUŞMA ÇEŞİTLİLİĞİ]"), ("memories", "Hatırladıkların"), ("own space", "Kendi alanın"),
                         ("body record", "BEDEN VE EYLEM KAYDIN"), ("failures", C._FAIL_PREFIX), ("inner voices", "Son iç seslerin"),
                         ("absence", "yokluk_gunlugu")):
        check(f"heavy turn keeps {name}", needle in block)
    # The tail is not squeezed: whatever the durable line does not hold is listed whole, newest first.
    uncovered = snap.recent_lines[2]   # the newest sentence the durable line (7 newest) does not hold
    check("tail keeps the newest uncovered sentence", uncovered[:100] in block, uncovered[:40])
    check("tail keeps its label", "BUNLARI ASLA TEKRAR ETME" in block and "Son iç seslerin: " in block)


def test_sentence_is_paid_once() -> None:
    block, _dropped, snap, said = _heavy_block()
    newest = snap.recent_lines[-1][:60]
    check("newest sentence appears once (durable line only)", block.count(newest) == 1, str(block.count(newest)))
    oldest = snap.recent_lines[0][:60]
    check("a sentence the durable line lacks stays in the tail", block.count(oldest) == 1)
    saved = len(snap.recent_block()) - len(snap.recent_block(shown_in=said))
    check("duplicate removed from the tail", saved > 600, str(saved))


def test_unshown_is_plain_comparison() -> None:
    long_line = "Kurdum, 13:35'te su içmeni hatırlatacağım. Hem de tam saatinde, bir dakika bile sapmadan, söz."
    held = f"«Evet, tamam.» (2 dk önce) / «{long_line[:119]}…» (3 dk önce)"
    check("short line held whole is skipped", C._unshown(["Evet, tamam."], held) == [])
    check("short line that is only a prefix of a held one is kept", C._unshown(["Evet"], held) == ["Evet"])
    check("tags and spacing do not hide a held line",
          C._unshown(["[anim: gül]  Evet,   tamam."], held) == [])
    check("long line held by its first 60 characters is skipped",
          C._unshown([long_line], held) == [])
    check("no durable text: nothing is skipped", C._unshown(["a", "b"], "") == ["a", "b"])
    snap = C.ConsciousnessSnapshot(pose="standing", emotion_label="neutral")
    check("no lines at all still reads yok", snap.recent_block() == "yok")
    check("all held: empty, the tail item is omitted", C.ConsciousnessSnapshot(
        pose="standing", emotion_label="neutral", recent_lines=("Evet, tamam.",)).recent_block(shown_in=held) == "")


def test_body_record_does_not_restate_the_lines_above() -> None:
    state = {"state": "idle", "emotion": "neutral", "animation": "celebrate", "position": {"x": -301.0, "y": 876.0},
             "last_actions": [], "completed_tasks": [], "last_contacts": [], "ledge": {"title": "Visual Studio Code"}}
    with patch.object(self_state, "get", return_value=state), \
            patch.object(self_state, "_posture_now", lambda _d: "ledge_sitting"):
        snip = self_state.snippet()
    check("body record: no raw coordinates", "x=-301" not in snip and "konum" not in snip)
    check("body record: no pose line (the Beden line holds it)", "- duruş:" not in snip)
    check("body record: no window edge (its own line holds it)", "Visual Studio Code" not in snip)
    check("body record keeps state, face, contacts and the honesty rule",
          "yüz ifaden=" in snip and "fiziksel temaslar" in snip and "KESİN KURAL" in snip and "UYDURMA" in snip)


def test_overflow_log_names_sizes() -> None:
    logged: list = []
    lines = ["## baslik", "- Beden", "- " + "a" * 5000, "- " + "b" * 3500, "- Kendi alanın " + "c" * 600]
    C._DROP_SEEN[0] = None
    with patch.object(C, "_absence_lines", return_value=""), \
            patch("core.system_log.system_log", side_effect=lambda lvl, mod, msg, **k: logged.append(msg)):
        C._assemble(lines, 5, ["- Son iç seslerin: yok"])
    msg = logged[-1] if logged else ""
    check("overflow is logged with the demand and each dropped size", "istenen" in msg and "(615)" in msg, msg[:200])
    check("overflow log names the biggest sections", "en büyükler" in msg, msg[-120:])


def main() -> int:
    test_heavy_turn_fits_without_a_drop()
    test_sentence_is_paid_once()
    test_unshown_is_plain_comparison()
    test_body_record_does_not_restate_the_lines_above()
    test_overflow_log_names_sizes()
    print(f"\n{len(FAILS)} FAIL")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
