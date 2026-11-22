"""Canlı tepki sesi — bir olaya (uyandın, durdun, iş başladı…) o anda modelden doğan tepki.

Vizyon §3 "Sıfır yapaylık": önceden üretilmiş cümle havuzu, istemde hazır ünlem listesi ve sayıyla uzunluk sınırı
yok.
Her tepki olay geldiğinde o anki ruh haliyle üretilir; uzunluğu Lucy seçer. `max_tokens` yalnız kaçak üretime karşı
geniş bir mühendislik sigortasıdır (davranış sınırı değil).

CT1 B1 (canlı test 1, 2026-11-20 — "tek Lucy sesi"): olay tepkisi ve iş sürerken durum cevabı beyinle AYNI kimlik
(persona `live_system`) + duygu + kısa ortak bağlamla (son konuşma, süren iş, ekran, Lucy'nin etkinliği) konuşur;
"…olarak konuşan asistansın" ayrı istemi yok. Söylenen söz biçim temizliğinden geçer (`clean_spoken`): sahne
yönergesi, ters tırnaklı parça ve kayıtlı araç adı söylenmez.
"""
from collections import deque
from datetime import datetime
from functools import lru_cache
import re
import sqlite3
import sys
import threading
import time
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
) + (
    # CT1 final: asıl kural istemde; `clean_spoken` yalnız son güvence.
    " Söylediğin her şey sesli okunur: araç ya da fonksiyon adı, sahne yönergesi ve parantez içinde iç ses söyleme."
)


def _mood_now() -> tuple[str, str]:
    """(etiket, istem satırı) — canlı tepkiler o anki ruh haline göre konuşsun."""
    try:
        from soul import affect, mood

        # Duygu otoritesi v2: canlı tepkiler de aynı nedenli bloğu okur (ayrı sayı satırı yok).
        return str(mood.label()), str(affect.prompt_block() if affect.enabled() else mood.prompt_line())
    except Exception:  # noqa: BLE001 — ruh hali okunamazsa nötr konuş
        return "neutral", ""


# Bağlam parçası okunamazsa sessizce atlanır (dar istisna; tepki bağlamsız da doğabilir).
_CTX_ERRORS = (ImportError, OSError, sqlite3.Error, ValueError, TypeError, KeyError, AttributeError, RuntimeError)
# Mühendislik: bağlam bloğu tepkiyi boğmasın diye parçalar kısaltılır (söz uzunluğu sınırı DEĞİL).
_GECMIS_ADET = 4
_GECMIS_KARAKTER = 200
_EKRAN_KARAKTER = 300


def _short(text: str, limit: int) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"


def _ago(sec: float) -> str:
    sec = max(0, int(sec))
    if sec < 90:
        return "az önce"
    return f"{sec // 60} dk önce" if sec < 7200 else f"{sec // 3600} saat önce"


def _history_part() -> str:
    from core.mind.repeat_guard import strip_tags
    from memory import database

    rows = database.get_history(limit=_GECMIS_ADET)
    try:
        from soul import persona

        user = persona.user_name()
    except _CTX_ERRORS:
        user = "Eray"
    lines = []
    for row in rows:
        text = _short(strip_tags(row.get("content") or ""), _GECMIS_KARAKTER)
        if text:
            lines.append(f"{user if row.get('role') == 'user' else 'Sen'}: {text}")
    if not lines:
        return ""
    last = database.get_last_message()
    when = f" (son söz {_ago(time.time() - float(last['ts']))})" if last and last.get("ts") else ""
    return f"Son konuşma{when}, en yenisi sonda:\n" + "\n".join(lines)


def _work_part() -> str:
    from core.mind import commitments

    return commitments.prompt_line()


def _screen_part() -> str:
    """Ekran satırı + beyinle AYNI "ekran arka plandır" ilkesi (CT1 B2; tek kaynak `core.brain_context`, kırpılmaz)."""
    from core.brain_context import SCREEN_BACKGROUND_NOTE
    from perception import screen_state

    line = _short(screen_state.prompt_line(), _EKRAN_KARAKTER)
    return f"{line} {SCREEN_BACKGROUND_NOTE}" if line else ""


