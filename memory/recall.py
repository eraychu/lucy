"""Past-days recall (`hatirla` tool): "dün ne yaptık?", "geçen hafta ne konuştuk?" answered from her own records.

One read-only function over the records that exist per day. No model call, nothing is written, nothing is invented:
- conversation rows (`messages`, UTC `created_at`, read as local days);
- session summaries (`session_summaries`; the day a summary tells about is the span of the messages it covers, so once
  retention pruned those messages only its write date is known: labelled "yaklaşık") and emotional memories (`hatiralar`);
- her own life: diary files (`Lucy Günlüğü YYYY-MM-DD.md`, read only; the diary is never a mechanism), the life-loop
  journal (`logs/self_loop.jsonl`) and her own goals;
- work: missions (also `done/`).
The answer is a compact dated digest, one provenance tag per line (which store, when), bounded in size, with a
coverage line per day ("12-08: 3 oturum, 41 söz · 12-09: kayıt yok") so she can say what she does NOT know.
Words that were not clearly said to her (history rows marked `[kime olduğu belirsiz: …]`) are labelled as such and are
never rendered as Eray's request; words heard beside her (`heard_words`, until a summary covers them) are labelled as not
said to her. Output goes through the secret scrubber. Ranking for a topic is the folded token overlap
of `tools/memory_hands` (formatting/search work, not a decision, ADR-043).
"""
from __future__ import annotations

import calendar
import datetime as dt
import json
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

KINDS = ("konusma", "ozet", "kendi_hayati", "isler")
_PRIORITY = ("ozet", "kendi_hayati", "isler", "konusma")   # which kind gets the line budget first
_KIND_TR = {"konusma": "konuşma", "ozet": "özet/hatıra", "kendi_hayati": "kendi hayatı", "isler": "işler"}

MAX_DAYS = 31             # engineering: widest range one call reads
MAX_LINES = 40            # engineering: digest lines (output size)
MAX_OUT = 6000            # engineering: characters returned
LINE_CHARS = 170          # engineering: one quoted record
SUMMARY_CHARS = 330       # engineering: one session summary
SESSION_GAP_S = 1800      # engineering: a pause this long splits two conversations ("oturum") of a day
SCAN_ROWS = 20000         # engineering: rows scanned per store
FILE_CAP = 300_000        # engineering: bytes read of one diary file
MIN_PER_DAY = 3           # engineering: even a busy range shows this many lines per active day

_TUR_TR = {"soyle": "konuştu", "jest": "jest yaptı", "git": "yürüdü", "izle": "birlikte izledi", "is": "kendi işi",
           "not": "defter", "gunluk": "günlük yazdı", "oku": "okudu", "ilgi": "ilgilendi"}
_HEAD_RE = re.compile(r"^##[ \t]+(.+?)[ \t]*$", re.MULTILINE)
_HM_RE = re.compile(r"(\d{1,2}):(\d{2})")


@dataclass
class Paths:
    """Where the file stores are (None = the live resolution). Tests inject temp locations."""
    diary_dir: Path | None = None
    journals: tuple = ()
    missions_dir: Path | None = None


@dataclass
class _Item:
    kind: str
    t: float
    day: dt.date
    tag: str
    text: str
    score: int = 0
    approx: bool = False


class _Cov:
    """What exists per day (counts, whatever the topic) so absence can be told honestly."""

    def __init__(self):
        self.n: dict[dt.date, dict[str, int]] = {}

    def add(self, day: dt.date, key: str, k: int = 1) -> None:
        d = self.n.setdefault(day, {})
        d[key] = d.get(key, 0) + k


# ---------------------------------------------------------------- small helpers
def _clip(s, n: int) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _epoch(day: dt.date) -> float:
    return time.mktime(day.timetuple())


def _utc_str(epoch: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(epoch))


def _from_utc(s) -> float | None:
    try:
        return float(calendar.timegm(time.strptime(str(s)[:19], "%Y-%m-%d %H:%M:%S")))
    except (TypeError, ValueError):
        return None


def _d(day: dt.date) -> str:
    return day.strftime("%m-%d")


def _dhm(t: float) -> str:
    return time.strftime("%m-%d %H:%M", time.localtime(t))


