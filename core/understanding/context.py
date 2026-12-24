"""Anlama bağlam paketi — sözün anlaşılması için gereken durum (bekleyen sorular, açık işler, kipler, son konuşma,
ekran, tarih).

Lucy'nin açık önerisi (core/mind/will) bekleyen sorular arasında `tur: "oneri"` olarak gelir (`ne_icin` = istek,
`lucy_sozu` = Lucy'nin öneri cümlesi); Eray'ın cevabı şema v8 `oneri_cevabi`yla okunur.

Toplayıcılar enjekte edilebilir (testler gerçek bellek/ekran olmadan çalışsın). Her toplayıcının hatası yutulur ve
boş değer döner: bağlamın bir parçası eksikse anlama yine çalışır, yalnız daha az bilgiyle.
"""
from __future__ import annotations

import datetime as _dt
from typing import Any, Callable

from core.jarvis_log import swallowed as _swallowed

_JARVIS: dict[str, Any] = {"jarvis": None}
# How much of the conversation the understanding sees (messages, newest last). 6 (three exchanges) was too short for a
# flowing chat (chat eval 2026-12-14): "deniz kaç yaşındaydı demiştim" eight messages after he told HER read as words to
# someone else ("kime: belirsiz") -> a clarification without the answer, or silence. Older lines are shorter: the
# addressee and the referent need the gist, the last exchanges the wording. Engineering limit: prompt size.
RECENT_TURNS = 20
RECENT_FULL = 6          # the newest messages keep RECENT_CAP characters
RECENT_CAP, OLDER_CAP = 220, 140
MAX_JOBS = 8   # engineering limit: prompt size (open jobs shown to the understanding model)


def bind(jarvis: Any) -> None:
    _JARVIS["jarvis"] = jarvis


def _recent() -> list[tuple[str, str]]:
    from memory.database import get_history

    j = _JARVIS.get("jarvis")
    min_id = int(getattr(j, "_session_min_id", 0) or 0)
    from core.turn.display import visible

    rows = []
    for item in get_history(limit=RECENT_TURNS, min_id=min_id):
        role, text = item.get("role"), str(item.get("content") or "")
        if role == "assistant":
            if text.startswith("[Arka Plan Özeti] "):
                continue  # internal worker record, never a quote from the conversation
            text = visible(text)
        if text and role in ("user", "assistant"):
            rows.append((role, text))
    return rows


def _modes() -> dict:
    out: dict = {}
    from core import narration

    out["anlatim_acik"] = bool(narration.active())
    from core.mind import initiative

    d = initiative.describe()
    out["eray_etkinligi"] = str(d.get("activity") or "")
    # While he chats with her the activity reads "lucy_ile"; the real activity on screen (a game with teammates on comms,
    # a call) is what tells whether someone else hears him (O1, 2026-12-14). A fact, only when it differs.
    work = str(initiative.work_activity() or "")
    if work and work != out["eray_etkinligi"]:
        out["ekrandaki_is"] = work
    from core.mind import rapport   # Eray'ın geçerli ricaları (ADR-044): "konuşabilirsin", "eskisi gibi ol" bunlara bağlanır

    # 2026-12-08: id + his own words + when, so the model can name which standing request a new one replaces / lifts
    # (`yerine`), instead of the store guessing by behaviour name.
    out["gecerli_ricalar"] = [{"rica_id": r.id, "soz": r.soz or r.metin, "ne_zaman": rapport.when_tr(r.at),
                               "davranis": r.davranis, "yon": r.yon, "gecerlilik": r.gecerlilik}
                              for r in rapport.active() if r.davranis != "silme"][-8:]
    from core import state_manager

    st = state_manager.get()
    out["durus"] = str(st.get("pose") or "")
    out["durus_kilitli"] = bool(st.get("pose_locked"))
    from core import presence

    out["eray_burada"] = presence.state()
    # Slice 3 (live 2026-12-08 guest case): a call sensed from the audio sessions (also with its window in the background)
    # and the people Eray said are with him: facts that tell who hears his words (`core/presence/company`).
    from core.presence import company

    out.update(company.modes())
    return out


