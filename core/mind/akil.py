"""Aklına gelenler: a few of her own past things in the look of her life loop (2026-12-12, own-time design §7).

A SENSE, not a decider (ADR-073): read-only, no model call, nothing it writes belongs to her. When a pull to drift into
her own thoughts reaches her look (`dalma`, boredom, a walk, a feeling, or Eray away) there is something in it: a
memory, a curiosity she closed, a wish that faded, a grudge, a move of hers. It is weighted RANDOM recall, as it is in a
person: no clock decides when, no quota how often, no menu says what she may do with it, and doing nothing stays as
available as before (ADR-044, ADR-073). Every line is a fact: kind, age, content, one state fact.

Pool (four sources, all read-only; a broken store only removes its own items):
- `hatira`: `memory/hatiralar` memories at or above its own `unutma_esigi` (the rest stay reachable by her `hatirla` hand);
  salience = the memory's own strength `guc`.
- `ilgi`: `interests.past` (closed curiosities, dropped things, shown things the `ilgiler` section no longer lists).
- `istek`: `will.ended` (wishes that faded / were given up / done) and `will.grudges` (strength = its own `guc`).
- `hareket`: `own_moves` (her own moves; a move Eray or an import made is not called hers).
Not in the pool: session summaries (paraphrases that may carry relayed outside text) and notebook pages (`defter`
already lists them). Things she OWNS are no episodic memories: inside their source they are weighted only RELATIVELY
by the memory fade formula (`taban_tau x (1 + duygu_carpani x w^2)`), with no absence threshold.

Draw: stage 1 picks a source uniformly among the non-empty ones, stage 2 an item inside it by salience x cue x trace
(weighted sampling without replacement, in log space: a source with one old item is still drawn as often as any other).
That is only the ORDER of the candidates. Each candidate then surfaces with a probability equal to its trace factor
`1 - exp(-dt / tau)` (never surfaced, or surfaced long ago -> about 1); a rejected one is simply not shown this look and
is not marked surfaced. So a thought that just crossed her mind does not come back for a while, a look where everything
surfaced a moment ago has a short or EMPTY section, and nothing is blocked: the probability recovers continuously
(engineering constant, no persona key, no count, no quota). Cue = stems of the wake detail and her last reason (stem
EQUALITY via `memory.retrieval`; a token in more than half of the pool is dropped, no stop-word list); it only RANKS.
Candidates are taken until the character budget is full or the pool is exhausted; whole lines only.
The trace enters BOTH the order weight and the accept test, so a just-seen item is weighted about p squared: intended.
Provenance: everything here is hers (memories, her own stores) and the section is clean, except a curiosity / thing that
was written on a look carrying outside content (`kirli` on its record): such an item is marked `dis`, and the look that
shows it counts as carrying outside content (`Cekim.dis_metin`). Job wishes show only their code-made head; imported
moves only their id; every text is redacted before it is trimmed; records without a usable time are skipped.
"""
from __future__ import annotations

import math
import random
import sqlite3
import threading
from dataclasses import dataclass
from typing import Any, Callable

from core.jarvis_log import swallowed as _swallowed

BOLUM_SINIRI = 360      # engineering: the section's prompt budget (characters); the draw stops before it, no cut line
SATIR_MAX = 180         # engineering: one line, incl. the "came to mind before" note
IZ_TAU_SN = 3600.0      # engineering: how fast "it just crossed my mind" fades (the natural flow of attention)
_IZ_TABAN = 1e-6        # in the ORDER weight only: a just-surfaced item is ranked low, never impossible to rank
_EN_KISA_SATIR = 50     # a remaining budget below this fits no line
_IZ_MAX = 4000          # engineering: trace entries kept

_GUARD = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, ImportError, RuntimeError,
          sqlite3.Error, ZeroDivisionError, OverflowError)

_LOCK = threading.RLock()
_S: dict = {"iz": {}, "tohum": False, "okuyucular": None}