def _local_day(t: float) -> dt.date:
    return dt.date.fromtimestamp(t)


def _spread(items: list) -> list:
    """Order that reads a list evenly: both ends first, then midpoints (so a short quota still covers the span)."""
    n = len(items)
    if n <= 2:
        return list(items)
    order, queue, seen = [0, n - 1], [(0, n - 1)], {0, n - 1}
    while queue:
        a, b = queue.pop(0)
        m = (a + b) // 2
        if m not in seen:
            seen.add(m)
            order.append(m)
        if b - a > 1:
            queue += [(a, m), (m, b)]
    order += [i for i in range(n) if i not in seen]
    return [items[i] for i in order]


def _interleave(lists: list[list]) -> list:
    out, i = [], 0
    while any(i < len(x) for x in lists):
        out += [x[i] for x in lists if i < len(x)]
        i += 1
    return out


def _parse_kinds(turler) -> tuple[tuple[str, ...], str]:
    if turler is None or turler == "" or turler == []:
        return KINDS, ""
    raw = turler if isinstance(turler, (list, tuple)) else str(turler).replace(";", ",").split(",")
    fold = {"konusma": "konusma", "konuşma": "konusma", "konusmalar": "konusma", "ozet": "ozet", "özet": "ozet",
            "ozetler": "ozet", "kendi_hayati": "kendi_hayati", "kendi hayatı": "kendi_hayati", "kendi hayati": "kendi_hayati",
            "kendi_hayatı": "kendi_hayati", "isler": "isler", "işler": "isler", "is": "isler", "iş": "isler"}
    out = []
    for x in raw:
        k = fold.get(" ".join(str(x).split()).casefold())
        if k is None:
            return (), f"HATA: Bilinmeyen tür '{x}'. Geçerli: konusma, ozet, kendi_hayati, isler."
        if k not in out:
            out.append(k)
    return tuple(out), ""


# ---------------------------------------------------------------- readers (each returns items; errors are raised)
def _read_konusma(lo: float, hi: float, tokens, cov: _Cov) -> list[_Item]:
    from core.understanding import overheard
    from memory import database
    from tools import memory_hands as mh

    try:
        with database.connect() as db:
            rows = db.execute("SELECT id, role, content, created_at FROM messages WHERE created_at >= ? AND created_at < ? "
                              "AND role IN ('user', 'assistant') ORDER BY id LIMIT ?",
                              (_utc_str(lo), _utc_str(hi), SCAN_ROWS)).fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc):
            return []
        raise
    from memory.dialogue import spoken_content

    seq: list[tuple[float, str, str]] = []
    for _rid, role, content, ts in rows:
        t = _from_utc(ts)
        content = spoken_content(role, content)
        if t is None or not content:
            continue   # test turns are not a relationship event (same rule as the session summaries)
        seq.append((t, role, str(content or "")))
    by_day: dict[dt.date, list] = {}
    for t, role, content in seq:
        by_day.setdefault(_local_day(t), []).append((t, role, content))
    out: list[_Item] = []
    for day, rs in by_day.items():
        sessions, last = 0, None
        for t, _r, _c in rs:
            if last is None or t - last > SESSION_GAP_S:
                sessions += 1
            last = t
        cov.add(day, "oturum", sessions)
        cov.add(day, "soz", len(rs))
        for t, role, content in rs:
            marked, words = overheard.split_unsure_row(content) if role == "user" else (False, content)
            if marked:
                who = "kime olduğu belirsiz söz, Eray'ın isteği değil"
            else:
                who = "Eray" if role == "user" else "Lucy"
            text = words if marked else content
            score = mh._score(tokens, text) if tokens else 0
            out.append(_Item("konusma", t, day, f"konuşma {_dhm(t)}, {who}",
                             mh._snippet(tokens, text) if tokens else _clip(text, LINE_CHARS), score))
    # Words heard beside her, not said to her (raw rows live until a session summary covers them; 2026-12-13).
    for h in database.heard_rows(lo, hi, limit=SCAN_ROWS):
        t, day = h["t"], _local_day(h["t"])
        cov.add(day, "duyulan")
        kime = overheard._KIME_TR.get(h["kime"], overheard._KIME_TR["belirsiz"])
        text = f"{h['anlam']} («{h['soz']}»)" if h.get("anlam") else h["soz"]
        score = mh._score(tokens, text) if tokens else 0
        out.append(_Item("konusma", t, day, f"duyulan söz {_dhm(t)}, sana söylenmemişti ({kime}); Eray'ın isteği değil",
                         mh._snippet(tokens, text) if tokens else _clip(text, LINE_CHARS), score))
    return out