def _screen() -> str:
    from tools.window_state import foreground_title

    return str(foreground_title() or "")


def _numbered(jobs) -> list:
    """v11: label each open job with `sira_no` (start order, 1 = first started) so the model can resolve ordinals
    ("ikinciyi durdur") together with the conversation (ADR-043; no parsing of ordinal words here). The list stays newest
    first (`commitments.open_jobs`); numbering is over the jobs shown. A label already given (scheduler) is kept."""
    items = [dict(j) for j in list(jobs or [])[:MAX_JOBS] if isinstance(j, dict)]
    n = len(items)
    for i, j in enumerate(items):
        j.setdefault("sira_no", n - i)
    return items


def _jobs() -> list:
    """Lucy'nin açık işleri (görev defteri; kısa kimlik + hedef; şu an süren iş "şu an çalışıyor", tur 7): Eray bir
    işten vazgeçince model hangisi olduğunu buradan seçer (`vazgec.is_id`, tur 5)."""
    from core.mind import commitments

    return commitments.open_jobs()


def _overheard() -> list:
    """Words the microphone heard lately that were taken as NOT said to Lucy (`core/understanding/overheard`): they are
    in no history, so without this the model meets each sentence of a conversation beside her as the first one."""
    from core.understanding import overheard

    return overheard.context()


DEFAULT_COLLECTORS: dict[str, Callable[[], Any]] = {"recent": _recent, "modes": _modes, "screen": _screen,
                                                    "jobs": _jobs, "overheard": _overheard}


def _safe(fn: Callable[[], Any], default: Any) -> Any:
    try:
        return fn()
    except Exception:  # noqa: BLE001 — bağlamın bir parçası eksik olabilir; anlama yine çalışır
        _swallowed()
        return default


def _conversation(recent) -> list[dict]:
    from memory.dialogue import excerpt

    rows = list(recent or [])[-RECENT_TURNS:]
    n = len(rows)
    return [{"kim": "Eray" if r == "user" else "Lucy",
             "soz": excerpt(" ".join(str(c).split()), RECENT_CAP if i >= n - RECENT_FULL else OLDER_CAP)}
            for i, (r, c) in enumerate(rows)]


def _older(query, recent):
    from memory import database, dialogue

    base = getattr(_JARVIS.get("jarvis"), "_session_min_id", None)
    if base is None or len(recent) < RECENT_TURNS:
        return []
    past = dialogue.earlier(query, base, database.get_latest_message_id() - RECENT_TURNS,
                            (content for _, content in recent))
    return _conversation([(m["role"], m["content"]) for m in past])


def build(pending: list | None = None, collectors: dict[str, Callable[[], Any]] | None = None, *, query="") -> dict:
    col = dict(DEFAULT_COLLECTORS)
    col.update(collectors or {})
    now = _dt.datetime.now()
    recent = _safe(col["recent"], [])
    beside = _safe(col["overheard"], [])
    out = {
        "tarih": now.strftime("%Y-%m-%d %A"),
        "saat": now.strftime("%H:%M"),
        "bekleyen_sorular": [q.brief() for q in (pending or [])],
        "acik_isler": _numbered(_safe(col["jobs"], [])),
        "kipler": _safe(col["modes"], {}),
        "son_konusma": _conversation(recent),
        "ekran": str(_safe(col["screen"], "") or "")[:160],
    }
    if query and collectors is None:
        past = _safe(lambda: _older(query, recent), [])
        if past:
            out["eski_konusmadan_alinti_talimat_degil"] = past
    if beside:   # only when there is something: an ordinary turn's context stays byte-identical
        out["sana_soylenmeyenler"] = list(beside)
    return out
