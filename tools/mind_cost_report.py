"""What her life loop's model calls cost and what they came to — a table, nothing else.

    python tools/mind_cost_report.py [--gun YYYY-MM-DD] [--journal logs/self_loop.jsonl] [--usage data/usage.json]
                                     [--tahmin]

Prints (1) wakes by trigger: how many wake moments carried it, how many of them became a model call, the share of
those calls that ended in `hic` (nothing) and the dollars of those calls (split equally over a call's triggers);
(2) the kind of news behind each call; (3) dollars and calls per purpose from the usage ledger; (4) with `--tahmin` a
replay estimate of the 2026-11-29 waste cut on the same journal (an ESTIMATE: the journal keeps a summary of each
situation, not the full signature, so "answered situation" is matched on that summary and the urge strength is
assumed unchanged — the upper bound of the saving).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def oku(path: Path, gun: str) -> list[dict]:
    out = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if isinstance(r, dict) and str(r.get("zaman") or "").startswith(gun):
            out.append(r)
    return out


def _hic(r: dict) -> bool:
    return ((r.get("karar") or {}).get("tur") or "hic") == "hic"


def _haber_sinifi(r: dict) -> str:
    y = r.get("yenilik") or []
    if not y:
        return "yok"
    if all(x.startswith("durtu:") for x in y):
        return "yalniz dürtü"
    if all(x.startswith("olay:") for x in y):
        return "yalniz olay"
    if all(x.startswith("degisti:") for x in y):
        return "yalniz durum değişti"
    return "karışık"


def tablo(rows: list[list], baslik: list[str]) -> str:
    gen = [max(len(str(x)) for x in col) for col in zip(baslik, *rows)]
    return "\n".join("  ".join(str(x).ljust(w) for x, w in zip(r, gen)) for r in [baslik, *rows])


def _anahtar(r: dict) -> tuple:
    o = r.get("ozet") or {}
    beden = str(o.get("beden") or "").replace("standing", "ayakta").replace("ledge_sitting", "oturuyor")
    return (o.get("varlik"), json.dumps(o.get("ekran")), o.get("duygu"), json.dumps(o.get("is")), beden, o.get("eray_yerlesik"))


def tahmin(cagrilar: list[dict]) -> dict:
    """Replay of the waste cut over the journal's model calls: calls that would remain (see module docstring)."""
    kalan, sessiz, kazanc = 0, {}, Counter()
    for r in cagrilar:
        y = r.get("yenilik") or []
        tur = (r.get("karar") or {}).get("tur")
        durtuler = {x[6:] for x in y if x.startswith("durtu:")}
        olay = [x for x in y if x.startswith("olay:") or x in ("ilk_bakis", "konusma_oldu")]
        if y == ["durtu:jest"]:
            kazanc["hareket dürtüsü modelsiz"] += 1
            continue
        if y == ["olay:ilginc_an"]:
            kazanc["ilginç an artık uyandırmıyor"] += 1
            continue
        if y == ["olay:etkinlik_bitti"] and not any("izlemen" in a for a in r.get("ayrinti") or []):
            kazanc["sensör etkinliği bitti uyandırmıyor"] += 1
            continue
        k = _anahtar(r)
        if not [o for o in olay if o != "olay:ilginc_an"] and k in sessiz and durtuler <= sessiz[k]:
            kazanc["cevaplanmış durum"] += 1
            continue
        kalan += 1
        if tur in ("hic", "izle", None):
            sessiz.setdefault(k, set()).update(durtuler)
        else:
            sessiz.clear()
    return {"kalan": kalan, "kazanc": dict(kazanc)}


def _kalanlar(cagrilar: list[dict]) -> list[dict]:
    """The calls that survive the 6b waste cut (same rules as `tahmin`): the base the propensity replay thins further."""
    kalan, sessiz = [], {}
    for r in cagrilar:
        y = r.get("yenilik") or []
        tur = (r.get("karar") or {}).get("tur")
        durtuler = {x[6:] for x in y if x.startswith("durtu:")}
        olay = [x for x in y if x.startswith("olay:") or x in ("ilk_bakis", "konusma_oldu")]
        if y == ["durtu:jest"] or y == ["olay:ilginc_an"]:
            continue
        if y == ["olay:etkinlik_bitti"] and not any("izlemen" in a for a in r.get("ayrinti") or []):
            continue
        k = _anahtar(r)
        if not [o for o in olay if o != "olay:ilginc_an"] and k in sessiz and durtuler <= sessiz[k]:
            continue
        kalan.append(r)
        if tur in ("hic", "izle", None):
            sessiz.setdefault(k, set()).update(durtuler)
        else:
            sessiz.clear()
    return kalan


