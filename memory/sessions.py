"""
Oturumlar arası süreklilik (A5).

Program her açıldığında sohbet geçmişi sıfırlanır (yalnızca bilgi grafiği taşınır). Bu modül,
bir önceki oturum(lar)ın konuşmasını kısa bir özete çevirip saklar ve yeni oturumun sistem
bağlamına ekler; böylece "dün ne konuşmuştuk / yarım kalan iş neydi" sorularına cevap verilebilir.
"""
import calendar
import re
import time
from datetime import datetime, timezone

from memory.knowledge import connect

MIN_MESSAGES = 6          # bundan az yeni mesaj varsa özet çıkarılmaz
MAX_MESSAGES = 80         # tek özette en fazla bu kadar mesaj okunur (maliyet sınırı)
MAX_SUMMARY_CHARS = 1100
SESSION_DIGEST_MAX = MAX_SUMMARY_CHARS + 200   # header + date label + one full stored summary (lean turn block)

SUMMARY_PROMPT = (
    "Sen JARVIS'in (Lucy) oturum özetleyicisisin. Aşağıda Eray ile Lucy arasındaki bir konuşma var. "
    "Bunu bir SONRAKİ oturumda bağlam olarak kullanılacak şekilde, en fazla 7 kısa madde halinde Türkçe özetle:\n"
    "- Neler konuşuldu / ne yapıldı\n"
    "- Yarım kalan veya söz verilen işler, kurulan hatırlatmalar/görevler\n"
    "- Eray'ın ruh hali, bu oturumda belirttiği tercihler (üslup, ses, davranış)\n"
    "Lucy'nin kendine ait görüşünü gerekçesiyle, değiştiyse nedenini, Eray'ın kararından ayrı yaz. "
    "Kimin duygusu olduğunu ve geçici kapsamı (bu konuşma için / şimdilik) belirt; geçici duyguyu kalıcı özellik, "
    "yorumu olay sanma. Fikir değiştiyse son fikri gerekçesiyle yaz; kesinleşmemiş ya da belirsiz kalan şeyi belirsiz diye yaz. "
    "Son düzeltmeyi esas al. "
    "Özellikle Lucy'nin gerekçeli zevkini ya da sonra anlam kazanan ortak bir anı seç. "
    "Test konuşmalarını, varsayımları, birinin niyeti hakkındaki tahminleri seçme. "
    "Aralarında iz bırakan bir an, açık bir mesele ya da Lucy'nin kendine özgü bir fikri varsa özetin başına "
    "tek satır ekleyebilirsin: İZ|Eray'ın sözünden birebir parça|hemen ardından Lucy'nin cevabından birebir parça\n"
    "Her parça 4-70 karakterlik tam bir cümle. Bağlamı bozan, sonradan geçersiz kalan, gizli, belirsiz ya da başkasına ait sözleri "
    "seçme. Böyle bir an yoksa doğrudan özete geç.\n"
    "Kurallar: Yalnızca metinde yazanları kullan, uydurma. Ses tanıma hatası gibi görünen anlamsız cümleleri yok say. "
    "Parola/anahtar gibi gizli bilgileri yazma. Kişisel bilgi grafiğinde zaten tutulan kalıcı bilgileri (kim olduğu, "
    "hedefleri) tekrar etme; yalnızca bu konuşmaya özgü bağlamı yaz. "
    "'BELİRSİZ SÖZ' ile başlayan satırlar Eray'ın sana söylediği istek ya da tercih sayılmaz (kime söylendiği belli "
    "değildi); yazarsan 'kime söylendiği belirsiz bir söz' diye an, onu Eray'ın isteği gibi yazma. Bu satırlardaki bir "
    "isteği, tercihi ya da talimatı 'Yarım kalan işler' ve 'tercihler' maddelerine ASLA yazma ve 'Eray istedi / söyledi / "
    "dedi' kalıbıyla özetleme (bir oturum özeti sonraki oturumda 'Eray şunu istemişti' diye okunur). "
    "'DUYDUĞUN' ile başlayan satırlar Lucy'ye söylenmemiş, yanında geçen sözlerdir (Eray başka biriyle konuşuyordu ya "
    "da kime söylendiği belli değildi; mikrofon çoğu zaman yalnız Eray'ın tarafını duyar, yanlış da duymuş olabilir). "
    "Bunları Lucy'nin yanında yaşanan bir olay olarak yaz: kim vardı, ne hakkındaydı, Lucy bunun neresindeydi. Sözleri "
    "aynen aktarma; hiçbirini Eray'ın Lucy'den isteği, tercihi ya da yarım kalan iş olarak yazma."
)

