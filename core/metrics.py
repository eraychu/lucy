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
import os
import threading
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = Path(os.environ.get("JARVIS_LOG_DIR") or (BASE_DIR / "logs"))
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


def _get(usage, name):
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
        with _LOCK:
            prov = _day().setdefault(provider, {"calls": 0, "prompt": 0, "completion": 0, "cached": 0})
            prov["calls"] += 1
            prov["prompt"] += pt
            prov["completion"] += ct
            prov["cached"] += hit
            purposes = _day().setdefault("amaç", {})
            purposes[purpose] = purposes.get(purpose, 0) + pt + ct
            t = _cur_turn()
            if t is not None:
                t.tokens += pt + ct
            _dirty = True
        _check_budget()
        _save()
    except Exception:
        _swallowed()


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


def record_cost(model, usd):
    """Model bazlı tahmini maliyet ($). Fiyatı bilinmeyen/ücretsiz modeller için çağrılmaz."""
    global _dirty
    try:
        usd = float(usd)
        if usd <= 0:
            return
        with _LOCK:
            cost = _day().setdefault("maliyet", {"toplam_usd": 0.0, "model": {}})
            if not isinstance(cost, dict):
                cost = {"toplam_usd": 0.0, "model": {}}
                _day()["maliyet"] = cost
            cost["toplam_usd"] = round(float(cost.get("toplam_usd", 0.0)) + usd, 6)
            by_model = cost.setdefault("model", {})
            by_model[model or "?"] = round(float(by_model.get(model or "?", 0.0)) + usd, 6)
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
            }, ensure_ascii=False) + "\n")
    except Exception:
        _swallowed()
    _save()
    return line
