"""Acquaintance book (C6 T1): what Eray did right after Lucy's own lines and decisions, kept as evidence.

Lucy learns Eray from his reactions to her spontaneous lines (vision §8A). This module only KEEPS the evidence; the
boundary evaluation (one model call per meaningful boundary, T3/T4) reads it, turns it into impressions through the
`rapport` API and clears what it evaluated.

- Inputs: `LUCY_SPOKE` (VoiceGate's spontaneous lines; chat replies are answers, not lines Eray reacts to),
  `yasam.karar` (non-verbal decisions Eray can see, with the Y1.5 `deneyim_id`) and `note_eray_turn` (the
  Understanding gate in `mind/turn_control.py`, called after the reply event is set).
- No keyword reading (ADR-043): reactions come from Understanding fields (`tutum`, applied changes, the validated
  proposal answer) and from structure (an Eray turn after a Lucy line). No counters or clocks (ADR-044): flags are
  structural, the evaluation is triggered by boundaries, never by a count.
- Flags: `tepkili` (reacted) = a Lucy line/decision followed by an Eray turn, a silence-close at a boundary
  (`close_unanswered`) or a `sus`; `yuklu` (loaded) = an Eray turn carrying `tutum`, `degisiklikler` or
  `oneri_cevabi`. Everything else is neutral and alone never asks for an evaluation (`has_new_evidence`).
- Privacy (Y1 D15): a meeting (`görüşme`) or a paused Omni records nothing; raw lines are capped; evaluated evidence
  is deleted; nothing here goes to `life_review`, `data/life.json` or the observation log.
- Single writer: this module owns `data/acquaintance.json` (`JARVIS_ACQUAINTANCE_FILE`). It never calls rapport,
  initiative, will or a model while holding its lock (the situation is read before the lock is taken).
- Persistence: appends happen in memory, the file is written by a debounced timer (`core/activity` pattern) with
  `atomic_write_json`. A read error never makes the process read-only and never overwrites the unread file.
- FENCE (T3/T4): a wipe calls `clear_all()` first (bumps `generation()` under `_APPLY_LOCK`); an evaluation applies
  only if the generation it started with is unchanged.
"""
from __future__ import annotations

import copy
import json
import sys
import threading
import time
from pathlib import Path

from core.data_paths import atomic_write_json, data_file
from core.jarvis_log import swallowed as _swallowed

SURUM = 1
TEXT_CAP = 200            # privacy (PRIV): raw line cap
MEDIA_CAP = 80            # engineering: media title cap in a record
BOOK_CHAR_BUDGET = 6000   # engineering: total line text kept for the prompt; oldest dropped first (neutral first)
BOOK_MAX_ITEMS = 120      # engineering: record cap
DEDUPE_WINDOW_SEC = 20.0  # engineering: same utterance re-understood (= core.turn.interruption.REPEAT_WINDOW_SEC)
FLUSH_DELAY_SEC = 1.0     # engineering: debounced save

# LUCY_SPOKE sources that are not spontaneous lines (a chat reply is an answer to Eray, not something he reacts to).
_NOT_SPONTANEOUS = frozenset({"chat"})
# arbiter decision types Eray can see; "soz" arrives as LUCY_SPOKE, "ic"/"hic" have nothing to react to.
_VISIBLE_DECISIONS = frozenset({"beden", "ifade", "el"})
_DONE = frozenset({"yapildi", "basladi"})
# Understanding change types that silence Lucy (catalog membership, not words).
_SUSTURAN = frozenset({"sessizlik", "durdur", "anlatim_kapat"})

FIELDS = ("id", "an", "kim", "kaynak", "etkinlik", "medya", "metin", "uzunluk", "eray_vardi", "sonra_eray_konustu",
          "tepkili", "yuklu", "kapandi", "cevapsiz", "susturuldu", "onceki_lucy", "deneyim_id", "secenek", "tutum",
          "kime", "degisiklikler", "oneri_cevabi", "degerlendiriliyor")
_KIM = ("lucy", "eray")

_LOCK = threading.RLock()        # the book (memory state)
_APPLY_LOCK = threading.Lock()   # FENCE: wipe vs evaluation apply (always taken BEFORE _LOCK)
_WRITE_LOCK = threading.Lock()   # orders file writes (an older snapshot never lands after a newer one)
_S: dict = {"items": [], "next": 1, "gen": 0, "loaded": False, "unread": False, "drop": set(), "wiped": False,
            "pending": None, "timer": None, "path": None, "last_eray": None, "warned": False}


