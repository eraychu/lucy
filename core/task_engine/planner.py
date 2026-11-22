"""Görev planlayıcı — amaçtan doğrulanabilir plan (ADR-041).

Eski `core/task_planner.py` araç ve ortam bilmeden 2–5 adım çıkarıyor, başarıyı modelin cümlesinden tahmin ediyordu.
Burada planlayıcı (`mission_planner` rolü, güçlü model) şunları GÖRÜR: gerçek ortam (`env_probe`), kullanılabilir
araçlar, doğrulayıcı listesi, benzer işlerde doğrulanmış tarifler, Eray'ın notları, (yeniden planda) neyin neden
başarısız olduğu. Şunları ÜRETİR (JSON, şema denetimli, en fazla bir onarım denemesi):

    anlayış, varsayımlar, engelleyici sorular, yöntem seçenekleri (artı/eksi), seçilen yöntem + neden,
    son başarı ölçütleri (doğrulayıcı çağrıları), işin gerektirdiği kadar adım (her biri ≥1 doğrulayıcı)

Step 5 T4b (ADR-044): no step or method ceiling; a long job gets a long plan. Loops are stopped by the loop fuse and
the progress judge in the engine, never by plan size.

Kod cümle yazmaz (ADR-010): plan içeriği modelden gelir; burada yalnız yapı ve doğrulanabilirlik denetlenir.
"""
from __future__ import annotations

import inspect
import json
import re
from dataclasses import dataclass
from typing import Callable

from core.task_engine import verify
from core.task_engine.mission import Check, Mission, Step

SYSTEM = """Sen Lucy'nin planlama zihnisin. Eray'ın verdiği TEK bir görevi, Lucy'nin bu bilgisayarda gerçekten
yapabileceği, her adımı kanıtla doğrulanabilen bir plana dönüştür. Yalnız JSON döndür.

Kurallar:
- Görevi anla. Sonucu belirgin biçimde değiştirecek ve makul bir varsayılanı OLMAYAN bir belirsizlik varsa
  "blocking_questions"a yaz; yoksa makul varsayımı "assumptions"a yaz ve devam et (Eray'ı gereksiz yere sorguya çekme).
- Birkaç yöntem düşün (ör. Python+pygame / HTML+JS / tkinter), ortamdaki GERÇEK araç ve paketlere göre artı-eksi
  yaz, en basit ve en güvenilir olanı seç. Kurulu olmayan pakete dayanan yöntemi, kurulu bir alternatif varsa seçme.
- Tüm dosyalar görevin çalışma klasöründe; yollar o klasöre GÖRELİ ("main.py", "src/tahta.py").
- Kod dosyaları kısa olsun (dosya başına en fazla ~200 satır; gerekirse modüllere böl).
- Başarı ölçütleri ve adım kontrolleri YALNIZ aşağıdaki doğrulayıcılardan oluşur; modelin "bitti" demesi kanıt değildir.
  Yazılım işinde en az bir derleme kontrolü ve en az bir çalıştırma kontrolü olsun (pygame için
  process_survives + env {"SDL_VIDEODRIVER": "dummy"}).
- Kullanıcının görmesi gereken bir şey varsa (ör. projeyi VS Code'da açmak, oyunu başlatmak) bunu ayrı bir adım yap.
- Adım sayısı işin gerçek büyüklüğü kadar olsun (uzun iş uzun plan; yapay olarak birleştirme ya da bölme). Her adımın "intent"i, o adımı yapacak işçinin ne yapacağını açıkça söylesin; "tool_hints"
  yalnız verilen araç adlarından olsun.

JSON şeması:
{"understanding": str, "assumptions": [str], "blocking_questions": [str],
 "methods": [{"name": str, "pro": str, "con": str}], "chosen": {"name": str, "why": str},
 "success_criteria": [{"kind": str, "params": {...}, "desc": str}],
 "steps": [{"title": str, "intent": str, "tool_hints": [str], "checks": [{"kind": str, "params": {...}, "desc": str}]}]}"""


@dataclass
class PlanResult:
    plan: dict | None
    error: str = ""
    raw: str = ""
    calls: int = 0


def _extract_json(text: str) -> dict | None:
    t = str(text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        d = json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, re.S)
        if not m:
            return None
        try:
            d = json.loads(m.group(0))
        except ValueError:
            return None
    return d if isinstance(d, dict) else None


def _check_errors(c, where: str) -> list[str]:
    if not isinstance(c, dict):
        return [f"{where}: kontrol nesne değil"]
    v = verify.VERIFIERS.get(str(c.get("kind") or ""))
    if v is None:
        return [f"{where}: bilinmeyen doğrulayıcı '{c.get('kind')}' (kullanılabilir: {', '.join(verify.VERIFIERS)})"]
    try:
        inspect.signature(v.fn).bind(None, None, **dict(c.get("params") or {}))
    except TypeError as exc:
        return [f"{where}: {v.kind} parametreleri hatalı ({exc}); beklenen: {v.params}"]
    return []


