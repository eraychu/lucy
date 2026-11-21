"""Critic — bağımsız değerlendirici.

Worker'ın cevabını, araç kanıtlarını ve Observer özetini alır; isteğe uygunluk,
kanıta dayanma ve güvenlik açısından değerlendirir. **Worker'dan farklı model
ailesiyle** çalışır (varsayılan: Gemini -> Groq -> DeepSeek).

İlke: şüphe varsa ONAYLA. Critic yalnızca açık çelişki/eksiklik görürse reddeder;
aksi halde kullanıcıyı gereksiz düzeltme turuyla bekletmiş oluruz.
"""
from core.jarvis_log import swallowed as _swallowed
import json
import re
import time
from dataclasses import dataclass, field

from core.agents import action_scope
from core.jarvis_log import get_logger
from core.model_policy import agent_settings

log = get_logger("critic")

_SYS = """Sen bağımsız bir denetçisin; asistanın cevabını KULLANICI İSTEĞİ ve ARAÇ KANITLARINA göre değerlendirirsin.
Kurallar:
1) Cevap, kullanıcının istediği işi gerçekten yaptı mı?
2) Cevap, araç çıktısındaki kanıtla çelişiyor mu? (kanıt yokken "yaptım/gördüm/buldum" diyorsa çelişki)
3) Güvenlik/geri dönülemez işlem riski var mı?
4) Şüphedeysen ONAYLA. Yalnızca açık hata varsa reddet.
5) Kullanıcı mesajında bir araç adının geçmesi (see_screen, watch_context, windows vb.)
   o aracın çağrılmasını ZORUNLU KILMAZ. "Araç çağrılmadı" diye ASLA reddetme; cevabın
   doğruluğuna ve eldeki kanıta bak. Ekran/izleme sorularında sohbet cevabı yeterlidir.
6) Video izleme/yorumu görevlerinde "sessiz", "yorum yok", "değişiklik yok" GEÇERLİ bir
   sonuçtur; bunları reddetme.
7) Cevap kısa ama doğruysa kısalığı kusur sayma; yalnızca yanlış/kanıtsız iddiayı reddet.
SADECE şu JSON'u döndür:
{"accepted": true|false, "score": 0-100, "reasons": ["kısa gerekçe"], "fix_hint": "düzeltme için tek cümle" }"""

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)

# Şema dışı ama onay anlamına gelen değerler (status/verdict alanı için).
_ACCEPT_WORDS = {"success", "ok", "accepted", "accept", "pass", "passed", "approved",
                 "true", "uygun", "onaylandi", "onaylandı", "tamam"}

# Okuma/görme araçları yan etki üretmez; bunlar için critic LLM'i çalıştırmak
# "see_screen çağırmadın" gibi yanlış redler ve 2-3 sn gecikme üretiyordu.
_READ_ONLY_HINTS = (
    "see_screen", "watch_context", "read_file", "web_search", "windows", "ui_tree",
    "screenshot", "get_active_context", "browser_state", "get_context",
    "wait_for_screen_change", "read_text",
)


def _is_action_tool(name: str) -> bool:
    n = str(name or "").strip().lower()
    if not n:
        return False
    if any(h in n for h in _READ_ONLY_HINTS):
        return False
    return True


@dataclass
class Verdict:
    accepted: bool = True
    score: int = 70
    reasons: list[str] = field(default_factory=list)
    fix_hint: str = ""
    skipped: str = ""
    model: str = ""
    seconds: float = 0.0

    def as_dict(self) -> dict:
        return {
            "accepted": self.accepted, "score": self.score, "reasons": self.reasons,
            "fix_hint": self.fix_hint, "skipped": self.skipped, "model": self.model,
            "seconds": self.seconds,
        }


def _evidence(observation: dict | None, tool_log: list[dict] | None, limit: int = 8) -> str:
    lines = []
    obs = observation or {}
    if obs.get("anomalies"):
        lines.append("GÖZLEMCİ UYARILARI: " + "; ".join(
            f"{a.get('code')}({a.get('severity')}): {a.get('detail', '')[:90]}" for a in obs["anomalies"][:4]
        ))
    llm_view = obs.get("llm") or {}
    if isinstance(llm_view, dict) and llm_view.get("verdict"):
        lines.append(
            f"GÖZLEMCİ GÖRÜŞÜ (LLM): {llm_view.get('verdict')} — {str(llm_view.get('reason') or '')[:140]}"
        )
    entries = (tool_log or [])[-limit:]
    if entries:
        lines.append("ARAÇ KANITLARI (son çağrılar):")
        for e in entries:
            lines.append(f"- {e.get('name')} ok={e.get('ok')} :: {str(e.get('preview', ''))[:110]}")
    if obs.get("tools") is not None:
        lines.append(f"Toplam araç çağrısı: {obs.get('tools')}")
    return "\n".join(lines) or "(araç kanıtı yok)"


