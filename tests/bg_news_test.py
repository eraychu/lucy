"""A finished background job of HER OWN with a clear success is a fact she holds, not a line spoken at once (2026-12-05).

Before: `mind/bg_events._drain_bg_events` rendered and spoke EVERY finished background task, mid-conversation or for a
trivial repeat. Now (her life loop live): the result of Lucy's OWN job (task record provenance `lucy_hedefi`) that the
project's classifier (`tool_result.classify`) calls ok becomes untold news (`mind/bg_news`), the `haber` urge rises and
her life loop is woken; she tells it when she wants (`soyle` + `anlatilan` marks it told, `hooks.untold_news` /
`hooks.mark_told` are the same list the engine's missions use). Security review 1 MUST 8: still spoken at once, exactly
as before: anything Eray asked for as a one-off, a cancel, a failure, a result that is not a clear success (`core/tasks`
marks a refused red line, an approval timeout, "YAPILMADI" as `completed`), a job whose owner the record cannot tell; also
a reminder Eray asked for at a time (alert path) and the video-watch commentary (time-bound). Her life loop not live, the
urge channel missing, or any failure on the way: spoken exactly as before (nothing is lost).

No network, no model: fake jarvis / speaker, the life-loop feed is a recorder.
"""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401

TMP = Path(tempfile.mkdtemp(prefix="bg_news_"))
for _k, _n in (("JARVIS_LOG_DIR", "logs"), ("JARVIS_ABSENCE_FILE", "absence.json"), ("JARVIS_WILL_FILE", "will.json"),
               ("JARVIS_COMMITMENTS_FILE", "commitments.json"), ("JARVIS_ACTIVITY_FILE", "activity.json")):
    os.environ[_k] = str(TMP / _n)

from core import presence  # noqa: E402
from core.task_engine import hooks  # noqa: E402
from mind import bg_events as BG  # noqa: E402
from mind import bg_news  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class _Sched:
    def __init__(self, alerts=()):
        self.alerts, self.acked = list(alerts), []

    def pop_alerts(self):
        out, self.alerts = self.alerts, []
        return out

    def ack_alerts(self, ids):
        self.acked.extend(ids)

    def release_alerts(self, ids):
        pass


class _Tasks:
    def __init__(self, notes=(), owner="lucy"):
        self.notes = list(notes)
        self._records = []
        for n in self.notes:   # the task record the manager keeps: whose job it was (`provenance.handoff` shape)
            kaynak = {"lucy": "lucy_hedefi", "eray": "eray_istegi"}.get(owner)
            prov = {"v": 2, "yetki": {"kaynak": kaynak, "istek": "x"}} if kaynak else None
            if owner != "norecord":
                self._records.append(SimpleNamespace(id=n["id"], provenance=prov))

    def list_tasks(self):
        return list(self._records)

    def pop_notifications(self):
        out, self.notes = self.notes, []
        return out

    def pop_approval(self):
        return None

    def cancel(self, tid):
        return True


class _Speaker:
    def __init__(self):
        self.said = []

    def is_speaking(self):
        return False

    def speak(self, text, block=False, interrupt=False):
        self.said.append(text)
        return True


class _Listener:
    def is_user_speaking(self):
        return False


def _note(tid="T3", title="haber taraması", status="completed", result="3 yeni başlık", error=""):
    import time

    return {"id": tid, "title": title, "status": status, "result": result, "error": error, "created_at": time.time()}


def _reset():
    bg_news.reset_for_tests()
    BG._READY.clear()
    BG._DEFERRED_SPEECH.clear()
    BG._HELD_NOTES.clear()
    presence.reset_for_tests()


def _drain(notes=(), alerts=(), live=True, feed_ok=True, owner="lucy"):
    fed = []
    j = SimpleNamespace(scheduler=_Sched(alerts), tasks=_Tasks(notes, owner),
                        summarize_for_speech=lambda c, instruction=None, fallback=None: f"Eray, {c}")
    sp = _Speaker()
    with patch.object(bg_news, "_life_ready", lambda: live), \
            patch.object(bg_news, "_feed", lambda title: fed.append(title) or feed_ok):
        BG._drain_bg_events(j, speaker=sp, listener=_Listener(), async_render=False)
    return sp, j, fed


def routine_result_of_her_own_job_is_held_not_spoken():
    _reset()
    sp, _j, fed = _drain([_note()])
    check(sp.said == [], f"nothing is spoken for a routine result: {sp.said}")
    check(len(fed) == 1 and "haber taraması" in fed[0], f"the `haber` urge rose and her loop was woken: {fed}")
    news = hooks.untold_news()
    check([n["mid"] for n in news] == ["T3"] and news[0]["is_adi"] == "haber taraması" and "3 yeni başlık" in news[0]["text"],
          f"it is in the news list her snapshot reads: {news}")
    check(hooks.mark_told("T3") and hooks.untold_news() == [], "she told it (`anlatilan`): it leaves the list")
    check(not hooks.mark_told("T3"), "told once")


def cancelled_and_failure_are_spoken():
    _reset()
    sp, _j, fed = _drain([_note("T4", "yedekleme", "cancelled", result="")])
    check(len(sp.said) == 1 and "iptal" in sp.said[0] and not fed and hooks.untold_news() == [],
          f"a cancel (even of her own job) is spoken at once as before: {sp.said}")
    _reset()
    sp, _j, fed = _drain([_note("T5", "yedekleme", "failed", result="", error="disk dolu")])
    check(len(sp.said) == 1 and "disk dolu" in sp.said[0] and not fed and hooks.untold_news() == [],
          f"a failure is urgent: spoken at once as before: {sp.said}")