def _path() -> Path:
    return _S["path"] or data_file("JARVIS_ACQUAINTANCE_FILE", "acquaintance.json")


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "tanima", msg[:300], echo_console=False)
    except (ImportError, OSError, ValueError):
        return


# ---------------------------------------------------------------- persistence
def _clean_record(raw) -> dict | None:
    """Known fields only (unknown fields are dropped); a record without id/kim/an is discarded."""
    if not isinstance(raw, dict):
        return None
    rec = {k: raw[k] for k in FIELDS if k in raw}
    if not isinstance(rec.get("id"), str) or rec.get("kim") not in _KIM:
        return None
    try:
        rec["an"] = float(rec["an"])
    except (KeyError, TypeError, ValueError):
        return None
    for k in ("metin", "kaynak", "etkinlik", "medya"):
        if k in rec:
            rec[k] = str(rec[k] or "")[:TEXT_CAP]
    return rec


def _id_num(rid: str) -> int:
    try:
        return int(rid[1:]) if rid[:1] == "k" else 0
    except ValueError:
        return 0


def _load() -> None:
    """Read the file once (caller holds `_LOCK`). A transient read error keeps `loaded` False and retries on the next
    access; until then the file is never overwritten and new records stay in memory (merged on read)."""
    if _S["loaded"]:
        return
    path = _path()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        was_unread = _S["unread"]
        _S.update(loaded=True, unread=False, drop=set(), wiped=False)
        if was_unread and _S["items"]:
            _schedule_save()
        return
    except OSError as exc:
        if not _S["unread"]:
            _log("warning", f"acquaintance file unreadable, will retry ({type(exc).__name__}: {exc})")
        _S["unread"] = True
        _swallowed()
        return
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        _log("warning", "acquaintance file corrupt; the book starts empty (evidence is ephemeral, no backup kept)")
        data = {}
    was_unread, drop, wiped = _S["unread"], set(_S["drop"]), _S["wiped"]
    _S.update(loaded=True, unread=False, drop=set(), wiped=False)
    file_items = [] if wiped else [r for r in map(_clean_record, data.get("kayitlar") or []) if r is not None]
    file_items = [r for r in file_items if r["id"] not in drop]
    try:
        nxt = int(data.get("next") or 1)
    except (TypeError, ValueError):
        nxt = 1
    nxt = max([nxt, *(_id_num(r["id"]) + 1 for r in file_items)])
    mem = _S["items"]
    clash = [r for r in mem if _id_num(r["id"]) < nxt]
    nxt = max([nxt, _S["next"], *(_id_num(r["id"]) + 1 for r in mem)])
    for r in clash:   # records made while the file was unread: an id the file may hold is re-issued past both
        old, r["id"] = r["id"], f"k{nxt}"
        nxt += 1
        for o in mem:
            if o.get("onceki_lucy") == old:
                o["onceki_lucy"] = r["id"]
    _S["next"] = nxt
    _S["items"] = sorted(file_items + mem, key=lambda r: r["an"])
    if was_unread:
        _log("info", "acquaintance file read this time")
        if mem or drop or wiped:
            _schedule_save()


def _snapshot_data() -> dict:
    return {"v": SURUM, "next": _S["next"], "kayitlar": copy.deepcopy(_S["items"])}


def _schedule_save() -> None:
    """Debounced save (caller holds `_LOCK`). Never while the file is unread (it would overwrite unread records)."""
    if _S["unread"]:
        return
    _S["pending"] = _snapshot_data()
    if _S["timer"] is None:
        t = threading.Timer(FLUSH_DELAY_SEC, flush)
        t.daemon = True
        _S["timer"] = t
        t.start()


def flush() -> bool:
    """Write the pending snapshot atomically (timer, exit and tests call it). False on a write error."""
    with _WRITE_LOCK:
        with _LOCK:
            data, _S["pending"] = _S["pending"], None
            _S["timer"] = None
        if data is None:
            return True
        try:
            atomic_write_json(_path(), data, indent=1)
            return True
        except (OSError, TypeError, ValueError) as exc:
            with _LOCK:
                if _S["pending"] is None:
                    _S["pending"] = data   # kept for the next save / exit flush (a wipe must not be lost)
            if not _S["warned"]:
                _S["warned"] = True
                _log("error", f"acquaintance file not written: {type(exc).__name__}: {exc}")
            return False


