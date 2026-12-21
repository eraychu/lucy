import atexit
from core.jarvis_log import swallowed as _swallowed
import ctypes
import json
import os
from collections import deque
from pathlib import Path
import queue
import re
import sys
import tempfile
import threading
import time

from core import llm_gateway as _llm_gateway
from core.llm_gateway import make_client
from soul import mood as _mood
from core.router import IntentType, route_request
from core.scheduler import JarvisScheduler
from core.tasks import BackgroundTaskManager
from memory.skills import record_outcome as save_skill, request_vector
from memory.database import initialize, save_message, get_history, get_latest_message_id
from memory.learner import learn_from_message
from memory.retrieval import format_memory_context
from core.brain_prompt import (  # noqa: F401 — yeniden dışa verilir
    _fit_budget, _lat_mark, _lat_span, _note_prompt_version, _safe_tool_args, prompt_version,
    _put_dynamic, _set_effort,
)
from memory.sessions import summarize_pending
from tools.browser import (
    browser_back,
    browser_click,
    browser_close,
    browser_open,
    browser_scroll,
    browser_state,
    browser_type,
)
from tools.computer import ComputerMCP
from tools.local import (
    edit_file,
    get_active_context,
    list_dir,
    media_control,
    screen_click,
    open_target,
    read_file,
    run_powershell,
    search_files,
    write_file,
)
from tools.vision import analyze_image_base64, capture_and_analyze_screen
from tools.web import search_web_live


def _build_mcp_manager():
    """Bilgisayar kontrol MCP istemcisini döndürür.

    Eski 3D sahne entegrasyonu kaldırıldı; avatar artık tarayıcıdaki VRM
    renderer'ı (frontend/) tarafından yönetiliyor.
    """
    return ComputerMCP()


# Veri blokları ayrı modüllerde (Faz 5); isimler burada aynen erişilebilir.
from core import brain_exec as _brain_exec  # noqa: E402
from core.brain_exec import ToolExecutorMixin  # noqa: E402
from core.brain_context import ContextMixin, CHAT_LANE_LINE, VOICE_TOOL_ANSWER_NOTE  # noqa: E402 — tur istemi (Task 0 ayrıştırması)
from core.brain_agent import AgentLoopMixin, _critic_needless, _is_action_tool, _recovery_keep_task_id  # noqa: E402 — arka plan ajanı + denetim
from core.turn import telemetry as _telemetry  # noqa: E402 — turn telemetry (fail-open spans/events)
from core import tool_result as _tool_result  # noqa: E402 — G-SEC (d): araç sonucu tek sınıflandırıcı
from core import loop_fuse as _loop_fuse  # noqa: E402 — step 5 T3: loop fuse instead of round/call caps
from core.brain_util import (  # noqa: E402,F401
    _DSML_LEAK_RE,
    _clean_dsml_leak,
    tool_markup_start as _tool_markup_start,
    _DT_CLOCK_RE,
    _DT_FULL_RE,
    _parse_local_dt,
    _fmt_when,
    _norm_tr,
    _is_esc_pressed,
    fused_call,
)
from core.brain_prompts import BASE_SYSTEM_PROMPT, TOOL_SYSTEM_ADDON  # noqa: E402,F401
from core.brain_tools import (  # noqa: E402,F401
    BUILTIN_TOOL_DEFINITIONS,
    SEE_SCREEN_DEF,
    EXTRA_AUTONOMOUS_DEFS,
    kur as kur_arac_tanimlari,
    with_gerekce,
)
from core.brain_policy import (  # noqa: E402,F401
    MAX_TOOL_RESULT_CHARS,
    SENSITIVE_WINDOW_KEYWORDS,
    AUTONOMOUS_TOOLS,
    MANAGE_TOOL_NAMES,
    STATE_CHANGING_TOOLS,
    MANAGE_MODE_ADDON,
    _MANAGE_RE,
    _EXPLICIT_SCHEDULE_RE,
    ROUTINE_GUI_TOOLS,
    CRITICAL_POWERSHELL_PATTERNS,
    CRITICAL_BROWSER_PATTERNS,
    DESTRUCTIVE_TYPE_PATTERNS,
    CRITICAL_CLICK_WORDS,
)


# Üç nokta (...) bir cümle sonu değildir; "Hmm.." + "belki" gibi parçalara bölünmesin.
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])(?<!\.\.)\s+|\n+")
# An unclosed tag at the end may be a call being written as text (`<｜DSML`, `<list_d`): held back, no half tag spoken.
_PARTIAL_DSML_TAIL_RE = re.compile(r"<\s*[｜|/]*\s*[A-Za-z_｜|][^<>\n]{0,60}$|<\s*$", flags=re.IGNORECASE)


from core.turn.speech import _turn_mood, _wrap_directives, _emit_sentences, heard_reply, remember_reply, split_will_tags  # noqa: E402,F401
from core.turn import lane as _lane, tool_guard as _tool_guard  # noqa: E402 — A3b şerit; tur 12 onay/dış içerik
from core.turn import addenda as _addenda  # noqa: E402 — CT1 B5: iş sürerken Eray'ın eklediği söz
from core.understanding import turn_facts as _turn_facts  # noqa: E402 — the "heard, not understood" fact is used up at commit
from core.turn import effort as _effort, advisor as _advisor  # noqa: E402 — think when it matters; advice when stuck
from core.turn import text_call as _text_call, answer_stream as _answer_stream  # noqa: E402 — a call written as text; a round heard as it is written
from core.turn import chat_escape as _chat_escape, eyes as _eyes, provenance as _provenance, pull as _pull  # noqa: E402 — chat lane reaches its hands; the look is a picture
from core.turn import chain as _chain  # noqa: E402 — a round's chained steps: a change after a failed step does not run
from core.turn import look_ahead as _look_ahead  # noqa: E402 — the look rides with the turn when understanding says "screen"
from core.hands import computer_tool as _hands_v2  # noqa: E402 — Hands v2: the native computer tool (per turn)
from core.turn import lean_context as _lean_context  # noqa: E402 — prompt.lean: the chat lane's short turn block (design 2026-12-14)
from core.turn import trail as _turn_trail  # noqa: E402 — her own record of what her hands did, kept next to her reply
from core import claudetest as _claudetest  # noqa: E402 — Claude test mode (dev channel flag; personality skipped)
from core import thin_core as _thin_core  # noqa: E402
from core.turn import voice_draft as _voice_draft  # noqa: E402
from core.turn import effect_verify as _effect_verify  # noqa: E402 — yazma geri okuma kanıtı
from core.turn import activity_label  # noqa: E402 — durum metni insan dili (CT1 B1)
from core.turn.speech import requested_body as _requested_body  # noqa: E402 — C5 G1: requested gesture from anlam


_SENTENCE_END_RE = re.compile(r"[.!?…](?=\s|$)")


def _trim_to_sentence(text):
    """Token sınırında kesilmiş metni son tamamlanmış cümlede bitirir (yarım cümle seslendirilmesin)."""
    t = (text or "").strip()
    ends = list(_SENTENCE_END_RE.finditer(t))
    if ends and ends[-1].end() >= max(20, int(len(t) * 0.4)):
        return t[:ends[-1].end()].strip()
    return t


# Stepped chat window (`Jarvis._history_window`): grows 40 -> 60, then back to 40. Audit 2026-12-13 D6: at 20-30 a long
# troubleshooting session lost its start after ~10-15 exchanges; the prefix is cached (read 0.05x), so depth is cheap.
HISTORY_MIN, HISTORY_MAX = 40, 60
HISTORY_MSG_CAP = 6000 # eski geçmiş mesajı başına karakter (son mesaj kesilmez); 2000 kesiyordu uzun açıklamaları


# İptal (barge-in/"dur") sonucu. Sohbet geçmişine YAZILMAZ: 15 kez kayda girip modele kalıp
# oluyordu ve uyandırma sözcüğüne bile "işlemi durdurdum" deniyordu (röntgen 2026-11-18).
# 6c: it is a MARK, not a sentence of hers (no canned line; her reaction to "dur" is worded by `live_voice` from the
# fact). On cancel the voice loop returns `None` and never shows this value.
CANCEL_LINE = _lane.CANCEL_MARK


def _say_fact(fact: str) -> str:
    """Her own words for something that happened in the turn: the ONE speech path (`core/live_voice`, the same
    identity as chat) gets the FACT and words it; no canned sentence. "" = she says nothing (the model was silent or
    unreachable); the turn then ends without a line, never with a made-up one."""
    try:
        from core import live_voice

        return str(live_voice.generate_live_reaction(fact) or "").strip()
    except Exception:  # noqa: BLE001 — the voice path is foreign code (model, network); silence is the safe answer
        _swallowed()
        return ""


_ESC_FACT = "Eray acil durdurma tuşuna (ESC) bastı; bilgisayardaki işlemlerini hemen durdurdun."


def _log_silent_turn() -> None:
    """The model gave no words twice (an empty reply is not replaced by a made-up line): leave a trace in the log."""
    try:
        from core.system_log import system_log

        system_log("warning", "brain", "boş cevap: model iki kez söz vermedi; tur sessiz bitiyor", echo_console=False)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


# Fuses for a running memory prefetch (s; engineering only). A running job is never restarted at WAIT: a slow but
# succeeding embed (httpx timeout is per phase, so ~6-7 s without a recorded backoff) or a busy SQLite lock would
# make a restart redo the same wait behind it. Past WAIT the turn keeps waiting on the SAME job for GRACE more
# (its own HTTP and SQLite timeouts bound it); only a hung job past WAIT + GRACE falls back inline (memory kept).
MEMORY_PREFETCH_WAIT = 4.0
MEMORY_PREFETCH_GRACE = 20.0


def _prev_user_text(recent_history, message):
    """Son kullanıcı mesajı (şimdiki hariç) — kısa devam sorularında bellek sorgusuna eklenir."""
    return next((str(m.get("content") or "") for m in reversed(recent_history or [])
                 if m.get("role") == "user" and str(m.get("content") or "").strip() != str(message).strip()), "")


def _after_lucy_reply(answer, test=False):
    """Lucy cevabı sonrası ruh hali: küslük sayacı bir tur azalır, yorgunluk birikir; avatar senkronu."""
    if test:   # Claude test turn: no affect update
        _claudetest.note("after-reply mood")
        return
    if _thin_core.defer(_after_lucy_reply, answer):
        return
    try:
        _mood.on_lucy_reply(answer)
        from core import emotion_sync
        emotion_sync.push()
    except Exception:
        _swallowed()


