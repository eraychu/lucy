"""Wardrobe (core/wardrobe, slice 6f): outfits are the `*.vrm` files of one folder (readable names from an optional
config), one persisted authority for what she wears, a change is only "done" after a view reports the model loaded
(failure / silence = the previous outfit stays, said honestly), the fact line, her tool, her life-loop act, and the
API + WebSocket flow end to end."""
import json
import os
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="jarvis_wardrobe_"))
MODELS = TMP / "model"
(MODELS / "nested").mkdir(parents=True)
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_MODEL_DIR"] = str(MODELS)
os.environ["JARVIS_WARDROBE_CONFIG"] = str(TMP / "wardrobe.json")
os.environ["JARVIS_WARDROBE_FILE"] = str(TMP / "state.json")
os.environ["JARVIS_BODY_PLACE_FILE"] = str(TMP / "body_place.json")

from core import wardrobe as W  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def make_vrm(path: Path, hips: bool = True, spec: str = "VRMC_vrm") -> None:
    """A minimal GLB: header + JSON chunk (VRM humanoid) + a small BIN chunk. Length fields are exact."""
    hb = {"hips": {"node": 0}} if hips else {"head": {"node": 0}}
    ext = {"VRMC_vrm": {"specVersion": "1.0", "humanoid": {"humanBones": hb}}} if spec == "VRMC_vrm" else \
        {"VRM": {"humanoid": {"humanBones": [{"bone": "hips" if hips else "head", "node": 0}]}}}
    js = json.dumps({"asset": {"version": "2.0"}, "nodes": [{}], "extensions": ext}).encode()
    js += b" " * ((4 - len(js) % 4) % 4)
    binc = b"\0" * 16
    total = 12 + 8 + len(js) + 8 + len(binc)
    path.write_bytes(b"glTF" + struct.pack("<II", 2, total) + struct.pack("<II", len(js), 0x4E4F534A) + js
                     + struct.pack("<II", len(binc), 0x004E4942) + binc)


class Views:
    """The set of live view ids the wardrobe asks (tests replace body_views.view_ids)."""
    ids: list = []


def fresh(cfg: dict | None = None, state: dict | None = None):
    W.reset_for_tests()
    W.install_for_tests(lambda: list(Views.ids))
    Path(os.environ["JARVIS_WARDROBE_FILE"]).unlink(missing_ok=True)
    Path(os.environ["JARVIS_WARDROBE_CONFIG"]).unlink(missing_ok=True)
    if cfg is not None:
        Path(os.environ["JARVIS_WARDROBE_CONFIG"]).write_text(json.dumps(cfg), encoding="utf-8")
    if state is not None:
        Path(os.environ["JARVIS_WARDROBE_FILE"]).write_text(json.dumps(state), encoding="utf-8")
    sent = []
    W.on_change(sent.append)
    return sent


def wardrobe_files():
    for f in MODELS.glob("*.vrm"):
        f.unlink()
    make_vrm(MODELS / "lucy.vrm")
    make_vrm(MODELS / "lucyHome.vrm", spec="VRM")          # a VRM 0.x outfit counts too
    (MODELS / "broken.vrm").write_bytes(b"not a glb at all")
    make_vrm(MODELS / "nohips.vrm", hips=False)
    make_vrm(MODELS / "nested" / "deep.vrm")                # other folders are never looked at
    (MODELS / "readme.txt").write_text("x", encoding="utf-8")
    (MODELS / "trunc.vrm").write_bytes((MODELS / "lucy.vrm").read_bytes()[:-4])   # size does not match the header