def _activity_part() -> str:
    act = sys.modules.get("core.activity")   # etkinlik otoritesi süreçte çalışıyorsa (ses hattı onu başlatmaz)
    if act is None:
        return ""
    snap = act.get_machine().snapshot()      # yoklama (tick) yok: tepki hızlı kalır
    if not (snap.get("focus") or snap.get("paused") or snap.get("background")):
        return ""                            # dinleniyor: söylenecek etkinlik yok
    return act.prompt_line(snap)


def context_block() -> str:
    """Kısa ortak bağlam: son konuşma, süren iş, ekran, Lucy'nin etkinliği. Okunamayan parça atlanır."""
    parts = []
    for part in (_history_part, _work_part, _screen_part, _activity_part):
        try:
            text = str(part() or "").strip()
        except _CTX_ERRORS:
            continue
        if text:
            parts.append(text)
    return ("[ŞU ANKİ BAĞLAM]\n" + "\n".join(parts)) if parts else ""


def _system() -> str:
    return "\n".join(p for p in (_SYS, _mood_now()[1], context_block()) if p)


def speech_system() -> str:
    """Lucy'nin sesli söz kimliği (persona `live_system` + duygu + ortak bağlam). Sesli özet (`brain.summarize_for_
    speech`) de bununla konuşur: tek ses (CT1 B1)."""
    return _system()


# ---- biçim temizliği (ADR-043: regex yalnız biçim işinde) ----
# Sahne yönergesi: rakamsız, iç içe olmayan, en az dört sözcüklük parantez ya da tek yıldız kesimi ("(İçimde bir
# heyecan var, ama yine de çekingen bir sesle)", "*derin bir nefes alır*"). Kısa açıklama ("(Opera GX)", "(yani cuma
# günü)", "*çok tatlı*"), rakamlı parantez ("Dosya (2).txt"), surat ifadesi ("Hmm :( çok kötü :)") ve köşeli Fish
# TTS etiketleri ("[laugh]") kalır.
_YONERGE_SOZCUK = 4
_PAREN_RE = re.compile(r"(?<![:;=])\(([^()\d]*)(?<![:;=])\)")
_STAR_RE = re.compile(r"(?<!\*)\*(?!\*)([^*\d]+?)(?<!\*)\*(?!\*)")
_TICK_RE = re.compile(r"`[^`]*`(?:['’]\w+)?")
_SPACE_PUNCT_RE = re.compile(r"\s+([,.;:!?…])(?![()])")   # ":(" / ":)" surat ifadesine dokunmaz
_SENTENCE_END_RE = re.compile(r"(?<=[.!?…])\s+(?=[A-ZÇĞİÖŞÜ\"“'])")


def _drop_direction(m: re.Match) -> str:
    return " " if len(re.findall(r"\w+", m.group(1))) >= _YONERGE_SOZCUK else m.group(0)


def _tool_names() -> tuple:
    """Kayıtlı araç adları (tek kaynak: beyin şemaları + araç kaydı)."""
    names = set()
    try:
        from core import brain_tools as bt

        for d in [*bt.BUILTIN_TOOL_DEFINITIONS, bt.SEE_SCREEN_DEF, *bt.EXTRA_AUTONOMOUS_DEFS]:
            names.add(str((d.get("function") or {}).get("name") or ""))
    except (ImportError, AttributeError, TypeError):
        pass
    try:
        from core.tool_registry import REGISTRY

        names.update(REGISTRY.names())
    except (ImportError, AttributeError):
        pass
    return tuple(sorted(n for n in names if n))


@lru_cache(maxsize=4)
def _names_re(names: tuple) -> re.Pattern | None:
    if not names:
        return None
    alt = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(rf"`?\b(?P<ad>{alt})\b`?(?:['’]\w+)?")


_CLAUSE_END_RE = re.compile(r"\s*(?:[,.;:!?…\n]|$)")


