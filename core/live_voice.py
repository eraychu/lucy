from collections import defaultdict, deque
from datetime import datetime
import re
import threading
from config.settings import DEEPSEEK_API_KEY
from core.llm_gateway import make_client

# Sessizlik sözleşmesi: proaktif hatlarda model "konuşmaya değmez" derse bu etiketi yazar.
_SILENT_RE = re.compile(r"\[\s*sess[İIiıi]z\s*\]", re.IGNORECASE)

_RECENT = deque(maxlen=25)
_BUFFERS: dict[str, deque[str]] = defaultdict(lambda: deque(maxlen=4))
_INFLIGHT: set[int] = set()
_LOCK = threading.Lock()
# Canlı tepkiler: en hızlı model + anahtar havuzu (12 sn zaman aşımı korunur).
_ds = make_client("live", timeout=12.0) if DEEPSEEK_API_KEY else None
_FAST_MODEL = "deepseek-chat"

def _persona_live_system() -> str:
    """Persona dosyasındaki canlı tepki üslubu (yoksa boş)."""
    try:
        from soul import persona

        return persona.live_system()
    except Exception:
        return ""


_SYS = (
    _persona_live_system()
    or "Sen Lucy'sin; Eray'ın masaüstünde onunla yaşayan arkadaşısın, asistanı değil. "
    "Samimi, sıcak, zeki ve akıcı Türkçe konuşursun. "
    "Emoji veya tırnak kullanma. Düz robotik nokta yerine doğal duraksama (...), heyecanlı yerlerde ünlem (!), meraklı yerlerde soru işareti (?) ve samimi ünlemler (Aa, Vay, Tamamdır, Hadi bakalım) kullan."
)

_BUFFER_MOOD: dict[str, str] = {}  # önbellek cümlesi hangi ruh halinde üretildi


def _mood_now() -> tuple[str, str]:
    """(etiket, istem satırı) — canlı tepkiler o anki ruh haline göre konuşsun."""
    try:
        from soul import affect, mood

        # Duygu otoritesi v2: canlı tepkiler de aynı nedenli bloğu okur (ayrı sayı satırı yok).
        return str(mood.label()), str(affect.prompt_block() if affect.enabled() else mood.prompt_line())
    except Exception:  # noqa: BLE001 — ruh hali okunamazsa nötr konuş
        return "neutral", ""


def _system() -> str:
    line = _mood_now()[1]
    return f"{_SYS}\n{line}" if line else _SYS


_GROUPS = [
    {
        "next": "sonraki şarkıya geçtin",
        "prev": "önceki şarkıya döndün",
        "play_pause": "müziği duraklattın veya devam ettirdin",
        "vol_up": "sesi yükselttin",
        "vol_down": "sesi kıstın",
        "mute": "sesi tamamen kapattın",
    },
    {
        "app_open": "istediği uygulamayı ekranda açtın (uygulama adı yazma)",
        "wake": "Lucy diye seslenilince uyandın",
        "ready": "program yeni açıldı ve hazırsın",
        "sleep": "uyku moduna geçiyorsun",
        "stopped": "konuşmayı hemen kestin",
        "worker_intro": "konuşurken arka plandaki görev bittiği için araya girme giriş cümlesi (ör: Aa, tam bu sırada...)",
        "worker_resume": "araya girdikten sonra yarım kalan önceki söze geri dönme cümlesi (ör: Nerede kalmıştık, ha...)",
    },
]

def _extract_text(resp) -> str:
    txt = (resp.choices[0].message.content or "").strip()
    if "</think>" in txt:
        txt = txt.split("</think>")[-1].strip()
    return txt.strip('"“”')

def _call_single(event_context: str) -> str:
    if not _ds:
        return ""
    with _LOCK:
        avoid = list(_RECENT)[-8:]
    user_p = f"Saat {datetime.now().strftime('%H:%M')} | Olay: {event_context}. Sesli okunacak TEK kısa doğal cümle (maks 9 kelime) yaz."
    if avoid:
        user_p += f" | Kullanma: {' / '.join(avoid)}"
    try:
        r = _ds.chat.completions.create(
            model=_FAST_MODEL,
            messages=[{"role": "system", "content": _system()}, {"role": "user", "content": user_p}],
            temperature=1.0,
            max_tokens=80,
        )
        return _extract_text(r)
    except Exception:
        return ""