def listing():
    sent = fresh({"outfits": {"lucyHome": {"name": "Ev kıyafeti", "about": "evde giydiği rahat takım"}}})
    rows = {r["id"]: r for r in W.list_outfits()}
    check(set(rows) == {"lucy", "lucyHome", "broken", "nohips", "trunc"}, f"only model/*.vrm: {sorted(rows)}")
    check(rows["lucy"]["name"] == "Lucy" and rows["lucyHome"]["name"] == "Ev kıyafeti", "name: config, else the file name")
    check(rows["lucy"]["ok"] and rows["lucyHome"]["ok"], "VRM 1.0 and 0.x both usable")
    check(not rows["broken"]["ok"] and not rows["nohips"]["ok"] and not rows["trunc"]["ok"], "broken files are flagged")
    check("hips" in rows["nohips"]["detail"] and "boyut" in rows["trunc"]["detail"], str((rows["nohips"], rows["trunc"])))
    check(W._pretty("lucy_Spring-dress") == "Lucy Spring dress", W._pretty("lucy_Spring-dress"))
    make_vrm(MODELS / "newOutfit.vrm")                       # adding a file adds an outfit, no code change
    check("newOutfit" in {r["id"] for r in W.list_outfits()}, "a new file is a new outfit")
    check(W._find("Ev kıyafeti")["id"] == "lucyHome" and W._find("lucyhome.vrm")["id"] == "lucyHome", "find by name / file")
    check(W._find("") is None and W._find("yok") is None, "unknown -> None")
    (MODELS / "newOutfit.vrm").unlink()
    check(sent == [], "listing publishes nothing")


def change_flow():
    sent = fresh({"default": "lucy"})
    Views.ids = ["v1", "v2"]
    check(W.current() == "lucy" and W.target() == "lucy", "default outfit")
    res = W.request("nope", "eray_panel")
    check(res["durum"] == "yok" and not res["ok"] and "Lucy" in res["outfits"], f"unknown: {res}")
    res = W.request("broken", "eray_panel")
    check(res["durum"] == "bozuk" and W.current() == "lucy" and not sent, f"broken file refused, nothing sent: {res}")
    check(W.request("lucy")["durum"] == "zaten", "already wearing it")
    res = W.request("lucyHome", "eray_panel")
    check(res["durum"] == "bekliyor" and res["ok"], f"pending, not changed: {res}")
    check(W.current() == "lucy" and W.target() == "lucyHome", "current stays until a view confirms; views load the target")
    check(sent and sent[-1]["type"] == "outfit" and sent[-1]["id"] == "lucyHome" and sent[-1]["pending"]
          and "o=lucyHome" in sent[-1]["url"], f"published to every view: {sent}")
    check("DOĞRULANAMADI" in W.say(res) and "KIYAFET DEĞİŞTİ" not in W.say(res), W.say(res))
    W.report("v1", "lucy", True)   # a stale report (the old outfit) changes nothing
    check(W.current() == "lucy", "stale report ignored")
    W.report("v1", "lucyHome", True)
    check(W.current() == "lucyHome" and W.state()["pending"] is None, "a view loaded it: now she wears it")
    check(W.state()["last"]["id"] == "lucyHome" and W.state()["last"]["kaynak"] == "eray_panel", "who changed it is kept")
    # survives a restart
    W.reset_for_tests()
    W.install_for_tests(lambda: [])
    check(W.current() == "lucyHome", "persisted across restart")
    # the model URL is cache-safe and names a listed file only
    info = W.target_info()
    check(info["id"] == "lucyHome" and info["url"].startswith("/model.vrm?o=lucyHome&v=") and not info["pending"], str(info))
    check(W.path_of("lucyHome") and not W.path_of("broken") and not W.path_of("../x") and not W.path_of("deep"),
          "only usable outfits of the folder have a path")


