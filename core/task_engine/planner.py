"""Görev planlayıcı — amaçtan doğrulanabilir plan (ADR-041).

Eski `core/task_planner.py` araç ve ortam bilmeden 2–5 adım çıkarıyor, başarıyı modelin cümlesinden tahmin ediyordu.
Burada planlayıcı (`mission_planner` rolü, güçlü model) şunları GÖRÜR: gerçek ortam (`env_probe`), kullanılabilir
araçlar, doğrulayıcı listesi, benzer işlerde doğrulanmış tarifler, Eray'ın notları, (yeniden planda) neyin neden
başarısız olduğu. Şunları ÜRETİR (JSON, şema denetimli, en fazla bir onarım denemesi):

    anlayış, varsayımlar, engelleyici sorular, yöntem seçenekleri (artı/eksi), seçilen yöntem + neden,
    son başarı ölçütleri (doğrulayıcı çağrıları), işin gerektirdiği kadar adım (her biri ≥1 doğrulayıcı)

Step 5 T4b (ADR-044): no step or method ceiling; a long job gets a long plan. Loops are stopped by the loop fuse and
the progress judge in the engine, never by plan size.

Step 5 MM4 (sub-agents, design §6): the model may emit a fan-out step `{"tur": "dagit", "alt_isler": [{baslik, hedef,
basari_olcutleri}]}` for genuinely divisible work (prompt rule, no keywords: ADR-043). Depth is 1 by structure: a
sub-agent's planner (`SYSTEM_ALT`, `alt=True`) has no fan-out and `validate(alt=True)` rejects one. A sub-agent's first
plan is the parent's item itself (`alt_plani`: no model call); only its replans reach the planner. Both system prompts
are static, so parallel children share one cached prefix; the child's ids and the root goal come after it (P3).

Kod cümle yazmaz (ADR-010): plan içeriği modelden gelir; burada yalnız yapı ve doğrulanabilirlik denetlenir.
"""
from __future__ import annotations

import inspect
import json
import re
from dataclasses import dataclass
from typing import Callable

from core.redline import icerik
from core.task_engine import verify
from core.task_engine.mission import Check, Mission, Step

_KURALLAR = """- Görevi anla. Sonucu belirgin biçimde değiştirecek ve makul bir varsayılanı OLMAYAN bir belirsizlik varsa
  "blocking_questions"a yaz; yoksa makul varsayımı "assumptions"a yaz ve devam et (Eray'ı gereksiz yere sorguya çekme).
- Birkaç yöntem düşün (ör. Python+pygame / HTML+JS / tkinter), ortamdaki GERÇEK araç ve paketlere göre artı-eksi
  yaz, en basit ve en güvenilir olanı seç. Kurulu olmayan pakete dayanan yöntemi, kurulu bir alternatif varsa seçme.
- Tüm dosyalar görevin çalışma klasöründe; yollar o klasöre GÖRELİ ("main.py", "src/tahta.py").
- "difficulty": işin gerçek zorluğunu SEN söyle: "routine" (sıradan, kısa, iyi bilinen iş: dosya düzenleme, küçük
  araç/betik, not/arşiv, tek kaynaktan bilgi) ya da "hard" (uzun, çok parçalı, belirsiz ya da hata maliyeti yüksek iş:
  büyük kod tabanı, uzun araştırma, geri alınamaz etkisi olan iş). Kendi hedefin küçükse "routine" yaz; abartma.
- Kod dosyaları kısa olsun (dosya başına en fazla ~200 satır; gerekirse modüllere böl).
- Başarı ölçütleri ve adım kontrolleri YALNIZ aşağıdaki doğrulayıcılardan oluşur; modelin "bitti" demesi kanıt değildir.
  Yazılım işinde en az bir derleme kontrolü ve en az bir çalıştırma kontrolü olsun (pygame için
  process_survives + env {"SDL_VIDEODRIVER": "dummy"}).
- Kullanıcının görmesi gereken bir şey varsa (ör. projeyi VS Code'da açmak, oyunu başlatmak) bunu ayrı bir adım yap.
- Bir uygulamanın penceresinde yapılacak iş (`ekranda_yap` araçlar arasındaysa: menü, form, çizim, 3B modelleme)
  doğrulanabilir adımlara bölünür; böyle bir adımın kontrolü `ekranda`dır: adım bitince pencerede görünmesi gereken
  hali görünür olgularla yaz ve pencereyi söyle. Uzun ekran işini tek adıma sıkıştırma: her doğrulanan adım, iş
  kesilirse kaldığı yerdir. Böyle işin dosyaları uygulamanın kaydettiği yerdedir; yalnız kod dosyaları çalışma klasöründe.
- Adım sayısı işin gerçek büyüklüğü kadar olsun (uzun iş uzun plan; yapay olarak birleştirme ya da bölme). Her adımın "intent"i, o adımı yapacak işçinin ne yapacağını açıkça söylesin; "tool_hints"
  yalnız verilen araç adlarından olsun."""