def _sanitize_history(history, with_trail=False):
    """`with_trail`: the model's own chat history shows her record of what her hands did after the reply (`core/turn/trail`)."""
    cleaned = []
    n = len(history)
    for i, item in enumerate(history):
        content = str(item.get("content") or "")
        if _tool_markup_start(content) >= 0:
            content = _clean_dsml_leak(content)
            if not content:
                continue
        if item.get("role") == "assistant" and "[" in content:
            # Geçmişteki [anim]/[pause]/[Arka Plan Özeti] etiketleri modele kalıp örneği oluyordu
            # (son 20 turun neredeyse hepsi "[anim: eğil, ifade: utangaç] [pause]" ile başladı).
            from core.mind.repeat_guard import strip_tags
            content = strip_tags(content)
            if not content:
                continue
        # Only the words being answered (a final USER row) stay whole. A spoken (speculative) turn's window ends on her
        # previous reply (the user's words are appended later): left whole here and capped next turn, a >cap reply changed
        # the cached history bytes and the next request re-wrote the history (CACHE_RC 2026-12-13). Same text a typed turn sees.
        if (i < n - 1 or item.get("role") != "user") and len(content) > HISTORY_MSG_CAP:
            content = content[:HISTORY_MSG_CAP] + " …(kısaltıldı)"
        if with_trail and item.get("trail") and item.get("role") == "assistant":
            content = _turn_trail.for_context(content, item["trail"])
        cleaned.append({"role": item["role"], "content": content})
    return cleaned


def _clear_stale_mcp_cancel():
    cancel_file = Path(tempfile.gettempdir()) / "opencode-cu.cancelled"
    if cancel_file.is_file():
        try:
            cancel_file.unlink()
        except Exception:
            _swallowed()


def _emit_task_done(jarvis, answer, tools=0):
    """Tur bitti olayı: Observer özetiyle birlikte (Critic/Supervisor bunu kullanacak)."""
    try:
        from core import agent_events
        from core.agents import observer
        tid = getattr(jarvis, "_agent_task_id", "")
        if not tid or _recovery_keep_task_id(tid):
            return
        _telemetry.emit("lane_turn", task_id=tid, phase="finished", admitted=tools)
        s = observer.summary(tid)
        agent_events.emit(
            "task_finished", task_id=tid,
            tools=int(tools or s.get("tools") or 0),
            anomalies=len(s.get("anomalies") or []),
            answer_len=len(str(answer or "")),
        )
    except Exception:
        _swallowed()


# Aynı koordinata / aynı medya komutuna 3. kez üst üste gitmeyi engelle.


# Mühendislik sigortası (davranış sınırı DEĞİL): bir araç ya da model kaçak üretimle sayfalarca metin döndürürse ses
# dakikalarca okumasın. Normal cevaplar bunun çok altındadır; cevabın uzunluğunu Lucy seçer (Adım 3 Task 4).
_SES_KACAK_SINIRI = 4000
_SES_KACAK_TOKEN = 400   # aynı sigorta, sesli özet / durum cevabı üretiminde (mühendislik)
# Engineering timeout (C7): how long a tool turn waits for the background MCP connect. Measured at boot: node connect
# finishes within ~1 s (logs/jarvis.log); its own handshake timeouts are 15 s per request, so a hung node never
# holds a turn longer than this.
_MCP_WAIT_SEC = 8.0
_MD_FENCE_RE = re.compile(r"```.*?```", re.S)
_MD_MARK_RE = re.compile(r"\*\*|__|`|^[ \t]*[-*•][ \t]+|^[ \t]*#{1,6}[ \t]+", re.M)


def _voice_short(text: str, limit: int = _SES_KACAK_SINIRI) -> str:
    """Sesli okuma metni: yalnız biçim temizliği (kod bloğu, markdown işaretleri). Cevap cümle sayısıyla ya da kısa bir
    karakter sınırıyla KESİLMEZ (eskiden ilk 2 cümle / ~260 karakter); yalnız `_SES_KACAK_SINIRI` kaçak sigortası."""
    t = _MD_MARK_RE.sub("", _MD_FENCE_RE.sub(" ", str(text or "")))
    t = " ".join(t.split())
    return _trim_to_sentence(t[:limit]) if len(t) > limit else t


def _require_llm_key() -> None:
    """Beynin zincirinde (LUCY_BRAIN + yedekler) kullanılabilir LLM anahtarı yoksa kurulum düşer."""
    if not _llm_gateway.any_keys():
        raise RuntimeError("Hiçbir LLM API anahtarı bulunamadı (DeepSeek/Anthropic/OpenRouter/Gemini/Groq). "
                           ".env dosyasını kontrol et.")


def _closed_tools(tool_defs) -> dict:
    """Request kwargs for a round that must not call tools: the SAME list stays (prompt-prefix cache, T8) with
    tool_choice none. No list (chat lane) -> nothing."""
    return {"tools": tool_defs, "tool_choice": "none"} if tool_defs else {}


def _all_ok(statuses) -> bool:
    """Every tool result of the turn classified ok (`core.tool_result`); no call -> False."""
    return bool(statuses) and all(st == "ok" for st in statuses)


def _critic_gate(jarvis, calls, used, cancelled, skip_critic, fast_lane, needs_tools, anlam_box, turn_calls, corrections,
                 peek=False) -> str:
    """THE one predicate for "does this tool turn's answer meet the critic": "skip" (read/see-only, chat, fast lane, inner
    turn, cancelled) | "verified" (every action self-verified: `_critic_needless`) | "run". Asked once per turn, at the loop
    exit when the answer is about to be voiced (a turn that will be judged is voiced AFTER the verdict), else after the loop.
    `peek`: the same verdict without side effects, before a round that may be voiced as it is written (answer_stream)."""
    if not (calls > 0 and not skip_critic and not fast_lane and needs_tools and not cancelled
            and any(_is_action_tool(n) for n in used)):
        return "skip"
    # Step 3: full results as evidence (hands state lines, tools' own stamps); an answer the claim guard had to correct is
    # not evidence-backed -> the critic runs.
    _ev = [(n, r) for n, _a, r in turn_calls] if corrections == 0 else None
    return "verified" if _critic_needless(getattr(jarvis, "_agent_task_id", ""), anlam_box, used, calls=_ev, peek=peek) else "run"


def _control_facts(anlam_box, cap_plan=None, have: str = "") -> list[str]:
    """The real outcome of a job control Eray asked for (beklet/devam_et/oncele, `turn.interruption.apply_changes`) as a
    fact in EVERY lane (eval 2026-12-13 i2: a chat-lane turn that reached for its hands never heard the control was not
    applied and said "erteledim"). Lines the turn's plan hint (a tool-lane plan carries them) or `have` already hold are
    not repeated. [] without a landed understanding."""
    if anlam_box is None or not anlam_box["ev"].is_set() or anlam_box.get("anlam") is None:
        return []
    try:
        from core.understanding.capabilities import control_facts
        lines = control_facts(anlam_box["anlam"])
    except ImportError:
        _swallowed()
        return []
    held = f"{getattr(cap_plan, 'hint', '') or ''}\n{have}"
    return [ln for ln in lines if ln and ln not in held]


def _system_message(parts: list) -> dict:
    """The turn's static system prompt. Without Eray's marks it is the one plain message it always was (identity + lane
    line + voice mode + body directive). With marks it carries text parts [identity] [marks: own 1 h cache segment]
    [the rest]: the marks used to sit inside the 1 h identity block, so every new mark re-wrote the whole ~10k-token
    prefix at 2x; now only the small marks segment is re-written (the shape the life loop and the live reactions use:
    `soul.persona.identity(marks=False)` + `marks_section()`). Other providers get it as plain text (the gateway strips
    the cache mark). The rest (~1.9k tokens, stable per lane) ends its own breakpoint too (capped to the prefix TTL by the
    adapter): without one it was cached only through the history breakpoint, so every history-window reset (~every 5
    turns) and a session's first turn re-billed it (CACHE_RC 2026-12-13). Chat lane: 4 breakpoints exactly."""
    try:
        from soul import persona
        marks = persona.marks_section()
    except Exception:  # noqa: BLE001 — her marks are bookkeeping for the prompt: without them she still answers
        _swallowed()
        marks = ""
    if not marks:
        return {"role": "system", "content": "\n\n".join(parts)}
    rest = "\n\n".join(p for p in parts[1:] if p)
    blocks = [{"type": "text", "text": parts[0]}, {"type": "text", "text": marks, "_lucy_cache": "1h"}]
    if rest:
        blocks.append({"type": "text", "text": rest, "_lucy_cache": "1h"})
    return {"role": "system", "content": blocks}


def _first_stream_no_think(dyn_msg: dict) -> None:
    """Opt-in (`llm.chat_first_stream_no_think`, default OFF since eval 2026-12-13 a4): mark the chat stream "no up-front
    thinking"; the Claude adapter turns it into `thinking: between_tools` (plain chat stream only, effort `low`). Default:
    no mark, so the first stream runs adaptive thinking at the turn's effort (`low` for `az` / no understanding yet): the
    model itself thinks briefly when a question needs it (numbers, logic) and skips it for small talk. An `orta`/`derin`
    turn still redoes the stream at medium/high (core/turn/effort.py). Other providers never see the mark."""
    try:
        from core import config as _cfg
        if _cfg.get("llm.chat_first_stream_no_think"):
            dyn_msg["_lucy_think"] = "off"
    except Exception:  # noqa: BLE001 — a config read never breaks a turn
        _swallowed()


def _note_stream_usage(chunk) -> None:
    """The stream's last chunk carries the call's token usage (cache hit / write / thinking): into the turn's latency
    record (measurement only; `core.latency.note_usage`)."""
    usage = getattr(chunk, "usage", None)
    if usage is None:
        return
    try:
        from core import latency
        latency.note_usage(usage)
    except Exception:  # noqa: BLE001 — latency bookkeeping never breaks a turn
        _swallowed()


