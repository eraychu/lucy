"""Backup brain: when Claude truly fails, Lucy runs on the best-suited FREE model, knows it, and returns by herself.

Eray's decision (2026-11-29): "if the Anthropic API fails or credit runs out, connect her to the best-suited free model
and tell me". Since 2026-12-15 the brain is a setting (`llm.brain_model` / LUCY_BRAIN, `core/model_policy.py`): a
"backup period" is a fall BELOW the brain, whatever provider the brain is. This module is the one authority for that
state; the gateway only reports facts to it.

What it does
- `candidates(purpose)` (called by `llm_gateway.build_chain`): the backup pool for this call = the cheap pairs
  (`llm.cheap_model`), then the FREE candidates (`FREE_CANDIDATES`), keyed ones only, dead ids skipped, healthy first.
  Falling through only happens when the brain actually raised: a budget pause (`BudgetPaused`) is raised before any chain
  is built, so cost never moves her. The red-line judge keeps its written chain (its "no line" from an untrusted model is
  already treated as "there is a line", see `core/redline/judge.py`).
- The gateway reports: `note_primary_failure(exc)` / `note_primary_ok()` (a brain pair failed / answered),
  `note_served(provider, model, purpose)` (any answer). An answer for a brain-role purpose from a pair below the brain's
  first one makes the backup brain ACTIVE (`state()`): since when, which model, why. It is written to `logs/brain_fallback.jsonl` (enter / switch / leave) for the daily record, shown on `/pc`
  and the phone page, and is a plain fact in her self-knowledge (`fact_line`) plus one wake of her life loop: she tells
  Eray in her own words through the normal speech path. No scripted line exists.
- Return: the brain answering again ends it. While active, a background probe (one tiny call to the brain's first pair
  every `PROBE_SEC`) re-opens its slots (the gateway keeps a billing-failed key closed for the process) and ends the period when the
  call works, so topping up credit or a transient outage heals without a restart.
- Free candidates: `probe_free()` (all keyed ones, one tiny call each) is for explicit/diagnostic use; the backup period's
  loop probes ONLY the candidate in use, and not even that while a real answer proved it healthy (slice 6h: the old
  every-candidate-every-4-minutes probe spent ~1080 OpenRouter requests a day of the 1000 free ones). Other candidates are
  judged by real traffic (the gateway reports failures). A model that answered recently goes first, one that failed
  (404 / dead id) is skipped for `DEAD_SEC`. The ids in
  `FREE_CANDIDATES` were verified live on 2026-11-29 (not trusted from older code); `openrouter/free` (the router that
  picks a live free model) is the last resort when a specific id dies.
Engineering numbers only (probe cadence, dead-id memory); no behaviour clock.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from core.jarvis_log import get_logger, swallowed as _swallowed

log = get_logger("brain_fallback")

# (provider, model, label). Order = preference for Eray's own turns. Verified live 2026-11-29 (plain + tool call):
# nemotron-3-ultra 550B :free OK 2.8 s (OpenRouter free quota 1000 requests/day on this key), gemini-3.5-flash-lite OK
# 1.4 s (two project keys), groq gpt-oss-120b OK 0.4 s (free tier rejects very large prompts), ernie-5.5-flash :free OK.
# The cheap model (`llm.cheap_model`, Deploy DeepSeek today) stands before these in the pool (`model_policy.backup_pool`).
FREE_CANDIDATES: list[tuple[str, str, str]] = [
    ("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free", "Nemotron 3 Ultra 550B (ücretsiz)"),
    ("gemini", "gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite (ücretsiz)"),
    ("groq", "openai/gpt-oss-120b", "GPT-OSS 120B (Groq, ücretsiz)"),
    ("openrouter", "baidu/ernie-5.5-flash-preview:free", "ERNIE 5.5 Flash (ücretsiz)"),
    ("openrouter", "openrouter/free", "OpenRouter ücretsiz yönlendirici"),
]
# Background purposes (her own mind, summaries...) prefer the pools that are not Eray's daily 1000 free OpenRouter
# requests, so his turns keep them.
_BACKGROUND_FIRST = ("gemini", "groq")
# Display names of known paid pairs (any other pair: "model (provider)"; a Bedrock Claude id is named by its family).
_LABELS = {("deploy", "deepseek-ai/deepseek-v4.1-flash-1214"): "DeepSeek V4.1 Flash (Deploy)",
           ("deploy", "deepseek-ai/deepseek-v4.1-flash-1017"): "DeepSeek V4.1 Flash 1017 (Deploy)"}

PROBE_SEC = 240.0        # engineering: how soon a backup period first re-checks Claude (one tiny call); doubles per failure
PROBE_MAX_SEC = 1800.0   # ... up to this (slice 6h)
DEAD_SEC = 6 * 3600.0    # a candidate id that answered 404 (dead model) is skipped this long
HEALTH_SEC = 1800.0      # a candidate's last probe/answer counts this long

_LOCK = threading.RLock()
_S: dict = {"loaded": False, "active": False, "since": 0.0, "provider": "", "model": "", "label": "", "reason": "",
            "fail_t": 0.0, "fail": "", "fail_status": None, "served": 0, "told": False, "shown": False,
            "thread": None}
_HEALTH: dict[tuple[str, str], tuple[bool, float]] = {}   # (provider, model) -> (ok, t)
_DEAD: dict[tuple[str, str], float] = {}
_STOP = threading.Event()
_PROBE_CALL = None   # tests: callable(provider, model) -> None (raises on failure)
_PRIMARY_PROBE = None   # tests: callable() -> (ok, err)


# ---------------------------------------------------------------- files
def _state_file() -> Path:
    from core import data_paths

    return data_paths.data_file("JARVIS_BRAIN_FALLBACK_FILE", "brain_fallback.json")


def _history_file() -> Path:
    from core import jarvis_log

    return Path(jarvis_log.LOG_DIR) / "brain_fallback.jsonl"


def _history(event: str, now: float, **fields) -> None:
    """One line per enter / switch / leave; the daily digest reads it. Never raises."""
    try:
        p = _history_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        rec = {"t": round(now, 1), "ts": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), "event": event}
        rec.update(fields)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        _swallowed()


def _save() -> None:
    try:
        from core import data_paths

        data_paths.atomic_write_json(_state_file(), {k: _S[k] for k in ("active", "since", "provider", "model", "label",
                                                                          "reason", "served", "told")})
    except OSError:
        _swallowed()


def _load_once() -> None:
    """After a restart in the middle of a backup period the period continues (she was already on it)."""
    with _LOCK:
        if _S["loaded"]:
            return
        _S["loaded"] = True
        try:
            d = json.loads(_state_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(d, dict) and d.get("active") and isinstance(d.get("since"), (int, float)) \
                and time.time() - float(d["since"]) < 14 * 86400:
            for k in ("since", "provider", "model", "label", "reason", "served", "told"):
                if k in d:
                    _S[k] = d[k]
            _S["active"] = True
            _ensure_probe_thread()


# ---------------------------------------------------------------- classification
def classify(exc: BaseException | None) -> tuple[str, int | None]:
    """-> (plain Turkish reason, HTTP status or None). Only describes; the gateway already decided to fall through."""
    status = getattr(exc, "status_code", None)
    text = str(exc or "").lower()
    name = type(exc).__name__ if exc is not None else ""
    if status == 402 or any(h in text for h in ("insufficient balance", "insufficient credits", "payment required",
                                                 "credit balance", "insufficient_quota")):
        return "asıl beynin hesabında bakiye/kredi bitmiş görünüyor (ödeme hatası)", status
    if status in (401, 403):
        return "asıl beynin anahtarı geçersiz ya da reddedildi", status
    if status == 429:
        return "asıl beyin hız sınırına takıldı", status
    if isinstance(status, int) and status >= 500:
        return f"asıl beynin sunucusu hata veriyor (HTTP {status})", status
    if "timeout" in name.lower() or "timed out" in text:
        return "asıl beyin zaman aşımına uğradı", status
    if "connect" in name.lower() or "connection" in text or "network" in text:
        return "asıl beyne ağ üzerinden ulaşılamıyor", status
    return f"Claude yanıt vermedi ({name or 'hata'})", status


# ---------------------------------------------------------------- candidates
def _candidate_list() -> list[tuple[str, str, str]]:
    try:
        from core import model_policy

        extra = model_policy._load_config().get("free_fallback")
    except Exception:  # noqa: BLE001 - config trouble must not remove the safety net
        _swallowed()
        extra = None
    if isinstance(extra, list) and extra:
        out = []
        for it in extra:
            if isinstance(it, (list, tuple)) and len(it) >= 2:
                out.append((str(it[0]), str(it[1]), str(it[2]) if len(it) > 2 else str(it[1])))
        if out:
            return out
    return list(FREE_CANDIDATES)


def _has_keys(provider: str) -> bool:
    from core import llm_gateway

    return llm_gateway.has_keys(provider)


def candidates(purpose: str = "chat", now: float | None = None) -> list[tuple[str, str]]:
    """Free pairs usable now, best first: keyed providers only, dead ids skipped, recently-failed ones last."""
    t = time.time() if now is None else float(now)
    try:
        from core import llm_gateway

        background = purpose in llm_gateway.BUDGET_BACKGROUND
    except Exception:  # noqa: BLE001
        _swallowed()
        background = False
    from core import model_policy

    items = [(p, m) for p, m in model_policy.backup_pool() if _has_keys(p) and t - _DEAD.get((p, m), -1e18) > DEAD_SEC]
    if background:
        # The cheap model (Eray's Deploy credit, $105 on 2026-12-15) stays first: her own mind, the learner and the
        # critic on the weakest free model was a quality loss. Among the free pools, keep Eray's free OpenRouter
        # requests for his own turns.
        cheap = set(model_policy.cheap_pairs())
        items.sort(key=lambda pm: 0 if pm in cheap else (1 if pm[0] in _BACKGROUND_FIRST else 2))   # stable

    def bad(pm) -> int:
        ok_t = _HEALTH.get(pm)
        return 1 if ok_t and not ok_t[0] and t - ok_t[1] < HEALTH_SEC else 0

    items.sort(key=bad)   # stable: a probe-failed candidate goes behind the healthy ones, order otherwise kept
    return items


def label_for(provider: str, model: str) -> str:
    if provider == "bedrock":   # "eu.anthropic.claude-sonnet-4-6" -> "Claude Sonnet 4.6 (Amazon Bedrock)"
        from core import model_policy

        fam = model_policy.claude_family(model).replace("claude-", "").split("-")
        words = [w for w in fam if not w.startswith("v") and not w.isdigit() or len(w) == 1]
        name = " ".join(w.capitalize() for w in words if not w[:1].isdigit())
        ver = ".".join(w for w in fam if w.isdigit() and len(w) == 1)
        return f"Claude {name} {ver} (Amazon Bedrock)".replace("  ", " ")
    for p, m, lab in _candidate_list():
        if (p, m) == (provider, model):
            return lab
    return _LABELS.get((provider, model)) or f"{model} ({provider})"


# ---------------------------------------------------------------- gateway reports
def note_primary_failure(exc: BaseException | None, now: float | None = None) -> None:
    t = time.time() if now is None else float(now)
    reason, status = classify(exc)
    with _LOCK:
        _S["fail_t"], _S["fail"], _S["fail_status"] = t, reason, status


def note_primary_ok(now: float | None = None) -> None:
    _load_once()
    if _S["active"]:
        leave("Claude yeniden yanıt veriyor", now)
    elif _S["fail_t"]:
        with _LOCK:
            _S["fail_t"], _S["fail"] = 0.0, ""


def note_served(provider: str, model: str, purpose: str = "", now: float | None = None) -> None:
    """An answer for a brain-role purpose from a pair below the brain's first one = the brain failed (or is closed) for
    this call. The gateway reports every answer; this decides (so a closed brain key, dropped from the usable chain,
    still counts)."""
    from core import model_policy

    if (provider, model) == model_policy.brain_primary() or not _brain_first(purpose):
        return
    _load_once()
    t = time.time() if now is None else float(now)
    _HEALTH[(provider, model)] = (True, t)
    with _LOCK:
        _S["served"] = int(_S["served"]) + 1
        reason = _S["fail"] or _closed_reason() or "Claude şu an kullanılamıyor"
        if not _S["active"]:
            enter(provider, model, reason, t)
        elif (provider, model) != (_S["provider"], _S["model"]):
            _S.update(provider=provider, model=model, label=label_for(provider, model))
            _history("switch", t, provider=provider, model=model, purpose=purpose)
            _save()


def _brain_first(purpose: str) -> bool:
    """Does this purpose run on the brain (role brain / brain_only) with a configured brain key (so another answer means
    the brain was unavailable)?"""
    try:
        from core import llm_gateway, model_policy

        first = model_policy.brain_primary()
        if not first or model_policy.role_of(purpose) not in ("brain", "brain_only"):
            return False
        return bool(llm_gateway.slots_for(first[0]))
    except Exception:  # noqa: BLE001
        _swallowed()
        return False


def _closed_reason() -> str:
    """The gateway keeps a billing-failed brain key closed for the process (and 6 h across restarts): say why."""
    try:
        from core import llm_gateway, model_policy

        first = model_policy.brain_primary()
        slots = llm_gateway.slots_for(first[0]) if first else []
        if slots and all(s.disabled for s in slots):
            return classify(type("E", (Exception,), {"status_code": 402})())[0]
    except Exception:  # noqa: BLE001
        _swallowed()
    return ""


def note_free_failure(provider: str, model: str, exc: BaseException | None, now: float | None = None) -> None:
    """A free candidate failed: a dead id (404) is skipped for a long time, anything else just ranks it behind."""
    t = time.time() if now is None else float(now)
    _HEALTH[(provider, model)] = (False, t)
    if getattr(exc, "status_code", None) == 404 or "does not exist" in str(exc or "").lower():
        _DEAD[(provider, model)] = t


# ---------------------------------------------------------------- the period
def enter(provider: str, model: str, reason: str, now: float | None = None) -> None:
    t = time.time() if now is None else float(now)
    with _LOCK:
        if _S["active"]:
            return
        _S.update(active=True, since=t, provider=provider, model=model, label=label_for(provider, model),
                  reason=reason, told=False, shown=False)
    _history("enter", t, provider=provider, model=model, reason=reason)
    _save()
    log.warning(f"yedek beyin: {provider}/{model} ({reason}); asıl beyin dönünce kendiliğinden geri geçilecek")
    try:
        from core.system_log import system_log

        system_log("warning", "brain_fallback", f"yedek beyne geçildi: {provider}/{model} — {reason}")
    except Exception:  # noqa: BLE001
        _swallowed()
    _ensure_probe_thread()
    _wake_her(f"Beynin değişti: asıl beynine ulaşılamıyor ({reason}); şu an yedek bir modelle ({label_for(provider, model)}) "
              "düşünüyorsun.")


def leave(why: str = "", now: float | None = None) -> None:
    t = time.time() if now is None else float(now)
    with _LOCK:
        if not _S["active"]:
            return
        since, prov, model, served = float(_S["since"]), _S["provider"], _S["model"], int(_S["served"])
        _S.update(active=False, fail_t=0.0, fail="", served=0, told=False, shown=False)
    _history("leave", t, provider=prov, model=model, why=why, duration_sec=round(t - since), served=served)
    _save()
    log.info(f"yedek beyin bitti: {why} ({round(t - since)} sn, {served} yanıt)")
    try:
        from core.system_log import system_log

        system_log("info", "brain_fallback", f"asıl beyne dönüldü: {why}")
    except Exception:  # noqa: BLE001
        _swallowed()
    _wake_her("Claude yeniden yanıt veriyor; yedek beyinden asıl beynine döndün.")


def _wake_her(detail: str) -> None:
    """One wake of her life loop with the fact; what she says (if anything) is hers, through the normal speech path."""
    try:
        from core.mind import self_loop

        self_loop.uyandir("yedek_beyin", detail)
    except Exception:  # noqa: BLE001 - a wake never reaches the caller
        _swallowed()


# ---------------------------------------------------------------- views
def note_spoken(**_ignored) -> bool:
    """`LUCY_SPOKE`: her speech is recorded in one place (`mind.voice_gate.remember`). The first line she says after the
    news form of the fact reached a turn marks it told: from then on the fact is quiet self-knowledge (no word match on
    what she said; the fact was in front of her when she spoke, what she made of it is hers)."""
    with _LOCK:
        if not (_S["active"] and _S["shown"] and not _S["told"]):
            return False
        _S["told"] = True
    _save()
    return True


def state(now: float | None = None) -> dict:
    """For the pages: {"active", "since", "for_sec", "label", "model", "provider", "reason"}."""
    _load_once()
    t = time.time() if now is None else float(now)
    with _LOCK:
        if not _S["active"]:
            return {"active": False}
        return {"active": True, "since": _S["since"], "for_sec": round(max(0.0, t - float(_S["since"]))),
                "label": _S["label"], "model": _S["model"], "provider": _S["provider"], "reason": _S["reason"]}


def fact_line(now: float | None = None) -> str:
    """Her self-knowledge line (Turkish, a fact; empty when on Claude)."""
    s = state(now)
    if not s["active"]:
        return ""
    t = time.time() if now is None else float(now)
    dk = max(1, round((t - float(s["since"])) / 60))
    with _LOCK:
        told = bool(_S["told"])
        if not told:
            _S["shown"] = True   # the news form reached a turn; her next spoken line marks it told (`note_spoken`)
    if told:   # quiet self-knowledge: Eray already heard it from her; it answers a question, it is not news any more
        return (f"Beynin yedek modelde ({s['label']}; asıl beynine ulaşılamıyor: {s['reason']}), {dk} dakikadır; Eray'a bunu "
                "söyledin, biliyor. Sorarsa söylersin; kendiliğinden yeniden haber verme gereği yok.")
    return (f"Beynin şu an yedek: asıl beynine ulaşılamıyor ({s['reason']}); {dk} dakikadır yedek bir modelle "
            f"({s['label']}) düşünüyorsun, bu yüzden bazen daha yavaş ya da daha az keskin olabilirsin. Eray'ın bunu "
            "bilmesi önemli: henüz söylemediysen uygun bir anda kendi sözlerinle söyle. Asıl beynin yeniden çalışınca "
            "kendiliğinden asıl beynine dönersin; kırmızı çizgi kararlarında yedek model 'çizgi yok' diyemez, "
            "şüphede Eray'a sorulur.")


# ---------------------------------------------------------------- probes
def probe_free(now: float | None = None, only: list | None = None) -> dict:
    """One tiny call per keyed candidate; remembers who answered. Returns {"provider/model": ok}.
    `only` = [(provider, model)]: probe just those, and not even them while a real answer (or an earlier probe) proved them
    healthy within `HEALTH_SEC` (slice 6h: probing all of them every few minutes spent the free quota the backup brain
    lives on: 3 OpenRouter candidates x 240 s ~ 1080 requests a day against 1000)."""
    t = time.time() if now is None else float(now)
    res: dict = {}
    for p, m, _lab in _candidate_list():
        if only is not None:
            if (p, m) not in [(a, b) for a, b in only]:
                continue
            ok_t = _HEALTH.get((p, m))
            if ok_t and ok_t[0] and t - ok_t[1] < HEALTH_SEC:
                continue   # a real answer already says so: no request spent
        if not _has_keys(p):
            continue
        try:
            if _PROBE_CALL is not None:
                _PROBE_CALL(p, m)
            else:
                from core import llm_gateway

                slot = llm_gateway._pick(p)
                if slot is None:
                    raise RuntimeError("no slot")
                slot.client.chat.completions.create(model=m, messages=[{"role": "user", "content": "2+2?"}],
                                                    max_tokens=24, timeout=25)
            _HEALTH[(p, m)] = (True, t)
            res[f"{p}/{m}"] = True
        except Exception as exc:  # noqa: BLE001 - a dead candidate is data, not an error
            note_free_failure(p, m, exc, t)
            res[f"{p}/{m}"] = False
    return res


def probe_primary() -> tuple[bool, str]:
    """One tiny call to the brain's first pair that bypasses the gateway's closed-key state; success re-opens its slots."""
    if _PRIMARY_PROBE is not None:
        return _PRIMARY_PROBE()
    try:
        from core import llm_gateway as gw, model_policy

        first = model_policy.brain_primary()
        slots = gw.slots_for(first[0]) if first else []
        if not slots:
            return False, "beynin anahtarı yok"
        err = ""
        for s in slots:
            try:   # `live`: a short line without up-front thinking on every Claude shape (16 tokens leave no room for it)
                kw = gw._prepare(first[0], "live", {"model": first[1], "messages": [{"role": "user", "content": "ok?"}],
                                                    "max_tokens": 16})
                s.client.chat.completions.create(timeout=25, **kw)
            except Exception as exc:  # noqa: BLE001
                err = classify(exc)[0]
                continue
            s.disabled, s.cooldown, s.errors = False, 0.0, 0
            gw.billing_forget(first[0])        # only the provider that answered; another's empty balance stays known
            return True, ""
        return False, err
    except Exception as exc:  # noqa: BLE001
        _swallowed()
        return False, type(exc).__name__


def probe_wait_sec(failures: int) -> float:
    """Back-off between primary probes while on the backup brain: PROBE_SEC, doubling per consecutive failed probe, up to
    `PROBE_MAX_SEC` (a credit that stays empty for days costs ~48 tiny calls a day, not 360)."""
    return min(PROBE_MAX_SEC, PROBE_SEC * (2 ** max(0, min(int(failures), 12))))


def _in_use() -> list:
    with _LOCK:
        return [(_S["provider"], _S["model"])] if _S["active"] and _S["provider"] else []


def _probe_loop() -> None:
    """While on the backup brain: probe Claude (cheaply, with back-off) and the ONE candidate in use. Nothing is probed
    while Claude works (the loop only runs during a backup period and ends with it)."""
    failures = 0
    while not _STOP.is_set() and _S["active"]:
        if _STOP.wait(probe_wait_sec(failures)):
            return
        if not _S["active"]:
            return
        ok, err = probe_primary()
        if ok:
            leave("Claude yeniden yanıt verdi (kendi yoklamam)")
            return
        failures += 1
        _S["fail"] = err or _S["fail"]
        try:
            probe_free(only=_in_use())
        except Exception:  # noqa: BLE001
            _swallowed()


def _ensure_probe_thread() -> None:
    with _LOCK:
        th = _S.get("thread")
        if th is not None and th.is_alive():
            return
        _STOP.clear()
        th = threading.Thread(target=_probe_loop, name="brain-fallback-probe", daemon=True)
        _S["thread"] = th
        th.start()


def reset_for_tests() -> None:
    _STOP.set()
    with _LOCK:
        _S.update(loaded=True, active=False, since=0.0, provider="", model="", label="", reason="", fail_t=0.0, fail="",
                  fail_status=None, served=0, told=False, shown=False, thread=None)
    _HEALTH.clear()
    _DEAD.clear()


try:   # her speech has one record (`mind.voice_gate.remember` -> LUCY_SPOKE): the same single path the presence module uses
    from core import bus as _bus

    _bus.subscribe(_bus.LUCY_SPOKE, note_spoken, module="brain_fallback")
except (ImportError, AttributeError, ValueError):
    pass
