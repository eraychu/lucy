"""
Gecikme ölçümü (B7) ve API kullanım sayacı (B8).

- Her kullanıcı turu için aşama süreleri (router, hafıza, LLM turları, araçlar...) ölçülür,
  konsola tek satır yazılır ve logs/metrics.jsonl dosyasına eklenir.
- Her sağlayıcının (DeepSeek, Gemini, Groq, Cartesia, OpenRouter...) günlük kullanımı
  data/usage.json içinde tutulur (token, çağrı, ses saniyesi, TTS karakteri).
- İsteğe bağlı günlük token bütçesi: JARVIS_DAILY_TOKEN_BUDGET (0 = kapalı). Bütçe dolunca
  "tasarruf modu" açılır: gereksiz arka plan LLM çağrıları (hafıza öğrenme, canlı tepki
  cümleleri, uzun özetler) atlanır.
"""
import atexit
from core.jarvis_log import swallowed as _swallowed
import json
import threading
import time
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
from core.data_paths import log_dir as _log_dir

LOG_DIR = _log_dir()
TURN_LOG = LOG_DIR / "metrics.jsonl"
from core.data_paths import data_file as _data_file  # noqa: E402
USAGE_PATH = _data_file("JARVIS_USAGE_FILE", "usage.json")   # testler: temp

from core import config as _config  # noqa: E402
DAILY_TOKEN_BUDGET = _config.get("metrics.daily_token_budget")

_LOCK = threading.RLock()
_usage = None
_dirty = False
_last_save = 0.0
_warned = {"80": False, "100": False}
_lat: dict[str, list[float]] = {}
_PENDING = threading.local()
_MAX_TURN_CALLS = 60   # per-call rows kept in a turn's jsonl record


# ----------------------------------------------------------------------------- the one real ledger (slice 6d)
# Every dollar Lucy or anything she starts spends must land in `data/usage.json`. Her own process writes it directly.
# A standalone process (a tool, a script, an automated Lucy run on an isolated data root) has its own temp / private
# data dir, so it appends each call's cost to `data/usage_extern.jsonl` of the REAL repo instead (tagged `dev:<purpose>`);
# her process merges that journal into the ledger (exactly once: the byte offset lives in the ledger). Tests never
# write it (their log dir / usage file is their own) — `extern_writer()` is False there.
EXTERN_NAME = "usage_extern.jsonl"


def extern_path() -> Path:
    return BASE_DIR / "data" / EXTERN_NAME


def extern_writer() -> bool:
    """Does THIS process owe its spend to the real ledger through the journal (not through `usage.json` itself)?"""
    from core import data_paths

    # A test is recognised by its own usage file (run_all sets one for every test) or by `under_tests()` below. A private
    # log dir alone is NOT a test: eval and rehearsal copies (intel_eval, chat_eval, rehearsals) set one, and that rule
    # kept their real Claude spend out of the journal until 2026-12-14 (most of the drained credit was never recorded).
    if data_paths.env_set("JARVIS_NO_EXTERN_LEDGER") or data_paths.env_set("JARVIS_USAGE_FILE"):
        return False
    if data_paths.under_tests():
        return False
    return not data_paths.real_data()      # Lucy's own process writes the ledger itself


def _extern_append(purpose: str, model: str, usd: float, tokens: dict | None) -> None:
    import os
    import sys

    try:
        from core import data_paths

        row = {"t": round(time.time(), 3), "gun": _today(), "amac": str(purpose or "?"), "model": str(model or "?"),
               "usd": round(float(usd), 6), "tok": dict(tokens or {}),
               "kaynak": (data_paths.automated_tag() or os.path.basename(sys.argv[0] or "") or "?")[:60]}
        p = extern_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 — a ledger line must never break a model call
        _swallowed()


_EXT = {"next": 0.0}


def _is_ledger_owner() -> bool:
    from core import data_paths

    return bool(data_paths.real_data() and not data_paths.under_tests() and not data_paths.env_set("JARVIS_USAGE_FILE")
                and not data_paths.env_set("JARVIS_NO_EXTERN_LEDGER"))


