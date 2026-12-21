"""Dirty-Notepad turn (live 2026-11-29 03:54, 56 s / 20 calls): the critic sent Lucy back to the tools over the WORDING of
her answer ("more than one sentence"), after a verified type.

- the critic names the kind of its rejection (model decides, no word lists): "work" -> a tool round with the exact missing
  evidence; "wording" -> one cheap rewrite, no tools, no rollback, no doubt note;
- an unclassified rejection retries only when clearly bad (score < 35);
- the critic skip (`evidence_turn`) is not blocked by a read-only tool's error/repeat, a pure input step (click / press)
  needs no proof of its own, and a `type` into a non-empty field that now holds other content is not "verified";
- observer: a state probe (`find`) repeated with a DIFFERENT result is no loop; with the same result it is.
Fakes only: no network, no desktop.
"""
import logging
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

logging.disable(logging.WARNING)
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="critic_kind_"))

import config.settings  # noqa: E402,F401

from core.agents import critic, observer, recovery  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


TYPED_OK = ("TYPED 14 chars\n[eller] önde: «*Lucy buradaydı, Not Defteri» (Notepad.exe, 0x1, monitör 1) | odak: «Metin» "
            "[DocumentControl] | değer: «Lucy buradaydı» (yazılan metin değerde: evet)")
TYPED_REPLACED = TYPED_OK + " | alan boş değildi (önceki 10 kar.: «eski metin»; önceki içerik yerine geçti; değer yalnız yazılan metin: evet)"
TYPED_APPENDED = ("TYPED 14 chars\n[eller] önde: «x» (Notepad.exe, 0x1, monitör 1) | değer: «eski metinLucy buradaydı» "
                  "(yazılan metin değerde: evet) | alan boş değildi (önceki 10 kar.: «eski metin»; önceki içerik korundu, "
                  "yazılan eklendi; değer yalnız yazılan metin: hayır)")


def test_recovery_kinds():
    wording = critic.Verdict(accepted=False, score=45, reasons=["birden fazla cümle"], rejection="wording")
    work = critic.Verdict(accepted=False, score=45, reasons=["metin yazılmadı"], rejection="work",
                          missing="Not Defteri belgesinin değeri")
    plain_bad = critic.Verdict(accepted=False, score=20, reasons=["x"])
    plain_soft = critic.Verdict(accepted=False, score=60, reasons=["kanıt çelişki hata yanlış"])   # words do not decide
    check(not recovery.should_retry(wording, 0), "wording: no tool round")
    check(recovery.is_wording(wording) and not recovery.is_wording(work), "is_wording")
    check(recovery.should_retry(work, 0), "work: tool round")
    check(not recovery.should_retry(work, 5), "work: attempt limit still applies")
    check(recovery.should_retry(plain_bad, 0), "unclassified + clearly bad (score < 35): retry")
    check(not recovery.should_retry(plain_soft, 0), "unclassified, mid score: keywords no longer force a retry")
    p = recovery.build_prompt("g", "a", work)
    check("Eksik kanıt: Not Defteri belgesinin değeri" in p and "TEKRARLAMA" in p, p)


def test_verdict_parse():
    class Msg:
        content = ('{"accepted": false, "score": 40, "reasons": ["çok uzun"], "kind": "wording", "missing": "", '
                   '"fix_hint": "tek cümle"}')

    class Resp:
        choices = [type("C", (), {"message": Msg})()]
        model = "m"

    with patch("core.llm_gateway.create", lambda *a, **k: Resp()), \
            patch("core.agents.critic.agent_settings", lambda n: {}):
        v = critic.evaluate("g", "a", {}, [{"name": "type", "ok": True, "preview": "x"}])
    check(not v.accepted and v.rejection == "wording", f"{v}")
    check(v.as_dict()["rejection"] == "wording" and "kind" not in v.as_dict(), "emit() has its own `kind` argument")


def _verify(verdict, rephrased="Yazdım.", rolled=None):
    """Real `_verify_and_recover` with a fake critic verdict; returns (answer, tool rounds, rephrase calls)."""
    from core import brain as B

    from core import live_voice

    calls = {"ask": 0, "rephrase": 0}
    facts = calls.setdefault("facts", [])   # the rejection facts her own-words call received (CLAIM_AUDIT cause 3)

    class FakeJarvis:
        _agent_task_id = "ck-1"

        def _ask_impl(self, *a, **k):
            calls["ask"] += 1
            return "düzeltildi"

        ask = _ask_impl

    def _rephrase(goal, answer, v):
        calls["rephrase"] += 1
        return rephrased

    out = {}
    with patch.object(critic, "evaluate", lambda **kw: verdict), \
            patch.object(observer, "summary", lambda tid: {}), \
            patch.object(observer, "second_opinion", lambda *a, **k: None), \
            patch.object(recovery, "rephrase", _rephrase), \
            patch.object(live_voice, "generate_live_reaction", lambda fact, **k: facts.append(fact) or "Kendi sözüm."), \
            patch("memory.agent_journal.touched", lambda tid: 1), \
            patch("memory.agent_journal.rollback", lambda tid: (rolled.append(tid) if rolled is not None else None) or 1):
        ans = B.Jarvis._verify_and_recover(FakeJarvis(), "tek cümleyle haber ver", "Yazdım. Ayrıca şunu da yaptım.",
                                           outcome=out)
    return ans, calls, out


