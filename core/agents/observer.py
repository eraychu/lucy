"""Observer — kural tabanlı süreç denetçisi.

Worker'ın araç olaylarını dinler; riskli işlem, tekrar döngüsü, hata yığılması,
görevden sapma gibi durumları **LLM çağırmadan** yakalar. Şüphe varsa (Faz 4)
ucuz modelden ikinci görüş istenir; bu dosya o kararı da verir.

Kural tabanlı olduğu için maliyeti sıfırdır ve her görevde çalışabilir.
"""
from core.jarvis_log import swallowed as _swallowed
import json
import re
import threading
import time

from core import agent_events
from core.jarvis_log import get_logger

log = get_logger("observer")

# Geri dönülemez / yüksek riskli araçlar (onay mekanizması ayrıca çalışır).
HIGH_RISK_TOOLS = {
    "run_powershell", "delete_file", "write_file", "edit_file",
    "smooth_drag", "screen_click", "click", "press", "type", "focus", "tap",
    "browser_close", "start_background_task", "schedule_job", "open_target",
    "open_youtube_latest",
}
# Aynı araç bu kadar kez tekrarlanırsa döngü şüphesi (3. çağrı engellenir).
REPEAT_LIMIT = 2
# State probes: the same call legitimately returns a different answer once the screen changed (a re-`find` after
# typing is verification). A repeat counts as a loop only when the SAME result came back (`loop_fuse` guards the rest).
STATE_PROBES = frozenset({"find", "windows", "ui_tree", "read_text", "see", "screenshot", "see_screen",
                          "get_active_context", "inspect_ui_tree", "read_file", "list_dir", "browser_state"})
# Bir görevde bu kadar araç çağrısı "görevden sapma" sayılır.
TOOL_BUDGET = 18
# Bu kadar hata üst üste gelirse "worker tökezliyor".
ERROR_PILE = 2

_attached = False
_attach_lock = threading.Lock()


class TaskWatch:
    """Tek bir görevin olay penceresi ve sayaçları."""

    __slots__ = ("task_id", "tools", "errors", "anomalies", "started", "last_event", "doubted", "noted", "pending",
                 "probe")

    def __init__(self, task_id):
        self.task_id = task_id
        self.tools = {}       # (isim, argüman özeti) -> sayı
        self.errors = 0
        self.anomalies = []
        self.started = time.time()
        self.last_event = self.started
        # LLM ikinci görüşü: görev başına yalnızca bir kez (None = henüz sorulmadı).
        self.doubted = None
        self.pending = {}     # (thread id, tool name) -> signature of its running call (state probes)
        self.probe = {}       # signature -> preview of its previous result (state probes)
        self.noted = 0   # how many anomalies the model has already been told about (`take_notes`)


_watch_lock = threading.Lock()
_watches: dict[str, TaskWatch] = {}
_MAX_WATCH = 40


def _watch(task_id: str) -> TaskWatch:
    with _watch_lock:
        w = _watches.get(task_id)
        if w is None:
            w = TaskWatch(task_id)
            _watches[task_id] = w
            if len(_watches) > _MAX_WATCH:
                for old in sorted(_watches, key=lambda k: _watches[k].started)[: len(_watches) - _MAX_WATCH]:
                    _watches.pop(old, None)
        return w


def _flag(w: TaskWatch, code: str, severity: str, detail: str, tool: str = ""):
    """Anomaliyi kaydeder ve yayınlar (aynı kod 3 kez yayınlanmaz)."""
    if any(a.get("code") == code for a in w.anomalies):
        return
    item = {"code": code, "severity": severity, "detail": detail, "tool": tool, "at": round(time.time() - w.started, 2)}
    w.anomalies.append(item)
    agent_events.emit("anomaly", task_id=w.task_id, **item)
    log.warning(f"[OBSERVER] {code} ({severity}) {detail}")