def extern_merge(force: bool = False) -> int:
    """Her process only: fold the journal lines written by other processes since the last merge into the ledger
    (`maliyet`, the month, `amaç_ayrım` as `dev:<purpose>`, `model_tokens`). Returns the number of lines merged."""
    global _dirty
    if not _is_ledger_owner():
        return 0
    now = time.monotonic()
    if not force and now < _EXT["next"]:
        return 0
    _EXT["next"] = now + 10.0
    p = extern_path()
    try:
        size = p.stat().st_size
    except OSError:
        return 0
    n = 0
    with _LOCK:
        data = _load()
        off = int(data.get("extern_off") or 0)
        if size <= off:
            return 0
        try:
            with open(p, "rb") as f:
                f.seek(off)
                chunk = f.read()
        except OSError:
            return 0
        end = chunk.rfind(b"\n")
        if end < 0:
            return 0
        for ln in chunk[:end + 1].decode("utf-8", "replace").splitlines():
            try:
                r = json.loads(ln)
                usd = float(r.get("usd") or 0.0)
                gun = str(r.get("gun") or _today())
                day = data["days"].setdefault(gun, {})
                cost = day.setdefault("maliyet", {"toplam_usd": 0.0, "model": {}})
                model = str(r.get("model") or "?")
                cost["toplam_usd"] = round(float(cost.get("toplam_usd", 0.0)) + usd, 6)
                by_model = cost.setdefault("model", {})
                by_model[model] = round(float(by_model.get(model, 0.0)) + usd, 6)
                cost["dis_usd"] = round(float(cost.get("dis_usd", 0.0)) + usd, 6)
                aylar = data.setdefault("aylar", {})
                ay = aylar.setdefault(gun[:7], {"toplam_usd": 0.0, "kendi_is_usd": 0.0})
                ay["toplam_usd"] = round(float(ay.get("toplam_usd") or 0.0) + usd, 6)
                tok = r.get("tok") or {}
                purpose = "dev:" + str(r.get("amac") or "?")
                bp = day.setdefault("amaç_ayrım", {}).setdefault(
                    purpose, {"n": 0, "uncached": 0, "cache_read": 0, "cache_write": 0, "out": 0, "usd": 0.0})
                bp["n"] += 1
                bp["usd"] = round(float(bp.get("usd", 0.0)) + usd, 6)
                for k, key in (("uncached", "uncached"), ("cache_read", "cache_read"), ("out", "out")):
                    bp[k] += int(tok.get(key) or 0)
                bp["cache_write"] += int(tok.get("cache_write_5m") or 0) + int(tok.get("cache_write_1h") or 0)
                _add_model_tokens(day, model, tok)
                n += 1
            except (ValueError, TypeError, KeyError, AttributeError):
                _swallowed()
        data["extern_off"] = off + end + 1
        _dirty = n > 0 or _dirty
    if n:
        _save()
    return n


_TOKEN_KEYS = ("uncached", "cache_write_5m", "cache_write_1h", "cache_read", "out")


def _add_model_tokens(day: dict, model: str, tok: dict | None) -> None:
    """Per model the five token columns the console shows (uncached input, cache write 5m / 1h, cache read, output) —
    so a day can be set side by side with the console's CSV with nothing external needed."""
    row = day.setdefault("model_tokens", {}).setdefault(model or "?", {"n": 0, **{k: 0 for k in _TOKEN_KEYS}})
    row["n"] += 1
    for k in _TOKEN_KEYS:
        row[k] += int((tok or {}).get(k) or 0)


def note_model_tokens(model: str, tok: dict | None) -> None:
    """Token columns of one recorded call, per model (also for models with no known price: they show $0.00 but their
    tokens are here, so the gap is visible)."""
    global _dirty
    try:
        with _LOCK:
            _add_model_tokens(_day(), model, tok)
            _dirty = True
    except Exception:  # noqa: BLE001
        _swallowed()


# ----------------------------------------------------------------------------- kullanım sayacı
def _today():
    return date.today().isoformat()


def _load():
    global _usage
    if _usage is not None:
        return _usage
    try:
        _usage = json.loads(USAGE_PATH.read_text(encoding="utf-8"))
        if not isinstance(_usage, dict) or "days" not in _usage:
            _usage = {"days": {}}
    except Exception:
        _usage = {"days": {}}
    return _usage


def _day():
    data = _load()
    days = data["days"]
    d = days.setdefault(_today(), {})
    if len(days) > 21:
        for old in sorted(days)[:-21]:
            days.pop(old, None)
    return d


def today_cost_usd() -> float:
    """Estimated spend recorded so far today ($, all models)."""
    extern_merge()
    with _LOCK:
        cost = _day().get("maliyet")
        return float(cost.get("toplam_usd") or 0.0) if isinstance(cost, dict) else 0.0


def _save(force=False):
    global _dirty, _last_save
    with _LOCK:
        if not _dirty:
            return
        if not force and (time.time() - _last_save) < 20:
            return
        try:
            USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
            data = dict(_load())
            data["latency"] = {
                k: {"n": len(v), "ort": round(sum(v) / len(v), 2), "p95": round(sorted(v)[int(len(v) * 0.95) - 1 if len(v) > 1 else 0], 2)}
                for k, v in _lat.items() if v
            }
            USAGE_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            _dirty = False
            _last_save = time.time()
        except Exception:
            _swallowed()


