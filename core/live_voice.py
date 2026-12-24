"""Canlı tepki sesi — bir olaya (uyandın, durdun, iş başladı…) o anda modelden doğan tepki.

Vizyon §3 "Sıfır yapaylık": önceden üretilmiş cümle havuzu, istemde hazır ünlem listesi ve sayıyla uzunluk sınırı
yok.
Her tepki olay geldiğinde o anki ruh haliyle üretilir; uzunluğu Lucy seçer. `max_tokens` yalnız kaçak üretime karşı
geniş bir mühendislik sigortasıdır (davranış sınırı değil).

CT1 B1 / one speech path (2026-11-29): olay tepkisi, durum cevabı ve sesli özet beyinle AYNI kimlikle konuşur — tek
kaynak `persona.identity()` (karakter + konuşma biçimi + Eray'ın sözlerine koyduğu işaretler) + sesli mod satırı
(`modes.voice`) + duygu + kısa ortak bağlam (son konuşma, kendi son sözleri, süren iş, ekran, etkinlik, kendi durumu).
Ayrı, kısaltılmış bir "canlı üslup" kopyası (eski `style.live_system`) ve hazır yedek cümle yok: üretilemezse susar. Söylenen söz biçim temizliğinden geçer (`clean_spoken`): sahne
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
from core.jarvis_log import swallowed as _swallowed
from core.llm_gateway import any_keys, make_client

# Sessizlik sözleşmesi: proaktif hatlarda model "konuşmaya değmez" derse bu etiketi yazar.
_SILENT_RE = re.compile(r"\[\s*sess[İIiıi]z\s*\]", re.IGNORECASE)

_RECENT = deque(maxlen=25)
_LOCK = threading.Lock()
# Canlı tepkiler: model `live` rol zincirinden (LUCY_BRAIN) + anahtar havuzu (12 sn zaman aşımı korunur).
_ds = make_client("live", timeout=12.0) if any_keys() else None
# Mühendislik sigortası: model takılıp durmadan yazarsa kesilsin. Söz uzunluğu sınırı DEĞİLDİR (uzunluğu Lucy seçer).
_KACAK_SIGORTA_TOKEN = 400


def _voice_identity(marks: bool = True) -> str:
    """The one voice source: her identity (persona, incl. Eray's marks) + the spoken-mode line. Read per call (the
    persona reloads on mtime; the marks change when he marks); a string that only changes on those edits."""
    try:
        from soul import persona

        kim = persona.identity(marks=marks)
        sesli = str((persona.modes() or {}).get("voice") or "").strip()
    except Exception:  # noqa: BLE001 — no persona: no voice (nothing canned stands in for her)
        _swallowed()
        return ""
    # CT1 final: the rule is in the prompt; `clean_spoken` is only the last guard.
    return "\n\n".join(p for p in (kim, sesli, "Söylediğin her şey sesli okunur: araç ya da fonksiyon adı, sahne "
                                                "yönergesi ve parantez içinde iç ses söyleme.") if p)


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
# 4 messages left her live lines blind to anything said two exchanges ago: a clarification asked mid-chat ("deniz kaç
# yaşındaydı demiştim", chat eval 2026-12-14) answered "bende kayıt yok, önceki cevabımı uydurmuştum" while the
# answer sat 8 messages up. A live line is a line of the same conversation: it sees as much of it as the understanding.
_GECMIS_ADET = 16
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


def _history_part(job_running: bool = False) -> str:
    """Last turns of the conversation. `job_running`: a tool turn is in progress and Eray interrupted it. The turn saves
    its composed answer to the history BEFORE it is spoken (2026-12-08: saved 11:32:10, spoken 11:32:24); that one row is
    the running job's own unspoken answer: she has not said it, and showing it let the live line recite a half-delivered
    result ("Nexus'ta bir mod var galiba…"). It is found by the answer the brain marked as composed (`_composed_answer`),
    not by its place in the history: any other assistant row after his message is a line she really SPOKE (the one before
    a `need_hands` escape), and stays."""
    from core.turn.display import visible
    from memory import database

    rows = database.get_history(limit=_GECMIS_ADET + 4)
    composed = _composed_answer() if job_running else ""
    if composed:
        for i in range(len(rows) - 1, -1, -1):
            if rows[i].get("role") == "assistant" and str(rows[i].get("content") or "").strip().endswith(composed):
                del rows[i]
                break
    rows = rows[-_GECMIS_ADET:]
    try:
        from soul import persona

        user = persona.user_name()
    except _CTX_ERRORS:
        user = "Eray"
    lines = []
    for row in rows:
        text = row.get("content") or ""
        if row.get("role") == "assistant":
            if text.startswith("[Arka Plan Özeti] "):
                continue
            text = visible(text)
        text = _short(text, _GECMIS_KARAKTER)
        if text:
            lines.append(f"{user if row.get('role') == 'user' else 'Sen'}: {text}")
    if not lines:
        return ""
    last = database.get_last_message()
    when = (f" (son söz {_ago(time.time() - float(last['ts']))})"
            if last and last.get("ts") and not job_running else "")
    return f"Son konuşma{when}, en yenisi sonda:\n" + "\n".join(lines)


def _said_part() -> str:
    """What Lucy herself recently said to Eray, durable across restarts, with age (single source `memory_gist`)."""
    from core import memory_gist

    return memory_gist.own_lines_prompt()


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


def _self_part() -> str:
    """Her own situation (`core/self_knowledge`: this run, the last one, her files, test turns, where her voice goes)."""
    from core import self_knowledge

    return "\n".join(self_knowledge.prompt_lines())


def _bond_part() -> str:
    """What she promised Eray: his standing requests in his own words with when he said them (`rapport.standing_lines`,
    the one source the chat brain reads too), so a request he made ("uzun anlatma") binds the live line as well."""
    from core.mind import rapport

    return "\n".join(rapport.standing_lines(shown_to="canli"))


def _reading_part(said: str) -> str:
    """The understanding layer's corrected reading of a misheard word in `said` ("" when there is none): the same fact
    the brain turn gets (`turn_facts.reading_for`; the standing requests of `turn_facts` already come from `_bond_part`)."""
    from core.understanding import turn_facts

    return turn_facts.reading_for(said)


def _job_question_part(said: str, hands: dict) -> str:
    """The understanding read these words as a question the running job is itself answering (`Anlam.is_sonucu_sorusu`,
    noted per utterance by `turn_facts.note`): a FACT about the question ("" when it was read otherwise). What the job
    produces is not hers to say before the job answers; a guess here is what she said at 11:32:24 ("büyük ihtimalle film
    grain…" / "bir şey buldum")."""
    from core.understanding import turn_facts

    if not turn_facts.job_question_for(said):
        return ""
    if _answer_composed(str(hands.get("task_id") or "") if hands else ""):
        return ("[SORU İŞİN KENDİ KONUSU]\n- Eray'ın bu sözü, şu an yürüyen işinin cevapladığı sorunun kendisi (anlama "
                "katmanı öyle okudu). O işin cevabı yazıldı ve birazdan sesli söylenecek: onu şimdi tahminle ya da parça "
                "parça söyleme; söyleyecek yeni bir şeyin yoksa yalnız [SESSIZ] yazabilirsin.")
    return ("[SORU İŞİN KENDİ KONUSU]\n- Eray'ın bu sözü, şu an yürüyen işinin cevaplamakta olduğu sorunun kendisi (anlama "
            "katmanı öyle okudu): cevabı o iş üretiyor ve henüz bilinmiyor. İşin bulgularından hiçbiri sende değil (araç "
            "çıktısını görmüyorsun). Senin bu soruya bildiğin bir cevap yok: sorunun konusuna (neden, ayar, çözüm) dair "
            "söyleyeceğin her söz Eray için cevap sayılır ve tahmin olur; Eray onu doğru bilgi sanıp ona göre davranabilir. Bu çağrıda "
            "yalnız işin nerede olduğunu ([ELLERİN ŞU AN]) söylersin; cevabı iş bitince verirsin.")


def context_block(job_running: bool = False) -> str:
    """Kısa ortak bağlam: son konuşma, kendi son sözlerin (yeniden açılışlar dahil), süren iş, ekran, Lucy'nin
    etkinliği, kendi durumu (medya + konuşma tanıma olguları dahil: `self_knowledge`, beyinle aynı kaynak) ve Eray'a
    verdiği sözler (`_bond_part`). Okunamayan parça atlanır. `job_running` (Eray bir araç turunu böldü): konuşma
    geçmişi işin henüz söylenmemiş cevabını göstermez (`_history_part`)."""
    parts = []
    for part in ((lambda: _history_part(job_running=True)) if job_running else _history_part, _said_part, _work_part,
                 _screen_part, _activity_part, _self_part, _bond_part):
        try:
            text = str(part() or "").strip()
        except _CTX_ERRORS:
            continue
        if text:
            parts.append(text)
    return ("[ŞU ANKİ BAĞLAM]\n" + "\n".join(parts)) if parts else ""


def _system() -> str:
    return "\n".join(p for p in (_voice_identity(), _mood_now()[1], context_block()) if p)


def speech_system() -> str:
    """Lucy'nin sesli söz kimliği (persona kimliği + sesli mod + duygu + ortak bağlam). Sesli özet (`brain.summarize_
    for_speech`) de bununla konuşur: tek ses (CT1 B1)."""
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


def _call(user_p: str, extra_system: str = "", job_running: bool = False, turns: tuple = ()) -> str:
    """Tek ses: aynı sistem istemi (kimlik + duygu + bağlam); dönen söz biçim temizliğinden geçer. The identity is its
    own first system block (cached); mood and context follow as a second one (they change every call).
    `extra_system`: facts of this call (appended to the changing block). `job_running`: Eray interrupted a running tool
    turn (`context_block`). `turns`: earlier (his words, her line) pairs of the same conversation, sent as real chat
    turns before `user_p`."""
    if not _ds:
        return ""
    kim = _voice_identity(marks=False)   # Eray's marks ride in their own cached segment, not in the 1 h identity prefix
    if not kim:
        return ""
    try:
        from soul import persona

        isaretler = persona.marks_section()
    except ImportError:
        isaretler = ""
    degisen = "\n".join(p for p in (_mood_now()[1], context_block(job_running), extra_system) if p)
    earlier = [{"role": role, "content": text} for q, line in turns
               for role, text in (("user", q), ("assistant", line)) if text]
    try:
        r = _ds.chat.completions.create(
            messages=[{"role": "system", "content": kim}]
            + ([{"role": "system", "content": [{"type": "text", "text": isaretler, "_lucy_cache": "1h"}]}]
               if isaretler else [])
            + ([{"role": "system", "content": degisen}] if degisen else [])
            + earlier
            + [{"role": "user", "content": user_p}],
            temperature=1.0,
            max_tokens=_KACAK_SIGORTA_TOKEN,
        )
        return clean_spoken(_extract_text(r))
    except Exception:
        return ""


class MidLine:
    """What `mid_line_full` got back: her answer (`text`, format-cleaned, her control tags still in it), the served model, an
    estimated price of the call and its wall-clock seconds (the usage ledger holds the real figures)."""

    __slots__ = ("text", "model", "usd", "sec")

    def __init__(self, text: str, model: str = "", usd: float = 0.0, sec: float = 0.0):
        self.text, self.model, self.usd, self.sec = text, model, usd, sec


def _usd_of(resp, model: str) -> float:
    """Estimated price of one answered call from its usage (price table of the gateway; 0.0 when unknown)."""
    try:
        from core.model_policy import price_for

        price = price_for("anthropic", model)
        u = getattr(resp, "usage", None)
        if not price or u is None:
            return 0.0

        def num(name: str) -> float:
            v = u.get(name) if isinstance(u, dict) else getattr(u, name, 0)
            return float(v or 0)

        p_in, p_out, p_hit = price
        pt, ct = num("prompt_tokens"), num("completion_tokens")
        hit = min(num("prompt_cache_hit_tokens"), pt)
        return ((pt - hit) * p_in + hit * p_hit + ct * p_out) / 1_000_000
    except Exception:  # noqa: BLE001 — an estimate for the log line only
        _swallowed()
        return 0.0


def mid_line_full(content, timeout: float | None = None) -> MidLine | None:
    """Her one decision while a spoken line is still running (living speech): the same voice as `_call` (identity block,
    Eray's marks, mood, `context_block`), then ONE user message `content` (a string, or a list of text / `image_url`
    parts: the facts and the two screen frames). Purpose `live` (her speech path). `timeout`: per-call seconds (default
    `canli_soz.timeout_sec`). None when no answer came (no client, error, timeout): the caller changes nothing. An empty
    `text` is an answer too (she wrote nothing)."""
    if not _ds:
        return None
    kim = _voice_identity(marks=False)
    if not kim:
        return None
    try:
        from soul import persona

        isaretler = persona.marks_section()
    except ImportError:
        isaretler = ""
    degisen = "\n".join(p for p in (_mood_now()[1], context_block()) if p)
    client = _ds
    try:
        from core import config
        from core.llm_gateway import GatewayClient

        if isinstance(client, GatewayClient):   # the gateway client takes its timeout at construction
            client = make_client("live", timeout=float(timeout or config.get("canli_soz.timeout_sec", 4.0)))
    except Exception:  # noqa: BLE001 — the client's own timeout then applies
        _swallowed()
    t0 = time.monotonic()
    try:
        r = client.chat.completions.create(
            messages=[{"role": "system", "content": kim}]
            + ([{"role": "system", "content": [{"type": "text", "text": isaretler, "_lucy_cache": "1h"}]}]
               if isaretler else [])
            + ([{"role": "system", "content": degisen}] if degisen else [])
            + [{"role": "user", "content": content}],
            temperature=1.0,
            max_tokens=_KACAK_SIGORTA_TOKEN,
        )
        model = str(getattr(r, "model", "") or "")
        return MidLine(clean_spoken(_extract_text(r)), model, _usd_of(r, model), time.monotonic() - t0)
    except Exception:  # noqa: BLE001 — no answer: the line goes on as it was
        _swallowed()
        return None


def mid_line(content) -> str:
    """`mid_line_full(content).text`; "" when no answer came."""
    got = mid_line_full(content)
    return got.text if got else ""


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


# A word list used to decide here whether a line "claims the job is done" (live test 3b, 2026-11-19: right after an approval
# she said "İşlem tamam... sorunsuz ilerliyor" before the job had started). Removed 2026-12-08 (ADR-043, review A13): a
# line that cannot be judged without reading its words is not judged by words. The TRUTH is given to her instead, as a
# fact in the call itself: the job's real state (`hands_now` / `_composed_answer` blocks of `status_reply`; the not-yet-done
# fact of `_NOT_DONE_FACT` for `forbid_done` events).
_NOT_DONE_FACT = "Durum (gerçek): bu işin kendisi henüz yapılmadı; ortada yapılmış ya da bitmiş bir şey, elinde bir sonuç yok."


def generate_live_reaction(event_context: str, fallback: str = "", cache_key: str = "",
                           forbid_done: bool = False, keep_silent: bool = False) -> str:
    """Olaya o anda modelden doğan tepki. `cache_key` eski çağıranlar için kabul edilir ama kullanılmaz (önceden
    üretilmiş havuz yok: tepki olayın ve ruh halinin o anki halinden doğar).
    forbid_done=True: the event happens BEFORE the job is done (an approval question, an announcement): the call carries that
    as a fact (`_NOT_DONE_FACT`); no word list judges the line afterwards. [SESSIZ] / an empty line is still no line.
    keep_silent=True (C4 izleme): [SESSIZ] cevabı boşa çevrilmeden aynen döner — susarken yazılan `[his: …]` hissi
    çağırana ulaşır; sessizliği çağıran (VoiceGate) uygular. Sessiz cevap tekrar-etme ipucuna girmez."""
    del cache_key
    # Rule 1 (spine v2.1): zero parallel background `live` cloud calls while LiveSpine is active.
    try:
        from core.arac.spine import is_live_spine_active
        if is_live_spine_active():
            return ""
    except (ImportError, AttributeError, RuntimeError):
        pass
    line = _call_single(f"{event_context} {_NOT_DONE_FACT}" if forbid_done else event_context)
    if forbid_done:
        if not line or _SILENT_RE.search(line):
            return ""
        return line if keep_silent else _voiced(line)
    if line and _SILENT_RE.search(line):
        # Model konuşmaya değer bulmadı: boş döndür (çağıran taraf sussun).
        return line if keep_silent else ""
    # No canned line (Lucy: no canned lines, 2026-11-29): `fallback` is ignored; what cannot be generated is not said.
    del fallback
    line = line or ""
    if not keep_silent:   # the C4 watcher reads its own `[his: …]` tag from the raw line
        line = _voiced(line)
    _remember_recent(line)
    return line


_CUT_SENT_RE = re.compile(r"(?<=[.!?])(?<!\.\.)\s+|\n+")   # sentence count only (format work; same cut as the speaker's)


def cut_facts(cut: dict | None, tail=(), heard=(), now_mono: float | None = None, now_wall: float | None = None) -> str:
    """The facts of a barge-in cut, for her choice of what (if anything) to say next (`after_cut`). `cut`: the speaker's
    interrupt record (`remaining` from the cut word on, `spoken_part`, `last_said`, `said_n` clips fully said, `at` wall
    time); `tail`: sentences composed after the cut, never spoken; `heard`: what Eray said meanwhile, oldest first
    (`text`, monotonic `at`, `gloss` = the understanding's reading). Facts only: no menu of moves, no length cap (ADR-073,
    ADR-044); the spoken-medium fact is stated as a fact."""
    cut = cut or {}
    now_mono = time.monotonic() if now_mono is None else now_mono
    now_wall = time.time() if now_wall is None else now_wall
    unsaid = " ".join(p.strip() for p in [str(cut.get("remaining") or "")] + [str(t or "") for t in tail] if p.strip())
    said_n = int(cut.get("said_n") or 0)
    total = said_n + len([p for p in _CUT_SENT_RE.split(unsaid) if p.strip()])
    last_heard = str(cut.get("spoken_part") or cut.get("last_said") or "").strip()

    def _ago(sec: float) -> str:
        sec = max(0.0, float(sec))
        return "az önce" if sec < 1.5 else f"{int(round(sec))} sn önce"

    parts = ["Eray'a sesli bir cevap veriyordun; o araya girince sesin kesildi"
             + (f" ({_ago(now_wall - float(cut['at']))})" if cut.get("at") else "")
             + (f": cevabın {total} cümlesinin {said_n + 1}. cümlesindeydin." if total else ".")]
    boundary = str(cut.get("cut_word") or "").strip()
    if boundary:
        # The speaker estimates this word by elapsed time. It includes the
        # boundary in both fields for replay, without a word-level receipt.
        prefix = str(cut.get("spoken_part") or "").split()
        if prefix and prefix[-1] == boundary and unsaid.split()[:1] == [boundary]:
            prefix.pop()
        if cut.get("last_said"):
            parts.append(f"Oynatıcıda biten son parça «{cut['last_said']}».")
        if prefix:
            parts.append(f"Kesintiden önceki tahmini bölüm «{' '.join(prefix)}».")
        parts.append("Kesilme yeri süreden tahmin edildi. Eray'ın nereye kadar duyduğu bilinmiyor.")
        if unsaid:
            parts.append(f"Tahmini kesilme yerinden itibaren taslağın «{unsaid}».")
    else:
        if last_heard:
            parts.append(f"Kesinti öncesi son parça «{last_heard}».")
        if unsaid:
            parts.append(f"Kalan taslağın «{unsaid}».")
    said = []
    for h in heard or ():
        line = f"«{str(h.get('text') or '').strip()}» ({_ago(now_mono - float(h.get('at') or now_mono))}"
        gloss = str(h.get("gloss") or "").strip()
        said.append(line + (f"; anlaman: {gloss})" if gloss else ")"))
    if said:
        parts.append("Eray'ın o zamandan beri söyledikleri: " + "; ".join(said) + ". Ondan sonra bir şey demedi.")
    parts.append("Şimdi ne söyleyeceğin, ya da bir şey söyleyip söylemeyeceğin senin kararın; taslağı aynen okumak "
                 "zorunda değilsin. Sesle söylenen uzun bir cevap okunmaz, dinlenir: Eray onu göz gezdirip atlayamaz, "
                 "yalnız sözünü keserek durdurabilir. Bir şey söylemeyeceksen yalnız [SESSIZ] yaz.")
    return " ".join(parts)


def after_cut(cut: dict | None, tail=(), heard=()) -> str:
    """Her line after a barge-in cut (2026-12-13 voice harness: "dur bi saniye" mid-answer came back ~11 s later as the
    verbatim rest of the answer in ONE 41 s clip — code had chosen her words). Code gives her the facts (`cut_facts`;
    the screen, her recent lines and the conversation ride in `context_block`); she continues, sums up, asks or lets it go
    in words made now. '' = she says nothing now (or nothing could be made: no canned line)."""
    return generate_live_reaction(cut_facts(cut, tail, heard))


def _untagged(raw: str) -> str:
    """The line without her control tags (format work only; no authority is told: `_note_tags` does that)."""
    from core.mind import will

    text = str(raw or "")
    return will.strip_tags(text) if will.TAG_OPEN_RE.search(text) else text


def _note_tags(raw: str, answers_him: bool = False, holds_him: bool | None = None) -> None:
    """Her control tags in a line that WAS voiced reach the authorities they are for (will / mood / initiative), as on the
    chat reply path (`core/turn/speech._remember_personal`). A line with no tag tells nobody anything.
    `answers_him`: the line is her answer to HIS words (an interjection, `status_reply`). Only such a line can carry her
    stance on his proposal (`[tavir:]`, `[teklif:]`: `will.note_reply` writes it to the proposal in negotiation, or parks it
    beside the proposal that is about to be negotiated). A reaction to an EVENT (a scene, a tool result, a notification:
    its context may hold content the system or the world wrote, security review 2026-12-08 #10) is not an answer to his
    proposal, so a stance tag in it is never routed to his request; her mood mark (`[sitem:]`) and her body tag (`[yuru:]`)
    are her own and still reach their owners.
    `holds_him`: the line answers words that were clearly SAID TO HER (`chat_escape.said_to_her`; review W1 MF2) — her hold
    tags (`[birak:]`, `[tut:]`) apply only then; None = same as `answers_him`. An interjection whose words nobody
    understood, or understood as not hers, is `answers_him` for the stance tags but never for her holds."""
    from core.mind import will

    text = str(raw or "")
    if not will.TAG_OPEN_RE.search(text):
        return
    if answers_him:
        try:
            will.note_reply(text)
        except (OSError, ValueError, TypeError, KeyError):
            _swallowed()
    try:
        from soul import mood

        mood.note_voiced(text)
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
    try:
        from core.mind import initiative

        initiative.note_reply(text)
    except (ImportError, OSError, ValueError, TypeError, KeyError, RuntimeError):
        _swallowed()
    try:   # her holds (`[birak:]` / `[tut:]`): applied only for a line that answers him, in a turn nothing outside entered
        from core.mind import rapport

        rapport.note_reply(text, answers_him=answers_him if holds_him is None else holds_him)
    except (ImportError, OSError, ValueError, TypeError, KeyError, RuntimeError):
        _swallowed()


def _voiced(raw: str) -> str:
    """Her control tags in a spoken line (`[tavir: …]`, `[teklif: …]`, `[sitem: …]`, `[yuru: …]`; the persona and the
    feelings block teach her to write them) are not words: they leave the line (chat panel, memory, speech) and reach the
    authority they are for, as on the chat reply path (`core/turn/speech._remember_personal`). Before 2026-12-08 the live
    path printed them ("[sitem: k719207]", "[tavir: gecistirme]") and nothing read them: her stance and the mark
    "I voiced a grievance" were lost. Returns the line without tags. (Callers whose line may still be dropped unspoken split
    the two halves: `_untagged` now, `_note_tags` when the line is really voiced — `status_reply(commit=False)`.)"""
    _note_tags(raw)
    return _untagged(raw)


class SpokenLine(str):
    """A live line that is made but not yet voiced (`status_reply(commit=False)`): the text, plus what must be written once
    it IS handed to the speaker / printed — her tags to their owners, the repeat-guard memory, the exchange record. A line
    the caller drops (the job finished while it was being made) never commits, so a `[sitem:]` she did not voice is not
    marked as voiced and the repeat guard does not block words she never said. `commit()` runs once."""

    def __new__(cls, text: str, commit=None):
        obj = super().__new__(cls, text)
        obj._commit = commit
        return obj

    def commit(self) -> None:
        fn, self._commit = self._commit, None
        if fn is not None:
            fn()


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


# ---- her hands right now: true facts for the live line (live review 2026-12-08, B3) ----
# Engineering: a `tool_started` with no `tool_finished` older than this belongs to a dead turn, not to a running tool.
_DEAD_TOOL_SEC = 900.0
# Earlier (his words, her line) pairs of interjections; engineering bound (memory), not a behaviour limit.
_EXCHANGES: deque = deque(maxlen=8)


def _secs(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec} sn" if sec < 90 else f"{sec // 60} dk"


def hands_now(now: float | None = None) -> dict:
    """The TRUE state of her hands for the tool turn that is running: the ledger job (`core/mind/commitments`) and that
    turn's own tool events (`core/agent_events`: started / finished). {} when no job is known. Names and times only:
    never a tool's output (what a tool found is the job's result and is not hers to say before the job answers).
    {"task_id", "goal", "since", "open": [(tool, since)], "done": [(tool, at)]}."""
    from core import agent_events
    from core.mind import commitments

    t = time.time() if now is None else now
    jid = commitments.running_id()
    job = commitments.job_item(jid) if jid else None
    if not job or not job.get("task_id"):
        return {}
    tid = str(job["task_id"])
    started: list[list] = []
    done: list[tuple] = []
    first = 0.0
    step: dict = {}
    for ev in agent_events.recent(400, task_id=tid):
        if ev.get("background"):
            continue
        name, at = str(ev.get("name") or ""), float(ev.get("ts") or 0.0)
        if ev.get("kind") == "executor_note":      # the screen hand's own "Yapıldı: …; Sıradaki: …" (core/hands/executor.py)
            first = first or at
            step = {"note": str(ev.get("note") or ""), "window": str(ev.get("window") or ""), "at": at}
            continue
        if ev.get("kind") == "tool_started":
            first = first or at
            started.append([name, at])
        elif ev.get("kind") == "tool_finished":
            first = first or at
            for i, (n, _at) in enumerate(started):
                if n == name:
                    del started[i]
                    break
            done.append((name, at))
    return {"task_id": tid, "goal": " ".join(str(job.get("ana") or job.get("goal") or "").split())[:100],
            "since": first or float(job.get("updated") or t),
            "open": [(n, at) for n, at in started if t - at < _DEAD_TOOL_SEC], "done": done[-3:],
            "step": step if (step and t - step["at"] < _DEAD_TOOL_SEC) else {}}


def _running_task_id() -> str:
    """Task id of the running ledger job ("" = none): the key the turn's own state is kept under."""
    from core.mind import commitments

    jid = commitments.running_id()
    job = commitments.job_item(jid) if jid else None
    return str((job or {}).get("task_id") or "")


def _composed_answer(tid: str = "") -> str:
    """The FINAL answer of the running tool turn, once the brain has composed it and before the turn closes ("" = not yet).
    A real state the brain marks (`core.turn.lane.mark_answer_composed`), not a guess from the shape of the history: after a
    `need_hands` escape the history also holds the line she SPOKE before the escape (an assistant row right after his
    message), which looked like "the answer is written" (live review 2026-12-08, M1)."""
    from core.turn import lane

    return lane.composed_answer(tid or _running_task_id())


def _answer_composed(tid: str = "") -> bool:
    """The running turn already wrote its final answer (saved to the history) but has not spoken it."""
    return bool(_composed_answer(tid))


def _hands_block(hands: dict, label_hint: str = "", now: float | None = None) -> str:
    """The facts of the running job as the live line's prompt block. `label_hint`: the brain's human-language status when
    the event stream knows nothing (typed path, a turn without ledger job)."""
    from core.turn import activity_label

    t = time.time() if now is None else now
    if not hands and not label_hint:
        return ""
    lines = ["[ELLERİN ŞU AN — gerçek durum, bundan fazlasını bilmiyorsun]"]
    if hands:
        lines.append(f"- Eray'ın «{hands['goal']}» isteği için bir işin sürüyor ({_secs(t - hands['since'])} önce başladı).")
        if hands["open"]:
            lines.append("- Şu an çalışan araç: " + ", ".join(
                f"{activity_label.noun(n)} ({_secs(t - at)} önce başladı)" for n, at in hands["open"]) + ".")
        else:
            lines.append("- Şu an hiçbir araç çalıştırmıyorsun.")
        if hands.get("step") and hands["step"].get("note"):
            w = hands["step"].get("window")
            lines.append("- Ekran elinin şu anki adımı" + (f" («{w}» penceresinde)" if w else "") + f": {hands['step']['note']}")
        if hands["done"]:
            lines.append("- Çağrısı biten araçlar (başarı kanıtı değil): " + ", ".join(
                f"{activity_label.noun(n)} ({_secs(t - at)} önce)" for n, at in hands["done"]) + ".")
    else:
        lines.append(f"- Şu an yaptığın: {label_hint}.")
    if _answer_composed(str(hands.get("task_id") or "") if hands else ""):
        lines.append("- Bu işin cevabını yazdın; Eray'a birazdan sesli söylenecek. İşin konusuna dair bir soru gelirse "
                     "cevabı o; söyleyecek yeni bir şeyin yoksa yalnız [SESSIZ] yazabilirsin.")
    else:
        lines.append("- Bu işin cevabı henüz hazır değil; işin bulgularını görmüyorsun (araç çıktısı sende yok), yani "
                     "elinde söyleyebileceğin bir bulgu yok. İşin konusuna dair soruyu tahminle cevaplamazsın, sonucu iş "
                     "bitince söylersin.")
    return "\n".join(lines)


def _hands_label(hands: dict) -> str:
    """Human-language name of the tool that is running right now ("" when none): the only true "Şu an …"."""
    from core.turn import activity_label

    return activity_label.label(hands["open"][0][0]) if hands and hands.get("open") else ""


def _interruption_facts() -> str:
    """The situation of this call as a fact. The medium (she is heard, not read: the closing line of `_voice_identity`)
    and the transcription fact (his words arrive through speech recognition; her name gets mangled: `self_knowledge.
    facts` via `_self_part`) come from the shared sources, the same ones the chat brain reads."""
    try:
        from soul import persona

        user = persona.user_name()
    except (ImportError, OSError, ValueError, AttributeError):
        user = "Eray"
    return (f"[ARAYA GİRME]\n- {user} sen bir işin ortasındayken konuştu; son mesaj onun sözü. Cevabın aynı sohbetin "
            "devamıdır: ona doğrudan, «sen» diyerek.")



def status_reply(question: str, status: str, commit: bool = True, anlam_box=None) -> str:
    """Eray bir araç turu sürerken araya girdi: aynı ses (persona, sohbet, ruh hali, verdiği sözler) + elinin GERÇEK
    durumu (`hands_now`: hangi araç, ne zamandır; araç çıktısı yok) ile cevap. Sözü olduğu gibi son mesajdır (üçüncü
    şahıs anlatı değil); işin bitip bitmediği istemde GERÇEK durum olarak durur (`_hands_block`: cevap yazıldı mı, bulgu
    yok mu). Duraklamada kanıtsız işlem iddiaları yerine gerçek durum söylenir. Geçmiş işin henüz söylenmemiş cevabını
    göstermez. Etiketler (`[tavir:]`, `[sitem:]`) söze girmez, sahibine gider (`_voiced`). Model [SESSIZ] derse (iş cevabı
    yazılmışken sunulan seçenek) söz yok. Model hiçbir şey üretemezse tek yedek, yalnız o an gerçekten çalışan araç
    varsa: "Şu an <etkinlik>." (gerçek durum, karakter cümlesi değil).
    Beynin serbest ara metni ("Önce fiyat sitelerini açıyorum…") durum olarak kullanılmaz: yarım bulgu taşıyabilir.
    `commit`: True (default) = old behaviour, a plain string whose side effects (tags to their owners, repeat-guard memory,
    exchange record) are written here. False = a `SpokenLine`: the same text, nothing written yet; the caller calls
    `.commit()` when it really hands the line to the speaker / prints it, and never when it drops the line unspoken
    (`mind/dialog_loop` stale-line branch; live review 2026-12-08, M3).
    `anlam_box`: the understanding of `question` (the interjection's own box). Her hold tags in the line apply only when
    the words were clearly said to her (`chat_escape.said_to_her`: typed text, or an arrived understanding with kime "lucy");
    without a box the spoken words are unverified and her holds are quarantined (review W1 MF2)."""
    q = " ".join(str(question or "").split())
    try:
        hands = hands_now()
    except _CTX_ERRORS:   # a fact source that cannot be read leaves her without that fact, never without a voice
        _swallowed()
        hands = {}
    human, is_label = _humane_status(status)
    hint = human if (is_label and not hands) else ""
    label = _hands_label(hands) or hint
    fallback = f"Şu an {label}." if label else ""
    key = str(hands.get("task_id") or "")
    with _LOCK:
        turns = tuple((a, b) for k, a, b in _EXCHANGES if key and k == key)[-3:]
    avoid = _avoid_suffix().lstrip(" |")
    try:
        block = _hands_block(hands, hint)
    except _CTX_ERRORS:
        _swallowed()
        block = ""
    try:
        reading = _reading_part(q)
    except _CTX_ERRORS:
        _swallowed()
        reading = ""
    try:
        job_q = _job_question_part(q, hands)
    except _CTX_ERRORS:
        _swallowed()
        job_q = ""
    paused = bool(anlam_box and anlam_box.get("paused"))
    if paused:
        fallback = "İşlem duraklatıldı. Devam komutunu bekliyorum."
        block = ("[GERÇEK DURUM] İş duraklatıldı. Çalıştığını, devam ettiğini, "
                 "işin bittiğini ya da iptal edildiğini söyleme.")
        if hands:
            block += f"\nİstek: {hands.get('goal', '')}. Son kayıt: {(hands.get('step') or {}).get('note', '')}"
    update = (anlam_box or {}).get("job_update")
    extra = "\n".join(p for p in (block, job_q, _interruption_facts(), update, reading, avoid) if p)
    line = _call(q, extra, job_running=True, turns=turns) if q else ""
    if paused:
        from core.mind.claims import claims_action
        if claims_action(line):
            line = ""
    tags_of, remember = "", ""   # what a VOICED line writes: her tags (raw), the repeat-guard text
    if line and _SILENT_RE.search(line):
        out = ""   # her own choice to say nothing (offered when the job's answer is already written) is kept
    elif not line:
        out = fallback
    else:
        tags_of, out = line, _untagged(line)
        if out:
            remember = out
        else:
            out = fallback

    def _commit() -> None:
        from core.turn import chat_escape

        _note_tags(tags_of, answers_him=True, holds_him=chat_escape.said_to_her(anlam_box, q, no_box=False))
        if remember:
            _remember_recent(remember)
        if out and key:
            with _LOCK:
                _EXCHANGES.append((key, q, out))

    if commit:
        _commit()
        return out
    return SpokenLine(out, _commit)


def speak_live_event(speaker, event_context: str, fallback: str = "", block: bool = False,
                     cache_key: str = "", interrupt: bool = True, forbid_done: bool = False):
    """Canlı tepki üretip konuşturur.

    interrupt=False: izleme/arka plan tepkisi mevcut konuşmayı bölmez (düşer).
    forbid_done=True: iş henüz sürerken "bitti" iddiası söylenmez.
    """
    t0 = time.time()   # the event moment: what she composes the line from (canli_soz re-checks the screen since then)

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
        try:
            import jarvis_bridge
            jarvis_bridge.send_aside(line)
        except (ImportError, AttributeError, OSError, RuntimeError, ValueError, TypeError):
            _swallowed()
        speaker.speak(line, block=block, interrupt=interrupt, composed_at=t0)
    if block:
        _run()
    else:
        threading.Thread(target=_run, daemon=True).start()
