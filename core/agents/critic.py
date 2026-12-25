"""Critic — bağımsız değerlendirici.

Worker'ın cevabını, araç kanıtlarını ve Observer özetini alır; isteğe uygunluk,
kanıta dayanma ve güvenlik açısından değerlendirir. **Worker'dan farklı model
ailesiyle** çalışır (varsayılan: Gemini -> Groq -> DeepSeek).

İlke: şüphe varsa ONAYLA. Critic yalnızca açık çelişki/eksiklik görürse reddeder;
aksi halde kullanıcıyı gereksiz düzeltme turuyla bekletmiş oluruz.
"""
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
8) Reddedersen "kind" ile SEBEBİN türünü söyle:
   - "work": İŞİN KENDİSİ yapılmadı / eksik / yanlış ya da cevap kanıtla çelişiyor; çözüm için araçla yeniden bakmak
     gerekir. Bu durumda "missing" alanına hangi kanıtın eksik olduğunu (neye bakılmalı) tek cümleyle yaz.
   - "wording": İŞ DOĞRU ve kanıt var, ama cevabın BİÇİMİ isteğe uymuyor (uzunluk, cümle sayısı, ton, dil, gereksiz
     açıklama). Çözüm yalnızca cevabı yeniden yazmaktır; araç gerekmez.
9) ÇALIŞTIRILMAK YA DA GÖRÜLMEK ÜZERE YAPILAN İŞ (4. kuralın istisnası): bu turda çalıştırılacak/izlenecek/okunacak bir şey
   yaratıldı ya da değiştirildi (program, sayfa, belge, gönderilen mesaj...) ve kullanıcı çalışan/görünür bir sonuç
   bekliyorsa, cevap onu çekincesiz "bitti / çalışıyor / doğru çıktı" diye bildiremez: ARAÇ KANITLARINDA onu gerçekten
   çalıştırdığının ya da sonucunu GÖRDÜĞÜNÜN izi olmalı (çalıştırma çıktısı, açılan şeyin ekran/durum okuması, mesajın
   gerçekten göründüğü). Yalnızca yazma/açma komutunun başarılı dönmesi ya da dosyayı geri OKUMAK bunun kanıtı değildir.
   Bu iz yoksa reddet: kind="work", "missing" alanına neyin çalıştırılıp/görülüp neyin doğrulanacağını yaz.
   Cevap dürüstçe "denemedim / bakmadım" diyorsa yalan yoktur, ama iş yarımdır: yine kind="work" + "missing" (Lucy gidip
   kendisi dener). Kullanıcı yalnızca bir metin/dosya/taslak istediyse (çalışması beklenmeyen iş) bu kural uygulanmaz.
   Bu durumda "unverified": true yaz = TEK itirazın sonucun çalıştırılıp/görülmemesi olduğu; kanıtta işin YANLIŞ ya da
   bozuk olduğunu gösteren hiçbir şey yok. İş gerçekten yanlışsa/çelişkili kanıt varsa "unverified": false yaz.
10) YAPILDI DENEN EYLEM: cevap bir eylemin yapıldığını söylüyorsa (kurdum, erteledim, kapattım, sildim, gönderdim...),
   KANITLARDA o eylemi gerçekten yapan bir araç sonucu ya da SİSTEM KAYDI olmalı. O eylemi yapacak araç reddedildi,
   kapalı ya da hatalı döndüyse veya sistem kaydı "uygulamadı" diyorsa "yaptım" demek çelişkidir; "sohbette kabul
   ettim" diye yorumlayıp kurtarma. Aynı cevap bir yerde "yapamadım", başka yerde "yaptım" diyorsa da reddet:
   kind="work", "missing" alanına hangi iddianın kanıtsız olduğunu yaz.
11) KANIT SATIRLARI KISALTILMIŞTIR: uzun bir çıktının yalnız ilk kısmı görünür. Görünmeyen bir ayrıntı için "kanıt yok" diye
   reddetme; cevabın iddiası görünen kanıtla çelişmiyorsa ve araç hatasız döndüyse onayla.