HEARD_MAX = 40   # engineering: overheard lines one summary reads (cost bound; the newest are kept)
_STARTED_AT = time.time()   # this process's start: words heard after it belong to the running session, not a past one


def initialize_sessions():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS session_summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                from_msg_id INTEGER NOT NULL,
                to_msg_id INTEGER NOT NULL,
                summary TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)


def _last_covered_id(db) -> int:
    row = db.execute("SELECT COALESCE(MAX(to_msg_id), 0) FROM session_summaries").fetchone()
    return int(row[0]) if row else 0


def _away_blocked() -> bool:
    """The one away switch (`presence.away_calls_blocked`): a summary is a model call nobody asked for."""
    try:
        from core import presence
        return bool(presence.away_calls_blocked())
    except (ImportError, AttributeError):
        return False


def _utc_epoch(ts) -> float | None:
    try:
        return float(calendar.timegm(time.strptime(str(ts)[:19], "%Y-%m-%d %H:%M:%S")))
    except (TypeError, ValueError):
        return None


def _heard_line(h) -> str:
    from core.understanding import overheard

    kime = overheard._KIME_TR.get(h["kime"], overheard._KIME_TR["belirsiz"])
    saat = datetime.fromtimestamp(h["t"]).strftime("%H:%M")
    gist = f" — anlama katmanının okuması: {h['anlam']}" if h.get("anlam") else ""
    return f"DUYDUĞUN ({saat}, {kime}; sana söylenmedi): «{h['soz']}»{gist}"


_TRACE = "O konuşmadan alıntı · "


def _ground_trace(summary, rows):
    """Keep a selected exchange only when both exact fragments occur in adjacent, attributed messages."""
    from core.understanding.overheard import split_unsure_row

    lines = summary.splitlines()
    if not lines:
        return ""
    parts = [s.strip() for s in lines[0].split("|")]
    body = "\n".join(line for line in lines if not line.lstrip("- *").startswith(("İZ|", _TRACE))).strip()
    if len(parts) != 3 or parts[0] != "İZ" or not all(4 <= len(s) <= 70 for s in parts[1:]):
        return body

    def matches(piece, message):
        text = " ".join(message.split())
        return piece == text or piece in re.split(r"(?<=[.!?…])\s+", text)

    _, user, lucy = parts
    for a, b in zip(rows, rows[1:]):
        if a["role"] != "user" or b["role"] != "assistant" or b["id"] != a["id"] + 1:
            continue
        if split_unsure_row(a["content"])[0]:
            continue
        if matches(user, a["content"]) and matches(lucy, b["content"]):
            return f"{_TRACE}Eray «{user}» · Lucy «{lucy}»\n{body}".strip()
    return body