class Jarvis(ContextMixin, AgentLoopMixin, ToolExecutorMixin):
    @property
    def _agent_task_id(self):
        """Thread-local görev kimliği: arka plan görevi sohbetin task_id'sini ezmez."""
        local = getattr(self, "_agent_local", None)
        return getattr(local, "task_id", "") if local is not None else ""

    @_agent_task_id.setter
    def _agent_task_id(self, value):
        local = getattr(self, "_agent_local", None)
        if local is not None:
            local.task_id = str(value or "")

    def __init__(self):
        self._agent_local = threading.local()
        _require_llm_key()

        # Anahtar havuzu + sağlayıcı fallback: model rol zincirinden (LUCY_BRAIN / LUCY_CHEAP), hata olursa sıradaki sağlayıcı.
        self.client = make_client("chat")
        self._learn_client = make_client("learn")
        self._status_client = make_client("summarize")

        initialize()
        self._session_min_id = get_latest_message_id()
        # Önceki oturumun konuşmasını arka planda özetle (açılışı bekletmez); sonuç sonraki ask()'larda bağlama girer.
        threading.Thread(target=self._summarize_previous_sessions, daemon=True).start()
        threading.Thread(target=self._warm_local_dialogue, daemon=True).start()

        self.tasks = BackgroundTaskManager(self.run_background_task)
        self.scheduler = JarvisScheduler(self.tasks.submit)
        self._learn_queue = queue.Queue()
        self._learn_worker = threading.Thread(target=self._learning_loop, daemon=True)
        self._learn_worker.start()

        self._browser_lock = threading.Lock()
        self._mcp_lock = threading.Lock()
        self._tool_guard_lock = threading.Lock()
        # İç ses: tek uçuş + son cümleler (tekrar filtresi).
        self._voice_lock = threading.Lock()
        self._voice_recent = deque(maxlen=16)
        self.computer = _build_mcp_manager()
        self._init_tools()

        atexit.register(self.close)

    def _init_tools(self):
        """C7: Lucy's own tools exist at once, with or without MCP (an MCP failure used to drop see_screen + extra);
        MCP connects in the background so boot never waits on node. The registry is frozen (prefix cache, spec
        2026-11-22 §3): the list changes exactly once after boot, when the MCP tools are appended (`_connect_mcp`)."""
        self.available_tools = []
        self.mcp_tool_names = set()
        self._closed = False
        self._tools_lock = threading.Lock()
        self.mcp_ready = threading.Event()
        builtin_defs, see_screen_def, extra_defs = kur_arac_tanimlari()
        self.tool_definitions = list(builtin_defs) + [see_screen_def] + list(extra_defs)
        self._mcp_thread = threading.Thread(target=self._connect_mcp, name="mcp-connect", daemon=True)
        self._mcp_thread.start()

    def _connect_mcp(self):
        """Background MCP connect. The MCP tools are appended ONCE as a new list (append-only: the builtin prefix
        is kept, a reader holding the old list keeps a consistent snapshot); `mcp_ready` is set either way."""
        try:
            with self._mcp_lock:
                tools = list(self.computer.connect() or [])
            if self._closed:   # Lucy closed while node was starting: do not leave the MCP process behind
                self.computer.close()
                return
            mcp_defs = self._prepare_tools(tools)
            with self._tools_lock:
                # Executor lookups first, schemas last: the model can only call a tool once its schema is offered.
                self.available_tools = tools
                self.mcp_tool_names = {t.get("name") for t in tools if t.get("name")}
                self.tool_definitions = list(self.tool_definitions) + mcp_defs
            print(f"Lucy'nin araçları hazır: {len(self.tool_definitions)} araç (MCP + Tarayıcı + Yerel + Web).")
        except Exception as error:
            print(f"MCP bağlantısı kurulamadı: {error}")
            print(f"Lucy tarayıcı + yerel + web araçlarıyla çalışacak ({len(self.tool_definitions)} araç).")
        finally:
            self.mcp_ready.set()

    def _await_mcp(self, timeout=None):
        """A tool turn right after boot waits (bounded) for the background MCP connect, then goes on with what it has.
        True when MCP is settled (connected or failed); a bare test object without the event counts as settled."""
        ev = getattr(self, "mcp_ready", None)
        if ev is None or ev.is_set():
            return True
        if ev.wait(_MCP_WAIT_SEC if timeout is None else timeout):
            return True
        print("[MCP] bağlantı hâlâ kuruluyor; bu tur bilgisayar araçları olmadan sürüyor.")
        return False

    def _learn_turn(self, message, recent_history):
        learn_from_message(message, source_type="conversation", recent_history=recent_history,
                           client=self._learn_client)

    def _learning_loop(self):
        q = self._learn_queue   # one reference for the worker's life: close() never swaps it (shutdown race)
        while True:
            item = q.get()
            if item is None:
                q.task_done()
                break
            try:
                if callable(item):
                    item()
                    continue
                self._learn_turn(*item)
            except Exception:
                _swallowed()
            finally:
                q.task_done()

    def _summarize_previous_sessions(self):
        try:
            summarize_pending(self._status_client, None, self._session_min_id)
        except Exception as error:
            print(f"LUCY OTURUM ÖZETİ UYARISI > {error}")

    def _warm_local_dialogue(self):
        try:
            from memory import local_dialogue
            local_dialogue.warm()
        except Exception:  # noqa: BLE001 — missing runtime must not block startup or lexical recall
            _swallowed()

    def _history_window(self):
        """The chat history of this request: a window whose START stays put while it grows from HISTORY_MIN to
        HISTORY_MAX messages, then drops back to HISTORY_MIN. A plain "last 20" slid by one message every turn, so the
        history prefix changed on every request and was re-written to the prompt cache each time, never read
        (2026-11-29: ~8.5k cached tokens = system prompt only, ~1.4k+ re-written per chat call). With a fixed start the
        prefix is byte-identical between consecutive turns (cache read at 0.1x, shorter prefill); she always sees at
        least HISTORY_MIN messages."""
        base = int(getattr(self, "_session_min_id", 0) or 0)
        try:
            latest = int(get_latest_message_id() or 0)
        except Exception:  # noqa: BLE001 — no message store (unit setups): the plain last-HISTORY_MIN window
            _swallowed()
            return get_history(limit=HISTORY_MIN, min_id=base)
        anchor = getattr(self, "_hist_anchor", None)
        if anchor is None or anchor < base or latest - anchor > HISTORY_MAX or latest < anchor:
            anchor = max(base, latest - HISTORY_MIN)
            self._hist_anchor = anchor
        return get_history(limit=HISTORY_MAX + 10, min_id=anchor)

    def _wants_job_management(self, message):
        """Mesaj, bekleyen/çalışan bir iş ya da hatırlatma hakkında mı (iptal, durum, değiştirme)?"""
        low = _norm_tr(message)
        if _EXPLICIT_SCHEDULE_RE.search(low):
            return True
        if not _MANAGE_RE.search(low):
            return False
        try:
            if self.scheduler.list_jobs(limit=1):
                return True
        except Exception:
            _swallowed()
        try:
            return any(t.status in ("running", "waiting_approval") for t in self.tasks.list_tasks())
        except Exception:
            return False

    def _prepare_tools(self, tools):
        definitions = []
        for tool in tools:
            name = tool.get("name")
            # `click`: a point click has ONE hand, her own (`screen_click` / `mouse` -> `tools/input_hands.py`: one-batch
            # move + press, what Eray's hands did, what the screen did). The MCP's click-by-name (`tap`) stays.
            if not name or name in ("indicator", "see", "screenshot", "click"):
                continue
            schema = tool.get("inputSchema") or {"type": "object", "properties": {}}
            definitions.append({
                "type": "function",
                "function": {
                    "name": name,
                    "description": tool.get("description", "")[:1000],
                    "parameters": schema,
                },
            })
        return with_gerekce(definitions)   # Adım 4 Görev 8: ayrılmış `_gerekce` alanı tek yerden (bayrak açıkken)


    def _stream_completion(self, messages, on_sentence, cancel_event=None, pull=None):
        """One chat-lane stream round. `pull`: the lean lane's `core.turn.pull.Calls` (her read-only hands ride along; the
        round's tool calls are collected there, `pull.stream` runs them)."""
        _lat_mark("llm_call")   # brain request leaves here: llm_call -> llm_first_token is the provider's time
        stream = self.client.chat.completions.create(
            messages=messages,
            temperature=0.65,
            max_tokens=3072,
            stream=True,
            **_chat_escape.request_kwargs(lean=pull is not None, closed=bool(pull and pull.closed)),   # her hands are a call away
        )
        full_chunks = []
        buf = ""
        seen_chunk = False

        for chunk in stream:
            if (cancel_event and cancel_event.is_set()) or getattr(on_sentence, "tripped", False):
                break
            if not seen_chunk:   # first event of any kind (a thinking heartbeat counts): first_chunk -> first_token = thinking
                seen_chunk = True
                _lat_mark("llm_first_chunk")
            delta = (chunk.choices[0].delta.content or "") if chunk.choices else ""
            if pull is not None and chunk.choices:
                pull.feed(chunk.choices[0].delta)
            if chunk.choices and _chat_escape.has_call(chunk.choices[0].delta):
                _chat_escape.mark(on_sentence)   # she asked for her hands: `ask` continues this turn in the tool lane
            if not delta:
                _note_stream_usage(chunk)
                continue
            if not full_chunks:
                _lat_mark("llm_first_token")
            full_chunks.append(delta)
            buf += delta

            if _tool_markup_start(buf) >= 0:   # a call written as text: words before it stand (core/turn/text_call.py)
                clean_before = _clean_dsml_leak(buf)
                if clean_before:
                    for sent in _SENTENCE_SPLIT_RE.split(clean_before):
                        s = sent.strip()
                        if s:
                            on_sentence(s)
                _text_call.escalate(on_sentence)
                buf = ""
                break

            if _PARTIAL_DSML_TAIL_RE.search(buf):
                continue

            parts = _SENTENCE_SPLIT_RE.split(buf)
            if len(parts) > 1:
                for sent in parts[:-1]:
                    clean_s = _clean_dsml_leak(sent)
                    if clean_s:
                        on_sentence(clean_s)
                buf = parts[-1]

        tail = _clean_dsml_leak(buf)
        if tail and not (cancel_event and cancel_event.is_set()):
            on_sentence(tail)

        return _clean_dsml_leak("".join(full_chunks))


    def summarize_for_speech(self, text, instruction=None, fallback=None):
        """Metni sesli söylenecek konuşma diline çevirir (`core/turn/speech.summarize_for_speech`; davranış aynı)."""
        from core.turn import speech as _speech

        return _speech.summarize_for_speech(self._status_client, text, instruction=instruction, fallback=fallback)

    def quick_status_reply(self, user_question, current_status, anlam_box=None):
        """İş sürerken araya giren soru: tek Lucy sesi (CT1 B1) — kimlik + bağlam live_voice'ta. The returned line is NOT yet
        committed as said (`SpokenLine`): the dialog loop commits it when it hands the line to the speaker / prints it, and
        never when it drops the line as stale (live review 2026-12-08, M3)."""
        from core import live_voice

        return live_voice.status_reply(user_question, current_status, commit=False, anlam_box=anlam_box)

    def _voice_history(self, n: int = 6) -> list[str]:
        """Son n Lucy/assistant cümlesi (iç sesin kendini tekrar etmemesi için)."""
        try:
            hist = get_history(limit=max(12, n * 3), min_id=0)
        except Exception:
            return []
        lines = []
        for item in hist:
            if str(item.get("role") or "") != "assistant":
                continue
            text = str(item.get("content") or "").strip()
            if not text or text.startswith("[Arka Plan Özeti]"):
                continue
            lines.append(text[:220])
        return lines[-max(1, int(n)):]

    def _voice_context(self, kind: str, region: str = "", intensity: float = 0.5,
                       extra: str = "") -> tuple[str, str]:
        """Fiziksel iç ses istemini tekil bilinç snapshot'ından üret."""
        from core import consciousness

        return consciousness.inner_voice_context(kind, region, intensity, extra)

    def inner_voice(self, kind: str, region: str = "", intensity: float = 0.5,
                    extra: str = "", avoid: str = "", tags: list | None = None) -> str:
        """Fiziksel temas / spontan an için tek kısa iç ses cümlesi (`core/turn/speech.inner_voice`; davranış aynı)."""
        from core.turn import speech as _speech

        return _speech.inner_voice(self, kind, region, intensity, extra=extra, avoid=avoid, tags=tags)

    def ask(self, message, *args, **kwargs):
        """Tur girişi: gecikme saati + her çıkış yolunda tur kaydı (asıl iş `_ask_impl`)."""
        from core import latency
        latency.ensure_turn()
        on_sentence = kwargs.get("on_sentence")
        if on_sentence is not None:
            def _timed(s, _f=on_sentence):
                _lat_mark("first_sentence")
                return _f(s)
            kwargs["on_sentence"] = _timed
        ok, out, own = False, None, _lane.begin_turn()   # görev defteri işi YALNIZ kullanıcı turunda (tur 8 N1)
        try:
            token = _thin_core.begin(kwargs.get("anlam_box"))
            try:
                with _telemetry.bind_root(), _telemetry.attempt_scope():
                    out = self._ask_impl(message, *args, **kwargs)
            finally:
                _thin_core.finish(token, self, bool(out) and out != CANCEL_LINE and not _lane.cancel_set(args, kwargs))
            ok = True
            return out
        finally:   # tur başında açılan iş kapanır; iptal DURUMDUR (cancel_event), cevap metni değil (tur 8 N2)
            _lane.end_turn(out, ok, cancelled=out == CANCEL_LINE or _lane.cancel_set(args, kwargs), owner=own)
            try:
                # Boş cevap = Lucy sustu (söz başkasına, sessizlik ricası, geri bildirim): ses beklenmez, tur
                # "sessiz tur" notuyla yazılır (stab1: eskiden sonraki turda "ses gelmedi" sanılıyordu).
                voice, spoken = bool(kwargs.get("voice_mode")), bool(str(out or "").strip())
                latency.finish(expect_audio=voice and spoken, ok=ok,
                               note="sessiz tur" if voice and ok and not spoken else None)
            except Exception:
                _swallowed()

    def last_reply(self):
        """Lucy'nin bu oturumdaki son cevabı (ADR-043 A3c: "ne dedin" → hızlı iş `tekrarla`; eskiden beyinde kalıptı)."""
        try:
            hist = get_history(limit=10, min_id=self._session_min_id)
        except Exception:  # noqa: BLE001 — geçmiş okunamazsa tekrar edilecek söz yok
            return ""
        from core.mind.repeat_guard import strip_tags   # [anim]/[pause] etiketleri sesli okunmasın

        return next((strip_tags(m.get("content")) for m in reversed(hist)
                     if m.get("role") == "assistant" and strip_tags(m.get("content"))), "")

    def prefetch_memory(self, message):
        """Bellek geri çağırmayı ŞİMDİ başlat (router'la paralel); `ask` aynı mesaj için hazır alır."""
        from core.turn import prefetch

        def job():
            recent = _sanitize_history(get_history(limit=4, min_id=self._session_min_id))
            timing = {}
            return format_memory_context(message, context=_prev_user_text(recent, message), timing=timing), timing

        prefetch.start("memory", message, job)

    def _ask_impl(
        self,
        message,
        on_tool_start=None,
        on_approval=None,
        on_progress=None,
        cancel_event=None,
        pause_event=None,
        on_status_update=None,
        on_sentence=None,
        route_info=None,
        voice_mode=False,
        interrupted_context=None,
        skip_critic=False,
        fast_lane=False,
        anlam_box=None,
        on_lane=None,
    ):
        def _is_cancelled():
            return bool(cancel_event and cancel_event.is_set())

        def _set_status(text):
            if on_status_update is not None:
                try:
                    on_status_update(text)
                except Exception:
                    _swallowed()

        if not _is_esc_pressed():
            _clear_stale_mcp_cancel()
        if not skip_critic:   # dış içerik koruması tur başına; düzeltme (iç) turu aynı turdur, sıfırlamaz (R12-2)
            _tool_guard.begin_turn()
        on_approval = _tool_guard.approval_channel(on_approval, cancel_event)   # kanal yok → RET, konsol yok (R12-1)
        self._turn_cancel = cancel_event   # long tools (web_research) stop on Eray's "dur" (`_dispatch_tool` → Baglam)

        if on_sentence is not None:
            on_sentence = _wrap_directives(on_sentence, requested=_requested_body(anlam_box, not skip_critic), spoken=voice_mode)

        with _lat_span("history_pre"):
            recent_history = _sanitize_history(get_history(limit=4, min_id=self._session_min_id))
        _ct_turn = not skip_critic and _claudetest.active(message)   # Claude test turn (dev channel flag only)
        try:
            from core import bus
            bus.publish(bus.USER_ACTIVITY, text=str(message)[:200])
        except Exception:
            _swallowed()
        _saved = []

        def _commit_user():   # söz geçmişe/öğrenmeye YALNIZ kapı geçince, bir kez; düzeltme turunun iç istemi hiç (R11-3)
            if not _saved and not skip_critic:
                if _chat_escape.not_for_her(anlam_box, message):
                    # spoken words the understanding did not read as hers: no learning, in EVERY lane (overheard rule); no row
                    # either, except for words of UNCLEAR addressee she answers / acts on: a marked row (T6b SF1)
                    if not _ct_turn and _chat_escape.save_unsure(anlam_box, message, save_message):
                        _saved.append(1)
                    return
                _saved.append(1)
                _turn_facts.settle_unread()   # a real turn: the "heard, not understood" fact it was shown is used up (review 4, M2)
                if _ct_turn:   # history keeps it, tagged; no learning / relationship memory
                    save_message("user", f"{_claudetest.TAG} {message}")
                    _claudetest.note("learning")
                else:
                    save_message("user", message)
                    if not getattr(self, "_closed", False):   # after close() the worker is gone: nothing learns
                        if not _thin_core.defer(self._learn_turn, message, recent_history):
                            self._learn_queue.put((message, recent_history))

        # TurnPipeline: şerit turda BİR KEZ belirlenir ve tur boyunca değişmez.
        _set_status("Düşünüyorum")
        from core.turn import plan_turn

        _prev_user = _prev_user_text(recent_history, message)

        _mem_timing = {}   # memory_db / memory_embed sub-stages of turn_plan (metrics, below)

        def _memory_ctx(msg):
            from core.turn import prefetch
            got = prefetch.take("memory", msg, timeout=MEMORY_PREFETCH_WAIT, grace=MEMORY_PREFETCH_GRACE)
            if got is not prefetch.MISSING:   # barge-in prefetch; queued/hung job → inline, memory kept
                text, timing = got if isinstance(got, tuple) else (got, {})
                _mem_timing.update(timing, memory_prefetched=1.0)
                return text
            try:
                return format_memory_context(msg, context=_prev_user, timing=_mem_timing)
            except Exception as error:
                print(f"LUCY GERİ ÇAĞIRMA UYARISI > {error}")
                return ""

        direct = bool(anlam_box and anlam_box.get("direct") and route_info is None and not skip_critic)
        if direct:
            # Offer native tools on the first call. Only the model decides whether to use one.
            route_info = {"intent": IntentType.COMPUTER_TASK, "needs_tools": True, "query": str(message)}
        if fast_lane and route_info is None:
            from core import fast_lane as _fl
            route_info = _fl.chat_route()
        elif skip_critic and route_info is None and anlam_box is None:
            # The correction turn (`brain_agent._verify_and_recover`) carries Lucy's own retry text, not Eray's words: it
            # continues the outer tool turn, so it is a tool route, not a word classifier's / the LLM router's guess.
            route_info = {"intent": IntentType.COMPUTER_TASK, "needs_tools": True, "query": str(message)}
        # A spoken turn normally bets on a reply before the understanding has spoken (speculative stream, no wait). While
        # a conversation is going on beside her (the last utterance was not for her: a guest, a call) the bet is a full
        # chat call thrown away for nearly every sentence (live 2026-12-08: ~$0.02 each); then the understanding is
        # awaited first, bounded by the voice gate's own wait. Nothing she hears is skipped; a sentence for her ends it.
        _anlam_wait = 0.0 if on_sentence is not None else _lane.TEXT_WAIT_SEC
        if on_sentence is not None and anlam_box is not None:
            try:
                from core.understanding import overheard as _overheard
                if _overheard.overhearing():
                    _anlam_wait = _lane.SPEAK_WAIT_SEC
            except ImportError:
                _swallowed()
        plan = plan_turn(
            message, recent_history,
            route_info=route_info,
            route_fn=route_request,
            memory_fn=_memory_ctx,
            wants_job_management=self._wants_job_management,
            anlam_box=anlam_box, anlam_wait=_anlam_wait,
        )
        self._turn_plan = plan
        try:
            from core import latency as _lat
            _lat.record("turn_plan", plan.secs * 1000)   # includes the understanding wait + memory (see anlam_wait)
            if "memory_embed" in _mem_timing:
                _lat.record("memory_embed", _mem_timing["memory_embed"] * 1000)
            if "memory_db" in _mem_timing:
                _lat.record("memory_db", _mem_timing["memory_db"] * 1000)
        except Exception:
            _swallowed()
        route_info = plan.route_info
        memory_context = plan.memory_context
        fast_lane = plan.is_chat
        manage_only = plan.manage_only
        needs_tools = plan.needs_tools
        intent = route_info["intent"]
        routed_query = route_info["query"]
        cap_plan = plan.capability   # ADR-043 A3b: şerit ve araçlar anlamdan (core/understanding/capabilities)
        # The look rides with the turn: understanding says the request is about the screen -> the capture starts now (beside
        # the context build) and is in the first tool-lane request (`look_ahead`). None = nothing started (flag off / not "ekran").
        look_job = None if (manage_only or not needs_tools) else _look_ahead.start(
            lambda: self.look_ahead_capture(message), cap_plan)

        def _hold_ok():   # review W1 MF1: her hold tags apply only to an answer to words said to her (called when a tag exists)
            return _chat_escape.said_to_her(anlam_box, message, wait=_lane.SETTLE_WAIT_SEC)
        if anlam_box is not None and not plan.speculative:
            if on_lane is not None and not on_lane(plan.lane):
                return ""   # söz Lucy'ye değil / yalnız geri bildirim / hızlı iş: tur dinleyicide, hiçbir araç çalışmaz
            _lane.consume_followup(cap_plan, anlam_box.get("anlam"))   # an answered clarification closes only now (T6b SF3)
        if not direct and (not plan.speculative or on_sentence is None):   # spekülatif akışta kapı akışın içinde (aşağıda)
            _commit_user()
        try:
            from core import metrics
            metrics.add_stage("turn_plan", plan.secs)
            for _k in ("memory_db", "memory_embed"):
                if _k in _mem_timing:   # cost of the memory work (off the critical path when prefetched)
                    metrics.add_stage(_k, _mem_timing[_k])
            if "memory_prefetched" in _mem_timing:
                metrics.add_stage("memory_prefetched", 0.0)   # marker: memory came from the barge-in prefetch
        except Exception:
            _swallowed()

        # Ruh hali + gönül alma her şeritte çalışır (LLM'siz, ucuz). Recovery'nin iç
        # çağrıları (skip_critic=True) tur sayacını/ruh halini şişirmesin diye atlanır.
        if _ct_turn:
            _claudetest.note("turn mood/repair/jealousy")
        elif not skip_critic:
            if not _thin_core.defer(_turn_mood, message, True):
                _turn_mood(message, anlam_box is not None)

        # Ajan denetimi (observer + tur kimliği) yalnız araç şeridinde.
        if not _recovery_keep_task_id(getattr(self, "_agent_task_id", "")):
            self._agent_task_id = "" if fast_lane or direct else _lane.start_agent_audit(message, voice_mode, plan)

        mode_label = "GÖREV YÖNETİMİ" if manage_only else ("AÇIK" if needs_tools else "SOHBET")
        if plan.classified.startswith("anlam"):
            print(f"\n[ANLAM] Şerit: {plan.lane.upper()}{' (spekülatif)' if plan.speculative else ''} {plan.notes}")
        elif fast_lane:
            print("\n[FAST-LANE] Niyet: SOHBET | Router/denetim kapalı")
        else:
            print(f"\n[ROUTER] Niyet: {intent.value.upper()} | Araçlar: {mode_label}")

        hold = (anlam_box or {}).get("voice_hold") if voice_mode and not skip_critic else None
        drafting = bool(hold and plan.speculative and on_sentence and on_lane and self.tool_definitions)
        if not skip_critic and hold is None:
            hold = (anlam_box or {}).get("dispatch_hold") or (anlam_box or {}).get("voice_hold")
        draft = None
        _lean_turn = _lean_context.use(needs_tools or drafting, manage_only)
        with _lat_span("context_build"), _telemetry.span("context_build"):
            parts, dyn = self._build_context(
                message, needs_tools=needs_tools or drafting, manage_only=manage_only,
                memory_context=memory_context, voice_mode=voice_mode,
                interrupted_context=interrupted_context, routed_query=routed_query,
                chat_escape=True,   # both chat requests (spoken stream, typed call) carry `need_hands`
                lean=_lean_turn or None, anlam_box=anlam_box,   # None: the lane decides (a tool turn is lean too, slice 5)
            )
        _built = len(dyn)
        if _ct_turn:   # Claude test turn: no anger-refusal offer; do it directly (red lines still apply in tools)
            dyn.append(_claudetest.PROMPT_LINE)
        elif anlam_box is not None and anlam_box["ev"].is_set():   # C3: öfkeyle ret teklifi; karar Lucy'nin (soul/veto_gate)
            from soul import veto_gate
            dyn.extend(filter(None, [veto_gate.prompt_line(anlam_box.get("anlam"))]))
        if anlam_box is not None and anlam_box["ev"].is_set():   # the reading (referent of "yaptın mı?") when already in
            if not _lean_turn:   # the lean block carries the reading itself
                dyn.extend(filter(None, [_turn_facts.meaning_line(anlam_box.get("anlam"))]))
            dyn.extend(_control_facts(anlam_box, cap_plan, "\n".join(dyn)))   # what the task engine really did (i2)
        system_content = "\n\n".join(parts)
        dynamic_content = "\n\n".join(dyn)
        _note_prompt_version(system_content)
        with _lat_span("history_full"):
            window = self._chat_history(message) if _lean_turn else self._history_window()
            history = _sanitize_history(window, with_trail=True)
        if not _saved:   # spekülatif tur: söz henüz yazılmadı (kapı bekleniyor) ama model onu görür
            history.append({"role": "user", "content": str(message)})
        # Önbellek dostu sıra: [statik sistem] + [geçmiş] + [son kullanıcı mesajı] + [dinamik bağlam].
        # Dinamik blok (saat, bilinç, bellek) her tur değişir; geçmişin ÖNÜNDE dururken önek önbelleği geçmişi
        # yakalayamıyordu. En sonda: önceki turun öneki bu turda bayt bayt aynı (DeepSeek ve Claude önbelleği).
        messages = [_system_message(parts)] + history
        _dyn_idx = _put_dynamic(messages, None, dynamic_content)
        # Step 3 ("one set of hands"): the turn's thinking effort comes from understanding (core/turn/effort.py).
        _dyn_idx = _set_effort(messages, _dyn_idx, _effort.for_box(anlam_box, tool_lane=needs_tools))

        def _enter_tool_lane(esc_gate, hands=False, said_aloud="", raw_answer="", unshown=""):
            """The chat -> tool-lane switch of this turn, shared by the spoken stream and the typed call. `hands`: she called
            `need_hands` (the lane listener hears "tool", the scope is noted, her words beside the call stay a fact: said
            aloud (`said_aloud`) or never shown (`unshown`)). False = the lane listener refused: the turn ends."""
            nonlocal fast_lane, needs_tools, _dyn_idx, _lean_turn
            _was_lean, _lean_turn = _lean_turn, False
            if hands:
                print("[ANLAM] Şerit: CHAT → TOOL (need_hands: elleri ve gözleri istedi)")
                if on_lane is not None and not on_lane("tool"):
                    return False
                _chat_escape.note_scope(cap_plan)   # no decided scope: mark it unknown (red-line gate) unless real families exist
            # What she already said aloud (also on a late understanding escalation, not only on `need_hands`) stays a fact for
            # the tool lane: it must not repeat or contradict it. A fact only; "" when nothing was said or shown.
            if _was_lean:   # the lean chat block becomes today's full tool-lane block (prompt and context)
                _lean_context.to_tool_lane(self, message, parts, dyn, _built, anlam_box, memory_context=memory_context,
                                           voice_mode=voice_mode, interrupted_context=interrupted_context, routed_query=routed_query)
                messages[0] = _system_message(parts)
            _note = _chat_escape.said_note(said_aloud) or _chat_escape.unshown_note(unshown)
            if _note:
                dyn.append(_note)
            if voice_mode and VOICE_TOOL_ANSWER_NOTE not in dyn:   # the tool lane's answer is spoken too (eval g2)
                dyn.append(VOICE_TOOL_ANSWER_NOTE)
            _ctl = _control_facts(anlam_box, cap_plan, "\n".join(dyn))   # the understanding may have landed only now (i2)
            dyn.extend(_ctl)
            if _note or voice_mode or _ctl or _was_lean:
                _dyn_idx = _put_dynamic(messages, _dyn_idx, "\n\n".join(dyn))
            _commit_user()
            if said_aloud and not skip_critic:   # what she did say before reaching for her hands is part of the conversation
                save_message("assistant", f"{_claudetest.TAG} {said_aloud}" if _ct_turn else said_aloud)
                # …and a reply she spoke like any other: her memory of it, and the tags in it (`[tavir:]`, `[sitem:]`) reach
                # their owners once, as on the chat path (`acted`: the turn goes on to act, so no refusal record)
                remember_reply(said_aloud, raw=raw_answer, acted=True, test=_ct_turn, answers_him=_hold_ok)
            self._turn_plan = _lane.escalated_plan(plan, esc_gate)   # görev defteri araç turunu ve "devam"ı görsün
            fast_lane = False   # araç şeridi: denetim (observer/critic) de açılır
            messages[_dyn_idx].pop("_lucy_think", None)   # the tool lane keeps its adaptive thinking (6e)
            self._agent_task_id = self._agent_task_id or _lane.start_agent_audit(message, voice_mode, self._turn_plan)
            needs_tools = True
            if TOOL_SYSTEM_ADDON.strip() not in parts:
                # The same system prompt as a turn that started in the tool lane: one cache entry, and no leftover
                # chat-lane "answer directly" line in a tool turn.
                if len(parts) > 1 and parts[1] == CHAT_LANE_LINE:
                    parts[1] = TOOL_SYSTEM_ADDON.strip()
                else:
                    parts.insert(1, TOOL_SYSTEM_ADDON.strip())
                messages[0] = _system_message(parts)
            _dyn_idx = _set_effort(messages, _dyn_idx, _effort.for_box(anlam_box, tool_lane=True))
            return True

        if not needs_tools and on_sentence is not None:
            gate = _lane.OpenGate(on_sentence)   # the lane is the understanding's call, never a word in her reply
            gate = _lane.wrap_speculative(gate, plan, anlam_box, on_lane)   # A3b: anlam araç derse söylenmeden geçiş
            if hasattr(gate, "take_rethink") and not _lean_turn:   # lean: no re-stream (the gate never trips on a rethink)
                gate.effort = messages[_dyn_idx][_effort.MARK]
            _first_stream_no_think(messages[_dyn_idx])   # 6e opt-in (default off: adaptive low, she thinks when needed)
            with _lane.commit_on_error(gate, _commit_user, message):   # sağlayıcı düşse de Lucy'ye söylenen söz kaybolmaz
                if drafting:
                    with _telemetry.span("voice_draft"):
                        answer, draft = _voice_draft.stream(self, messages, gate, cancel_event)
                else:
                    answer = (_pull.stream(self, messages, gate, cancel_event, message) if _lean_turn
                              else self._stream_completion(messages, gate, cancel_event))
                _re = gate.take_rethink() if hasattr(gate, "take_rethink") else None
                if _re and not _is_cancelled():   # understanding asks for real reasoning: redo the unspoken stream
                    draft = None
                    print(f"[EFFORT] sohbet akışı yeniden: {_re} (anlam düşünmek istiyor)")
                    _dyn_idx = _set_effort(messages, _dyn_idx, _re)
                    gate.hands_requested = False   # a `need_hands` of the discarded stream does not carry to the redone one
                    answer = self._stream_completion(messages, gate, cancel_event)
                if hasattr(gate, "settle") and not _is_cancelled():
                    gate.settle()   # late understanding: asked-for work never ends as a chat answer (lane.LaneGate)
            if getattr(gate, "cancelled", False):
                return ""   # söz Lucy'ye değildi: hiçbir şey söylenmedi, geçmişe yazılmaz
            answer, raw_answer = split_will_tags(answer)   # Adım 3: irade etiketleri yalnız note_reply'a (ham)
            _esc = bool(getattr(gate, "escalate", False))
            # She called the chat lane's `need_hands` (core/turn/chat_escape.py): whatever she already said aloud stands, and
            # the SAME turn goes on in the tool lane below (the path an understanding escalation takes). An escalation the
            # understanding itself made (the tool lane is its plan: media, a bare "devam", a follow-up...) wins over the
            # escape: the turn goes on in the tool lane and what she said stays a fact (review M1).
            _hands = _chat_escape.requested(gate) and not _is_cancelled() and not _esc
            # What she really handed to the speaker this turn (not what the model streamed): the record of her spoken words.
            _said, _said_raw = split_will_tags(_lane.said_text(gate))
            # The understanding (maybe only now, after the pre-turn wait) says the words were NOT said to her: her own spoken
            # line is still recorded below, but the other person's words are never saved as Eray's `user` row nor learned
            # from (they live in the `overheard` record).
            _foreign = _chat_escape.not_for_her(anlam_box, message)

            def _record_chat(text, raw):
                """A chat answer as said, once: the küslük/fatigue step, Eray's row (never for words not said to her), her own
                line, her memory of it. The one place the chat lane's records are written."""
                if skip_critic:   # R11-3: düzeltme turu kaydetmez; tek kayıt dış turda
                    return
                _after_lucy_reply(text, test=_ct_turn)
                _commit_user()   # his row once (words not said to her: none; unclear addressee: the marked row; never learned)
                save_message("assistant", f"{_claudetest.TAG} {text}" if _ct_turn else text)
                remember_reply(text, raw=raw, test=_ct_turn, answers_him=_hold_ok)

            if _is_cancelled() and not _esc:
                # Barge-in / stop mid-stream: what passed the gate is what was heard, so that is what is recorded (review S2);
                # a chunk that was generated but never voiced is not hers.
                answer, raw_answer = _said, _said_raw
                # The stop may have come BEFORE the understanding landed: wait for it (bounded) before anything is committed as
                # his, so a guest's words are never his `user` row nor learned (T6b SF4).
                _foreign = _chat_escape.not_for_her(anlam_box, message, wait=_lane.SETTLE_WAIT_SEC)
                if not answer.strip():
                    return "" if _foreign else (_commit_user() or "")
            if _hands:
                # The escape only counts when the understanding says the words were for her (core/turn/chat_escape.verdict).
                _hv = _chat_escape.verdict(anlam_box, wait=0.0 if hasattr(gate, "settle") else None, message=message)
                if _hv in ("ignore", "clarify"):
                    if not _said.strip() or _is_cancelled():
                        # nothing said: no reply. His words are his row unless they were not hers (the empty-stream branch below
                        # keeps the same record: a late "clarify" / "devam" turn leaves a consistent history; T6b SF6)
                        return "" if _foreign else (_commit_user() or "")
                    # She had already spoken (late understanding): the hands stay shut, but her words are recorded as said
                    # below, once (the speaker has them; `already_streamed` keeps the loop from voicing them again).
                    print("[ANLAM] need_hands kapalı: söz Lucy'ye değil ya da netleşmedi; söylenen cümleler kaydedilir")
                    _hands, answer, raw_answer = False, _said, _said_raw
                elif _hv != "ok":
                    print(f"[ANLAM] need_hands yok sayıldı: anlam gelmedi ya da okunamadı (ev={bool(anlam_box and anlam_box['ev'].is_set())}); tur sohbet cevabı olarak kalır")
                    _hands = False
                    if not answer.strip():
                        return _commit_user() or ""   # nothing said and no hands: a quiet chat turn, never a silent tool turn
            if not _hands and not gate.tripped and (_lane.tags_only(raw_answer) or (raw_answer.strip() and not answer.strip())):
                if not skip_critic:   # D-3: yalnız etiket = Lucy sustu; tavır etiketi yine irade'ye ulaşır
                    remember_reply("", raw=raw_answer, test=_ct_turn, answers_him=_hold_ok)
                return "" if _foreign else (_commit_user() or "")
            answer = "" if gate.tripped else answer
            _said_aloud = _said if (_hands or _esc) else ""   # a late escalation keeps what she already said, too
            if _hands or _esc:
                raw_answer = _said_raw
            if answer and not _hands:
                # Sohbet şeridi de küslük sayacını/konuşma yorgunluğunu işler (eskiden yalnız
                # araç şeridi çağırıyordu → sesli sohbette küslük hiç bitmiyordu).
                _record_chat(answer, raw_answer)
                _emit_task_done(self, answer, tools=0)
                return answer
            # Eğer model araç/XML çağırmak istediği için boş kaldıysa araçları açıp normal ajan döngüsüne geç
            if _esc:   # A3b: anlam araç / iş yönetimi gerektiriyor
                cap_plan, route_info, manage_only = gate.plan, gate.plan.route_info(), gate.plan.lane == "manage"
                if look_job is None and not manage_only:   # a late understanding escalation: the same look, started now
                    look_job = _look_ahead.start(lambda: self.look_ahead_capture(message), cap_plan)
                if on_lane is not None and not on_lane(gate.plan.lane):
                    if _said.strip():
                        _record_chat(_said, _said_raw)   # the listener took the turn, but what she already said stays recorded
                    return ""
                _lane.consume_followup(gate.plan, anlam_box.get("anlam"))   # a clarification's answer closes its question only now
            elif not _hands:
                # An EMPTY chat stream (no words, no escape, no escalation: e.g. leaked tool markup only): the tool lane may open
                # only on the understanding's word, like every other entry into it (review M2). Not for her / unclear / not
                # arrived: a quiet chat turn (Eray's row only when the words were his to say to her), never hands on words
                # nobody understood.
                _hv = _chat_escape.verdict(anlam_box, wait=0.0 if hasattr(gate, "settle") else None, message=message)
                if _hv != "ok":
                    print("[ANLAM] boş sohbet akışı: anlam eller açılmasına izin vermedi; tur sessiz bir sohbet turu olarak kalır")
                    return "" if _foreign else (_commit_user() or "")
                print("[ANLAM] Şerit: CHAT → TOOL (boş sohbet akışı)")
                if on_lane is not None and not on_lane("tool"):
                    return ""
                _chat_escape.note_scope(cap_plan)   # no decided scope: marked unknown (red-line gate) unless real families exist
            if not _enter_tool_lane(gate, _hands, _said_aloud, raw_answer):
                return ""

        # Typed / API chat turn (no sentence stream): the ONE chat call carries the same `need_hands` escape as the spoken
        # stream and goes through the same verdict and the same switch (`_enter_tool_lane`). Without a call its answer is
        # what the loop below uses (`_first_resp`), so the turn costs one request, as before.
        _first_resp = None
        if not needs_tools and on_sentence is None and not _is_cancelled() and not _is_esc_pressed()                 and not (pause_event is not None and pause_event.is_set()):
            _lat_mark("llm_call")
            _first_resp = self.client.chat.completions.create(messages=messages, temperature=0.75,
                                                              **_chat_escape.request_kwargs(lean=_lean_turn))
            _lat_mark("llm_first_done")
            if _lean_turn:   # lean: her look-ups (read-only hands) run inline before the answer (core/turn/pull.py)
                _first_resp = _pull.typed(self, messages, _first_resp, _is_cancelled, message)
            _first_msg = _first_resp.choices[0].message
            if _chat_escape.has_call(_first_msg) and not _is_cancelled():
                _hv = _chat_escape.verdict(anlam_box, message=message)   # the same gate as the spoken stream
                if _hv == "ignore":
                    return ""   # not for her / to be ignored: nothing said, nothing saved
                if _hv != "ok":   # "clarify" (unclear words, the loop asks) and "undecided" alike: her chat answer stands
                    print("[ANLAM] need_hands yok sayıldı: anlam gelmedi, okunamadı ya da söz netleşmedi; tur sohbet cevabı olarak kalır")
                else:   # her words beside the call were never shown: kept as a fact for the tool lane (not saved)
                    _draft = split_will_tags(_clean_dsml_leak(_first_msg.content or ""))[0]   # no raw will tags in the note
                    if not _enter_tool_lane(None, True, unshown=_draft):
                        return ""
                    _first_resp = None

        # Step 5 T8 (vizyon §19A, ADR-043): every lane sends the same fixed-order FULL tool list. Tools are the first
        # block of the request, so a list that changes per turn breaks the prompt-prefix cache for the whole system
        # prompt; hiding tools by words also produced "I have no tool for this". The lane / family / word-rule output
        # is only a late hint in the dynamic block (after the cached prefix); the manage lane is steered by its addon.
        if needs_tools and anlam_box is not None and not _chat_escape.said_to_her(anlam_box, message):
            _provenance.demote_unclear(message)   # T6c M-A / W1 MF1: words not clearly hers carry no Eray authority into her hands
        if needs_tools:
            _lane.note_followup_door(cap_plan)   # a clarification's follow-up keeps the stricter door of the first request (S1)
            with _telemetry.span("mcp_wait", ceiling_ms=_MCP_WAIT_SEC * 1000.0):
                self._await_mcp()   # C7: first tool turn after boot gets the computer tools (bounded wait)
        tool_defs = self.tool_definitions
        _htv = _hands_v2.start_turn(self, bool(needs_tools and not manage_only))   # Hands v2: computer tool + diet, this turn only
        tool_defs = _htv.tools(tool_defs)
        policy_plan, _from_words = None, False
        if needs_tools and not manage_only and tool_defs:
            try:
                from core import tool_policy as _tpol
                policy_plan, _from_words = _lane.tool_policy(message, cap_plan, anlam_box)   # A3b: anlamdan
                _tpol_hint = _tpol.hint_block(policy_plan or ({"hint": "Araç gerekiyorsa dikkat et."} if direct else None), tool_defs)
                if _tpol_hint:
                    dyn.append(_tpol_hint)
                    _dyn_idx = _put_dynamic(messages, _dyn_idx, "\n\n".join(dyn))
            except Exception:
                _swallowed()
        if needs_tools and not manage_only and not skip_critic and not _is_cancelled():
            try:
                from core.hands import preread
                _pre_hint = preread.take_hint()
                if _pre_hint:
                    dyn.append(_pre_hint)
                    _dyn_idx = _put_dynamic(messages, _dyn_idx, "\n\n".join(dyn))
            except Exception:  # noqa: BLE001 - pre-read is optional and must never break a turn
                _swallowed()

        if look_job is not None:   # the look taken beside the preparation: in the first request, or the turn goes on without
            try:
                _look_msg = self.look_ahead_message(look_job.take(_look_ahead.wait_sec())) if needs_tools else None
            except Exception:
                _swallowed()
                _look_msg = None
            if _look_msg is not None:
                messages.insert(_dyn_idx, _look_msg)   # before the dynamic block: the cached prefix keeps its shape
                _dyn_idx += 1
                print("[ANLAM] Ekran bakışı ilk araç çağrısına eklendi (önden alındı)")

        tool_call_count = 0
        used_tool_names = []

        # Deterministik ön çalıştırma: "X kanalının son videosunu aç" gibi işlerde aracı
        # modelden ÖNCE çalıştır; model yalnız sonucu cümleye döker (15 araç/43 sn -> 1 araç).
        tools_closed = False   # a finished prefetch answers the turn: the list stays (cache), tool_choice none
        if (policy_plan and policy_plan.get("prefetch") and not _from_words
                and (not hold or (hold.wait(cancel_event) and not hold.changed))):
            _pf = policy_plan["prefetch"]
            pre_text = ""
            try:
                with _voice_draft.proposal(hold, 0, cancel_event, pause_event):
                    pre_text = self._execute_tool(_pf["name"], _pf.get("args") or {}, question=message)
            except Exception:
                _swallowed()
            if pre_text and _tool_result.is_ok(pre_text, _pf["name"]):
                from core.redline import icerik   # Görev 8: kırpma veri sınırını (`</dis_veri>`) düşürmesin
                tool_call_count = 1
                used_tool_names.append(_pf["name"])
                if _pf["name"] == "youtube_find":
                    # A2 (ADR-043): ön sonuç ADAYLARDIR; seçimi ve açmayı Lucy yapar (araçlar açık kalır).
                    messages.append({"role": "system", "content": (
                        f"[ÖN SONUÇ — youtube_find]\n{icerik.kisalt(pre_text, 2200)}\n\n"
                        "Eray'ın isteğine (kanal, tür, güncellik) uyan adayı SEÇ ve browser_tab ile aç; uyan yoksa "
                        "youtube_find ile farklı ara ya da dürüstçe söyle.")})
                else:
                    messages.append({
                        "role": "system",
                        "content": (
                            f"[ÖN SONUÇ — {_pf['name']}]\n{icerik.kisalt(pre_text, 1400)}\n\n"
                            "Bu sonucu kullanarak Eray'a kısa ve doğal Türkçe cevap ver. "
                            "Sonucu uydurmadan aktar; başka araç çağırma."
                        ),
                    })
                    tools_closed = True

        _pre_calls = tool_call_count   # C3: ön arama (R0 aday) Lucy'nin işi yapması değildir (öfkeyle ret kaydı)
        _acted_ok = False
        answer = spoken = _gate = None   # spoken: what was voiced of the final answer (R10-1); _gate: `_critic_gate`, once
        held_voice = False   # the final answer waits for the critic's verdict (a judged turn is not voiced before it)
        goal_revisions: list[str] = []
        esc_stop_event = threading.Event()
        esc_triggered = threading.Event()
        proof = _effect_verify.TurnEvidence()

        def _watch_esc():
            while not esc_stop_event.is_set():
                if _is_esc_pressed():
                    esc_triggered.set()
                    break
                time.sleep(0.05)

        watcher = None
        # Step 5 T3 (ADR-044): no 36-round / 55-call cap. The turn ends when the model answers, on cancel/ESC, or when
        # the loop fuse sees the same call return the same result with no progress (then one closing answer, tools
        # listed but closed). A runaway of distinct calls is the gateway's runaway fuse (llm.runaway_per_min).
        fuse = _loop_fuse.Fuse("tur")
        from core.turn.claim_check import ToolLaneClaims, action_verified
        claim_guard = ToolLaneClaims()   # L1: the final answer must not claim an action no tool did this turn
        markup_nudged = False   # a tool call written as text gets one real-call round per turn (2026-12-15)
        _said_before = []   # words of a call-written-as-text round already heard: its nudge round is not voiced again
        send_tools = bool(needs_tools and tool_defs)
        offer_control = direct
        tool_statuses = []   # T14-lite: per-call result status (a skill is saved only from a verified turn)
        tool_images = {}     # tool call id -> pictures its tool handed to this loop (screen looks, core/turn/eyes.py)
        # Trouble raises the effort; two failed approaches → one advisor call; then report (core/turn/effort.py).
        ladder = _effort.Ladder(level=messages[_dyn_idx].get(_effort.MARK) or _effort.TOOL_DEFAULT)
        _deep = _effort.deep_model(anlam_box) if send_tools else None   # D7: a `derin` tool turn: LUCY_DEEP
        print(f"[EFFORT] tur: {ladder.level}" + (f" · {_deep}" if _deep else ""))
        # (name, args, full result) of this turn: the critic's evidence and the advisor's input (prefetch included)
        turn_calls = [(_pf["name"], _pf.get("args") or {}, pre_text)] if _pre_calls else []
        if draft is None:
            _telemetry.emit("voice_draft_decision", reused=False, reason="no_draft")
        if not skip_critic:
            _turn_trail.take_inner()   # a recovery turn's calls reach this turn's trail (below); stale ones never
        revision = 0
        try:
            while True:
                if _is_cancelled():
                    answer = CANCEL_LINE
                    break

                if esc_triggered.is_set() or _is_esc_pressed():
                    esc_triggered.set()
                    answer = _say_fact(_ESC_FACT)
                    break

                while pause_event is not None and pause_event.is_set():
                    if _is_cancelled() or esc_triggered.is_set() or _is_esc_pressed():
                        break
                    time.sleep(0.1)

                if _is_cancelled() or (hold and not hold.wait(cancel_event, pause_event)):
                    answer = CANCEL_LINE
                    break
                _fz = fuse.check()
                can_use_tools = send_tools and not tools_closed and not _fz.dur
                # CT1 B5: ek söz bu ajan turunda okunur — yalnız araç kullanılabiliyorsa (final 11); değilse kutuda
                # kalır, tur sonunda `leftover` → sonraki tur olur (yapılamayacak ek yutulmaz).
                revision = hold.revision if hold else 0
                if can_use_tools:
                    _ekler = _addenda.drain_messages(save_message, revisions=goal_revisions)
                    if _ekler:   # Eray's addendum is new information for the fuse (not a loop)
                        draft = None
                        fuse.progress("bilgi", _loop_fuse.signature("ek", {"m": [m.get("content") for m in _ekler]}))
                        _addenda.extend_plan(messages, _ekler, goal_revisions)

                req_messages = messages
                if _fz.dur:
                    req_messages = messages + [{"role": "system", "content": _loop_fuse.message(_fz)}]

                request = {
                    "messages": req_messages, "temperature": 0.75,
                    # İlk doğrudan tur: dinamik blok için okunmayacak önbellek yazma (Bedrock Sonnet maliyeti).
                    **({"_lucy_no_dyn_cache": True} if direct and tool_call_count == 0 else {})}
                if _deep:
                    request["model"] = _deep   # the chat chain stays behind it as the fallback (llm_gateway.build_chain)
                if send_tools:   # T8: the same list on every request; closed rounds keep it (prefix cache)
                    request["tools"] = [*tool_defs, _thin_core.CONTROL] if offer_control else tool_defs
                    _htv.rewrite(req_messages)   # hints naming see_screen follow her hands (idempotent: cache-stable)
                    request["tool_choice"] = "auto" if can_use_tools else "none"

                if draft is not None:
                    if _voice_draft.decide(draft, anlam_box, cap_plan, tool_defs, can_use_tools=can_use_tools,
                                            deep=_deep, look_job=look_job):
                        _first_resp = draft
                    draft = None
                if _first_resp is not None:   # a complete first call, still subject to all normal checks
                    response, _first_resp, _heard = _first_resp, None, []
                else:
                    _lat_mark("llm_call")
                    # Heard as it is written (answer_stream) only where nothing needs the whole text first: a tool ran (no
                    # claim review) and the critic would not hold the answer for its verdict (peek: no side effect).
                    _voice = (on_sentence is not None and not _said_before
                              and (_acted_ok or (_all_ok(tool_statuses) and bool(tool_statuses)))
                              and not proof.missing.is_set() and _critic_gate(
                                  self, tool_call_count, used_tool_names, _is_cancelled(), skip_critic, fast_lane,
                                  needs_tools, anlam_box, turn_calls, claim_guard.corrections, peek=True) != "run")
                    response, _heard = _answer_stream.create(   # stop: ESC read while the round streams (it sets the mark)
                        self.client, request, on_sentence if _voice else None, cancel_event,
                        stop=lambda: esc_triggered.is_set() or (_is_esc_pressed() and not esc_triggered.set()))
                    _lat_mark("llm_first_done")
                assistant_message = response.choices[0].message

                if hold and hold.wait(cancel_event) and revision != hold.revision:
                    continue   # the next round reads the correction before a stale proposal can act

                if _is_cancelled():
                    answer = CANCEL_LINE
                    break
                if esc_triggered.is_set():   # pressed while the round was heard: no more of it, no tool of it runs
                    answer = _say_fact(_ESC_FACT)
                    break

                if offer_control:
                    if can_use_tools and _thin_core.requests_control(assistant_message):
                        anlam_box["request_control"] = True
                        return ""
                    _commit_user()
                    offer_control = False

                # Closed round (fuse stopped / prefetch answered): a stray tool call is not run; its words stand.
                if not assistant_message.tool_calls or not can_use_tools:
                    raw_text = assistant_message.content or ""
                    if can_use_tools and not tools_closed and not markup_nudged and _text_call.written(raw_text):
                        markup_nudged = True   # a call written as text ran nothing: one real-call round (text_call)
                        _said_before = list(_heard)
                        _text_call.nudge(messages, raw_text)
                        continue
                    answer = _clean_dsml_leak(raw_text)
                    if not answer:
                        retry_resp = self.client.chat.completions.create(
                            messages=req_messages + [{
                                "role": "system",
                                "content": "Eray'ın son mesajına doğrudan doğal Türkçe yanıt ver; araç çağırma.",
                            }],
                            temperature=0.75, **({"model": _deep} if _deep else {}),   # same model as the turn (D7)
                            **_closed_tools(tool_defs if send_tools else None),
                        )
                        # No canned line (6c): a model that gave no words twice means she says nothing this turn.
                        answer = _clean_dsml_leak(retry_resp.choices[0].message.content or "")
                        if not answer.strip():
                            _log_silent_turn()
                    _rv = claim_guard.review(
                        answer, acted=_acted_ok, can_use_tools=can_use_tools,
                        uncertain=(tool_call_count > 0 and not _acted_ok),
                    )
                    if _rv.message is not None:   # unbacked claim: not voiced; do it now or say so (claim_check)
                        messages.append(_rv.message)
                        tools_closed = tools_closed or _rv.close_tools
                        continue
                    answer = _rv.answer
                    if on_sentence is not None:
                        _gate = _critic_gate(self, tool_call_count, used_tool_names, _is_cancelled(), skip_critic, fast_lane,
                                             needs_tools, anlam_box, turn_calls, claim_guard.corrections)
                        if _heard:   # already heard as it was written; its gate was asked (peek) before the round
                            spoken = " ".join(_heard)
                        elif _gate == "run":   # voiced after the verdict, once (below): no "done" heard before a rejection
                            held_voice = True
                        else:
                            spoken = _emit_sentences(answer, on_sentence, cancel_event)
                    break

                # Offering tools does not make a chat or a control handoff a ledger job.
                if direct and not self._agent_task_id:
                    self._agent_task_id = _lane.start_agent_audit(message, voice_mode, plan)
                if watcher is None:
                    watcher = threading.Thread(target=_watch_esc, daemon=True)
                    watcher.start()

                if on_progress is not None and assistant_message.content and not (_heard or _said_before):   # heard: said
                    prog = _clean_dsml_leak(assistant_message.content)
                    if prog:
                        _set_status(prog)
                        try:
                            on_progress(prog)
                        except Exception:
                            _swallowed()

                messages.append(assistant_message.model_dump(exclude_none=True))
                _said_before = []

                def _run_one_tc(tc):
                    while pause_event is not None and pause_event.is_set():
                        if _is_cancelled() or esc_triggered.is_set() or _is_esc_pressed():
                            break
                        time.sleep(0.1)
                    if hold and (not hold.wait(cancel_event, pause_event) or revision != hold.revision):
                        _effect_verify.note_skipped(tc.function.name, _safe_tool_args(tc.function.arguments), "stale")
                        return tc.id, _voice_draft.STALE
                    if _is_cancelled():
                        _effect_verify.note_skipped(tc.function.name, _safe_tool_args(tc.function.arguments), "cancel")
                        return tc.id, "KULLANICI İPTALİ: İşlem durduruldu."
                    if esc_triggered.is_set() or _is_esc_pressed():
                        esc_triggered.set()
                        _effect_verify.note_skipped(tc.function.name, _safe_tool_args(tc.function.arguments), "esc")
                        return tc.id, "ACİL DURDURMA (ESC): Kullanıcı durdurdu."
                    t_name = tc.function.name
                    t_started = time.monotonic()
                    res = ""  # loglamanın finally'de güvenli olması için
                    _tid = getattr(self, "_agent_task_id", "")
                    _args_preview = (tc.function.arguments or "")[:140]
                    try:
                        from core import agent_events
                        agent_events.emit("tool_started", task_id=_tid, name=t_name, args=_args_preview)
                    except Exception:
                        _swallowed()
                    try:
                        args = json.loads(tc.function.arguments or "{}")
                        if not isinstance(args, dict):
                            args = {}
                        print(f"\nLUCY ARAÇ > {t_name}")
                        _set_status(activity_label.label(t_name))   # insan dili; araç adı söze sızmaz (CT1 B1)
                        if on_tool_start is not None:
                            try:
                                on_tool_start(t_name)
                            except Exception:
                                _swallowed()
                        used_tool_names.append(t_name)
                        if not proof.admit(t_name, args):
                            res = "YAPILMADI — önceki canlı kontrolü otomatik tekrarlama."
                            return tc.id, res
                        with _eyes.collecting() as _pics, \
                                _voice_draft.proposal(hold, revision, cancel_event, pause_event), \
                                _effect_verify.per_call() as _ev:
                            request_text = _addenda.review_goal(message, goal_revisions) if t_name == "live_control" else message
                            res = fused_call(fuse, t_name, args, lambda: _htv.run(
                                t_name, args, fuse, question=request_text, on_approval=on_approval))
                        proof.observe(t_name, args, _ev, res)
                        if _pics:
                            tool_images[tc.id] = list(_pics)
                    except Exception as error:
                        res = f"Araç çağrısı işlenemedi: {error}"
                    finally:
                        self._record_tool_finish(t_name, t_started, res, _tid)
                    return tc.id, res

                batch = list(assistant_message.tool_calls)
                arguments = [_safe_tool_args(tc.function.arguments) for tc in batch]
                tool_call_count += len(batch)
                _telemetry.count("admitted", len(batch))
                _telemetry.emit("batch_admitted", batch_size=len(batch), admitted=len(batch))
                if _chain.legacy_parallel(batch, arguments, self, _brain_exec._redline_on):
                    results = _chain.legacy_results(batch, arguments, _run_one_tc, self)
                elif len(batch) == 1:
                    results = [_run_one_tc(batch[0])]
                else:
                    results = _chain.mixed_results(batch, arguments, _run_one_tc, self)
                tc_results = []
                for tc_id, result_text in results:
                    tc_results.append((tc_id, result_text))
                    messages.append(_eyes.tool_message(tc_id, result_text, tool_images.pop(tc_id, None)))
                _htv.trim(messages)   # older pictures of this turn become a one-line note (cost; the newest stay)
                _round = [(tc.function.name, args, str(res or ""))
                          for tc, args, (_i, res) in zip(batch, arguments, tc_results)]
                turn_calls.extend(_round)
                _round_statuses = [_tool_result.classify(text, name).status for name, _args, text in _round]
                tool_statuses.extend(_round_statuses)
                _acted_ok = (_all_ok(_round_statuses) and not proof.missing.is_set()
                             and (_acted_ok or action_verified(_round, statuses=_round_statuses)))
                if skip_critic:
                    _turn_trail.note_inner(_round)
                if hold and hold.revision != revision and not _is_cancelled():
                    # Let the main loop consume the correction and update the critic's goal too.
                    proof.uncertain.clear()
                    _acted_ok = False
                    continue
                if proof.uncertain.is_set() and not _is_cancelled():
                    _acted_ok = False
                    answer = proof.uncertainty_message()
                    _gate = "skip"
                    held_voice = on_sentence is not None
                    break
                _step = ladder.after_round(_round)
                if _step.failed and not _is_cancelled() and not esc_triggered.is_set():
                    tools_closed = _advisor.apply(_step, ladder.level, messages, message, turn_calls,
                                                  [(t.get("function") or {}).get("name") for t in tool_defs or ()],
                                                  on_status=_set_status) or tools_closed

                if _is_cancelled():
                    answer = CANCEL_LINE
                    break
                if esc_triggered.is_set():
                    answer = _say_fact(_ESC_FACT)
                    break
        finally:
            esc_stop_event.set()
            _htv.close()   # the shared pointer goes back if Eray did not touch it meanwhile
            _visual_mod = sys.modules.get("core.arac.visual")
            if _visual_mod is not None and hasattr(_visual_mod, "close_paused_session"):
                _visual_mod.close_paused_session()

        # FAZ 3: Yalnız YAN ETKİLİ araç kullanan turlarda Critic + sınırlı Recovery.
        # Okuma/görme turları (see_screen, watch_context, read_file, web_search) critic'siz
        # geçer: 2-3 sn gecikme ve "araç çağrılmadı" yanlış redleri buradan geliyordu.
        if _gate is None:   # not asked at the loop exit (no sink to voice into, or the loop ended on cancel / ESC)
            _gate = _critic_gate(self, tool_call_count, used_tool_names, _is_cancelled(), skip_critic, fast_lane,
                                 needs_tools, anlam_box, turn_calls, claim_guard.corrections)
        # CT1 B8: her yan etkili araç kendi sonucunu doğruladı + gözlemci anomali görmedi → denetçi israftır, atlanır.
        _verified = None   # T14-lite: did this turn verifiably succeed? (critic accepted / CT1 B8 / all results ok)
        if _gate == "verified":
            _verified = True
        elif _gate == "run":
            # Critic'e ROUTER'ın özeti değil, kullanıcının GERÇEK mesajı verilir. Aksi halde
            # özet/bağlamdaki araç adları "zorunlu araç" sanılıp yanlış red üretiliyordu.
            _critic_goal = message or str((route_info or {}).get("query") or "").strip()
            _critic_goal = _addenda.review_goal(_critic_goal, goal_revisions)
            _crit = {}
            try:
                with _voice_draft.proposal(hold, revision, cancel_event, pause_event):
                    answer = self._verify_and_recover(_critic_goal, answer, scope="standard", cancel_event=cancel_event,
                                                      voice_mode=voice_mode, on_approval=on_approval, outcome=_crit,
                                                      calls=turn_calls, facts=_control_facts(anlam_box))
            except Exception:
                if not held_voice:
                    raise
                _swallowed()   # the critic broke: her own answer (unverified) is voiced, never silence
                _crit = {"accepted": False}   # ...but an unjudged turn teaches no skill
            _verified = _crit.get("accepted")
        if held_voice:   # the verdict is in: the accepted (or recomposed) answer is voiced ONCE; a stop during the critic voices nothing
            spoken = _emit_sentences(answer, on_sentence, cancel_event)
        # T14-lite: a skill is learned only from a turn whose goal was achieved and read back.
        if (not skip_critic and len(used_tool_names) >= 2 and not _is_cancelled()
                and not esc_triggered.is_set() and not goal_revisions and not _ct_turn):
            try:
                accepted = _all_ok(tool_statuses) and _verified is True and claim_guard.corrections == 0
                outcome = proof.learning_result(turn_calls, accepted)
                if outcome is not None:
                    save_skill([n for n, _, _ in turn_calls], outcome, vector=request_vector(message))
            except Exception:
                _swallowed()

        # D-3: yalnız etiket ("[ifade: sakin]") = boş söz. Tur 9 R9-4: denetim/düzeltmede "dur" da iptaldir (kaydedilmez);
        # R10-1: ama Eray'ın DUYDUĞU (denetimden önce söylenen) cevap, notsuz, yine kaydedilir; tur iptal döner.
        heard, stopped = heard_reply(spoken, cancel_event)
        answer, raw_answer = split_will_tags(heard or answer)   # Adım 3: irade etiketleri yalnız note_reply'a
        if answer == CANCEL_LINE or (stopped and not heard) or _lane.tags_only(raw_answer) \
                or not answer.strip():   # no words at all (silence is allowed): nothing is saved or remembered
            if not skip_critic and not stopped and raw_answer.strip() and raw_answer != CANCEL_LINE:
                remember_reply("", raw=raw_answer, acted=_acted_ok, test=_ct_turn, answers_him=_hold_ok)   # yalnız etiket: tavır/ret ulaşır
            _emit_task_done(self, answer, tools=tool_call_count)
            return CANCEL_LINE if answer == CANCEL_LINE or stopped else ""
        if not skip_critic:   # R11-3: düzeltme (iç) turu geçmişe/belleğe yazmaz; düzeltilen cevabı dış tur BİR KEZ yazar
            _after_lucy_reply(answer, test=_ct_turn)
            _lane.mark_answer_composed(answer)   # the final answer exists (history row follows) but is not spoken yet: the live voice reads this
            _turn_trail.record(save_message("assistant", f"{_claudetest.TAG} {answer}" if _ct_turn else answer), turn_calls)
            remember_reply(answer, raw=raw_answer, acted=_acted_ok, test=_ct_turn, answers_him=_hold_ok)
        _emit_task_done(self, answer, tools=tool_call_count)
        return CANCEL_LINE if heard else answer

    def close(self):
        self._closed = True   # a background MCP connect still in flight closes its own process (_connect_mcp)
        if getattr(self, 'scheduler', None) is not None:
            self.scheduler.close()
        if getattr(self, "_learn_queue", None) is not None:
            # The queue object stays (never None): a turn finishing during shutdown or the worker's next get() must not
            # hit None (old `_learn_queue = None` race). The sentinel stops the worker; later puts are just dropped.
            try:
                self._learn_queue.put(None)
                if getattr(self, "_learn_worker", None) is not None:
                    self._learn_worker.join(timeout=4)
            except Exception:
                _swallowed()

        if getattr(self, "computer", None) is not None:
            try:
                self.computer.close()
            except Exception:
                _swallowed()