@dataclass(frozen=True)
class Oge:
    """One thing that may come to mind. `lw` = log of its own salience (only relative inside its source)."""
    key: str
    kaynak: str
    lw: float
    bas: str        # "Bir hatıran (3 gün önce): "
    govde: str      # the content (trimmed first when a line is too long)
    son: str = ""   # one state fact, e.g. " — taslak (saklanmamış)"
    dis: bool = False   # written on a look that carried outside content (her curiosities): the look is then "dirty"


@dataclass(frozen=True)
class Cekim:
    text: str                  # the section text (no header), "" when nothing came to mind
    keys: tuple                # every key she is shown (section + `dal`)
    dal_satir: str = ""        # one line for the wake detail (only when `dal` was asked for)
    dis_metin: str = ""        # the lines of shown items marked `dis` ("" = the draw is clean)


# ---------------------------------------------------------------- small helpers
def _k(s: object, n: int) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:max(0, n - 1)].rstrip() + "…"


def _redact(s: str) -> str:
    try:
        from core import secret_filter

        return secret_filter.redact(s)
    except _GUARD:
        _swallowed("akil redact")
        return ""   # unredactable text is not shown


def _sure(sn: float) -> str:
    try:
        from core import memory_gist

        return memory_gist.duration_tr(sn)
    except _GUARD:
        _swallowed("akil sure")
        return f"{int(max(0.0, sn) // 60)} dk"


def _yas(now: float, t: float) -> str:
    return f"{_sure(max(0.0, now - float(t)))} önce"


def _fade() -> tuple[float, float, float]:
    """(taban_tau_sn, duygu_carpani, unutma_esigi): her memory's own fade parameters (fallbacks when unreadable)."""
    try:
        from memory import hatiralar

        p = hatiralar._params()
        return float(p["taban_tau_sn"]), float(p["duygu_carpani"]), float(p["unutma_esigi"])
    except _GUARD:
        _swallowed("akil fade")
        return 172800.0, 25.0, 0.15


def _lw_owned(age: float, w: float = 0.0) -> float:
    """log of the fade formula for a thing she owns (relative weight inside its source; no threshold)."""
    taban, carpan, _esik = _fade()
    tau = max(1.0, taban * (1.0 + carpan * max(0.0, min(1.0, w)) ** 2))
    return -max(0.0, age) / tau


# ---------------------------------------------------------------- readers: {source: fn(now) -> [Oge]}
def _r(s: object, n: int) -> str:
    """Redact FIRST, then trim (a trimmed key prefix would no longer match the secret filter)."""
    return _k(_redact(" ".join(str(s or "").split())), n)


def _gecerli(t: Any) -> bool:
    """A usable time: a missing / zero / negative one would print "20 000 gün önce"."""
    try:
        return float(t) > 0.0
    except (TypeError, ValueError):
        return False


def _oku_hatira(now: float) -> list[Oge]:
    import json

    from memory import hatiralar

    p = hatiralar._params()
    out: list[Oge] = []
    for r in hatiralar.list_all():
        try:
            if not _gecerli(r["created"]):
                continue
            g = hatiralar._guc(r, now, p)
            if g < p["unutma_esigi"]:
                continue   # below her own forgetting threshold it only comes back when she asks (`hatirla`)
            silik = bool(r["detay_silindi"]) or g ** p["ayrinti_us"] < p["unutma_esigi"]
            try:
                ayr = [] if silik else [str(x) for x in json.loads(r["ayrintilar"])]
            except (ValueError, TypeError):
                ayr = []
            govde = _r(r["ozet"], 120) + (f" — {_r(ayr[0], 60)}" if ayr else "")
            out.append(Oge(f"h:{r['id']}", "hatira", math.log(g), f"Bir hatıran ({_yas(now, r['created'])}): ",
                           govde, " (ayrıntısı silikleşti)" if silik else ""))
        except _GUARD:
            _swallowed("akil hatira")
    return out