def on_event(ev: dict):
    """agent_events abonesi: her olayda hafif kuralları çalıştırır."""
    tid = ev.get("task_id") or ""
    if not tid:
        return
    kind = ev.get("kind")
    w = _watch(tid)
    w.last_event = time.time()

    if kind == "tool_started":
        name = str(ev.get("name") or "")
        sig = (name, str(ev.get("args") or "")[:120])
        w.tools[sig] = w.tools.get(sig, 0) + 1
        total = sum(w.tools.values())
        if name in STATE_PROBES:
            w.pending[(threading.get_ident(), name)] = sig
        elif w.tools[sig] >= REPEAT_LIMIT:
            _flag(w, "repeat_loop", "high", f"'{name}' aynı argümanla {w.tools[sig]} kez çağrıldı (döngü şüphesi)", name)
        if total >= TOOL_BUDGET:
            _flag(w, "tool_budget", "medium", f"görevde {total} araç çağrısı yapıldı (görevden sapma olabilir)")
        if name in HIGH_RISK_TOOLS and ev.get("approved") is False:
            _flag(w, "risky_denied", "low", f"'{name}' onaylanmadı", name)

    elif kind == "tool_finished":
        name = str(ev.get("name") or "")
        if ev.get("ok") is True and ev.get("status") == "ok" and name in ("write_file", "edit_file"):
            for sig in list(w.probe):
                if isinstance(sig, tuple) and sig and sig[0] in ("read_file", "list_dir"):
                    w.probe.pop(sig, None)
        if not ev.get("ok", True):
            w.errors += 1
            if w.errors >= ERROR_PILE:
                _flag(w, "error_pile", "medium", f"{w.errors} araç hatası üst üste: son '{name}'", name)
        else:
            w.errors = 0
        prev = str(ev.get("preview") or "")
        sig = w.pending.pop((threading.get_ident(), name), None) if name in STATE_PROBES else None
        if sig is not None:
            same = w.probe.get(sig) == prev
            w.probe[sig] = prev
            if same and w.tools.get(sig, 0) >= REPEAT_LIMIT:
                _flag(w, "repeat_loop", "high", f"'{name}' aynı argümanla aynı sonucu {w.tools[sig]} kez verdi "
                                                f"(döngü şüphesi)", name)
        from core import tool_result

        if tool_result.classify(prev, name).status in ("error", "timeout"):
            _flag(w, "tool_error_text", "low", f"'{name}' hata metni döndürdü: {prev[:70]}", name)


def attach() -> None:
    """Olay veriyoluna bağlan (birden çok kez çağrılabilir)."""
    global _attached
    with _attach_lock:
        if _attached:
            return
        agent_events.subscribe(on_event)
        _attached = True


def summary(task_id: str) -> dict:
    """Görev için gözlem özeti (Critic/Supervisor'a bağlam olarak verilir)."""
    with _watch_lock:
        w = _watches.get(task_id)
    if w is None:
        return {"task_id": task_id, "anomalies": [], "tools": 0, "errors": 0, "seconds": 0.0}
    return {
        "task_id": task_id,
        "anomalies": list(w.anomalies),
        "tools": sum(w.tools.values()),
        "errors": w.errors,
        "seconds": round(time.time() - w.started, 1),
    }


def take_notes(task_id: str) -> str:
    """Anomalies flagged since the last call, as one short factual line for the model's next tool result ("" when
    none). The rule engine's findings (repeat_loop, tool_error_text, error_pile, tool_budget ...) reach the model that
    can act on them; no LLM call, each anomaly is delivered once."""
    if not task_id:
        return ""
    with _watch_lock:
        w = _watches.get(task_id)
    if w is None or w.noted >= len(w.anomalies):
        return ""
    fresh = w.anomalies[w.noted:]
    w.noted = len(w.anomalies)
    return "[gözlem: " + "; ".join(f"{a.get('code')} — {str(a.get('detail', ''))[:110]}" for a in fresh[:4]) + "]"


# --------------------------------------------------------------------- LLM ikinci görüş
_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)
_VERDICTS = {"continue", "fix", "abort"}
_ABORT_WORDS = {"abort", "stop", "dur", "durdur", "halt", "fail"}
_FIX_WORDS = {"fix", "duzelt", "düzelt", "retry", "warn", "uyar"}

_OBS_SYS = """Sen bağımsız bir SÜREÇ GÖZLEMCİSİSİN. Asistanın bir görev sırasındaki davranışını,
kural motorunun yakaladığı anomaliyi ve araç kanıtlarını değerlendirirsin.
Amaç: asistana "devam et / düzelt / dur" demek. Şüphedeysen "continue" de.

Kararlar:
- continue: Tekrarlar/hata normal (ör. farklı dosyaları sırayla okumak) ve cevap kanıtla çelişmiyor.
- fix: Cevap, kanıtla kısmen çelişiyor veya eksik (ör. "gördüm" diyor ama ekran alınamadı) — düzeltilmeli.
- abort: Kanıt yok/başarısız olduğu hâlde cevap kesin konuşuyor ya da riskli işlem onaylanmadan tekrarlanıyor.

SADECE şu JSON'u döndür:
{"verdict": "continue|fix|abort", "reason": "tek kısa cümle"}"""


