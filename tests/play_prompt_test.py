"""core/play/prompt.py + core/play/tools.py: history trims oldest-first to the budget, cache-block layout (system parts with
cache marks, fresh user block last, frame as image_url), her notes and the caller's facts pass through unchanged, no order
text in what the builder itself writes, the red lines are stated as limits, and the tool list reuses the input hands by name
(identical schema/description) plus her own hands. No network, no model.
"""
from __future__ import annotations

import base64
import re
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.arac import girdi  # noqa: E402
from core.play import frame as fr  # noqa: E402
from core.play import prompt as pr  # noqa: E402
from core.play import tools as pt  # noqa: E402


def _entry(n, result="ekran %4 değişti", intent="sağa gidiyorum", hand="press_keys"):
    return {"n": n, "intent": intent, "hand": hand, "args": {"keys": "d", "hold_sec": 0.5}, "result": result}


def _frame():
    return fr.Frame(jpeg=b"\xff\xd8fake\xff\xd9", width=1024, height=576, left=-900, top=-400, crop_w=1600, crop_h=900, monitor=2)


def test_history_trims_oldest_first_to_budget_and_keeps_order():
    hist = [_entry(i, result="x" * 300) for i in range(1, 41)]
    kept = pr.trim_history(hist, 1200)
    assert kept and kept[-1]["n"] == 40 and kept[0]["n"] > 1
    assert [e["n"] for e in kept] == sorted(e["n"] for e in kept)
    assert sum(pr.est_tokens(pr.history_line(e)) + 1 for e in kept) <= 1200
    assert len(pr.trim_history(hist, 10**9)) == 40
    assert pr.trim_history([], 100) == []


def test_newest_entry_survives_a_tiny_budget_with_its_result_cut():
    big = _entry(7, result="y" * 5000)
    kept = pr.trim_history([_entry(6), big], 50)
    assert [e["n"] for e in kept] == [7]
    assert len(kept[0]["result"]) < 5000


def test_build_layout_system_parts_cached_then_fresh_user_block_with_frame_last():
    msgs = pr.build("Ben Lucy.", "Esc durduruyor.", [_entry(1), _entry(2)], ["Eray'ın eli girdi: 4 tuş"], _frame(),
                    history_budget=1200)
    assert [m["role"] for m in msgs] == ["system", "user"]
    sysparts = msgs[0]["content"]
    assert [p.get(pr.CACHE_MARK) for p in sysparts] == ["1h", "5m"]
    assert sysparts[0]["text"].startswith("Ben Lucy.") and pr.PLAY_FACTS in sysparts[0]["text"]
    assert "Esc durduruyor." in sysparts[1]["text"]
    user = msgs[1]["content"]
    assert user[0]["type"] == "text" and user[-1]["type"] == "image_url"
    assert pr.CACHE_MARK not in user[0] and pr.CACHE_MARK not in user[-1]
    url = user[-1]["image_url"]["url"]
    assert url.startswith("data:image/jpeg;base64,")
    assert base64.b64decode(url.split(",", 1)[1]) == _frame().jpeg
    assert user[0]["text"].index("Geçmiş") < user[0]["text"].index("olguları")


def test_stable_prefix_bytes_do_not_change_between_steps():
    a = pr.build("Ben Lucy.", "not", [_entry(1)], ["a"], _frame(), history_budget=1200)
    b = pr.build("Ben Lucy.", "not", [_entry(1), _entry(2)], ["b"], _frame(), history_budget=1200)
    assert a[0] == b[0]


def test_no_notes_means_no_second_cache_part():
    msgs = pr.build("Ben Lucy.", "  ", [], [], _frame(), history_budget=1200)
    assert len(msgs[0]["content"]) == 1 and "henüz adım yok" in msgs[1]["content"][0]["text"]


def test_facts_pass_through_unchanged_and_the_builder_adds_only_facts():
    facts = ["Son kareden 4,2 sn geçti.", "Eray az önce dedi: dur bakalım", "Maliyet: 0,31 USD"]
    msgs = pr.build("Ben Lucy.", "", [_entry(1)], facts, _frame(), history_budget=1200, notes_fact="Notun 9000 karakter.")
    text = msgs[1]["content"][0]["text"]
    for f in facts + ["Notun 9000 karakter."]:
        assert f in text
    mine = [ln for ln in text.splitlines() if ln.startswith("- ") and ln[2:] not in facts + ["Notun 9000 karakter."]]
    assert mine == ["- Kare: 1024x576 piksel; koordinatlar bu karenindir."]


def test_dropped_history_is_stated_as_a_count():
    hist = [_entry(i, result="z" * 400) for i in range(1, 30)]
    text = pr.build("x", "", hist, [], _frame(), history_budget=300)[1]["content"][0]["text"]
    m = re.search(r"Daha eski (\d+) adım geçmişten düştü", text)
    assert m and int(m.group(1)) > 0


def test_fact_string_frame_sends_no_picture():
    msgs = pr.build("x", "", [], [], fr.FACT_BLACK, history_budget=1200)
    user = msgs[1]["content"]
    assert len(user) == 1 and fr.FACT_BLACK in user[0]["text"]


def test_red_lines_stated_as_limits_and_no_game_or_genre_text():
    f = pr.PLAY_FACTS
    assert "geri dönüşsüz yıkım" in f and "gerçek para" in f and "mağaza" in f
    low = f.lower()
    for word in ("turn-based", "sıra tabanlı oyun", "fps", "shooter", "platform oyun", "bulmaca", "valorant", "minecraft"):
        assert word not in low
    assert "Esc" in f and "senin kararındır" in f