# Doğrulama sözleşmesi olan araçlar: başarı sonucu kendi "(doğrulandı)" damgasını taşır (damga denetimi tek kaynakta:
# `tool_result.verified`; CT1 B8).
VERIFY_CONTRACT_TOOLS = frozenset({"close_app", "delete_file", "restore_file", "write_file"})


def _side_effect(name) -> bool:
    n = str(name or "").strip().lower()
    return n in VERIFY_CONTRACT_TOOLS or action_scope.is_action_tool(n)


def verified_turn(tool_log: list | None, observation: dict | None, goals: int = 0, used=()) -> bool:
    """Denetçi bu turda israf mı? (CT1 B8, vizyon §19A) Yalnız şu durumda True:
    - turda en az bir yan etkili araç var; HER yan etkili araç doğrulama sözleşmelidir ve sonucu doğrulanmıştır
      (`tool_result.verified`; olayın `ok`'u da) — sözleşmesiz araçta (PowerShell, tıklama...) çıktıdaki "doğrulandı"
      sözcüğüne güvenilmez;
    - beynin bu turda çağırdığı her yan etkili araç (`used`, adıyla ve sayısıyla) doğrulanmış olaylarda vardır (olay
      kaybolduysa kanıt eksiktir);
    - Anlama'nın hedef sayısı (`goals`, yapısal alan; ADR-043) ≥ 1 ve doğrulanmış eylem sayısını aşmaz (istenen işin
      bir kısmı hiç yapılmadıysa denetçi görsün). Anlam yoksa `goals=0` → False;
    - gözlemci bu görev için anomali bildirmemiştir.
    Aksi halde False (denetçi bugünkü gibi çalışır)."""
    from collections import Counter

    from core import tool_result

    if (observation or {}).get("anomalies"):
        return False
    actions = []
    for e in tool_log or []:
        if isinstance(e, dict) and _side_effect(e.get("name")):
            actions.append((str(e.get("name") or "").strip().lower(), e))
    if not actions or not all(name in VERIFY_CONTRACT_TOOLS and bool(e.get("ok", True))
                              and tool_result.verified(e.get("preview"), name) for name, e in actions):
        return False
    if goals < 1 or goals > len(actions):
        return False
    have = Counter(name for name, _ in actions)
    want = Counter(str(n or "").strip().lower() for n in used or () if _side_effect(n))
    return all(have[n] >= k for n, k in want.items())


def last_action(tool_log: list | None) -> dict | None:
    """Turdaki son yan etkili araç olayı. Seçim denetimi açan izin listesiyle (`action_scope`, tek kaynak; brain_agent
    de onu kullanır) + doğrulama sözleşmeli araçlar."""
    for e in reversed(list(tool_log or [])):
        if not isinstance(e, dict):
            continue
        name = str(e.get("name") or "").strip().lower()
        if name in VERIFY_CONTRACT_TOOLS or action_scope.is_action_tool(name):
            return e
    return None


def action_ok(entry: dict | None) -> bool:
    """Son eylemin yapısal durumu `ok` mu? (`tool_result.classify`; olayın kendi `ok=False`'u da sayılır)"""
    if not entry:
        return False
    from core import tool_result

    return bool(entry.get("ok", True)) and tool_result.classify(entry.get("preview"), str(entry.get("name") or "")).ok


def reconcile(verdict: Verdict, llm_view: dict | None, tool_log: list | None) -> Verdict:
    """Gözlemci–denetçi uzlaşması (CT1 B7): gözlemci `fix`/`abort` derken denetçi kabul ettiyse son yan etkili araca
    bakılır: durumu `ok` değilse (unverified/error/denied/…) ya da doğrulama sözleşmeli bir araç "doğrulandı" damgası
    taşımıyorsa kabul kalkar (`fix_hint` = gözlemcinin gerekçesi; kurtarma `recovery.should_retry` sınırında bir tur
    dener). Sözleşmesiz araçların `ok` sonucunda gözlemcinin itirazı kabulü kaldırmaz. Gözlemci itiraz etmediyse,
    denetçi zaten reddettiyse, ekonomi kipi kabulüyse ya da turda yan etkili araç yoksa karar aynen döner."""
    if verdict is None or not verdict.accepted or not isinstance(llm_view, dict):
        return verdict
    if verdict.skipped == "economy_mode":
        return verdict
    if str(llm_view.get("verdict") or "").strip().lower() not in ("fix", "abort"):
        return verdict
    last = last_action(tool_log)
    if last is None:
        return verdict
    name = str(last.get("name") or "").strip().lower()
    from core import tool_result

    if action_ok(last) and (name not in VERIFY_CONTRACT_TOOLS or tool_result.verified(last.get("preview"), name)):
        return verdict
    reason = str(llm_view.get("reason") or "").strip()[:200] or "gözlemci kanıtla çelişki gördü"
    log.warning(f"[CRITIC] uzlaşma: denetçi kabulü kalktı — son eylem ({name}) doğrulanmış kanıt taşımıyor; "
                f"gözlemci: {reason[:100]}")
    return Verdict(
        accepted=False,
        score=min(int(verdict.score or 0), 40),
        reasons=[f"gözlemci: {reason}"[:160], f"son eylemin ({name}) doğrulanmış kanıtı yok"][:4],
        fix_hint=reason[:300],
        model=verdict.model,
        seconds=verdict.seconds,
    )


