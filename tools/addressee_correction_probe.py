"""Isolated synthetic addressee/correction eval for the real understanding call.

Runs five Turkish cases through `core.understanding.understand(...)` with explicit synthetic
contexts and empty pending items. No real memory, tools, screen, persona or desktop state is read.
The only network path is Deploy 1214 through Lucy's gateway, hard-capped at USD 0.10 total.

    LUCY_DEV_PAID=1 python tools/addressee_correction_probe.py --run

`--run` is required; without `LUCY_DEV_PAID=1` the tool refuses to make a paid call.
"""
from __future__ import annotations

import json
import os
import sys
import threading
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
)


class _UnderstandRunner:
    """Deploy-1214-only wrapper around `llm_gateway.create`, with a hard shared USD cap."""

    def __init__(self, gateway, max_usd: float):
        from tools.replay_bench import DEPLOY_MODEL, DEPLOY_PROVIDER, CostCapReached, usage_cost

        self.G = gateway
        self.model = DEPLOY_MODEL
        self.provider = DEPLOY_PROVIDER
        self.max_usd = max_usd
        self.total = 0.0
        self.tokens = {"input": 0, "cached_input": 0, "output": 0}
        self.calls = []
        self.lock = threading.Lock()
        self.stopped = False
        self._usage_cost = usage_cost
        self._CostCapReached = CostCapReached
        self.original_create = gateway.create
        self._price = self._read_price()
        self._guarded = self._create_guarded

    def _read_price(self):
        from core import model_policy

        price = model_policy.price_for(self.provider, self.model)
        if not price:
            raise RuntimeError(f"no price for {self.provider}/{self.model}: refusing an uncapped run")
        return price

    def _guard(self, messages: list[dict]) -> None:
        chars = sum(len(str(m.get("content", ""))) for m in messages)
        worst = (chars / 2 * self._price[0] + 1400 * self._price[1]) / 1_000_000
        with self.lock:
            if self.total + worst > self.max_usd:
                self.stopped = True
                raise self._CostCapReached(
                    f"cost cap: ${self.total:.4f} spent, the next understand call could reach ${worst:.4f} "
                    f"(limit ${self.max_usd:.2f}); stopping"
                )

    def _create_guarded(self, purpose="chat", timeout=None, **kw):
        if self.stopped:
            raise self._CostCapReached("cost cap reached earlier; stopping")
        if not self.G.has_keys(self.provider):
            raise RuntimeError("no Deploy key in .env: refusing to use another provider")
        messages = kw.get("messages") or []
        self._guard(messages)
        kw = {**kw, "model": self.model}
        resp = self.original_create(purpose, timeout=timeout, **kw)
        served = str(getattr(resp, "model", "") or "")
        if served != self.model:
            raise RuntimeError(f"served by {served!r}, not Deploy {self.model}: answer refused")
        info = self._usage_cost(getattr(resp, "usage", None) or {}, self.model, self.provider)
        with self.lock:
            self.total += info["usd"]
            for k in self.tokens:
                self.tokens[k] += info[k]
            self.calls.append({"purpose": purpose, "served": served, **info})
            print(f"  {self.provider} +${info['usd']:.5f}  total ${self.total:.4f} / ${self.max_usd:.2f}", flush=True)
            if self.total > self.max_usd:
                self.stopped = True
        return resp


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
        gateway = bench.load_gateway()
        from core.understanding import understand
        runner = _UnderstandRunner(gateway, max_usd)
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
        "results": results,
    }
    (outdir / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nSUMMARY " + json.dumps({k: out[k] for k in (
        "cap_usd", "cost_usd", "tokens", "calls", "stopped_at_cap", "status", "all_passed"
    )}, ensure_ascii=False))
    print(f"output: {outdir}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(run())