atexit.register(lambda: _save(force=True))


def cached_input(usage) -> int:
    """Cache-read input tokens whatever the provider calls them: DeepSeek's native `prompt_cache_hit_tokens`, or the
    OpenAI shape `prompt_tokens_details.cached_tokens` (Deploy and other OpenAI-compatible hosts). Without the second
    form a cached backup-brain call was booked at the full input price."""
    if usage is None:
        return 0
    def pick(obj, key):
        return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
    try:
        hit = int(pick(usage, "prompt_cache_hit_tokens") or 0)
        if hit:
            return hit
        det = pick(usage, "prompt_tokens_details")
        return int((pick(det, "cached_tokens") if det is not None else 0) or 0)
    except (TypeError, ValueError):
        return 0


def _get(usage, name):
    if name == "prompt_cache_hit_tokens":
        return cached_input(usage)
    if usage is None:
        return 0
    if isinstance(usage, dict):
        return int(usage.get(name) or 0)
    return int(getattr(usage, name, 0) or 0)


def record_llm(provider, purpose, usage):
    """Bir LLM yanıtının token kullanımını kaydeder (hata vermez)."""
    global _dirty
    try:
        pt = _get(usage, "prompt_tokens")
        ct = _get(usage, "completion_tokens")
        hit = _get(usage, "prompt_cache_hit_tokens")
        # `prompt` counts input + cache read + cache write (provider contract); the split keeps them apart so a
        # cache-heavy turn is not mistaken for a big uncached one. New fields only; old readers see the same totals.
        write = _get(usage, "cache_write_5m_tokens") + _get(usage, "cache_write_1h_tokens")
        split = {"uncached": max(0, pt - hit - write), "cache_read": hit, "cache_write": write, "out": ct}
        with _LOCK:
            prov = _day().setdefault(provider, {"calls": 0, "prompt": 0, "completion": 0, "cached": 0})
            prov["calls"] += 1
            prov["prompt"] += pt
            prov["completion"] += ct
            prov["cached"] += hit
            prov["cache_write"] = prov.get("cache_write", 0) + write
            purposes = _day().setdefault("amaç", {})
            purposes[purpose] = purposes.get(purpose, 0) + pt + ct
            by_p = _day().setdefault("amaç_ayrım", {}).setdefault(
                purpose, {"n": 0, "uncached": 0, "cache_read": 0, "cache_write": 0, "out": 0, "usd": 0.0})
            by_p["n"] += 1
            for k, v in split.items():
                by_p[k] += v
            t = _cur_turn()
            call = {"amaç": purpose, "provider": provider, **split, "usd": 0.0}
            if t is not None:
                t.tokens += pt + ct
                for k, v in split.items():
                    t.split[k] += v
                if len(t.calls) < _MAX_TURN_CALLS:
                    t.calls.append(call)
            _PENDING.call = (purpose, call)   # the cost of this same call follows on this thread (`record_cost`)
            _dirty = True
        _check_budget()
        _save()
    except Exception:
        _swallowed()


def note_spoken_model(purpose, model):
    """6i: which Claude model served a spoken path (chat / live / yasam) today: calls plus the first and last time it
    served, so the day digest can say how long each model carried the voice (economy mode moves it to Haiku)."""
    global _dirty
    try:
        now = time.time()
        with _LOCK:
            row = _day().setdefault("konusma_modeli", {}).setdefault(str(purpose), {}).setdefault(
                str(model), {"n": 0, "ilk": round(now, 1), "son": round(now, 1)})
            row["n"] = int(row.get("n", 0)) + 1
            row["son"] = round(now, 1)
            _dirty = True
    except Exception:  # noqa: BLE001
        _swallowed()


def spoken_model_last() -> dict:
    """The Claude model that served each spoken path (chat / live / yasam) most recently today:
    `{purpose: (model, last_time)}`; a path with no served call today is absent (what `note_spoken_model` recorded)."""
    out: dict = {}
    try:
        with _LOCK:
            for purpose, models in (_day().get("konusma_modeli") or {}).items():
                rows = [(str(m), float(r.get("son") or 0.0)) for m, r in models.items() if isinstance(r, dict)]
                if rows:
                    out[str(purpose)] = max(rows, key=lambda x: x[1])
    except (AttributeError, TypeError, ValueError):
        _swallowed()
    return out