def validate(plan: dict | None) -> list[str]:
    """Yapı ve doğrulanabilirlik hataları (boş liste = geçerli)."""
    if not isinstance(plan, dict):
        return ["JSON nesnesi yok"]
    errs: list[str] = []
    for key in ("understanding", "chosen", "success_criteria", "steps"):
        if not plan.get(key):
            errs.append(f"'{key}' eksik")
    methods = plan.get("methods") or []
    if not isinstance(methods, list):
        errs.append("'methods' liste olmalı")
    chosen = plan.get("chosen") or {}
    if not isinstance(chosen, dict) or not chosen.get("name"):
        errs.append("'chosen.name' eksik")
    for i, c in enumerate(plan.get("success_criteria") or []):
        errs += _check_errors(c, f"success_criteria[{i}]")
    steps = plan.get("steps") or []
    if not isinstance(steps, list) or not steps:
        errs.append("'steps' en az bir adımlı liste olmalı")
    else:
        for i, s in enumerate(steps):
            if not isinstance(s, dict) or not s.get("title") or not s.get("intent"):
                errs.append(f"steps[{i}]: title/intent eksik")
                continue
            if not s.get("checks"):
                errs.append(f"steps[{i}]: en az bir kontrol gerekli")
            for j, c in enumerate(s.get("checks") or []):
                errs += _check_errors(c, f"steps[{i}].checks[{j}]")
    for key in ("assumptions", "blocking_questions"):
        if not isinstance(plan.get(key, []), list):
            errs.append(f"'{key}' liste olmalı")
    return errs


def build_messages(goal: str, *, env_text: str, tools_text: str, skills_text: str = "", notes: tuple = (),
                   replan_context: str = "", critique: tuple = ()) -> list[dict]:
    parts = [f"GÖREV: {goal}", "", "ORTAM (gerçek):", env_text, "", "KULLANILABİLİR ARAÇLAR:", tools_text or "-", "",
             "DOĞRULAYICILAR:", verify.describe()]
    if skills_text:
        parts += ["", "BENZER İŞLERDE DOĞRULANMIŞ TARİFLER (uygunsa izle):", skills_text]
    if notes:
        parts += ["", "ERAY'IN EK İSTEKLERİ (plana kat):", *[f"- {n}" for n in notes]]
    if replan_context:
        parts += ["", "YENİDEN PLAN — önceki deneme neden başarısız oldu (aynı yolu tekrarlama, başka yöntem dene):",
                  replan_context]
    if critique:   # T10: the end critic's gaps; the verified work stays, only the gaps are closed
        parts += ["", "SON ELEŞTİRİ — iş doğrulandı ama eleştirmen şu eksikleri buldu. Doğrulanmış adımlar korunur; "
                  "yalnız bu eksikleri kapatan adımları (her biri doğrulayıcılı) planla, gerekirse başarı ölçütlerini "
                  "eksikleri de kanıtlayacak biçimde genişlet:", *[f"- {g}" for g in critique]]
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n".join(parts)}]


def _default_llm(messages: list[dict]) -> str:
    from core.llm_gateway import create

    r = create("mission_planner", messages=messages, temperature=0.2, max_tokens=4000, timeout=120,
               response_format={"type": "json_object"})
    return str(r.choices[0].message.content or "")


def make_plan(goal: str, *, env_text: str, tools_text: str, skills_text: str = "", notes: tuple = (),
              replan_context: str = "", llm: Callable[[list[dict]], str] | None = None,
              critique: tuple = ()) -> PlanResult:
    """Plan üret; geçersizse hataları gösterip bir kez onarım iste."""
    llm = llm or _default_llm
    messages = build_messages(goal, env_text=env_text, tools_text=tools_text, skills_text=skills_text, notes=notes,
                              replan_context=replan_context, critique=tuple(critique or ()))
    raw = llm(messages)
    plan = _extract_json(raw)
    errs = validate(plan)
    if not errs:
        return PlanResult(plan, raw=raw, calls=1)
    repair = messages + [{"role": "assistant", "content": raw[:6000]},
                         {"role": "user", "content": "Plan geçersiz. Şu hataları düzeltip YALNIZ geçerli JSON döndür:\n- "
                                                     + "\n- ".join(errs[:12])}]
    raw2 = llm(repair)
    plan2 = _extract_json(raw2)
    errs2 = validate(plan2)
    if not errs2:
        return PlanResult(plan2, raw=raw2, calls=2)
    return PlanResult(None, error="; ".join(errs2[:6]), raw=raw2, calls=2)


def _checks(items) -> list[Check]:
    return [Check(kind=str(c["kind"]), params=dict(c.get("params") or {}), desc=str(c.get("desc") or ""))
            for c in (items or [])]


def apply_plan(m: Mission, plan: dict, keep_done: bool = False) -> None:
    """Planı göreve yaz. Yeniden planda doğrulanmış adımlar ve Eray'ın onayını bekleyen adımlar (Görev 9 F12; bekleyen iş
    yeniden plana düşüp kaybolmasın) korunur, kalan adımlar yenisiyle değişir."""
    done = [s for s in m.steps if s.status in ("doğrulandı", "onay_bekliyor")] if keep_done else []
    m.understanding = str(plan.get("understanding") or "")[:600]
    m.assumptions = [str(a)[:200] for a in (plan.get("assumptions") or [])][:8]
    m.open_questions = [str(q)[:200] for q in (plan.get("blocking_questions") or [])][:3]
    chosen = plan.get("chosen") or {}
    m.method = {"chosen": str(chosen.get("name") or "")[:120], "why": str(chosen.get("why") or "")[:300],
                "alternatives": [{k: str(x.get(k) or "")[:200] for k in ("name", "pro", "con")}
                                 for x in (plan.get("methods") or []) if isinstance(x, dict)]}
    m.success_criteria = _checks(plan.get("success_criteria"))
    new_steps = [Step(idx=0, title=str(s["title"])[:120], intent=str(s["intent"])[:1200],
                      tool_hints=[str(t) for t in (s.get("tool_hints") or [])][:8], checks=_checks(s.get("checks")))
                 for s in plan.get("steps") or []]
    m.steps = done + new_steps
    for i, s in enumerate(m.steps):
        s.idx = i
    m.cursor = len(done)
    m.touch()