def test_wording_is_rephrased_not_retried():
    v = critic.Verdict(accepted=False, score=45, reasons=["birden fazla cümle"], rejection="wording")
    ans, calls, out = _verify(v)
    check(ans == "Yazdım." and (calls["ask"], calls["rephrase"], calls["facts"]) == (0, 1, []), f"{ans} {calls}")
    check(out.get("accepted") is True and "Not:" not in ans, f"work accepted, no doubt note: {out}")
    ans, calls, _ = _verify(v, rephrased="")
    check(calls["ask"] == 0 and ans.startswith("Yazdım. Ayrıca") and "Not:" not in ans,
          f"rewrite failed: original stands, still no tool round: {ans!r} {calls}")


def test_work_rejection_runs_the_tool_round():
    v = critic.Verdict(accepted=False, score=45, reasons=["metin yazılmadı"], rejection="work", missing="belge değeri")
    ans, calls, out = _verify(v)
    check(calls["ask"] >= 1 and calls["rephrase"] == 0, f"{calls}")


def test_evidence_turn():
    focus = "FOCUSED «w» (Notepad.exe, 0x1, monitör 1)\n[eller] önde: «w»"
    opened = "Uygulama başlatıldı (doğrulandı: yeni süreç Notepad.exe): notepad | önde: «Not Defteri»"
    click = "CLICKED left at (-602, 73) | noktanın altındaki pencere: «w»\n[eller] önde: «w»"
    press = "KEYS ctrl+a\n[eller] önde: «w»"
    read_err = "ARAÇ HATASI: ERROR the capture region is outside the screen"
    anomalies = {"anomalies": [{"code": "tool_error_text", "tool": "read_text"},
                               {"code": "repeat_loop", "tool": "find"}]}
    turn = [("open_target", opened), ("read_text", read_err), ("focus", focus), ("click", click), ("press", press),
            ("type", TYPED_OK), ("find", "{}")]
    check(critic.evidence_turn(turn, anomalies, goals=1), "read-only anomalies + input steps do not force the critic")
    check(critic.evidence_turn([("type", TYPED_REPLACED)], {}, goals=1), "type replaced the old content: verified")
    check(not critic.evidence_turn([("type", TYPED_APPENDED)], {}, goals=1), "type appended to old content: critic runs")
    check(not critic.evidence_turn(turn, {"anomalies": [{"code": "repeat_loop", "tool": "type"}]}, goals=1),
          "an anomaly on an effectful tool still blocks the skip")
    check(not critic.evidence_turn([("click", click)], {}, goals=1), "clicks alone prove nothing")
    check(not critic.evidence_turn([("type", "TYPED 3 chars\n[eller] değer: «x» (yazılan metin değerde: hayır)")], {}, goals=1),
          "typed text missing from the value: critic runs")
    check(critic.evidence_turn([("write_document", "YAZILDI (doğrulandı): rapor.docx")], {}, goals=1),
          "a completed document with verified content has proof")
    check(not critic.call_verified("write_document", "HATA: YAZILDI (doğrulandı): x"), "an error cannot prove an output")
    check(not critic.call_verified("write_document", "YAZILDI (doğrulandı): PDF (içerik sözcük sözcük karşılaştırılmadı)"),
          "reopening a PDF alone does not verify the content")
    check(not critic.call_verified("copy_path", "KOPYALANDI (doğrulandı): x (1 korumalı dosya kopyalanmadı)"),
          "excluded files may matter to the goal")