def record_call(provider, purpose, seconds, ok=True, key_id="", model=""):
    """LLM çağrısı başına: sağlayıcı, anahtar, model, süre, başarı. (Token ayrı: record_llm)"""
    global _dirty
    try:
        with _LOCK:
            d = _day()
            prov = d.setdefault("çağrılar", {}).setdefault(provider, {"n": 0, "ok": 0, "fail": 0, "sn": 0.0})
            prov["n"] += 1
            prov["ok" if ok else "fail"] += 1
            prov["sn"] = round(prov["sn"] + float(seconds), 2)
            aim = d.setdefault("amaç_çağrı", {})
            aim[purpose] = int(aim.get(purpose, 0)) + 1
            if key_id:
                keys = d.setdefault("anahtarlar", {}).setdefault(f"{provider}:{key_id}", {"n": 0, "fail": 0})
                keys["n"] += 1
                if not ok:
                    keys["fail"] += 1
            if model:
                mods = d.setdefault("modeller", {}).setdefault(model, {"n": 0, "fail": 0, "sn": 0.0})
                mods["n"] += 1
                if not ok:
                    mods["fail"] += 1
                mods["sn"] = round(mods["sn"] + float(seconds), 2)
            _dirty = True
        observe(f"llm:{provider}", seconds)
        _save()
    except Exception:
        _swallowed()


def _month() -> dict:
    """This month's totals (call under `_LOCK`): kept apart from the 21-day ring; first created from the days of this
    month that the ring still holds."""
    data = _load()
    aylar = data.setdefault("aylar", {})
    key = _today()[:7]
    m = aylar.get(key)
    if not isinstance(m, dict):
        top = own = 0.0
        for day, d in (data.get("days") or {}).items():
            c = d.get("maliyet") if isinstance(d, dict) else None
            if str(day).startswith(key) and isinstance(c, dict):
                top += float(c.get("toplam_usd") or 0.0)
                own += float(c.get("kendi_is_usd") or 0.0)
        m = aylar[key] = {"toplam_usd": round(top, 6), "kendi_is_usd": round(own, 6)}
        for old in sorted(aylar)[:-13]:
            aylar.pop(old, None)
    return m


def month_cost_usd() -> float:
    """Estimated spend recorded so far this month ($, all models)."""
    with _LOCK:
        return float(_month().get("toplam_usd") or 0.0)


def _days_left_in_month() -> int:
    """Days left in the month, today included (the day `_today()` names)."""
    import calendar

    d = date.fromisoformat(_today())
    return max(1, calendar.monthrange(d.year, d.month)[1] - d.day + 1)


def period() -> dict | None:
    """The budget PERIOD (`llm.period_*`, slice 6d): Eray's real balance is a week's money, not a month's. None = no
    period (off). Else {"durum": "once" | "surer" | "bitti", "bas", "gun", "tavan", "kendi", "gun_no", "kalan_gun",
    "harcanan", "harcanan_bugunden_once", "kendi_harcanan"}: spend summed from the day ledgers inside the period, so
    a month turning inside it resets nothing."""
    try:
        budget = float(_config.get("llm.period_budget_usd"))
        n = int(_config.get("llm.period_days"))
        if budget <= 0 or n <= 0:
            return None
        start = date.fromisoformat(str(_config.get("llm.period_start")))
        own = float(_config.get("llm.period_own_work_usd"))
    except (KeyError, TypeError, ValueError):
        return None
    today = date.fromisoformat(_today())
    idx = (today - start).days
    out = {"bas": start.isoformat(), "gun": n, "tavan": budget, "kendi": own, "gun_no": idx + 1,
           "kalan_gun": max(0, n - idx), "harcanan": 0.0, "harcanan_bugunden_once": 0.0, "kendi_harcanan": 0.0}
    out["durum"] = "once" if idx < 0 else "surer" if idx < n else "bitti"
    if out["durum"] == "once":
        return out
    spent = before = own_spent = 0.0
    with _LOCK:
        days = _load().get("days") or {}
        for k in range(min(idx, n - 1) + 1):
            day = (start + timedelta(days=k)).isoformat()
            c = (days.get(day) or {}).get("maliyet")
            if not isinstance(c, dict):
                continue
            usd = float(c.get("toplam_usd") or 0.0)
            spent += usd
            own_spent += float(c.get("kendi_is_usd") or 0.0)
            if day != _today():
                before += usd
    out.update(harcanan=round(spent, 6), harcanan_bugunden_once=round(before, 6), kendi_harcanan=round(own_spent, 6))
    return out