try:
    import atexit

    atexit.register(flush)
except ImportError:
    pass


# ---------------------------------------------------------------- situation (read OUTSIDE the lock)
def _omni_paused() -> bool:
    """Omni paused (Eray's private moment) → nothing is recorded. Unreadable → counted as paused (privacy first)."""
    mod = sys.modules.get("perception.omni_watch")
    if mod is None:
        return False
    try:
        return bool(mod.status().get("paused"))
    except (AttributeError, TypeError, ValueError, KeyError, RuntimeError, OSError):
        _swallowed()
        return True


def _situation() -> dict:
    """What Eray is doing now: {gizli, etkinlik, medya, eray_vardi}. Reads rapport/initiative/presence, so it is never
    called while holding `_LOCK` (SA). Only modules already loaded are read (Lucy's process has them all): a bus
    event never imports the initiative engine as a side effect."""
    tur, medya, aktivite = "", "", ""
    initiative = sys.modules.get("core.mind.initiative")
    rapport = sys.modules.get("core.mind.rapport")
    try:
        if initiative is not None:
            aktivite = str(initiative.current_activity() or "")
            if rapport is not None:
                sit = rapport.situation()
                tur, medya = str(sit.get("tur") or ""), str(sit.get("medya") or "")
    except (ImportError, AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError):
        _swallowed()
    vardi = True
    presence = sys.modules.get("core.presence")
    try:
        if presence is not None:
            vardi = not presence.is_away()
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
        _swallowed()
    gizli = "görüşme" in (aktivite, tur) or _omni_paused()
    return {"gizli": gizli, "etkinlik": tur, "medya": medya[:MEDIA_CAP], "eray_vardi": vardi}


# ---------------------------------------------------------------- book
def _new_id() -> str:
    rid = f"k{_S['next']}"
    _S["next"] += 1
    return rid


def _neutral(r: dict) -> bool:
    return not (r.get("tepkili") or r.get("yuklu"))


def _trim() -> None:
    """Engineering bounds (caller holds `_LOCK`): oldest neutral records go first, then the oldest; records stamped
    for an in-flight evaluation stay. Ids are never reused (`next` only grows)."""
    items = _S["items"]
    while len(items) > BOOK_MAX_ITEMS or sum(len(r.get("metin") or "") for r in items) > BOOK_CHAR_BUDGET:
        free = [r for r in items if not r.get("degerlendiriliyor")]
        if not free:
            return
        victim = next((r for r in free if _neutral(r)), free[0])
        items.remove(victim)


def _insert(rec: dict) -> None:
    items = _S["items"]
    i = len(items)
    while i > 0 and items[i - 1]["an"] > rec["an"]:
        i -= 1
    items.insert(i, rec)


def note_lucy_line(text: str, source: str, now: float | None = None, *, deneyim_id: str = "",
                   secenek: str = "") -> str | None:
    """A Lucy line (VoiceGate source) or a visible decision (`secenek`). Returns the record id or None (not
    spontaneous, empty, meeting/Omni paused)."""
    source = str(source or "")
    t = " ".join(str(text or "").split())
    if (source in _NOT_SPONTANEOUS and not secenek) or not (t or secenek):
        return None
    ctx = _situation()
    if ctx["gizli"]:
        return None
    an = time.time() if now is None else float(now)
    with _LOCK:
        _load()
        rec = {"id": _new_id(), "an": an, "kim": "lucy", "kaynak": source, "etkinlik": ctx["etkinlik"],
               "medya": ctx["medya"], "metin": t[:TEXT_CAP], "uzunluk": len(t), "eray_vardi": ctx["eray_vardi"],
               "sonra_eray_konustu": False, "tepkili": False, "yuklu": False}
        if deneyim_id:
            rec["deneyim_id"] = str(deneyim_id)[:40]
        if secenek:
            rec["secenek"] = str(secenek)[:80]
        _insert(rec)
        _trim()
        _schedule_save()
        return rec["id"]


