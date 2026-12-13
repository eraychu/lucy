"""Dilim 0 (2026-11-19 planı) — 42 sn'lik zorunlu anlatım, Eray yokken konuşma, durmayan anlatım, görünür ad, ölçüm.

Kök nedenler (17:23–17:37 oturumu, logs/system.log):
- "Video yorumu" zamanlayıcı işi (id=8, 42 sn) SQLite'ta kalıcıydı; her açılışta kendiliğinden sürüyordu.
- Arka plan bildirimleri Eray yokken (presence away, 796 dk) 11 kez seslendirildi.
- "Hem anlatmanı istemiyorum…" / "Videoyu bana anlatma…" (uzun cümle) anlatımı durdurmadı; Lucy "anlatmam" dedi, sürdü.
- Video açıldıktan 27 sn sonra eski "video yok" yorumu söylendi (bayat bildirim).
"""
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
# Görev 11: yokluk günlüğü gerçek data/absence.json'a yazılmasın (bu test varlığı gerçek saatle değiştirir).
os.environ["JARVIS_ABSENCE_FILE"] = os.path.join(tempfile.mkdtemp(prefix="lucy_eval_dilim0_"), "absence.json")
os.environ["JARVIS_MOVED_PATHS_FILE"] = os.path.join(tempfile.mkdtemp(prefix="lucy_eval_dilim0_"), "moved_paths.json")   # final wave C1: never the real data/ file

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class _Sched:
    def __init__(self):
        self.jobs, self.alerts, self.popped, self.acked, self.released = [], [], 0, [], []

    def add_job(self, title, interval_sec=0, **_k):
        self.jobs.append({"id": len(self.jobs) + 1, "title": title, "interval_sec": interval_sec})

    def list_jobs(self, limit=15):
        return list(self.jobs)[:limit]

    def cancel_matching(self, text):
        before = len(self.jobs)
        self.jobs = [j for j in self.jobs if text.casefold() not in j["title"].casefold()]
        return before - len(self.jobs)

    def pop_alerts(self):
        self.popped += 1
        out, self.alerts = self.alerts, []
        return out

    def ack_alerts(self, ids):
        self.acked.extend(ids)

    def release_alerts(self, ids):
        self.released.extend(ids)


class _Tasks:
    def __init__(self):
        self.items, self.cancelled, self.notes = [], [], []

    def list_tasks(self):
        return list(self.items)

    def cancel(self, tid):
        self.cancelled.append(tid)
        return True

    def pop_notifications(self):
        out, self.notes = self.notes, []
        return out

    def pop_approval(self):
        return None


# ---------------------------------------------------------------- A. anlatım oturum ömürlü + durdurma
def narration_leftovers():
    from core import narration as N

    j = SimpleNamespace(scheduler=_Sched(), tasks=_Tasks())
    j.scheduler.add_job("Video yorumu", interval_sec=42)      # önceki oturumdan kalan iş (canlı DB'deki id=8)
    j.scheduler.add_job("Su içme hatırlatması")
    # Yarış: zamanlayıcı açılış temizliğinden önceki birkaç saniyede kalıntı işi bir kez tetiklemiş olabilir.
    j.tasks.items.append(SimpleNamespace(id="T1", title="Video yorumu", status="running"))
    before = time.time() - 0.5
    N.bind(j)
    check(N.clear_leftovers() == 1, "açılışta kalıntı anlatım işi iptal edilir")
    check(j.tasks.cancelled == ["T1"], "temizlikten önce tetiklenmiş yorum görevi de iptal edilir")
    check(N.stopped_after(before), "açılıştan önce başlamış yorumun sonucu söylenmez")
    j.tasks.items.clear()
    check([x["title"] for x in j.scheduler.jobs] == ["Su içme hatırlatması"], "başka zamanlı işlere dokunulmaz")
    check(not N.active(), "açılıştan sonra anlatım kapalı")
    src = (ROOT / "main.py").read_text(encoding="utf-8")
    check("narration.clear_leftovers()" in src, "main.py açılışta kalıntıyı temizler")
    N.bind(None)