def daily_limit_usd() -> float | None:
    """Where today's economy mode starts ($), or None (no daily line).

    Floating (default, `llm.daily_budget_usd` = 0): what the monthly ceiling has left AT THE START OF TODAY (ceiling −
    the month's spend before today) divided by the days left in the month, today included. A heavy day tightens the
    next ones a little, a light day loosens them, and normal living cannot reach the ceiling mid-month. At or past the
    ceiling the line is 0 (economy all the time, never a stop). `llm.daily_budget_usd` > 0 is a FIXED override, < 0
    turns the daily line off; a floating line with no ceiling (`llm.monthly_ceiling_usd` 0) is off too."""
    override = float(_config.get("llm.daily_budget_usd"))
    if override < 0:
        return None
    if override > 0:
        return override
    per = period()
    if per is not None and per["durum"] == "once":
        return per["tavan"] / per["gun"]           # before the period: its even daily share
    if per is not None and per["durum"] == "surer":
        # the period's money left at the start of today ÷ the period's days left (today included)
        return max(0.0, (per["tavan"] - per["harcanan_bugunden_once"]) / max(1, per["kalan_gun"]))
    ceiling = float(_config.get("llm.monthly_ceiling_usd"))
    if ceiling <= 0:
        return None
    with _LOCK:
        before_today = max(0.0, float(_month().get("toplam_usd") or 0.0) - today_cost_usd())   # `_LOCK` is reentrant
    return max(0.0, (ceiling - before_today) / _days_left_in_month())


def budget_facts() -> dict:
    """The real numbers of today for her snapshot, the day card and the PC page: {gunluk_limit, harcanan_bugun,
    ay_harcanan, ay_tavan, kalan_gun, limit_turu: "yuzen" | "sabit" | "kapali"}. Never raises."""
    try:
        override = float(_config.get("llm.daily_budget_usd"))
        ceiling = float(_config.get("llm.monthly_ceiling_usd"))
        limit = daily_limit_usd()
        out = {"gunluk_limit": None if limit is None else round(limit, 2), "harcanan_bugun": round(today_cost_usd(), 2),
               "ay_harcanan": round(month_cost_usd(), 2), "ay_tavan": ceiling, "kalan_gun": _days_left_in_month(),
               "limit_turu": "kapali" if limit is None else "sabit" if override > 0 else "yuzen"}
        per = period()
        if per is not None and per["durum"] != "once":
            out.update(donem_harcanan=round(per["harcanan"], 2), donem_tavan=per["tavan"], donem_kalan_gun=per["kalan_gun"],
                       donem_durum=per["durum"], donem_kendi_kalan=round(max(0.0, per["kendi"] - per["kendi_harcanan"]), 2),
                       donem_kendi=per["kendi"])
        fz = fuse_usd_state()
        if fz["atti"]:
            out["dolar_sigortasi"] = fz
        return out
    except (KeyError, TypeError, ValueError, OSError):
        _swallowed()
        return {}


# The DOLLAR fuse (slice 6d): next to the gateway's per-minute call fuse. Background (not Eray's) spend of the last hour
# against a clear multiple of the day line's hourly share. A slow leak (one call every few seconds, ~$6/h) never trips a
# per-minute counter but burns a week's money in a day. Tripped: background purposes pause (`llm_gateway.budget_gate`);
# her chat with Eray, his requests and the red-line judge are never touched. It lifts by itself as spend leaves the hour.
_BG_SPEND: list = []          # [(time, usd)] of the last hour
_FUSE_USD = {"atti": False, "since": 0.0}
_BG_WINDOW_SEC = 3600.0


def note_background_spend(usd: float, now: float | None = None) -> None:
    t = time.time() if now is None else float(now)
    with _LOCK:
        _BG_SPEND.append((t, float(usd)))
        while _BG_SPEND and t - _BG_SPEND[0][0] > _BG_WINDOW_SEC:
            _BG_SPEND.pop(0)


def background_spend_hour(now: float | None = None) -> float:
    t = time.time() if now is None else float(now)
    with _LOCK:
        return round(sum(u for ts, u in _BG_SPEND if t - ts <= _BG_WINDOW_SEC), 6)


def fuse_usd_threshold() -> float | None:
    """The hourly dollar line of background spend ($) or None (fuse off / no daily line)."""
    try:
        mult = float(_config.get("llm.runaway_usd_multiple"))
        floor = float(_config.get("llm.runaway_usd_floor"))
    except (KeyError, TypeError, ValueError):
        return None
    if mult <= 0:
        return None
    line = daily_limit_usd()
    if line is None:
        return None
    return max(floor, mult * line / 24.0)


