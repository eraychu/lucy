"""Understanding output with empty fields left out: parse() fills the defaults, and a clarifying question written only
on an item still makes the meaning a clarifying one (an ambiguous "rapor işini bırak" must ask, never close the latest
job; measured 12-16). No network; offline."""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    from core.mind.commitments import vazgec_targets
    from core.understanding.schema import parse

    ids = {"is4", "is5", "is6"}
    # the minimal output: only filled fields; every empty default comes from parse()
    a = parse(json.dumps({"kime": "lucy", "anlam": "selam veriyor", "guven": 0.9, "cevap_gerekir": True}), is_ids=ids)
    check(a is not None and a.cevap_gerekir and not a.ciddi and not a.hedefler and not a.durum_degisikligi
          and not a.netlestir and not a.yaninda_bitti and not a.is_sonucu_sorusu, "lean output parses with defaults")
    check(parse(json.dumps({"kime": "lucy", "anlam": "x", "guven": 0.9}), is_ids=ids).cevap_gerekir,
          "missing cevap_gerekir stays True")
    # the measured miss: the question only on the vazgec item
    raw = {"kime": "lucy", "anlam": "rapor işini bırakmak istiyor", "guven": 0.8, "cevap_gerekir": True,
           "durum_degisikligi": [{"tur": "vazgec", "netlestir": "Hangisini bırakayım: silmeyi mi, düzenlemeyi mi?"}]}
    a = parse(json.dumps(raw, ensure_ascii=False), is_ids=ids)
    check(a is not None and a.netlestir.startswith("Hangisini"), "item question lifted to the meaning")
    check(vazgec_targets(a.changes(), running=None, clarifying=bool(a.netlestir)) == ([], "sor"),
          "ambiguous vazgec asks, closes nothing")
    # a top-level question wins over an item's
    raw2 = {**raw, "netlestir": "Hangi rapor işi?"}
    check(parse(json.dumps(raw2, ensure_ascii=False), is_ids=ids).netlestir == "Hangi rapor işi?", "top level wins")
    # a vazgec with an id is untouched (no question -> it closes that job)
    raw3 = {**raw, "durum_degisikligi": [{"tur": "vazgec", "is_id": "is5"}]}
    a3 = parse(json.dumps(raw3, ensure_ascii=False), is_ids=ids)
    check(not a3.netlestir and vazgec_targets(a3.changes(), running=None, clarifying=False) == (["is5"], ""),
          "vazgec with id closes that job")
    # a question on a hedef item counts too; a non-dict item is ignored
    raw4 = {"kime": "lucy", "anlam": "x", "guven": 0.7, "hedefler": ["bozuk", {"eylem": "aç", "netlestir": "Hangi dosya?"}]}
    check(parse(json.dumps(raw4, ensure_ascii=False), is_ids=ids).netlestir == "Hangi dosya?", "hedef question lifted")
    print(f"understanding_lean_output_test: {PASS} checks OK")


if __name__ == "__main__":
    main()