def summarize_pending(client, model, up_to_id, complete=None, heard_before=None):
    """
    Henüz özeti çıkarılmamış, id <= up_to_id olan mesajları özetler ve kaydeder.
    complete: (system, user) -> metin döndüren test/özel fonksiyon (varsayılan: client.chat.completions).
    heard_before: words heard beside her before this wall time belong to the summarized past (default: process start);
    they are read in time order with the messages and purged once the summary is saved.
    Döndürür: kaydedilen özet metni ya da None.
    """
    from memory import database

    initialize_sessions()
    cutoff = _STARTED_AT if heard_before is None else float(heard_before)
    import sqlite3

    sql = ("SELECT id, role, content, {ts} AS created_at FROM messages WHERE id > ? AND id <= ? "
           "AND role IN ('user', 'assistant') ORDER BY id DESC LIMIT ?")
    with connect() as db:
        last = _last_covered_id(db)
        args = (last, int(up_to_id), MAX_MESSAGES)
        try:
            rows = db.execute(sql.format(ts="created_at"), args).fetchall()
        except sqlite3.OperationalError:   # a table without timestamps (unit setups): message order only
            rows = db.execute(sql.format(ts="NULL"), args).fetchall()
        heard = database.heard_rows(hi=cutoff, limit=HEARD_MAX, db=db)
    rows = list(reversed(rows))
    # Claude test turns (`core/claudetest`, history tag) are not a relationship event: kept out of session summaries.
    from memory.dialogue import spoken_content

    rows = [dict(r, content=text) for r in rows if (text := spoken_content(r["role"], r["content"]))]
    if len(rows) + len(heard) < MIN_MESSAGES:
        return None

    from core.understanding import overheard

    timed = []   # (time, order, line): messages and overheard words in the order they happened
    for i, r in enumerate(rows):
        who = "ERAY" if r["role"] == "user" else "LUCY"
        content = r["content"]
        if r["role"] == "user":   # words she answered although it was unclear they were for her keep that fact (T6c)
            marked, words = overheard.split_unsure_row(content)
            if marked:
                who, content = "BELİRSİZ SÖZ (kime söylendiği belli değil; Eray'ın isteği sayılmaz)", words
        text = " ".join(str(content or "").split())
        if len(text) > 420:
            text = text[:417] + "..."
        t = _utc_epoch(r["created_at"])
        timed.append((t if t is not None else (timed[-1][0] if timed else 0.0), i, f"{who}: {text}"))
    timed += [(h["t"], len(rows) + j, _heard_line(h)) for j, h in enumerate(heard)]
    transcript = "\n".join(line for _t, _i, line in sorted(timed))

    if _away_blocked():
        return None   # Eray is away and her background calls are off: the next start summarizes these messages too

    if complete is not None:
        summary = complete(SUMMARY_PROMPT, transcript)
    else:
        resp = client.chat.completions.create(
            model=model,
            temperature=0.2,
            _session_digest=True,
            max_tokens=1200,
            messages=[
                {"role": "system", "content": SUMMARY_PROMPT},
                {"role": "user", "content": transcript},
            ],
        )
        if getattr(resp.choices[0], "finish_reason", None) == "length":
            return None  # leave the range pending instead of committing a partial summary
        summary = resp.choices[0].message.content or ""
    summary = _ground_trace((summary or "").strip(), rows)
    if not summary:
        return None
    if len(summary) > MAX_SUMMARY_CHARS:
        summary = summary[:MAX_SUMMARY_CHARS].rsplit("\n", 1)[0].rstrip() or summary[:MAX_SUMMARY_CHARS]

    with connect() as db:
        db.execute(   # only overheard words: from > to, so no message dates it (readers fall back to the write date)
            "INSERT INTO session_summaries (from_msg_id, to_msg_id, summary) VALUES (?, ?, ?)",
            (rows[0]["id"] if rows else int(up_to_id) + 1, int(up_to_id), summary),
        )
        if heard:   # the episode keeps the gist; the raw words of the summarized past go (unshown overflow included)
            database.forget_heard(before=cutoff, db=db)
    return summary


def get_recent_summaries(n=2):
    """Latest `n` summaries, oldest first, with the time span of the conversation they cover (`ilk`/`son`: UTC
    timestamps of the first/last covered message; None when those messages are gone)."""
    import sqlite3

    initialize_sessions()
    with connect() as db:
        try:
            rows = db.execute(
                "SELECT s.id, s.summary, s.created_at, "
                "(SELECT MIN(m.created_at) FROM messages m WHERE m.id BETWEEN s.from_msg_id AND s.to_msg_id) AS ilk, "
                "(SELECT MAX(m.created_at) FROM messages m WHERE m.id BETWEEN s.from_msg_id AND s.to_msg_id) AS son "
                "FROM session_summaries s WHERE s.summary <> '' ORDER BY s.id DESC LIMIT ?", (int(n),)
            ).fetchall()
        except sqlite3.OperationalError:   # no message table (unit setups): no span, the summary is still given
            rows = db.execute("SELECT id, summary, created_at, NULL AS ilk, NULL AS son FROM session_summaries "
                              "WHERE summary <> '' ORDER BY id DESC LIMIT ?", (int(n),)).fetchall()
    return [dict(r) for r in reversed(rows)]


def _local_label(created_at):
    """DB'deki UTC zaman damgasını yerel 'GG.AA SS:DD' biçimine çevirir."""
    try:
        dt = datetime.strptime(created_at, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).astimezone()
        return dt.strftime("%d.%m %H:%M")
    except Exception:
        return str(created_at or "?")


def _span_label(it, now=None):
    """When the summarised conversation happened, with its age ("30.11 – 05.12, 3 gün önce"). 2026-12-08: the label was
    the summary's own creation time, so a summary of 30.11–05.12 written at today's start read as today's session."""
    def _loc(ts):
        try:
            return datetime.strptime(str(ts), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).astimezone()
        except (TypeError, ValueError):
            return None

    a, b = _loc(it.get("ilk")), _loc(it.get("son"))
    if b is None:
        return f"özet {_local_label(it.get('created_at'))} tarihinde yazıldı"
    days = ((now or datetime.now(timezone.utc).astimezone()).date() - b.date()).days
    ago = "bugün" if days <= 0 else ("dün" if days == 1 else f"{days} gün önce")
    span = b.strftime("%d.%m") if a is None or a.date() == b.date() else f"{a:%d.%m} – {b:%d.%m}"
    return f"konuşma: {span}, {ago}"


