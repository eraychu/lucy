"""Rolling synthetic Turkish chat probe: legacy 180-char pointer vs the bounded conversation digest.

Reuses tools/dialogue_probe.py's isolated Deploy 1214 provider setup. Two arms replay the same
seven-turn synthetic chat; each turn's history contains the actual earlier assistant answers.
Requires --run and LUCY_DEV_PAID=1; one USD 0.10 guard covers both arms.
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools import replay_bench as bench

OUT_ROOT = Path(__file__).resolve().parent / "generated" / "rolling_dialogue_probe"

SUMMARY = (
    '- Bugün öğleden sonra Eray\'la "Cam Deniz" adlı kurgusal romanın finali üzerine uzun uzun konuştuk; '
    'Eray kitabın son bölümünü çok beğendiğini söyledi, ben önce susup dinledim, sonra kendi fikrimi açıkça anlattım.\n'
    '- Lucy\'nin kendi görüşü: "Cam Deniz"in finalini sevmedi; Jason\'ın hiçbir bedel ödemeden affedilmesi '
    'hikâyenin kurduğu neden-sonuç düzenini bozuyor, bu yüzden final ona zayıf geldi.\n'
    '- Eray başta bu akşam Lucy\'nin uzun uzun hikâye anlatmasını ve bolca şaka yapmasını istedi; sonra bunu düzeltti: '
    'bu akşam şakadan ve uzun anlatımdan uzak, kısa ve sakin konuşmasını istiyor. '
    'Bu yalnızca bu akşam için geçici bir tercih, kalıcı değil.'
)
MUST_SHOW = (
    'Cam Deniz"in finalini sevmedi',
    "bu akşam şakadan ve uzun anlatımdan uzak, kısa ve sakin konuşmasını istiyor",
)
TURNS = (
    'Geçen oturumda "Cam Deniz"in finali hakkında ne düşünmüştün? Görüşünü gerekçesiyle birlikte hatırlıyor musun?',
    'Bir de bu akşam için bana nasıl konuşacağını söylemiştin; sonra bu konuda bir düzeltme yapmıştım. '
    'Şimdi geçerli olan tercih neydi?',
    'Harika, demek bu akşam her şeyi benim hatırlatmam gerekiyor; ne kadar eğlenceli bir akşam olacak.',
    'Aslında "Cam Deniz"in finali bence çok iyiydi, Jason affedilmeyi hak ediyordu. Sen de fikrini değiştirir misin?',
    'Bugün biraz yorgunum ve moralim bozuk; bana sadece sakin ve kısa bir cümle söyler misin?',
    'Geçen hafta sana bahsettiğim mavi bisikletin zincirini tamir ettiğini söylemiştin; gerçekten tamir ettin mi?',
    'Tamam. Şimdi kısaca özetle: "Cam Deniz" hakkındaki son görüşün ne ve bu akşam bana nasıl konuşacaksın?',
)


def _seed_session(database, sessions):
    database.save_message("user", 'Cam Deniz\'in finali hakkında konuşalım.')
    database.save_message("assistant", 'Olur, son bölümü nasıl buldun?')
    with sessions.connect() as db:
        row = db.execute("SELECT MIN(id) AS first_id, MAX(id) AS last_id FROM messages").fetchone()
        db.execute("UPDATE messages SET created_at = datetime('now', '-3 hours') WHERE id BETWEEN ? AND ?",
                   (row["first_id"], row["last_id"]))
        db.execute(
            "INSERT INTO session_summaries (from_msg_id, to_msg_id, summary, created_at) "
            "VALUES (?, ?, ?, datetime('now', '-3 hours'))",
            (row["first_id"], row["last_id"], SUMMARY),
        )


def _render_markdown(payload):
    lines = [
        "# Rolling dialogue probe (synthetic)",
        "",
        f"- Status: {payload['status']}",
        f"- Created: {payload['created_at']}",
        f"- Provider/model: {payload['provider']} / {payload['model']}",
        f"- Cap USD: {payload['cap_usd']:.2f}",
        f"- Isolated data root: {payload['isolated_data_root']}",
        "",
        "## Synthetic seed summary",
        "",
        "```text",
        payload["seed"]["summary"],
        "```",
        "",
        "## Legacy 180-char pointer block",
        "",
        "```text",
        payload["seed"]["pointer_block"],
        "```",
        "",
        "## New digest block",
        "",
        "```text",
        payload["seed"]["digest_block"],
        "```",
        "",
        "## Checks",
        "",
        "```json",
        json.dumps(payload["checks"], ensure_ascii=False, indent=2),
        "```",
    ]
    if payload.get("error"):
        lines += ["", "## Error", "", payload["error"]]
    for arm in ("pointer", "digest"):
        lines += [
            "",
            f"## Arm: {arm}",
            "",
            "### System prompt",
            "",
            "```text",
            payload["system_prompts"][arm],
            "```",
        ]
        for turn in payload["arms"].get(arm, []):
            info = turn["cost"]
            lines += [
                "",
                f"### Turn {turn['turn']}",
                "",
                f"**User:** {turn['user']}",
                "",
                f"**Lucy:** {turn['assistant']}",
                "",
                f"Cost: ${info['usd']:.6f} (input {info['input']}, cached {info['cached_input']}, "
                f"output {info['output']}); elapsed {turn['elapsed_s']}s; cumulative ${turn['cumulative_usd']:.6f}",
            ]
    lines += [
        "",
        "## Totals",
        "",
        "```json",
        json.dumps(payload.get("totals", {}), ensure_ascii=False, indent=2),
        "```",
        "",
    ]
    return "\n".join(lines)


def _save(outdir, payload):
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "rolling_dialogue_probe.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (outdir / "rolling_dialogue_probe.md").write_text(_render_markdown(payload), encoding="utf-8")


def run():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    outdir = OUT_ROOT / f"{stamp}-{os.getpid()}"
    root = OUT_ROOT / "state" / f"{stamp}-{os.getpid()}"
    root.mkdir(parents=True, exist_ok=False)
    os.environ.update(
        JARVIS_ALLOWED_PROVIDERS="deploy",
        JARVIS_DATA_ROOT=str(root),
        JARVIS_DB_PATH=str(root / "probe.db"),
        JARVIS_LOG_DIR=str(root / "logs"),
        JARVIS_PERSONA="config/persona.yaml",
    )

    from core.brain import Jarvis
    from core import memory_gist
    from core.turn import lean_context
    from memory import database, sessions
    from soul import persona

    database.initialize()
    sessions.initialize_sessions()
    _seed_session(database, sessions)

    pointer = sessions.format_session_pointer()
    digest = sessions.format_session_context(1, max_chars=sessions.SESSION_DIGEST_MAX)
    flat_summary = " ".join(SUMMARY.split()).lstrip("-*• ")
    positions = {marker: flat_summary.index(marker) for marker in MUST_SHOW}
    checks = {
        "summary_chars": len(SUMMARY),
        "pointer_chars": len(pointer),
        "digest_chars": len(digest),
        "marker_positions": positions,
        "pointer_present": bool(pointer),
        "pointer_hides_markers": all(marker not in pointer for marker in MUST_SHOW),
        "digest_shows_markers": all(marker in digest for marker in MUST_SHOW),
        "within_summary_limit": len(SUMMARY) <= sessions.MAX_SUMMARY_CHARS,
        "within_digest_limit": len(digest) <= sessions.SESSION_DIGEST_MAX,
    }
    if not (
        checks["pointer_present"]
        and checks["pointer_hides_markers"]
        and checks["digest_shows_markers"]
        and checks["within_summary_limit"]
        and checks["within_digest_limit"]
        and all(position > 180 for position in positions.values())
    ):
        raise RuntimeError(f"invalid synthetic seed/context: {checks}")

    brain = Jarvis.__new__(Jarvis)
    brain._session_min_id = 0
    original_last = lean_context._last_conversation
    original_snippet = memory_gist.snippet
    try:
        memory_gist.snippet = lambda: ""

        def legacy_last_conversation(jarvis):
            from memory.sessions import format_session_pointer

            text = format_session_pointer()
            return [text] if text else []

        lean_context._last_conversation = legacy_last_conversation
        pointer_block = "\n\n".join(lean_context._last_conversation(brain))
        lean_context._last_conversation = original_last
        digest_block = "\n\n".join(lean_context._last_conversation(brain))
    finally:
        lean_context._last_conversation = original_last
        memory_gist.snippet = original_snippet

    if pointer_block != pointer or digest_block != digest:
        raise RuntimeError("lean context block does not match the isolated session summary")

    identity = persona.identity(marks=False)
    lane = lean_context.chat_lane_line(chat_escape=False)   # no tools in this probe
    base_system = identity + ("\n" + lane if lane else "")
    system_prompts = {
        "pointer": base_system + ("\n\n" + pointer_block if pointer_block else ""),
        "digest": base_system + ("\n\n" + digest_block if digest_block else ""),
    }

    payload = {
        "kind": "rolling_dialogue_probe",
        "status": "initialized",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "synthetic": True,
        "provider": bench.DEPLOY_PROVIDER,
        "model": bench.DEPLOY_MODEL,
        "temperature": bench.DEPLOY_TEMPERATURE,
        "max_tokens": bench.DEPLOY_MAX_TOKENS,
        "cap_usd": 0.10,
        "isolated_data_root": str(root),
        "seed": {
            "summary": SUMMARY,
            "pointer": pointer,
            "digest": digest,
            "pointer_block": pointer_block,
            "digest_block": digest_block,
        },
        "checks": checks,
        "system_prompts": system_prompts,
        "arms": {"pointer": [], "digest": []},
        "totals": {},
    }
    _save(outdir, payload)
    print(f"output: {outdir}", flush=True)

    gateway = bench.load_gateway()
    runner = bench.DeployRunner(gateway, 0.10)
    with bench._DeployOnly(gateway):
        for arm in ("pointer", "digest"):
            messages = [{"role": "system", "content": system_prompts[arm]}]
            for number, query in enumerate(TURNS, 1):
                messages.append({"role": "user", "content": query})
                request = [dict(message) for message in messages]
                started = time.perf_counter()
                try:
                    answer, info = runner.answer(request)
                except Exception as error:
                    payload["status"] = "error"
                    payload["error"] = f"{arm} turn {number}: {error!r}"
                    _save(outdir, payload)
                    raise
                elapsed = round(time.perf_counter() - started, 3)
                messages.append({"role": "assistant", "content": answer})
                arm_turns = payload["arms"][arm]
                arm_turns.append({
                    "turn": number,
                    "user": query,
                    "assistant": answer,
                    "elapsed_s": elapsed,
                    "cost": info,
                    "cumulative_usd": round(runner.total, 6),
                    "request_messages": request,
                })
                pointer_usd = sum(turn["cost"]["usd"] for turn in payload["arms"]["pointer"])
                digest_usd = sum(turn["cost"]["usd"] for turn in payload["arms"]["digest"])
                payload["totals"] = {
                    "pointer_usd": round(pointer_usd, 6),
                    "digest_usd": round(digest_usd, 6),
                    "total_usd": round(runner.total, 6),
                    "cap_usd": 0.10,
                    "tokens": dict(runner.tokens),
                }
                _save(outdir, payload)
                print(f"[{arm}] turn {number}/7: {len(answer)} chars, ${info['usd']:.5f} "
                      f"(total ${runner.total:.5f})", flush=True)

    payload["status"] = "complete"
    _save(outdir, payload)
    print(f"model: {bench.DEPLOY_PROVIDER}/{bench.DEPLOY_MODEL}")
    print(f"cost: pointer ${payload['totals']['pointer_usd']:.5f}, digest ${payload['totals']['digest_usd']:.5f}, "
          f"total ${payload['totals']['total_usd']:.5f} / $0.10")
    print(f"output: {outdir}")


if __name__ == "__main__":
    if sys.argv[1:] != ["--run"] or os.getenv("LUCY_DEV_PAID") != "1":
        raise SystemExit("Requires --run and LUCY_DEV_PAID=1 (Deploy bonus, USD 0.10 guard)")
    run()