def test_call_verified_memory_and_scheduling():
    check(critic.call_verified("remember_fact", "BELLEĞE KAYDEDİLDİ (doğrulandı): kayıt #7 «kahve» — sabah içer"),
          "remember_fact: kayıt numarasıyla doğrulanmış yazma kanıttır")
    check(critic.call_verified("remember_fact", "<dis_veri kaynak=memory>BELLEĞE KAYDEDİLDİ (doğrulandı): kayıt #7"),
          "remember_fact: veri sınırı sarılı doğrulanmış sonuç da kanıttır")
    check(not critic.call_verified("remember_fact", "BELLEK YAZMA HATASI: sqlite3.OperationalError: x"),
          "remember_fact: yazma hatası kanıt değil")
    check(not critic.call_verified("remember_fact", "DOĞRULANAMADI: kayıt geri okunamadı"),
          "remember_fact: geri okunamayan kayıt kanıt değil")
    check(not critic.call_verified("remember_fact", "[ARAÇ KAPALI] BELLEĞE KAYDEDİLDİ (doğrulandı): kayıt #7"),
          "remember_fact: kapalı araç önekli metin kanıt değil")
    check(critic.call_verified("schedule_job", "Zamanlı görev kuruldu -> ID: 12 (2026-12-15 09:00)."),
          "schedule_job: ID'li kurulum kanıttır")
    check(not critic.call_verified("schedule_job", "HATA: Zamanlı görev kurulamadı"),
          "schedule_job: hata kanıt değil")
    check(critic.call_verified("cancel_scheduled_job", "5 zamanlı görev iptal edildi."),
          "cancel_scheduled_job: toplu iptal kanıttır")
    check(critic.call_verified("cancel_scheduled_job", "Zamanlı görev iptal edildi."),
          "cancel_scheduled_job: tekil iptal kanıttır")
    check(not critic.call_verified("cancel_scheduled_job", "Başlığında 'ilaç' geçen bekleyen görev bulunamadı."),
          "cancel_scheduled_job: bulunamadı kanıt değil")
    check(not critic.call_verified("cancel_scheduled_job", "Belirtilen zamanlı görev bulunamadı."),
          "cancel_scheduled_job: belirtilen görev bulunamadı kanıt değil")
    check(critic.evidence_turn([("schedule_job", "Zamanlı görev kuruldu -> ID: 12 (2026-12-15 09:00).")], {}, goals=1),
          "schedule_job doğrulanmışsa denetçi atlanır")


def test_observer_state_probe():
    tid = "ck-obs-1"

    def run(name, preview):
        observer.on_event({"task_id": tid, "kind": "tool_started", "name": name, "args": "{\"q\":1}"})
        observer.on_event({"task_id": tid, "kind": "tool_finished", "name": name, "ok": True, "preview": preview})

    run("find", "{\"found\":true,\"value\":\"a\"}")
    run("find", "{\"found\":true,\"value\":\"ab\"}")   # the screen changed in between: verification, not a loop
    check(not any(a["code"] == "repeat_loop" for a in observer.summary(tid)["anomalies"]), "re-find after a change")
    run("find", "{\"found\":true,\"value\":\"ab\"}")   # same result again: a loop
    check(any(a["code"] == "repeat_loop" for a in observer.summary(tid)["anomalies"]), "same call, same result")

    for i, name in enumerate(("read_file", "list_dir", "browser_state")):
        probe_tid = f"ck-obs-probe-{i}"

        def run_probe(preview):
            observer.on_event({"task_id": probe_tid, "kind": "tool_started", "name": name, "args": "{\"q\":1}"})
            observer.on_event({"task_id": probe_tid, "kind": "tool_finished", "name": name, "ok": True,
                               "preview": preview})

        run_probe("first content")
        run_probe("changed content")   # same call, different result: verification, not a loop
        check(not any(a["code"] == "repeat_loop" for a in observer.summary(probe_tid)["anomalies"]),
              f"{name}: re-read after a change")
        run_probe("changed content")   # same result again: a loop
        check(any(a["code"] == "repeat_loop" for a in observer.summary(probe_tid)["anomalies"]),
              f"{name}: same call, same result")


