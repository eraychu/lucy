"""gesture_catalog: Lucy learns what her own body's clips REALLY show (by looking, not by naming).

For every clip of the animation pack (the ones the avatar maps to actions through `ACTION_CLIPS`/`CLIPS` in
`frontend/js/avatar.js`, plus every unmapped clip in the pack) this tool

  1. renders the clip on Lucy's VRM OFF-SCREEN (headless Chromium + `frontend/tools/clip_render.html`, served by a tiny
     private static server on 127.0.0.1; Lucy's live window, server and state are never touched) and captures evenly
     spaced frames into one contact sheet;
  2. asks the vision model (purpose `vision`) what the body actually does, what it reads as, whether it fits a quiet
     moment at a desk, how intense it is, which of the runtime's emotion labels it suits, and whether the current
     NAME(s) of the clip match what it shows;
  3. writes `config/gesture_catalog.json` keyed by clip, with the clip's content hash, so `core/mind/gesture_catalog.py`
     treats a replaced or edited clip as stale. Reruns are free for unchanged clips (cache = the catalogue itself).

Re-run on a new animation pack with one command:    python tools/gesture_catalog.py
Options:  --force (ignore the cache)   --only SUBSTR (clip key or id contains)   --mapped-only   --no-vision (sheets only)
          --summary (print the existing catalogue)   --budget USD (default 3.0)   --sheets-dir DIR
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.mind import gesture_catalog as gc  # noqa: E402

OUT = gc.CATALOG_PATH
SHEETS = ROOT / "data" / "gesture_sheets"
PRICE_IN, PRICE_OUT = 3.0 / 1e6, 15.0 / 1e6      # USD per token (Sonnet class), for the budget guard only
FRAMES, FRAMES_LONG, LONG_S = 6, 8, 6.0

EMOTION_MEANING = {
    "happy": "mutlu / neşeli", "sad": "üzgün / hüzünlü", "angry": "kızgın / sinirli", "surprised": "şaşkın",
    "relaxed": "sakin / rahat / rahatlamış", "shy": "utangaç / mahcup", "smug": "kendinden emin / kurnaz / küstah",
    "neutral": "nötr / belirli bir duygu yok",
}

PROMPT = """Bu görsel, 3B bir karakterin (Lucy, Windows masaüstünde Eray'la birlikte yaşayan bir arkadaş) AYNI hareket \
klibinin {n} karesidir: zaman sırasıyla soldan sağa, her karenin sol üstünde klibin saniyesi yazıyor. Klibin süresi \
{dur:.1f} sn. Kamera sabit, tam boy; yatay kayma çıkarılmış, yükseklik değişimi gerçektir.

Hareketi ADINA göre değil GÖRDÜĞÜNE göre anlat; önce kendi gözlemini yap, adlara en son bak. Hangi uzuvlar, hangi \
yön, ne kadar enerji, ne kadar sürüyor, izleyen bir insan bunu neyle ilişkilendirir. Emin olmadığın şeyi uydurma.

Klip kodda şu ad(lar)la çağrılıyor (yalnız son adımdaki karşılaştırma için): {names}.
Çalışma masasında sessiz bir an: Lucy ekranın içinde, Eray bilgisayar başında çalışıyor.

Yalnız şu JSON'u döndür (başka metin yok):
{{
 "does": "Türkçe, 1-2 düz cümle: gerçekte ne yapıyor (ör. 'iki elini beline koyup başını iki yana sallıyor; sabırsız/azarlayan bir duruş')",
 "short": "Türkçe, en çok 10 kelime, gerçek hareketin özeti (ör. 'ellerini beline koyup başını sallar')",
 "you_did": "Türkçe, en çok 10 kelime, Lucy'nin kendi geçmiş hareketi olarak 2. tekil şahıs (ör. 'başını yana çevirip omuz silktin')",
 "quiet_desk": "evet veya hayır: sessiz bir masa anında, Eray'ı rahatsız etmeden küçük bir hareket olarak yakışır mı",
 "feelings": ["bu hareketin ifade edebileceği 1-3 baskın his, serbest Türkçe"],
 "intensity": "düşük | orta | yüksek",
 "kind": "jest (yerinde, küçük/orta üst-beden hareketi) | abartili (takla, dans, zıplama gibi büyük hareket) | durus (oturma, yatma, yürüme, koşma gibi duruş/yer değiştirme)",
 "names": {{ {names_json} }},
 "emotion_fit": {{ {emo_json} }}
}}
"names": her ad için {{"match": "uyuyor" veya "uymuyor", "why": "kısa Türkçe gerekçe"}}.
"emotion_fit": her etiket için 0.0-1.0 ve KATI ol: izleyen biri hareketi gerçekten o hissin ifadesi olarak okuyorsa \
0.7-1.0; olabilir ama zorlama ise 0.3-0.5; aksi halde 0. Çoğu klip yalnız 1-3 hisse uyar, hepsine yüksek puan verme. \
"neutral" yalnız belirli bir his taşımayan sıradan küçük hareketlerde (ör. başını sallamak) yüksek olsun; açıkça \
öfke/utanç/üzüntü/neşe taşıyan harekette düşük olsun. Neredeyse hiç kıpırdamayan klibe hiçbir etikette 0.3'ten fazla \
verme. Etiketler: {emo_help}.
"kind": "durus" yalnız vücudun duruşu ya da yeri gerçekten değişiyorsa (oturma, yatma, kalkma, yürüme, koşma); \
neredeyse hiç kıpırdamayan klip "jest" sayılır.
"""


# ----------------------------------------------------------------------------- rendering

def render_sheets(keys: list[str], port: int, log=print) -> dict[str, tuple[bytes, float]]:
    """key -> (JPEG contact sheet, clip duration). Headless Chromium against a private static server."""
    from tools.anim_probe import default_model, make_server

    from playwright.sync_api import sync_playwright

    srv = make_server(ROOT / "frontend", default_model(ROOT), port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    out: dict[str, tuple[bytes, float]] = {}
    try:
        with sync_playwright() as p:
            flags = ["--use-angle=d3d11", "--enable-gpu", "--ignore-gpu-blocklist"]
            browser = p.chromium.launch(headless=True, args=flags)
            page = browser.new_page(viewport={"width": 400, "height": 400})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)[:300]))
            page.goto(f"http://127.0.0.1:{port}/static/tools/clip_render.html", wait_until="domcontentloaded",
                      timeout=60000)
            page.wait_for_function("window.__clip && window.__clip.ready", timeout=60000)
            for i, key in enumerate(keys, 1):
                r = page.evaluate("k => window.__clip.load(k)", key)
                if not r.get("ok"):
                    log(f"  [{i}/{len(keys)}] {key}: {r.get('error')}")
                    continue
                n = FRAMES_LONG if r["duration"] > LONG_S else FRAMES
                fracs = [round(0.04 + 0.92 * j / (n - 1), 3) for j in range(n)]
                data = page.evaluate("f => window.__clip.sheet(f)", fracs)
                out[key] = (base64.b64decode(data.split(",", 1)[1]), float(r["duration"]))
            browser.close()
            if errors:
                log(f"  page errors: {errors[:3]}")
    finally:
        srv.shutdown()
        srv.server_close()
    return out


# ----------------------------------------------------------------------------- vision

def _parse_json(text: str) -> dict | None:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _clean(d: dict, ids: list[str]) -> dict | None:
    """Validate the model's JSON into the catalogue entry fields (None when unusable)."""
    if not isinstance(d.get("does"), str) or not d["does"].strip():
        return None
    fit_raw = d.get("emotion_fit") if isinstance(d.get("emotion_fit"), dict) else {}
    fit = {}
    for e in gc.EMOTIONS:
        try:
            fit[e] = round(max(0.0, min(1.0, float(fit_raw.get(e, 0.0)))), 2)
        except (TypeError, ValueError):
            fit[e] = 0.0
    k = str(d.get("kind") or "jest").lower()
    kind = "abartili" if k.startswith("abart") else "durus" if k.startswith(("duru", "dur")) else "jest"
    inten = str(d.get("intensity") or "orta").lower()
    inten = "düşük" if inten.startswith(("düş", "dus")) else "yüksek" if inten.startswith("yük") else "orta"
    names = {}
    for aid in ids:
        v = (d.get("names") or {}).get(aid) if isinstance(d.get("names"), dict) else None
        v = v if isinstance(v, dict) else {}
        m = "uymuyor" if str(v.get("match", "")).lower().startswith("uymuyor") else "uyuyor"
        names[aid] = {"match": m, "why": str(v.get("why") or "")[:200]}
    feelings = d.get("feelings") if isinstance(d.get("feelings"), list) else []
    return {
        "does": d["does"].strip()[:400],
        "short": str(d.get("short") or "").strip()[:120],
        "you_did": str(d.get("you_did") or "").strip()[:120],
        "quiet_desk": str(d.get("quiet_desk") or "").lower().startswith("evet"),
        "feelings": [str(x)[:40] for x in feelings[:3]],
        "intensity": inten,
        "kind": kind,
        "names": names,
        "fit": fit,
    }


class Spend:
    def __init__(self, budget: float):
        self.budget, self.usd, self.calls = budget, 0.0, 0
        self._lock = threading.Lock()

    def add(self, usage) -> None:
        pt = int(getattr(usage, "prompt_tokens", 0) or 0)
        ct = int(getattr(usage, "completion_tokens", 0) or 0)
        with self._lock:
            self.usd += pt * PRICE_IN + ct * PRICE_OUT
            self.calls += 1

    def over(self) -> bool:
        return self.usd >= self.budget


def describe(sheet: bytes, dur: float, ids: list[str], key: str, n_frames: int, spend: Spend) -> tuple[dict | None, str]:
    from core import llm_gateway

    names = ", ".join(f"{a}" for a in ids) or "(hiçbir eylem adına bağlı değil; dosya: " + key.rsplit("/", 1)[-1] + ")"
    prompt = PROMPT.format(
        n=n_frames, dur=dur, names=names,
        names_json=", ".join(f'"{a}": {{"match": "...", "why": "..."}}' for a in ids),
        emo_json=", ".join(f'"{e}": 0.0' for e in gc.EMOTIONS),
        emo_help="; ".join(f"{e} = {m}" for e, m in EMOTION_MEANING.items()))
    b64 = base64.b64encode(sheet).decode("ascii")
    last = ""
    for _ in range(2):
        if spend.over():
            return None, "budget reached"
        try:
            resp = llm_gateway.create("vision", max_tokens=900, messages=[{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]}])
        except Exception as exc:  # noqa: BLE001 — report and move on; the clip stays undescribed (= unused)
            last = f"{type(exc).__name__}: {str(exc)[:100]}"
            continue
        spend.add(getattr(resp, "usage", None))
        text = resp.choices[0].message.content or ""
        ent = _parse_json(text)
        ent = _clean(ent, ids) if ent else None
        if ent:
            ent["model"] = str(getattr(resp, "model", "") or "")
            return ent, ""
        last = "unparseable answer"
    return None, last