_DAGIT_KURALI = """- İş gerçekten birbirinden BAĞIMSIZ, aynı anda yürüyebilecek parçalara bölünüyorsa (ör. birkaç ayrı kaynağı ayrı ayrı
  incelemek) o adımı yardımcılara dağıtabilirsin: adıma "tur": "dagit" ve "alt_isler" yaz; her alt iş kendi başına
  doğrulanabilir bir hedef ve kendi başarı ölçütleriyle (doğrulayıcılar) ayrı bir yardımcıya gider, sonuçlarını sonraki
  adımda birleştirirsin. Küçük, kısa ya da sıralı işi ASLA dağıtma; ekran/pencere/fare gerektiren işi dağıtma. Yardımcı
  Eray'la konuşmaz; her yardımcı ana çalışma klasörünün altındaki kendi `alt/<alt_is>/` klasöründe çalışır ve dosyalarını
  oraya yazar. Bu yüzden alt işin üreteceği dosyaları dağıtım adımının kendi `checks` listesine değil, alt işin
  `basari_olcutleri` listesine yaz; sonraki birleştirme adımı ise özetlenen `alt/<alt_is>/` klasörlerinden okuyarak
  ana klasöre birleştirir."""
_SEMA = """JSON şeması:
{"difficulty": "routine" | "hard", "understanding": str, "assumptions": [str], "blocking_questions": [str],
 "methods": [{"name": str, "pro": str, "con": str}], "chosen": {"name": str, "why": str},
 "success_criteria": [{"kind": str, "params": {...}, "desc": str}],
 "steps": [{"title": str, "intent": str, "tool_hints": [str], "checks": [{"kind": str, "params": {...}, "desc": str}]}]}"""
_SEMA_DAGIT = """Dağıtılan adım (checks isteğe bağlı; her alt işin başarı ölçütleri en az bir doğrulayıcı):
{"tur": "dagit", "title": str, "intent": str, "checks": [...],
 "alt_isler": [{"baslik": str, "hedef": str, "basari_olcutleri": [{"kind": str, "params": {...}, "desc": str}]}]}"""

SYSTEM = f"""Sen Lucy'nin planlama zihnisin. Eray'ın verdiği TEK bir görevi, Lucy'nin bu bilgisayarda gerçekten
yapabileceği, her adımı kanıtla doğrulanabilen bir plana dönüştür. Yalnız JSON döndür.

Kurallar:
{_KURALLAR}
{_DAGIT_KURALI}

{_SEMA}
{_SEMA_DAGIT}"""
# MM4: a sub-agent's planner (replans only). Static: every child shares this prefix; its ids come in the user part.
SYSTEM_ALT = f"""Sen Lucy'nin planlama zihnisin; bir yardımcının (alt işin) planını yapıyorsun: ana görevin sana verilen
TEK parçası. Yalnız bu parçayı, her adımı kanıtla doğrulanabilen bir plana dönüştür. Yalnız JSON döndür.

Kurallar:
{_KURALLAR}
- Bu bir alt iştir: işi yeniden DAĞITMA (adımlarda "tur"/"alt_isler" yok). Eray'a soru sorma; belirsizliği makul
  varsayımla çöz. Alt işin başarı ölçütleri planda kalmalı.

{_SEMA}"""


@dataclass
class PlanResult:
    plan: dict | None
    error: str = ""
    raw: str = ""
    calls: int = 0
    difficulty: str = ""
    deepened: bool = False   # 6i: the plan was redone by the deep (Opus) planner because the first planner said "hard"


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
    except (TypeError, ValueError) as exc:
        return [f"{where}: {v.kind} parametreleri hatalı ({exc}); beklenen: {v.params}"]
    return []