def _read_ozet(lo: float, hi: float, tokens, cov: _Cov) -> list[_Item]:
    from tools import memory_hands as mh

    out: list[_Item] = []
    try:
        from memory import sessions
        from memory.knowledge import connect

        sessions.initialize_sessions()
        with connect() as db:
            try:
                rows = db.execute(
                    "SELECT s.id, s.summary, s.created_at, "
                    "(SELECT MIN(m.created_at) FROM messages m WHERE m.id BETWEEN s.from_msg_id AND s.to_msg_id) AS ilk, "
                    "(SELECT MAX(m.created_at) FROM messages m WHERE m.id BETWEEN s.from_msg_id AND s.to_msg_id) AS son "
                    "FROM session_summaries s WHERE s.summary <> '' AND s.created_at >= ? ORDER BY s.id LIMIT ?",
                    (_utc_str(lo), SCAN_ROWS)).fetchall()
            except sqlite3.OperationalError:   # no message table (unit setups): write dates only
                rows = db.execute("SELECT id, summary, created_at, NULL AS ilk, NULL AS son FROM session_summaries "
                                  "WHERE summary <> '' AND created_at >= ? ORDER BY id LIMIT ?",
                                  (_utc_str(lo), SCAN_ROWS)).fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        rows = []
    for r in rows:
        a, b = _from_utc(r["ilk"]), _from_utc(r["son"])
        made = _from_utc(r["created_at"])
        if b is not None:   # the conversation it tells about is known
            if b < lo or (a if a is not None else b) >= hi:
                continue
            da, db_ = _local_day(a if a is not None else b), _local_day(b)
            day = min(max(db_, _local_day(lo)), _local_day(hi - 1))
            span = _d(db_) if da == db_ else f"{_d(da)} – {_d(db_)}"
            tag, approx = f"oturum özeti #{r['id']}, konuşma {span}", False
        else:   # only the write date is known (its messages are gone)
            if made is None or not lo <= made < hi:
                continue
            day = _local_day(made)
            tag, approx = (f"oturum özeti #{r['id']}, yaklaşık {_d(day)} (yazıldığı tarih; konuşmanın günü bilinmiyor)",
                           True)
        cov.add(day, "ozet_yaklasik" if approx else "ozet")
        text = " ".join(str(r["summary"]).split())
        score = mh._score(tokens, text) if tokens else 0
        out.append(_Item("ozet", (b if b is not None else made) or lo, day, tag,
                         mh._snippet(tokens, text) if tokens else _clip(text, SUMMARY_CHARS), score, approx))
    try:   # emotional memories (gists written by her own mind; read-only, no recall trace)
        from memory import hatiralar

        for h in hatiralar.since(lo, 500):
            t = float(h["at"])
            if not lo <= t < hi:
                continue
            day = _local_day(t)
            cov.add(day, "hatira")
            score = mh._score(tokens, h["ozet"]) if tokens else 0
            out.append(_Item("ozet", t, day, f"hatıra {str(h['id'])[:8]}, {_dhm(t)}", _clip(h["ozet"], LINE_CHARS), score))
    except (ImportError, sqlite3.Error, OSError, ValueError, TypeError):
        _swallowed()
    return out