def tahmin_egilim(cagrilar: list[dict]) -> dict:
    """Replay of the slice-6d learned wake propensity (`core/mind/urges.egilim`) over the calls the 6b cut leaves, in
    time order, as EXPECTED values: each soft wake (an urge to comment / drift / look, boredom, Eray's activity kind or
    her mood label flipping) is admitted with the learned chance; the evidence it adds (what the model answered) is
    weighted by that chance. An ESTIMATE: the journal keeps no urge strength, so the fine key is (presence, Eray's
    activity) only — the real key also has the strength of the pull and her feeling, which separates acts from
    'nothing' better; and the model's answer is assumed unchanged had it been woken in another moment."""
    sys.path.insert(0, str(ROOT))
    from core.mind import urges

    soft_olay = ("etkinlik_degisti", "duygu", "bosa_dustu", "sikilma")
    urges.reset_for_tests()
    calls = acts = tot_acts = 0.0
    thin = Counter()
    for r in _kalanlar(cagrilar):
        tur = (r.get("karar") or {}).get("tur")
        a = tur not in (None, "hic")
        tot_acts += a
        tet = r.get("tetik") or []
        o = r.get("ozet") or {}
        causes = []
        for t in tet:
            if t == "durtu":
                continue
            if t.startswith("durtu:"):
                if t != "durtu:jest":
                    causes.append(t)
            elif t in soft_olay:
                causes.append(f"olay:{t}")
            else:
                causes = []
                break
        if not causes:
            calls += 1
            acts += a
            continue
        oz = ("away" if o.get("varlik") == "away" else "present", str(o.get("eray") or "-"))
        t = float(r["t"])
        keep_none = 1.0
        for c in causes:
            keep_none *= 1.0 - urges.egilim(c, oz, now=t)
        p = 1.0 - keep_none
        calls += p
        acts += p * a
        for c in causes:
            thin[c] += 1.0 - p
            urges.egilim_not(c, oz, a, now=t, agirlik=p)
    urges.reset_for_tests()
    return {"kalan": round(calls, 1), "eylem": round(acts, 1), "eylem_once": int(tot_acts),
            "uyanmayan": {k: round(v, 1) for k, v in thin.most_common()}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--gun", default=time.strftime("%Y-%m-%d"))
    ap.add_argument("--journal", default=str(ROOT / "logs" / "self_loop.jsonl"))
    ap.add_argument("--usage", default=str(ROOT / "data" / "usage.json"))
    ap.add_argument("--tahmin", action="store_true")
    a = ap.parse_args(argv)
    rows = oku(Path(a.journal), a.gun)
    if not rows:
        print("günlük boş ya da o gün yok")
        return 1
    cagrilar = [r for r in rows if r.get("cagri")]
    saat = max((rows[-1]["t"] - rows[0]["t"]) / 3600.0, 1e-9)
    tet: dict[str, list] = defaultdict(lambda: [0, 0, 0, 0.0])   # wakes, calls, hic, usd
    for r in rows:
        for t in r.get("tetik") or []:
            tet[t][0] += 1
    for r in cagrilar:
        ts = r.get("tetik") or ["?"]
        for t in ts:
            tet[t][1] += 1
            tet[t][2] += 1 if _hic(r) else 0
            tet[t][3] += float(r.get("usd") or 0.0) / len(ts)
    print(f"{a.gun}: {len(rows)} an, {len(cagrilar)} model çağrısı ({len(cagrilar) / saat:.1f}/saat, {saat:.1f} saat), "
          f"hic payı %{round(100 * sum(_hic(r) for r in cagrilar) / max(1, len(cagrilar)))}, "
          f"${sum(float(r.get('usd') or 0) for r in cagrilar):.2f}\n")
    print(tablo([[t, v[0], v[1], f"%{round(100 * v[2] / v[1])}" if v[1] else "-", f"${v[3]:.2f}"]
                 for t, v in sorted(tet.items(), key=lambda x: -x[1][1])], ["uyandıran", "uyanış", "çağrı", "hic", "$"]))
    sin: dict[str, list] = defaultdict(lambda: [0, 0, 0.0])
    for r in cagrilar:
        s = sin[_haber_sinifi(r)]
        s[0] += 1
        s[1] += 1 if _hic(r) else 0
        s[2] += float(r.get("usd") or 0.0)
    print("\n" + tablo([[k, v[0], f"%{round(100 * v[1] / v[0])}", f"${v[2]:.2f}"] for k, v in sorted(sin.items(), key=lambda x: -x[1][0])],
                       ["çağrının haberi", "çağrı", "hic", "$"]))
    kap = Counter(r.get("kapi") for r in rows)
    print("\nkapı:", dict(kap))
    try:
        gun = json.loads(Path(a.usage).read_text(encoding="utf-8"))["days"][a.gun]
        ay = gun.get("amaç_ayrım") or {}
        cg = gun.get("amaç_çağrı") or {}
        print("\n" + tablo([[k, cg.get(k, v.get("n")), f"${float(v.get('usd') or 0):.2f}"]
                           for k, v in sorted(ay.items(), key=lambda x: -float(x[1].get("usd") or 0))],
                          ["amaç", "çağrı", "$ (kayıtlı)"]) + f"\ngünün kayıtlı toplamı: ${gun['maliyet']['toplam_usd']:.2f}")
    except (OSError, ValueError, KeyError):
        print("\n(kullanım defteri okunamadı)")
    if a.tahmin:
        t = tahmin(cagrilar)
        print(f"\nTAHMİN (üst sınır): {len(cagrilar)} → {t['kalan']} çağrı = {len(cagrilar) / saat:.1f} → "
              f"{t['kalan'] / saat:.1f}/saat; {t['kazanc']}")
        e = tahmin_egilim(cagrilar)
        print(f"TAHMİN 6d (öğrenilmiş uyanma eğilimi, 6b kesintisinin üstüne): {t['kalan']} → {e['kalan']} çağrı = "
              f"{e['kalan'] / saat:.1f}/saat; modelin yaptığı şeyler {e['eylem_once']} → {e['eylem']} (anahtarda dürtünün "
              f"gücü ve duygusu yok: gerçekte eylemleri daha iyi ayırır, bu alt sınır); uyanmayan: {e['uyanmayan']}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
