"""Play session package (design: .superpowers/sdd/2026-12-11-limit-run/PLAY_LOOP_DESIGN.md).

This module is the SINGLE AUTHORITY over play-session state: one session at a time, started by her `play_session` tool
(`core/arac/oyun.py`) on Eray's request, ended by her (`birak` / `stop`) or by a hard limit. Everything else (her
consciousness line, the tool result) reads state from here; nothing keeps a copy.

Light on import (consciousness imports this module): heavy imports happen inside the functions.
Every text returned here is a Turkish FACT line (what is, what was done); none is an order.
"""
from __future__ import annotations

import threading
import time

STOP_JOIN_SEC = 8.0          # engineering: how long `stop` waits for the session thread to close
ENDED_LINE_SEC = 1800.0      # engineering: a finished session's fact line stays in her block this long, then it is stale
_LOCK = threading.RLock()
_S: dict = {"session": None, "last": None, "n": 0}


def current():
    """The running session (a `PlaySession`) or None."""
    with _LOCK:
        s = _S["session"]
        return s if s is not None and s.is_alive() else None


def status() -> dict:
    """{running, session?, last?} (copies)."""
    s = current()
    with _LOCK:
        return {"running": s is not None, "session": s.snapshot() if s is not None else None,
                "last": dict(_S["last"]) if _S["last"] else None}


def _describe(snap: dict) -> str:
    cost = f", harcama ≈ ${snap['cost_usd']:.2f}"
    intent = f"; son niyet: «{snap['intent']}»" if snap.get("intent") else ""
    return (f"«{snap['title']}» ({snap['exe']}), {snap['minutes']} dk, {snap['steps']} adım{cost}, "
            f"durum: {snap['state']}{intent}.")


def status_text() -> str:
    st = status()
    if st["running"]:
        return "Oyun oturumu sürüyor: " + _describe(st["session"])
    last = st["last"]
    if last:
        return last["text"]
    return "Çalışan oyun oturumu yok."


def _on_end(rec: dict) -> None:
    with _LOCK:
        _S["last"] = dict(rec)