def _oku_ilgi(now: float) -> list[Oge]:
    from core.mind import interests

    out: list[Oge] = []
    for r in interests.past(now):
        try:
            if not _gecerli(r["t"]):
                continue
            yas = _yas(now, r["t"])
            ne = _r(r["ne"], 70)
            if r["olay"] == "kapandi":
                bas, govde, son = f"Kapattığın bir merak ({yas}): ", f"«{ne}» — kapatırken: «{_r(r['neden'], 50)}»", ""
                w = 0.0
            elif r["olay"] == "birakildi":
                bas, govde, son = f"Bıraktığın bir şey ({yas}): ", f"«{ne}» — bırakırken: «{_r(r['neden'], 50)}»", ""
                w = 0.0
            else:
                bas, govde = f"Eray'a gösterdiğin bir şey ({yas}): ", f"«{ne}»"
                son = f" — {int(r['kac'])} kez gösterdin" if int(r.get("kac") or 0) > 0 else ""
                w = float(interests.ONEMLER.get(str(r.get("onem") or ""), 0.0))
            out.append(Oge(f"i:{r['id']}", "ilgi", _lw_owned(now - float(r["t"]), w), bas, govde, son,
                           bool(r.get("kirli"))))
        except _GUARD:
            _swallowed("akil ilgi")
    return out


_ISTEK_ETIKET = {"sondu": "Sönen bir isteğin", "vazgecti": "Vazgeçtiğin bir isteğin",
                 "yapildi": "Gerçekleşen bir isteğin"}
_IS_KAYNAGI = "alan:eser"   # `autonomy.KAYNAK`: wishes that became her own jobs (their closing text comes from the task engine)


def _oku_istek(now: float) -> list[Oge]:
    from core.mind import will

    out: list[Oge] = []
    try:
        for r in will.ended(40):
            if not _gecerli(r["son"]):
                continue
            kapanis = str(r.get("kapanis") or "")
            if r.get("kaynak") == _IS_KAYNAGI:
                # The closing text of a job carries what the task engine read (pages): only the code-made head is shown,
                # and the phase head says what state it is in, so the label is neutral.
                ad, kapanis = "Bir isteğin", kapanis.split(":", 1)[0]
            else:
                ad = _ISTEK_ETIKET.get(str(r["durum"]), "Bir isteğin")
            kapanis = _r(kapanis, 60)
            out.append(Oge(f"w:{r['id']}", "istek", _lw_owned(now - float(r["son"])), f"{ad} ({_yas(now, r['son'])}): ",
                           f"«{_r(r['metin'], 90)}»", f" — {kapanis}" if kapanis else ""))
    except _GUARD:
        _swallowed("akil istek")
    try:
        for r in will.grudges(now):
            g = float(r["guc"])
            if g > 0.0 and _gecerli(r["at"]):
                out.append(Oge(f"u:{r['id']}", "istek", math.log(g), f"Bir ukden ({_yas(now, r['at'])}): ",
                               f"«{_r(r['metin'], 100)}»", ""))
    except _GUARD:
        _swallowed("akil ukde")
    return out


def _oku_hareket(now: float) -> list[Oge]:
    from core.mind import own_moves

    out: list[Oge] = []
    kok = own_moves.root()
    for r in own_moves.list():
        try:
            yol = (kok / f"{r['id']}.json") if r.get("kept") else (kok / "_draft" / f"{r['id']}.json")
            t = yol.stat().st_mtime
            if not _gecerli(t):
                continue
            yazar = str(r.get("author") or "")
            # an imported file's own text is outside text: only its id is shown
            kisa = "" if yazar == "import" else _r((r.get("meaning") or {}).get("short"), 60)
            govde = f"«{_r(r['id'], 60)}»" + (f" ({kisa})" if kisa else "")
            yas = _yas(now, t)
            if yazar == "lucy":
                bas = f"Bir hareketin ({yas}): "
            elif yazar == "eray":
                bas = f"Eray'ın yaptığı bir hareket ({yas}): "
            else:
                bas = f"Kitaplığına sonradan eklenmiş bir hareket (senin değil, {yas}): "
            out.append(Oge(f"o:{r['id']}", "hareket", _lw_owned(now - t), bas, govde,
                           " — saklı" if r.get("kept") else " — taslak (saklanmamış)"))
        except _GUARD:
            _swallowed("akil hareket")
    return out


_VARSAYILAN: dict[str, Callable[[float], list]] = {"hatira": _oku_hatira, "ilgi": _oku_ilgi, "istek": _oku_istek,
                                                    "hareket": _oku_hareket}