def _alt_errors(s: dict, where: str, alt: bool) -> list[str]:
    """MM4 fan-out step: depth 1 (a sub-agent cannot fan out), every item a goal with its own verifiers."""
    items = s.get("alt_isler")
    if alt:
        return [f"{where}: alt iş yeniden dağıtamaz (derinlik 1)"]
    if not isinstance(items, list) or not items:
        return [f"{where}: dağıtılan adımın 'alt_isler' listesi gerekli"]
    errs: list[str] = []
    for j, it in enumerate(items):
        w = f"{where}.alt_isler[{j}]"
        if not isinstance(it, dict) or not str(it.get("baslik") or "").strip() or not str(it.get("hedef") or "").strip():
            errs.append(f"{w}: baslik/hedef eksik")
            continue
        olcut = it.get("basari_olcutleri")
        if not isinstance(olcut, list) or not olcut:
            errs.append(f"{w}: en az bir başarı ölçütü (doğrulayıcı) gerekli")
            continue
        for k, c in enumerate(olcut):
            errs += _check_errors(c, f"{w}.basari_olcutleri[{k}]")
    return errs


def is_dagit(s: dict) -> bool:
    return isinstance(s, dict) and (str(s.get("tur") or "") == "dagit" or bool(s.get("alt_isler")))


def validate(plan: dict | None, alt: bool = False) -> list[str]:
    """Yapı ve doğrulanabilirlik hataları (boş liste = geçerli). `alt`: a sub-agent's plan (no fan-out step)."""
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
    criteria = plan.get("success_criteria") or []
    if not isinstance(criteria, list):
        errs.append("success_criteria liste olmalı")
        criteria = []
    for i, c in enumerate(criteria):
        errs += _check_errors(c, f"success_criteria[{i}]")
    steps = plan.get("steps") or []
    if not isinstance(steps, list) or not steps:
        errs.append("'steps' en az bir adımlı liste olmalı")
    else:
        for i, s in enumerate(steps):
            if not isinstance(s, dict) or not s.get("title") or not s.get("intent"):
                errs.append(f"steps[{i}]: title/intent eksik")
                continue
            if is_dagit(s):   # its sub-agents' own verifiers are its checks; extra step checks are optional
                errs += _alt_errors(s, f"steps[{i}]", alt)
            if not isinstance(s.get("checks", []), list):
                errs.append(f"steps[{i}]: checks liste olmalı")
                continue
            if not is_dagit(s) and not s.get("checks"):
                errs.append(f"steps[{i}]: en az bir kontrol gerekli")
            for j, c in enumerate(s.get("checks") or []):
                errs += _check_errors(c, f"steps[{i}].checks[{j}]")
    for key in ("assumptions", "blocking_questions"):
        if not isinstance(plan.get(key, []), list):
            errs.append(f"'{key}' liste olmalı")
    return errs