def _anlam_fake(changes, hedefler=()):
    """Sahte Anlama çıktısı (anlamanın kalitesi tools/understand_eval.py --live ile gerçek modelde ölçülür)."""
    from core.understanding import schema as S
    import json as _json

    return S.parse(_json.dumps({"kime": "lucy", "anlam": "test", "guven": 0.9,
                                "durum_degisikligi": [{"tur": t} for t in changes],
                                "hedefler": [{"eylem": h} for h in hedefler]}, ensure_ascii=False))


def no_keyword_stop():
    """ADR-043 (Eray 2026-11-19): Dilim 0'daki durdurma kelime kalıpları kaldırıldı; durdurmayı Anlama anlar."""
    from core import narration as N
    from soul import self_control

    for name in ("is_stop_request", "is_bare_stop", "handle", "honor_reply", "_STRONG_RE", "_WEAK_RE", "_PROMISE_RE"):
        check(not hasattr(N, name), f"anlatımda kelime kalıbı yok: {name}")
    check(not hasattr(self_control, "interpret"), "kural kelime kalıbı yok")
    src = "".join((ROOT / "core" / f).read_text(encoding="utf-8")   # Task 0: beyin + ayrıştırılan mixin'ler
                  for f in ("brain.py", "brain_context.py", "brain_agent.py"))
    check("honor_reply" not in src, "Lucy'nin cevabı regex'le taranmıyor")


def long_stop_continues_turn():
    """Uzun cümlede durdurma + başka istek: anlatım GERÇEKTEN durur, geri kalanı modele gider (yutulmaz)."""
    from core import narration as N
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    j = SimpleNamespace(scheduler=_Sched(), tasks=_Tasks())
    N.bind(j)
    j.scheduler.add_job("Video yorumu", interval_sec=42)
    söz = "Hem anlatmanı istemiyorum ki beraber izleyelim istiyorum ben."
    with patch("core.understanding.understand", return_value=_anlam_fake(["anlatim_kapat"], ["birlikte izlemek"])):
        handled = D._apply_self_control(söz, speaker=None, wait=True)
    check(not N.active(), "uzun cümledeki durdurma isteği anlatımı GERÇEKTEN durdurur")
    check(handled is False, "cümlenin geri kalanı (beraber izleyelim) Lucy'nin beynine gider, yutulmaz")
    j.scheduler.add_job("Video yorumu", interval_sec=42)
    with patch("core.understanding.understand", return_value=_anlam_fake(["anlatim_kapat"])),          patch("core.live_voice.generate_live_reaction", return_value="Peki.") as gen:
        handled = D._apply_self_control("Tamam anlatma artık.", speaker=None, wait=True)
    check(handled and not N.active() and gen.called, "yalnız durdurma isteği: durur ve Lucy KENDİ sözüyle karşılık verir")
    j.scheduler.add_job("Video yorumu", interval_sec=42)
    with patch("core.understanding.understand", return_value=None):
        handled = D._apply_self_control("anlatma", speaker=None, wait=True)
    check(handled is False and N.active(), "anlaşılamayan sözle hiçbir şey uygulanmaz (kelime yedeği yok)")
    N.bind(None)


# ---------------------------------------------------------------- B. bildirim kapısı (varlık + tazelik)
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


def _jarvis():
    return SimpleNamespace(scheduler=_Sched(), tasks=_Tasks(),
                           summarize_for_speech=lambda content, instruction="", fallback=None: content)


def _watch_note(text, age=1.0):
    return {"id": "T9", "title": "Video yorumu", "status": "completed", "result": text, "error": "",
            "created_at": time.time() - age}


