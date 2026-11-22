"""Canlılık metrikleri: Lucy'nin GERÇEK konuşmaları ne kadar "bot" kokuyor? (Röntgen Adım 0)

Üretim sohbet geçmişini (`memory/jarvis.db`, `messages`) SALT-OKUNUR açar; LLM/ağ yok, hiçbir şey yazmaz
(yalnız rapor `logs/eval/liveliness_<zaman>.json`). Her sürümden sonra çalıştırılır; bir öncekiyle
karşılaştırılır. Okların yönü metriğin "iyi" yönüne göredir.

Ölçülenler (Lucy satırları penceresi, varsayılan son 200):
    opener_diversity   farklı ilk kelime / satır            ↑ iyi
    top_opener_share   en sık ilk kelimenin payı            ↓ iyi
    question_end_rate  "?" ile biten satır oranı            ↓ iyi (refleks soru)
    tag_rate           [anim]/[ifade]/[pause]… içeren oran  ↓ iyi (etiket kalıbı)
    pet_name_rate      "canım/bebeğim…" içeren oran         ↓ iyi (aşırı hitap)
    exact_repeat_rate  pencerede birebir tekrar oranı       ↓ iyi
    trigram_repeat     tekrar eden 3-gram oranı             ↓ iyi
    canned_rate        bilinen kalıp cümleler               ↓ iyi
    leak_rate          markdown / araç işaretlemesi / "asistanım", "dil modeli"  ↓ iyi
    swallow_complaints kullanıcının "niye cevap vermedin" türü şikâyetleri       ↓ iyi
    unanswered_user    ardışık iki kullanıcı satırı (araya cevap girmemiş)       ↓ iyi
    first_audio        gerçek sesli turların "sustum → ses" gecikmesi (latency_*.jsonl)

Kullanım:
    python -m tools.liveliness                 # son 200 Lucy satırı
    python -m tools.liveliness --last 500
    python -m tools.liveliness --since 2026-11-17
    python -m tools.liveliness --no-save
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))
LOGS_DIR = BASE_DIR / "logs"
OUT_DIR = LOGS_DIR / "eval"

# Konuşma/jest etiketleri: [anim: eğil, ifade: utangaç], [pause], [whisper]…
TAG_RE = re.compile(r"\[[^\[\]\n]{1,80}\]")
WORD_RE = re.compile(r"[0-9A-Za-zÇĞİÖŞÜçğıöşüâîû']+")
PET_RE = re.compile(r"\b(canım|bebeğim|kuzum|tatlım|aşkım|hayatım)\b", re.IGNORECASE)
CANNED = (
    "tamam, işlemi durdurdum",
    "sesin bir tuhaf çıktı",
    "buradayım, buradayım",
    "başka emrin var mıydı",
)
LEAK_RE = re.compile(
    r"(\*\*|^\s*[-•]\s|\n\s*[-•]\s|\n\s*\d+\.\s|｜DSML｜|\[Arka plan özeti\]|asistanıyım|asistanınım"
    r"|yapay zek[âa] (modeli|asistan)|dil modeli|duygularım yok)",
    re.IGNORECASE,
)
SWALLOW_RE = re.compile(
    r"(niye|neden|niçin)\s+(bana\s+)?(cevap\s+verm|sessiz|sus|tepki\s+verm|konuşm)", re.IGNORECASE)

# Metrik adı → "iyi" yön (+1 yüksek iyi, -1 düşük iyi). Rapor karşılaştırması için.
DIRECTION = {
    "opener_diversity": +1, "top_opener_share": -1, "question_end_rate": -1, "tag_rate": -1,
    "pet_name_rate": -1, "exact_repeat_rate": -1, "trigram_repeat": -1, "canned_rate": -1,
    "leak_rate": -1, "swallow_complaints": -1, "unanswered_user": -1,
}


def strip_tags(text: str) -> str:
    return re.sub(r"\s+", " ", TAG_RE.sub(" ", text or "")).strip()


def words(text: str) -> list[str]:
    return [w.casefold() for w in WORD_RE.findall(text or "")]


def _rate(k: int, n: int) -> float:
    return round(k / n, 3) if n else 0.0


def load_messages(db_path: Path | None = None, since: str | None = None) -> list[tuple[str, str, str]]:
    """(role, content, created_at) — kronolojik. Veritabanı salt-okunur açılır; `None` -> memory.db yol kuralı."""
    if db_path is None:
        from memory import db as _db
        db_path = _db.default_path()
    uri = f"file:{db_path.as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=5.0) as db:
        q = "SELECT role, content, created_at FROM messages"
        args: tuple = ()
        if since:
            q += " WHERE created_at >= ?"
            args = (since,)
        return [(r, c or "", t or "") for r, c, t in db.execute(q + " ORDER BY id", args)]


def compute(messages: list[tuple[str, str, str]], last: int = 200) -> dict:
    """Pencere: son `last` Lucy satırı ve o aralıktaki kullanıcı satırları."""
    idx = [i for i, m in enumerate(messages) if m[0] == "assistant"]
    if not idx:
        return {"n": 0}
    start = idx[-last] if last and len(idx) > last else idx[0]
    window = messages[start:]
    raw = [c for r, c, _ in window if r == "assistant"]
    users = [c for r, c, _ in window if r == "user"]
    clean = [strip_tags(c) for c in raw]
    n = len(raw)

    openers = Counter(ws[0] for ws in (words(c) for c in clean) if ws)
    top_opener, top_count = openers.most_common(1)[0] if openers else ("", 0)

    seen: set[str] = set()
    exact_rep = 0
    for c in clean:
        key = " ".join(words(c))
        if key and key in seen:
            exact_rep += 1
        seen.add(key)

    tri: Counter = Counter()
    for c in clean:
        ws = words(c)
        tri.update(" ".join(ws[i:i + 3]) for i in range(len(ws) - 2))
    tri_total = sum(tri.values())
    tri_repeat = round(1 - len(tri) / tri_total, 3) if tri_total else 0.0

    unanswered = sum(1 for a, b in zip(window, window[1:]) if a[0] == "user" and b[0] == "user")
    lengths = [len(c) for c in clean]
    return {
        "n": n,
        "users": len(users),
        "from": window[0][2],
        "to": window[-1][2],
        "opener_diversity": _rate(len(openers), n),
        "top_opener": top_opener,
        "top_opener_share": _rate(top_count, n),
        "top_openers": openers.most_common(8),
        "question_end_rate": _rate(sum(1 for c in clean if c.rstrip().endswith("?")), n),
        "tag_rate": _rate(sum(1 for c in raw if TAG_RE.search(c)), n),
        "pet_name_rate": _rate(sum(1 for c in clean if PET_RE.search(c)), n),
        "exact_repeat_rate": _rate(exact_rep, n),
        "trigram_repeat": tri_repeat,
        "top_trigrams": [(t, k) for t, k in tri.most_common(8) if k > 1],
        "canned_rate": _rate(sum(1 for c in clean if any(p in c.casefold() for p in CANNED)), n),
        "leak_rate": _rate(sum(1 for c in raw if LEAK_RE.search(c)), n),
        "swallow_complaints": sum(1 for u in users if SWALLOW_RE.search(u)),
        "unanswered_user": unanswered,
        "len_median": int(statistics.median(lengths)) if lengths else 0,
        "len_p90": sorted(lengths)[int(0.9 * (len(lengths) - 1))] if lengths else 0,
    }


def first_audio_stats(logs_dir: Path = LOGS_DIR) -> dict:
    """Gerçek sesli turlar (src=voice) için ilk ses gecikmesi; latency_*.jsonl'dan."""
    vals: list[int] = []
    for path in sorted(logs_dir.glob("latency_*.jsonl")):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            v = rec.get("first_audio_at_ms")
            if rec.get("src") == "voice" and isinstance(v, (int, float)) and not rec.get("selfcheck"):
                vals.append(int(v))
    if not vals:
        return {"n": 0, "note": "gerçek sesli tur kaydı yok — canlı sesli deneme gerekli"}
    s = sorted(vals)
    return {"n": len(s), "p50": s[len(s) // 2], "p95": s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))],
            "max": s[-1]}


def _waste_kind(reason: str) -> str:
    """Bucket a VoiceGate reason label (Lucy-side, not Eray text) by its stable prefix; '' = not waste."""
    r = str(reason or "")
    if r.startswith("tekrar"):
        return "repeat"
    if r.startswith("bayat"):
        return "stale"
    if r.startswith("zemin"):
        return "floor_lost"
    if "hatası" in r:
        return "error"
    return ""


def waste_stats(says: list[dict]) -> dict:
    """Waste of Lucy's own speech from observation-log `say` rows. Reactive (Eray-initiated) rows are excluded.
    attempt2_share[intent] = share of rows needing a second attempt; waste_ratio = (repeat + stale + floor lost +
    error) / produced. Read-only; no reaction or intent reading."""
    per: dict[str, list[int]] = {}
    kinds: Counter = Counter()
    produced = 0
    for r in says or []:
        if not isinstance(r, dict) or r.get("reactive"):
            continue
        produced += 1
        it = str(r.get("intent") or "")
        a = r.get("attempts")
        row = per.setdefault(it, [0, 0])
        row[0] += 1
        if isinstance(a, (int, float)) and a >= 2:
            row[1] += 1
        k = _waste_kind(r.get("reason"))
        if k and not r.get("spoken"):
            kinds[k] += 1
    wasted = sum(kinds.values())
    return {"produced": produced, "wasted": wasted, "waste_ratio": _rate(wasted, produced),
            "by_kind": dict(kinds),
            "attempt2_share": {it: _rate(v[1], v[0]) for it, v in sorted(per.items())}}


def canlilik_report(st: dict) -> None:
    print(f"{chr(10)}[canlilik] üretilen {st['produced']}, boşa giden {st['wasted']} (oran {st['waste_ratio']})")
    for k, n in sorted(st["by_kind"].items()):
        print(f"  {k:<12}{n:>5}")
    for it, share in st["attempt2_share"].items():
        print(f"  2. deneme  {it:<28}{share:>6}")


def _previous() -> dict | None:
    files = sorted(OUT_DIR.glob("liveliness_*.json"))
    if not files:
        return None
    try:
        return json.loads(files[-1].read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def report(m: dict, audio: dict, prev: dict | None) -> None:
    if not m.get("n"):
        print("[liveliness] Lucy satırı yok.")
        return
    old = (prev or {}).get("metrics") or {}
    print(f"\nLucy canlılık — {m['n']} satır ({m['from']} → {m['to']}), kullanıcı {m['users']}\n")
    print(f"  {'metrik':<20}{'değer':>8}{'önceki':>10}")
    for k, sign in DIRECTION.items():
        v = m.get(k)
        o = old.get(k)
        mark = ""
        if isinstance(o, (int, float)) and isinstance(v, (int, float)) and abs(v - o) > 1e-9:
            mark = " ✓" if (v - o) * sign > 0 else " ✗"
        print(f"  {k:<20}{v!s:>8}{('' if o is None else str(o)):>10}{mark}")
    print(f"  {'len median/p90':<20}{m['len_median']:>8}/{m['len_p90']}")
    print(f"\n  en sık açılışlar: {', '.join(f'{w} {k}' for w, k in m['top_openers'])}")
    if m["top_trigrams"]:
        print(f"  tekrar eden 3-gram: {', '.join(f'«{t}» {k}' for t, k in m['top_trigrams'])}")
    if audio.get("n"):
        print(f"\n  first_audio (gerçek sesli tur): n={audio['n']} p50={audio['p50']} ms p95={audio['p95']} ms")
    else:
        print(f"\n  first_audio: {audio.get('note')}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--last", type=int, default=200, help="son N Lucy satırı (0 = hepsi)")
    ap.add_argument("--since", default=None, help="YYYY-MM-DD (UTC created_at) sonrası")
    ap.add_argument("--db", default=None, help="varsayılan: memory.db yol kuralı")
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--canlilik", action="store_true", help="read-only: waste stats from the observation log")
    ap.add_argument("--logs", default=None, help="--canlilik log folder (default: JARVIS_LOG_DIR or the real logs/)")
    args = ap.parse_args(argv)
    if args.canlilik:
        from core import observation_log
        # A hand-run tool is not real_data(): without an explicit base, log_dir() is an empty per-pid temp folder.
        base = Path(args.logs or os.getenv("JARVIS_LOG_DIR") or BASE_DIR / "logs")
        canlilik_report(waste_stats(observation_log.read("say", since=args.since, base=base)))
        return 0
    m = compute(load_messages(Path(args.db) if args.db else None, args.since), last=args.last)
    audio = first_audio_stats()
    prev = _previous()
    report(m, audio, prev)
    if not args.no_save and m.get("n"):
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        path = OUT_DIR / f"liveliness_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        path.write_text(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"),
                                    "window": {"last": args.last, "since": args.since},
                                    "metrics": m, "first_audio": audio}, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        print(f"\nkayıt: {path}")
    return 0


if __name__ == "__main__":
    from memory import db as _memdb
    _memdb.opt_in_real_db()   # hand-run CLI: reads Eray's real DB (mode=ro), DB only
    raise SystemExit(main())