def test_observer_parallel_state_probes():
    """Two concurrent calls on the same tool must not overwrite each other's pending signature."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    def parallel_round(tid, preview_a, preview_b):
        # Start A, then B, and finish A while B is still pending.
        started, release = threading.Event(), threading.Event()

        def emit(kind, **fields):
            observer.on_event({"task_id": tid, "kind": kind, "name": "read_file", **fields})

        def first():
            emit("tool_started", args='{"path":"a.txt"}')
            started.set()
            assert release.wait(5)
            emit("tool_finished", ok=True, preview=preview_a)

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(first)
            assert started.wait(5)
            emit("tool_started", args='{"path":"b.txt"}')
            release.set()
            future.result(timeout=5)
            emit("tool_finished", ok=True, preview=preview_b)

    tid = "ck-obs-parallel"
    parallel_round(tid, "alpha one", "beta one")
    parallel_round(tid, "alpha two", "beta two")   # changed result for each signature: verification, not a loop
    check(not any(a["code"] == "repeat_loop" for a in observer.summary(tid)["anomalies"]),
          "parallel calls with changed previews")

    for key, repeat_a, repeat_b in (("a", "alpha two", "beta three"), ("b", "alpha three", "beta two")):
        loop_tid = f"ck-obs-parallel-{key}"
        parallel_round(loop_tid, "alpha one", "beta one")
        parallel_round(loop_tid, "alpha two", "beta two")
        check(not any(a["code"] == "repeat_loop" for a in observer.summary(loop_tid)["anomalies"]),
              f"{key}: different preview for each signature")
        parallel_round(loop_tid, repeat_a, repeat_b)
        check(any(a["code"] == "repeat_loop" for a in observer.summary(loop_tid)["anomalies"]),
              f"{key}: same preview repeated")


def test_observer_write_invalidates_file_probes():
    """A successful write changes what read_file/list_dir can return: re-reading the same protected content after it
    is verification, the next identical read is a loop; a failed write clears nothing."""
    args = '{"path":"korunan.txt"}'

    def run(tid, name, preview, **extra):
        observer.on_event({"task_id": tid, "kind": "tool_started", "name": name, "args": args})
        observer.on_event({"task_id": tid, "kind": "tool_finished", "name": name, "ok": True,
                           "status": "ok", "preview": preview, **extra})

    def looped(tid):
        return any(a["code"] == "repeat_loop" for a in observer.summary(tid)["anomalies"])

    for writer in ("write_file", "edit_file"):
        for probe in ("read_file", "list_dir"):
            tid = f"ck-obs-inv-{writer}-{probe}"
            run(tid, probe, "protected content")
            run(tid, writer, "Yazıldı (doğrulandı): başka.txt")
            run(tid, probe, "protected content")   # after the write: verification, not a loop
            check(not looped(tid), f"{writer}->{probe}: same protected content after successful write")
            run(tid, probe, "protected content")   # same result again: a loop
            check(looped(tid), f"{writer}->{probe}: repeat after the verification")

    for probe in ("read_file", "list_dir"):
        tid = f"ck-obs-inv-fail-{probe}"
        run(tid, probe, "protected content")
        observer.on_event({"task_id": tid, "kind": "tool_started", "name": "write_file", "args": args})
        observer.on_event({"task_id": tid, "kind": "tool_finished", "name": "write_file", "ok": False,
                           "status": "error", "preview": "HATA: yazılamadı"})
        run(tid, probe, "protected content")
        check(looped(tid), f"{probe}: failed write must not clear the probe")


# --- live 2026-11-29 19:50:47: an unescaped quote inside a JSON string broke json.loads and the critic "accepted" -------
LIVE_1950 = ('{"accepted": true, "score": 85, "reasons": ["Kanıtlar tıklama, 19 karakter yazma ("Lucy deneme mesajı") ve '
             'ardından ekran okuma gösteriyor; cevap kanıtla uyumlu", "mesaj alanda görüldü"], "kind": "work", '
             '"missing": "", "fix_hint": ""}')


class _Msg:
    def __init__(self, text):
        self.content = text


def _resp(text):
    return type("R", (), {"choices": [type("C", (), {"message": _Msg(text)})()], "model": "m"})()


def _evaluate(texts, tools=None, answer="a"):
    """Run `critic.evaluate` against scripted model outputs; returns (verdict, requests made)."""
    seen = []
    it = iter(texts)

    def create(purpose, **kw):
        seen.append(kw)
        t = next(it)
        if isinstance(t, Exception):
            raise t
        return _resp(t)

    with patch("core.llm_gateway.create", create), patch("core.agents.critic.agent_settings", lambda n: {}), \
            patch("core.metrics.economy_mode", lambda: False):
        v = critic.evaluate("g", answer, {}, tools or [{"name": "type", "ok": True, "preview": "x"}])
    return v, seen


def test_live_1950_raw_string_is_read_not_accepted_blindly():
    check(critic.parse_verdict(LIVE_1950) is not None, "strict json fails, recovery reads it")
    p = critic.parse_verdict(LIVE_1950)
    check(p["accepted"] is True and p["score"] == 85 and p["kind"] == "work" and len(p["reasons"]) == 2, p)
    v, seen = _evaluate([LIVE_1950])
    check(v.accepted and v.score == 85 and not v.skipped and len(seen) == 1, f"{v} {len(seen)} call(s)")
    # the recovered fields are the model's real ones: a rejection with a stray quote stays a rejection, with its missing
    bad = ('{"accepted": false, "score": 30, "reasons": ["yazı "tamam" dedi ama doğrulanmadı"], "kind": "work", '
           '"missing": "sayfayı açıp "Başla" düğmesine basarak bak", "fix_hint": "tarayıcıda dene"}')
    v, _ = _evaluate([bad])
    check(not v.accepted and v.rejection == "work" and v.score == 30 and not v.skipped, f"{v}")
    check(v.missing == 'sayfayı açıp "Başla" düğmesine basarak bak' and v.fix_hint == "tarayıcıda dene", f"{v}")
    check(recovery.should_retry(v, 0), "a recovered work rejection still sends her back to the tools")
    # fenced / chatty output, truncated output
    check(critic.parse_verdict('Tamam:\n```json\n{"accepted": true, "score": 90}\n```\nbitti')["score"] == 90, "fence")
    check(critic.parse_verdict('{"accepted": false, "score": 20, "reasons": ["x"')["accepted"] is False, "truncated")


def test_json_mode_requested_and_garbage_is_never_an_acceptance():
    v, seen = _evaluate(['{"accepted": true, "score": 88}'])
    check(seen[0].get("response_format") == {"type": "json_object"}, "JSON mode is requested like the red-line judge")
    # garbage once, then valid: the one retry reads it
    v, seen = _evaluate(["Tabii, işte değerlendirme: her şey yolunda.", '{"accepted": false, "score": 40, "kind": "work", '
                         '"missing": "bak", "reasons": ["eksik"]}'])
    check(len(seen) == 2 and not v.accepted and v.rejection == "work", f"retry read the second answer: {v} {len(seen)}")
    check("geçerli bir JSON" in seen[1]["messages"][-1]["content"], "the retry says what was wrong")
    # garbage twice: NOT REVIEWED (skipped), never counted as verified; answer may go out, nothing is recorded
    v, seen = _evaluate(["bence iyi", "gerçekten iyi bence"])
    check(len(seen) == 2, "at most one retry")
    check(v.skipped == "parse" and v.score == 0 and v.accepted is True, f"not reviewed: {v}")
    check(v.rejection == "" and not recovery.should_retry(v, 0), "no tool round, no rollback path for an unread verdict")
    # no `accepted` anywhere -> not an acceptance either
    v, _ = _evaluate(['{"score": 90, "reasons": ["iyi"]}', '{"score": 90}'])
    check(v.skipped == "parse" and v.score == 0, f"{v}")
    # a gateway error is not retried (Eray is not kept waiting) and stays not-reviewed
    v, seen = _evaluate([TimeoutError("yavaş")])
    check(v.skipped.startswith("error") and len(seen) == 1, f"{v}")
    # downstream: a skipped verdict is never recorded as an accepted outcome (brain_agent `outcome`)
    ans, calls, out = _verify(critic.Verdict(accepted=True, score=0, skipped="parse"))
    check(out.get("accepted") is False and calls["ask"] == 0 and "Not:" not in ans, f"{out} {calls} {ans!r}")


def test_unrun_artifact_takes_the_work_path():
    """Live 2026-11-29 19:48 / 19:51: she wrote a game and said "bitti" after open_target only; later read the file and
    said "doğru çıktı". The rule lives in the critic's prompt; the model's `work` verdict then drives the existing path."""
    sys_prompt = critic._SYS
    check("ÇALIŞTIRILMAK YA DA GÖRÜLMEK" in sys_prompt and 'kind="work"' in sys_prompt, "rule 9 is in the prompt")
    check("OKUMAK bunun kanıtı değildir" in sys_prompt and "denemedim" in sys_prompt, "reading is no proof; honest 'not tried'")
    tools = [{"name": "write_file", "ok": True, "preview": "Yazıldı (doğrulandı): oyun.html"},
             {"name": "open_target", "ok": True, "preview": "Uygulama açıldı (doğrulandı: Chrome)"}]
    verdict = ('{"accepted": false, "score": 45, "reasons": ["oyun yazıldı ve açıldı ama çalıştığı görülmedi"], '
               '"kind": "work", "missing": "sayfayı ekranda görüp üç durumu denemek", "fix_hint": "aç ve dene"}')
    for answer in ("Bitti, tarayıcıda açtım.", "Dosyayı okudum, üç durum da doğru çıktı. Tarayıcıda deneyerek bakmadım."):
        v, seen = _evaluate([verdict], tools, answer)
        check(not v.accepted and v.rejection == "work" and v.missing, f"{v}")
        check("write_file" in seen[0]["messages"][1]["content"] and answer in seen[0]["messages"][1]["content"],
              "the critic sees the answer and the tool evidence")
        check(recovery.should_retry(v, 0) and "sayfayı ekranda görüp" in recovery.build_prompt("g", answer, v),
              "the tool round is told exactly what to look at")
        ans, calls, out = _verify(v)
        check(calls["ask"] >= 1 and calls["rephrase"] == 0, f"she goes on and tries it herself: {calls}")


def test_unverified_only_rejection_never_rolls_back():
    """Rule 9 must not make her delete what she made just because she could not run it."""
    # the structured field is parsed (strict JSON and the field recovery) and only counts on a rejected work verdict
    ok_json = ('{"accepted": false, "score": 45, "reasons": ["çalıştığı görülmedi"], "kind": "work", "unverified": true, '
               '"missing": "sayfayı açıp bak", "fix_hint": "dene"}')
    v, _ = _evaluate([ok_json])
    check(v.unverified is True and v.rejection == "work" and v.as_dict()["unverified"] is True, f"{v}")
    stray = ok_json.replace("çalıştığı görülmedi", 'çalıştığı "görülmedi"')
    check(critic.parse_verdict(stray)["unverified"] is True, "field recovery reads `unverified` too")
    v, _ = _evaluate([stray])
    check(v.unverified is True and not v.accepted, f"{v}")
    wrong = ok_json.replace('"unverified": true', '"unverified": false')
    v, _ = _evaluate([wrong])
    check(v.unverified is False, "work that is actually wrong is not unverified")
    v, _ = _evaluate([ok_json.replace('"accepted": false', '"accepted": true').replace('"score": 45', '"score": 80')])
    check(v.unverified is False, "an accepted verdict is never unverified")
    v, _ = _evaluate([ok_json.replace('"kind": "work"', '"kind": "wording"')])
    check(v.unverified is False, "wording is never unverified")
    check("\"unverified\"" in critic._SYS, "documented in the prompt")

    unv = critic.Verdict(accepted=False, score=45, reasons=["çalıştığı görülmedi"], rejection="work",
                         missing="sayfayı açıp üç durumu dene", unverified=True)
    rolled = []
    ans, calls, out = _verify(unv, rolled=rolled)
    check(calls["ask"] >= 1, f"she still goes and tries it first: {calls}")
    check(rolled == [], f"the files stay: {rolled}")
    fact = " ".join(calls["facts"])
    check(ans == "Kendi sözüm." and len(calls["facts"]) == 1, f"her own words, no canned note: {ans!r}")
    check("çalıştırılıp görülmemesi" in fact and "dosyalar yerinde" in fact and "sayfayı açıp üç durumu dene" in fact
          and "geri alındı" not in fact, fact)
    check(out.get("accepted") is False, f"still not recorded as verified: {out}")

    # the work is actually wrong: today's rollback and note
    wrong_v = critic.Verdict(accepted=False, score=20, reasons=["çıktı yanlış"], rejection="work", missing="x")
    rolled = []
    ans, calls, out = _verify(wrong_v, rolled=rolled)
    fact = " ".join(calls["facts"])
    check(len(rolled) == 1 and ans == "Kendi sözüm." and "1 dosya değişikliği geri alındı" in fact
          and "dosyalar yerinde" not in fact and "çıktı yanlış" in fact, f"{rolled} {ans!r} {fact}")


# --- live 2026-11-29 21:25: rejected (kind=work) -> recovery -> accepted, yet the ledger closed the job "başarısız" ---
def _ledger_turn(tool_events, verdicts, answer="Sekiz dosya türüne göre alt klasörlerde.", ok=True, recovery=False):
    """One real user turn through lane.begin_turn / start_agent_audit / end_turn with scripted tool + critic events.
    `tool_events` = [(name, status)]; `verdicts` = [dict]; returns the turn's ledger item."""
    from types import SimpleNamespace

    from core import agent_events as ae
    from core.mind import commitments as C
    from core.turn import lane as L

    L._OWNERS.clear()
    L.begin_turn()
    tid = L.start_agent_audit("klasörü türüne göre ayır", False, SimpleNamespace(lane="tool", capability=None))
    for name, status in tool_events:
        ae.emit("tool_finished", task_id=tid, name=name, ok=status == "ok", status=status)
    inner = tid
    for i, v in enumerate(verdicts):
        if recovery and i == 1:   # the nested recovery ask: its own task id inside the same user turn
            inner = L.start_agent_audit("düzeltme", False, SimpleNamespace(lane="tool", capability=None))
        ae.emit("critic_verdict", task_id=inner, **v)
    L.end_turn(answer, ok)
    return next(x for x in reversed(C._ITEMS) if x.get("goal", "").startswith("klasörü"))