def _batch_fill_group(group_idx: int):
    try:
        if not _ds:
            return
        grp = _GROUPS[group_idx]
        with _LOCK:
            avoid = list(_RECENT)[-12:]
        desc = ", ".join(f"{k}={v}" for k, v in grp.items())
        lines_fmt = "\n".join(f"{k}: <cümle>" for k in grp)
        prompt = (
            f"Saat {datetime.now().strftime('%H:%M')}. Aşağıdaki her etiket için birbirinden tamamen farklı, "
            "samimi, doğal, maksimum 7 kelimelik 2'şer Türkçe tepki cümlesi yaz.\n"
            f"SADECE şu formatta satır satır yaz:\n{lines_fmt}\n({desc})"
        )
        if avoid:
            prompt += f"\nTekrarlama: {' / '.join(avoid)}"
        r = _ds.chat.completions.create(
            model=_FAST_MODEL,
            messages=[{"role": "system", "content": _system()}, {"role": "user", "content": prompt}],
            temperature=1.0,
            max_tokens=700,
        )
        raw = _extract_text(r)
        label = _mood_now()[0]
        with _LOCK:
            for line in raw.splitlines():
                if ":" not in line:
                    continue
                k, val = line.split(":", 1)
                k = k.strip().lower()
                clean = val.strip().strip('"“”')
                if k in grp and clean and clean not in _BUFFERS[k]:
                    if _BUFFER_MOOD.get(k) != label:
                        _BUFFERS[k].clear()  # başka ruh halinde üretilmiş eskiler atılır
                        _BUFFER_MOOD[k] = label
                    _BUFFERS[k].append(clean)
                    _RECENT.append(clean)
    finally:
        with _LOCK:
            _INFLIGHT.discard(group_idx)

def warmup_live_buffers():
    for idx in range(len(_GROUPS)):
        with _LOCK:
            if idx in _INFLIGHT:
                continue
            _INFLIGHT.add(idx)
        threading.Thread(target=_batch_fill_group, args=(idx,), daemon=True).start()

_DONE_CLAIM_RE = re.compile(r"(bitti|tamamland|sorunsuz|hallett|işlem tamam|yaptım|oldu\b|gitti\b|sildim|getirdim)",
                            re.IGNORECASE)


def claims_done(line: str) -> bool:
    """Cümle işin BİTTİĞİNİ iddia ediyor mu? (Onaydan hemen sonra "İşlem tamam... sorunsuz ilerliyor" uydurması —
    canlı test 3b, 2026-11-19: iş daha başlamamıştı.)"""
    from core.mind.claims import claims_action

    return bool(claims_action(line)) or bool(_DONE_CLAIM_RE.search(str(line or "").replace("İ", "i")))


def generate_live_reaction(event_context: str, fallback: str = "", cache_key: str = "",
                           forbid_done: bool = False) -> str:
    """forbid_done=True: iş henüz bitmemişken üretilen "bitti/sorunsuz" cümlesi söylenmez (hazır replik de yok → sus)."""
    if forbid_done:
        line = _call_single(event_context)
        return "" if (not line or _SILENT_RE.search(line) or claims_done(line)) else line
    if cache_key:
        need_refill = False
        line = ""
        label = _mood_now()[0]
        with _LOCK:
            if _BUFFER_MOOD.get(cache_key) != label:
                _BUFFERS[cache_key].clear()  # keyifliyken üretilmiş cümle küskünken söylenmesin
            if _BUFFERS[cache_key]:
                line = _BUFFERS[cache_key].popleft()
                need_refill = len(_BUFFERS[cache_key]) <= 1
        if line:
            if need_refill:
                warmup_live_buffers()
            return line
        warmup_live_buffers()

    line = _call_single(event_context)
    if line and _SILENT_RE.search(line):
        # Model konuşmaya değer bulmadı: boş döndür (çağıran taraf sussun).
        return ""
    # Statik "Hallettim." fallback'i YOK: üretilemezse sus (hazır replik istemiyoruz).
    line = line or fallback or ""
    with _LOCK:
        _RECENT.append(line)
    return line

def speak_live_event(speaker, event_context: str, fallback: str = "", block: bool = False,
                     cache_key: str = "", interrupt: bool = True, forbid_done: bool = False):
    """Kısa canlı tepki üretip konuşturur.

    interrupt=False: izleme/arka plan tepkisi mevcut konuşmayı bölmez (düşer).
    forbid_done=True: iş henüz sürerken "bitti" iddiası söylenmez.
    """
    def _run():
        get_epoch = getattr(speaker, "get_epoch", None)
        epoch = get_epoch() if callable(get_epoch) else None
        line = generate_live_reaction(event_context, fallback=fallback, cache_key=cache_key, forbid_done=forbid_done)
        if not line:
            return  # [SESSIZ]: konuşmaya değer bir şey yok
        # Cümle LLM'den gelene kadar araya giren bir susturma/başka konuşma olduysa bayat say.
        if epoch is not None and get_epoch() != epoch:
            return
        print(f"Lucy > {line}")
        speaker.speak(line, block=block, interrupt=interrupt)
    if block:
        _run()
    else:
        threading.Thread(target=_run, daemon=True).start()