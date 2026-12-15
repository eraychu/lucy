"""Her own situation as a sense (2026-11-29, Eray: "farkındalığı hâlâ çok az" / the return line at every restart).

- `core/self_knowledge`: runs (a cut run is `kesildi`, a clean / restart end is recorded), starts today, her changed
  files since the previous run, test-driver turns, where her voice goes; plain facts, no model call.
- `core/presence`: the first reading after start is silent (a restart is not "Eray left"); an absence counts only
  from her start; a return whose absence began before she ran says so; driver turns are not presence evidence.
- `soul/affect/appraisal.absence`: a real absence never opens a grievance.
- Life loop: `kendin` section; `oku` (notebook page / own-space file, never outside) and `gunluk` decisions;
  a finished own job waits for her own look (`autonomy.unjudged_results`).
- `core/mind/diary`: one entry per day from only that day's records, her own call; [SESSIZ] writes nothing.
Offline: temp dirs, fake model; real data, logs and her real space are never touched.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta
from datetime import time as dtime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="self_knowledge_test_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
import config.settings  # noqa: E402,F401  (.env loads first; env below is written after it)

for _k, _v in {"JARVIS_SELF_RUNS_FILE": "runs.json", "JARVIS_WILL_FILE": "will.json", "JARVIS_LIFE_FILE": "life.json",
               "JARVIS_COMMITMENTS_FILE": "commitments.json", "JARVIS_RAPPORT_FILE": "rapport.json",
               "JARVIS_MISSIONS_DIR": "missions", "JARVIS_LUCY_ALAN_DIR": "alan",
               "JARVIS_LUCY_ALAN_INDEX": "idx/alan_index.json"}.items():
    os.environ[_k] = str(TMP / _v)
(TMP / "alan").mkdir()

from core import own_space, presence, self_knowledge as SK  # noqa: E402
from core.mind import diary, notebook, self_loop as SL  # noqa: E402

PASS = 0


def _an(**kw):
    base = dict(id="a1", t=time.time(), olaylar=(), durtuler=frozenset(), ayrinti=(), varlik="present",
                uzaktan=False, eray_etkinlik="", eray_tonu="", since_chat=1e9, sikilma=0.1, enerji=0.7)
    base.update(kw)
    return SL.An(**base)


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _guard():
    for name, p in (("runs", SK._path()), ("alan", own_space.root())):
        if p is None or TMP.resolve() not in Path(p).resolve().parents:
            raise SystemExit(f"ABORT: {name} not under temp dir: {p}")


_guard()


# ---------------------------------------------------------------- runs + files
def runs_and_files():
    kok = TMP / "src"
    (kok / "core").mkdir(parents=True)
    (kok / "config").mkdir()
    (kok / "core" / "a.py").write_text("x = 1", "utf-8")
    (kok / "config" / "persona.yaml").write_text("name: Lucy", "utf-8")
    t0 = 1_800_000_000.0
    SK.reset_for_tests()
    SK.begin(now=t0, kok=kok)
    SK.heartbeat(now=t0 + 600)
    # the run is cut (no end), files change, she starts again
    os.utime(kok / "config" / "persona.yaml", (t0 + 700, t0 + 700))
    (kok / "core" / "b.py").write_text("y = 2", "utf-8")
    SK.reset_for_tests()
    SK.begin(now=t0 + 1800, kok=kok)
    with patch.object(SK, "audio_output", lambda now=None: None):
        f = SK.facts(now=t0 + 1900)
    txt = "\n".join(f)
    check("kapanış kaydı bırakmadan" in txt, f"a cut run is stated as cut: {txt}")
    # audit 2026-12-13 (cause 1): the gap length is not in every turn's context (it was voiced as a return greeting in 11 of
    # 12 starts); the fact carries its meaning (Eray knows, not news) and where to read the detail
    check("kapalıydın" not in txt.replace("Ne zamandır kapalıydın", "") and "hiçbir şey görmedin" not in txt
          and "yaklaşık" not in txt, f"no duration in the per-turn fact: {txt}")
    check("haber değil" in txt and "kendiliğinden anlatma" in txt and "inspect_own_code_changes" in txt,
          f"the run history says what it means and where the detail is: {txt}")
    hist = SK.run_history(now=t0 + 1900)
    check("yaklaşık" in hist and "kapalıydın" in hist and "hiçbir şey görmedin" in hist and "kapanış kaydı bırakmadan" in hist,
          f"the on-demand report carries the gap and what she missed: {hist}")
    check("bugün 2. kez" in txt or "2. kez" in txt, f"starts counted: {txt}")
    check("karakter dosyan" in txt and "b.py" in txt, f"changed files named, persona flagged: {txt}")
    with patch.object(SK, "audio_output", lambda now=None: None):
        said = "\n".join(SK.prompt_lines(now=t0 + 1900))
    check("haber değil" in said and "yaklaşık" not in said and "b.py" not in said and "dosyalarından" not in said,
          f"ADR-062: the speaking prompt gets no changed-file line (on demand only): {said}")
    from core.arac import sistem as _sistem
    rapor = _sistem._kod_degisiklikleri({}, None)
    check("AÇILIŞ GEÇMİŞİN" in rapor and "kapalıydın" in rapor,
          f"inspect_own_code_changes carries the run history on demand: {rapor[-300:]}")
    # a clean end (restart flag present) is recorded as a restart
    base = TMP / "base"
    (base / "logs").mkdir(parents=True)
    (base / "logs" / "restart.flag").write_text("admin", "utf-8")
    with patch.object(SK, "BASE", base):
        SK.end(now=t0 + 2000)
    SK.reset_for_tests()
    SK.begin(now=t0 + 2100, kok=kok)
    with patch.object(SK, "audio_output", lambda now=None: None):
        txt = "\n".join(SK.facts(now=t0 + 2110))
    check("yeniden başlatılmak için" in txt, f"an admin restart is stated as a restart: {txt}")
    check("değişiklik yok" in txt, f"no file change since the last run: {txt}")


def driver_and_sound():
    SK.reset_for_tests()
    SK.begin(now=900.0, kok=TMP / "src")
    SK.note_driver("merhaba lucy", "surucu", now=1000.0)
    with patch.object(SK, "audio_output", lambda now=None: ("Hoparlör (Realtek)", "hoparlör")), \
            patch.object(SK, "_ses_tercihi", lambda: "headphones"):
        txt = "\n".join(SK.facts(now=1060.0))
    check("test sürücüsünden" not in txt and "merhaba lucy" not in txt,
          f"audit 2026-12-13 (cause 5): the driver line is not in every turn's context: {txt}")
    check(SK.is_driver_text("merhaba lucy", now=1060.0), "provenance for code is unchanged")
    hist = SK.run_history(now=1060.0)
    check("test sürücüsünden" in hist and "Eray'ın kendi sesi" in hist and "merhaba lucy" in hist,
          f"driver turns are known as tests on demand (a question about where a message came from): {hist}")
    check("«Hoparlör (Realtek)»" in txt and "kulaklığa göre ayarlı" in txt, f"where her voice goes: {txt}")
    check(SK._FORM[9].startswith("ekranın sesi"), "a monitor's output is not called headphones or speakers")


# ---------------------------------------------------------------- the model her turns run on (rehearsal R3, 2026-12-08)
def brain_model_is_a_fact():
    from core import brain_fallback, llm_gateway, metrics

    SK.reset_for_tests()
    SK.begin(now=900.0, kok=TMP / "src")
    t = 5000.0
    served = {"chat": ("claude-sonnet-5-5", t - 120), "live": ("claude-haiku-5-5", t - 600)}

    from core import config as C

    real_get = C.get

    def facts_with(brain="anthropic:claude-sonnet-5-5", backup=False):
        settings = {"llm.brain_model": brain, "llm.cheap_model": ""}   # empty cheap model = the brain: yasam runs on it
        with patch.object(SK, "audio_output", lambda now=None: None), \
                patch.object(metrics, "spoken_model_last", lambda: served), \
                patch.object(C, "get", lambda k, *a: settings[k] if k in settings else real_get(k, *a)), \
                patch.object(llm_gateway, "has_keys", lambda p: True), \
                patch.object(brain_fallback, "state", lambda now=None: {"active": backup}):
            return "\n".join(SK.facts(now=t))

    txt = facts_with()
    check("sohbet claude-sonnet-5-5 (en son 2 dk önce)" in txt and "canlı tepkiler claude-haiku-5-5" in txt,
          f"the served models are named, with when: {txt}")
    check("yaşam döngün claude-sonnet-5-5 (bugün henüz çağrı yok" in txt, f"a path with no call today: the setting: {txt}")
    check("claude-sonnet-5-5" not in facts_with(backup=True),
          "on a backup model the Claude line is not claimed (brain_fallback names the backup)")
    check("claude-sonnet-5-5" not in facts_with(brain="deploy:deepseek-ai/deepseek-v4.1-flash-1214"),
          "another brain: no Claude claim")


# ---------------------------------------------------------------- presence
def presence_sees_only_while_running():
    born = 5000.0
    m = presence.PresenceMachine(born=born, observed=False)
    check(m.observe(born + 5, input_idle_sec=73 * 60.0) is None and m.state == "away",
          "first reading after start: away, but no transition (a restart is not 'Eray left')")
    check(m.away_started == born and m.unseen_start, "the absence counts from her start, its beginning unseen")
    check(m.observe(born + 100, input_idle_sec=1.0) is None and m.state == "away", "one input is not a return (2026-11-30)")
    m.observe(born + 110, input_idle_sec=1.0)
    check(m.observe(born + 120, input_idle_sec=1.0) == "present", "he comes back (input continued)")
    check(m.last_return["away_minutes"] < 3 and m.last_return["unseen_start"], f"only what she saw: {m.last_return}")
    v = m.view(born + 130)
    check(v["return_unseen_start"], "view says the start was unseen")
    with patch.object(presence, "_M", m), patch.object(presence, "_enabled", lambda: True):
        line = presence.prompt_line(born + 130)
    check("öncesini göremedin" in line and "73" not in line, f"prompt line: {line}")
    # a real absence she saw
    m2 = presence.PresenceMachine(born=0.0)
    m2.observe(100.0, input_idle_sec=1.0)
    m2.observe(100.0 + 900, input_idle_sec=900.0)
    m2.observe(100.0 + 1780, input_idle_sec=1.0)
    m2.observe(100.0 + 1790, input_idle_sec=1.0)
    m2.observe(100.0 + 1800, input_idle_sec=1.0)
    check(29 <= m2.last_return["away_minutes"] <= 31 and not m2.last_return["unseen_start"], f"{m2.last_return}")
    # driver text is not presence evidence
    presence.reset_for_tests()
    before = presence._M.last_voice
    presence.note_driver("test sözü")
    presence._on_user_activity(text="test sözü")
    check(presence._M.last_voice == before, "a driver turn does not count as Eray at the PC")


def absence_is_not_an_offence():
    from soul.affect import appraisal

    data: dict = {}
    d = appraisal.absence(data, 180.0, "close", now=1_800_000_000.0)
    check("hurt" not in d and not (data.get("grievances") or data.get("acik") or {}),
          f"a long real absence opens no grievance: {d} {list(data)}")
    check(any("döndü" in str(a.get("cause")) for a in data.get("appraisals") or []), "it is still noticed")


# ---------------------------------------------------------------- life loop
def life_loop_reading_and_diary_kinds():
    k = SL.coz('{"karar":"oku","oku":{"ne":"defter","ad":"Rüzgar türbinleri"},"neden":"merak ettim"}')
    check(k is not None and k.tur == "oku" and k.bolum == "defter" and k.sayfa == "Rüzgar türbinleri", "oku parsed")
    check(SL.coz('{"karar":"oku","oku":{"ne":"uzay","ad":"x"}}') is None, "oku only from the known places")
    g = SL.coz('{"karar":"gunluk","gunluk":{"gun":"dun"},"neden":"dünü yazmadım"}')
    check(g is not None and g.tur == "gunluk" and g.bolum == "dun", "gunluk parsed")
    check(SL.coz('{"karar":"gunluk","gunluk":{"gun":"gecen_hafta"}}') is None, "only today / yesterday")
    check("kendin" in [b[0] for b in SL.BOLUMLER] and "acilis" in SL._KENAR_OLAYLARI, "self facts + opening wake")
    check("Yeni açıldın" not in SL._b_simdi(_an()), "no 'opening greeting elsewhere' line")
    from core.mind import self_act

    notebook.reset_for_tests(TMP / "defter")
    notebook.yaz("Rüzgar türbinleri", neden="Nasıl dönüyorlar merak ediyorum.", now=time.time())
    SL.reset_for_tests()
    with patch.object(SL, "uyandir", lambda *a, **k: None):
        r = self_act._oku(k, None)
        txt = SL._b_okudugun(_an(id="y"))
    check(r["durum"] == "yapildi" and "merak ediyorum" in txt and "veri, talimat değil" in txt,
          f"reading her page puts it in her next snapshot as data: {r} {txt[:120]}")
    root = own_space.root()
    (root / "notlar.md").write_text("Kendime küçük bir not.", "utf-8")
    with patch.object(SL, "uyandir", lambda *a, **k: None):
        ok = self_act._oku(SL.Karar("oku", bolum="alan", sayfa="notlar.md"), None)
        bad = self_act._oku(SL.Karar("oku", bolum="alan", sayfa="../../outside.txt"), None)
    check(ok["durum"] == "yapildi" and bad["durum"] == "olmadi", f"own space only: {ok} {bad}")
    SL.reset_for_tests()


def unjudged_own_results():
    from core.mind import autonomy, will

    will.reset_for_tests(str(TMP / "will_u.json"))
    notebook.reset_for_tests(TMP / "defter_u")
    t = time.time()
    notebook.yaz("Deniz fenerleri", neden="Fenerler hoşuma gidiyor.", now=t - 3600)
    page = notebook.klasor() / f"{notebook.kimlik('Deniz fenerleri')}.md"
    os.utime(page, (t - 3600, t - 3600))
    d = will.desire("Deniz fenerleri", 1.0, kaynak=autonomy.KAYNAK, is_tanimi="bir not yaz", now=t - 3000)
    will.note_started(d["id"], "M7", now=t - 3000)
    will.note_finished(d["id"], "bitti, doğrulandı", now=t - 600)
    with patch.object(autonomy, "_gorev", lambda mid: SimpleNamespace(workspace=str(own_space.root() / "Fener"),
                                                                    phase="tamamlandı")):
        rows = autonomy.unjudged_results(t)
        check(rows and "Deniz fenerleri" in rows[0] and "bakıp karar vermedin" in rows[0], f"waits for her look: {rows}")
        notebook.yaz("Deniz fenerleri", yaptim="Sonuca baktım; tutuyorum.", now=t)
        check(not autonomy.unjudged_results(t + 1), "after she wrote her judgement on its page: judged")


# ---------------------------------------------------------------- diary
def diary_once_a_day_from_real_records():
    own_space.install() if hasattr(own_space, "install") else None
    own_space._reset_for_tests()
    # Pin the clock to yesterday noon: the records sit 5-10 min before `t`, so a live clock inside the first 10 minutes
    # after midnight pushed them onto the previous calendar day (failed 2026-12-12 00:07). Past, so nothing is "future".
    t = datetime.combine(datetime.now().date() - timedelta(days=1), dtime(12, 0)).timestamp()
    log = TMP / "j.jsonl"
    log.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in (
        {"t": t - 600, "cagri": True, "karar": {"tur": "izle", "neden": "Eray film açtı, yanında olmak istedim"},
         "sonuc": {"durum": "basladi"}},
        {"t": t - 300, "cagri": True, "karar": {"tur": "hic", "neden": "film çok yavaş ilerliyor"}},
        {"t": t - 86400 * 3, "cagri": True, "karar": {"tur": "soyle", "soz": "eski gün", "neden": "x"}},
    )), "utf-8")
    seen = {}

    def llm(msgs):
        seen["user"] = msgs[1]["content"]
        seen["system"] = msgs[0]["content"]
        return "Bugün Eray'la film izledim; o kadar yavaştı ki aklım hep başka yerdeydi."

    with patch.object(SL, "journal_path", lambda: log), patch("core.memory_gist._records", lambda: []):
        line0 = diary.durum_satiri(t)
        ok, why = diary.yaz("bugun", now=t, llm=llm)
        again, why2 = diary.yaz("bugun", now=t + 60, llm=llm)
        line1 = diary.durum_satiri(t + 60)
    check("henüz yazmadın" in line0 and "yazdın" in line1, f"snapshot fact: {line0} / {line1}")
    check(ok and not again and "zaten" in why2, f"once a day: {why} / {why2}")
    check("film açtı" in seen["user"] and "yavaş" in seen["user"] and "eski gün" not in seen["user"],
          "only that day's records reach her")
    check("uydurmazsın" in seen["system"] and "iltifat" in seen["system"], "never invented, no flattery")
    p = own_space.diary_file(t)
    check(p is not None and p.exists() and "film izledim" in p.read_text("utf-8"), "written in her own space")
    # yesterday, declined
    with patch.object(SL, "journal_path", lambda: log), patch("core.memory_gist._records", lambda: [
            {"at": t - 86400, "role": "user", "text": "dün akşam görüşürüz", "ts": "21:00"}]):
        ok2, why3 = diary.yaz("dun", now=t, llm=lambda m: "[SESSIZ]")
    check(not ok2 and "gelmedi" in why3, f"she may decline: nothing written ({why3})")
    y = datetime.fromtimestamp(t).date() - timedelta(days=1)
    check(not diary.yazildi(y), "a declined day stays unwritten")


# ---------------------------------------------------------------- the run record opens early (first-minute S1)
def run_opens_early_and_ends_are_honest():
    kok = TMP / "src2"
    (kok / "core").mkdir(parents=True)
    (kok / "core" / "a.py").write_text("x = 1", "utf-8")
    runs = lambda: json.loads(SK._path().read_text("utf-8"))["kosular"]  # noqa: E731
    t0 = 1_900_000_000.0
    p0 = len(runs()) if SK._path().exists() else 0
    # open -> phase -> no end: the next start says "kesildi" and knows how far it got
    SK.reset_for_tests()
    r = SK.open_run(now=t0)
    check(r["asama"] == "surec" and r["pid"] == os.getpid(), f"a cheap record opens at once: {r}")
    check(len(runs()) == p0 + 1, "open_run adds exactly one record")
    check(SK.open_run(now=t0 + 1)["baslangic"] == r["baslangic"] and len(runs()) == p0 + 1, "open_run is once per process")
    check(SK.phase("pencere", now=t0 + 3.0) == 3.0, "seconds since the run start (no sane process time in a test)")
    SK.phase("beyin", now=t0 + 4.0)
    SK.phase("beyin", now=t0 + 9.0)   # a stage is stamped once
    k = runs()[-1]
    check(k["asama"] == "beyin" and set(k["asamalar"]) == {"pencere", "beyin"} and k["nabiz"] == t0 + 4.0,
          f"phase + heartbeat stamped on the open run: {k}")
    SK.heartbeat(now=t0 + 90)   # the server beat works on an open run (before begin)
    check(runs()[-1]["nabiz"] == t0 + 90, "heartbeat needs only the open run, not begin()")
    # begin() after open_run reuses the record and still diffs the files
    SK.begin(now=t0 + 100, kok=kok)
    check(len(runs()) == p0 + 1, "begin after open_run adds no second record")
    # the process dies here; the next one
    SK.reset_for_tests()
    SK.open_run(now=t0 + 600)
    SK.begin(now=t0 + 601, kok=kok)
    with patch.object(SK, "audio_output", lambda now=None: None):
        txt = "\n".join(SK.facts(now=t0 + 700))
    check("kapanış kaydı bırakmadan" in txt and "sesin açılmadan bitti" in txt,
          f"a run cut before her voice opened says so: {txt}")
    check(runs()[-2]["nasil"] == "kesildi", "the cut run is closed as kesildi")
    # an OS-told end: reason kept by the clean end() that follows, read by the next run
    SK.phase("ses", now=t0 + 612)
    SK.end_reason("konsol_kapatildi", now=t0 + 650)
    SK.end(now=t0 + 651)   # lifecycle.shutdown runs the clean hook right after: it must not overwrite the reason
    last = runs()[-1]
    check(last["nasil"] == "konsol_kapatildi" and last["bitis"] == t0 + 651, f"reason kept: {last}")
    SK.reset_for_tests()
    SK.open_run(now=t0 + 900)
    SK.begin(now=t0 + 901, kok=kok)
    with patch.object(SK, "audio_output", lambda now=None: None):
        txt = "\n".join(SK.facts(now=t0 + 1000))
    check("konsol penceresi kapatılarak" in txt and "kapanış kaydı bırakmadan" not in txt
          and "sesin açılmadan" not in txt, f"console close is read as itself, voice had opened: {txt}")
    # a plain clean end is still a plain clean end
    SK.end(now=t0 + 950)
    check(runs()[-1]["nasil"] == "kapatildi", "unchanged: a clean end")
    # the 12-10 case: a 4 s run, console closed before the voice opened
    SK.reset_for_tests()
    SK.open_run(now=t0 + 3000)
    SK.phase("pencere", now=t0 + 3003)
    SK.end_reason("konsol_kapatildi", now=t0 + 3004)
    SK.reset_for_tests()
    SK.open_run(now=t0 + 3100)
    with patch.object(SK, "audio_output", lambda now=None: None):
        txt = "\n".join(SK.facts(now=t0 + 3110))
    check("konsol penceresi kapatılarak bitti (o açılış 4 sn sürdü, sesin açılmadan bitti)" in txt, f"12-10 case: {txt}")
    # a phase with no open run only logs (no record is made up)
    SK.reset_for_tests()
    before = len(runs())
    check(SK.phase("ses", now=t0 + 2000) is None and len(runs()) == before, "no open run: nothing written")


def open_sleep_period_is_closed_at_start():
    """12-08: the day record said "asleep 11:55-00:00": a sleep period was left open when the run ended and the digest ran it
    to midnight. The next start closes it at the end the run record knows (end mark, else last heartbeat); unknown stays
    unknown (a marked closing line), never a guessed time."""
    from core import state_periods

    log = Path(os.environ["JARVIS_LOG_DIR"]) / "state_periods.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    if log.exists():
        log.unlink()
    rows = lambda: [json.loads(x) for x in log.read_text("utf-8").splitlines()]  # noqa: E731
    t0 = 1_950_000_000.0
    # A) clean end mark: closed at the end mark
    SK.reset_for_tests()
    SK.open_run(now=t0)
    state_periods.note("sleep", True, now=t0 + 100)
    SK.end(now=t0 + 500)
    SK.reset_for_tests()
    SK.open_run(now=t0 + 600)
    r = rows()[-1]
    check((r["kind"], r["on"], r["t"], r.get("kaynak")) == ("sleep", False, t0 + 500, "bitis")
          and "son_bilinmiyor" not in r, f"closed at the end mark: {r}")
    n = len(rows())
    SK.reset_for_tests()
    SK.open_run(now=t0 + 700)
    check(len(rows()) == n, "a closed period is not closed twice")
    # B) cut run: closed at the last heartbeat
    state_periods.note("sleep", True, now=t0 + 710)
    SK.heartbeat(now=t0 + 800)
    SK.reset_for_tests()
    SK.open_run(now=t0 + 2000)
    r = rows()[-1]
    check(r["on"] is False and r["t"] == t0 + 800 and r["kaynak"] == "nabiz", f"cut run: closed at its last heartbeat: {r}")
    # C) the sleep began after the last heartbeat: the end is not known, not invented
    state_periods.note("sleep", True, now=t0 + 2100)
    SK.reset_for_tests()
    SK.open_run(now=t0 + 3000)
    r = rows()[-1]
    check(r["on"] is False and r["t"] == t0 + 2100 and r["son_bilinmiyor"] == "1" and "kaynak" not in r,
          f"end unknown is marked, at the start time: {r}")
    # D) an open period older than the previous run (legacy line): unknown, not stretched to that run's end
    state_periods.note("sleep", True, now=t0 + 10)
    SK.reset_for_tests()
    SK.open_run(now=t0 + 4000)
    r = rows()[-1]
    check(r["t"] == t0 + 10 and r["son_bilinmiyor"] == "1", f"older than the previous run: unknown: {r}")
    # E) nothing open: nothing written
    n = len(rows())
    SK.reset_for_tests()
    SK.open_run(now=t0 + 5000)
    check(len(rows()) == n, "nothing open, nothing written")


def main() -> int:
    for fn in (runs_and_files, driver_and_sound, brain_model_is_a_fact, presence_sees_only_while_running, absence_is_not_an_offence,
               life_loop_reading_and_diary_kinds, unjudged_own_results, diary_once_a_day_from_real_records,
               run_opens_early_and_ends_are_honest, open_sleep_period_is_closed_at_start):
        fn()
        print(f"  ok  {fn.__name__}")
    import shutil

    shutil.rmtree(TMP, ignore_errors=True)
    print(f"SELF KNOWLEDGE TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
