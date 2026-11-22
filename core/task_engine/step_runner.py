"""Adım döngüsü — tek bir plan adımını araçlarla yürütür (ADR-041 S4).

Neden `run_background_task` değil: o, araçları ilk 4'e süzer, `max_tokens` vermez (büyük kod kesilir), her çağrıda
sohbete özet yazar, denetçi yolu konsol onayına düşer. Burada:
- işçi yalnız bu adımı görür: görev, seçilen yöntem, plan (biten adımlar ✓), adımın kontrolleri, önceki adımların
  ÖZETİ (ham çıktı değil), Eray'ın notları, önceki denemenin neden başarısız olduğu;
- araçlar kayıttan gelir (`core/tool_registry`), her çağrı risk → onay kapısından geçer (`ctx.gate`);
- her turda iptal/duraklatma ve acil durdurma denetlenir; tur/çağrı sınırı vardır;
- adımın başarısını işçinin cümlesi değil, ardından motorun çalıştırdığı doğrulayıcılar belirler.

Adım 4 Görev 9 (`kirmizi_cizgi.v1`; `ctx.tek_karar`): HER çağrı (proje aracı ve dış araç) motorun tek karar kapısından
geçer (`ctx.gate`; risk sınıfı kullanılmaz); kapının dürüst sonucu (YAPILMADI…, ret notu) işçiye aynen gider;
ayrılmış `_gerekce` alanı araca gitmez; sonuç kırpması veri sınırını (`<dis_veri>`) kırmaz.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable

from core.redline import icerik
from core.task_engine import tek_karar as _tek_karar_acik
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
# Görev 9 (bayrak açık): kapının dürüst sonuçları. Onayı yalnız sistem, yalnız üç kırmızı çizgide sorar.
_TEK_KARAR_KURALI = ("- Araç sonucu \"YAPILMADI\" diyorsa (ertelendi, karantina, taslak, yapma) o iş yapılmadı: aynı "
                     "çağrıyı tekrarlama ve Eray'dan onay isteme (onayı yalnız sistem, yalnız üç kırmızı çizgide sorar); "
                     "planlanabilen öteki işi sürdür, özetinde yapılmayanı dürüstçe söyle.")
REDDEDILDI = "Kullanıcı onay vermedi. İşlem gerçekleştirilmedi. Aynı isteği başka sözcüklerle yeniden sorma."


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


def worker_system(tek_karar: bool | None = None) -> str:
    """İşçi sistem istemi; bayrak kapalıyken birebir eski (`WORKER_SYSTEM`)."""
    on = _tek_karar_acik() if tek_karar is None else tek_karar
    return f"{WORKER_SYSTEM}\n{_TEK_KARAR_KURALI}" if on else WORKER_SYSTEM


def build_messages(m, step, *, prev_summaries: list[str], notes: list[str], last_failure: str,
                   tek_karar: bool | None = None) -> list[dict]:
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
    return [{"role": "system", "content": worker_system(tek_karar)}, {"role": "user", "content": "\n".join(parts)}]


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
    if getattr(ctx, "tek_karar", False):
        return _tek_karar_yurut(name, args, ctx, spec, external)
    if spec is None:
        if external is not None:
            return external(name, args)
        return f"HATA: bilinmeyen araç '{name}'"
    if "_bozuk_json" in args:
        return "HATA: araç argümanları geçerli JSON değil; tekrar dene"
    risk = spec.risk(args, ctx)
    gate = getattr(ctx, "gate", None)
    if risk not in ("R0", "R1") and (gate is None or not gate(risk, name, args)):
        return REDDEDILDI
    return spec.handler(args, ctx)


def _tek_karar_yurut(name: str, args: dict, ctx: Any, spec, external) -> str:
    """Görev 9: her çağrı (proje aracı + dış araç) tek karar kapısından (`ctx.gate`); kapı yoksa çalışmaz. Araç kaydının
    `gorev` kanalı aracı (`core/arac`) kapıdan sonra YALNIZ burada yürütülür (kayıt, eski kayda ve dış araca göre önce)."""
    from core.arac import kayit

    arac = kayit.get(name)
    if arac is not None and "gorev" not in arac.kanallar:
        arac = None
    if spec is None and external is None and arac is None:
        return f"HATA: bilinmeyen araç '{name}'"
    if "_bozuk_json" in args:
        return "HATA: araç argümanları geçerli JSON değil; tekrar dene"
    gate = getattr(ctx, "gate", None)
    ok = gate(None, name, args) if gate is not None else False
    if not ok:
        return str(getattr(ok, "note", "") or "") or REDDEDILDI
    run_args = {k: v for k, v in args.items() if k != "_gerekce"}   # ayrılmış alan yalnız karara gider
    try:
        if arac is not None:
            res = arac.yurut(run_args, kayit.Baglam(gorev=ctx, cancel_event=getattr(ctx, "cancel_event", None)))
        elif spec is not None:
            res = spec.handler(run_args, ctx)
        elif external is not None:
            res = external(name, run_args)
        else:   # pragma: no cover — guarded above
            res = f"HATA: bilinmeyen araç '{name}'"
    finally:   # final dalga C1: araç gönderildiyse (hata / istisna dahil) kapının geçirdiği taşıma kalıcı kayda;
        tasinan = tuple(getattr(ctx, "tasinan_bekleyen", None) or ())   # var olmayan yolu varlık budaması düşürür
        if tasinan:
            ctx.tasinan_bekleyen = ()
            from core.turn import provenance

            provenance.note_moved(tasinan)
    return res


def run_step(m, step, ctx: Any, worker: Callable[[list, list], dict], *, prev_summaries: list[str] | None = None,
             notes: list[str] | None = None, last_failure: str = "", tool_names=None,
             external_tools: list[dict] | None = None, external: Callable[[str, dict], str] | None = None) -> StepOutcome:
    out = StepOutcome()
    tek = bool(getattr(ctx, "tek_karar", False))
    messages = build_messages(m, step, prev_summaries=prev_summaries or [], notes=notes or [],
                              last_failure=last_failure, tek_karar=tek)
    tools = REGISTRY.definitions(tool_names) + list(external_tools or [])
    if tek:   # ayrılmış `_gerekce` alanı (karantinada yargıca giden gerekçe; beyinle aynı tanım, Görev 8)
        from core.brain_tools import with_gerekce

        tools = with_gerekce(tools, True)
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
            # Bayrak açıkken kırpma veri sınırını kırmaz (kesim açık `<dis_veri>` bloğuna düşerse blok kapanır); eski
            # yol birebir `res[:RESULT_MAX]`.
            messages.append({"role": "tool", "tool_call_id": c["id"],
                             "content": icerik.kisalt(res, RESULT_MAX) if tek else res[:RESULT_MAX]})
    out.stopped = "sınır"
    out.summary = out.summary or f"tur sınırı ({MAX_ROUNDS}) doldu"
    return out