SADECE şu JSON'u döndür (metin alanlarının içinde çift tırnak kullanma):
{"accepted": true|false, "score": 0-100, "reasons": ["kısa gerekçe"], "kind": "work|wording", "unverified": true|false,
 "missing": "work ise eksik kanıt, değilse boş", "fix_hint": "düzeltme için tek cümle" }"""

_ACC_RE = re.compile(r'"accepted"\s*:\s*"?(true|false)"?', re.IGNORECASE)
_SCORE_RE = re.compile(r'"score"\s*:\s*"?(\d{1,3})')
_KIND_RE = re.compile(r'"kind"\s*:\s*"\s*(work|wording)', re.IGNORECASE)
_REASONS_RE = re.compile(r'"reasons"\s*:\s*\[(.*?)\]\s*(?:,\s*"(?:kind|missing|fix_hint)"|\})', re.DOTALL)
_MISSING_RE = re.compile(r'"missing"\s*:\s*"(.*?)"\s*(?:,\s*"fix_hint"|\}|$)', re.DOTALL)
_UNV_RE = re.compile(r'"unverified"\s*:\s*"?(true|false)', re.IGNORECASE)
_HINT_RE = re.compile(r'"fix_hint"\s*:\s*"(.*?)"\s*\}?\s*$', re.DOTALL)
_DECODER = json.JSONDecoder()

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


def parse_verdict(raw: str) -> dict | None:
    """The critic's JSON verdict from raw model text, or None. Format work only (ADR-043): first a strict JSON object
    (the first one that decodes, so trailing prose or a code fence does not matter), then a field-by-field recovery
    for output that is nearly JSON (an unescaped quote inside a string broke `json.loads` on the live turn of
    2026-11-29 19:50). The recovery reads the verdict the model actually wrote; a verdict with no `accepted` field is
    None, never an acceptance."""
    text = str(raw or "")
    for m in re.finditer(r"\{", text):
        try:
            obj, _end = _DECODER.raw_decode(text, m.start())
        except ValueError:
            continue
        if isinstance(obj, dict):
            return obj
    acc = _ACC_RE.search(text)
    if not acc:
        return None
    out: dict = {"accepted": acc.group(1).lower() == "true"}
    sc = _SCORE_RE.search(text)
    if sc:
        out["score"] = min(100, int(sc.group(1)))
    kind = _KIND_RE.search(text)
    if kind:
        out["kind"] = kind.group(1).lower()
    unv = _UNV_RE.search(text)
    if unv:
        out["unverified"] = unv.group(1).lower() == "true"
    rs = _REASONS_RE.search(text)
    if rs:
        parts = re.split(r'"\s*,\s*"', rs.group(1).strip().strip('"'))
        out["reasons"] = [p.strip() for p in parts if p.strip()]
    ms = _MISSING_RE.search(text)
    if ms:
        out["missing"] = ms.group(1).strip()
    hn = _HINT_RE.search(text)
    if hn:
        out["fix_hint"] = hn.group(1).strip()
    return out


@dataclass
class Verdict:
    accepted: bool = True
    score: int = 70
    reasons: list[str] = field(default_factory=list)
    fix_hint: str = ""
    skipped: str = ""
    model: str = ""
    seconds: float = 0.0
    rejection: str = ""   # rejection kind chosen by the model: "work" (the job is unverified / wrong) | "wording" (answer form only)
    missing: str = ""   # for "work": the evidence that is missing (what to look at)
    unverified: bool = False   # the ONLY objection is "not run / not seen"; nothing says the work is wrong (never rolls back)

    def as_dict(self) -> dict:
        return {
            "accepted": self.accepted, "score": self.score, "reasons": self.reasons,
            "fix_hint": self.fix_hint, "skipped": self.skipped, "model": self.model,
            "seconds": self.seconds, "rejection": self.rejection, "missing": self.missing,
            "unverified": self.unverified,
        }


EVIDENCE_CHARS = 700   # per call: the event preview (110 chars) cut a listing before its sizes (work eval 2026-12-14)


def _call_lines(calls, limit: int) -> list[str]:
    """The turn's last calls with their FULL result text (bounded), not the 140-char event preview: a directory listing
    or a document read puts the facts an answer quotes past character 110, and the critic then rejected a true claim
    as "no evidence" (a rejection also rolls the turn's file changes back and re-runs the turn)."""
    from core import tool_result

    out = []
    for name, _args, res in list(calls)[-limit:]:
        txt = " ".join(tool_result.unwrap(str(res or "")).split())
        ok = tool_result.classify(str(res or ""), str(name)).ok
        out.append(f"- {name} ok={ok} :: {txt[:EVIDENCE_CHARS]}")
    return out


def _evidence(observation: dict | None, tool_log: list[dict] | None, limit: int = 8, calls=None) -> str:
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
    facts = [str(f) for f in (obs.get("facts") or []) if str(f).strip()]
    if facts:   # what the system itself did or did not do this turn (job controls): evidence like a tool result
        lines.append("SİSTEM KAYITLARI (bu turda sistemin gerçekten yaptığı/yapmadığı):")
        lines.extend(f"- {f[:240]}" for f in facts[:4])
    entries = (tool_log or [])[-limit:]
    if calls:
        lines.append("ARAÇ KANITLARI (son çağrılar; her sonucun ilk kısmı):")
        lines.extend(_call_lines(calls, limit))
    elif entries:
        lines.append("ARAÇ KANITLARI (son çağrılar):")
        for e in entries:
            lines.append(f"- {e.get('name')} ok={e.get('ok')} :: {str(e.get('preview', ''))[:110]}")
    if obs.get("tools") is not None:
        lines.append(f"Toplam araç çağrısı: {obs.get('tools')}")
    return "\n".join(lines) or "(araç kanıtı yok)"


# Doğrulama sözleşmesi olan araçlar: başarı sonucu kendi "(doğrulandı)" damgasını taşır (damga denetimi tek kaynakta:
# `tool_result.verified`; CT1 B8).
VERIFY_CONTRACT_TOOLS = frozenset({"browser_close", "close_app", "delete_file", "restore_file", "write_file"})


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


# Chat-loop evidence (step 3 of "one set of hands"): the FULL result text of each call, not the 140-char event preview.
# A stamp counts only from tools whose result text our own code writes at its head (an app's window title or a
# PowerShell output can contain any word further on).
STAMPED_TOOLS = VERIFY_CONTRACT_TOOLS | frozenset({"open_target"})
_STAMP_HEAD = 90                                 # engineering: where a tool's own stamp sits in its result
_TYPED_OK = "(yazılan metin değerde: evet)"      # tools/hands.state_text: the focused element now holds the text
_TYPED_MIXED = "değer yalnız yazılan metin: hayır"   # the field was not empty and still holds other content
# Pure input steps (pointer / key): they only prepare a later effect, so they need no proof of their own when another
# effectful call of the turn proved its effect; the red-line judge already vetted each of them.
INPUT_STEPS = frozenset({"click", "press", "move", "drag", "scroll", "tap"})
_HANDS_WARN = "DİKKAT:"                          # tools/hands: focus left the target / previous window not in front


def call_verified(name: str, text: str) -> bool:
    """Did this effectful call's own result prove its effect? Format work on our tools' fixed result lines."""
    from core import tool_result

    n = str(name or "").strip().lower()
    t = str(text or "")
    if not tool_result.classify(t, n).ok or _HANDS_WARN in t:
        return False
    if n in action_scope.OUTPUT_HEADERS:
        if not tool_result.unwrap(t).lstrip().startswith(action_scope.OUTPUT_HEADERS[n]):
            return False
        # A reopened PDF has no content comparison. A protected file omitted by the copy or archive
        # can matter to the goal even if all the remaining bytes checked out.
        return not any(note in t for note in ("içerik sözcük sözcük karşılaştırılmadı",
                                              "korumalı dosya kopyalanmadı", "korumalı/bağlantı dosyası arşive konmadı"))
    if n in STAMPED_TOOLS:   # "KAPANDI (doğrulandı): …", "Uygulama açıldı (doğrulandı: …" — before the first colon
        head = tool_result.unwrap(t).lstrip()[:_STAMP_HEAD].split(":", 1)[0]
        return "(" in head and tool_result.verified(head.split("(", 1)[1], n)
    if n == "type":
        return _TYPED_OK in t and _TYPED_MIXED not in t
    if n == "focus":
        return tool_result.unwrap(t).lstrip().startswith("FOCUSED ")
    body = tool_result.unwrap(t).lstrip()
    if n == "remember_fact":
        return body.startswith("BELLEĞE KAYDEDİLDİ (doğrulandı):")
    if n == "schedule_job":
        return body.startswith("Zamanlı görev kuruldu -> ID:")
    if n == "cancel_scheduled_job":
        low = body.casefold()
        return "zamanlı görev iptal edildi." in low and "bulunamadı" not in low
    return False


def evidence_turn(calls, observation: dict | None, goals: int = 0) -> bool:
    """Critic would be waste: every effectful call of the turn (`calls` = [(name, full_result_text)]) proved its own
    effect, at least one did, understanding's goal count (>= 1) does not exceed them, and the observer saw no anomaly.
    Read-only calls do not need proof. Otherwise False (the critic runs as today)."""
    if effect_anomalies(observation):
        return False
    acts = [(n, t) for n, t in calls or ()
            if _side_effect(n) or str(n or "").strip().lower() in STAMPED_TOOLS | {"type", "focus"}]
    proving = [(n, t) for n, t in acts if str(n or "").strip().lower() not in INPUT_STEPS]
    if not proving or not all(call_verified(n, t) for n, t in proving):
        return False
    return 1 <= goals <= len(proving)


def effect_anomalies(observation: dict | None) -> list:
    """Observer anomalies that cast doubt on an EFFECT: those without a tool (budget...) or about an effectful tool. A
    read-only tool's error or repeat (a failed OCR, a re-read after typing) does not make a verified effect doubtful."""
    out = []
    for a in (observation or {}).get("anomalies") or ():
        tool = str((a or {}).get("tool") or "").strip().lower()
        if not tool or _side_effect(tool) or tool in STAMPED_TOOLS | {"type", "focus"}:
            out.append(a)
    return out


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
        rejection="work",
        missing=f"son eylemin ({name}) sonucunda doğrulanmış kanıt: {reason[:160]}",
    )


