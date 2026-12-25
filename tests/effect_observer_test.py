"""Tests for the dispatch effect observer (core/turn/effect_verify.py) and local readback evidence."""
from __future__ import annotations

import builtins
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.turn import effect_verify, telemetry  # noqa: E402
from tools import local  # noqa: E402


def _one(rows, stage):
    found = [r for r in rows if r.get("stage") == stage]
    assert len(found) == 1, (stage, found)
    return found[0]


def _fake(result=None, exc=None):
    calls = []

    def fn(name, args, question=""):
        calls.append((name, args, question))
        if exc is not None:
            raise exc
        return result

    return fn, calls


def _counting_open(target: Path, stats: dict):
    real_open = builtins.open

    class Wrapped:
        def __init__(self, fh):
            self._fh = fh

        def read(self, n=-1):
            data = self._fh.read(n)
            stats["bytes"] += len(data)
            stats["reads"] += 1
            return data

        def seek(self, *a):
            stats["seeks"].append(a)
            return self._fh.seek(*a)

        def tell(self):
            return self._fh.tell()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return self._fh.__exit__(*a)

        def __getattr__(self, item):
            return getattr(self._fh, item)

    def wrapper(file, mode="r", *a, **kw):
        fh = real_open(file, mode, *a, **kw)
        if str(file) == str(target) and "r" in mode and "b" in mode:
            return Wrapped(fh)
        return fh

    def restore():
        builtins.open = real_open

    return wrapper, restore


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="jarvis_effect_obs_"))
    log_path = tmp / "telemetry.jsonl"
    original_path = telemetry._path
    telemetry._path = lambda: log_path

    def run_case(root_id, action):
        with telemetry.bind_root(root_id):
            with telemetry.attempt_scope():
                action()
                snap = telemetry.current_counters().snapshot()
        rows = telemetry.read_events(log_path, root_id)
        return rows, snap

    try:
        # 1. Real write_file (CRLF + empty) and edit_file carry verified evidence.
        target = tmp / "note.txt"
        content = "satır1\nsatır2\n"
        want = content.replace("\n", os.linesep).encode("utf-8")
        write_args = {"path": str(target), "content": content}

        def real_write():
            res = effect_verify.dispatch(
                lambda n, a, q: local.write_file(a["path"], a["content"]), "write_file", write_args, "q")
            assert "Başarılı" in res, res
            assert target.read_bytes() == want

        rows, snap = run_case("turn-real-write", real_write)
        dispatch_ev = _one(rows, "tool_dispatch")
        result_ev = _one(rows, "tool_result")
        assert dispatch_ev["tool_hash"] == telemetry.tool_hash("write_file", write_args)
        assert result_ev["tool_hash"] == dispatch_ev["tool_hash"] == result_ev["call_hash"]
        assert result_ev["status"] == "ok" and result_ev["returned"] is True, result_ev
        assert result_ev["failed"] is False and result_ev["effect_status"] == "verified", result_ev
        assert isinstance(result_ev["duration_ms"], (int, float)) and result_ev["duration_ms"] >= 0.0
        assert snap == {"intent": 0, "admitted": 0, "attempted": 1, "returned": 1, "effect_verified": 1,
                        "effect_unverified": 0, "effect_failed": 0, "not_applicable": 0, "skipped": 0,
                        "interrupted": 0, "failed": 0}, snap

        # A write that the local tool explicitly skipped because the content was already
        # identical must not stop the whole turn as an unverified physical effect.
        same = tmp / "same.txt"
        local.write_file(str(same), "aynı")
        same_args = {"path": str(same), "content": "aynı"}
        proof = effect_verify.TurnEvidence()
        with effect_verify.per_call() as ev:
            res = effect_verify.dispatch(
                lambda n, a, q: local.write_file(a["path"], a["content"]), "write_file", same_args, "")
        proof.observe("write_file", same_args, ev, res)
        assert res.startswith("Değişiklik yok:"), res
        assert not proof.uncertain.is_set() and not proof.missing.is_set(), proof.uncertainty_message()

        empty = tmp / "empty.txt"

        def real_empty():
            res = effect_verify.dispatch(
                lambda n, a, q: local.write_file(a["path"], a["content"]), "write_file",
                {"path": str(empty), "content": ""}, "")
            assert "Başarılı" in res, res
            assert empty.read_bytes() == b""
            res2 = effect_verify.dispatch(
                lambda n, a, q: local.write_file(a["path"], a["content"], a.get("mode", "overwrite")),
                "write_file", {"path": str(empty), "content": "", "mode": "append"}, "")
            assert "Başarılı" in res2, res2
            assert empty.read_bytes() == b""

        rows, snap = run_case("turn-real-empty", real_empty)
        results = [r for r in rows if r.get("stage") == "tool_result"]
        assert len(results) == 2 and all(r["effect_status"] == "verified" for r in results), results
        assert snap["effect_verified"] == 2, snap

        editable = tmp / "edit.txt"
        local.write_file(str(editable), "alpha\nbeta\n")

        def real_edit():
            res = effect_verify.dispatch(
                lambda n, a, q: local.edit_file(a["path"], a["old_text"], a["new_text"]), "edit_file",
                {"path": str(editable), "old_text": "beta", "new_text": "gama"}, "")
            assert "Başarılı" in res, res
            assert editable.read_text(encoding="utf-8") == "alpha\ngama\n"

        rows, snap = run_case("turn-real-edit", real_edit)
        result_ev = _one(rows, "tool_result")
        assert result_ev["effect_status"] == "verified" and result_ev["status"] == "ok", result_ev
        assert snap["effect_verified"] == 1 and snap["failed"] == 0, snap

        # 2. Fake OK text with no real readback stays unverified; marker is scoped per dispatch.
        fake, calls = _fake(result="Başarılı (doğrulandı): sahte yazıldı")
        missing = tmp / "nope.txt"

        def fake_ok():
            res = effect_verify.dispatch(fake, "write_file", {"path": str(missing), "content": "x"}, "")
            assert res == "Başarılı (doğrulandı): sahte yazıldı"

        rows, snap = run_case("turn-fake-ok", fake_ok)
        result_ev = _one(rows, "tool_result")
        assert result_ev["status"] == "ok" and result_ev["returned"] is True, result_ev
        assert result_ev["failed"] is False and result_ev["effect_status"] == "unverified", result_ev
        assert not missing.exists()
        assert snap["effect_unverified"] == 1 and snap["effect_verified"] == 0, snap
        assert len(calls) == 1

        # 2b. Per-call evidence: real readback verifies; fake OK is dispatched but unverified.
        ev_target = tmp / "evidence.txt"
        fake3, _ = _fake(result="Başarılı (doğrulandı): sahte kanıt")

        def per_call_check():
            with effect_verify.per_call() as ev:
                res = effect_verify.dispatch(
                    lambda n, a, q: local.write_file(a["path"], a["content"]), "write_file",
                    {"path": str(ev_target), "content": "gerçek"}, "")
                assert "Başarılı" in res, res
                assert ev.dispatched and effect_verify.verified_for(ev, "write_file"), ev.tool
                assert ev.tool == "write_file" and ev.verified, ev.tool
            with effect_verify.per_call() as ev_fake:
                res = effect_verify.dispatch(
                    fake3, "write_file", {"path": str(tmp / "missing_ev.txt"), "content": "x"}, "")
                assert "Başarılı" in res, res
                assert ev_fake.dispatched and ev_fake.verified is False, ev_fake
                assert not effect_verify.verified_for(ev_fake, "write_file")

        rows, snap = run_case("turn-per-call-evidence", per_call_check)
        results = [r for r in rows if r.get("stage") == "tool_result"]
        assert [r["effect_status"] for r in results] == ["verified", "unverified"], results

        scope_target = tmp / "scope.txt"
        fake2, _ = _fake(result="Başarılı (doğrulandı): ikinci sahte")

        def scope_check():
            effect_verify.dispatch(
                lambda n, a, q: local.write_file(a["path"], a["content"]), "write_file",
                {"path": str(scope_target), "content": "a"}, "")
            effect_verify.dispatch(fake2, "write_file", {"path": str(scope_target), "content": "b"}, "")

        rows, snap = run_case("turn-scope", scope_check)
        results = [r for r in rows if r.get("stage") == "tool_result"]
        assert len(results) == 2, results
        assert results[0]["effect_status"] == "verified" and results[1]["effect_status"] == "unverified", results

        # 3. Denied and exception: no retry, failed recorded, no verified claim.
        denied, calls = _fake(result="Kullanıcı onay vermedi: yapılmadı.")
        denied_path = tmp / "denied.txt"

        def denied_case():
            res = effect_verify.dispatch(denied, "write_file", {"path": str(denied_path), "content": "x"}, "")
            assert res.startswith("Kullanıcı onay vermedi")

        rows, snap = run_case("turn-denied", denied_case)
        result_ev = _one(rows, "tool_result")
        assert result_ev["status"] == "denied" and result_ev["returned"] is True, result_ev
        assert result_ev["failed"] is True and result_ev["effect_status"] == "unverified", result_ev
        assert snap["attempted"] == 1 and snap["returned"] == 1 and snap["failed"] == 1, snap
        assert snap["effect_unverified"] == 1 and snap["effect_verified"] == 0, snap
        assert len(calls) == 1 and not denied_path.exists()

        boom, calls = _fake(exc=RuntimeError("boom"))

        def exception_case():
            try:
                effect_verify.dispatch(boom, "write_file", {"path": str(tmp / "exc.txt"), "content": "x"}, "")
            except RuntimeError as exc:
                assert str(exc) == "boom"
            else:
                raise AssertionError("exception was not propagated")

        rows, snap = run_case("turn-exception", exception_case)
        result_ev = _one(rows, "tool_result")
        assert result_ev["status"] == "error" and result_ev["returned"] is False, result_ev
        assert result_ev["failed"] is True and result_ev["effect_status"] == "unverified", result_ev
        assert snap["attempted"] == 1 and snap["returned"] == 0 and snap["failed"] == 1, snap
        assert snap["effect_unverified"] == 1 and snap["effect_verified"] == 0, snap
        assert len(calls) == 1

        # 4. Reads are not_applicable via chain._reads.
        reader, _ = _fake(result="dosya içeriği")

        def read_case():
            effect_verify.dispatch(reader, "read_file", {"path": str(target)}, "")

        rows, snap = run_case("turn-read", read_case)
        result_ev = _one(rows, "tool_result")
        assert result_ev["status"] == "ok" and result_ev["effect_status"] == "not_applicable", result_ev
        assert result_ev["effect_reason"] == "read_only", result_ev
        assert snap["not_applicable"] == 1 and snap["effect_unverified"] == 0, snap

        # 5. Append/overwrite on huge files reads only bounded bytes from disk (no full readback).
        big = tmp / "big.txt"
        prefix = b"0123456789abcdef\n" * 20000
        big.write_bytes(prefix)
        add = "ek\n"
        want_add = add.replace("\n", os.linesep).encode("utf-8")
        stats = {"bytes": 0, "reads": 0, "seeks": []}
        wrapper, restore = _counting_open(big, stats)
        builtins.open = wrapper
        try:
            def append_big():
                res = effect_verify.dispatch(
                    lambda n, a, q: local.write_file(a["path"], a["content"], a.get("mode", "overwrite")),
                    "write_file", {"path": str(big), "content": add, "mode": "append"}, "")
                assert "Başarılı" in res, res

            rows, snap = run_case("turn-append-big", append_big)
        finally:
            restore()
        assert big.read_bytes() == prefix + want_add
        assert stats["bytes"] == len(want_add), stats
        assert stats["reads"] == 1, stats
        assert any(a == (0, os.SEEK_END) for a in stats["seeks"]), stats
        assert _one(rows, "tool_result")["effect_status"] == "verified"

        big2 = tmp / "big2.txt"
        big2.write_bytes(b"y" * 300000)
        small = "küçük\n"
        want_small = small.replace("\n", os.linesep).encode("utf-8")
        stats2 = {"bytes": 0, "reads": 0, "seeks": []}
        wrapper2, restore2 = _counting_open(big2, stats2)
        builtins.open = wrapper2
        try:
            def overwrite_big():
                res = effect_verify.dispatch(
                    lambda n, a, q: local.write_file(a["path"], a["content"]), "write_file",
                    {"path": str(big2), "content": small}, "")
                assert "Başarılı" in res, res

            rows, snap = run_case("turn-overwrite-big", overwrite_big)
        finally:
            restore2()
        assert big2.read_bytes() == want_small
        assert stats2["bytes"] == len(want_small), stats2
        assert stats2["reads"] == 1, stats2
        assert _one(rows, "tool_result")["effect_status"] == "verified"

        # 6. Browser evidence: wrapped failure notes mark uncertainty, while page body text or a fake
        # success claim neither marks uncertainty nor qualifies as verified evidence.
        type_msg = "Hedef alandaki son değeri doğrulayamadım. Burada durdum."
        click_msg = "Hedefte beklenen değişikliği doğrulayamadım. Burada durdum."
        failures = (
            "DOĞRULANAMADI — alan değeri farklı veya öğe artık okunamıyor. Yeniden yazmadan kontrol et.",
            "TARAYICI ZAMAN AŞIMI: İşlem 35 saniyede tamamlanamadı; otomatik yeniden deneme yapılmaz.",
        )
        for name, expected_msg in (("browser_type", type_msg), ("browser_click", click_msg)):
            for failure in failures:
                proof = effect_verify.TurnEvidence()
                with effect_verify.per_call() as ev:
                    proof.observe(name, {}, ev, f'<dis_veri kaynak="{name}">\n{failure}\n</dis_veri>')
                assert proof.uncertain.is_set() and proof.verified == [], (name, failure)
                assert proof.uncertainty_message() == expected_msg, proof.uncertainty_message()

            page = ("[TARAYICI] Başlık: Örnek\nURL: https://example.test\n"
                    "[GÖRÜNÜR METİN ÖZETİ]:\nDOĞRULANAMADI — sayfadaki metin\nTARAYICI ZAMAN AŞIMI: sayfa metni")
            proof = effect_verify.TurnEvidence()
            with effect_verify.per_call() as ev:
                proof.observe(name, {}, ev, f'<dis_veri kaynak="{name}">\n{page}\n</dis_veri>')
            assert not proof.uncertain.is_set() and proof.verified == [], name

            proof = effect_verify.TurnEvidence()
            with effect_verify.per_call() as ev:
                proof.observe(
                    name, {}, ev,
                    f'<dis_veri kaynak="{name}">\nBaşarılı (doğrulandı): {name} tamamlandı\n</dis_veri>')
            assert not proof.uncertain.is_set() and proof.verified == [], name

        print("OK: effect observer tests passed (write, empty, CRLF, edit, fake, scope, denied, exception, read, bounded IO)")
    finally:
        telemetry._path = original_path
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