def test_ledger_final_state_of_the_turn():
    import tempfile as _tf

    from core.mind import commitments as C

    C.reset_for_tests(os.path.join(_tf.mkdtemp(prefix="ck_ledger_"), "c.json"))
    rej = dict(accepted=False, score=45, skipped="", rejection="work", unverified=True, missing="list_dir")
    acc = dict(accepted=True, score=90, skipped="", rejection="work", unverified=False, missing="")
    live = [("list_dir", "ok"), ("run_powershell", "blocked"), ("run_powershell", "ok")]
    # the exact live sequence: gate refused one command, the next moved the files, critic rejected, recovery looked, accepted
    it = _ledger_turn(live + [("list_dir", "ok")] * 5, [rej, acc], recovery=True)
    check(it["status"] == "yapıldı" and not it.get("denenmedi"), f"recovered + accepted is done: {it}")
    # accepted without any rejection in between: same
    it = _ledger_turn(live, [acc])
    check(it["status"] == "yapıldı", f"{it}")
    # the failure came AFTER the last effect: still failed even though the critic accepted an honest report
    it = _ledger_turn([("run_powershell", "ok"), ("run_powershell", "blocked")], [acc])
    check(it["status"] == "başarısız", f"{it}")
    # a read-only success after a failed action does not supersede it
    it = _ledger_turn([("run_powershell", "blocked"), ("list_dir", "ok")], [acc])
    check(it["status"] == "başarısız", f"{it}")
    # real failure: the critic rejected the work as wrong (not just untried) -> failed as before
    wrong = dict(rej, unverified=False)
    it = _ledger_turn(live, [wrong])
    check(it["status"] == "başarısız", f"{it}")
    # no critic verdict at all (skipped / read-only turn): every status stands as before
    it = _ledger_turn(live, [])
    check(it["status"] == "başarısız", f"{it}")
    it = _ledger_turn(live, [dict(acc, skipped="economy_mode")])
    check(it["status"] == "başarısız", f"{it}")
    # a failed turn (exception) is failed whatever the verdict
    it = _ledger_turn(live, [acc], ok=False)
    check(it["status"] == "başarısız", f"{it}")