def build_messages(goal: str, *, env_text: str, tools_text: str, skills_text: str = "", notes: tuple = (),
                   replan_context: str = "", critique: tuple = (), alt_ust: str = "",
                   criteria: tuple = (), fresh_notes: tuple = ()) -> list[dict]:
    """`alt_ust`: set for a sub-agent ("<child id> | <root id>: <root goal>"); its static `SYSTEM_ALT` comes first and
    the ids/root goal open the user part (shared cached prefix, P3)."""
    parts = [f"ALT İŞ ({alt_ust})", ""] if alt_ust else []
    parts += [f"GÖREV: {goal}", "", "ORTAM (gerçek):", env_text, "", "KULLANILABİLİR ARAÇLAR:", tools_text or "-", "",
              "DOĞRULAYICILAR:", verify.describe()]
    if skills_text:
        parts += ["", "BENZER İŞLERDE DOĞRULANMIŞ TARİFLER (uygunsa izle):", skills_text]
    if notes:
        parts += ["", "ERAY'IN EK İSTEKLERİ (sırayla uygula, çelişkide son düzeltme geçerli):", *[f"- {n}" for n in notes]]
    if criteria:
        parts += ["", "ÖNCEKİ BAŞARI ÖLÇÜTLERİ:" if fresh_notes else "ÖNCEKİ BAŞARI ÖLÇÜTLERİ (AYNEN korunmalı):"]
        for i, c in enumerate(criteria, 1):
            ck = _criterion(c)
            parts.append(f"{i}. {ck.kind} {_params_text(ck.params)}" + (f" — {ck.desc}" if ck.desc else ""))
        if fresh_notes:
            parts += ["YENİ NOTLAR:", *fresh_notes,
                      'Yalnız yeni notun açıkça değiştirdiği eski ölçütleri JSON üst alanında '
                      '"superseded_criteria": [{"index": 1, "note": "yeni notun tam metni"}] olarak belirt. '
                      'Bunları adımlardan ve success_criteria listesinden çıkar, güncel hedefi doğrula. '
                      'Ek isteklerde liste boş kalır. Diğer tüm ölçütleri koru.']
        else:
            parts += ["Bu ölçütlerin hiçbiri çıkarılamaz, yeni planın success_criteria listesinde hepsi bulunmalıdır."]
    if replan_context:
        label = ("ÖNCEKİ ÇALIŞMA (geçerli sonuçları koru, yalnız kalan işi planla):" if critique or fresh_notes
                 else "YENİDEN PLAN — hatanın nedenini incele, alternatifleri kanıtla karşılaştır:")
        parts += ["", label, icerik.sar("plan_gecmisi", replan_context)]
    if critique:   # T10: the end critic's gaps; the verified work stays, only the gaps are closed
        parts += ["", "SON ELEŞTİRİ — iş doğrulandı ama eleştirmen şu eksikleri buldu. Doğrulanmış adımlar ve mevcut "
                  "başarı ölçütleri korunur; yalnız bu eksikleri kapatan adımları (her biri doğrulayıcılı) planla; "
                  "gerekiyorsa mevcut ölçütleri koruyarak eksikleri de kanıtlayacak yeni başarı ölçütleri ekle:",
                  *[f"- {g}" for g in critique]]
    return [{"role": "system", "content": SYSTEM_ALT if alt_ust else SYSTEM},
            {"role": "user", "content": "\n".join(parts)}]


def own_llm(messages: list[dict]) -> str:
    """Planner of Lucy's OWN goal (one mind, ADR-065): she already stated the goal, its success criterion and the
    first step, so a Sonnet plan is enough (purpose `kendi_plani`); Eray's missions keep the Opus planner."""
    return _default_llm(messages, purpose="kendi_plani")


def deep_llm(messages: list[dict]) -> str:
    """6i: the deep planner (purpose `mission_planner_deep`, Opus): re-plans only what the first planner stated `hard`."""
    return _default_llm(messages, purpose="mission_planner_deep")


def difficulty_of(plan: dict | None) -> str:
    d = str((plan or {}).get("difficulty") or "").strip().lower() if isinstance(plan, dict) else ""
    return d if d in ("routine", "hard") else ""


_DERIN_ISTEK = ("Bu plan işin ZOR olduğunu söylüyor (difficulty: hard). Taslağı sıfırdan, daha derin düşünerek yeniden "
                "değerlendir: eksik ya da zayıf adımları, yanlış varsayımları ve doğrulanamayan kontrolleri düzelt; iyi "
                "olan kısmı koru. YALNIZ aynı şemaya uyan tek bir JSON nesnesi döndür.")