def _applied_changes(anlam, applied) -> list[dict]:
    """Changes that were really applied, structured. `apply_changes` labels are `tur` or `tur (ayrinti)`; a `vazgec`
    label carries the closed job's name instead, so it matches by type only."""
    labels = {str(a) for a in (applied or []) if a}
    vazgec = any(a.split(" ", 1)[0] == "vazgec" for a in labels)
    out, seen = [], set()
    for ch in anlam.changes():
        label = ch.tur + (f" ({ch.ayrinti})" if ch.ayrinti else "")
        if not (label in labels or (ch.tur == "vazgec" and vazgec)):
            continue
        key = (ch.tur, ch.davranis, ch.yon)
        if key in seen:
            continue
        seen.add(key)
        d = {"tur": ch.tur}
        if ch.davranis:
            d.update(davranis=ch.davranis, yon=ch.yon, gecerlilik=ch.gecerlilik)
        out.append(d)
    return out


def _proposal(anlam, text: str) -> dict | None:
    """The validated proposal answer (quote on a word boundary, confidence; `Anlam.proposal_answer`)."""
    oc = getattr(anlam, "oneri_cevabi", None)
    if oc is None:
        return None
    ok = anlam.proposal_answer(oc.soru_id, text)
    if ok is None or ok.tur == "ilgisiz":
        return None
    return {"soru_id": str(ok.soru_id)[:40], "tur": str(ok.tur)}


def note_eray_turn(anlam, text: str, applied: list | None = None, heard_at: float | None = None,
                   now: float | None = None) -> str | None:
    """Eray's understood utterance. Recorded only when it is addressed to Lucy (`kime == "lucy"`) or carries a
    Lucy-directed applied change / proposal answer. Marks the unanswered Lucy lines before it as reacted
    (`tepkili`, plus `susturuldu` for a silencing change). The same utterance re-understood (interruption path) merges
    into its first record. Returns the record id or None."""
    if anlam is None:
        return None
    t = " ".join(str(text or "").split())
    degisiklikler = _applied_changes(anlam, applied)
    oneri = _proposal(anlam, t)
    if anlam.kime != "lucy" and not degisiklikler and oneri is None:
        return None
    tutum = ([{"tur": str(x.tur), "siddet": round(float(x.siddet), 2)} for x in anlam.tutum]
             if anlam.kime == "lucy" else [])
    ctx = _situation()
    if ctx["gizli"]:
        return None
    an = float(heard_at if heard_at is not None else (time.time() if now is None else now))
    with _LOCK:
        _load()
        last = _S["last_eray"]
        prev = None
        if last and last[0] == t and abs(an - last[1]) < DEDUPE_WINDOW_SEC:
            prev = next((r for r in _S["items"] if r["id"] == last[2]), None)
        if prev is not None:
            _merge(prev, tutum, degisiklikler, oneri)
            latest = _mark_lucy(prev["an"], degisiklikler, str(prev.get("onceki_lucy") or ""))
            if latest and not prev.get("onceki_lucy"):
                prev["onceki_lucy"] = latest
            _schedule_save()
            return prev["id"]
        rec = {"id": _new_id(), "an": an, "kim": "eray", "kaynak": "konusma", "etkinlik": ctx["etkinlik"],
               "medya": ctx["medya"], "metin": t[:TEXT_CAP], "uzunluk": len(t), "eray_vardi": True,
               "kime": str(anlam.kime), "tutum": tutum, "degisiklikler": degisiklikler,
               "yuklu": bool(tutum or degisiklikler or oneri), "tepkili": False}
        if oneri is not None:
            rec["oneri_cevabi"] = oneri
        onceki = _mark_lucy(an, degisiklikler)
        if onceki:
            rec["onceki_lucy"] = onceki
        _insert(rec)
        _S["last_eray"] = (t, an, rec["id"])
        _trim()
        _schedule_save()
        return rec["id"]


def _merge(prev: dict, tutum: list, degisiklikler: list, oneri: dict | None) -> None:
    if tutum and not prev.get("tutum"):
        prev["tutum"] = tutum
    have = {(d.get("tur"), d.get("davranis"), d.get("yon")) for d in prev.get("degisiklikler") or []}
    extra = [d for d in degisiklikler if (d.get("tur"), d.get("davranis"), d.get("yon")) not in have]
    if extra:
        prev["degisiklikler"] = list(prev.get("degisiklikler") or []) + extra
    if oneri is not None and not prev.get("oneri_cevabi"):
        prev["oneri_cevabi"] = oneri
    prev["yuklu"] = bool(prev.get("tutum") or prev.get("degisiklikler") or prev.get("oneri_cevabi"))


