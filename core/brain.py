import atexit
from core.jarvis_log import swallowed as _swallowed
import ctypes
import datetime as _datetime
import json
import os
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import queue
import re
import sys
import tempfile
import threading
import time

from config.settings import (
    DEEPSEEK_API_KEY,
    DEEPSEEK_BASE_URL,
    DEEPSEEK_MODEL,
    DEEPSEEK_FAST_MODEL,
)
from core.llm_gateway import make_client
from soul import mood as _mood
from soul import persona as _persona
from core.router import IntentType, route_request
from core.scheduler import JarvisScheduler
from core.tasks import BackgroundTaskManager
from memory.skills import format_skills_context, save_skill
from core.self_awareness import (
    format_self_awareness_context,
    get_runtime_summary,
)
from memory.database import initialize, save_message, get_history, get_latest_message_id
from memory.learner import learn_from_message
from memory.retrieval import format_memory_context
from core.brain_prompt import (  # noqa: F401 — yeniden dışa verilir
    _fit_budget, _lat_mark, _note_prompt_version, _safe_tool_args, prompt_version,
)
from memory.sessions import format_session_context, summarize_pending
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
    clipboard_get,
    clipboard_set,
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
from core.brain_exec import ToolExecutorMixin  # noqa: E402
from core import tool_result as _tool_result  # noqa: E402 — G-SEC (d): araç sonucu tek sınıflandırıcı
from core.brain_util import (  # noqa: E402,F401
    _DT_CLOCK_RE,
    _DT_FULL_RE,
    _parse_local_dt,
    _fmt_when,
    _norm_tr,
    _is_esc_pressed,
    _REPEAT_GUARD_TOOLS,
    _REPEAT_GUARD_LIMIT,
)
from core.brain_prompts import BASE_SYSTEM_PROMPT, TOOL_SYSTEM_ADDON  # noqa: E402,F401
from core.brain_tools import (  # noqa: E402,F401
    BUILTIN_TOOL_DEFINITIONS,
    SEE_SCREEN_DEF,
    EXTRA_AUTONOMOUS_DEFS,
)
from core.brain_policy import (  # noqa: E402,F401
    MAX_AGENT_ROUNDS,
    MAX_TOOL_CALLS,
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
_REPEAT_RE = re.compile(
    r"\b(ne dedin|duyamad[ıi]m|duyamadim|tekrar eder misin|tekrar s[öo]yler misin|anlamad[ıi]m tekrar)\b",
    re.I,
)
_DSML_LEAK_RE = re.compile(r"(?:<\s*[｜|/]*\s*DSML.*|<\s*tool_call\b.*)", flags=re.DOTALL | re.IGNORECASE)
_PARTIAL_DSML_TAIL_RE = re.compile(r"<\s*(?:[｜|/]*(?:D(?:S(?:ML?)?)?)?|t(?:o(?:o(?:l(?:_(?:c(?:a(?:l(?:l)?)?)?)?)?)?)?)?)?$", flags=re.IGNORECASE)


_TR_DAYS = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
_TR_MONTHS = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
              "Eylül", "Ekim", "Kasım", "Aralık")


def _now_context():
    """Modelin saati/tarihi uydurmaması için her turda verilen gerçek yerel zaman."""
    n = _datetime.datetime.now()
    return (
        f"[ŞU AN]: {n.day} {_TR_MONTHS[n.month - 1]} {n.year} {_TR_DAYS[n.weekday()]}, {n:%H:%M} (yerel saat). "
        "Hatırlatma ve zamanlamalarda bunu esas al; saat veya tarih uydurma."
    )


# ---- Otonom animasyon/duygu direktifleri + gerçek durum enjeksiyonu ----
DIRECTIVE_INSTRUCTION = (
    "[ANİMASYON & İFADE ETİKETLERİ]: Gerçekten bir şey hissettiğin anda cümlenin BAŞINA tek bir etiket "
    "grubu ekleyebilirsin: [anim: <jest>, ifade: <duygu>]. Çoğu cümlede etiket KULLANMA; ifade etiketi "
    "tek başına da yeterlidir. Jestler (hafif, üst vücut): utan, başını_salla, el_salla, bakışını_kaçır, "
    "iç_çek, sinirlen, selam, kutla. Abartılı hareketler (eğil/yere kapan, takla, dans, zıpla, dön) ve "
    "yer/duruş değiştirenler (otur, yat, yürü, koş) yalnız Eray istediğinde ya da gerçekten yerindeyse; "
    "zaten hissine göre süzülürler. Duygular: mutlu, üzgün, kızgın, şaşkın, sakin, utangaç, "
    "kendinden_emin, nötr. Etiketler seslendirilmez. "
    "Sesli modda ayrıca ses tonu etiketi kullanabilirsin: [whisper], [laugh], [sigh], [gasp], "
    "[excited], [sad], [angry], [surprised], [pause]. Bunlar da seslendirilmez, sesin tonunu "
    "değiştirir; cümle başına en fazla bir ton etiketi ekle."
)


def _wrap_directives(on_sentence, user_text=""):
    """on_sentence'i sarar: [anim:..]/[ifade:..] etiketlerini ayıkla, duygu + jest gönder.

    `[anim]` yalnız öneridir; oynatılacak jesti core.mind.gesture o anki duyguya göre seçer."""
    def _speaker(sentence):
        clean, action, emotion = sentence, None, None
        try:
            from core.lucy_presence import parse_directives
            clean, action, emotion = parse_directives(sentence)
        except Exception:
            _swallowed()
        try:
            import jarvis_bridge
            if emotion:
                jarvis_bridge.set_emotion(str(emotion), hold_ms=6000)
            if action:
                from core.mind import gesture
                chosen, why = gesture.choose(str(action), emotion, clean, user_text)
                try:
                    from core.system_log import system_log
                    system_log("info", "gesture", f"öneri={action} duygu={emotion} -> {chosen} ({why})",
                               echo_console=False)
                except Exception:
                    _swallowed()
                if chosen:
                    # Eray istediyse kullanıcı yetkisi; yoksa yalnız jest (speech) — PostureMachine
                    # ilkesi: konuşma/jest alt vücudu değiştiremez (eskiden "rule" ile zeminde değiştirebiliyordu).
                    src = "user" if why == gesture.WHY_REQUESTED else "speech"
                    jarvis_bridge.send_action(chosen, {}, source=src)
        except Exception:
            _swallowed()
        if clean:
            try:
                on_sentence(clean)
            except Exception:
                _swallowed()
    return _speaker


def _clean_dsml_leak(text):
    if not text:
        return ""
    return _DSML_LEAK_RE.sub("", text).strip()


_SENTENCE_END_RE = re.compile(r"[.!?…](?=\s|$)")


def _trim_to_sentence(text):
    """Token sınırında kesilmiş metni son tamamlanmış cümlede bitirir (yarım cümle seslendirilmesin)."""
    t = (text or "").strip()
    ends = list(_SENTENCE_END_RE.finditer(t))
    if ends and ends[-1].end() >= max(20, int(len(t) * 0.4)):
        return t[:ends[-1].end()].strip()
    return t