# ----------------------------------------------------------------------------- build

def build(args) -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    hashes = gc.pack_clip_hashes()
    mapping = gc.frontend_map()                       # action id -> clip key (what the avatar can play)
    by_clip: dict[str, list[str]] = {}
    for aid, ck in mapping.items():
        by_clip.setdefault(ck, []).append(aid)
    broken = sorted(aid for aid, ck in mapping.items() if ck not in hashes)
    old = gc.raw_catalog(OUT)
    old_clips = old.get("clips", {}) if old.get("schema") == gc.SCHEMA else {}

    todo: list[str] = []
    for key in sorted(hashes):
        o = old_clips.get(key)
        ids = sorted(by_clip.get(key, []))
        fresh = (o and o.get("hash") == hashes[key] and sorted((o.get("names") or {})) == ids and not args.force)
        if args.only and args.only.lower() not in (key + " " + " ".join(ids)).lower():
            continue
        if args.mapped_only and not ids:
            continue
        if not fresh:
            todo.append(key)
    print(f"{len(hashes)} clips in the pack, {len(mapping)} action ids -> {len(by_clip)} mapped clips; "
          f"{len(todo)} to look at (cache hit: {len(hashes) - len(todo)})")
    if broken:
        print(f"  action ids pointing at clips missing from the pack: {broken}")

    clips = {k: v for k, v in old_clips.items() if k in hashes and v.get("hash") == hashes[k]}
    spend = Spend(args.budget)
    if todo:
        t0 = time.time()
        sheets = render_sheets(todo, args.port)
        print(f"rendered {len(sheets)} contact sheets in {time.time() - t0:.0f}s")
        sdir = Path(args.sheets_dir)
        sdir.mkdir(parents=True, exist_ok=True)
        for key, (jpg, _d) in sheets.items():
            (sdir / (hashes[key] + ".jpg")).write_bytes(jpg)
        if not args.no_vision:
            def job(key: str):
                jpg, dur = sheets[key]
                n = gc_frames(dur)
                ids = sorted(by_clip.get(key, []))
                ent, err = describe(jpg, dur, ids, key, n, spend)
                return key, ids, dur, ent, err

            with ThreadPoolExecutor(max_workers=4) as pool:
                for key, ids, dur, ent, err in pool.map(job, sorted(sheets)):
                    if not ent:
                        print(f"  ! {key}: {err} (left undescribed = not used spontaneously)")
                        clips.pop(key, None)
                        continue
                    clips[key] = {"hash": hashes[key], "duration": round(dur, 2), "file": key.rsplit("/", 1)[-1], **ent}
            print(f"vision: {spend.calls} calls, about ${spend.usd:.2f} (budget ${args.budget:.2f})")
    cat = {
        "schema": gc.SCHEMA,
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "note": "Produced by tools/gesture_catalog.py by rendering each clip on Lucy's model and describing what the "
                "body shows. Entries with `hand_corrected` were fixed afterwards from offline measurements and looked-at "
                "renders (the sparse contact sheet aliases swings / quick turns); a --force rerun replaces them. Otherwise "
                "do not edit by hand; rerun the tool after the pack or the avatar tables change.",
        "emotions": list(gc.EMOTIONS),
        "actions": {aid: ck for aid, ck in sorted(mapping.items()) if ck in hashes},
        "clips": dict(sorted(clips.items())),
    }
    if not args.only or not args.no_vision:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"wrote {OUT.relative_to(ROOT)} ({len(clips)} described clips)")
    summary(cat)
    return 0