def _tool_word(m: re.Match, ongoing: bool) -> str:
    """Araç adı belirteci (ters tırnak + kesme ekiyle) → okunur ad. Sözün geri kalanı HİÇ yutulmaz.
    Yalnız süren iş anlatılırken (ongoing) ve ad yan cümlenin son öğesiyse ("Şu an `see_screen`.") etkinlik adı
    ("ekrana bakıyorum") gelir; başka her yerde zamansız ad öbeği ("internet araması zaman aşımına uğradı") — bitmiş
    ya da takılmış işi "şu an yapıyorum" diye anlatmaz."""
    from core.turn import activity_label

    name = m.group("ad")
    at_end = bool(_CLAUSE_END_RE.match(m.string, m.end()))
    return activity_label.label(name) if (ongoing and at_end) else activity_label.noun(name)


def clean_spoken(text: str, ongoing: bool = True) -> str:
    """Söylenecek sözün biçim temizliği: sahne yönergesi ve ters tırnaklı parça söylenmez; araç adı okunur adla
    söylenir. `ongoing=False` (sesli özet: bitmiş/takılmış iş): ad her zaman zamansız ad öbeği olur."""
    t = str(text or "")
    rx = _names_re(_tool_names())
    if rx is not None:
        t = rx.sub(lambda m: _tool_word(m, ongoing), t)
    t = _TICK_RE.sub(" ", t)
    t = _STAR_RE.sub(_drop_direction, _PAREN_RE.sub(_drop_direction, t))
    return _SPACE_PUNCT_RE.sub(r"\1", " ".join(t.split())).strip()


# Kısaltma noktası cümle sonu değildir ("Dr. Ahmet geldi.", "Doç.", "Av."): büyük harfle başlayan en çok üç harflik
# sözcük (biçim sezgisi; "Prof." gibi uzun kısaltmada bölünür — yedek cümle yalnız kısalır).
_ABBR_RE = re.compile(r"(?:^|\s)[A-ZÇĞİÖŞÜ][a-zçğıöşü]{0,2}\.$")


def _first_sentence(text: str) -> str:
    t = " ".join(str(text or "").split())
    for m in _SENTENCE_END_RE.finditer(t):
        head = t[: m.start()]
        if head.endswith(".") and _ABBR_RE.search(head):
            continue
        t = head
        break
    t = t.strip()
    return t if not t or t[-1] in ".!?…" else t + "."


def _extract_text(resp) -> str:
    txt = (resp.choices[0].message.content or "").strip()
    if "</think>" in txt:
        txt = txt.split("</think>")[-1].strip()
    return txt.strip('"“”')


def _call(user_p: str) -> str:
    """Tek ses: aynı sistem istemi (kimlik + duygu + bağlam); dönen söz biçim temizliğinden geçer."""
    if not _ds:
        return ""
    try:
        r = _ds.chat.completions.create(
            messages=[{"role": "system", "content": _system()}, {"role": "user", "content": user_p}],
            temperature=1.0,
            max_tokens=_KACAK_SIGORTA_TOKEN,
        )
        return clean_spoken(_extract_text(r))
    except Exception:
        return ""


def _avoid_suffix() -> str:
    with _LOCK:
        avoid = list(_RECENT)[-8:]
    return f" | Az önce söylediklerin (tekrarlama): {' / '.join(avoid)}" if avoid else ""


def _remember_recent(line: str) -> None:
    """Tekrar-etme ipucuna yalnız söylenecek söz girer: irade etiketleri (C4 `[his: …]` dahil; tek liste
    `will.IRADE_ETIKETLERI`) ayıklanır — etiket bir sonraki istemde Lucy'ye "söylediğin" diye geri dönmez."""
    from core.mind.will import strip_tags

    text = strip_tags(line)
    if text:
        with _LOCK:
            _RECENT.append(text)


def _call_single(event_context: str) -> str:
    user_p = (f"Saat {datetime.now().strftime('%H:%M')} | Olay: {event_context}. Bu ana sesli, kendi sözünle tepki "
              "ver; ne kadar söyleyeceğin anın kendisine ve o anki haline kalmış.")
    return _call(user_p + _avoid_suffix())