def failure_and_fallback():
    sent = fresh({"default": "lucy"})
    Views.ids = ["a", "b"]
    W.request("lucyHome", "kendi")
    W.report("a", "lucyHome", False, "Failed to fetch")
    check(W.state()["pending"] is not None and W.target() == "lucyHome", "one view failed, another may still load it")
    W.report("b", "lucyHome", False, "decode error")
    st = W.state()
    check(st["pending"] is None and st["current"] == "lucy" and st["error"]["id"] == "lucyHome", f"all failed: {st}")
    check(sent[-1]["id"] == "lucy" and not sent[-1]["pending"], f"views are told to go back: {sent[-1]}")
    check("önceki kıyafet kaldı" in W.say({"durum": "geri_alindi", "detail": "önceki kıyafet kaldı"}), "honest text")
    line = W.fact_line()
    check("Son denemende" in line and "Ev" not in line.split("Son denemende")[0].split("Gardırobunda")[0], line)
    # a success by one view wins over another view's failure
    W.request("lucyHome", "kendi")
    W.report("a", "lucyHome", False, "gpu")
    W.report("b", "lucyHome", True)
    check(W.current() == "lucyHome" and W.state()["error"] is None, "one loaded: committed")
    # silence: views existed but nobody answered in time -> taken back
    fresh({"default": "lucy"})
    Views.ids = ["a"]
    W.request("lucyHome", "kendi")
    t0 = time.time()
    W.tick(t0 + 5)
    check(W.state()["pending"] is not None, "still waiting")
    W.tick(t0 + W.CONFIRM_SN + 5)
    check(W.state()["pending"] is None and W.current() == "lucy" and "zamanında" in W.state()["error"]["reason"],
          "nobody answered: previous outfit kept")
    # no view open at all: the change waits and is never taken back by the clock
    fresh({"default": "lucy"})
    Views.ids = []
    res = W.request("lucyHome", "kendi")
    W.tick(time.time() + 10 * W.CONFIRM_SN)
    check(res["durum"] == "bekliyor" and "açık bir görünüm yok" in res["detail"] and W.state()["pending"], "waits for a view")
    W.report("late", "lucyHome", True)
    check(W.current() == "lucyHome", "a page that opens later loads it and confirms")
    # her current file disappears: honest fallback, no crash
    (MODELS / "lucyHome.vrm").rename(MODELS / "lucyHome.vrm.bak")
    try:
        check(W.current() == "lucy" and W.state()["error"]["id"] == "lucyHome", f"missing file falls back: {W.state()}")
    finally:
        (MODELS / "lucyHome.vrm.bak").rename(MODELS / "lucyHome.vrm")
    # a restart in the middle of a change: pending is re-offered, confirmed by the views
    fresh({"default": "lucy"}, {"cur": "lucy", "seq": 3, "pending": {"id": "lucyHome", "prev": "lucy"}})
    check(W.current() == "lucy" and W.target() == "lucyHome", "pending survives a restart")
    W.report("v", "lucyHome", True)
    check(W.current() == "lucyHome", "confirmed after restart")


def waiting_tool_call():
    """`request(wait=...)` from a worker thread returns `degisti` only when a view reports."""
    fresh({"default": "lucy"})
    Views.ids = ["v"]
    out = {}
    th = threading.Thread(target=lambda: out.update(W.request("lucyHome", "sohbet", 10.0)))
    th.start()
    time.sleep(0.4)
    check(th.is_alive() and not out, "the call waits for the view")
    W.report("v", "lucyHome", True)
    th.join(5)
    check(out.get("durum") == "degisti" and "KIYAFET DEĞİŞTİ" in W.say(out), f"confirmed: {out}")
    fresh({"default": "lucy"})
    Views.ids = ["v"]
    out = {}
    th = threading.Thread(target=lambda: out.update(W.request("lucyHome", "sohbet", 10.0)))
    th.start()
    time.sleep(0.3)
    W.report("v", "lucyHome", False, "boom")
    th.join(5)
    check(out.get("durum") == "geri_alindi" and not out["ok"] and W.current() == "lucy", f"failed view: {out}")


