"""Adım döngüsü — tek bir plan adımını araçlarla yürütür (ADR-041 S4).

Neden `run_background_task` değil: o, araçları ilk 4'e süzer, `max_tokens` vermez (büyük kod kesilir), her çağrıda
sohbete özet yazar, denetçi yolu konsol onayına düşer. Burada:
- işçi yalnız bu adımı görür: görev, seçilen yöntem, plan (biten adımlar ✓), adımın kontrolleri, önceki adımların
  ÖZETİ (ham çıktı değil), Eray'ın notları, önceki denemenin neden başarısız olduğu;
- araçlar kayıttan gelir (`core/tool_registry`), her çağrı risk → onay kapısından geçer (`ctx.gate`);
- her turda iptal/duraklatma ve acil durdurma denetlenir; tur/çağrı sınırı vardır;
- adımın başarısını işçinin cümlesi değil, ardından motorun çalıştırdığı doğrulayıcılar belirler.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable

from core.tool_registry import REGISTRY
from core.tool_result import classify

MAX_ROUNDS = 12
MAX_CALLS = 20
RESULT_MAX = 6000

WORKER_SYSTEM = """Sen Lucy'nin işçi zihnisin: Eray'ın verdiği görevin YALNIZ şu anki adımını araçlarla yapıyorsun.
- Dosyaları yalnız proje araçlarıyla, çalışma klasörüne GÖRELİ yollarla yaz/düzenle. Dosya başına en fazla ~200 satır.
- Bir dosyayı düzenlemeden önce oku. Yazdığın kodu mümkünse çalıştırıp dene; hata çıktısını oku ve düzelt.
- Araç sonucu "KUM HAVUZU ENGELİ", "Kullanıcı onay vermedi" ya da hata ise aynı çağrıyı tekrarlama; başka yol dene.
- Adım bitince araç çağırmadan 1–2 cümlelik Türkçe özet yaz: ne yaptın, hangi dosyalar. Yapmadığını yaptım deme;
  adımın başarısını sen değil, ardından çalışacak doğrulayıcılar belirleyecek."""


@dataclass
class StepOutcome:
    summary: str = ""
    statuses: list = field(default_factory=list)      # [(araç, durum)]
    calls: int = 0
    rounds: int = 0
    stopped: str = ""                                  # "" | iptal | duraklat | sınır | model_hatası


def _plan_view(m) -> str:
    rows = []
    for s in m.steps:
        mark = "✓" if s.status == "doğrulandı" else ("→" if s.idx == m.cursor else " ")
        rows.append(f"{mark} {s.idx + 1}. {s.title}")
    return "\n".join(rows)


def build_messages(m, step, *, prev_summaries: list[str], notes: list[str], last_failure: str) -> list[dict]:
    checks = "\n".join(f"- {c.kind} {json.dumps(c.params, ensure_ascii=False)} {c.desc}".rstrip() for c in step.checks)
    parts = [f"GÖREV: {m.goal}",
             f"SEÇİLEN YÖNTEM: {m.method.get('chosen', '')} — {m.method.get('why', '')}",
             f"VARSAYIMLAR: {'; '.join(m.assumptions) or '-'}",
             f"ÇALIŞMA KLASÖRÜ: {m.workspace}", "", "PLAN:", _plan_view(m), "",
             f"ŞU ANKİ ADIM ({step.idx + 1}): {step.title}", step.intent, "",
             "BU ADIMDAN SONRA ÇALIŞACAK KONTROLLER (bunları geçecek şekilde çalış):", checks or "-"]
    if prev_summaries:
        parts += ["", "ÖNCEKİ ADIMLARDA YAPILANLAR:", *[f"- {s}" for s in prev_summaries[-6:]]]
    if notes:
        parts += ["", "ERAY'IN EK İSTEKLERİ:", *[f"- {n}" for n in notes]]
    if last_failure:
        parts += ["", "ÖNCEKİ DENEME BAŞARISIZ OLDU — nedeni (aynı hatayı tekrarlama):", last_failure[:1500]]
    return [{"role": "system", "content": WORKER_SYSTEM}, {"role": "user", "content": "\n".join(parts)}]


def default_worker(messages: list[dict], tools: list[dict]) -> dict:
    """Gerçek model: `mission_worker` rolü → {content, tool_calls:[{id, name, arguments}]}."""
    from core.llm_gateway import create

    r = create("mission_worker", messages=messages, tools=tools, temperature=0.3, max_tokens=8000, timeout=120)
    msg = r.choices[0].message
    calls = []
    for tc in getattr(msg, "tool_calls", None) or []:
        try:
            args = json.loads(tc.function.arguments or "{}")
        except ValueError:
            args = {"_bozuk_json": tc.function.arguments}
        calls.append({"id": tc.id, "name": tc.function.name, "arguments": args if isinstance(args, dict) else {}})
    return {"content": str(msg.content or ""), "tool_calls": calls}


def execute_tool(name: str, args: dict, ctx: Any, external: Callable[[str, dict], str] | None = None) -> str:
    """Kayıttaki aracı risk kapısından geçirip çalıştır; kayıtta yoksa dış araç (beyin) yürütücüsüne devret."""
    spec = REGISTRY.get(name)
    if spec is None:
        if external is not None:
            return external(name, args)
        return f"HATA: bilinmeyen araç '{name}'"
    if "_bozuk_json" in args:
        return "HATA: araç argümanları geçerli JSON değil; tekrar dene"
    risk = spec.risk(args, ctx)
    gate = getattr(ctx, "gate", None)
    if risk not in ("R0", "R1") and (gate is None or not gate(risk, name, args)):
        return "Kullanıcı onay vermedi. İşlem gerçekleştirilmedi. Aynı isteği başka sözcüklerle yeniden sorma."
    return spec.handler(args, ctx)


def run_step(m, step, ctx: Any, worker: Callable[[list, list], dict], *, prev_summaries: list[str] | None = None,
             notes: list[str] | None = None, last_failure: str = "", tool_names=None,
             external_tools: list[dict] | None = None, external: Callable[[str, dict], str] | None = None) -> StepOutcome:
    out = StepOutcome()
    messages = build_messages(m, step, prev_summaries=prev_summaries or [], notes=notes or [],
                              last_failure=last_failure)
    tools = REGISTRY.definitions(tool_names) + list(external_tools or [])
    for _ in range(MAX_ROUNDS):
        if ctx.cancelled():
            out.stopped = "iptal"
            return out
        if ctx.paused():
            out.stopped = "duraklat"
            return out
        out.rounds += 1
        try:
            resp = worker(messages, tools)
        except Exception as exc:  # noqa: BLE001 — sağlayıcı hataları çeşitli; adım dürüstçe "model hatası" ile biter
            out.stopped = "model_hatası"
            out.summary = f"model hatası: {type(exc).__name__}: {str(exc)[:120]}"
            return out
        calls = resp.get("tool_calls") or []
        content = str(resp.get("content") or "")
        if not calls:
            out.summary = content.strip()[:500]
            return out
        messages.append({"role": "assistant", "content": content, "tool_calls": [
            {"id": c["id"], "type": "function",
             "function": {"name": c["name"], "arguments": json.dumps(c.get("arguments") or {}, ensure_ascii=False)}}
            for c in calls]})
        for c in calls:
            if ctx.cancelled():
                out.stopped = "iptal"
                return out
            if out.calls >= MAX_CALLS:
                out.stopped = "sınır"
                out.summary = f"araç çağrısı sınırı ({MAX_CALLS}) doldu"
                return out
            out.calls += 1
            res = execute_tool(c["name"], dict(c.get("arguments") or {}), ctx, external)
            out.statuses.append((c["name"], classify(res, c["name"]).status))
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": res[:RESULT_MAX]})
    out.stopped = "sınır"
    out.summary = out.summary or f"tur sınırı ({MAX_ROUNDS}) doldu"
    return out