def fuse_usd_state(now: float | None = None) -> dict:
    """{"atti", "saat_harcama", "esik", "since"}: re-evaluated on every call; the log line is written on the edge."""
    thr = fuse_usd_threshold()
    spent = background_spend_hour(now)
    tripped = thr is not None and spent > thr
    edge = None
    with _LOCK:
        if tripped and not _FUSE_USD["atti"]:
            _FUSE_USD["since"] = time.time() if now is None else float(now)
            edge = "trip"
        elif not tripped and _FUSE_USD["atti"]:
            edge = "lift"
        _FUSE_USD["atti"] = tripped
        since = _FUSE_USD["since"]
    if edge:
        try:
            from core.system_log import system_log

            if edge == "trip":
                system_log("warn", "llm", f"DOLLAR FUSE: background spend in the last hour ${spent:.2f} passed ${thr:.2f} "
                           "(a multiple of the day line's hourly share): background work PAUSES; Eray's chat, his "
                           "requests and the red-line judge go on", echo_console=False)
            else:
                system_log("info", "llm", f"DOLLAR FUSE lifted: background spend of the last hour is ${spent:.2f} again",
                           echo_console=False)
        except Exception:  # noqa: BLE001 — a log line never breaks the call path
            _swallowed()
    return {"atti": tripped, "saat_harcama": round(spent, 2), "esik": None if thr is None else round(thr, 2),
            "since": since if tripped else 0.0}


def purpose_report() -> dict:
    """Today's calls and dollars per purpose (for the digest / day card / PC page; one source): {gun, toplam_usd,
    amaclar: [{amac, cagri, usd, pay}] by dollars, fiyatsiz: [purposes with tokens but $0 (no price known)],
    uyari: [plain Turkish lines]}. A purpose that takes over half a day of at least $2 is named (the life loop's own
    "ended in nothing" share comes from `self_loop.saglik`). Never raises."""
    try:
        with _LOCK:
            day = _day()
            ayrim = {k: dict(v) for k, v in (day.get("amaç_ayrım") or {}).items() if isinstance(v, dict)}
            cagri = dict(day.get("amaç_çağrı") or {})
            toplam = today_cost_usd()
        rows = [{"amac": k, "cagri": int(cagri.get(k, v.get("n", 0)) or 0), "usd": round(float(v.get("usd") or 0.0), 4),
                 "pay": round(float(v.get("usd") or 0.0) / toplam, 2) if toplam > 0 else 0.0} for k, v in ayrim.items()]
        rows.sort(key=lambda r: r["usd"], reverse=True)
        fiyatsiz = [k for k, v in ayrim.items() if not float(v.get("usd") or 0.0)
                    and (int(v.get("uncached") or 0) + int(v.get("cache_read") or 0)) > 0]
        uyari = [f"'{r['amac']}' bugünün harcamasının %{round(100 * r['pay'])}'ini yedi (${r['usd']:.2f}, {r['cagri']} çağrı)."
                 for r in rows[:1] if toplam >= 2.0 and r["pay"] >= 0.5]
        if fiyatsiz:
            uyari.append(f"Fiyatı bilinmeyen çağrılar $0 yazılıyor: {', '.join(fiyatsiz)}; gerçek harcama kayıttan yüksek olabilir.")
        return {"gun": _today(), "toplam_usd": round(toplam, 2), "amaclar": rows, "fiyatsiz": fiyatsiz, "uyari": uyari}
    except (KeyError, TypeError, ValueError):
        _swallowed()
        return {"gun": _today(), "toplam_usd": 0.0, "amaclar": [], "fiyatsiz": [], "uyari": []}


def month_own_work_usd() -> float:
    """This month's spend on Lucy's OWN work (her pool, `llm.own_work_monthly_usd`)."""
    with _LOCK:
        return float(_month().get("kendi_is_usd") or 0.0)


def today_own_work_usd() -> float:
    """Spend recorded so far today on Lucy's OWN work (her missions, research, learning; not Eray's requests)."""
    with _LOCK:
        cost = _day().get("maliyet")
        return float(cost.get("kendi_is_usd") or 0.0) if isinstance(cost, dict) else 0.0