def havuz(now: float, okuyucular: dict | None = None) -> dict[str, list[Oge]]:
    """{source: items}, non-empty sources only. A reader that fails removes only its own items."""
    kaynaklar = okuyucular if okuyucular is not None else (_S["okuyucular"] or _VARSAYILAN)
    out: dict[str, list[Oge]] = {}
    for ad, fn in kaynaklar.items():
        try:
            items = [o for o in (fn(now) or []) if isinstance(o, Oge)]
        except _GUARD:
            _swallowed(f"akil okuyucu {ad}")
            items = []
        if items:
            out[ad] = items
    return out


# ---------------------------------------------------------------- cue, trace
def _kokler(text: str) -> set[str]:
    """Stems of `text` (stem EQUALITY is the match; a 3-char stem inside a long word is not one)."""
    try:
        from memory import retrieval

        return {retrieval.stem_tr(t) for t in retrieval.tokenize(text) if len(t) >= 3}
    except _GUARD:
        _swallowed("akil kokler")
        return set()


def _ipucu_etkisi(cue: str, items: list[Oge]) -> dict[str, float]:
    """{key: log cue factor}: `1 + log1p(overlap)` of the stems the cue shares with an item. A cue token that is in more
    than half of the pool says nothing about any one item and is dropped."""
    if not str(cue or "").strip() or not items:
        return {}
    c = _kokler(cue)
    if not c:
        return {}
    kokler = {o.key: _kokler(o.bas + o.govde) for o in items}
    c = {t for t in c if sum(1 for ks in kokler.values() if t in ks) * 2 <= len(items)}
    if not c:
        return {}
    return {k: math.log(1.0 + math.log1p(len(c & ks))) for k, ks in kokler.items() if c & ks}


def _iz_olasilik(key: str, now: float, iz: dict) -> float:
    """Probability that a picked candidate surfaces: 1 - exp(-dt / tau); 1 when it never surfaced (or was seeded old)."""
    t = iz.get(key)
    if t is None:
        return 1.0
    return 1.0 - math.exp(-max(0.0, now - float(t)) / IZ_TAU_SN)


def _iz_etkisi(key: str, now: float, iz: dict) -> float:
    return math.log(max(_IZ_TABAN, _iz_olasilik(key, now, iz)))


def iz_yasi(key: str, now: float) -> float | None:
    """Seconds since this item last crossed her mind (this run, or the journal it was seeded from), else None."""
    with _LOCK:
        t = _S["iz"].get(key)
    return None if t is None else max(0.0, float(now) - float(t))


def isle_goruldu(keys, now: float) -> None:
    """Commit: these items were in front of her (call only after her look returned)."""
    with _LOCK:
        for k in keys:
            _S["iz"][str(k)] = float(now)
        if len(_S["iz"]) > _IZ_MAX:
            for k, _t in sorted(_S["iz"].items(), key=lambda kv: kv[1])[:len(_S["iz"]) - _IZ_MAX]:
                del _S["iz"][k]


def tohumlandi() -> bool:
    with _LOCK:
        return bool(_S["tohum"])


def tohumla(kayitlar) -> int:
    """Once per process: `[(t, keys)]` of the life-loop journal's last day (`aklindan`) -> the trace, so a restart does
    not replay what crossed her mind an hour ago. Returns the number of keys seeded."""
    n = 0
    with _LOCK:
        _S["tohum"] = True
        for t, keys in kayitlar or ():
            try:
                for k in keys or ():
                    _S["iz"][str(k)] = max(float(t), _S["iz"].get(str(k), 0.0))
                    n += 1
            except (TypeError, ValueError):
                continue
    return n


# ---------------------------------------------------------------- draw
def _gumbel(rng: random.Random) -> float:
    u = min(max(rng.random(), 1e-12), 1.0 - 1e-12)
    return -math.log(-math.log(u))