def notification_gate():
    # Görev 11 (S4.4): bu bölüm `_HELD_NOTES` eski yolunu sınar → `donus_raporu.v1` KAPALI (açık yol:
    # tests/absence_report_test.py).
    old = os.environ.get("JARVIS_DONUS_RAPORU_V1")
    os.environ["JARVIS_DONUS_RAPORU_V1"] = "0"
    try:
        _notification_gate()
    finally:
        if old is None:
            os.environ.pop("JARVIS_DONUS_RAPORU_V1", None)
        else:
            os.environ["JARVIS_DONUS_RAPORU_V1"] = old


def _notification_gate():
    from core import narration, presence
    from core.mind import initiative
    from mind import bg_events as D   # Task 0: arka plan bildirimleri dialog_loop'tan ayrıştı

    narration.bind(None)
    narration._STATE["stopped_at"] = 0.0              # önceki bölümlerin durdurması bu bölümün notlarını etkilemesin
    presence.reset_for_tests()
    presence.observe(600.0, media_audio=0.0)          # 10 dk girdi yok, ses yok → away
    check(presence.state() == "away", f"hazırlık: Eray yok ({presence.state()})")
    j, sp, li = _jarvis(), _Speaker(), _Listener()
    j.tasks.notes = [_watch_note("Hâlâ oynayan bir video yok Eray."),
                     {"id": "T2", "title": "İndirme", "status": "completed", "result": "dosya indi", "error": "",
                      "created_at": time.time()}]
    j.scheduler.alerts = [{"id": 5, "message": "su iç", "late": False}]
    D._drain_bg_events(j, speaker=sp, listener=li)
    check(sp.said == [], f"Eray yokken hiçbir şey seslendirilmez: {sp.said}")
    check(j.scheduler.popped == 0, "Eray yokken hatırlatma kuyruktan alınmaz (sonra söylenir)")

    _t = time.time()                                  # Eray döndü: input that CONTINUES (a lone reading is a blip, 2026-11-30)
    for _dt in (-16.0, -8.0, 0.0):
        presence.observe(0.5, now=_t + _dt)
    check(presence.state() == "present", "hazırlık: Eray döndü")
    D._drain_bg_events(j, speaker=sp, listener=li)
    joined = " ".join(sp.said)
    check("dosya indi" in joined and "su iç" in joined, f"dönünce bekleyen iş sonucu ve hatırlatma söylenir: {joined}")
    check("video yok" not in joined, "Eray yokken gelen izleme yorumu atılır, sonra söylenmez")

    sp.said.clear()
    j.tasks.notes = [_watch_note("Video oynuyor, adam okuldan bahsediyor.", age=30.0)]
    D._drain_bg_events(j, speaker=sp, listener=li)
    check(sp.said == [], "30 sn önce başlamış izleme yorumu bayattır, söylenmez")

    note = _watch_note("Hâlâ ana sayfadasın.", age=3.0)
    initiative.note_user_chat()                       # Eray yorum hazırlanırken konuştu
    j.tasks.notes = [note]
    D._drain_bg_events(j, speaker=sp, listener=li)
    check(sp.said == [], "Eray'ın son sözünden önce başlamış yorum söylenmez (sohbet onu eskitti)")

    with patch.object(initiative, "last_chat_at", return_value=0.0):
        j.tasks.notes = [_watch_note("Adam ilk ödemesini anlatıyor.", age=2.0)]
        D._drain_bg_events(j, speaker=sp, listener=li)
    check(sp.said and "ilk ödemesini" in sp.said[-1], "taze yorum Eray buradayken söylenir")
    presence.reset_for_tests()