def start(window: str, niyet: str, brain, provenance_rec: dict | None = None, *, deps=None) -> str:
    """Start a session on the named window. Returns the result FACTS (what the window is, whether a frame could be taken, her
    notes for this exe, the measured step length, the anti-cheat fact). Refusals are facts too; nothing is started then.
    `deps`: tests only (a `core.play.session.Deps`)."""
    from core import config
    from core.play import frame as fr
    from core.play import notes as play_notes
    from core.play import session as ps

    if not config.get("play.enabled"):
        return "YAPILMADI — oyun oturumu kapalı (play.enabled); oturum başlatılmadı."
    with _LOCK:
        cur = current()
        if cur is not None:
            return "Zaten bir oyun oturumu sürüyor: " + _describe(cur.snapshot())
    from perception import anticheat

    refusal = anticheat.refusal(fresh=True)
    if refusal:
        return refusal + " Oyun oturumu başlatılmadı."
    from core import llm_gateway

    if llm_gateway.brain() != "claude" or not llm_gateway.has_keys("anthropic"):
        return ("YAPILMADI — oyun kararı yalnız Claude'la verilir; beyin Claude değil ya da anahtar yok (llm.brain); "
                "oturum başlatılmadı.")
    spec = str(window or "").strip()
    if not spec:
        return "YAPILMADI — pencere belirtilmedi (window: başlık parçası ya da 0x tutamaç); oturum başlatılmadı."
    from tools import hands

    res = hands.resolve_window(spec)
    if getattr(res, "ambiguous", False):
        return hands.ambiguity_text(res) + " Oturum başlatılmadı."
    win = res.win
    if win is None:
        return f"YAPILMADI — pencere bulunamadı: {spec[:60]}; oturum başlatılmadı."
    if brain is None or not hasattr(brain, "_execute_tool"):
        return "YAPILMADI — girdi elleri bu çağrıdan erişilemiyor (beyin yok); oturum başlatılmadı."

    facts = [f"Pencere: {win.label()}"]
    try:
        mons = fr._default_monitors_of()
        mon = next((m for m in mons if m["index"] == fr.monitor_for(win.rect, mons)), None)
        if mon is not None:
            full = tuple(win.rect) == (mon["left"], mon["top"], mon["right"], mon["bottom"])
            facts.append(f"Monitör {mon['index']}'i {'tamamen kaplıyor (tam ekran)' if full else 'kaplamıyor (pencereli)'}.")
    except Exception:  # noqa: BLE001 — a missing monitor line never blocks the start
        from core.jarvis_log import swallowed

        swallowed()
    probe = fr.capture(win.hwnd)
    facts.append(f"Kare alındı: {probe.width}x{probe.height} piksel." if isinstance(probe, fr.Frame) else str(probe))
    facts.append(play_notes.summary_fact(win.proc, win.title))
    facts.append(f"Harcama sigortası ${float(config.get('play.session_usd_fuse')):.2f}.")

    with _LOCK:
        _S["n"] += 1
        sid = time.strftime("%Y%m%d_%H%M%S") + f"_{_S['n']}"
        cancel = threading.Event()
        d = deps if deps is not None else ps.real_deps(brain, provenance_rec, cancel, sid, win.hwnd, win.proc or "")
        if d.sense is None:
            facts.append("El sensörü yok; Eray'ın eli hakkında bilgi gelmez.")
        sess = ps.PlaySession(sid=sid, hwnd=win.hwnd, title=win.title, exe=win.proc or "", monitor=int(win.monitor or 0),
                              niyet=niyet, deps=d, cancel=cancel, on_end=_on_end)
        _S["session"] = sess
        sess.start()
    facts.append("Oyun oturumu başladı; ayrı bir karar döngüsü olarak sürüyor (her adımda kare görür, tek bir girdi eli kullanır).")
    return " ".join(facts)


def stop(why: str = "") -> str:
    """End the running session: set cancel, release every held key, wait briefly for the thread to close. Returns a fact."""
    s = current()
    if s is None:
        last = status()["last"]
        return ("Çalışan oyun oturumu yok. " + last["text"]) if last else "Çalışan oyun oturumu yok."
    s.request_stop(why or "Lucy durdurdu", "stop")
    s.join(timeout=STOP_JOIN_SEC)
    if s.is_alive():
        return "Durdurma istendi, basılı tuşlar bırakıldı; sürmekte olan adım bitince oturum kapanır."
    last = status()["last"]
    return last["text"] if last else "Oyun oturumu durduruldu."


def prompt_line() -> str:
    """The one fact line in her consciousness block while a session runs (and for a while after one ended)."""
    s = current()
    if s is not None:
        snap = s.snapshot()
        intent = f"; son niyetin: «{snap['intent'][:120]}»" if snap.get("intent") else ""
        return (f"- Oyun oturumu sürüyor: «{snap['title'][:50]}», {snap['minutes']} dk, {snap['steps']} adım, harcama ≈ "
                f"${snap['cost_usd']:.2f}, durum: {snap['state']}{intent}. Oturum ayrı bir karar döngüsüdür; "
                "`play_session` ile durumuna bakılır ya da bitirilir.")
    with _LOCK:
        last = _S["last"]
    if last and time.time() - float(last.get("ended_wall") or 0.0) < ENDED_LINE_SEC:
        ago = max(0, int((time.time() - float(last["ended_wall"])) / 60))
        return f"- {last['text']} ({ago} dk önce)"
    return ""


def _reset_for_tests() -> None:
    with _LOCK:
        s = _S["session"]
        try:
            if s is not None and s.is_alive():
                s.request_stop("test", "stop")
                s.join(timeout=2.0)
        except AttributeError:
            pass
        _S.update(session=None, last=None, n=0)