def evaluate(goal: str, answer: str, observation: dict | None = None,
             tool_log: list[dict] | None = None) -> Verdict:
    """Cevabı denetler. Gateway hatasında fail-open (onaylar) ve nedeni kaydeder."""
    cfg = agent_settings("critic")
    try:
        from core import metrics
        if metrics.economy_mode():
            return Verdict(accepted=True, skipped="economy_mode")
    except Exception:
        _swallowed()

    # Fail-open: yalnızca okuma/görme aracı varsa LLM'e gitme. Kanıt listesi
    # boşsa eski davranış korunur (çağıran zaten action turunda olmalı).
    entries = list(tool_log or [])
    if entries and not any(_is_action_tool(e.get("name")) for e in entries):
        return Verdict(accepted=True, skipped="read_only")

    user_prompt = (
        f"[KULLANICI İSTEĞİ]\n{str(goal)[:600]}\n\n"
        f"[ASİSTANIN CEVABI]\n{str(answer)[:1600]}\n\n"
        f"[KANITLAR]\n{_evidence(observation, tool_log)}\n\n"
        "Yukarıdakileri değerlendir ve SADECE JSON döndür."
    )
    t0 = time.monotonic()
    try:
        from core.llm_gateway import create
        resp = create(
            "critic",
            messages=[{"role": "system", "content": _SYS}, {"role": "user", "content": user_prompt}],
            temperature=float(cfg.get("temperature", 0.0)),
            max_tokens=int(cfg.get("max_tokens", 420)),
            # Kısa zaman aşımı: denetim yüzünden kullanıcı beklemesin; zaman aşımında fail-open.
            timeout=float(cfg.get("timeout", 12)),
            # response_format gönderilmiyor: bazı OpenAI-uyumlu sağlayıcılar bunu reddediyor/geciktiriyor.
        )
        raw = (resp.choices[0].message.content or "").strip()
        model = getattr(resp, "model", "")
    except Exception as exc:
        log.warning(f"critic çağrısı başarısız (fail-open): {exc}")
        return Verdict(accepted=True, skipped=f"error:{type(exc).__name__}", seconds=round(time.monotonic() - t0, 2))

    m = _JSON_RE.search(raw)
    data = {}
    if m:
        try:
            data = json.loads(m.group(0))
        except Exception:
            data = {}
    if isinstance(data, dict) and "accepted" not in data:
        # Bazı modeller (ör. gemini-3.5-flash-lite) şemayı birebir uygulamıyor:
        # {"status": "success", "message": ...} gibi eşdeğer alanlar dönebiliyor.
        # Yalnızca ONAY yönünde yorumluyoruz; emin değilsek fail-open zaten devrede.
        alt = data.get("status", data.get("verdict", data.get("result")))
        if isinstance(alt, bool):
            data["accepted"] = alt
        elif isinstance(alt, str):
            data["accepted"] = alt.strip().lower() in _ACCEPT_WORDS
    if not isinstance(data, dict) or "accepted" not in data:
        log.warning(f"critic çıktısı çözülemedi, fail-open: {raw[:120]}")
        return Verdict(accepted=True, skipped="parse", model=model, seconds=round(time.monotonic() - t0, 2))

    score = int(data.get("score") or (75 if data.get("accepted") else 40))
    reasons = [str(r)[:160] for r in (data.get("reasons") or [])][:4]
    accepted = bool(data.get("accepted")) and score >= 50
    return Verdict(
        accepted=accepted,
        score=score,
        reasons=reasons,
        fix_hint=str(data.get("fix_hint") or "")[:300],
        model=model,
        seconds=round(time.monotonic() - t0, 2),
    )