def record_cost(model, usd, own_work=False, tokens=None):
    """Model bazlı tahmini maliyet ($). Fiyatı bilinmeyen/ücretsiz modeller için çağrılmaz. `own_work`: the call was
    Lucy's own work (her monthly pool, `llm.own_work_monthly_usd`)."""
    global _dirty
    try:
        usd = float(usd)
        if usd <= 0:
            return
        if extern_writer():   # a standalone process: the real ledger gets the line through the journal
            pend0 = getattr(_PENDING, "call", None)
            _extern_append(pend0[0] if pend0 else "?", model, usd, tokens)
        with _LOCK:
            cost = _day().setdefault("maliyet", {"toplam_usd": 0.0, "model": {}})
            if not isinstance(cost, dict):
                cost = {"toplam_usd": 0.0, "model": {}}
                _day()["maliyet"] = cost
            cost["toplam_usd"] = round(float(cost.get("toplam_usd", 0.0)) + usd, 6)
            by_model = cost.setdefault("model", {})
            by_model[model or "?"] = round(float(by_model.get(model or "?", 0.0)) + usd, 6)
            if tokens:
                _add_model_tokens(_day(), model, tokens)
            if own_work:
                cost["kendi_is_usd"] = round(float(cost.get("kendi_is_usd", 0.0)) + usd, 6)
            ay = _month()
            ay["toplam_usd"] = round(float(ay.get("toplam_usd") or 0.0) + usd, 6)
            if own_work:
                ay["kendi_is_usd"] = round(float(ay.get("kendi_is_usd") or 0.0) + usd, 6)
            pend = getattr(_PENDING, "call", None)
            _PENDING.call = None
            if pend is not None:   # the $ of the call `record_llm` just recorded on this thread
                purpose, call = pend
                call["usd"] = round(call["usd"] + usd, 6)
                bp = _day().setdefault("amaç_ayrım", {}).get(purpose)
                if bp is not None:
                    bp["usd"] = round(float(bp.get("usd", 0.0)) + usd, 6)
            t = _cur_turn()
            if t is not None:
                t.usd = round(t.usd + usd, 6)
            _dirty = True
    except Exception:
        _swallowed()
        return
    try:
        _save()
    except Exception:
        _swallowed()
    for sink in tuple(getattr(_COST_SINKS, "stack", None) or ()):
        try:
            sink(model or "?", usd)
        except Exception:  # noqa: BLE001 — a scoped ledger must never break the LLM call path
            _swallowed()


# Step 5 T4b: scoped cost ledger (a mission's `maliyet`). Per thread: the LLM call and `record_cost` run on the
# caller's thread, so a mission thread sees only its own calls. Visibility only, never a cap (ADR-044).
_COST_SINKS = threading.local()


@contextmanager
def cost_scope(sink):
    """While active on this thread, every `record_cost(model, usd)` also calls `sink(model, usd)`."""
    stack = getattr(_COST_SINKS, "stack", None)
    if stack is None:
        stack = _COST_SINKS.stack = []
    stack.append(sink)
    try:
        yield sink
    finally:
        if sink in stack:
            stack.remove(sink)


def count(unit, n=1):
    """Token olmayan birimler: stt_saniye, tts_karakter, embed_karakter, vision_cagri, gemini_cagri ..."""
    global _dirty
    try:
        with _LOCK:
            units = _day().setdefault("birimler", {})
            units[unit] = round(units.get(unit, 0) + n, 2)
            _dirty = True
        _save()
    except Exception:
        _swallowed()


def today_tokens(provider="deepseek"):
    with _LOCK:
        p = _day().get(provider) or {}
        return int(p.get("prompt", 0)) + int(p.get("completion", 0))


def _check_budget():
    if DAILY_TOKEN_BUDGET <= 0:
        return
    used = today_tokens()
    if used >= DAILY_TOKEN_BUDGET and not _warned["100"]:
        _warned["100"] = True
        print(f"\n[KULLANIM] Günlük DeepSeek token bütçesi doldu ({used}/{DAILY_TOKEN_BUDGET}). Tasarruf modu açık.")
    elif used >= DAILY_TOKEN_BUDGET * 0.8 and not _warned["80"]:
        _warned["80"] = True
        print(f"\n[KULLANIM] Günlük token bütçesinin %80'i kullanıldı ({used}/{DAILY_TOKEN_BUDGET}).")


def economy_mode():
    """Bütçe dolduysa True: öğrenme, canlı tepki cümleleri ve benzeri isteğe bağlı LLM çağrıları atlanır."""
    return DAILY_TOKEN_BUDGET > 0 and today_tokens() >= DAILY_TOKEN_BUDGET