def facts_and_self_knowledge():
    fresh({"outfits": {"lucyHome": {"name": "Ev kıyafeti", "about": "rahat"}}, "default": "lucy"})
    Views.ids = ["v"]
    line = W.fact_line()
    check("«Lucy»" in line and "Ev kıyafeti" in line and "kendin değiştirebilirsin" in line, line)
    check("gece" not in line and "saat" not in line.replace("saat ya da", "x") or "kural ya da saat yok" in line,
          "no schedule / rule is suggested")
    W.request("lucyHome", "sohbet")
    check("geçmeye başladın" in W.fact_line(), "pending is a fact too")
    W.report("v", "lucyHome", True)
    line = W.fact_line(time.time() + 600)
    check("«Ev kıyafeti»" in line and "kendi kararınla" in line and "10 dk önce" in line, line)
    W.request("lucy", "eray_panel")
    W.report("v", "lucy", True)
    check("Eray panelden seçerek" in W.fact_line(), W.fact_line())
    from core import self_knowledge as SK

    check(any("Gardırobunda" in x for x in SK.facts()), "self_knowledge.facts joins the wardrobe line")
    check(any("Gardırobunda" in x for x in SK.prompt_lines()), "and the prompt block")
    # one usable outfit: nothing to know, no line
    for f in ("lucyHome",):
        (MODELS / f"{f}.vrm").rename(MODELS / f"{f}.vrm.bak")
    try:
        check(W.fact_line().count("Gardırobunda") == 0, "no choice, no wardrobe line")
    finally:
        (MODELS / "lucyHome.vrm.bak").rename(MODELS / "lucyHome.vrm")


def tool_and_act():
    from core.arac import gardirop, kayit

    fresh({"default": "lucy"})
    Views.ids = ["v"]
    art = kayit.get("change_outfit")
    check(art is not None and art.etki == "gezinme" and "beyin" in art.kanallar, "registered, effect gezinme (no approval)")
    from core.redline import effects

    check(effects.of("change_outfit", {}) == "gezinme", "red line classifies it as a reversible visible effect")
    check("Gardırobun" in gardirop._degistir({}, None) and "«Lucy» (şu an giyiyorsun)" in gardirop._degistir({}, None),
          "no argument lists the wardrobe")
    res = {}
    th = threading.Thread(target=lambda: res.setdefault("t", gardirop._degistir({"outfit": "lucyHome"}, None)))
    th.start()
    time.sleep(0.4)
    W.report("v", "lucyHome", True)
    th.join(5)
    check("KIYAFET DEĞİŞTİ" in res["t"], res)
    check("OLMADI" in gardirop._degistir({"outfit": "yok"}, None), "unknown outfit is an honest failure")
    # her life-loop act
    from core.mind import self_act

    class K:
        tur = "giy"
        kiyafet = "lucy"
        alan = None
        neden = "canım istedi"

    class An:
        olaylar = ()

    box = {}
    th = threading.Thread(target=lambda: box.setdefault("r", self_act.yurut(K(), An())))
    th.start()
    time.sleep(0.4)
    W.report("v", "lucy", True)
    th.join(5)
    check(box["r"]["durum"] == "yapildi" and W.current() == "lucy", f"her own act: {box}")
    K.kiyafet = ""
    check(self_act.yurut(K(), An())["durum"] == "olmadi", "no outfit named: nothing done")
    check(W.state()["last"]["kaynak"] == "kendi", "recorded as her own decision")


