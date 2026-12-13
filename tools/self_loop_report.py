"""Read Lucy's life-loop journal (one mind, ADR-065): what woke her, when she looked, what she decided, whether it
happened, what it cost.

    python tools/self_loop_report.py [logs/self_loop.jsonl] [--ornek 15] [--json] [--son SAAT]

Default input: `logs/self_loop.jsonl` plus the older shadow log `logs/self_loop_shadow.jsonl` when present (shadow
rows carry no execution result). Prints: moments and fresh looks (gate counts), calls/hour, cost ($/call, $/hour,
24 h projection, cache ratio, latency), her decisions by kind, execution results by status with the refusal reasons,
what woke her, and sample looks (acts first).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VARSAYILAN = (ROOT / "logs" / "self_loop_shadow.jsonl", ROOT / "logs" / "self_loop.jsonl")


def oku(paths) -> list[dict]:
    out = []
    for path in paths:
        try:
            lines = Path(path).read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for ln in lines:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if isinstance(r, dict) and "t" in r:
                out.append(r)
    return sorted(out, key=lambda r: r["t"])


def _metin(k: dict | None) -> str:
    if not k:
        return "(karar yok)"
    tur = k.get("tur", "?")
    ek = k.get("soz") or k.get("jest") or k.get("nereye") or ""
    if tur == "is":
        ek = f"{k.get('is_eylem', '')} «{k.get('sayfa', '')}» {k.get('yazi', '')}".strip()
    elif tur == "not":
        ek = f"«{k.get('sayfa', '')}»: {k.get('yazi', '')}"
    return f"{tur}" + (f": {ek[:110]}" if ek else "") + (f" — {k.get('neden', '')[:140]}" if k.get("neden") else "")


def _p95(xs: list[float]) -> float:
    if not xs:
        return 0.0
    s = sorted(xs)
    return s[max(0, int(len(s) * 0.95) - 1)]


def rapor(recs: list[dict], ornek: int = 15) -> dict:
    n = len(recs)
    calls = [r for r in recs if r.get("cagri")]
    span_h = max((recs[-1]["t"] - recs[0]["t"]) / 3600.0, 1e-9) if n > 1 else 0.0
    usd = sum(float(r.get("usd") or 0.0) for r in calls)
    tok = [r.get("tokenler") or {} for r in calls]
    pin = sum(int(t.get("prompt_tokens") or 0) for t in tok)
    hit = sum(int(t.get("prompt_cache_hit_tokens") or 0) for t in tok)
    acts = [r for r in calls if (r.get("karar") or {}).get("tur") not in (None, "hic")]
    sonuc = Counter((r.get("sonuc") or {}).get("durum") or "kayıt yok" for r in acts)
    olmayan = Counter(f"{(r.get('karar') or {}).get('tur')}: {(r.get('sonuc') or {}).get('neden', '')[:80]}"
                      for r in acts if (r.get("sonuc") or {}).get("durum") in ("olmadi", "hata"))
    samples = acts + [r for r in calls if r not in acts]
    return {
        "anlar": n, "sure_saat": round(span_h, 2), "cagri": len(calls),
        "kapi": dict(Counter(r.get("kapi", "?") for r in recs)),
        "cagri_saat": round(len(calls) / span_h, 1) if span_h else None,
        "usd": round(usd, 4), "usd_saat": round(usd / span_h, 4) if span_h else None,
        "usd_gun_tahmini": round(usd / span_h * 24, 2) if span_h else None,
        "usd_cagri": round(usd / len(calls), 5) if calls else 0.0,
        "onbellek_orani": round(hit / pin, 2) if pin else 0.0,
        "girdi_token_ort": round(pin / len(calls)) if calls else 0,
        "sure_ort_sn": round(sum(float(r.get("sure_sn") or 0) for r in calls) / len(calls), 2) if calls else 0.0,
        "sure_p95_sn": _p95([float(r.get("sure_sn") or 0) for r in calls]),
        "hata": dict(Counter(r.get("hata") for r in calls if r.get("hata"))),
        "kararlar": dict(Counter((r.get("karar") or {}).get("tur", "yok") for r in calls)),
        "sonuclar": dict(sonuc), "olmayanlar": dict(olmayan.most_common(8)),
        "uyandiranlar": dict(Counter(y.split(":")[0] + ":" + y.split(":")[-1] for r in calls
                                     for y in r.get("yenilik") or ())),
        "ornekler": [{"zaman": r.get("zaman"), "tetik": ", ".join(r.get("yenilik") or r.get("tetik") or ()),
                      "eray": (r.get("ozet") or {}).get("eray"), "varlik": (r.get("ozet") or {}).get("varlik"),
                      "o": _metin(r.get("karar")),
                      "sonuc": (f"{(r.get('sonuc') or {}).get('durum', '')} {(r.get('sonuc') or {}).get('neden', '')}"
                                .strip() if r.get("sonuc") else "")} for r in samples[:ornek]],
    }


def yazdir(d: dict) -> None:
    print(f"Lucy'nin yaşam günlüğü — {d['anlar']} an, {d['sure_saat']} saat")
    print(f"  Taze bakış (model çağrısı): {d['cagri']} ({d['cagri_saat']}/saat); kapı: {d['kapi']}")
    print(f"  Maliyet: ${d['usd']} toplam, ${d['usd_cagri']}/çağrı, ${d['usd_saat']}/saat "
          f"(24 saat bu hızla: ${d['usd_gun_tahmini']}); önbellek oranı {d['onbellek_orani']}, "
          f"ort. girdi {d['girdi_token_ort']} token; süre ort {d['sure_ort_sn']} sn, p95 {d['sure_p95_sn']} sn")
    if d["hata"]:
        print(f"  Hatalı çağrılar: {d['hata']}")
    print(f"  Kararları: {d['kararlar']}")
    print(f"  Yürütme: {d['sonuclar']}")
    for k, v in d["olmayanlar"].items():
        print(f"    olmadı ×{v}: {k}")
    print(f"  Onu uyandıranlar: {d['uyandiranlar']}")
    print("\nÖrnek bakışlar (önce eylemler):")
    for i, o in enumerate(d["ornekler"], 1):
        print(f"{i:2}. {o['zaman']}  [{o['varlik']}/{o['eray']}]  uyandıran: {o['tetik']}")
        print(f"      Lucy : {o['o']}" + (f"  → {o['sonuc']}" if o["sonuc"] else ""))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("log", nargs="*", help="journal file(s); default logs/self_loop.jsonl (+ the old shadow log)")
    ap.add_argument("--ornek", type=int, default=15)
    ap.add_argument("--son", type=float, default=0.0, help="only the last N hours")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    recs = oku(a.log or VARSAYILAN)
    if a.son > 0:
        recs = [r for r in recs if r["t"] >= time.time() - a.son * 3600.0]
    if not recs:
        print("günlük boş ya da yok")
        return 1
    d = rapor(recs, a.ornek)
    if a.json:
        json.dump(d, sys.stdout, ensure_ascii=False, indent=1)
        print()
    else:
        yazdir(d)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