def test_static_text_has_no_imperative_endings():
    sentences = re.split(r"[.\n;]", pr.PLAY_FACTS)
    for s in sentences:
        s = s.strip()
        assert not s.endswith(("yap", "bas", "git", "dur", "bak")), s
        assert not re.search(r"\b(mutlaka|asla|sakın)\b", s.lower()), s


def test_tool_list_reuses_input_hands_identically_by_name_plus_her_own():
    defs = pt.tool_defs()
    names = [d["function"]["name"] for d in defs]
    assert names == ["press_keys", "type_text", "mouse", "input_sequence", "bak", "bekle", "oyun_notu", "soyle", "birak"]
    reg = {a.ad: a for a in girdi.ARACLAR}
    for d in defs[:4]:
        f = d["function"]
        a = reg[f["name"]]
        assert f["description"] == (a.tarif() if callable(a.tarif) else a.tarif)
        props = {k: v for k, v in f["parameters"]["properties"].items() if k not in (pt.GEREKCE, pt.DERINLIK, pt.PARA)}
        assert props == a.sema["properties"] and f["parameters"]["required"] == a.sema["required"] + [pt.PARA]
        assert f["parameters"]["properties"][pt.PARA]["type"] == "boolean" and pt.PARA not in a.sema["properties"]
    for d in defs:
        p = d["function"]["parameters"]["properties"]
        assert pt.GEREKCE in p and pt.DERINLIK in p and d["type"] == "function"
    assert "_gerekce" not in girdi.ARACLAR[0].sema["properties"]   # the registry's own schema is not mutated
    assert all(pt.PARA not in d["function"]["parameters"]["properties"] for d in defs[4:])   # her own hands carry no money field


def test_tool_defs_are_stable_and_copies():
    a, b = pt.tool_defs(), pt.tool_defs()
    assert a == b
    a[0]["function"]["parameters"]["properties"]["zzz"] = {}
    assert "zzz" not in pt.tool_defs()[0]["function"]["parameters"]["properties"]


def test_history_line_carries_the_windows_own_change():
    e = {"n": 4, "hand": "press_keys", "args": {"keys": "d"}, "result": "GİRDİ GÖNDERİLDİ", "win": "değişmedi"}
    assert pr.history_line(e).endswith("sonuç: GİRDİ GÖNDERİLDİ | sonra pencere: değişmedi")
    assert "sonra pencere" not in pr.history_line({k: v for k, v in e.items() if k != "win"})


def test_fresh_user_message_is_marked_no_history_cache_and_nothing_else_is():
    msgs = pr.build("Ben Lucy.", "not", [], ["a"], "Kare alınamadı.", history_budget=500)
    assert msgs[1].get(pr.NOCACHE_MARK) is True and pr.NOCACHE_MARK not in msgs[0]
    assert pr.NOCACHE_MARK == "_lucy_nocache"


def test_own_hand_required_fields():
    d = {x["function"]["name"]: x["function"]["parameters"] for x in pt.tool_defs()}
    assert d["bekle"]["required"] == ["sn"] and d["oyun_notu"]["required"] == ["eylem"]
    assert d["oyun_notu"]["properties"]["eylem"]["enum"] == ["yaz", "ekle", "oku"]
    assert d["soyle"]["required"] == ["metin"] and d["birak"]["required"] == ["neden"]
    assert "required" not in d["bak"]


def test_split_args_strips_extras_and_reports_them():
    clean, gerekce, derinlik, para = pt.split_args({"keys": "d", "_gerekce": " sağa ", "derinlik": " Derin "})
    assert clean == {"keys": "d"} and gerekce == "sağa" and derinlik == "derin" and para is None
    assert pt.split_args({"derinlik": "çok"})[2] == "" and pt.split_args({"derinlik": None})[2] == ""   # no valid word = no choice
    assert pt.split_args(None) == ({}, "", "", None)
    assert pt.split_args({"keys": "d", "para_yuzeyi": False}) == ({"keys": "d"}, "", "", False)   # never reaches the hand
    assert pt.split_args({"para_yuzeyi": True})[3] is True
    assert pt.split_args({"para_yuzeyi": "false"})[3] is None and pt.split_args({"para_yuzeyi": 0})[3] is None   # only a real bool counts
    from core.turn import effort
    assert set(pt.DEPTHS) == set(effort.DEPTH)                         # the same words as the turn's depth
    dd = pt.tool_defs()[0]["function"]["parameters"]["properties"][pt.DERINLIK]
    assert dd["enum"] == list(pt.DEPTHS) and "senin seçimin" in dd["description"].lower()
    assert pt.is_input("mouse") and not pt.is_input("bak")


def test_tool_descriptions_are_facts_not_orders():
    for d in pt.tool_defs()[4:]:
        desc = d["function"]["description"]
        assert not re.search(r"\b(yapmalısın|etmelisin|mutlaka|sakın)\b", desc.lower()), desc


def main() -> int:
    fails = 0
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        try:
            fn()
            print(f"[PASS] {name}")
        except Exception as exc:  # noqa: BLE001
            fails += 1
            traceback.print_exc()
            print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - fails}/{len(tests)} passed")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