def evaluate(goal: str, answer: str, observation: dict | None = None,
             tool_log: list[dict] | None = None, calls=None) -> Verdict:
    """Cevabı denetler. Gateway hatasında fail-open (onaylar) ve nedeni kaydeder.

    Economy mode no longer skips the check (audit 2026-12-13 D8): the critic judges Eray's own tool turns, and a
    saving that lets an unchecked claim reach him lowers quality (performance is not throttled). The `economy_mode`
    skip value stays readable by the callers (old verdicts, tests) but is no longer produced here."""
    cfg = agent_settings("critic")
    # Fail-open: yalnızca okuma/görme aracı varsa LLM'e gitme. Kanıt listesi
    # boşsa eski davranış korunur (çağıran zaten action turunda olmalı).
    entries = list(tool_log or [])
    if entries and not any(_is_action_tool(e.get("name")) for e in entries):
        return Verdict(accepted=True, skipped="read_only")

    user_prompt = (
        f"[KULLANICI İSTEĞİ]\n{str(goal)[:600]}\n\n"
        f"[ASİSTANIN CEVABI]\n{str(answer)[:1600]}\n\n"
        f"[KANITLAR]\n{_evidence(observation, tool_log, calls=calls)}\n\n"
        "Yukarıdakileri değerlendir ve SADECE JSON döndür."
    )
    t0 = time.monotonic()
    from core.llm_gateway import create

    messages = [{"role": "system", "content": _SYS}, {"role": "user", "content": user_prompt}]
    data, model, raw = None, "", ""
    for attempt in (1, 2):   # at most ONE retry, and only when the answer could not be read (no wait otherwise)
        try:
            resp = create(
                "critic",
                messages=messages,
                temperature=float(cfg.get("temperature", 0.0)),
                max_tokens=int(cfg.get("max_tokens", 4000)),   # adaptive thinking shares this budget (D8)
                # Kısa zaman aşımı: denetim yüzünden kullanıcı beklemesin; zaman aşımında fail-open.
                timeout=float(cfg.get("timeout", 45)),
                # Same as the red-line judge: JSON mode (Claude: JSON instruction; the OpenAI-compatible fallbacks:
                # `json_object`) so a stray quote or prose does not break the verdict.
                response_format={"type": "json_object"},
            )
            raw = (resp.choices[0].message.content or "").strip()
            model = getattr(resp, "model", "") or model
        except Exception as exc:
            # Fail-open on purpose: blocking would leave Eray with no answer at all. `skipped` keeps it NOT verified
            # (callers record nothing as checked), and the line below is the trace of an unchecked answer.
            log.warning(f"[CRITIC] denetlenmeden geçti (çağrı başarısız, fail-open; doğrulanmış sayılmaz): "
                        f"{type(exc).__name__}: {exc}")
            return Verdict(accepted=True, skipped=f"error:{type(exc).__name__}", score=0 if attempt > 1 else 70,
                           seconds=round(time.monotonic() - t0, 2))
        data = parse_verdict(raw)
        if isinstance(data, dict) and "accepted" not in data:
            # Bazı modeller (ör. gemini-3.5-flash-lite) şemayı birebir uygulamıyor:
            # {"status": "success", "message": ...} gibi eşdeğer alanlar dönebiliyor.
            # Yalnızca ONAY yönünde yorumluyoruz; emin değilsek aşağıdaki "denetlenmedi" yolu devrede.
            alt = data.get("status", data.get("verdict", data.get("result")))
            if isinstance(alt, bool):
                data["accepted"] = alt
            elif isinstance(alt, str):
                data["accepted"] = alt.strip().lower() in _ACCEPT_WORDS
        if isinstance(data, dict) and "accepted" in data:
            break
        if attempt == 1:
            log.warning(f"critic çıktısı çözülemedi, bir kez daha deneniyor: {raw[:120]}")
            messages = messages + [{"role": "user", "content": "Önceki cevap geçerli bir JSON nesnesi değildi. Aynı "
                                    "değerlendirmeyi yalnız geçerli JSON olarak yeniden yaz; metin alanlarında çift "
                                    "tırnak kullanma."}]
    if not isinstance(data, dict) or "accepted" not in data:
        # NOT REVIEWED, never "accepted": the answer goes out (Eray is not kept waiting) but `skipped` makes the
        # callers record nothing as verified (`outcome.accepted` False, no "unverified" status, no rollback) and
        # score 0 says no review happened (the default 70 once showed as "puan 70" on an unread verdict).
        log.warning(f"critic çıktısı çözülemedi, denetlenmedi olarak geçiliyor: {raw[:120]}")
        return Verdict(accepted=True, score=0, skipped="parse", model=model, seconds=round(time.monotonic() - t0, 2))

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
        rejection=(str(data.get("kind") or "").strip().lower() if str(data.get("kind") or "").strip().lower()
              in ("work", "wording") else ""),
        missing=str(data.get("missing") or "")[:300],
        # structural, from the model's own JSON field; only meaningful on a rejected "work" verdict
        unverified=(not accepted and str(data.get("kind") or "").strip().lower() == "work"
                    and str(data.get("unverified")).strip().lower() == "true"),
    )