def usage_report():
    """Sesli söylenebilecek kısa Türkçe kullanım özeti."""
    with _LOCK:
        d = dict(_day())
    ds = d.get("deepseek") or {}
    parts = []
    if ds:
        tot = int(ds.get("prompt", 0)) + int(ds.get("completion", 0))
        parts.append(f"DeepSeek'e bugün {ds.get('calls', 0)} çağrı, yaklaşık {tot // 1000} bin token")
    gm = d.get("gemini") or {}
    if gm:
        parts.append(f"Gemini'ye {gm.get('calls', 0)} çağrı")
    u = d.get("birimler") or {}
    if u.get("stt_saniye"):
        parts.append(f"Groq ses tanımaya {int(u['stt_saniye'])} saniye ses")
    if u.get("tts_karakter"):
        parts.append(f"Cartesia'ya {int(u['tts_karakter'])} karakter")
    if u.get("vision_cagri"):
        parts.append(f"{int(u['vision_cagri'])} ekran analizi")
    if not parts:
        return "Bugün henüz kayıtlı bir kullanım yok."
    text = "; ".join(parts) + "."
    cost = d.get("maliyet") or {}
    total_usd = float(cost.get("toplam_usd") or 0) if isinstance(cost, dict) else 0.0
    if total_usd > 0:
        text += f" Tahmini maliyet {total_usd:.2f} dolar."
    if DAILY_TOKEN_BUDGET > 0:
        text += f" Günlük bütçenin %{min(999, int(100 * today_tokens() / DAILY_TOKEN_BUDGET))}'i kullanıldı."
    return text


# ----------------------------------------------------------------------------- gecikme / tur izleme
class _Turn:
    def __init__(self, label):
        self.label = (label or "")[:80]
        self.t0 = time.monotonic()
        self.stages = []
        self.tools = []
        self.tokens = 0
        self.split = {"uncached": 0, "cache_read": 0, "cache_write": 0, "out": 0}
        self.usd = 0.0
        self.calls = []
        self.idents = {threading.get_ident()}


_turn = None


def begin_turn(label=""):
    global _turn
    with _LOCK:
        _turn = _Turn(label)
        return _turn


def attach_turn():
    """Çağıran thread'i aktif turun ölçümlerine dahil eder."""
    t = _turn
    if t is not None:
        t.idents.add(threading.get_ident())


def _cur_turn():
    t = _turn
    if t is not None and threading.get_ident() in t.idents:
        return t
    return None


def observe(name, secs):
    """Aşama sürelerini (son 200 örnek) tutar; usage.json içinde ort/p95 olarak saklanır."""
    global _dirty
    with _LOCK:
        lst = _lat.setdefault(name, [])
        lst.append(float(secs))
        if len(lst) > 200:
            del lst[0]
        _dirty = True


def add_stage(name, secs):
    observe(name, secs)
    t = _cur_turn()
    if t is not None:
        t.stages.append((name, round(secs, 2)))


def add_tool(name, secs):
    observe("araç:" + name, secs)
    t = _cur_turn()
    if t is not None:
        t.tools.append((name, round(secs, 2)))


@contextmanager
def stage(name):
    t0 = time.monotonic()
    try:
        yield
    finally:
        add_stage(name, time.monotonic() - t0)


def end_turn():
    """Turu kapatır, jsonl'e yazar ve konsol için tek satırlık özet döndürür."""
    global _turn
    with _LOCK:
        t = _turn
        _turn = None
    if t is None:
        return ""
    total = round(time.monotonic() - t.t0, 2)
    merged: dict[str, float] = {}
    for n, s in t.stages:
        merged[n] = round(merged.get(n, 0.0) + s, 2)
    tools = {}
    for n, s in t.tools:
        tools[n] = round(tools.get(n, 0.0) + s, 2)
    line = f"[SÜRE] toplam {total}s"
    for n, s in merged.items():
        line += f" | {n} {s}"
    for n, s in tools.items():
        line += f" | araç:{n} {s}"
    if t.tokens:
        line += f" | {t.tokens} token"
        if t.split["cache_read"] or t.split["cache_write"]:
            line += (f" (önbelleksiz {t.split['uncached']}, önbellekten {t.split['cache_read']}, "
                     f"önbelleğe yazılan {t.split['cache_write']}, çıktı {t.split['out']})")
        if t.usd:
            line += f" | ${t.usd:.3f}"
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        try:
            if TURN_LOG.exists() and TURN_LOG.stat().st_size > 5_000_000:
                bak = TURN_LOG.with_suffix(".jsonl.bak")
                if bak.exists():
                    bak.unlink()
                TURN_LOG.rename(bak)
        except Exception:
            _swallowed()
        with TURN_LOG.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps({
                "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                "mesaj": t.label,
                "toplam": total,
                "aşamalar": merged,
                "araçlar": tools,
                "token": t.tokens,
                "token_ayrim": t.split,
                "usd": t.usd,
                "çağrılar": t.calls,
            }, ensure_ascii=False) + "\n")
    except Exception:
        _swallowed()
    _save()
    return line
