"""Canlı tepki sesi — bir olaya (uyandın, durdun, iş başladı…) o anda modelden doğan tepki.

Vizyon §3 "Sıfır yapaylık": önceden üretilmiş cümle havuzu, istemde hazır ünlem listesi ve sayıyla uzunluk sınırı
yok.
Her tepki olay geldiğinde o anki ruh haliyle üretilir; uzunluğu Lucy seçer. `max_tokens` yalnız kaçak üretime karşı
geniş bir mühendislik sigortasıdır (davranış sınırı değil).
"""
from collections import deque
from datetime import datetime
import re
import threading
from core.llm_gateway import any_keys, make_client

# Sessizlik sözleşmesi: proaktif hatlarda model "konuşmaya değmez" derse bu etiketi yazar.
_SILENT_RE = re.compile(r"\[\s*sess[İIiıi]z\s*\]", re.IGNORECASE)

_RECENT = deque(maxlen=25)
_LOCK = threading.Lock()
# Canlı tepkiler: model `live` rol zincirinden (llm.brain) + anahtar havuzu (12 sn zaman aşımı korunur).
_ds = make_client("live", timeout=12.0) if any_keys() else None
# Mühendislik sigortası: model takılıp durmadan yazarsa kesilsin. Söz uzunluğu sınırı DEĞİLDİR (uzunluğu Lucy seçer).
_KACAK_SIGORTA_TOKEN = 400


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
    "Samimi, sıcak, zeki ve akıcı Türkçe konuşursun; o anki ruh halin tonuna yansır. "
    "Emoji veya tırnak kullanma. Düz robotik nokta yerine doğal duraksama (...), heyecanlı yerlerde ünlem (!), "
    "meraklı yerlerde soru işareti (?) kullan."
)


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
    user_p = (f"Saat {datetime.now().strftime('%H:%M')} | Olay: {event_context}. Bu ana sesli, kendi sözünle tepki "
              "ver; ne kadar söyleyeceğin anın kendisine ve o anki haline kalmış.")
    if avoid:
        user_p += f" | Az önce söylediklerin (tekrarlama): {' / '.join(avoid)}"
    try:
        r = _ds.chat.completions.create(
            messages=[{"role": "system", "content": _system()}, {"role": "user", "content": user_p}],
            temperature=1.0,
            max_tokens=_KACAK_SIGORTA_TOKEN,
        )
        return _extract_text(r)
    except Exception:
        return ""


_DONE_CLAIM_RE = re.compile(r"(bitti|tamamland|sorunsuz|hallett|işlem tamam|yaptım|oldu\b|gitti\b|sildim|getirdim)",
                            re.IGNORECASE)


def claims_done(line: str) -> bool:
    """Cümle işin BİTTİĞİNİ iddia ediyor mu? (Onaydan hemen sonra "İşlem tamam... sorunsuz ilerliyor" uydurması —
    canlı test 3b, 2026-11-19: iş daha başlamamıştı.)"""
    from core.mind.claims import claims_action

    return bool(claims_action(line)) or bool(_DONE_CLAIM_RE.search(str(line or "").replace("İ", "i")))


def generate_live_reaction(event_context: str, fallback: str = "", cache_key: str = "",
                           forbid_done: bool = False) -> str:
    """Olaya o anda modelden doğan tepki. `cache_key` eski çağıranlar için kabul edilir ama kullanılmaz (önceden
    üretilmiş havuz yok: tepki olayın ve ruh halinin o anki halinden doğar).
    forbid_done=True: iş henüz bitmemişken üretilen "bitti/sorunsuz" cümlesi söylenmez (hazır replik de yok → sus)."""
    del cache_key
    line = _call_single(event_context)
    if forbid_done:
        return "" if (not line or _SILENT_RE.search(line) or claims_done(line)) else line
    if line and _SILENT_RE.search(line):
        # Model konuşmaya değer bulmadı: boş döndür (çağıran taraf sussun).
        return ""
    # Statik "Hallettim." fallback'i YOK: üretilemezse sus (hazır replik istemiyoruz).
    line = line or fallback or ""
    if line:
        with _LOCK:
            _RECENT.append(line)
    return line


def speak_live_event(speaker, event_context: str, fallback: str = "", block: bool = False,
                     cache_key: str = "", interrupt: bool = True, forbid_done: bool = False):
    """Canlı tepki üretip konuşturur.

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