def eray_oneoff_and_unclear_owner_are_spoken():
    for owner in ("eray", None, "norecord"):
        _reset()
        sp, _j, fed = _drain([_note()], owner=owner)
        check(len(sp.said) == 1 and "3 yeni başlık" in sp.said[0] and not fed and hooks.untold_news() == [],
              f"owner={owner}: Eray's one-off / unknown owner is spoken at once as before: {sp.said}")
    _reset()
    j = SimpleNamespace(scheduler=_Sched(), tasks=SimpleNamespace(pop_notifications=lambda: [_note()], pop_approval=lambda: None))
    sp = _Speaker()
    with patch.object(bg_news, "_life_ready", lambda: True), patch.object(bg_news, "_feed", lambda t: True):
        BG._drain_bg_events(j, speaker=sp, listener=_Listener(), async_render=False)   # a manager with no `list_tasks`
    check(len(sp.said) == 1 and hooks.untold_news() == [], "a record list that cannot be read fails toward telling")


def not_clearly_successful_results_are_spoken():
    # `core/tasks` marks these `completed`: the project's own classifier (`core/tool_result`) is the judge, no word list here.
    for text in ("YAPILMADI — kırmızı çizgi: bu silme Eray'ın onayı olmadan yapılmaz.", "YAPILMADI — ertelendi: Eray yok.",
                 "Kullanıcı onay vermedi.", "HATA: dosya açılamadı", "DOĞRULANAMADI: sonuç görülemedi", "ZAMAN AŞIMI",
                 "SONUÇ YOK", "KOMUT HATASI: x", ""):
        _reset()
        sp, _j, fed = _drain([_note(result=text)])
        check(len(sp.said) == 1 and not fed and hooks.untold_news() == [],
              f"a result that is not a clear success is spoken, never held: {text!r} -> {sp.said}")
    _reset()
    sp, _j, fed = _drain([_note(result="YAPILMADI — kırmızı çizgi: silme")])
    check("YAPILMADI" in sp.said[0], "…and the speaker is given the refusal itself")


def reminder_stays_on_time_even_with_a_held_result():
    _reset()
    sp, j, fed = _drain([_note()], alerts=[{"id": 7, "message": "ilacı al", "late": False}])
    check(len(sp.said) == 1 and "ilacı al" in sp.said[0] and "3 yeni" not in sp.said[0],
          f"the reminder Eray asked for is spoken now, the result is not folded in: {sp.said}")
    check(j.scheduler.acked == [7] and [n["mid"] for n in hooks.untold_news()] == ["T3"], "acked; result still held")


def falls_back_to_speaking_when_her_loop_cannot_take_it():
    _reset()
    sp, _j, _f = _drain([_note()], live=False)
    check(len(sp.said) == 1 and "3 yeni başlık" in sp.said[0] and hooks.untold_news() == [],
          f"life loop not live: spoken as before: {sp.said}")
    _reset()
    sp, _j, fed = _drain([_note()], feed_ok=False)
    check(len(sp.said) == 1 and hooks.untold_news() == [], "urge channel / wake failed: spoken, nothing left half-held")


def watch_commentary_keeps_its_own_path():
    _reset()
    note = _note("T9", "Video yorumu", result="Kedi zıpladı")
    sp, _j, fed = _drain([note])
    check(not fed and hooks.untold_news() == [], "video commentary is not news")
    check(sp.said == [] or "Kedi" in " ".join(sp.said), "it goes through its own render / freshness path")


def away_branch_is_unchanged():
    _reset()
    with patch.object(BG, "_eray_away", lambda: True), patch.object(BG, "_donus_raporu", lambda: False):
        sp, _j, fed = _drain([_note()])
    check(sp.said == [] and not fed and len(BG._HELD_NOTES) == 1, "Eray away: held for his return as before")
    BG._HELD_NOTES.clear()


def bounded_and_oldest_first():
    _reset()
    with patch.object(bg_news, "_life_ready", lambda: True), patch.object(bg_news, "_feed", lambda t: True):
        for i in range(bg_news._MAX_ITEMS + 3):
            bg_news.note(f"T{i}", f"iş {i}", "bitti")
    ids = [x["mid"] for x in bg_news.untold()]
    check(len(ids) == bg_news._MAX_ITEMS and ids[0] == "T3" and ids[-1] == f"T{bg_news._MAX_ITEMS + 2}",
          f"the list never grows past its bound, the oldest goes: {ids}")
    check(bg_news.note("", "x", "y") is False, "no id -> not held")
    check(bg_news.note("T1", "x", "y") is False, "her life loop not live (the real check) -> not held, the caller speaks")
    _reset()


def main() -> int:
    for fn in (routine_result_of_her_own_job_is_held_not_spoken, cancelled_and_failure_are_spoken,
               eray_oneoff_and_unclear_owner_are_spoken, not_clearly_successful_results_are_spoken,
               reminder_stays_on_time_even_with_a_held_result, falls_back_to_speaking_when_her_loop_cannot_take_it,
               watch_commentary_keeps_its_own_path, away_branch_is_unchanged, bounded_and_oldest_first):
        fn()
    print(f"BG NEWS TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