def api_and_ws():
    from fastapi.testclient import TestClient

    import server

    fresh({"default": "lucy"})
    server._wardrobe.on_change(server._posture_broadcast)   # fresh() cleared the listeners
    W.install_for_tests(None)                               # the real views (body_views) answer here
    with TestClient(server.app) as c:
        r = c.get("/api/wardrobe").json()
        check(r["current"] == "lucy" and {o["id"] for o in r["outfits"]} >= {"lucy", "lucyHome"}, str(r)[:200])
        now = c.get("/api/wardrobe/now").json()
        check(now["id"] == "lucy" and now["url"].startswith("/model.vrm?o=lucy"), str(now))
        v = c.get(now["url"])
        check(v.status_code == 200 and "max-age" in v.headers["cache-control"] and v.content[:4] == b"glTF", "outfit file served")
        check(c.get("/model.vrm?o=broken").status_code == 404 and c.get("/model.vrm?o=..%2Flucy").status_code == 404,
              "only listed, usable outfits are served")
        bare = c.get("/model.vrm")
        check(bare.status_code == 200 and bare.headers["cache-control"] == "no-cache", "bare URL: what she wears, never cached")
        check(c.post("/api/wardrobe", json={}).status_code == 400, "id required")
        with c.websocket_connect("/ws") as ws1, c.websocket_connect("/ws") as ws2:
            seen = {}
            for name, ws in (("1", ws1), ("2", ws2)):   # greeting: state, emotion, lucy_state, ..., outfit
                for _ in range(8):
                    m = ws.receive_json()
                    if m.get("type") == "outfit":
                        seen[name] = m
                        break
            check(seen["1"]["id"] == "lucy" and seen["2"]["id"] == "lucy", "a new page is told what she wears")
            ws1.send_json({"type": "view", "kind": "pc", "visible": True})
            ws2.send_json({"type": "view", "kind": "masaustu", "visible": True})
            time.sleep(0.3)
            out = {}
            th = threading.Thread(target=lambda: out.update(c.post("/api/wardrobe", json={"id": "lucyHome"}).json()))
            th.start()
            for ws in (ws1, ws2):                       # both views are told the same thing
                for _ in range(10):
                    m = ws.receive_json()
                    if m.get("type") == "outfit":
                        check(m["id"] == "lucyHome" and m["pending"], f"outfit broadcast: {m}")
                        break
                else:
                    check(False, "no outfit message")
            check(W.current() == "lucy", "not changed before a view reports")
            ws2.send_json({"type": "outfit_state", "id": "lucyHome", "ok": True})   # the desktop window loaded it
            th.join(8)
            check(out.get("durum") == "degisti" and out.get("ok") and "KIYAFET DEĞİŞTİ" in out["say"], str(out))
            check(c.get("/api/wardrobe").json()["current"] == "lucyHome", "state API shows it")
            # a failing view reports: honest revert + every view sent back
            th = threading.Thread(target=lambda: out.update(c.post("/api/wardrobe", json={"id": "lucy"}).json()))
            th.start()
            for ws in (ws1, ws2):
                for _ in range(10):
                    if ws.receive_json().get("type") == "outfit":
                        break
            ws1.send_json({"type": "outfit_state", "id": "lucy", "ok": False, "err": "decode"})
            ws2.send_json({"type": "outfit_state", "id": "lucy", "ok": False, "err": "decode"})
            th.join(8)
            check(out.get("durum") == "geri_alindi" and W.current() == "lucyHome", f"failure: previous outfit kept: {out}")
            back = None
            for _ in range(10):
                m = ws1.receive_json()
                if m.get("type") == "outfit" and not m["pending"] and m["id"] == "lucyHome":
                    back = m
                    break
            check(back is not None, "views told to go back to the kept outfit")


def front_end_contract():
    js = (ROOT / "frontend" / "js" / "avatar.js").read_text(encoding="utf-8")
    check("/api/wardrobe/now" in js and "outfit_state" in js and "location.reload()" in js, "avatar.js: resolve, report, reload")
    st = (ROOT / "frontend" / "js" / "pc_settings.js").read_text(encoding="utf-8")
    check("/api/wardrobe" in st and "data-outfit" in st, "Ayarlar has the picker")


def main():
    wardrobe_files()
    listing()
    wardrobe_files()
    change_flow()
    failure_and_fallback()
    waiting_tool_call()
    facts_and_self_knowledge()
    tool_and_act()
    api_and_ws()
    front_end_contract()
    print(f"GARDIROP TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
