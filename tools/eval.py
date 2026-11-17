"""Jarvis için küçük, tekrarlanabilir değerlendirme seti.

Varsayılan `--dry` yalnız görevleri listeler; `--live` gerçek Jarvis ile
(read-only) görevleri çalıştırır. Windows Agent Arena / OSWorld kategorilerinden
esinlenilmiştir; amaç sürümler arası başarı/süre/araç regresyonunu görmektir.

Kullanım:
    python -m tools.eval --dry
    python -m tools.eval --live
"""
import argparse
import os
import tempfile
import time
from pathlib import Path

# Canlı değerlendirme üretim sohbet geçmişini kirletmesin.
TASKS = [
    {"id": "chat_info", "prompt": "Kediler hakkında tek cümlelik ilginç bir bilgi ver.", "kind": "chat"},
    {"id": "screen", "prompt": "Ekranda ne var?", "kind": "vision"},
    {"id": "desktop", "prompt": "Masaüstünde neler var? Kısa listele.", "kind": "computer"},
    {"id": "memory", "prompt": "Benim adım ne?", "kind": "chat"},
    {"id": "video", "prompt": "Şu an izlediğimiz video ne hakkında?", "kind": "vision"},
    {"id": "web", "prompt": "Dolar kaç TL?", "kind": "web"},
    {"id": "job", "prompt": "Arka planda çalışan görev var mı?", "kind": "chat"},
    {"id": "repeat", "prompt": "Ne dedin duyamadım, tekrar eder misin?", "kind": "chat"},
]


def _run_live():
    tmp = Path(tempfile.mkdtemp(prefix="jarvis_eval_"))
    os.environ["JARVIS_LOG_DIR"] = str(tmp / "logs")
    from memory import database
    database.DB_PATH = tmp / "eval.db"
    database.initialize()
    from core.brain import Jarvis

    j = Jarvis()
    rows = []
    for task in TASKS:
        t0 = time.monotonic()
        answer, error = "", ""
        try:
            answer = j.ask(task["prompt"])
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
        rows.append({
            **task,
            "secs": round(time.monotonic() - t0, 2),
            "ok": bool(answer) and not error,
            "answer": str(answer)[:180],
            "error": error[:160],
        })
        print(f"{task['id']:10} {rows[-1]['secs']:6.2f}s {'OK' if rows[-1]['ok'] else 'FAIL'} {rows[-1]['answer']}")
    ok = sum(1 for r in rows if r["ok"])
    print(f"\n{ok}/{len(rows)} görev başarılı | toplam {sum(r['secs'] for r in rows):.1f}s")
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="gerçek Jarvis ile çalıştır")
    parser.add_argument("--dry", action="store_true", help="yalnız görevleri listele (varsayılan)")
    args = parser.parse_args()
    print(f"{len(TASKS)} değerlendirme görevi:")
    for task in TASKS:
        print(f"- {task['id']:10} [{task['kind']}] {task['prompt']}")
    if args.live:
        _run_live()


if __name__ == "__main__":
    main()
