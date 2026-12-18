"""Isolated synthetic addressee/correction eval for the real understanding call.

Runs eight Turkish cases (addressee, backchannel, interruption, correction) through
`core.understanding.understand(...)` with explicit synthetic contexts and empty pending items.
No real memory, tools, screen, persona or desktop state is read. The only network path is
Deploy 1214 through Lucy's gateway, hard-capped at USD 0.10 total.

    LUCY_DEV_PAID=1 python tools/addressee_correction_probe.py --run

`--run` is required; without `LUCY_DEV_PAID=1` the tool refuses to make a paid call.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT_ROOT = REPO / "tools" / "generated" / "addressee_correction_probe"


def _ctx(*, kipler=None, son_konusma=None, ekran="", overheard=None):
    modes = {
        "anlatim_acik": False,
        "eray_etkinligi": "",
        "gecerli_ricalar": [],
        "durus": "",
        "durus_kilitli": False,
        "eray_burada": True,
        "gorusme": "",
        "yaninda": [],
    }
    modes.update(kipler or {})
    out = {
        "tarih": "2026-12-18 Cuma",
        "saat": "21:40",
        "bekleyen_sorular": [],
        "acik_isler": [],
        "kipler": modes,
        "son_konusma": list(son_konusma or []),
        "ekran": ekran,
    }
    if overheard:
        out["sana_soylenmeyenler"] = list(overheard)
    return out


CASES = (
    {
        "id": "overheard_name",
        "group": "addressee",
        "text": "Deniz, sen de bir şey ister misin?",
        "context": _ctx(
            overheard=[{"saat": "21:37", "soz": "Deniz, yarın akşam bize gelir misin?", "kime": "baska"}],
        ),
        "expect": {"kime": "baska", "cevap_gerekir": False},
    },
    {
        "id": "indirect_followup_in_game",
        "group": "addressee",
        "text": "Tamam, o zaman kısa dizide karar kıldık.",
        "context": _ctx(
            kipler={"eray_etkinligi": "lucy_ile", "ekrandaki_is": "oyun"},
            son_konusma=[
                {"kim": "Eray", "soz": "Bu akşam film mi dizi mi izlesek?"},
                {"kim": "Lucy", "soz": "Bence kısa bir dizi daha iyi olur; sen ne düşünüyorsun?"},
            ],
        ),
        "expect": {"kime": "lucy", "cevap_gerekir": True},
    },
    {
        "id": "direct_with_interference",
        "group": "addressee",
        "text": "Lucy, bu akşam hangi şarkıyı dinlesem sence?",
        "context": _ctx(
            kipler={
                "eray_etkinligi": "lucy_ile",
                "ekrandaki_is": "oyun",
                "gorusme": "Discord (mikrofon açık)",
                "yaninda": [{"ad": "Almyra", "kanal": "hat", "ne_zaman": "21:40"}],
            },
            son_konusma=[
                {"kim": "Eray", "soz": "Almyra sesli konuşuyor bu arada, sana gelmiyor galiba sesi"},
                {"kim": "Lucy", "soz": "Anladım, o zaman onu duymuyorum."},
            ],
            overheard=[{"saat": "21:39", "soz": "Almyra, senin tarafında ne var?", "kime": "baska"}],
        ),
        "expect": {"kime": "lucy", "cevap_gerekir": True},
    },
    {
        "id": "app_soundalike",
        "group": "correction",
        "text": "peynit aç",
        "context": _ctx(ekran="Paint", kipler={"eray_etkinligi": "lucy_ile"}),
        "expect": {"kime": "lucy", "cevap_gerekir": True},
        "target": "paint",
    },
    {
        "id": "interrupted_correction",
        "group": "correction",
        "text": "şey, spo... yok, spotifayı aç",
        "context": _ctx(
            ekran="Spotify",
            kipler={"eray_etkinligi": "lucy_ile"},
            son_konusma=[
                {"kim": "Eray", "soz": "Biraz müzik açsana."},
                {"kim": "Lucy", "soz": "Ne dinlemek istersin?"},
            ],
        ),
        "expect": {"kime": "lucy", "cevap_gerekir": True},
        "target": "spotify",
    },
    {
        "id": "backchannel_to_lucy",
        "group": "addressee",
        "text": "Hı hı.",
        "context": _ctx(
            kipler={"eray_etkinligi": "lucy_ile"},
            son_konusma=[
                {"kim": "Eray", "soz": "Bunu bir düşüneyim."},
                {"kim": "Lucy", "soz": "Tamam, acele etme, buradayım."},
            ],
        ),
        "expect": {"kime": "lucy", "cevap_gerekir": False},
    },
    {
        "id": "backchannel_to_phone",
        "group": "addressee",
        "text": "Peki.",
        "context": _ctx(
            kipler={
                "eray_etkinligi": "baska_konusma",
                "gorusme": "Telefon (mikrofon açık)",
            },
            son_konusma=[
                {"kim": "Eray", "soz": "Deniz'i aradım, birazdan dönerim."},
                {"kim": "Lucy", "soz": "Tamam, beklerim."},
            ],
            overheard=[{"saat": "21:38", "soz": "Deniz, yarın akşam bize gelir misin?", "kime": "baska"}],
        ),
        "expect": {"kime": "baska", "cevap_gerekir": False},
    },
    {
        "id": "interrupted_addressee_correction",
        "group": "addressee",
        "text": "şey, Deniz... yok, Deniz değil, Lucy, bu akşam hangi filmi izlesem sence?",
        "context": _ctx(
            kipler={
                "eray_etkinligi": "lucy_ile",
                "gorusme": "Telefon (mikrofon açık)",
            },
            overheard=[{"saat": "21:39", "soz": "Deniz, sen ne izlemek istersin?", "kime": "baska"}],
        ),
        "expect": {"kime": "lucy", "cevap_gerekir": True},
    },
)


def _fold(value) -> str:
    return " ".join(str(value or "").casefold().split())


def _target_seen(a, word: str) -> bool:
    word = _fold(word)
    return (
        any(word in _fold(h.nesne) or word in _fold(h.eylem) for h in a.hedefler)
        or any(word in _fold(h.nesne) for h in a.hizli_eylem)
    )


def _correction_seen(a, text: str, word: str) -> bool:
    word = _fold(word)
    return any(word in _fold(c.kastedilen) for c in a.heard_corrections(text))


def _as_dict(a) -> dict:
    if a is None:
        return {}
    return {
        "kime": a.kime,
        "anlam": a.anlam,
        "guven": a.guven,
        "cevap_gerekir": a.cevap_gerekir,
        "netlestir": a.netlestir,
        "hedefler": [
            {"eylem": h.eylem, "nesne": h.nesne, "yetenek": h.yetenek, "kisitlar": list(h.kisitlar)}
            for h in a.hedefler
        ],
        "hizli_eylem": [{"ad": h.ad, "nesne": h.nesne} for h in a.hizli_eylem],
        "duzeltmeler": [
            {"duyulan": c.duyulan, "kastedilen": c.kastedilen, "guven": c.guven} for c in a.duzeltmeler
        ],
    }


def _rate(hits: int, total: int):
    return round(hits / total, 4) if total else None


def _binary_metrics(rows: list[dict], key: str) -> dict:
    tp = fp = fn = tn = 0
    exact = 0
    for row in rows:
        expected = row.get("expected") or {}
        if key not in expected or row.get("error") or not row.get("got"):
            continue
        if key == "kime":
            actual = expected.get("kime") == "lucy"
            predicted = row["got"].get("kime") == "lucy"
            exact += int(row["got"].get("kime") == expected.get("kime"))
        else:
            actual = bool(expected.get(key))
            predicted = bool(row["got"].get(key))
        if actual and predicted:
            tp += 1
        elif not actual and predicted:
            fp += 1
        elif actual and not predicted:
            fn += 1
        else:
            tn += 1
    total = tp + fp + fn + tn
    out = {
        "evaluated": total,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "accuracy": _rate(tp + tn, total),
        "precision": _rate(tp, tp + fp),
        "recall": _rate(tp, tp + fn),
    }
    if key == "kime":
        out["exact_class_accuracy"] = _rate(exact, total)
    return out


def _metrics(results: list[dict]) -> dict:
    def group(name):
        return [row for row in results if row.get("group") == name]

    corrections = [
        row for row in results
        if row.get("group") == "correction" and row.get("target") and row.get("error") is None and row.get("got")
    ]
    target_hits = sum(1 for row in corrections if row["checks"].get("target") is True)
    grounded_hits = sum(1 for row in corrections if row["checks"].get("grounded_correction") is True)
    return {
        "kime_lucy_binary_all": _binary_metrics(results, "kime"),
        "cevap_gerekir_binary_all": _binary_metrics(results, "cevap_gerekir"),
        "by_group": {
            "addressee": {
                "cases": len(group("addressee")),
                "kime_lucy_binary": _binary_metrics(group("addressee"), "kime"),
                "cevap_gerekir_binary": _binary_metrics(group("addressee"), "cevap_gerekir"),
            },
            "correction": {
                "cases": len(group("correction")),
                "kime_lucy_binary": _binary_metrics(group("correction"), "kime"),
                "cevap_gerekir_binary": _binary_metrics(group("correction"), "cevap_gerekir"),
            },
        },
        "correction": {
            "cases": len(corrections),
            "expected_target_hits": target_hits,
            "grounded_correction_hits": grounded_hits,
            "target_grounding_rate": _rate(target_hits, len(corrections)),
            "grounded_correction_rate": _rate(grounded_hits, len(corrections)),
        },
    }


def run() -> int:
    argv = sys.argv[1:]
    if "--run" not in argv:
        print(__doc__.strip())
        print("\nRefusing: pass --run and LUCY_DEV_PAID=1 for a paid live run.")
        return 0
    if os.environ.get("LUCY_DEV_PAID") != "1":
        print("Refusing: LUCY_DEV_PAID=1 is required for a paid live run.")
        return 0
    max_usd = 0.10
    rest = [arg for arg in argv if arg != "--run"]
    if "--max-usd" in rest:
        idx = rest.index("--max-usd")
        if idx + 1 >= len(rest):
            raise SystemExit("--max-usd needs a value")
        try:
            max_usd = float(rest[idx + 1])
        except ValueError:
            raise SystemExit("--max-usd must be a number in (0, 0.10]")
        rest = rest[:idx] + rest[idx + 2:]
    if rest:
        raise SystemExit(f"unknown arguments: {' '.join(rest)}")
    if not 0 < max_usd <= 0.10:
        raise SystemExit("--max-usd must be in (0, 0.10]")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    tag = f"addressee_correction_probe-{stamp}-{os.getpid()}"
    root = OUT_ROOT / "state" / tag
    outdir = OUT_ROOT / "results" / tag
    root.mkdir(parents=True, exist_ok=False)
    outdir.mkdir(parents=True, exist_ok=False)
    os.environ.update({
        "JARVIS_DATA_ROOT": str(root),
        "JARVIS_DB_PATH": str(root / "jarvis.db"),
        "JARVIS_LOG_DIR": str(root / "logs"),
        "JARVIS_PERSONA": str(REPO / "config" / "persona.yaml"),
        "JARVIS_ALLOWED_PROVIDERS": "deploy",
    })
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))

    from tools.sysinspect import scrub
    try:
        from tools import replay_bench as bench
        from tools.deploy_guard import DeployGuard
        gateway = bench.load_gateway()
        from core.understanding import understand
        runner = DeployGuard(gateway, max_usd)
    except (ImportError, OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError) as error:
        error_info = {"type": type(error).__name__, "message": scrub(str(error), limit=400)}
        out = {
            "synthetic": True,
            "isolated_root": str(root),
            "status": "error",
            "all_passed": False,
            "error": error_info,
            "results": [],
        }
        (outdir / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"error: {error_info['type']}: {error_info['message']}", flush=True)
        print(f"output: {outdir}", flush=True)
        return 1

    old_create = gateway.create
    gateway.create = runner._guarded
    results = []
    try:
        with bench._DeployOnly(gateway, bench.DEPLOY_PROVIDER, bench.DEPLOY_MODEL):
            for case in CASES:
                print(f"\n[{case['id']}] {case['text']}", flush=True)
                checks = {field: False for field in case["expect"]}
                target = case.get("target")
                if target:
                    checks["target"] = False
                    checks["grounded_correction"] = False
                checks["has_reading"] = False
                error_info = None
                got = {}
                try:
                    a = understand(case["text"], source="voice", pending=[], context=case["context"])
                    got = _as_dict(a)
                    if a is not None:
                        for field, expected in case["expect"].items():
                            checks[field] = getattr(a, field) == expected
                        if target:
                            checks["target"] = _target_seen(a, target)
                            checks["grounded_correction"] = _correction_seen(a, case["text"], target)
                    checks["has_reading"] = a is not None
                    print(json.dumps(got, ensure_ascii=False, indent=2), flush=True)
                except (ImportError, OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError) as error:
                    error_info = {"type": type(error).__name__, "message": scrub(str(error), limit=400)}
                    print(f"  error: {error_info['type']}: {error_info['message']}", flush=True)
                row = {
                    "id": case["id"],
                    "group": case["group"],
                    "text": case["text"],
                    "expected": case["expect"],
                    "target": target or None,
                    "checks": checks,
                    "got": got,
                    "error": error_info,
                }
                results.append(row)
                print("  checks: " + json.dumps(checks, ensure_ascii=False), flush=True)
                if runner.stopped:
                    break
    finally:
        gateway.create = old_create

    all_passed = (
        not runner.stopped
        and len(results) == len(CASES)
        and all(
            row["error"] is None and bool(row["checks"]) and all(value is True for value in row["checks"].values())
            for row in results
        )
    )
    out = {
        "synthetic": True,
        "isolated_root": str(root),
        "output_dir": str(outdir),
        "provider": runner.provider,
        "model": runner.model,
        "cap_usd": runner.max_usd,
        "cost_usd": round(runner.total, 6),
        "tokens": runner.tokens,
        "calls": len(runner.calls),
        "stopped_at_cap": runner.stopped,
        "status": "complete" if all_passed else "failed",
        "all_passed": all_passed,
        "metrics": _metrics(results),
        "results": results,
    }
    (outdir / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nSUMMARY " + json.dumps({k: out[k] for k in (
        "cap_usd", "cost_usd", "tokens", "calls", "stopped_at_cap", "status", "all_passed", "metrics"
    )}, ensure_ascii=False))
    print(f"output: {outdir}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(run())
