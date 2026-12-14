"""Company: who is with Eray (or on his line) right now. The single authority for that fact (lean slice 3).

Facts only (ADR-073): the store keeps what Eray SAID ("Almyra sesli konuşuyor bu arada", "arkadaşım geldi": the
understanding's `yaninda`, grounded in his own words) and what the call sense sees (`perception/call_sense`: a
communication app holds an active audio session). It decides nothing; the understanding reads `kipler.yaninda` /
`kipler.gorusme`, `core/understanding/turn.company()` reads `people()` / the call, the lean `[ORTAM]` block shows
`fact_line()`, and she weighs it (answer, answer short, or stay silent).

A person ends when: Eray says so (`yaninda_bitti`); the call that was on while they were noted goes off (a person on a
"hat" or "oyun" channel; one in the room "oda" stays); no evidence for `STALE_SEC` (engineering bound: a statement is not
true for ever); the process ends (RAM only: the store is never written to disk, a new Lucy session starts without it).
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime

_LOG = logging.getLogger(__name__)

STALE_SEC = 3 * 3600.0       # engineering bound: a person nobody mentioned for hours is probably gone
MAX_PEOPLE = 4               # engineering: prompt size
_LINE_CHANNEL = {"oda": "yanında, odada", "hat": "hattında", "oyun": "oyun sesli sohbetinde"}
_ENDS_WITH_CALL = ("hat", "oyun")


@dataclass
class Person:
    ad: str
    kanal: str
    since: float
    last: float                  # last evidence (his statement, or the call still being on)
    alinti: str = ""
    call_on: bool = False        # a call was sensed while they were here: its end ends them
    key: str = field(default="", repr=False)


_LOCK = threading.Lock()
_PEOPLE: dict[str, Person] = {}


def _key(ad: str) -> str:
    return " ".join(str(ad or "").casefold().split())


def _call_on() -> bool:
    try:
        from perception import call_sense

        return call_sense.current() is not None
    except Exception:   # noqa: BLE001 — a sense that fails says nothing
        _LOG.debug("company: call sense unreadable", exc_info=True)
        return False


def note(anlam, utterance: str, now: float | None = None) -> list[Person]:
    """Record what the understanding read from Eray's words: people he says are with him, and that they are gone.
    Only items grounded in THIS utterance count (`Anlam.company_for`). Returns the people recorded now. Never raises."""
    t = time.time() if now is None else float(now)
    try:
        if anlam is None:
            return []
        on = _call_on()
        added: list[Person] = []
        with _LOCK:
            _expire(t)
            if getattr(anlam, "yaninda_bitti", False):
                _PEOPLE.clear()
            for y in anlam.company_for(utterance):
                k = _key(y.ad)
                if not k:
                    continue
                p = _PEOPLE.get(k)
                if p is None:
                    p = _PEOPLE[k] = Person(ad=y.ad, kanal=y.kanal, since=t, last=t, alinti=y.alinti, key=k)
                else:
                    p.kanal, p.last, p.alinti = y.kanal, t, y.alinti
                p.call_on = p.call_on or on
                added.append(p)
            while len(_PEOPLE) > MAX_PEOPLE:   # the oldest evidence goes first
                _PEOPLE.pop(min(_PEOPLE, key=lambda x: _PEOPLE[x].last))
        return added
    except Exception:   # noqa: BLE001 — the store must never break the understanding turn
        _LOG.debug("company: note failed", exc_info=True)
        return []


def _expire(t: float) -> None:
    for k in [k for k, p in _PEOPLE.items() if t - p.last > STALE_SEC]:
        del _PEOPLE[k]


def people(now: float | None = None) -> list[Person]:
    """Who is with him now (copies, oldest first). Drops the people whose call ended; keeps `call_on` fresh."""
    t = time.time() if now is None else float(now)
    on = _call_on()
    with _LOCK:
        _expire(t)
        for k in list(_PEOPLE):
            p = _PEOPLE[k]
            if p.kanal in _ENDS_WITH_CALL:
                if on:
                    p.call_on, p.last = True, t      # the call itself is evidence they are still here
                elif p.call_on:
                    del _PEOPLE[k]                  # the call that held them is over
        return sorted((Person(**{**p.__dict__}) for p in _PEOPLE.values()), key=lambda p: p.since)


def clear(reason: str = "") -> None:
    with _LOCK:
        _PEOPLE.clear()


def _hm(t: float) -> str:
    return datetime.fromtimestamp(float(t)).strftime("%H:%M")


def call_text() -> str:
    """"Discord (mikrofon açık)" / "" — what the call sense sees, in words."""
    try:
        from perception import call_sense

        c = call_sense.current()
    except Exception:   # noqa: BLE001
        return ""
    if c is None:
        return ""
    return f"{c.app} ({'mikrofon açık' if c.evidence == 'mikrofon' else 'ses akıyor'})"


def modes(now: float | None = None) -> dict:
    """For the understanding context (`kipler`): `gorusme` (the call app, also when its window is in the background) and
    `yaninda` ([{ad, kanal, ne_zaman}]). Keys appear only when there is something to say."""
    out: dict = {}
    c = call_text()
    if c:
        out["gorusme"] = c
    ppl = people(now)
    if ppl:
        out["yaninda"] = [{"ad": p.ad, "kanal": p.kanal, "ne_zaman": _hm(p.since)} for p in ppl]
    return out


def present(now: float | None = None) -> bool:
    """Is someone besides Lucy evidently hearing Eray: a person he named is here, or a call is on."""
    return bool(people(now)) or bool(call_text())


def fact_line(now: float | None = None) -> str:
    """The `[ORTAM]` fact ("" = nothing known). A fact she weighs: it says who may hear him, never what she must do."""
    parts: list[str] = []
    c = call_text()
    if c:
        parts.append(f"bir görüşme sürüyor: {c}; pencere önde olmasa da")
    for p in people(now):
        said = f"; Eray'ın sözü: «{p.alinti}»" if p.alinti else ""
        parts.append(f"Eray'ın söylediğine göre {p.ad} ({_LINE_CHANNEL.get(p.kanal, p.kanal)}, {_hm(p.since)}'den beri{said})")
    if not parts:
        return ""
    return ("- Yanındaki ses: " + "; ".join(parts) + ". Karşıdaki kişinin sesi senin mikrofonuna ulaşmayabilir (yalnız "
            "hoparlöre gidiyor olabilir); Eray'ın söylediği her söz sana olmayabilir. Cevap vermek, kısa karşılık vermek "
            "ya da susmak senin kararın.")


def reset_for_tests() -> None:
    clear()
