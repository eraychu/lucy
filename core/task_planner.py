import json
from core.jarvis_log import swallowed as _swallowed
import sqlite3
import time
from pathlib import Path
from typing import Callable, Optional
from core.llm_gateway import any_keys, make_client

_DB_PATH = Path(__file__).resolve().parent.parent / "memory" / "jarvis.db"
# Planlama da anahtar havuzunu ve sağlayıcı fallback'ini kullanır; model `planner` rol zincirinden (llm.brain).
_ds = make_client("planner", timeout=20.0) if any_keys() else None


def _init_planner_db():
    with sqlite3.connect(_DB_PATH, timeout=10.0) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS task_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                goal TEXT NOT NULL,
                steps_json TEXT NOT NULL,
                status TEXT DEFAULT 'running',
                final_summary TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)


def decompose_goal(goal: str) -> list[dict]:
    """Karmaşık bir hedefi 2-5 arası somut, sıralı alt adıma böler."""
    if not _ds:
        return [{"step": 1, "action": goal, "fallback": "Doğrudan terminal veya dosya sistemi üzerinden dene"}]
    prompt = (
        f"Hedef: {goal}\n"
        "Bu hedefi Windows bilgisayarda sırayla yürütülebilecek 2 ile 5 arası somut alt adıma böl.\n"
        "SADECE geçerli JSON dizisi döndür, başka hiçbir açıklama yazma:\n"
        '[{"step": 1, "action": "yapılacak net işlem", "fallback": "ilk yol başarısız olursa B planı"}]'
    )
    try:
        r = _ds.chat.completions.create(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=500,
        )
        raw = (r.choices[0].message.content or "").strip()
        if "```" in raw:
            raw = raw.split("```")[1].lstrip("json").strip()
        steps = json.loads(raw)
        if isinstance(steps, list) and steps:
            return steps
    except Exception:
        _swallowed()
    return [{"step": 1, "action": goal, "fallback": "Alternatif yöntemle tekrar dene"}]


def execute_with_fallback(
    step_action: str,
    fallback_hint: str,
    context_so_far: str,
    executor_fn: Callable[[str], str],
) -> tuple[bool, str, bool]:
    """Önce ana adımı çalıştırır; HATA/BULUNAMADI dönerse otomatik B planını devreye sokar."""
    primary_prompt = (
        f"Görev adımı: {step_action}\n"
        f"Önceki adımlardan gelen veri: {context_so_far or 'Yok'}"
    )
    from core import tool_result

    out = str(executor_fn(primary_prompt) or "").strip()
    status = tool_result.classify(out).status
    if status in ("denied", "blocked", "deferred"):
        # Eray reddettiyse / güvenlik engellediyse / iş Eray dönene dek ertelendiyse (Adım 4) B planıyla ETRAFINDAN
        # DOLAŞILMAZ.
        return False, out, False
    failed = status != "ok" or "Traceback" in out
    if not failed:
        return True, out, False

    # Otonom B Planı
    recovery_prompt = (
        f"İlk deneme başarısız oldu ({out}).\n"
        f"Asıl hedef: {step_action}\n"
        f"B Planı stratejisi: {fallback_hint}\n"
        f"Önceki veriler: {context_so_far or 'Yok'}\n"
        "Farklı bir yöntem (örneğin UI yerine doğrudan PowerShell/Python veya kısayol) kullanarak görevi tamamla."
    )
    out_b = str(executor_fn(recovery_prompt) or "").strip()
    ok_b = tool_result.is_ok(out_b) and "Traceback" not in out_b
    return ok_b, out_b, True


def run_multistep_plan(
    goal: str,
    executor_fn: Callable[[str], str],
    on_step_update: Optional[Callable[[str], None]] = None,
) -> str:
    """Hedefi alt adımlara böler, sırayla yürütür, takılırsa B planına geçer ve jarvis.db'ye kaydeder."""
    _init_planner_db()
    steps = decompose_goal(goal)
    with sqlite3.connect(_DB_PATH, timeout=10.0) as db:
        cur = db.execute(
            "INSERT INTO task_plans (goal, steps_json, status) VALUES (?, ?, 'running')",
            (goal, json.dumps(steps, ensure_ascii=False)),
        )
        plan_id = cur.lastrowid

    history_lines = []
    used_fallback_count = 0

    for idx, st in enumerate(steps, 1):
        action = st.get("action", "")
        fb = st.get("fallback", "Alternatif yöntem kullan")
        if on_step_update:
            on_step_update(f"Adım {idx}/{len(steps)}: {action}")
        ok, res, used_fb = execute_with_fallback(action, fb, "\n".join(history_lines[-3:]), executor_fn)
        if used_fb:
            used_fallback_count += 1
        status_tag = "OK (B Planı)" if (ok and used_fb) else ("OK" if ok else "BAŞARISIZ")
        history_lines.append(f"[{idx}. {status_tag}] {action} -> {res[:350]}")
        if not ok:
            break

    final_text = "\n".join(history_lines)
    final_status = "completed" if all("BAŞARISIZ" not in l for l in history_lines) else "partial"
    with sqlite3.connect(_DB_PATH, timeout=10.0) as db:
        db.execute(
            "UPDATE task_plans SET status = ?, final_summary = ? WHERE id = ?",
            (final_status, final_text, plan_id),
        )
    if used_fallback_count:
        final_text += f"\n(Not: {used_fallback_count} adımda otonom B planı devreye girdi.)"
    return final_text