def _default_llm(messages: list[dict], purpose: str = "mission_planner") -> str:
    from core.llm_gateway import create

    # Budget from config/agents.json (`agents.<purpose>`): on Claude the adaptive thinking shares `max_tokens`
    # with the plan JSON, so the limit must leave room for both (the adapter also floors it at 16000 for adaptive).
    try:
        from core.model_policy import agent_settings

        cfg = agent_settings(purpose)
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        cfg = {}
    kw = dict(messages=messages, temperature=float(cfg.get("temperature", 0.2)),
              max_tokens=int(cfg.get("max_tokens", 16000)), timeout=float(cfg.get("timeout", 180)),
              response_format={"type": "json_object"})
    r = create(purpose, **kw)
    ch = r.choices[0]
    text = str(ch.message.content or "")
    if getattr(ch, "finish_reason", "") == "length":   # cut off by the token limit: the re-ask must say so
        _log().warning("mission_planner yanıtı token sınırında kesildi: model=%s", getattr(r, "model", "?"))
    if not text.strip():   # live-2 A4: an empty reply (e.g. a reasoning-only fallback model) must be visible
        thought = bool(getattr(ch.message, "reasoning_content", None))
        _log().warning("mission_planner boş yanıt: model=%s finish=%s reasoning=%s",
                       getattr(r, "model", "?"), getattr(ch, "finish_reason", "?"), thought)
        if thought and getattr(ch, "finish_reason", "") == "length":
            # 12-16 live: Deploy DeepSeek at "max" spent the whole budget thinking; retry with low thinking first.
            r = create(purpose, reasoning_effort="low", **kw)
            ch = r.choices[0]
            text = str(ch.message.content or "")
            _log().warning("mission_planner az düşünmeyle yeniden soruldu: %s",
                           "plan geldi" if text.strip() else f"yine boş (finish={getattr(ch, 'finish_reason', '?')})")
            if not text.strip() and getattr(ch, "finish_reason", "") == "length":
                # 12-18 live: even "low" hit finish=length on M47; drop to "none" so the JSON plan is emitted.
                r = create(purpose, reasoning_effort="none", **kw)
                ch = r.choices[0]
                text = str(ch.message.content or "")
                _log().warning("mission_planner düşünmesiz yeniden soruldu: %s",
                               "plan geldi" if text.strip() else f"yine boş (finish={getattr(ch, 'finish_reason', '?')})")
    return text


# Engineering limit: how much of an unparsable planner reply reaches the log (redacted).
_HAM_LOG = 600
_FORMAT_HATIRLATMA = ("Plan geçersiz: yanıtın tek bir JSON nesnesi değildi ({ne}). Açıklama, düşünce ya da kod bloğu "
                      "yazma; YALNIZ yukarıdaki şemaya uyan tek bir JSON nesnesi döndür. JSON yarım kaldıysa planı "
                      "daha kısa tut (kısa title/intent/desc) ve nesneyi mutlaka kapat.")
# Engineering bound: the first call plus at most two re-asks with the parse/validation error fed back to the model.
_PLAN_TRIES = 3


def _log():
    from core.jarvis_log import get_logger

    return get_logger("task_engine.planner")


def _ham_tarifi(raw: str) -> str:
    """Short, code-written description of an unparsable reply (visible in the failure reason; no reply text)."""
    t = str(raw or "").strip()
    if not t:
        return "boş yanıt"
    if t.startswith(("{", "```")):
        return f"bozuk ya da yarım kalmış JSON, {len(t)} karakter"
    return f"düz yazı, {len(t)} karakter"


def _ham_kaydet(raw: str, deneme: int) -> None:
    """live-2 A4: the raw planner reply of a parse failure goes to the log, redacted and bounded."""
    try:
        from core.secret_filter import redact

        t = str(raw or "")
        _log().warning("mission_planner JSON değil (deneme %d, %s): %r", deneme, _ham_tarifi(t),
                       redact(t[:_HAM_LOG]) + ("…" if len(t) > _HAM_LOG else ""))
    except (ImportError, ValueError, TypeError):
        pass