HISTORY_MSG_CAP = 2000  # eski geçmiş mesajı başına karakter (son mesaj kesilmez)


# İptal (barge-in/"dur") sonucu. Sohbet geçmişine YAZILMAZ: 15 kez kayda girip modele kalıp
# oluyordu ve uyandırma sözcüğüne bile "işlemi durdurdum" deniyordu (röntgen 2026-11-18).
CANCEL_LINE = "Tamam, işlemi durdurdum."


# Ön-getirilmiş bellek bağlamı için en fazla bekleme (sn); aşılırsa bağlamsız devam.
MEMORY_PREFETCH_WAIT = 4.0


def _prev_user_text(recent_history, message):
    """Son kullanıcı mesajı (şimdiki hariç) — kısa devam sorularında bellek sorgusuna eklenir."""
    return next((str(m.get("content") or "") for m in reversed(recent_history or [])
                 if m.get("role") == "user" and str(m.get("content") or "").strip() != str(message).strip()), "")


def _after_lucy_reply(answer):
    """Lucy cevabı sonrası ruh hali: küslük sayacı bir tur azalır, yorgunluk birikir; avatar senkronu."""
    try:
        _mood.on_lucy_reply(answer)
        from core import emotion_sync
        emotion_sync.push()
    except Exception:
        _swallowed()


def _sanitize_history(history):
    cleaned = []
    n = len(history)
    for i, item in enumerate(history):
        content = str(item.get("content") or "")
        if "DSML" in content or "<tool_call" in content:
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
        if i < n - 1 and len(content) > HISTORY_MSG_CAP:
            content = content[:HISTORY_MSG_CAP] + " …(kısaltıldı)"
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
        if not tid:
            return
        s = observer.summary(tid)
        agent_events.emit(
            "task_finished", task_id=tid,
            tools=int(tools or s.get("tools") or 0),
            anomalies=len(s.get("anomalies") or []),
            answer_len=len(str(answer or "")),
        )
    except Exception:
        _swallowed()


def _emit_sentences(text, on_sentence, cancel_event=None):
    if not text or on_sentence is None:
        return
    for part in _SENTENCE_SPLIT_RE.split(text.strip()):
        if cancel_event and cancel_event.is_set():
            break
        clean = _clean_dsml_leak(part)
        if clean:
            on_sentence(clean)


# Critic yalnız YAN ETKİLİ (eylem) araçlarda çalışır. Okuma/görme turlarında
# (see_screen, watch_context, read_file, web_search...) critic hem 2-3 sn gecikme
# hem de "araç çağrılmadı" gibi yanlış redler üretiyordu (ölçülen red oranı %39).
_CRITIC_TOOL_HINTS = ("write", "edit", "delete", "remove", "send", "payment", "install", "powershell")
_CRITIC_TOOLS = {
    "schedule_job", "cancel_scheduled_job", "start_background_task", "run_multistep_plan",
    "browser_click", "browser_type", "clipboard_set", "press", "type", "click", "drag", "tap",
}


def _is_action_tool(name: str) -> bool:
    """Araç yan etki yaratıyor mu? (critic yalnız bunlarda çalışsın)"""
    n = str(name or "").strip().lower()
    if not n:
        return False
    return n in _CRITIC_TOOLS or any(h in n for h in _CRITIC_TOOL_HINTS)


# Aynı koordinata / aynı medya komutuna 3. kez üst üste gitmeyi engelle.


def _voice_short(text: str, limit: int = 260) -> str:
    """Sesli okuma için kural tabanlı kısaltma: ilk 2 cümle / ~limit karakter.

    Uzun araç raporlarını ek bir LLM çağrısıyla özetlemek 1-2 sn gecikme ve anlam
    kaybı üretiyordu; kuralla kısaltmak hem hızlı hem sadık.
    """
    t = " ".join(str(text or "").split())
    if not t:
        return ""
    out = ""
    for part in _SENTENCE_SPLIT_RE.split(t):
        part = part.strip()
        if not part:
            continue
        if out and len(out) + len(part) + 1 > limit:
            break
        out = f"{out} {part}".strip()
        if len(out) >= int(limit * 0.6):
            break
    if not out:
        out = t[:limit].rsplit(" ", 1)[0]
    return _trim_to_sentence(out) if out and not out.endswith((".", "!", "?")) else out