def test_ledger_unrun_is_done_untried_not_failed():
    import tempfile as _tf

    from core.mind import commitments as C

    C.reset_for_tests(os.path.join(_tf.mkdtemp(prefix="ck_ledger_"), "c.json"))
    rej = dict(accepted=False, score=45, skipped="", rejection="work", unverified=True, missing="sayfayı açıp bak")
    it = _ledger_turn([("write_file", "ok"), ("open_target", "ok")], [rej, rej], answer="Oyunu yazdım ve açtım.",
                      recovery=True)
    check(it["status"] == "yapıldı" and it.get("denenmedi") is True, f"made but untried: {it}")
    line = C.prompt_line()
    check("denenmedi" in line and "yapıldı, doğrulandı" not in line, line)
    # a refused command earlier in an untried turn does not turn it into a failure either
    it = _ledger_turn([("run_powershell", "blocked"), ("write_file", "ok")], [rej])
    check(it["status"] == "yapıldı" and it.get("denenmedi"), f"{it}")
    # a rollback in the same turn makes it unverified again (the work is gone)
    from core import agent_events as ae
    from core.turn import lane as L
    from types import SimpleNamespace

    L._OWNERS.clear()
    L.begin_turn()
    tid = L.start_agent_audit("klasörü rollback", False, SimpleNamespace(lane="tool", capability=None))
    ae.emit("tool_finished", task_id=tid, name="write_file", ok=True, status="ok")
    ae.emit("critic_verdict", task_id=tid, **rej)
    ae.emit("recovery_rollback", task_id=tid, files=1)
    L.end_turn("x", True)
    it = next(x for x in reversed(C._ITEMS) if x.get("goal", "").startswith("klasörü rollback"))
    check(it["status"] == "başarısız" and not it.get("denenmedi"), f"{it}")
    # the failed job's line carries what was actually reported, not just the status word
    C.on_turn_done("x", "Klasörü düzenleyemedim, hiçbir dosya taşınmadı.", ["error"], lane="tool")
    line = C.prompt_line()
    check("başarısız (son raporun: «Klasörü düzenleyemedim" in line, line)


