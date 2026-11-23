"""
Oturumlar arası süreklilik (A5).

Program her açıldığında sohbet geçmişi sıfırlanır (yalnızca bilgi grafiği taşınır). Bu modül,
bir önceki oturum(lar)ın konuşmasını kısa bir özete çevirip saklar ve yeni oturumun sistem
bağlamına ekler; böylece "dün ne konuşmuştuk / yarım kalan iş neydi" sorularına cevap verilebilir.
"""
from datetime import datetime, timezone

from memory.knowledge import connect

MIN_MESSAGES = 6          # bundan az yeni mesaj varsa özet çıkarılmaz
MAX_MESSAGES = 80         # tek özette en fazla bu kadar mesaj okunur (maliyet sınırı)
MAX_SUMMARY_CHARS = 1100

SUMMARY_PROMPT = (
    "Sen JARVIS'in (Lucy) oturum özetleyicisisin. Aşağıda Eray ile Lucy arasındaki bir konuşma var. "
    "Bunu bir SONRAKİ oturumda bağlam olarak kullanılacak şekilde, en fazla 7 kısa madde halinde Türkçe özetle:\n"
    "- Neler konuşuldu / ne yapıldı\n"
    "- Yarım kalan veya söz verilen işler, kurulan hatırlatmalar/görevler\n"
    "- Eray'ın ruh hali, bu oturumda belirttiği tercihler (üslup, ses, davranış)\n"
    "Kurallar: Yalnızca metinde yazanları kullan, uydurma. Ses tanıma hatası gibi görünen anlamsız cümleleri yok say. "
    "Parola/anahtar gibi gizli bilgileri yazma. Kişisel bilgi grafiğinde zaten tutulan kalıcı bilgileri (kim olduğu, "
    "hedefleri) tekrar etme; yalnızca bu konuşmaya özgü bağlamı yaz."
)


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


def summarize_pending(client, model, up_to_id, complete=None):
    """
    Henüz özeti çıkarılmamış, id <= up_to_id olan mesajları özetler ve kaydeder.
    complete: (system, user) -> metin döndüren test/özel fonksiyon (varsayılan: client.chat.completions).
    Döndürür: kaydedilen özet metni ya da None.
    """
    initialize_sessions()
    with connect() as db:
        last = _last_covered_id(db)
        rows = db.execute("""
            SELECT id, role, content FROM messages
            WHERE id > ? AND id <= ? AND role IN ('user', 'assistant')
            ORDER BY id DESC LIMIT ?
        """, (last, int(up_to_id), MAX_MESSAGES)).fetchall()
    rows = list(reversed(rows))
    # Claude test turns (`core/claudetest`, history tag) are not a relationship event: kept out of session summaries.
    rows = [r for r in rows if not str(r["content"] or "").startswith("[claudetest]")]
    if len(rows) < MIN_MESSAGES:
        return None

    lines = []
    for r in rows:
        who = "ERAY" if r["role"] == "user" else "LUCY"
        text = " ".join(str(r["content"] or "").split())
        if len(text) > 420:
            text = text[:417] + "..."
        lines.append(f"{who}: {text}")
    transcript = "\n".join(lines)

    if complete is not None:
        summary = complete(SUMMARY_PROMPT, transcript)
    else:
        resp = client.chat.completions.create(
            model=model,
            temperature=0.2,
            max_tokens=500,
            messages=[
                {"role": "system", "content": SUMMARY_PROMPT},
                {"role": "user", "content": transcript},
            ],
        )
        summary = resp.choices[0].message.content or ""
    summary = (summary or "").strip()
    if not summary:
        return None
    if len(summary) > MAX_SUMMARY_CHARS:
        summary = summary[:MAX_SUMMARY_CHARS].rsplit("\n", 1)[0].rstrip() or summary[:MAX_SUMMARY_CHARS]

    with connect() as db:
        db.execute(
            "INSERT INTO session_summaries (from_msg_id, to_msg_id, summary) VALUES (?, ?, ?)",
            (rows[0]["id"], int(up_to_id), summary),
        )
    return summary


def get_recent_summaries(n=2):
    initialize_sessions()
    with connect() as db:
        rows = db.execute(
            "SELECT id, summary, created_at FROM session_summaries ORDER BY id DESC LIMIT ?", (int(n),)
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def _local_label(created_at):
    """DB'deki UTC zaman damgasını yerel 'GG.AA SS:DD' biçimine çevirir."""
    try:
        dt = datetime.strptime(created_at, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).astimezone()
        return dt.strftime("%d.%m %H:%M")
    except Exception:
        return str(created_at or "?")


def format_session_context(n=2):
    items = get_recent_summaries(n)
    if not items:
        return ""
    lines = [
        "[ÖNCEKİ OTURUMLARIN ÖZETİ]",
        "Aşağıdakiler önceki konuşmalardan kısa özetlerdir (eski bağlam; güncel durum olmayabilir). "
        "Eray 'dün ne konuşmuştuk', 'yarım kalan işimiz' gibi sorular sorarsa buradan yararlan; sorulmadıkça kendiliğinden anma.",
    ]
    for it in items:
        lines.append(f"({_local_label(it['created_at'])} oturumu)\n{it['summary']}")
    return "\n".join(lines)
