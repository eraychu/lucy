"""Narrow temp-dir tests for tools/local.py write/edit hardening."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.tool_result import verified  # noqa: E402
from core.turn import effect_verify, voice_draft  # noqa: E402
from tools import local  # noqa: E402


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="jarvis_local_hardening_"))
    try:
        # Edit preserves BOM and untouched mixed line endings; LF old_text matches stored CRLF.
        bom_target = tmp / "bom.txt"
        raw = b"\xef\xbb\xbfalpha\r\nbeta\ngamma\rdelta\r\nend\n"
        bom_target.write_bytes(raw)
        replacement = "BETA\nGAMA"
        res = local.edit_file(str(bom_target), "beta\ngamma\rdelta", "BETA\nGAMA")
        assert res.startswith("Başarılı:"), res
        want = b"\xef\xbb\xbf" + ("alpha\r\n" + replacement + "\r\nend\n").encode("utf-8")
        assert bom_target.read_bytes() == want, bom_target.read_bytes()

        # Identical overwrite/edit are no-ops: no write, no marker, distinct result.
        same = tmp / "same.txt"
        content = "aynı\nikinci\n"
        res = local.write_file(str(same), content)
        assert "Başarılı" in res and verified(res, "write_file"), res
        before_bytes = same.read_bytes()
        before_stat = same.stat()
        with patch.object(Path, "write_text", side_effect=AssertionError("must not write")), \
                patch.object(effect_verify, "mark_verified", side_effect=AssertionError("must not mark")):
            res = local.write_file(str(same), content)
        assert "Değişiklik yok" in res and "yazma atlandı" in res, res
        assert "Başarılı" not in res and not verified(res, "write_file"), res
        after_stat = same.stat()
        assert same.read_bytes() == before_bytes, "same-content overwrite changed bytes"
        assert (after_stat.st_ino, after_stat.st_size, after_stat.st_mtime_ns) == (
            before_stat.st_ino, before_stat.st_size, before_stat.st_mtime_ns), "same-content overwrite touched file"

        with patch.object(Path, "write_text", side_effect=AssertionError("must not write")), \
                patch.object(effect_verify, "mark_verified", side_effect=AssertionError("must not mark")):
            res = local.edit_file(str(same), "ikinci", "ikinci")
        assert "Değişiklik yok" in res and "düzenleme atlandı" in res, res
        assert "Başarılı" not in res and not verified(res, "edit_file"), res
        after_stat = same.stat()
        assert (after_stat.st_ino, after_stat.st_size, after_stat.st_mtime_ns) == (
            before_stat.st_ino, before_stat.st_size, before_stat.st_mtime_ns), "same-content edit touched file"

        # Append verifies exact tail/bytes; empty append still writes and verifies.
        append = tmp / "append.txt"
        res = local.write_file(str(append), "baş\n", mode="append")
        assert "Başarılı (doğrulandı)" in res, res
        with effect_verify.per_call() as ev:
            res = local.write_file(str(append), "son\n", mode="append")
        assert "Başarılı (doğrulandı)" in res and ev.tool == "write_file", (res, ev.tool)
        assert append.read_bytes() == "baş\nson\n".replace("\n", os.linesep).encode("utf-8")
        before_append = append.read_bytes()
        with effect_verify.per_call() as ev_empty:
            res = local.write_file(str(append), "", mode="append")
        assert "Başarılı (doğrulandı)" in res and ev_empty.tool == "write_file", (res, ev_empty.tool)
        assert append.read_bytes() == before_append
        with patch.object(local, "_written", return_value=False), \
                patch.object(effect_verify, "mark_verified", side_effect=AssertionError("must not mark")):
            res = local.write_file(str(append), "x", mode="append")
        assert res.startswith("DOĞRULANAMADI:"), res

        # Invalid UTF-8 edit fails closed without touching bytes.
        invalid = tmp / "invalid.txt"
        invalid_bytes = b"alpha\xffbeta\r\n"
        invalid.write_bytes(invalid_bytes)
        with patch.object(effect_verify, "mark_verified", side_effect=AssertionError("must not mark")):
            res = local.edit_file(str(invalid), "alpha", "ALPHA")
        assert res.startswith("DOSYA DÜZENLEME HATASI:") and "geçerli UTF-8" in res, res
        assert "dokunulmadı" in res and invalid.read_bytes() == invalid_bytes, res

        # Unencodable lone surrogates fail before any write/edit side effect.
        bad = "ok\ud800bad"
        new_path = tmp / "surrogate-new.txt"
        with patch.object(effect_verify, "mark_verified", side_effect=AssertionError("must not mark")):
            res = local.write_file(str(new_path), bad)
        assert res.startswith("DOSYA YAZMA HATASI:") and "kodlanamıyor" in res, res
        assert not new_path.exists(), "invalid content created a file"
        existing = tmp / "surrogate-existing.txt"
        local.write_file(str(existing), "safe\n")
        existing_bytes = existing.read_bytes()
        for call in (
            lambda: local.write_file(str(existing), bad),
            lambda: local.write_file(str(existing), bad, mode="append"),
            lambda: local.edit_file(str(existing), "safe", bad),
        ):
            with patch.object(effect_verify, "mark_verified", side_effect=AssertionError("must not mark")):
                res = call()
            assert "kodlanamıyor" in res and "dokunulmadı" in res, res
            assert existing.read_bytes() == existing_bytes, "invalid content modified existing file"

        # Stale dispatch refuses write/append/edit and does not create parents.
        stale_nested = tmp / "stale-dir" / "new.txt"
        stale_existing = tmp / "stale-existing.txt"
        local.write_file(str(stale_existing), "keep\n")
        stale_bytes = stale_existing.read_bytes()
        for call, expected_tool in (
            (lambda: local.write_file(str(stale_nested), "new"), "write_file"),
            (lambda: local.write_file(str(stale_existing), "new"), "write_file"),
            (lambda: local.write_file(str(stale_existing), "new", mode="append"), "write_file"),
            (lambda: local.edit_file(str(stale_existing), "keep", "changed"), "edit_file"),
        ):
            with patch.object(voice_draft, "may_dispatch", return_value=False), \
                    patch.object(effect_verify, "note_skipped") as skipped, \
                    patch.object(Path, "write_text", side_effect=AssertionError("must not write")), \
                    patch.object(effect_verify, "mark_verified", side_effect=AssertionError("must not mark")):
                res = call()
            assert res == voice_draft.STALE and "İşlem başlamadı" in res, res
            assert skipped.call_count == 1 and skipped.call_args.args[0] == expected_tool, skipped.call_args_list
            assert skipped.call_args.args[2] == "stale", skipped.call_args_list
        assert not stale_nested.parent.exists(), "stale write created parent directory"
        assert stale_existing.read_bytes() == stale_bytes, "stale operation modified file"

        with patch.object(voice_draft, "may_dispatch", side_effect=RuntimeError("boom")), \
                patch.object(effect_verify, "note_skipped") as skipped:
            res = local.write_file(str(stale_existing), "new")
        assert res == voice_draft.STALE, res
        assert skipped.call_count == 1 and stale_existing.read_bytes() == stale_bytes

        # Target resolution/state change between entry and effect refuses without writing.
        target_a = tmp / "target-a.txt"
        target_b = tmp / "target-b.txt"
        target_a.write_bytes(b"AAA\r\n")
        target_b.write_bytes(b"BBB\r\n")
        with patch.object(local, "_resolve_path", side_effect=[target_a, target_b, target_b]), \
                patch.object(effect_verify, "mark_verified", side_effect=AssertionError("must not mark")):
            res = local.write_file(str(target_a), "new")
        assert res.startswith("YAPILMADI — hedef değişti:") and "dokunulmadı" in res, res
        assert target_a.read_bytes() == b"AAA\r\n" and target_b.read_bytes() == b"BBB\r\n"

        dispatch_calls = {"n": 0}

        def mutate_before_guard(tool, args=None):
            dispatch_calls["n"] += 1
            if dispatch_calls["n"] == 2:
                target_a.write_bytes(b"swapped\r\n")
            return ""

        with patch.object(local, "_dispatch_refusal", side_effect=mutate_before_guard), \
                patch.object(effect_verify, "mark_verified", side_effect=AssertionError("must not mark")):
            res = local.edit_file(str(target_a), "AAA", "edited")
        assert res.startswith("YAPILMADI — hedef değişti:") and "dokunulmadı" in res, res
        assert target_a.read_bytes() == b"swapped\r\n"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("OK: local file hardening tests passed")


if __name__ == "__main__":
    main()