def test_cancel_of_old_job_does_not_leak_to_the_new_one():
    import tempfile as _tf

    from core.mind import commitments as C

    C.reset_for_tests(os.path.join(_tf.mkdtemp(prefix="ck_ledger_"), "c.json"))
    old = C.on_turn_done("eski klasör işi", "Taşıma ertelendi.", ["ok", "deferred"], lane="tool")
    check(old["status"] == "açık", f"{old}")
    # same utterance: understanding says vazgec[old id] + a new goal -> the cancel runs first, by identity
    check(C.cancel(old["id"])["status"] == "vazgeçildi", "old cancelled")
    new_id = C.begin("baştan yap", task_id="t-new")
    # a stray id-less drop after the new job began closes nothing that is running
    check(C.cancel_latest() is None or C.cancel_latest()["id"] != new_id, "cancel_latest never closes the running job")
    done = C.on_turn_done("", "Bitti.", ["ok"], task_id="t-new")
    by_id = {x["id"]: x for x in C._ITEMS}
    check(by_id[old["id"]]["status"] == "vazgeçildi" and by_id[new_id]["status"] == "yapıldı", f"{by_id}")
    check(done["id"] == new_id, "the result is written to the new job only")


def test_critic_thinks_and_never_skips_in_economy_mode():
    """D8 (audit 2026-12-13): the judge of Eray's tool turns thinks (adaptive) with room for it, and economy mode no
    longer auto-accepts; a failed call still lets the answer out (fail-open) but never as verified."""
    from core.llm.providers import anthropic_provider as AP
    from core.model_policy import agent_settings

    prof = AP.profile_for("critic", "claude-sonnet-5-5")
    check(prof["thinking"]["type"] == "adaptive" and prof["effort"] in ("high", "xhigh"), prof)
    check(int(agent_settings("critic").get("max_tokens") or 0) >= 4000, agent_settings("critic"))
    req, _, _ = AP._build_request({"model": "claude-sonnet-5-5", "_lucy_purpose": "critic", "max_tokens": 420,
                                   "messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "u"}]},
                                  False)
    check(req["thinking"]["type"] == "adaptive" and req["max_tokens"] >= 4000, "a small cap never starves thinking")
    seen = []

    def create(purpose, **kw):
        seen.append(kw)
        return _resp('{"accepted": false, "score": 30, "reasons": ["kanıt yok"], "kind": "work"}')

    with patch("core.llm_gateway.create", create), patch("core.agents.critic.agent_settings", lambda n: {}), \
            patch("core.metrics.economy_mode", lambda: True):
        v = critic.evaluate("g", "Bitti.", {}, [{"name": "type", "ok": True, "preview": "x"}])
    check(len(seen) == 1 and not v.accepted and v.skipped != "economy_mode", f"economy mode judges too: {v}")

    def boom(purpose, **kw):
        raise TimeoutError("yavaş")

    with patch("core.llm_gateway.create", boom), patch("core.agents.critic.agent_settings", lambda n: {}):
        v = critic.evaluate("g", "Bitti.", {}, [{"name": "type", "ok": True, "preview": "x"}])
    check(v.accepted and v.skipped.startswith("error:"), f"fail-open, but marked not reviewed: {v}")


def test_done_claim_against_refused_tool_or_unapplied_control():
    """eval 2026-12-13 i2: «Hatırlatıcıyı kuramadım … VAN 1067 hatasını yarına erteledim» passed the critic ("accepted it
    only at chat level"): the critic did not see that the `beklet` was never applied. Now the system's own job-control
    outcome is evidence, and the rule names a done-claim against a refused/failed tool or a "not applied" record."""
    import threading
    from types import SimpleNamespace
    fact = "Eray is4 işi için «beklet» istedi; görev denetimi bunu uygulamadı: yaptım deme."
    ev = critic._evidence({"facts": [fact]}, [{"name": "schedule_job", "ok": True, "preview": "[ARAÇ KAPALI] ..."}])
    check("SİSTEM KAYITLARI" in ev and "uygulamadı" in ev and "schedule_job" in ev, ev)
    check("SİSTEM KAYITLARI" not in critic._evidence({}, []), "no facts -> no section")
    check("YAPILDI DENEN EYLEM" in critic._SYS and "sohbette kabul" in critic._SYS, "rule 10 is in the judge prompt")

    from core import brain as B
    box = {"ev": threading.Event(), "anlam": SimpleNamespace(), "applied": []}
    check(B._control_facts(box) == [], "understanding not landed -> no facts")
    box["ev"].set()
    with patch("core.understanding.capabilities.control_facts", lambda a: [fact]):
        check(B._control_facts(box) == [fact], "chat lane / escalated turn gets the control outcome")
        check(B._control_facts(box, SimpleNamespace(hint="x " + fact)) == [], "a tool-lane plan hint already carries it")
        check(B._control_facts(box, None, have=fact) == [], "never twice in the dynamic block")
    from core.understanding import capabilities as C
    check(C.control_facts(None) == [], "no Anlam -> []")
    src = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    check("facts=_control_facts(anlam_box)" in src, "the critic call carries the control facts")
    agent_src = (ROOT / "core" / "brain_agent.py").read_text(encoding="utf-8")
    check("calls=None, facts=None" in agent_src and '"facts": list(facts)' in agent_src, "verify passes facts to the critic")


def test_critic_sees_the_result_text_not_the_110_char_preview():
    """Work eval 2026-12-14: a directory listing puts the sizes an answer quotes past character 110 of the result; the critic
    read only the preview, rejected the true claim as "no evidence", the turn re-ran and she confessed an invented number."""
    listing = "[KLASÖR: C:\\Users\\Eray\\Desktop\\Lucy_Deneme]\n" + "\n".join(
        f"- dosya{i}.txt [{i * 10} B]" for i in range(1, 9)) + "\n- ozet.docx [36723 B]"
    calls = [("list_dir", {"path": "masaüstü/Lucy_Deneme"}, f'<dis_veri kaynak="list_dir">\n{listing}\n</dis_veri>')]
    ev = critic._evidence(None, [{"name": "list_dir", "ok": True, "preview": listing[:140]}], calls=calls)
    check("ozet.docx [36723 B]" in ev and "ok=True" in ev, f"the full listing reaches the critic: {ev[-120:]}")
    old = critic._evidence(None, [{"name": "list_dir", "ok": True, "preview": listing[:140]}])
    check("36723" not in old, "without the calls the preview alone cannot show the sizes (the old gap)")
    check("KISALTILMIŞTIR" in critic._SYS, "the critic is told evidence lines are excerpts")
    seen = {}

    def fake_create(purpose, **kw):
        seen["user"] = kw["messages"][1]["content"]

        class M:
            content = '{"accepted": true, "score": 90, "reasons": []}'

        class C:
            message = M()

        class R:
            choices = [C()]
            model = "fake"
        return R()

    with patch("core.llm_gateway.create", fake_create):
        v = critic.evaluate("en büyük dosya hangisi", "ozet.docx", None,
                            [{"name": "run_powershell", "ok": True, "preview": "x"}], calls=calls)
    check(v.accepted and "36723" in seen["user"], "evaluate hands the calls to the critic prompt")
    agent_src = (ROOT / "core" / "brain_agent.py").read_text(encoding="utf-8")
    check("tool_log=tools, calls=calls)" in agent_src, "the verify loop passes the turn's calls on")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok   {name}")
    print(f"CRITIC KIND TESTI GECTI ({PASS} kontrol)")