def _mark_lucy(an: float, degisiklikler: list, onceki: str = "") -> str:
    """Lucy lines heard before `an` and not yet answered/closed get the reaction (caller holds `_LOCK`); a silencing
    change marks them `susturuldu` (and `onceki`, the line this utterance already answered, on a merge). Returns the
    latest newly answered Lucy line id or ""."""
    sus = any(d.get("tur") in _SUSTURAN for d in degisiklikler)
    latest = ""
    for r in _S["items"]:
        if r["kim"] != "lucy" or r["an"] > an:
            continue
        if not r.get("kapandi"):
            r.update(sonra_eray_konustu=True, tepkili=True, kapandi=True)
            latest = r["id"]
            if sus:
                r["susturuldu"] = True
        elif sus and onceki and r["id"] == onceki:
            r["susturuldu"] = True
    return latest


def close_unanswered(now: float | None = None) -> list[str]:
    """Boundary (T4): Lucy lines nobody answered are closed. A silence-close while Eray was present is a reaction
    (`tepkili`, `cevapsiz`); while he was away it stays neutral. Returns the closed ids."""
    an = time.time() if now is None else float(now)
    out = []
    with _LOCK:
        _load()
        for r in _S["items"]:
            if r["kim"] == "lucy" and not r.get("kapandi") and r["an"] <= an:
                r.update(kapandi=True, cevapsiz=True, tepkili=bool(r.get("eray_vardi")))
                out.append(r["id"])
        if out:
            _schedule_save()
    return out


def evidence(now: float | None = None) -> list[dict]:
    """Ordered copies of the records for the evaluation prompt (oldest first)."""
    del now   # interface: the order is relative; the evaluation renders no clock times
    with _LOCK:
        _load()
        return copy.deepcopy(_S["items"])


def has_new_evidence() -> bool:
    """True only for a reacted Lucy line or a loaded Eray turn that is not already being evaluated. Neutral turns alone
    never ask for a model call (§19A)."""
    with _LOCK:
        _load()
        return any(not _neutral(r) and not r.get("degerlendiriliyor") for r in _S["items"])


def clear(ids: list[str]) -> None:
    """Delete evaluated records (privacy: evaluated evidence is not kept)."""
    gone = {str(i) for i in ids or []}
    if not gone:
        return
    with _LOCK:
        _load()
        held = {r["id"] for r in _S["items"]}
        _S["items"] = [r for r in _S["items"] if r["id"] not in gone]
        if _S["unread"]:
            _S["drop"] |= gone - held   # only ids the unread file holds; a memory id may clash with a file id
        last = _S["last_eray"]
        if last and last[2] in gone:
            _S["last_eray"] = None
        _schedule_save()


def generation() -> int:
    """FENCE: bumped by every wipe; an evaluation applies only if it is unchanged (checked under `_APPLY_LOCK`)."""
    with _LOCK:
        return _S["gen"]


def clear_all() -> None:
    """FENCE wipe (revert / forget everything, T3/T4 wire the callers): bumps the generation and empties the book now,
    file included. If the file is unreadable now, its records are discarded when it is read."""
    with _APPLY_LOCK:
        with _LOCK:
            _S["gen"] += 1
            _S["items"] = []
            _S["last_eray"] = None
            if not _S["loaded"]:
                _S["wiped"] = True
            _S["pending"] = _snapshot_data()
    flush()


# ---------------------------------------------------------------- bus
def _on_spoke(text: str = "", source: str = "", **_p) -> None:
    note_lucy_line(text, source)


def _on_karar(secenek: str = "", tur: str = "", sonuc: str = "", deneyim_id: str = "", **_p) -> None:
    if tur in _VISIBLE_DECISIONS and sonuc in _DONE and secenek:
        note_lucy_line("", "karar", deneyim_id=deneyim_id, secenek=secenek)


def _bind() -> None:
    try:
        from core import bus

        bus.subscribe(bus.LUCY_SPOKE, _on_spoke, module="acquaintance")
        bus.subscribe(bus.YASAM_KARAR, _on_karar, module="acquaintance")
    except (ImportError, AttributeError, ValueError):
        _swallowed()


_bind()


def reset_for_tests(path: str | None = None) -> None:
    """Tests: fresh book on `path` (file removed), timer cancelled, bus subscriptions restored."""
    with _LOCK:
        t = _S["timer"]
        if t is not None:
            t.cancel()
        _S.update(items=[], next=1, gen=0, loaded=False, unread=False, drop=set(), wiped=False, pending=None,
                  timer=None, path=Path(path) if path else None, last_eray=None, warned=False)
        try:
            _path().unlink()
        except OSError:
            pass
    _bind()