def make_plan(goal: str, *, env_text: str, tools_text: str, skills_text: str = "", notes: tuple = (),
              replan_context: str = "", llm: Callable[[list[dict]], str] | None = None,
              critique: tuple = (), alt_ust: str = "", cancelled: Callable[[], bool] | None = None,
              deep_llm: Callable[[list[dict]], str] | None = None,
              criteria: tuple = (), fresh_notes: tuple = ()) -> PlanResult:
    """Plan üret; geçersizse (JSON değil ya da şemaya uymuyor) hatayı modele geri gösterip en fazla iki kez yeniden iste
    (`_PLAN_TRIES`). `alt_ust`: a sub-agent's replan (no fan-out). A reply that is not JSON at all is logged (redacted,
    bounded) before the re-ask (live-2 A4). Only after the last attempt does planning fail, and the error names what was
    wrong (parse state or the schema/verifier errors) and how many calls were made.
    `cancelled`: checked between the calls; a cancelled mission gets no further call (error "iptal")."""
    llm = llm or _default_llm
    alt = bool(alt_ust)
    messages = build_messages(goal, env_text=env_text, tools_text=tools_text, skills_text=skills_text, notes=notes,
                              replan_context=replan_context, critique=tuple(critique or ()), alt_ust=alt_ust,
                              criteria=tuple(criteria or ()), fresh_notes=fresh_notes)
    convo, raw, errs = messages, "", []
    for call in range(1, _PLAN_TRIES + 1):
        raw = llm(convo)
        if cancelled is not None and cancelled():
            return PlanResult(None, error="iptal", raw=raw, calls=call)
        plan = _extract_json(raw)
        errs = validate(plan, alt)
        if not errs:
            res = PlanResult(plan, raw=raw, calls=call, difficulty=difficulty_of(plan))
            if (deep_llm is not None and not alt and res.difficulty == "hard"
                    and not (cancelled is not None and cancelled())):
                _deepen(res, convo, deep_llm, alt)
            return res
        if plan is None:   # not JSON at all (prose / empty / cut off): log it and name it in the error
            _ham_kaydet(raw, call)
            errs = [f"JSON nesnesi yok ({_ham_tarifi(raw)})"]
            ask = _FORMAT_HATIRLATMA.format(ne=_ham_tarifi(raw))
        else:
            ask = "Plan geçersiz. Şu hataları düzeltip YALNIZ geçerli JSON döndür:\n- " + "\n- ".join(errs[:12])
        if call == _PLAN_TRIES:
            break
        shown = [{"role": "assistant", "content": raw[:6000]}] if str(raw or "").strip() else []
        convo = messages + shown + [{"role": "user", "content": ask}]
    return PlanResult(None, error="; ".join(errs[:6]) + f" [{_PLAN_TRIES} denemede düzelmedi]", raw=raw,
                      calls=_PLAN_TRIES)