def _read_diary(days: list[dt.date], tokens, cov: _Cov, paths: Paths) -> list[_Item]:
    from tools import memory_hands as mh

    base = paths.diary_dir
    if base is None:
        from core import own_space

        base = own_space.diary_dir()
        if base is None:
            raise OSError("kendi alanı kapalı")
    out: list[_Item] = []
    for day in days:
        p = Path(base) / f"Lucy Günlüğü {day.isoformat()}.md"
        try:
            if not p.is_file():
                continue
            with open(p, "rb") as fh:
                raw = fh.read(FILE_CAP).decode("utf-8", errors="replace")
        except OSError:
            _swallowed()
            raise
        heads = list(_HEAD_RE.finditer(raw))
        parts = [(m.group(1), raw[m.end(): heads[i + 1].start() if i + 1 < len(heads) else len(raw)])
                 for i, m in enumerate(heads)] or [("", raw)]
        for head, body in parts:
            text = " ".join(body.split())
            if not text:
                continue
            hm = _HM_RE.search(head)
            t = _epoch(day) + (int(hm.group(1)) * 3600 + int(hm.group(2)) * 60 if hm else 0)
            when = f"{_d(day)} {hm.group(0)}" if hm else _d(day)
            if head.startswith("ertesi gün"):
                when = f"{_d(day)} sayfası, ertesi gün {hm.group(0) if hm else ''} yazıldı".replace("  ", " ")
            cov.add(day, "gunluk")
            score = mh._score(tokens, text) if tokens else 0
            out.append(_Item("kendi_hayati", t, day, f"günlük {when}",
                             mh._snippet(tokens, text) if tokens else _clip(text, LINE_CHARS), score))
    return out


def _journal_paths(paths: Paths) -> list[Path]:
    if paths.journals:
        return [Path(p) for p in paths.journals]
    try:
        from core.mind import self_loop

        base = Path(self_loop.journal_path())
    except (ImportError, AttributeError, OSError):
        from core import data_paths

        base = data_paths.log_dir() / "self_loop.jsonl"
    return [base.with_name(base.name + ".1"), base]


def _read_wishes(lo: float, hi: float, tokens, cov: _Cov) -> list[_Item]:
    from core.mind import will
    from tools import memory_hands as mh

    out = []
    for t, label, text in will.wish_events():
        if lo <= t < hi:
            day = _local_day(t)
            cov.add(day, "istek")
            out.append(_Item("kendi_hayati", t, day, f"{label} {_dhm(t)}", _clip(text, LINE_CHARS),
                             mh._score(tokens, text) if tokens else 0))
    return out