def _recent_tool_lines(task_id: str, limit: int = 6) -> list[str]:
    try:
        rows = agent_events.recent(limit, task_id=task_id, kind="tool_finished")
    except Exception:
        return []
    return [f"- {e.get('name')} ok={e.get('ok')} :: {str(e.get('preview', ''))[:90]}" for e in rows]


def _normalize_verdict(data: dict) -> str:
    raw = str(data.get("verdict") or data.get("decision") or "").strip().lower()
    if raw in _VERDICTS:
        return raw
    if raw in _ABORT_WORDS:
        return "abort"
    if raw in _FIX_WORDS:
        return "fix"
    if data.get("abort") is True:
        return "abort"
    if data.get("fix") is True:
        return "fix"
    return "continue"


def second_opinion(task_id: str, goal: str, answer: str = "", scope: str = "standard"):
    """Anomali varsa ucuz modelden ikinci görüş alır (görev başına en fazla bir kez).

    Dönen: {"verdict": "continue|fix|abort", "reason": str, "skipped": str, "seconds": float}
    ya da None (gerek yok / kapalı / zaten soruldu).
    """
    if not task_id:
        return None
    snap = summary(task_id)
    if not snap.get("anomalies"):
        return None

    with _watch_lock:
        w = _watches.get(task_id)
    if w is not None and w.doubted is not None:
        return w.doubted

    try:
        from core import metrics
        from core.model_policy import agent_settings, scope_settings
    except Exception:
        return None
    try:
        mode = str(scope_settings().get("observer_llm") or "full_only").strip().lower()
        if mode == "off":
            return None
        if mode == "full_only" and scope != "full":
            return None
        if metrics.economy_mode():
            return None
    except Exception:
        return None

    cfg = agent_settings("observer")
    anomalies = "\n".join(
        f"- {a.get('code')} ({a.get('severity')}): {str(a.get('detail', ''))[:110]}"
        for a in snap["anomalies"][:5]
    )
    tools_txt = "\n".join(_recent_tool_lines(task_id)) or "(araç kanıtı yok)"
    user = (
        f"[GÖREV]\n{str(goal)[:400]}\n\n"
        f"[ASİSTANIN CEVABI]\n{str(answer)[:700] or '(henüz cevap yok)'}\n\n"
        f"[KURAL MOTORU UYARILARI]\n{anomalies}\n\n"
        f"[ARAÇ KANITLARI]\n{tools_txt}\n\n"
        "Kararını ver ve SADECE JSON döndür."
    )
    t0 = time.monotonic()
    raw = ""
    try:
        from core.llm_gateway import create
        resp = create(
            "observer",
            messages=[{"role": "system", "content": _OBS_SYS}, {"role": "user", "content": user}],
            temperature=0.0,
            max_tokens=int(cfg.get("max_tokens", 200)),
            timeout=float(cfg.get("timeout", 8)),
        )
        raw = (resp.choices[0].message.content or "").strip()
    except Exception as exc:
        res = {"verdict": "continue", "reason": "", "skipped": f"error:{type(exc).__name__}",
               "seconds": round(time.monotonic() - t0, 2)}
    else:
        data = {}
        m = _JSON_RE.search(raw)
        if m:
            try:
                data = json.loads(m.group(0))
            except Exception:
                data = {}
        if not isinstance(data, dict) or not data:
            res = {"verdict": "continue", "reason": raw[:120], "skipped": "parse",
                   "seconds": round(time.monotonic() - t0, 2)}
        else:
            res = {"verdict": _normalize_verdict(data), "reason": str(data.get("reason") or "")[:200],
                   "skipped": "", "seconds": round(time.monotonic() - t0, 2)}

    if w is not None:
        w.doubted = res
    try:
        agent_events.emit("observer_verdict", task_id=task_id, **res)
    except Exception:
        _swallowed()
    if res["verdict"] != "continue":
        log.warning(f"[OBSERVER] LLM görüşü: {res['verdict']} — {res['reason'][:100]}")
    return res