def _same_deep_model() -> bool:
    """True when `mission_planner_deep` resolves to the exact same primary (provider, model) as `mission_planner`
    (e.g. Deploy DeepSeek on both): a second full planning call on the identical model wastes 30–70 s without upgrading."""
    try:
        from core.model_policy import chain_for

        c1 = chain_for("mission_planner")
        c2 = chain_for("mission_planner_deep")
        return bool(c1 and c2 and c1[0] == c2[0])
    except (ImportError, OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def _deepen(res: PlanResult, convo: list[dict], deep_llm_fn, alt: bool) -> None:
    """One deep re-plan of a plan the first planner called hard; any failure keeps the first (valid) plan."""
    if deep_llm_fn is deep_llm and _same_deep_model():
        return
    try:
        shown = [{"role": "assistant", "content": res.raw[:6000]}, {"role": "user", "content": _DERIN_ISTEK}]
        raw2 = deep_llm_fn(convo + shown)
        plan2 = _extract_json(raw2)
        res.calls += 1
        if plan2 is not None and not validate(plan2, alt):
            plan2.setdefault("difficulty", "hard")
            res.plan, res.raw, res.deepened, res.difficulty = plan2, raw2, True, difficulty_of(plan2) or "hard"
    except Exception as exc:  # noqa: BLE001 - the first plan is valid; a failed deep pass never fails the mission
        _log().warning("derin plan alınamadı, ilk plan kalıyor (%s)", type(exc).__name__)


def _checks(items) -> list[Check]:
    return [Check(kind=str(c["kind"]), params=dict(c.get("params") or {}), desc=str(c.get("desc") or ""))
            for c in (items or [])]


def _criterion(c: Check | dict) -> Check:
    if isinstance(c, Check):
        return Check(kind=str(c.kind), params=dict(c.params or {}), desc=str(c.desc or ""))
    if isinstance(c, dict):
        return Check(kind=str(c.get("kind") or ""), params=dict(c.get("params") or {}), desc=str(c.get("desc") or ""))
    return Check(kind=str(c or ""))


def _params_text(params) -> str:
    try:
        return json.dumps(params, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                          default=str)
    except (TypeError, ValueError):
        return str(params)


def _criterion_key(c: Check | dict) -> tuple[str, str]:
    ck = _criterion(c)
    return ck.kind, _params_text(ck.params)


def merge_criteria(existing, proposed) -> list[Check]:
    """Keep every existing success criterion (same order and content) and append genuinely new proposed ones.
    Identity is stable `kind` + canonical `params` (desc is display text only), so a replan can neither drop an old
    unverified outcome nor duplicate an equivalent criterion under reordered params."""
    merged: list[Check] = []
    seen: set[tuple[str, str]] = set()
    for c in existing or []:
        ck = c if isinstance(c, Check) else _criterion(c)
        merged.append(ck)
        seen.add(_criterion_key(ck))
    for c in proposed or []:
        ck = _criterion(c)
        key = _criterion_key(ck)
        if key in seen:
            continue
        merged.append(ck)
        seen.add(key)
    return merged


def apply_plan(m: Mission, plan: dict, keep_done: bool = False, *, fresh_notes: tuple = ()) -> None:
    """Planı göreve yaz. Yeniden planda doğrulanmış adımlar ve Eray'ın onayını bekleyen adımlar (Görev 9 F12; bekleyen iş
    yeniden plana düşüp kaybolmasın) korunur, kalan adımlar yenisiyle değişir."""
    done = [s for s in m.steps if s.status in ("doğrulandı", "onay_bekliyor")] if keep_done else []
    m.zorluk = difficulty_of(plan) or m.zorluk
    m.understanding = str(plan.get("understanding") or "")[:600]
    m.assumptions = [str(a)[:200] for a in (plan.get("assumptions") or [])][:8]
    m.open_questions = [str(q)[:200] for q in (plan.get("blocking_questions") or [])][:3]
    chosen = plan.get("chosen") or {}
    m.method = {"chosen": str(chosen.get("name") or "")[:120], "why": str(chosen.get("why") or "")[:300],
                "alternatives": [{k: str(x.get(k) or "")[:200] for k in ("name", "pro", "con")}
                                 for x in (plan.get("methods") or []) if isinstance(x, dict)]}
    # Technical replans cannot retire obligations. Only a reference to this snapshot's new user input can.
    changes = plan.get("superseded_criteria")
    retired = {x["index"] for x in changes if isinstance(x, dict) and type(x.get("index")) is int
               and x.get("note") and x["note"] in fresh_notes} if isinstance(changes, list) else set()
    kept = [c for i, c in enumerate(m.success_criteria, 1) if i not in retired]
    m.success_criteria = merge_criteria(kept, plan.get("success_criteria") or [])
    new_steps = [Step(idx=0, title=str(s["title"]), intent=str(s["intent"]),
                      tool_hints=[str(t) for t in (s.get("tool_hints") or [])][:8], checks=_checks(s.get("checks")),
                      alt_isler=_alt_items(s) if is_dagit(s) else [])
                 for s in plan.get("steps") or []]
    m.steps = done + new_steps
    for i, s in enumerate(m.steps):
        s.idx = i
    m.cursor = len(done)
    m.touch()


def _alt_items(s: dict) -> list[dict]:
    return [{"baslik": str(it.get("baslik") or ""), "hedef": str(it.get("hedef") or ""),
             "basari_olcutleri": [dict(c) for c in (it.get("basari_olcutleri") or []) if isinstance(c, dict)],
             "mid": ""}
            for it in (s.get("alt_isler") or []) if isinstance(it, dict)]


def same_alt_request(item: dict, previous: dict) -> bool:
    if (item.get("baslik"), item.get("hedef")) != (previous.get("baslik"), previous.get("hedef")):
        return False
    return {_criterion_key(c) for c in item.get("basari_olcutleri") or ()} == {
        _criterion_key(c) for c in previous.get("basari_olcutleri") or ()}


def alt_plani(item: dict) -> dict:
    """MM4: a sub-agent's first plan is its parent's item itself (no model call, P3): one step whose checks are the
    item's verifiers, the same verifiers as the success criteria. Replans go through the planner (`SYSTEM_ALT`)."""
    olcut = [dict(c) for c in (item.get("basari_olcutleri") or []) if isinstance(c, dict)]
    return {"understanding": str(item.get("hedef") or ""), "assumptions": [], "blocking_questions": [],
            "methods": [{"name": "alt iş", "pro": "ana görevin ayırdığı bağımsız parça", "con": "-"}],
            "chosen": {"name": "alt iş", "why": "ana görevin planında ayrıldı"},
            "success_criteria": olcut,
            "steps": [{"title": str(item.get("baslik") or "alt iş"), "intent": str(item.get("hedef") or ""),
                       "tool_hints": [], "checks": olcut}]}
