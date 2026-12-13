"""Her own-move tools (`core/arac/hareket.py`, family `hareket`): create (script / raw clip / the guide), try (the body's own
evidence through the real bridge + the ActionLedger), keep (the gesture pool), delete / restore, list; the author can never
be forged; ids outside `own_[a-z0-9_]{1,40}` are refused; the family opens the tools and a turn without it does not carry
them; the registry has no errors; the new walk places (`kenara_cekil`, `ortaya_gel`, `yaklas`) pass the understanding
schema and `move_on_request`. No Lucy, no body, no model, no network: the WS sink is faked, the store lives under a
throw-away JARVIS_DATA_ROOT (never the real `data/`).

    python tests/hareket_tool_test.py"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="lucy_hareket_"))
os.environ["JARVIS_DATA_ROOT"] = str(TMP / "root")          # BEFORE any project import: the store must never see data/
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ.pop("JARVIS_LUCY_MOVES_DIR", None)

import jarvis_bridge  # noqa: E402
from core import tool_result  # noqa: E402
from core.arac import hareket, kayit  # noqa: E402
from core.mind import action_ledger as ledger, gesture_catalog as GC, own_moves as store  # noqa: E402
from core.redline import effects  # noqa: E402
from core.understanding import capabilities as cap  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "moves"
FAILS: list[str] = []
SENT: list[dict] = []
TOOLS = ("create_move", "try_move", "keep_move", "delete_move", "list_moves")


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok ' if cond else 'FAIL'} {name} {'' if cond else str(detail)[:300]}".rstrip())
    if not cond:
        FAILS.append(name)


def fx(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def run(tool: str, **args) -> str:
    return kayit.get(tool).yurut(args, None)


def fresh() -> None:
    shutil.rmtree(store.root(), ignore_errors=True)
    store._COMPILED.clear()
    ledger.reset()
    hareket._TRIED.clear()
    SENT.clear()


def body(mode: str = "done", delay: float = 0.15, reason: str = "zemin yok") -> None:
    """The WS sink: records the action message; `mode` = how the body answers (done / fail / silent / off)."""
    def _send(payload):
        if mode == "off":
            return False
        SENT.append(payload)
        aid = payload["id"]

        def _answer():
            time.sleep(delay)
            if mode == "done":
                ledger.confirm(aid)
            elif mode == "fail":
                ledger.fail(aid, reason)
        threading.Thread(target=_answer, daemon=True).start()
        return True
    jarvis_bridge._send = _send


def test_declaration() -> None:
    d = kayit.topla()
    check("registry has no errors", not d.hatalar, d.hatalar)
    check("five tools declared (<= 6)", len(hareket.ARACLAR) == 5 and {a.ad for a in hareket.ARACLAR} == set(TOOLS))
    for t in TOOLS:
        check(f"{t} registered", kayit.get(t) is not None)
    check("effect class is the lowest tier like the wardrobe (gezinme; the list is okuma)",
          all(effects.of(t, {}) == "gezinme" for t in TOOLS[:4]) and effects.of("list_moves", {}) == "okuma"
          and effects.of("change_outfit", {}) == "gezinme")
    check("none is in the always-visible core", not (set(TOOLS) & set(cap.CORE_TOOLS)))
    check("descriptions stay short", all(len(a.tarif) < 620 for a in hareket.ARACLAR))
    check("all join the family hareket", all(a.aileler == ("hareket",) for a in hareket.ARACLAR))


def test_family() -> None:
    from core.understanding.schema import YETENEKLER, parse

    check("the family exists in the schema and the catalogue", "hareket" in YETENEKLER and "hareket" in cap.CATALOG)
    check("the family carries the five tools and the look at herself (kendime_bak)",
          set(cap.CATALOG["hareket"].araclar) == set(TOOLS) | {"kendime_bak"})

    def anlam(yetenek: str):
        base = {"kime": "lucy", "anlam": "x", "guven": 0.9, "cevap_gerekir": True, "bekleyen_sorular": [],
                "durum_degisikligi": [], "hizli_eylem": [],
                "hedefler": [{"eylem": "uydur", "nesne": "bir selam hareketi", "yetenek": yetenek}]}
        a = parse(json.dumps(base, ensure_ascii=False))
        assert a is not None
        return a

    p = cap.plan_for(anlam("hareket"))
    check("a turn whose goal is the family carries the tools", p is not None and p.lane == "tool" and set(TOOLS) <= set(p.tools or ()),
          p)
    check("the family hint teaches the order and the honesty rule", "create_move" in p.hint and "DOĞRULANDI" in p.hint, p.hint)
    q = cap.plan_for(anlam("web"))
    check("a turn without the family does not carry them", q is not None and not (set(TOOLS) & set(q.tools or ())), q)
    check("the prompt names the family once", cap.prompt_lines().count("hareket=") == 1)


def test_guide() -> None:
    g = run("create_move")
    check("no argument returns the script guide", "lucymove" in g.lower() or "SÖZCÜKLERLE" in g, g[:80])
    check("the guide names the tools of this module", "create_move" in g and "try_move" in g and "keep_move" in g)
    check("the guide stays about 5 KB (base / loop / blend added: A3)", 3000 < len(g) < 5700, len(g))
    check("the guide teaches base, loop and blend with their limits", all(w in g for w in ('"sit"', "until_stopped", "12 sn", "additive")), "")
    h = run("create_move", kilavuz="ham")
    check("kilavuz=ham adds the raw bone guide", len(h) > len(g) + 3000 and "lucyclip/1" in h and "Euler" in h, len(h))
    check("the guide creates nothing", store.list() == [])


def test_create() -> None:
    fresh()
    wave = fx("script_wave")
    r = run("create_move", script=wave)
    check("a script compiles and saves a DRAFT", r.startswith("TASLAK KAYDEDİLDİ: own_script_wave r1"), r[:200])
    d = store.draft("own_script_wave")
    check("draft author is lucy, nothing kept", d is not None and d["author"] == "lucy" and store.get("own_script_wave") is None)
    check("the result says what it does in words (per key moment)", "Ne yapıyor" in r and " sn: sağ el" in r, r)
    check("the facts name where the hand is and whether it covers the face (from the front)",
          "baş merkezinden" in r and "önden bakınca" in r and "Hız (en hızlı uzuvlar)" in r, r)
    check("the result says it is not in the pool yet", "DEĞİL" in r and "keep_move" in r)
    check("a draft is not in the gesture catalogue", "own_script_wave" not in GC.current())
    check("an ok result classifies ok", tool_result.is_ok(r, "create_move"))
    # the same id again = a new draft revision (edit)
    r2 = run("create_move", script=json.dumps(wave))
    check("creating again with the same id makes revision 2 (a JSON string is accepted)", "own_script_wave r2" in r2, r2[:120])
    check("the store holds the new draft", store.draft("own_script_wave")["rev"] == 2)
    # raw clip (escape hatch)
    r3 = run("create_move", clip=fx("own_test_wave"))
    check("a raw lucyclip saves as a draft too", r3.startswith("TASLAK KAYDEDİLDİ: own_test_wave r1"), r3[:200])
    # the compiler's notes reach her
    thinking = fx("script_think")
    r4 = run("create_move", script=thinking)
    check("a second script saves", r4.startswith("TASLAK KAYDEDİLDİ"), r4[:200])


def test_broken() -> None:
    fresh()
    r = run("create_move", script={"schema": "lucymove/1", "id": "own_bad", "title": "boş", "steps": []})
    check("a broken script returns Turkish errors and says nothing was saved", r.startswith("HATA") and "kaydedilmedi" in r, r)
    check("no draft was written", store.draft("own_bad") is None and store.list() == [])
    check("an error result classifies as an error", not tool_result.is_ok(r, "create_move"))
    r = run("create_move", script="{not json")
    check("a non-JSON script text is refused", r.startswith("HATA") and "JSON" in r, r)
    r = run("create_move", script={"id": "own_x"}, clip={"id": "own_x"})
    check("script and clip together are refused", r.startswith("HATA"), r)
    r = run("create_move", clip={"schema": "lucyclip/1", "id": "own_bad2", "duration_s": 99})
    check("a bad raw clip comes back with errors, no draft", r.startswith("HATA") and store.draft("own_bad2") is None, r)


def test_ids_and_author() -> None:
    fresh()
    wave = fx("script_wave")
    for bad in ("Own_X", "x", "own_" + "a" * 41, "own_a/../b", "own_çok", "own_a.b", "../own_x", "own_"):
        r = run("create_move", script={**wave, "id": bad})
        check(f"create refuses id {bad!r}", r.startswith("HATA") and not store.list(), r[:120])
        for t in ("try_move", "keep_move", "delete_move"):
            check(f"{t} refuses id {bad!r}", run(t, id=bad).startswith("HATA"))
    check("nothing was written for any bad id", store.list() == [] and not list((store.root() / "_trash").iterdir()))
    for forged in ("eray", "import", "lucy ", "LUCY"):
        clip = {**fx("own_test_wave"), "author": forged}
        res = run("create_move", clip=clip)
        d = store.draft("own_test_wave")
        check(f"author {forged!r} in the clip cannot be forged", res.startswith("TASLAK") and d["author"] == "lucy", (res[:100], d))
        fresh()
    r = run("create_move", script={**wave, "author": "eray"})
    check("an author field in a script cannot be forged either", store.draft("own_script_wave")["author"] == "lucy", r[:100])
    check("the tool has no author argument", all("author" not in json.dumps(a.sema) for a in hareket.ARACLAR))


def test_try() -> None:
    fresh()
    run("create_move", script=fx("script_wave"))
    cid = "own_script_wave"
    body("done")
    r = run("try_move", id=cid)
    check("the body's report -> OYNADI (DOĞRULANDI)", r.startswith("OYNADI (DOĞRULANDI)") and "r1" in r and "taslak" in r, r)
    check("the draft was sent by its explicit revision (the clip url carries it)", SENT and SENT[-1]["id"] == cid
          and SENT[-1]["params"].get("clip") == f"lucyclip:{cid}@1" and SENT[-1]["params"].get("layer") == "upper", SENT)
    check("a verified result classifies ok and carries the stamp", tool_result.verified(r, "try_move"))
    # failure reported by the body
    body("fail", reason="klip bulunamadı")
    r = run("try_move", id=cid)
    check("the body's failure -> BAŞARISIZ with its reason", r.startswith("BAŞARISIZ — oynamadı") and "klip bulunamadı" in r, r)
    check("a failure classifies as an error", not tool_result.is_ok(r, "try_move"))
    # silence: bounded wait, honest "unknown"
    body("silent")
    with patch.object(hareket, "WAIT_MAX_S", 0.5):
        t0 = time.time()
        r = run("try_move", id=cid)
        dt = time.time() - t0
    check("silence -> DOĞRULANAMADI (never 'played'), within the bound", r.startswith("DOĞRULANAMADI") and "bilinmiyor" in r and dt < 3.0,
          (r, dt))
    check("an unverified result classifies as unverified", tool_result.classify(r).status == "unverified")
    # body off / no connection: the real bridge refuses
    body("off")
    SENT.clear()
    r = run("try_move", id=cid)
    check("body off -> BAŞARISIZ, says the body is not connected", r.startswith("BAŞARISIZ — oynamadı") and "beden bağlantısı yok" in r, r)
    check("body off sent nothing", not SENT)
    check("the refusal is in the ledger as not done", any("beden bağlantısı yok" in x for x in ledger.snapshot()["failed"]))
    # unknown / trashed
    check("an unknown move is an error", run("try_move", id="own_nope").startswith("HATA"))
    check("an unknown revision is an error", run("try_move", id=cid, rev=9).startswith("HATA"))
    check("a bad rev is an error", run("try_move", id=cid, rev="x").startswith("HATA"))
    # a stale old confirm must not count for a new send
    body("silent")
    ledger.pending(cid)
    ledger.confirm(cid)           # an older, finished play of the same id
    time.sleep(0.06)              # (the Windows clock ticks in ~16 ms steps)
    with patch.object(hareket, "WAIT_MAX_S", 0.4):
        r = run("try_move", id=cid)
    check("an older confirm of the same id is not taken as this one's evidence", r.startswith("DOĞRULANAMADI"), r)
    # a kept move plays by its latest kept revision
    body("done")
    check("keep ok", run("keep_move", id=cid).startswith("SAKLANDI"))
    r = run("try_move", id=cid)
    check("a kept move plays too ('saklı')", r.startswith("OYNADI") and "saklı" in r, r)
    # a draft newer than the kept one is the default
    run("create_move", script=fx("script_wave"))
    r = run("try_move", id=cid)
    check("with a newer draft the draft is the default", r.startswith("OYNADI") and "r2" in r and "taslak" in r, r)
    r = run("try_move", id=cid, rev=1)
    check("rev=1 plays the kept revision", r.startswith("OYNADI") and "r1" in r and "saklı" in r, r)


def test_keep_delete_list() -> None:
    fresh()
    body("done")
    cid = "own_script_wave"
    check("list on an empty library says so", "Henüz hiç hareketin yok" in run("list_moves"))
    check("keep without a draft is an error", run("keep_move", id=cid).startswith("HATA"))
    run("create_move", script=fx("script_wave"))
    lst = run("list_moves")
    check("list shows the draft", cid in lst and "taslak" in lst and "0 saklı" in lst, lst)
    r = run("keep_move", id=cid)
    check("keep says it entered the pool and that it was never played", r.startswith("SAKLANDI") and "havuzunda" in r and "doğrulamadın" in r, r)
    check("a kept move is in the gesture catalogue", cid in GC.current(), list(GC.current())[:5])
    check("a move without quiet_desk is not picked on her own, and the result says so",
          cid not in GC.spontaneous_pool() and "kendiliğinden seçilmez" in r, r)
    check("list shows it kept", "saklı" in run("list_moves") and "1 saklı" in run("list_moves"))
    # played first, then kept: no warning
    run("create_move", script=fx("script_wave"))
    run("try_move", id=cid)
    r = run("keep_move", id=cid)
    check("a played revision is kept without the warning", r.startswith("SAKLANDI") and "doğrulamadın" not in r, r)
    # a quiet desk jest enters her own-time pool
    quiet = fx("script_wave")
    quiet["meaning"] = {**quiet["meaning"], "quiet_desk": True, "kind": "jest"}
    run("create_move", script=quiet)
    r = run("keep_move", id=cid)
    check("quiet_desk + jest: kept into her own-time pool", cid in GC.spontaneous_pool() and "kendi zamanında ve Eray" in r, r)
    # delete -> trash, restorable
    r = run("delete_move", id=cid)
    check("delete says trash + restorable", r.startswith("ÇÖPE ATILDI") and "geri" in r, r)
    check("a deleted move is gone from the catalogue and the list", cid not in GC.current() and store.list() == [])
    check("delete again is an error", run("delete_move", id=cid).startswith("HATA"))
    check("a deleted move cannot be tried", run("try_move", id=cid).startswith("HATA"))
    r = run("delete_move", id=cid, restore=True)
    check("restore brings it back", r.startswith("GERİ GELDİ") and cid in GC.current() and store.get(cid) is not None, r)
    check("restore with nothing in the trash is an error", run("delete_move", id="own_zzz", restore=True).startswith("HATA"))
    # a revision number is never reused after delete + restore + new draft
    r = run("create_move", script=fx("script_wave"))
    check("a new draft after restore gets a fresh revision", "own_script_wave r4" in r, r[:120])


def test_walk_places() -> None:
    from core.mind import initiative
    from core.understanding.schema import GIT_HEDEFLERI, parse

    for p in ("kenara_cekil", "ortaya_gel", "yaklas"):
        check(f"{p} is a valid `git` target in the understanding schema", p in GIT_HEDEFLERI)
        raw = {"kime": "lucy", "anlam": "x", "guven": 0.9, "cevap_gerekir": True, "bekleyen_sorular": [],
               "durum_degisikligi": [], "hedefler": [], "hizli_eylem": [{"ad": "git", "nesne": p}]}
        a = parse(json.dumps(raw))
        check(f"{p} parses as hizli_eylem git", a is not None and a.hizli_eylem and a.hizli_eylem[0].nesne == p)
        calls: list = []
        with patch.object(initiative, "_yuru", lambda h, k: calls.append((h, k)) or (True, "ok")), \
                patch.object(initiative, "_ret_istegi", lambda: (0.0, "")):
            ok, _ = initiative.move_on_request(p)
        check(f"{p} runs through the walking authority with kaynak 'istek'", ok and calls == [(p, "istek")], calls)
    raw = {"kime": "lucy", "anlam": "x", "guven": 0.9, "cevap_gerekir": True, "bekleyen_sorular": [],
           "durum_degisikligi": [], "hedefler": [], "hizli_eylem": [{"ad": "git", "nesne": "imlece_git"}]}
    check("the cursor chase is not an asked place", parse(json.dumps(raw)) is None)
    check("an unknown place is still refused", initiative.move_on_request("zzz")[0] is False)
    check("the old places still work", "sol_ekran" in GIT_HEDEFLERI and initiative._GIT_EKRAN["sol_ekran"] == "sol")


def test_fact_line() -> None:
    from core import self_knowledge as SK

    fresh()
    f = SK._hareket_satiri()
    check("a fact line about her own moves, none kept", "hareket uydurabilirsin" in f and "0 saklı" in f and "DOĞRULANDI" in f, f)
    run("create_move", script=fx("script_wave"))
    check("a draft is counted separately", "0 saklı hareketin var, 1 taslak" in SK._hareket_satiri(), SK._hareket_satiri())
    run("keep_move", id="own_script_wave")
    check("the kept count follows the library", "1 saklı" in SK._hareket_satiri() and "taslak" not in SK._hareket_satiri())
    check("the line is in her facts", any("hareket uydurabilirsin" in x for x in SK.facts(kod=False)))
    check("the line stays short", len(f) < 330, len(f))


def main() -> int:
    for fn in (test_declaration, test_family, test_guide, test_create, test_broken, test_ids_and_author, test_try,
               test_keep_delete_list, test_walk_places, test_fact_line):
        print(fn.__name__)
        fn()
    print(f"\n{len(FAILS)} failure(s)" if FAILS else "\nall ok")
    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
