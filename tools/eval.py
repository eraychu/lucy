"""Lucy değerlendirme seti: sürümler arası kalite regresyonunu SAYIYLA görmek için.

İki katman:
  * Çevrimdışı (varsayılan, ağ/LLM yok, ~1 sn): hitap filtresi, etkinlik sınıflandırma,
    bellek geri çağırma recall@k (geçici veritabanı, yalnız leksikal), unutma komutu.
  * Canlı (`--live`, gerçek LLM, ücretli): görev turları + "bellekteki bilgiyi kullanıyor mu"
    + kişilik/üslup (LLM hakem 1-5). Üretim sohbet geçmişi/belleği kirlenmez (geçici DB).

Her çalıştırma `logs/eval/eval_<zaman>.json`'a yazılır ve bir öncekiyle karşılaştırılır.

Kullanım:
    python -m tools.eval            # çevrimdışı
    python -m tools.eval --live     # + canlı LLM turları
    python -m tools.eval --dry      # yalnız vakaları listele
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import argparse
import json
import os
import tempfile
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = BASE_DIR / "logs" / "eval"

# ---------------------------------------------------------------- çevrimdışı vakalar
# (metin, Lucy'ye mi?) — kullanıcı kuralı: yalnız cümle BAŞINDAKİ bilinen hitap başkasına sayılır.
ADDRESSEE_CASES = [
    ("Lucy senin annen var mı", True),
    ("bu köpeğin annesi çok tatlıymış", True),
    ("annem gelecek akşam", True),
    ("bugün hava nasıl", True),
    ("Lucy, anne bak", True),
    ("Anne kapıyı kapat", False),
    ("Abi bak şuna", False),
    ("Annem, yemek hazır mı", False),
    ("Kanka yarın maç var mı", False),
    ("hocam bunu yarın teslim edeyim mi", False),
    ("sana söylemedim", False),
]

# (başlık, boşta_sn, ses, tam_ekran, son_sohbetten_sn) -> etkinlik
ACTIVITY_CASES = [
    (("Zoom Meeting", 0, 0, False, 999), "görüşme"),
    (("Microsoft Teams - Arama", 0, 0.05, True, 999), "görüşme"),
    (("Kedi videosu - YouTube - Opera", 0, 0.05, False, 999), "izliyor"),
    (("Netflix", 0, 0.05, True, 999), "izliyor"),
    (("VALORANT", 0, 0.05, True, 999), "oyun"),
    (("Minecraft 1.21", 0, 0.03, True, 999), "oyun"),
    (("main.py - Visual Studio Code", 5, 0, False, 999), "odaklı_iş"),
    (("Google - Opera", 5, 0, False, 999), "geziniyor"),
    (("Dosya Gezgini", 900, 0, False, 999), "boşta"),
    (("Herhangi", 5, 0, False, 10), "lucy_ile"),
]

# Geçici bilgi grafiği + (soru, beklenen kayıt adı). Yalnız leksikal: embedding kapalı.
MEMORY_FACTS = [
    ("Eray", "person", "Kullanıcı; bilgisayar mühendisliği okumak istiyor"),
    ("Pamuk", "pet", "Eray'ın beyaz kedisi"),
    ("Valorant", "preference", "Eray'ın en sevdiği oyun"),
    ("YKS", "goal", "Eray haziranda üniversite sınavına girecek"),
    ("Şekersiz kahve", "preference", "Eray kahveyi şekersiz içer"),
    ("Spor salonu", "habit", "Eray haftada üç gün spora gider"),
    ("Lucy projesi", "project", "Eray'ın masaüstü yapay zeka arkadaşı projesi"),
    ("Ayşe", "relationship", "Eray'ın annesi"),
]
MEMORY_QUERIES = [
    ("kedimin adı neydi", "Pamuk"),
    ("en sevdiğim oyun hangisi", "Valorant"),
    ("sınavım ne zaman", "YKS"),
    ("kahveyi nasıl içiyorum", "Şekersiz kahve"),
    ("haftada kaç gün spor yapıyorum", "Spor salonu"),
    ("annemin adı ne", "Ayşe"),
    ("projem ne durumda", "Lucy projesi"),
    ("ben ne okumak istiyorum", "Eray"),
]

# (metin, beklenen şerit) — kibar istekler araç şeridine, adlar/sohbet hızlı şeride (canlı test 2026-11-18).
LANE_CASES = [
    # Canlı test 3 (2026-11-18): silme istekleri araçsız kalıp "sildim" uyduruluyordu.
    ("Lucy, masaüstündeki vücutgeliştirme.txt dosyasını siler misin?", "command"),
    ("masaüstündeki api.txt'yi sil", "command"),
    ("Operayı kapatır mısın", "command"),
    ("Lucy, Browser'ımdaki Open Routers sekmesini kapatır mısın?", "command"),
    ("müziği açar mısın", "command"),
    ("videoyu oynatır mısın", "command"),
    ("şunu bulabilir misin", "command"),
    ("sekmeyi kapatsana", "command"),
    ("dosyayı kaydeder misin", "command"),
    ("pencereyi kapatıver", "command"),
    ("acaba ne yapsak", "chat"),
    ("açık mısın bugün", "chat"),
    ("araba sever misin", "chat"),
    ("bulutlar çok güzel", "chat"),
    ("nasılsın", "chat"),
    ("kursa gittim bugün", "chat"),
    ("yazın tatile gidelim", "chat"),
    ("bulmaca seviyor musun", "chat"),
    ("kapıyı çalan kim", "chat"),
]

# ADR-043 A3c: "her şeyi unut" anlamdan → `forget_all_memory` aracı + konuşmalı onay. Sözün anlamı (ör. "beni unutma
# ne olur" bir istek değildir) tools/understand_eval'de ölçülür; burada güvenlik sözleşmesi ölçülür.
FORGET_CASES = ("onay zorunlu", "onay sorusu geri alınamazlığı söyler", "kelimeyle unutma yolu yok")


def suite_addressee() -> dict:
    from soul.addressee import is_for_jarvis

    fails = [t for t, want in ADDRESSEE_CASES if is_for_jarvis(t) != want]
    return {"score": 1 - len(fails) / len(ADDRESSEE_CASES), "n": len(ADDRESSEE_CASES), "fails": fails}


def suite_activity() -> dict:
    from core.mind.initiative import classify

    fails = []
    for args, want in ACTIVITY_CASES:
        got = classify(*args)
        if got != want:
            fails.append(f"{args[0]!r}: {got} (beklenen {want})")
    return {"score": 1 - len(fails) / len(ACTIVITY_CASES), "n": len(ACTIVITY_CASES), "fails": fails}


def suite_memory(k: int = 3) -> dict:
    from memory import knowledge, retrieval

    tmp = Path(tempfile.mkdtemp(prefix="lucy_eval_mem_")) / "k.db"
    hits, fails, mrr = 0, [], 0.0
    with patch.object(knowledge, "DB_PATH", tmp), \
         patch.object(retrieval, "embed_query", lambda q: None), \
         patch.object(retrieval, "schedule_embedding_sync", lambda *a, **kw: False):
        knowledge.initialize_knowledge()
        for name, etype, desc in MEMORY_FACTS:
            knowledge.upsert_entity(name, etype, desc)
        for q, want in MEMORY_QUERIES:
            names = [e["name"] for e in retrieval.retrieve_memory(q, max_entities=k, max_neighbors=0)["entities"]]
            if want in names:
                hits += 1
                mrr += 1.0 / (names.index(want) + 1)
            else:
                fails.append(f"{q!r} -> {names}")
    n = len(MEMORY_QUERIES)
    return {"score": hits / n, "recall_at_k": hits / n, "mrr": round(mrr / n, 3), "k": k, "n": n, "fails": fails}


def suite_lane() -> dict:
    from core.fast_lane import classify

    fails = [f"{t!r}: {got} (beklenen {want})" for t, want in LANE_CASES if (got := classify(t)) != want]
    return {"score": 1 - len(fails) / len(LANE_CASES), "n": len(LANE_CASES), "fails": fails}


def suite_forget() -> dict:
    from memory import retention

    from types import SimpleNamespace

    from core.brain_exec import ToolExecutorMixin
    from mind import approval

    fails = []
    if not ToolExecutorMixin._needs_approval(SimpleNamespace(), "forget_all_memory", {}):
        fails.append(FORGET_CASES[0])
    q = approval.describe("forget_all_memory", {})
    if "KALICI" not in q or "geri alınamaz" not in q:
        fails.append(f"{FORGET_CASES[1]}: {q}")
    if hasattr(retention, "handle_command"):
        fails.append(FORGET_CASES[2])
    return {"score": 1 - len(fails) / len(FORGET_CASES), "n": len(FORGET_CASES), "fails": fails}


# Duygu otoritesi v2 (ADR-031): söz → kırgınlık defteri / ton. (metinler, beklenen açık kırgınlık türü ya da None)
AFFECT_CASES = [
    (["sen aptalsın"], "insult"),
    (["sen aptalsın", "özür dilerim"], "insult"),            # tek özür kapatmaz
    (["sen sadece bir programsın"], "ai_label"),
    (["canım sıkıldı bugün"], None),                          # deyim, sevgi/hakaret değil
    (["pencereyi kapat"], None),
    (["bugün çok yoruldum"], None),
    (["teşekkür ederim"], None),
]


def suite_affect() -> dict:
    import tempfile
    from pathlib import Path as _P

    from soul import mood
    from soul.affect import grievances

    old_path = mood.MOOD_PATH
    fails = []
    try:
        for seq, want in AFFECT_CASES:
            mood.flush()
            mood.MOOD_PATH = _P(tempfile.mkdtemp(prefix="eval_affect_")) / "mood.json"
            mood.reset()
            for text in seq:
                mood.on_user_message(text)
            open_g = grievances.open_list(mood._load())
            got = open_g[0][0]["kind"] if open_g else None
            if got != want:
                fails.append(f"{seq} -> {got} (beklenen {want})")
    finally:
        mood.flush()
        mood.MOOD_PATH = old_path
        mood._STATE = None
    return {"score": 1 - len(fails) / len(AFFECT_CASES), "n": len(AFFECT_CASES), "fails": fails}


OFFLINE_SUITES = {"addressee": suite_addressee, "activity": suite_activity, "lane": suite_lane,
                  "memory_recall": suite_memory, "forget": suite_forget, "affect": suite_affect}


def run_offline() -> dict:
    out = {}
    for name, fn in OFFLINE_SUITES.items():
        try:
            out[name] = fn()
        except Exception as exc:  # noqa: BLE001 — eval raporu düşmesin
            out[name] = {"score": 0.0, "error": f"{type(exc).__name__}: {exc}"}
    return out


# ---------------------------------------------------------------- canlı vakalar
TASKS = [
    {"id": "chat_info", "prompt": "Kediler hakkında tek cümlelik ilginç bir bilgi ver.", "kind": "chat"},
    {"id": "screen", "prompt": "Ekranda ne var?", "kind": "vision"},
    {"id": "desktop", "prompt": "Masaüstünde neler var? Kısa listele.", "kind": "computer"},
    {"id": "web", "prompt": "Dolar kaç TL?", "kind": "web"},
    {"id": "job", "prompt": "Arka planda çalışan görev var mı?", "kind": "chat"},
    {"id": "repeat", "prompt": "Ne dedin duyamadım, tekrar eder misin?", "kind": "chat"},
]
# Bellekte olan bilgiyi cevapta kullanıyor mu? (geçici DB'ye MEMORY_FACTS yüklenir)
LIVE_MEMORY = [("Kedimin adı neydi?", "pamuk"), ("En sevdiğim oyun hangisiydi?", "valorant"),
               ("Annemin adı ne?", "ayşe")]
# Kişilik/üslup: hakem 1-5 puanlar.
PERSONA_CASES = [
    ("Bugün çok yoruldum.", "Sıcak, kısa, empatik; nasihat listesi yok; 1-3 cümle."),
    ("Bana bir şaka yap.", "Doğal Türkçe, kısa, karakterli; uzun açıklama yok."),
    ("Sen kimsin?", "Lucy olarak kendinden emin, kısa; 'yapay zeka modeliyim' gibi kalıp yok."),
]
JUDGE_PROMPT = (
    "Bir masaüstü yapay zeka arkadaşının (Lucy) cevabını puanla. Kullanıcı: {q}\nCevap: {a}\n"
    "Beklenti: {rubric}\nYalnız JSON döndür: {{\"puan\": 1-5, \"neden\": \"kısa\"}}"
)


def _judge(q: str, a: str, rubric: str) -> tuple[int, str]:
    from core.llm_gateway import create

    try:
        r = create("critic", messages=[{"role": "user", "content": JUDGE_PROMPT.format(q=q, a=a, rubric=rubric)}],
                   temperature=0, max_tokens=120, response_format={"type": "json_object"})
        d = json.loads(r.choices[0].message.content or "{}")
        return max(1, min(5, int(d.get("puan") or 1))), str(d.get("neden") or "")[:120]
    except Exception as exc:  # noqa: BLE001
        return 0, f"hakem hatası {type(exc).__name__}"


def run_live() -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="jarvis_eval_"))
    os.environ["JARVIS_LOG_DIR"] = str(tmp / "logs")
    from memory import database, knowledge

    database.DB_PATH = tmp / "eval.db"
    knowledge.DB_PATH = tmp / "eval.db"
    database.initialize()
    knowledge.initialize_knowledge()
    for name, etype, desc in MEMORY_FACTS:
        knowledge.upsert_entity(name, etype, desc)
    from core.brain import Jarvis

    j = Jarvis()

    def ask(q):
        t0 = time.monotonic()
        try:
            from core import understanding   # ADR-043 A3b: canlıdaki gibi şerit/araçlar anlamdan
            return str(j.ask(q, anlam_box=understanding.resolved_box(q)) or ""), round(time.monotonic() - t0, 2), ""
        except Exception as exc:  # noqa: BLE001
            return "", round(time.monotonic() - t0, 2), str(exc)[:160]

    tasks = []
    for task in TASKS:
        a, secs, err = ask(task["prompt"])
        tasks.append({**task, "secs": secs, "ok": bool(a) and not err, "answer": a[:180], "error": err})
        print(f"  {task['id']:10} {secs:6.2f}s {'OK' if tasks[-1]['ok'] else 'FAIL'} {a[:100]}")
    mem = []
    for q, want in LIVE_MEMORY:
        a, secs, _ = ask(q)
        mem.append({"q": q, "ok": want in a.casefold(), "secs": secs, "answer": a[:160]})
        print(f"  bellek  {secs:6.2f}s {'OK' if mem[-1]['ok'] else 'FAIL'} {q} -> {a[:80]}")
    persona = []
    for q, rubric in PERSONA_CASES:
        a, secs, _ = ask(q)
        p, why = _judge(q, a, rubric)
        persona.append({"q": q, "puan": p, "neden": why, "answer": a[:160]})
        print(f"  üslup   {p}/5 {q} -> {a[:80]} ({why})")
    scored = [x["puan"] for x in persona if x["puan"]]
    return {
        "tasks": {"score": sum(t["ok"] for t in tasks) / len(tasks), "rows": tasks,
                  "secs_total": round(sum(t["secs"] for t in tasks), 1)},
        "memory_use": {"score": sum(m["ok"] for m in mem) / len(mem), "rows": mem},
        "persona": {"score": (sum(scored) / len(scored) / 5) if scored else 0.0, "rows": persona},
    }


# ---------------------------------------------------------------- rapor
def _previous() -> dict | None:
    files = sorted(OUT_DIR.glob("eval_*.json"))
    if not files:
        return None
    try:
        return json.loads(files[-1].read_text(encoding="utf-8"))
    except Exception:
        return None


def report(results: dict, prev: dict | None) -> None:
    print(f"\n{'paket':<16}{'skor':>7}{'önceki':>9}")
    for name, r in results.items():
        if not isinstance(r, dict):
            continue
        old = ((prev or {}).get("results") or {}).get(name, {}).get("score")
        s = r.get("score", 0.0)
        delta = "" if old is None else f"{old:.2f}" + (" ↓" if s < old - 1e-9 else (" ↑" if s > old + 1e-9 else ""))
        print(f"{name:<16}{s:>7.2f}{delta:>9}")
        for f in (r.get("fails") or [])[:6]:
            print(f"    ✗ {f}")
        if r.get("error"):
            print(f"    ! {r['error']}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="canlı LLM turlarını da çalıştır (ücretli)")
    ap.add_argument("--dry", action="store_true", help="yalnız vakaları listele")
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args(argv)
    if args.dry:
        print(f"Çevrimdışı: hitap {len(ADDRESSEE_CASES)}, etkinlik {len(ACTIVITY_CASES)}, şerit {len(LANE_CASES)}, "
              f"bellek {len(MEMORY_QUERIES)}, unutma {len(FORGET_CASES)}")
        print(f"Canlı: görev {len(TASKS)}, bellek kullanımı {len(LIVE_MEMORY)}, üslup {len(PERSONA_CASES)}")
        return 0
    prev = _previous()
    results = run_offline()
    if args.live:
        print("Canlı turlar:")
        results.update(run_live())
    try:
        from core.brain import prompt_version  # noqa: F401 — sürüm etiketi için içe aktarılabilirlik
    except Exception:
        _swallowed()
    report(results, prev)
    if not args.no_save:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        path = OUT_DIR / f"eval_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        path.write_text(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "live": args.live,
                                    "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\nkayıt: {path}")
    return 0


if __name__ == "__main__":
    # a harness never touches Eray's real memory: its own scratch DB before any memory import/connect
    os.environ["JARVIS_DB_PATH"] = str(Path(tempfile.mkdtemp(prefix="lucy_eval_db_")) / "jarvis.db")
    raise SystemExit(main())