def _read_hayat(lo: float, hi: float, tokens, cov: _Cov, paths: Paths) -> list[_Item]:
    from tools import memory_hands as mh

    out: list[_Item] = []
    for p in _journal_paths(paths):
        if not p.is_file():
            continue
        with open(p, encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                try:
                    j = json.loads(ln)
                except ValueError:
                    continue
                t = j.get("t") if isinstance(j, dict) else None
                if not isinstance(t, (int, float)) or not lo <= t < hi or not j.get("cagri"):
                    continue   # only fresh looks of her life loop are events
                day = _local_day(t)
                kar = j.get("karar") if isinstance(j.get("karar"), dict) else {}
                tur = str(kar.get("tur") or "")
                cov.add(day, "bakis")
                if tur in ("", "hic"):
                    continue
                cov.add(day, "hayat")
                durum = str((j.get("sonuc") or {}).get("durum") or "")
                body = kar.get("soz") or kar.get("neden") or ""
                text = f"{_TUR_TR.get(tur, tur)}: {body}" + (f" (sonuç: {durum})" if durum else "")
                score = mh._score(tokens, text) if tokens else 0
                out.append(_Item("kendi_hayati", float(t), day, f"hayat günlüğü {_dhm(float(t))}", _clip(text, LINE_CHARS),
                                 score))
    return out


def _read_missions(lo: float, hi: float, tokens, cov: _Cov, paths: Paths, want: set) -> list[_Item]:
    from tools import memory_hands as mh

    base = paths.missions_dir
    if base is None:
        from core import data_paths

        base = data_paths.data_dir("JARVIS_MISSIONS_DIR", "missions")
    out: list[_Item] = []
    for sub in ("", "done"):
        d = Path(base) / sub if sub else Path(base)
        if not d.is_dir():
            continue
        for f in d.glob("M*.json"):
            if f.name.count(".") != 1:
                continue   # .v1.bak / .corrupt.bak copies
            try:
                m = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            t = m.get("created") if isinstance(m, dict) else None
            if not isinstance(t, (int, float)) or not lo <= t < hi:
                continue
            own = (m.get("yetki") or {}).get("kaynak") == "lucy_hedefi"
            kind = "kendi_hayati" if own else "isler"
            if kind not in want:
                continue
            day = _local_day(t)
            cov.add(day, "hedef" if own else "is")
            text = f"{m.get('goal') or ''} ({m.get('phase') or '?'})"
            score = mh._score(tokens, text) if tokens else 0
            lab = "kendi hedefi" if own else "iş"
            out.append(_Item(kind, float(t), day, f"{lab} {m.get('id') or f.stem}, {_dhm(float(t))}",
                             _clip(text, LINE_CHARS), score))
    return out


# ---------------------------------------------------------------- the digest
def _coverage_text(c: dict[str, int], topic_hits: int | None) -> str:
    bits = []
    if c.get("soz"):
        bits.append(f"{c.get('oturum', 1)} oturum, {c['soz']} söz")
    if c.get("duyulan"):
        bits.append(f"{c['duyulan']} duyulan söz (sana söylenmemiş)")
    if c.get("ozet"):
        bits.append(f"{c['ozet']} özet")
    if c.get("ozet_yaklasik"):
        bits.append(f"{c['ozet_yaklasik']} özet (tarihi yaklaşık)")
    if c.get("hatira"):
        bits.append(f"{c['hatira']} hatıra")
    if c.get("gunluk"):
        bits.append(f"{c['gunluk']} günlük girdisi")
    if c.get("hayat"):
        bits.append(f"{c['hayat']} hayat kaydı")
    elif c.get("bakis"):
        bits.append(f"{c['bakis']} bakış, hiçbiri eyleme dönmedi")
    if c.get("istek"):
        bits.append(f"{c['istek']} istek kaydı")
    if c.get("hedef"):
        bits.append(f"{c['hedef']} kendi hedefi")
    if c.get("is"):
        bits.append(f"{c['is']} iş")
    if not bits:
        return "kayıt yok"
    tail = "" if topic_hits is None else (f" (konuyla ilgili {topic_hits})" if topic_hits else " (konuyla ilgili yok)")
    return ", ".join(bits) + tail


def recall_period(baslangic: str, bitis: str = "", konu: str = "", turler=None, *, now: float | None = None,
                  paths: Paths | None = None) -> str:
    from core import secret_filter
    from tools import memory_hands as mh

    live_stores = paths is None
    paths = paths or Paths()
    t_now = time.time() if now is None else float(now)
    today = dt.date.fromtimestamp(t_now)
    try:
        a = dt.date.fromisoformat(str(baslangic or "").strip()[:10])
        b = dt.date.fromisoformat(str(bitis or "").strip()[:10]) if str(bitis or "").strip() else a
    except ValueError:
        return "HATA: Tarih YYYY-AA-GG biçiminde verilmedi (baslangic, istersen bitis). Bugünün tarihi bağlamında."
    if b < a:
        return "HATA: bitis, baslangic'tan önce olamaz."
    kinds, err = _parse_kinds(turler)
    if err:
        return err
    if a > today:
        return f"SONUÇ YOK: {a.isoformat()} henüz gelmedi (bugün {today.isoformat()}); o güne ait kayıt olamaz."
    note_future = ""
    if b > today:
        b, note_future = today, f" Aralığın bugünden sonrası ({today.isoformat()}) kesildi: gelecek gün kaydı olmaz."
    if (b - a).days + 1 > MAX_DAYS:
        return f"HATA: En fazla {MAX_DAYS} günlük aralık okunur; aralığı daralt ya da parça parça sor."
    days = [a + dt.timedelta(days=i) for i in range((b - a).days + 1)]
    lo, hi = _epoch(a), _epoch(b + dt.timedelta(days=1))
    q = " ".join(str(konu or "").split())
    tokens = mh._tokens(q) if q else []
    cov, items, errors = _Cov(), [], []
    want = set(kinds)

    def read(name, fn):
        try:
            items.extend(fn())
        except Exception as exc:  # noqa: BLE001 — one unreadable store must not hide the others; named below
            _swallowed()
            errors.append(f"{name} okunamadı ({type(exc).__name__})")

    if "konusma" in want:
        read("konuşma kayıtları", lambda: _read_konusma(lo, hi, tokens, cov))
    if "ozet" in want:
        read("özetler", lambda: _read_ozet(lo, hi, tokens, cov))
    if "kendi_hayati" in want:
        if live_stores:
            read("saklanan tarihli istekler", lambda: _read_wishes(lo, hi, tokens, cov))
        read("günlük", lambda: _read_diary(days, tokens, cov, paths))
        read("hayat günlüğü", lambda: _read_hayat(lo, hi, tokens, cov, paths))
    if want & {"kendi_hayati", "isler"}:
        read("işler", lambda: _read_missions(lo, hi, tokens, cov, paths, want))
    items = [it for it in items if it.kind in want]
    if tokens:
        items = [it for it in items if it.score > 0]

    head = f"{a.isoformat()}" + ("" if a == b else f" – {b.isoformat()}")
    srcs = ", ".join(_KIND_TR[k] for k in kinds)
    hits_by_day = {d: sum(1 for it in items if it.day == d) for d in days}
    cov_line = "KAPSAM: " + " · ".join(
        f"{_d(d)}: {_coverage_text(cov.n.get(d, {}), hits_by_day[d] if tokens and cov.n.get(d) else None)}" for d in days)
    notes = [f"okunamadı: {', '.join(errors)}; bu yüzden o kayıtlar için 'yok' diyemem"] if errors else []
    if note_future:
        notes.append(note_future.strip())
    topic_txt = f" | konu: «{q}»" if q else ""
    if tokens == [] and q:
        notes.append("konu aranabilir sözcük içermiyor; konusuz gösterildi")
    header = f"[GEÇMİŞ KAYITLARI] {head}{topic_txt} | bakılan: {srcs}"
    tail_notes = ("\nNot: " + "; ".join(notes) + ".") if notes else ""
    if not items:
        any_rec = any(cov.n.get(d) for d in days)
        why = (f"kayıtlar var ama «{q}» ile ilgili olan yok" if tokens and any_rec else "bu aralıkta kayıt yok")
        text = f"SONUÇ YOK: {head}: {why} ({srcs}).\n{cov_line}{tail_notes}"
        return secret_filter.redact(text)

    # budget: lines per active day, round-robin over kinds by priority; inside a kind spread (or best topic hits first)
    active = [d for d in days if any(it.day == d for it in items)]
    per_day = max(MIN_PER_DAY, MAX_LINES // max(1, len(active)))
    body: list[str] = []
    skipped = 0
    for d in active:
        mine = [it for it in items if it.day == d]
        by_kind = {}
        for k in _PRIORITY:
            ks = sorted((it for it in mine if it.kind == k), key=lambda it: it.t)
            if tokens:
                ks = sorted(ks, key=lambda it: (-it.score, it.t))
            else:
                ks = _interleave([_spread([x for x in ks if x.tag.split()[0] == g])
                                  for g in dict.fromkeys(x.tag.split()[0] for x in ks)])
            by_kind[k] = ks
        chosen: list[_Item] = []
        while len(chosen) < per_day and any(by_kind.values()):
            for k in _PRIORITY:
                if by_kind[k] and len(chosen) < per_day:
                    chosen.append(by_kind[k].pop(0))
        skipped += sum(len(v) for v in by_kind.values())
        body.append(f"== {_d(d)} ==")
        body += [f"- [{it.tag}] {it.text}" for it in sorted(chosen, key=lambda it: it.t)]
    if skipped:
        notes.append(f"{skipped} kayıt daha var, sığmadı (aralığı ya da konuyu daralt)")
    if any(it.approx for it in items):
        notes.append("'yaklaşık' tarihli özetin anlattığı konuşma yazıldığı günden daha eski olabilir")
    tail_notes = ("\nNot: " + "; ".join(notes) + ".") if notes else ""
    out = "\n".join([header, cov_line] + body) + tail_notes
    if len(out) > MAX_OUT:
        cut = out[:MAX_OUT].rsplit("\n", 1)[0]
        out = cut + "\n… (çıktı kısaltıldı; aralığı ya da konuyu daralt)"
    return secret_filter.redact(out)