_DONE_CLAIM_RE = re.compile(r"(bitti|tamamland|sorunsuz|hallett|işlem tamam|yaptım|oldu\b|gitti\b|sildim|getirdim)",
                            re.IGNORECASE)


def claims_done(line: str) -> bool:
    """Cümle işin BİTTİĞİNİ iddia ediyor mu? (Onaydan hemen sonra "İşlem tamam... sorunsuz ilerliyor" uydurması —
    canlı test 3b, 2026-11-19: iş daha başlamamıştı.)"""
    from core.mind.claims import claims_action

    return bool(claims_action(line)) or bool(_DONE_CLAIM_RE.search(str(line or "").replace("İ", "i")))


def generate_live_reaction(event_context: str, fallback: str = "", cache_key: str = "",
                           forbid_done: bool = False, keep_silent: bool = False) -> str:
    """Olaya o anda modelden doğan tepki. `cache_key` eski çağıranlar için kabul edilir ama kullanılmaz (önceden
    üretilmiş havuz yok: tepki olayın ve ruh halinin o anki halinden doğar).
    forbid_done=True: iş henüz bitmemişken üretilen "bitti/sorunsuz" cümlesi söylenmez (hazır replik de yok → sus).
    keep_silent=True (C4 izleme): [SESSIZ] cevabı boşa çevrilmeden aynen döner — susarken yazılan `[his: …]` hissi
    çağırana ulaşır; sessizliği çağıran (VoiceGate) uygular. Sessiz cevap tekrar-etme ipucuna girmez."""
    del cache_key
    line = _call_single(event_context)
    if forbid_done:
        return "" if (not line or _SILENT_RE.search(line) or claims_done(line)) else line
    if line and _SILENT_RE.search(line):
        # Model konuşmaya değer bulmadı: boş döndür (çağıran taraf sussun).
        return line if keep_silent else ""
    # Statik "Hallettim." fallback'i YOK: üretilemezse sus (hazır replik istemiyoruz).
    line = line or fallback or ""
    _remember_recent(line)
    return line


def _humane_status(status: str) -> tuple[str, bool]:
    """Durum metni insan dilinde: araç adı geçiyorsa yalnız etkinliğin okunur adı; beyin zaten etiket yazdıysa
    (`activity_label.label(...)`) etiket sayılır. Dönüş: (metin, etiket_mi)."""
    from core.turn import activity_label

    st = " ".join(str(status or "").split())
    rx = _names_re(_tool_names())
    m = rx.search(st) if rx is not None else None
    if m:
        return activity_label.label(m.group("ad")), True
    if activity_label.is_label(st):
        return st, True
    return clean_spoken(st), False


def status_reply(question: str, status: str) -> str:
    """Eray iş sürerken araya girip soru sordu: aynı ses + bağlamla cevap. Araç adı söylenmez; iş bitmeden
    "yaptım/bitti" denmez (forbid_done mantığı). Model susarsa ya da bitti derse tek yedek: işin insan dilindeki
    durumu (bilgi taşır, ADR-048) — etiketse "Şu an <etkinlik>.", ara model metniyse yalnız ilk cümlesi."""
    human, is_label = _humane_status(status)
    fallback = (f"Şu an {human}." if is_label else _first_sentence(human)) if human else ""
    user_p = (f"Saat {datetime.now().strftime('%H:%M')} | Sen bir iş yaparken Eray araya girip sordu: «{question}». "
              f"Şu an yaptığın: {human or 'bilinmiyor'}. İşi bırakmadan kendi sözünle cevap ver; bu cevapta hiçbir "
              "şey yapamazsın, yalnız durumu söylersin. İş henüz bitmedi: yapmadığın şeyi yapmış ya da bitmiş gibi "
              "anlatma.")
    line = _call(user_p + _avoid_suffix())
    if not line or _SILENT_RE.search(line) or claims_done(line):
        return fallback
    _remember_recent(line)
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