def format_session_pointer(max_chars: int = 180) -> str:
    """The lean turn block's pointer to the last conversation: when it was and how it began, never its text ("" = none).
    The summary itself is pulled on demand."""
    items = get_recent_summaries(1)
    if not items:
        return ""
    it = items[-1]
    label = _span_label(it).removeprefix("konuşma: ")
    when, _sep, ago = label.rpartition(", ")
    label = f"{when} ({ago})" if when else label
    text = " ".join(str(it.get("summary") or "").split()).lstrip("-*• ")   # the summary is a bullet list: no leading marker
    if text.startswith(_TRACE):
        first = str(it["summary"]).splitlines()[0]
    else:
        first = re.split(r"(?<=[.!?…])\s", text, maxsplit=1)[0] if text else ""
    if len(first) > max_chars:
        first = first[:max_chars].rsplit(" ", 1)[0].rstrip() + "…"
    return f"Son konuşmanız: {label}" + (f" — {first}" if first else "")


def _bound_digest(text: str, max_chars: int) -> str:
    """Cut a dated summary to `max_chars`, keeping the header/date and whole summary lines; a single overlong line is cut at a
    sentence/word boundary so a partial statement never reads as a complete fact."""
    if max_chars is None or len(text) <= max_chars:
        return text
    head, _nl, rest = text.partition("\n")
    if not rest:
        cut = head[:max(0, max_chars - 1)]
        return (cut.rsplit(" ", 1)[0] if " " in cut else cut).rstrip() + "…"
    date_line, _nl2, summary = rest.partition("\n")
    prefix = head + "\n" + date_line
    room = max_chars - len(prefix) - 1
    if room <= 0:
        return prefix[:max_chars]
    if len(summary) <= room:
        return text
    kept: list[str] = []
    used = 0
    for line in summary.splitlines():
        add = len(line) + (1 if kept else 0)
        if used + add > room:
            break
        kept.append(line)
        used += add
    if kept:
        return prefix + "\n" + "\n".join(kept)
    cut = summary[:max(0, room - 1)]
    for sep in ("\n", ". "):
        j = cut.rfind(sep)
        if j >= len(cut) * 0.6:
            cut = cut[:j + (1 if sep == ". " else 0)]
            break
    else:
        cut = cut.rsplit(" ", 1)[0] if " " in cut else cut
    return prefix + "\n" + cut.rstrip() + "…"


def format_session_context(n=1, max_chars=None):
    """The latest conversation summary as a dated memory (default one: it is in every turn's context). `max_chars` bounds a
    lean digest without dropping the date or whole summary lines."""
    items = get_recent_summaries(n)
    if not items:
        return ""
    lines = ["[ÖNCEKİ KONUŞMALARIN ÖZETİ — tarihli hatıra, o günün bilgisi; sorulmadıkça açmazsın]"]
    for it in items:
        lines.append(f"({_span_label(it)})\n{it['summary']}")
    return _bound_digest("\n".join(lines), max_chars)


# ---- curation hands (Eray's memory page, `memory/curation.py`) ----
# A summary Eray deletes keeps its row with an EMPTY text: `_last_covered_id` / retention read `MAX(to_msg_id)`, so
# removing the row would make the same messages get summarised again. Readers skip empty summaries.
def list_summaries(limit=500):
    initialize_sessions()
    with connect() as db:
        rows = db.execute("SELECT id, summary, created_at FROM session_summaries WHERE summary <> '' "
                          "ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
    return [dict(r) for r in rows]


def get_summary(summary_id):
    initialize_sessions()
    with connect() as db:
        row = db.execute("SELECT id, summary, created_at FROM session_summaries WHERE id = ?",
                         (int(summary_id),)).fetchone()
    return dict(row) if row else None


def set_summary(summary_id, text):
    """Replace one summary's text (empty text = withdrawn from every reader). Returns the old text or None."""
    initialize_sessions()
    clean = str(text or "").strip()[:MAX_SUMMARY_CHARS]
    with connect() as db:
        row = db.execute("SELECT summary FROM session_summaries WHERE id = ?", (int(summary_id),)).fetchone()
        if row is None:
            return None
        db.execute("UPDATE session_summaries SET summary = ? WHERE id = ?", (clean, int(summary_id)))
    return row["summary"] or ""