class Jarvis(ToolExecutorMixin):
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
        if not DEEPSEEK_API_KEY:
            raise RuntimeError("DeepSeek API anahtarı bulunamadı. .env dosyasını kontrol et.")

        # Anahtar havuzu + sağlayıcı fallback: DeepSeek anahtarları sırayla, hata olursa diğer sağlayıcı.
        self.client = make_client("chat")
        self._learn_client = make_client("learn")
        self._status_client = make_client("summarize")

        initialize()
        self._session_min_id = get_latest_message_id()
        # Önceki oturumun konuşmasını arka planda özetle (açılışı bekletmez); sonuç sonraki ask()'larda bağlama girer.
        threading.Thread(target=self._summarize_previous_sessions, daemon=True).start()

        self.tasks = BackgroundTaskManager(self.run_background_task)
        self.scheduler = JarvisScheduler(self.tasks.submit)
        self._learn_queue = queue.Queue()
        self._learn_worker = threading.Thread(target=self._learning_loop, daemon=True)
        self._learn_worker.start()

        self._browser_lock = threading.Lock()
        self._mcp_lock = threading.Lock()
        self._recent_tool_sigs = deque(maxlen=12)
        self._tool_guard_lock = threading.Lock()
        # İç ses: tek uçuş + son cümleler (tekrar filtresi).
        self._voice_lock = threading.Lock()
        self._voice_recent = deque(maxlen=16)
        self.computer = _build_mcp_manager()
        self.available_tools = []
        self.mcp_tool_names = set()
        self.tool_definitions = list(BUILTIN_TOOL_DEFINITIONS)

        try:
            self.available_tools = self.computer.connect()
            self.mcp_tool_names = {t.get("name") for t in self.available_tools if t.get("name")}
            mcp_defs = self._prepare_tools(self.available_tools)
            self.tool_definitions = list(BUILTIN_TOOL_DEFINITIONS) + [SEE_SCREEN_DEF] + EXTRA_AUTONOMOUS_DEFS + mcp_defs
            print(f"JARVIS araçları hazır: {len(self.tool_definitions)} araç (MCP + Tarayıcı + Yerel + Web).")
        except Exception as error:
            print(f"MCP bağlantısı kurulamadı: {error}")
            print(f"JARVIS tarayıcı + yerel + web araçlarıyla çalışacak ({len(self.tool_definitions)} araç).")

        atexit.register(self.close)

    def _learning_loop(self):
        while True:
            item = self._learn_queue.get()
            if item is None:
                self._learn_queue.task_done()
                break
            message, recent_history = item
            try:
                learn_from_message(
                    message,
                    source_type="conversation",
                    recent_history=recent_history,
                    client=self._learn_client,
                )
            except Exception:
                _swallowed()
            finally:
                self._learn_queue.task_done()

    def _summarize_previous_sessions(self):
        try:
            summarize_pending(self._status_client, DEEPSEEK_FAST_MODEL, self._session_min_id)
        except Exception as error:
            print(f"JARVIS OTURUM ÖZETİ UYARISI > {error}")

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
            if not name or name in ("indicator", "see", "screenshot"):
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
        return definitions


    def _stream_completion(self, messages, on_sentence, cancel_event=None):
        stream = self.client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=messages,
            temperature=0.65,
            max_tokens=3072,
            stream=True,
        )
        full_chunks = []
        buf = ""

        for chunk in stream:
            if cancel_event and cancel_event.is_set():
                break
            delta = (chunk.choices[0].delta.content or "") if chunk.choices else ""
            if not delta:
                continue
            if not full_chunks:
                _lat_mark("llm_first_token")
            full_chunks.append(delta)
            buf += delta

            if _DSML_LEAK_RE.search(buf):
                clean_before = _clean_dsml_leak(buf)
                if clean_before:
                    for sent in _SENTENCE_SPLIT_RE.split(clean_before):
                        s = sent.strip()
                        if s:
                            on_sentence(s)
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
        """
        Metni sesli söylenecek 1-2 kısa cümleye çevirir.

        instruction: Modele verilen TALİMAT (ör. "arka plan görevi bitti, haber ver"). Talimat ayrı bir
        sistem mesajıdır; konuşulacak içerik (text) ise veri olarak verilir, böylece talimat cümlesi
        sese karışmaz. fallback: LLM başarısız olursa söylenecek hazır cümle.
        """
        raw = (text or "").strip()
        if not raw and not instruction:
            return ""
        # [SESSIZ] sözleşmesi: proaktif hat "konuşmaya değmez" dediyse ses çıkarma.
        if re.search(r"\[\s*sess[İIiıi]z\s*\]", raw, re.IGNORECASE):
            return ""
        if not instruction and len(raw) <= 240 and "```" not in raw and "\n-" not in raw and "\n*" not in raw:
            return raw
        # Sesli okuma hızlı yolu: araç raporlarını LLM'e özetletmek yerine ilk 2 cümleye indir.
        if not instruction:
            return _voice_short(raw)

        base_rules = (
            "Markdown, yıldız, kod, dosya yolu veya uzun sayı listesi okuma. "
            "En fazla 2 kısa, akıcı, samimi Türkçe cümle yaz; cümleleri mutlaka tamamla."
        )
        if instruction:
            system = (
                "Sen " + _persona.name() + " olarak konuşan asistansın. Sıcak ve doğal bir tonda konuşursun. "
                f"{instruction.strip()} "
                "Sana verilen talimatı veya görev tanımını kelimesi kelimesine OKUMA ve tekrar etme; "
                "yalnızca Eray'a söylenecek cümleleri yaz. " + base_rules
            )
            user_content = f"[VERİ]\n{raw[:2500] or '(içerik yok)'}"
        else:
            system = (
                "Sen " + _persona.name() + " olarak konuşan asistansın. Aşağıdaki metni "
                + _persona.user_name() + " duyacak şekilde SESLİ söylemek için "
                "akıcı, samimi Türkçe konuşma diline harmanla. " + base_rules + " "
                "Ana sonucu söyle ve gerekirse 'detayları ekrana bıraktım' de."
            )
            user_content = raw[:2500]

        safe_fallback = fallback if fallback is not None else _trim_to_sentence(raw[:220])
        try:
            resp = self._status_client.chat.completions.create(
                model=DEEPSEEK_FAST_MODEL,
                temperature=0.5,
                max_tokens=240,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_content},
                ],
            )
            choice = resp.choices[0]
            out = _clean_dsml_leak(choice.message.content or "")
            if out and getattr(choice, "finish_reason", None) == "length":
                out = _trim_to_sentence(out)
            return out or safe_fallback
        except Exception:
            return safe_fallback

    def quick_status_reply(self, user_question, current_status):
        try:
            resp = self._status_client.chat.completions.create(
                model=DEEPSEEK_FAST_MODEL,
                temperature=0.7,
                max_tokens=200,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Sen " + _persona.name() + " olarak konuşan asistansın ("
                            + _persona.user_name() + " arada " + _persona.name() + " de der). Sıcak ve doğal bir tonda konuş. "
                            f"Şu an arka planda şu görevi yapıyorsun: {current_status}. "
                            "Eray araya girip soru sordu; görevi bozmadan 1-2 kısa, TAMAMLANMIŞ cümleyle yanıtla. "
                            "ÖNEMLİ: Bu yanıtta hiçbir araç çalıştıramazsın, yalnızca durum bilgisi verebilirsin. "
                            "Yapmadığın hiçbir şeyi (kapattım, açtım, durdurdum, iptal ettim vb.) yapmış gibi söyleme; "
                            "durumdan emin değilsen 'şu an şunu yapıyorum' de."
                        ),
                    },
                    {"role": "user", "content": user_question},
                ],
            )
            choice = resp.choices[0]
            out = (choice.message.content or "").strip()
            if out and getattr(choice, "finish_reason", None) == "length":
                out = _trim_to_sentence(out)
            return out
        except Exception:
            return f"Şu an şu adımı yapıyorum: {current_status}."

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
                    extra: str = "", avoid: str = "") -> str:
        """Fiziksel temas / spontan an için LLM'den tek kısa iç ses cümlesi üret.

        Statik replik YOK. LLM yoksa/başarısızsa boş döner; çağıran susar.
        """
        if not self._voice_lock.acquire(blocking=False):
            return ""
        try:
            system, user = self._voice_context(kind, region, intensity,
                                               " ".join(x for x in (extra, avoid) if x).strip())
            from core.llm_gateway import create
            resp = create(
                "live",
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": user}],
                temperature=0.95,
                max_tokens=90,
                timeout=6,
            )
            raw = (resp.choices[0].message.content or "").strip()
        except Exception:
            return ""
        finally:
            try:
                self._voice_lock.release()
            except Exception:
                _swallowed()
        if re.search(r"\[\s*sess[İIiıi]z\s*\]", raw, re.IGNORECASE):
            return ""
        if "</think>" in raw:
            raw = raw.split("</think>")[-1].strip()
        raw = re.sub(r"\[[^\[\]\n]{1,80}\]", " ", raw)
        line = " ".join(str(raw).strip().strip('"“”').split())[:180]
        if not line:
            return ""
        # Tekrar kararı + hafızaya yazma tek yerde: core.mind (VoiceGate/RepeatGuard).
        self._voice_recent.append(line)
        return line

    def _build_context(self, message, *, needs_tools, manage_only, memory_context,
                       voice_mode, interrupted_context, routed_query):
        """Tur istemini kur: (statik parçalar, dinamik bağlam). Statik ön ek cache'lenebilir."""
        runtime_summary = ""
        self_context = ""
        try:
            if needs_tools:
                runtime_summary = get_runtime_summary(self.available_tools)
            self_context = format_self_awareness_context(message, self.available_tools)
        except Exception as error:
            print(f"JARVIS ÖZ FARKINDALIK UYARISI > {error}")

        jobs_context = ""
        try:
            pending_jobs = self.scheduler.list_jobs(limit=6)
            if pending_jobs:
                jl = ["[ZAMANLANMIŞ İŞLER]"]
                for j in pending_jobs:
                    rep_note = f", her {int(j['interval_sec'] // 60)} dk tekrar" if j.get("interval_sec") else ""
                    jl.append(f"- ID {j['id']} [{j['kind']}] {j['title']} @ {_fmt_when(j['run_at'])}{rep_note}")
                jobs_context = "\n".join(jl)
        except Exception:
            _swallowed()

        tasks_context = ""
        if hasattr(self, "tasks"):
            tlist = self.tasks.list_tasks()
            if tlist:
                tlines = ["[CANLI ARKA PLAN GÖREVLERİ]"]
                for t in tlist[-6:]:
                    res_preview = (t.result or t.error or t.progress or "").replace("\n", " ")[:180]
                    tlines.append(f"- {t.id} [{t.status}] {t.title} :: {res_preview}")
                tasks_context = "\n".join(tlines)

        # Statik prefix (cache'lenebilir) + dinamik bağlam ayrımı:
        # DeepSeek prefix cache yalnız değişmeyen ön eki tekrar kullanır.
        parts = [(_persona.identity() or BASE_SYSTEM_PROMPT.strip())]
        dyn = []
        # Ruh hali + fiziksel durum + son 10 cümle tek bilinç bloğundan gelir.
        # (Eski ayrı mood/self_state parçaları burada tekrar edilmez.)
        # İzleme bağlamı: duyulan/görülen sahne zaten `watch_context` ile geliyor. Her turda
        # `see_screen` çağrısı 3-5 sn ekliyordu; yalnız gerçekten yeni görsel ayrıntı gerekirse çağrılsın.
        try:
            from tools import video as _video_ctx
            if _video_ctx.is_listening():
                dyn.append(
                    "[İZLEME BAĞLAMI] Şu an videoyu birlikte izliyorsun; duyulan konuşma ve sahne "
                    "sana zaten bağlam olarak geliyor. Soruya doğrudan cevap ver; `see_screen` "
                    "yalnızca gerçekten yeni bir görsel ayrıntı gerekiyorsa çağır."
                )
        except Exception:
            _swallowed()
        if manage_only:
            parts.append(MANAGE_MODE_ADDON)
        elif needs_tools:
            parts.append(TOOL_SYSTEM_ADDON.strip())
        else:
            parts.append("Doğrudan doğal Türkçe yanıt ver.")
        if runtime_summary:
            dyn.append(runtime_summary)
        if needs_tools and not manage_only:
            # Alışkanlıklar (varsayılan tarayıcı vb.) → modelin doğru aracı seçmesi için.
            try:
                from core import preferences as _prefs
                _pref_line = _prefs.summary_line()
                if _pref_line:
                    dyn.append(f"[ALIŞKANLIKLAR] {_pref_line}")
            except Exception:
                _swallowed()
        if memory_context:
            dyn.append(memory_context)
        try:
            session_ctx = format_session_context()
            if session_ctx:
                dyn.append(session_ctx)
        except Exception:
            _swallowed()
        if self_context:
            dyn.append(self_context)
        if needs_tools and not manage_only:
            try:
                sk_ctx = format_skills_context(message)
                if sk_ctx:
                    dyn.append(sk_ctx)
            except Exception:
                _swallowed()
        # Gerçek yetenek envanteri: "kaç aracın var / ne yapabiliyorsun" sorularında uydurma cevabı engeller.
        try:
            from core.self_awareness import load_manifest
            _man = load_manifest()
            _caps = _man.get("capabilities") or {}
            _mcp = len([n for n in self.mcp_tool_names if n])
            dyn.append(
                f"[YETENEK ENVANTERİ - GERÇEK]: Sürüm v{_man.get('version', '?')} | Toplam {len(self.tool_definitions)} araç "
                f"(MCP {_mcp}, yerleşik {max(0, len(self.tool_definitions) - _mcp)}) | "
                f"Doğrulanmış yetenek {len(_caps.get('tested') or [])} | Telefon arayüzü, birlikte video izleme ve log sistemi aktif. "
                "Yetenekler hakkında sorulduğunda yalnızca bu bilgiye dayan; sayı ve özellik uydurma."
            )
        except Exception:
            _swallowed()
        if tasks_context:
            dyn.append(tasks_context)
        if jobs_context:
            dyn.append(jobs_context)
        try:
            from tools import video as _video
            if _video.is_listening():
                _heard = _video._recent_transcript(120)
                if _heard:
                    dyn.append(
                        "[BİRLİKTE İZLENEN VİDEONUN SESİ - az önce duyduklarından]\n" + "\n".join(_heard[-6:]) +
                        "\nEray'la birlikte video izliyorsun; bu satırlar videodan duyduğun konuşmadır. "
                        "Sorularını buna dayanarak yanıtla, duymadığın şeyi uydurma."
                    )
        except Exception:
            _swallowed()
        if voice_mode:
            parts.append(
                _persona.modes().get("voice")
                or "[SESLİ MOD]: Şu an sesli konuşuyorsun. En fazla 1–3 kısa ve doğal cümle kur; uzun listeler ve kod blokları yazma."
            )
        if interrupted_context and interrupted_context.get("remaining"):
            dyn.append(
                f"[SÖZ KESME BAĞLAMI]: Az önce konuşurken Eray tam '{interrupted_context.get('cut_word', '')}' kelimesinde sözünü kesti. "
                f"Söylemeye devam edeceğin kalan kısım şuydu: \"{interrupted_context['remaining']}\". "
                "Eray 'ne diyordun / kaldığın yerden devam et' derse doğrudan kaldığın kelimeden devam et. "
                "Eğer yeni bir iş isteyip sonra devam etmeni istediyse önce işi yap/başlat, ardından kalan kısmı söyle."
            )
        if needs_tools and not manage_only and routed_query and routed_query != message.strip():
            dyn.append(f"[NİYET İPUCU]: Temiz görev/arama odağı -> {routed_query}")
        dyn.append(_now_context())
        try:
            from core import consciousness

            _snap = consciousness.prompt_block()
            if _snap:
                dyn.append(_snap)
        except Exception:
            _swallowed()
        try:
            from core.memory_gist import snippet as _gist
            _g = _gist()
            if _g:
                dyn.append(_g)
        except Exception:
            _swallowed()
        try:
            from core import mind
            _avoid = mind.guard().avoid_hint()
            if _avoid:
                dyn.append(f"[TEKRAR ETME]: {_avoid}. Aynı hitabı/kalıbı art arda kullanma.")
        except Exception:
            _swallowed()
        dyn.append(DIRECTIVE_INSTRUCTION)
        try:
            from core import config as _cfg
            before = sum(len(s) for s in dyn)
            dyn, _cut = _fit_budget(dyn, _cfg.get("prompt.dynamic_budget_chars"),
                                    _cfg.get("prompt.section_cap_chars"), protect=(DIRECTIVE_INSTRUCTION,))
            if _cut:
                from core.system_log import system_log
                system_log("info", "prompt", f"dinamik bağlam {before} → {sum(len(s) for s in dyn)} karakter "
                                             f"({_cut} bölüm kısaltıldı)")
        except Exception:
            _swallowed()
        return parts, dyn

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
        ok = False
        try:
            out = self._ask_impl(message, *args, **kwargs)
            ok = True
            return out
        finally:
            try:
                latency.finish(expect_audio=bool(kwargs.get("voice_mode")), ok=ok)
            except Exception:
                _swallowed()

    def prefetch_memory(self, message):
        """Bellek geri çağırmayı ŞİMDİ başlat (router'la paralel); `ask` aynı mesaj için hazır alır."""
        from core.turn import prefetch

        def job():
            recent = _sanitize_history(get_history(limit=4, min_id=self._session_min_id))
            return format_memory_context(message, context=_prev_user_text(recent, message))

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
        self._turn_untrusted = False  # dış içerik bayrağı tur başına (bkz. brain_exec._needs_approval)

        if on_sentence is not None:
            on_sentence = _wrap_directives(on_sentence, user_text=str(message or ""))

        recent_history = _sanitize_history(get_history(limit=4, min_id=self._session_min_id))
        save_message("user", message)
        try:
            from core import bus
            bus.publish(bus.USER_ACTIVITY, text=str(message)[:200])
        except Exception:
            _swallowed()
        self._learn_queue.put((message, recent_history))

        # "Ne dedin / duyamadım / tekrar eder misin": önceki cevabı birebir döndür
        # (router/LLM turu açmadan ~0,1 sn).
        if not skip_critic and _REPEAT_RE.search(str(message)):
            try:
                _hist = get_history(limit=10, min_id=self._session_min_id)
                _prev = next(
                    (
                        str(m.get("content") or "").strip()
                        for m in reversed(_hist)
                        if m.get("role") == "assistant" and str(m.get("content") or "").strip()
                    ),
                    "",
                )
            except Exception:
                _prev = ""
            if _prev:
                save_message("assistant", _prev)
                _emit_task_done(self, _prev, tools=0)
                return _prev

        # TurnPipeline: şerit turda BİR KEZ belirlenir ve tur boyunca değişmez.
        _set_status("Düşünüyorum")
        from core.turn import plan_turn

        _prev_user = _prev_user_text(recent_history, message)

        def _memory_ctx(msg):
            from core.turn import prefetch
            got = prefetch.take("memory", msg, timeout=MEMORY_PREFETCH_WAIT, default="")
            if got is not prefetch.MISSING:
                return got  # sesli modda router'la paralel hazırlandı
            try:
                return format_memory_context(msg, context=_prev_user)
            except Exception as error:
                print(f"JARVIS GERİ ÇAĞIRMA UYARISI > {error}")
                return ""

        if fast_lane and route_info is None:
            from core import fast_lane as _fl
            route_info = _fl.chat_route()
        plan = plan_turn(
            message, recent_history,
            route_info=route_info,
            route_fn=route_request,
            memory_fn=_memory_ctx,
            wants_job_management=self._wants_job_management,
        )
        self._turn_plan = plan
        route_info = plan.route_info
        memory_context = plan.memory_context
        fast_lane = plan.is_chat
        manage_only = plan.manage_only
        needs_tools = plan.needs_tools
        intent = route_info["intent"]
        routed_query = route_info["query"]
        try:
            from core import metrics
            metrics.add_stage("turn_plan", plan.secs)
        except Exception:
            _swallowed()

        # Ruh hali + gönül alma her şeritte çalışır (LLM'siz, ucuz). Recovery'nin iç
        # çağrıları (skip_critic=True) tur sayacını/ruh halini şişirmesin diye atlanır.
        if not skip_critic:
            try:
                _mood_before = _mood.emotion_axes()
                _mood.tick_turn()
                _mood.on_user_message(str(message))
                try:
                    from soul import repair_loop
                    repair_loop.after_user_message(str(message), before=_mood_before)
                except Exception:
                    _swallowed()
                try:
                    from soul import jealousy_guard
                    jealousy_guard.mark_activity()
                except Exception:
                    _swallowed()
                from core import emotion_sync
                emotion_sync.push()
            except Exception:
                _swallowed()

        # Ajan denetimi (observer + tur kimliği) yalnız araç şeridinde.
        self._agent_task_id = ""
        if not fast_lane:
            try:
                from core import agent_events
                from core.agents import observer
                observer.attach()
                self._agent_task_id = agent_events.new_task_id("turn")
                agent_events.emit("task_started", task_id=self._agent_task_id,
                                  goal=str(message)[:200], voice=bool(voice_mode))
            except Exception:
                _swallowed()
                self._agent_task_id = ""

        mode_label = "GÖREV YÖNETİMİ" if manage_only else ("AÇIK" if needs_tools else "SOHBET")
        if fast_lane:
            print("\n[FAST-LANE] Niyet: SOHBET | Router/denetim kapalı")
        else:
            print(f"\n[ROUTER] Niyet: {intent.value.upper()} | Araçlar: {mode_label}")

        parts, dyn = self._build_context(
            message, needs_tools=needs_tools, manage_only=manage_only,
            memory_context=memory_context, voice_mode=voice_mode,
            interrupted_context=interrupted_context, routed_query=routed_query,
        )
        system_content = "\n\n".join(parts)
        dynamic_content = "\n\n".join(dyn)
        _note_prompt_version(system_content)
        history = _sanitize_history(get_history(limit=20, min_id=self._session_min_id))
        # Önbellek dostu sıra: [statik sistem] + [geçmiş] + [dinamik bağlam] + [son kullanıcı mesajı].
        # Dinamik blok (saat, bilinç, bellek) her tur değişir; geçmişin ÖNÜNDE dururken DeepSeek
        # prefix cache geçmişi hiç yakalayamıyordu.
        messages = [{"role": "system", "content": system_content}]
        tail = history[-1:] if history and history[-1].get("role") == "user" else []
        messages.extend(history[:len(history) - len(tail)])
        _dyn_idx = None
        if dynamic_content:
            messages.append({"role": "system", "content": dynamic_content})
            _dyn_idx = len(messages) - 1
        messages.extend(tail)

        if not needs_tools and on_sentence is not None:
            answer = self._stream_completion(messages, on_sentence, cancel_event)
            if answer:
                # Sohbet şeridi de küslük sayacını/konuşma yorgunluğunu işler (eskiden yalnız
                # araç şeridi çağırıyordu → sesli sohbette küslük hiç bitmiyordu).
                if not skip_critic:
                    _after_lucy_reply(answer)
                save_message("assistant", answer)
                try:
                    from core import mind
                    mind.remember(answer, "chat")
                except Exception:
                    _swallowed()
                _emit_task_done(self, answer, tools=0)
                return answer
            # Eğer model araç/XML çağırmak istediği için boş kaldıysa araçları açıp normal ajan döngüsüne geç
            needs_tools = True
            if TOOL_SYSTEM_ADDON.strip() not in parts:
                parts.insert(1, TOOL_SYSTEM_ADDON.strip())
                messages[0] = {"role": "system", "content": "\n\n".join(parts)}

        if manage_only:
            tool_defs = [d for d in self.tool_definitions if (d.get("function") or {}).get("name") in MANAGE_TOOL_NAMES]
        else:
            tool_defs = self.tool_definitions

        # --- Araç politikası: basit işlerde yalnız ilgili araçları gönder (gereksiz uzamayı kes) ---
        policy_plan = None
        if needs_tools and not manage_only and tool_defs:
            try:
                from core import tool_policy as _tpol
                policy_plan = _tpol.advice(message)
                if policy_plan:
                    filtered = _tpol.filter_definitions(tool_defs, policy_plan)
                    if not policy_plan.get("rule") or not policy_plan.get("tools"):
                        # Karmaşık/kural dışı görev: 50 şema yerine sorguya en yakın 4 + çekirdek.
                        ranked = _tpol.rank_definitions(tool_defs, message, k=4)
                        if ranked:
                            filtered = ranked
                    if filtered:
                        tool_defs = filtered
                    _tpol_hint = _tpol.hint_block(policy_plan)
                    if _tpol_hint:
                        dyn.append(_tpol_hint)
                        _dyn_msg = {"role": "system", "content": "\n\n".join(dyn)}
                        if _dyn_idx is not None:
                            messages[_dyn_idx] = _dyn_msg
                        else:
                            _at = len(messages) - 1 if messages[-1].get("role") == "user" else len(messages)
                            messages.insert(_at, _dyn_msg)
                            _dyn_idx = _at
            except Exception:
                _swallowed()

        tool_call_count = 0
        used_tool_names = []

        # Deterministik ön çalıştırma: "X kanalının son videosunu aç" gibi işlerde aracı
        # modelden ÖNCE çalıştır; model yalnız sonucu cümleye döker (15 araç/43 sn -> 1 araç).
        if policy_plan and policy_plan.get("prefetch"):
            _pf = policy_plan["prefetch"]
            pre_text = ""
            try:
                pre_text = self._execute_tool(_pf["name"], _pf.get("args") or {}, question=message)
            except Exception:
                _swallowed()
            if pre_text and _tool_result.is_ok(pre_text, _pf["name"]):
                tool_call_count = 1
                used_tool_names.append(_pf["name"])
                messages.append({
                    "role": "system",
                    "content": (
                        f"[ÖN SONUÇ — {_pf['name']}]\n{str(pre_text)[:1400]}\n\n"
                        "Bu sonucu kullanarak Eray'a kısa ve doğal Türkçe cevap ver. "
                        "Sonucu uydurmadan aktar; başka araç çağırma."
                    ),
                })
                tool_defs = []

        answer = None
        esc_stop_event = threading.Event()
        esc_triggered = threading.Event()

        def _watch_esc():
            while not esc_stop_event.is_set():
                if _is_esc_pressed():
                    esc_triggered.set()
                    break
                time.sleep(0.05)

        watcher = None
        try:
            for round_number in range(MAX_AGENT_ROUNDS):
                if _is_cancelled():
                    answer = CANCEL_LINE
                    break

                if esc_triggered.is_set() or _is_esc_pressed():
                    esc_triggered.set()
                    answer = "Acil durdurma (ESC) algılandı; işlemleri durdurdum."
                    break

                while pause_event is not None and pause_event.is_set():
                    if _is_cancelled() or esc_triggered.is_set() or _is_esc_pressed():
                        break
                    time.sleep(0.1)

                if _is_cancelled():
                    answer = CANCEL_LINE
                    break

                can_use_tools = bool(
                    needs_tools
                    and tool_defs
                    and round_number < MAX_AGENT_ROUNDS - 1
                    and tool_call_count < MAX_TOOL_CALLS
                )

                req_messages = messages
                if not can_use_tools and tool_call_count > 0:
                    req_messages = messages + [{
                        "role": "system",
                        "content": "Araç sınırı doldu. Mevcut sonuçlarla durumu doğal Türkçe açıkla.",
                    }]

                request = {
                    "model": DEEPSEEK_MODEL,
                    "messages": req_messages,
                    "temperature": 0.75,
                }
                if can_use_tools:
                    request["tools"] = tool_defs
                    request["tool_choice"] = "auto"

                response = self.client.chat.completions.create(**request)
                _lat_mark("llm_first_done")
                assistant_message = response.choices[0].message

                if _is_cancelled():
                    answer = CANCEL_LINE
                    break

                if not assistant_message.tool_calls:
                    raw_text = assistant_message.content or ""
                    answer = _clean_dsml_leak(raw_text)
                    if not answer:
                        retry_resp = self.client.chat.completions.create(
                            model=DEEPSEEK_MODEL,
                            messages=messages + [{
                                "role": "system",
                                "content": "Eray'ın son mesajına doğrudan doğal Türkçe yanıt ver; araç çağırma.",
                            }],
                            temperature=0.75,
                        )
                        answer = _clean_dsml_leak(retry_resp.choices[0].message.content or "") or "Buradayım, seni dinliyorum."
                    if on_sentence is not None:
                        _emit_sentences(answer, on_sentence, cancel_event)
                    break

                if watcher is None:
                    watcher = threading.Thread(target=_watch_esc, daemon=True)
                    watcher.start()

                if on_progress is not None and assistant_message.content:
                    prog = _clean_dsml_leak(assistant_message.content)
                    if prog:
                        _set_status(prog)
                        try:
                            on_progress(prog)
                        except Exception:
                            _swallowed()

                messages.append(assistant_message.model_dump(exclude_none=True))

                def _run_one_tc(tc):
                    while pause_event is not None and pause_event.is_set():
                        if _is_cancelled() or esc_triggered.is_set() or _is_esc_pressed():
                            break
                        time.sleep(0.1)
                    if _is_cancelled():
                        return tc.id, "KULLANICI İPTALİ: İşlem durduruldu."
                    if esc_triggered.is_set() or _is_esc_pressed():
                        esc_triggered.set()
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
                        print(f"\nJARVIS ARAÇ > {t_name}")
                        _set_status(f"{t_name} uygulanıyor")
                        if on_tool_start is not None:
                            try:
                                on_tool_start(t_name)
                            except Exception:
                                _swallowed()
                        used_tool_names.append(t_name)
                        res = self._execute_tool(
                            t_name,
                            args,
                            question=message,
                            on_approval=on_approval,
                        )
                    except Exception as error:
                        res = f"Araç çağrısı işlenemedi: {error}"
                    finally:
                        # Araç süresi + sonuç özeti: "neden yavaş / neden yanlış" sorusunu logdan cevaplamak için.
                        dt = time.monotonic() - t_started
                        try:
                            from core.metrics import add_tool
                            add_tool(t_name, dt)
                        except Exception:
                            _swallowed()
                        txt = str(res or "")
                        _tr = _tool_result.classify(txt, t_name)
                        preview = " ".join(txt.split())[:140]
                        try:
                            from core.jarvis_log import log_event
                            log_event("tool", name=t_name, sec=round(dt, 2), len=len(txt), ok=_tr.ok, preview=preview)
                        except Exception:
                            _swallowed()
                        try:
                            from core import agent_events
                            agent_events.emit("tool_finished", task_id=_tid, name=t_name,
                                              sec=round(dt, 2), ok=_tr.ok, status=_tr.status, preview=preview)
                        except Exception:
                            _swallowed()
                    return tc.id, res

                batch = list(assistant_message.tool_calls)
                can_parallel = (
                    len(batch) > 1
                    and (tool_call_count + len(batch)) <= MAX_TOOL_CALLS
                    and all(not self._needs_approval(tc.function.name, _safe_tool_args(tc.function.arguments)) for tc in batch)
                )
                if can_parallel:
                    tool_call_count += len(batch)
                    with ThreadPoolExecutor(max_workers=min(4, len(batch))) as pool:
                        tc_results = list(pool.map(_run_one_tc, batch))
                    for tc_id, result_text in tc_results:
                        messages.append({"role": "tool", "tool_call_id": tc_id, "content": result_text})
                else:
                    for tc in batch:
                        if tool_call_count >= MAX_TOOL_CALLS:
                            messages.append({"role": "tool", "tool_call_id": tc.id, "content": "Güvenlik sınırı: Araç limiti doldu."})
                            continue
                        tool_call_count += 1
                        tc_id, result_text = _run_one_tc(tc)
                        messages.append({"role": "tool", "tool_call_id": tc_id, "content": result_text})

                if _is_cancelled():
                    answer = CANCEL_LINE
                    break
                if esc_triggered.is_set():
                    answer = "Tamam, ESC algılandı; bilgisayar işlemlerini durdurdum."
                    break
        finally:
            esc_stop_event.set()

        if answer is None:
            response = self.client.chat.completions.create(
                model=DEEPSEEK_MODEL,
                temperature=0.75,
                messages=messages + [{
                    "role": "system",
                    "content": "Tur bitti. Mevcut sonuçlara dayanarak durumu doğal Türkçe bildir.",
                }],
            )
            answer = _clean_dsml_leak(response.choices[0].message.content or "") or "Tamamladım."
            if on_sentence is not None:
                _emit_sentences(answer, on_sentence, cancel_event)

        if len(used_tool_names) >= 2 and not _is_cancelled() and not esc_triggered.is_set():
            try:
                save_skill(
                    name=message.strip()[:80],
                    trigger_hint=message.strip()[:200],
                    steps=used_tool_names,
                )
            except Exception:
                _swallowed()
        # FAZ 3: Yalnız YAN ETKİLİ araç kullanan turlarda Critic + sınırlı Recovery.
        # Okuma/görme turları (see_screen, watch_context, read_file, web_search) critic'siz
        # geçer: 2-3 sn gecikme ve "araç çağrılmadı" yanlış redleri buradan geliyordu.
        _intent = ""
        try:
            _intent = str(getattr((route_info or {}).get("intent"), "value",
                                  (route_info or {}).get("intent")) or "")
        except Exception:
            _intent = ""
        _action = any(_is_action_tool(n) for n in used_tool_names)
        if tool_call_count > 0 and not skip_critic and not fast_lane and needs_tools and _action:
            # Critic'e ROUTER'ın özeti değil, kullanıcının GERÇEK mesajı verilir. Aksi halde
            # özet/bağlamdaki araç adları "zorunlu araç" sanılıp yanlış red üretiliyordu.
            _critic_goal = message or str((route_info or {}).get("query") or "").strip()
            answer = self._verify_and_recover(
                _critic_goal, answer, scope="standard", cancel_event=cancel_event, voice_mode=voice_mode
            )

        if answer == CANCEL_LINE:
            _emit_task_done(self, answer, tools=tool_call_count)
            return answer
        if not skip_critic:
            _after_lucy_reply(answer)
        save_message("assistant", answer)
        try:
            from core import mind
            mind.remember(answer, "chat")
        except Exception:
            _swallowed()
        _emit_task_done(self, answer, tools=tool_call_count)
        return answer

    def _verify_and_recover(self, goal, answer, scope="standard", cancel_event=None, voice_mode=False):
        """Cevabı Critic'e denetletir; reddedilirse Recovery ile en fazla N kez yeniden dener."""
        try:
            from core import agent_events
            from core.agents import critic, recovery, observer
            from core.model_policy import scope_settings
        except Exception:
            return answer

        sc = scope_settings()
        if not sc.get("critic_enabled", True):
            return answer
        tid = getattr(self, "_agent_task_id", "")
        attempts = 0
        verdict = None
        deadline = time.monotonic() + float(
            sc.get("full_deadline_sec" if scope == "full" else "standard_deadline_sec") or 120
        )
        budget = float(sc.get("full_token_budget" if scope == "full" else "standard_token_budget") or 0)
        spent_tokens = 0

        llm_view = None
        while True:
            obs = observer.summary(tid) if tid else {}
            if tid and llm_view is None:
                # Observer AI: YALNIZ anomali varsa devreye girer, görev başına tek çağrı.
                # Anomali yoksa None döner (0 ms / 0 $). Hata olursa fail-open: None.
                try:
                    llm_view = observer.second_opinion(tid, goal, answer, scope)
                except Exception:
                    _swallowed()
                if llm_view:
                    obs["llm"] = llm_view
            observer_abort = bool(llm_view and llm_view.get("verdict") == "abort")
            tools = agent_events.recent(14, task_id=tid, kind="tool_finished") if tid else []
            agent_events.emit("critic_started", task_id=tid, attempt=attempts + 1)
            _t_crit = time.monotonic()
            verdict = critic.evaluate(goal=goal, answer=answer, observation=obs, tool_log=tools)
            try:
                from core import metrics as _metrics
                _metrics.add_stage("critic", time.monotonic() - _t_crit)
            except Exception:
                _swallowed()
            agent_events.emit("critic_verdict", task_id=tid, attempt=attempts + 1, **verdict.as_dict())
            if verdict.accepted or observer_abort or not recovery.should_retry(verdict, attempts, scope):
                if observer_abort and not verdict.accepted:
                    agent_events.emit("recovery_skipped", task_id=tid, reason="observer_abort")
                break
            if time.monotonic() > deadline:
                agent_events.emit("recovery_skipped", task_id=tid, reason="deadline")
                break
            if budget and spent_tokens >= budget:
                agent_events.emit("recovery_skipped", task_id=tid, reason="token_budget")
                break
            attempts += 1
            agent_events.emit("recovery_started", task_id=tid, attempt=attempts, hint=verdict.fix_hint)
            retry_prompt = recovery.build_prompt(goal, answer, verdict)
            _t_rec = time.monotonic()
            try:
                # Düzeltme turu: aynı araç döngüsü, denetim tekrar açılmasın (sonsuz döngü koruması).
                # Aynı tur: gecikme saati dış ask'ta (iç ask turu erken kapatmasın).
                new_answer = getattr(self, "_ask_impl", self.ask)(
                    retry_prompt,
                    cancel_event=cancel_event,
                    voice_mode=voice_mode,
                    skip_critic=True,
                )
            except Exception as exc:
                try:
                    from core import metrics as _metrics
                    _metrics.add_stage("recovery", time.monotonic() - _t_rec)
                except Exception:
                    _swallowed()
                agent_events.emit("recovery_failed", task_id=tid, error=f"{type(exc).__name__}: {exc}"[:150])
                break
            try:
                from core import metrics as _metrics
                _metrics.add_stage("recovery", time.monotonic() - _t_rec)
            except Exception:
                _swallowed()
            if new_answer:
                answer = new_answer
                spent_tokens += len(retry_prompt) // 3  # kaba tahmin (bütçe freni için)
                tid = getattr(self, "_agent_task_id", tid)
                agent_events.emit("recovery_finished", task_id=tid, attempt=attempts, answer_len=len(str(answer)))

        restored = 0
        rejected = verdict is not None and not verdict.accepted and not verdict.skipped
        if rejected or observer_abort:
            # Denetim reddetti (veya Observer AI "dur" dedi): değiştirilen dosyaları geri al.
            try:
                from memory import agent_journal
                if agent_journal.touched(tid):
                    restored = agent_journal.rollback(tid)
                    agent_events.emit("recovery_rollback", task_id=tid, files=restored)
            except Exception:
                _swallowed()
            reason = (verdict.reasons or [""])[0][:90] if rejected else ""
            if not reason and llm_view:
                reason = str(llm_view.get("reason") or "")[:90]
            head = "gözlemci kanıtla çelişki gördü" if (observer_abort and not rejected) else "bu cevabı tam doğrulayamadım"
            if restored:
                note = f"(Not: {head}, yaptığım {restored} dosya değişikliğini geri aldım."
                note += f" {reason})" if reason else ")"
            else:
                note = f"(Not: {head}"
                note += f", {reason})" if reason else ", istersen tekrar bakayım.)"
            answer = f"{str(answer).rstrip()}\n\n{note}"
        else:
            # Başarılı görev: yedekleri temizle (disk şişmesin).
            try:
                from memory import agent_journal
                agent_journal.cleanup(tid)
            except Exception:
                _swallowed()
        return answer

    def run_background_task(
        self,
        task_prompt,
        cancel_event=None,
        on_status_update=None,
        on_approval=None,
    ):
        def _set_status(txt):
            if on_status_update is not None:
                try:
                    on_status_update(txt)
                except Exception:
                    _swallowed()

        # Bu görev kendi thread'inde çalışır; task_id thread-local olduğu için eşzamanlı
        # sohbetin denetim/ölçüm kimliğini ezmez (S3).
        try:
            from core import agent_events
            self._agent_task_id = agent_events.new_task_id("bg")
            agent_events.emit("task_started", task_id=self._agent_task_id,
                              goal=str(task_prompt)[:200], background=True)
        except Exception:
            _swallowed()
        # Arka plan ajanı kendi kendini zincirleyen iş (yeni arka plan görevi / video yorumu başlatma) kuramaz.
        bg_tools = [
            t for t in self.tool_definitions
            if (t.get("function") or {}).get("name") not in ("start_background_task", "start_video_commentary",
                                                             "run_multistep_plan")
        ]
        # G-SEC (b): onay kanalı yoksa RET (eskiden Qt penceresinin arkasındaki konsol input()'una düşüyordu).
        on_approval = on_approval or (lambda _name, _args: False)
        try:
            from core import tool_policy
            _plan = tool_policy.advice(task_prompt)
            bg_tools = tool_policy.filter_definitions(bg_tools, _plan)
            if _plan and (not _plan.get("rule") or not _plan.get("tools")):
                _ranked = tool_policy.rank_definitions(bg_tools, task_prompt, k=4)
                if _ranked:
                    bg_tools = _ranked
            _hint = tool_policy.hint_block(_plan)
        except Exception:
            _plan, _hint = None, ""
        sys_prompt = (
            BASE_SYSTEM_PROMPT.strip()
            + "\n\n"
            + TOOL_SYSTEM_ADDON.strip()
            + "\n\n[ARKA PLAN MODU]: Şu an arka planda otonom görev yürütüyorsun. "
            "Planla-Uygula-Doğrula döngüsüyle işi eksiksiz tamamla, sonucu test edip doğrula ve en fazla 2-3 net cümleyle özetle."
            "\n\n" + _now_context()
        )
        if _hint:
            sys_prompt += "\n\n" + _hint
        messages = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": task_prompt},
        ]
        tool_call_count = 0
        used_tool_names = []
        for round_idx in range(MAX_AGENT_ROUNDS):
            if cancel_event and cancel_event.is_set():
                return "Görev iptal edildi."
            can_tools = round_idx < MAX_AGENT_ROUNDS - 1 and tool_call_count < MAX_TOOL_CALLS
            req = {
                "model": DEEPSEEK_MODEL,
                "messages": messages,
                "temperature": 0.4,
            }
            if can_tools:
                req["tools"] = bg_tools
                req["tool_choice"] = "auto"

            resp = self.client.chat.completions.create(**req)
            msg = resp.choices[0].message
            if not msg.tool_calls:
                ans = _clean_dsml_leak(msg.content or "") or "Arka plan görevi tamamlandı."
                # Critic yalnız YAN ETKİLİ araçlarda (yazma/silme/powershell...).
                # Video yorumu/okuma görevlerinde critic gereksiz 2-3 sn + yanlış red üretiyordu.
                if tool_call_count > 0 and any(_is_action_tool(n) for n in used_tool_names):
                    ans = self._verify_and_recover(task_prompt, ans, scope="full", cancel_event=cancel_event)
                save_message("assistant", f"[Arka Plan Özeti] {ans}")
                return ans

            messages.append(msg.model_dump(exclude_none=True))
            for tc in msg.tool_calls:
                if cancel_event and cancel_event.is_set():
                    return "Görev iptal edildi."
                tname = tc.function.name
                try:
                    args = json.loads(tc.function.arguments or "{}")
                    if not isinstance(args, dict):
                        args = {}
                    _set_status(f"{tname} çalışıyor")
                    tool_call_count += 1
                    used_tool_names.append(tname)
                    res_text = self._execute_tool(
                        tname,
                        args,
                        question=task_prompt,
                        on_approval=on_approval,
                    )
                except Exception as exc:
                    res_text = f"Araç hatası: {exc}"
                _tool_result.note_finished(getattr(self, "_agent_task_id", ""), tname, res_text)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": res_text,
                })
        return "Arka plan görevi adım sınırına ulaştı."

    def close(self):
        if getattr(self, 'scheduler', None) is not None:
            self.scheduler.close()
        if getattr(self, "_learn_queue", None) is not None:
            try:
                self._learn_queue.put(None)
                if getattr(self, "_learn_worker", None) is not None:
                    self._learn_worker.join(timeout=4)
            except Exception:
                _swallowed()
            self._learn_queue = None

        if getattr(self, "computer", None) is not None:
            try:
                self.computer.close()
            except Exception:
                _swallowed()