# ---------------------------------------------------------------- C. görünür ad (R1)
def visible_identity():
    from tools import close_app, window_state as W
    from core.mind import initiative

    for t in ("Lucy", "Jarvis 3D", "Jarvis VRM", "Yönetici: Lucy", "Lucy • Panel"):
        check(W.is_own_title(t), f"kendi penceresi: {t}")
    for t in ("Lucy (2014) Fragman - YouTube - Opera", "lucy_hesap.txt - Not Defteri", ""):
        check(not W.is_own_title(t), f"Eray'ın penceresi: {t!r}")
    check(close_app.OWN_TITLE_RE is W.OWN_TITLE_RE, "kapatma aracı aynı kuralı kullanır (tek kaynak)")
    check(not hasattr(initiative, "OWN_WINDOW_RE") or initiative.OWN_WINDOW_RE is W.OWN_TITLE_RE,
          "inisiyatif aynı kuralı kullanır")
    check("<title>Lucy</title>" in (ROOT / "frontend" / "index.html").read_text(encoding="utf-8"),
          "masaüstü penceresinin adı Lucy")
    check("title Lucy" in (ROOT / "jarvisModel.bat").read_text(encoding="utf-8"), "konsol penceresinin adı Lucy")
    main_src = (ROOT / "main.py").read_text(encoding="utf-8")
    check("LUCY ONLINE" in main_src and "JARVIS ONLINE" not in main_src, "açılış yazısı Lucy")
    dl = "".join((ROOT / "mind" / f).read_text(encoding="utf-8")   # Task 0: döngü + ayrıştırılan yardımcıları
                 for f in ("dialog_loop.py", "turn_control.py", "bg_events.py", "console_io.py"))
    check('"JARVIS >' not in dl and "JARVIS > " not in dl and "LUCY >" in dl, "konsol etiketi LUCY >")
    from soul import persona
    ident = persona.load().get("identity", "") if hasattr(persona, "load") else \
        (ROOT / "config" / "persona.yaml").read_text(encoding="utf-8")
    check("Jarvis" in ident and "eski ad" in ident.casefold(), "Lucy eski adının Jarvis olduğunu bilir")


# ---------------------------------------------------------------- D. ölçüm + kaçak döngü sigortası (P10)
def runaway_fuse():
    from core import llm_gateway as G

    G.reset_fuse_for_tests()
    t0 = 1000.0
    for i in range(G.RUNAWAY_PER_MIN):
        G.fuse_check("live", now=t0 + i * 0.1)
    tripped = False
    try:
        G.fuse_check("live", now=t0 + 7.0)
    except G.RunawayLoop:
        tripped = True
    check(tripped, "dakikada sınırı aşan amaç devreyi keser")
    G.fuse_check("chat", now=t0 + 7.0)
    check(True, "başka amaç etkilenmez")
    G.fuse_check("live", now=t0 + 70.0)
    check(True, "pencere geçince kendiliğinden düzelir")
    G.reset_fuse_for_tests()


def vision_is_measured():
    from tools import vision as V

    class _Resp:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "YouTube'da bir video oynuyor."}}],
                    "usage": {"prompt_tokens": 170, "completion_tokens": 9}}

    calls = []
    with patch.object(V._HTTP, "post", return_value=_Resp()), \
         patch.object(V, "OPENROUTER_API_KEY", "x"), \
         patch("core.metrics.record_call", side_effect=lambda *a, **k: calls.append(("call", a, k))), \
         patch("core.metrics.record_llm", side_effect=lambda *a, **k: calls.append(("llm", a, k))):
        out = V._openrouter_vision("qwen/qwen3-vl-8b-instruct", "AAAA", "image/jpeg", "ne var")
    check(out and "video" in out, "görme cevabı döner")
    purposes = {(c[0], c[1][1] if len(c[1]) > 1 else c[2].get("purpose")) for c in calls}
    check(("call", "vision") in purposes and ("llm", "vision") in purposes,
          f"görme çağrısı ve tokenları ölçülür: {purposes}")


def main():
    narration_leftovers()
    no_keyword_stop()
    long_stop_continues_turn()
    notification_gate()
    visible_identity()
    runaway_fuse()
    vision_is_measured()
    print(f"DILIM 0 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