def _satir(o: Oge, now: float) -> str:
    """One whole line: kind + age, content, state fact, and «(N dk önce de aklına gelmişti)» when it surfaced before."""
    yas = iz_yasi(o.key, now)
    ek = f" ({_sure(yas)} önce de aklına gelmişti)" if yas is not None else ""
    bos = SATIR_MAX - len(o.bas) - len(o.son) - len(ek) - 1
    govde = _k(o.govde, max(10, bos))
    s = o.bas + govde + o.son
    if not s.endswith((".", "!", "?", "…", ")")):
        s += "."
    return (s + ek).strip()


def cek(now: float, cue: str = "", rng: random.Random | None = None, dal: bool = False,
        okuyucular: dict | None = None) -> Cekim:
    """Draw what crosses her mind now. Read-only; the trace is NOT touched (see `isle_goruldu`). The candidates come in
    the two-stage order; each surfaces with its trace probability (a rejected one is not shown and not marked), until
    the budget is full or the pool is exhausted. `dal`: first draw one accepted item for the wake detail of a `dalma`
    pull (it is not repeated in the section); none accepted -> nothing extra."""
    rng = rng or random.Random()
    havuzu = havuz(now, okuyucular)
    tum = [o for items in havuzu.values() for o in items]
    if not tum:
        return Cekim("", ())
    ipucu = _ipucu_etkisi(cue, tum)
    with _LOCK:
        iz = dict(_S["iz"])
    kuyruk: dict[str, list[Oge]] = {}
    for ad, items in havuzu.items():
        skor = {o.key: o.lw + ipucu.get(o.key, 0.0) + _iz_etkisi(o.key, now, iz) + _gumbel(rng) for o in items}
        kuyruk[ad] = sorted(items, key=lambda o: skor[o.key], reverse=True)

    def sonraki() -> Oge | None:
        if not kuyruk:
            return None
        ad = rng.choice(sorted(kuyruk))
        o = kuyruk[ad].pop(0)
        if not kuyruk[ad]:
            del kuyruk[ad]
        return o

    def alinan() -> Oge | None:
        """The next candidate that actually surfaces (its trace probability); a rejected one is just not shown."""
        while True:
            o = sonraki()
            if o is None or rng.random() < _iz_olasilik(o.key, now, iz):
                return o

    keys: list[str] = []
    dal_satir = ""
    kirli: list[str] = []
    if dal:
        o = alinan()
        if o is not None:
            dal_satir = _satir(o, now)
            keys.append(o.key)
            if o.dis:
                kirli.append(dal_satir)
    satirlar: list[str] = []
    kullanilan = 0
    while kuyruk and BOLUM_SINIRI - kullanilan >= _EN_KISA_SATIR:
        o = alinan()
        if o is None:
            break
        s = _satir(o, now)
        ek = len(s) + (1 if satirlar else 0)
        if kullanilan + ek > BOLUM_SINIRI:
            continue   # does not fit whole: never cut, try a shorter one
        satirlar.append(s)
        keys.append(o.key)
        kullanilan += ek
        if o.dis:
            kirli.append(s)
    return Cekim("\n".join(satirlar), tuple(keys), dal_satir, "\n".join(kirli))


def bolum(now: float, cue: str = "", rng: random.Random | None = None, okuyucular: dict | None = None) -> tuple[str, tuple]:
    """(section text without header, keys) — "" and () when nothing is in the pool (or nothing surfaced)."""
    c = cek(now, cue, rng, False, okuyucular)
    return c.text, c.keys


def dal(now: float, cue: str = "", rng: random.Random | None = None, okuyucular: dict | None = None) -> tuple[str, str]:
    """(one line, its key) — ("", "") when nothing is in the pool (or no candidate surfaced)."""
    c = cek(now, cue, rng, True, okuyucular)
    return c.dal_satir, (c.keys[0] if c.dal_satir and c.keys else "")


# ---------------------------------------------------------------- tests
def install_for_tests(okuyucular: dict | None = None) -> None:
    """Replace the readers ({source: fn(now) -> [Oge]}); None = the real stores."""
    reset_for_tests()
    with _LOCK:
        _S["okuyucular"] = dict(okuyucular) if okuyucular is not None else None


def reset_for_tests() -> None:
    with _LOCK:
        _S["iz"], _S["tohum"], _S["okuyucular"] = {}, False, None