def gc_frames(dur: float) -> int:
    return FRAMES_LONG if dur > LONG_S else FRAMES


# ----------------------------------------------------------------------------- summary

def summary(cat: dict | None = None) -> None:
    cat = cat or gc.raw_catalog(OUT)
    clips, actions = cat.get("clips", {}), cat.get("actions", {})
    if not clips:
        print("no catalogue yet")
        return
    rows = []
    for aid, ck in actions.items():
        e = clips.get(ck)
        if not e:
            rows.append((0, aid, ck.rsplit("/", 1)[-1], "?", "-", "(not described)"))
            continue
        nm = (e.get("names") or {}).get(aid) or {}
        mism = nm.get("match") == "uymuyor"
        rows.append((0 if mism else 1, aid, ck.rsplit("/", 1)[-1], "NO " if mism else "ok ",
                     "desk" if e.get("quiet_desk") else "LOUD", e.get("short") or e.get("does", "")))
    rows.sort(key=lambda r: (r[0], r[1]))
    print("\nid -> file | name vs. what it shows | quiet desk? | what the body does")
    for _o, aid, f, m, q, d in rows:
        print(f"{aid:15s} {f[:26]:26s} {m} {q:4s} {str(d)[:90]}")
    mism = [r for r in rows if r[0] == 0 and r[3].strip() == "NO"]
    loud = [r for r in rows if r[4] == "LOUD"]
    unmapped = [k for k in clips if k not in set(actions.values())]
    print(f"\n{len(clips)} clips described ({len(actions)} action ids, {len(unmapped)} clips with no action), "
          f"{len(mism)} names do not match what the clip shows, {len(loud)} action ids unfit for a quiet desk moment")
    for _o, aid, f, _m, _q, d in mism:
        why = (clips[actions[aid]].get("names") or {}).get(aid, {}).get("why", "")
        print(f"  MISMATCH {aid} ({f}): shows: {str(d)[:70]} | {why[:90]}")


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--force", action="store_true", help="ignore the cache, look at every clip again")
    ap.add_argument("--only", default="", help="only clips whose key or action id contains this text")
    ap.add_argument("--mapped-only", action="store_true", help="only clips an action id plays (the runtime's set)")
    ap.add_argument("--no-vision", action="store_true", help="render contact sheets only")
    ap.add_argument("--summary", action="store_true", help="print the existing catalogue and exit")
    ap.add_argument("--budget", type=float, default=3.0, help="stop asking the vision model above this many USD")
    ap.add_argument("--port", type=int, default=8793)
    ap.add_argument("--sheets-dir", default=str(SHEETS))
    args = ap.parse_args(argv)
    if args.summary:
        summary()
        return 0
    return build(args)


if __name__ == "__main__":
    raise SystemExit(main())
