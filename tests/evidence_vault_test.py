"""EvidenceVault + FrameRing.between unit tests (temp dirs, fake frames; no screen capture, no real data/)."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from perception.evidence_vault import EvidenceVault, scrub  # noqa: E402
from perception.frame_ring import Frame, FrameRing  # noqa: E402


def _frame(ts: float, title: str = "Notepad", jpeg: bytes = b"JPEG") -> Frame:
    return Frame(ts=ts, jpeg=jpeg, thumb=b"", dhash=0, title=title, diff=0.0)


def _vault(tmp: str, cap: int = 10_000_000) -> EvidenceVault:
    sens = lambda t: "hassas pencere" if "bank" in t.lower() else ("görüşme" if "meet" in t.lower() else "")  # noqa: E731
    return EvidenceVault(root=Path(tmp) / "ev", cap_bytes=cap, clock=lambda: 50.0, sensitive_fn=sens)


def test_frame_ring_between() -> None:
    r = FrameRing(maxlen=10)
    for t in (1, 2, 3, 4):
        r.add(_frame(float(t)))
    assert [f.ts for f in r.between(2, 3)] == [2.0, 3.0]
    assert r.between(5, 9) == [] and r.between(3, 2) == []


def test_capture_skips_sensitive_and_meeting() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        v = _vault(tmp)
        ring = FrameRing()
        ring.add(_frame(1.0, "Notepad", b"a"))
        ring.add(_frame(2.0, "MyBank - login", b"secret"))
        ring.add(_frame(3.0, "Google Meet", b"call"))
        ring.add(_frame(4.0, "Editor", b"b"))
        got = v.capture_window("m1", 0, 10, frames=ring)
        assert [e.title for e in got] == ["Notepad", "Editor"]
        blobs = [p.read_bytes() for p in (Path(tmp) / "ev").rglob("*.jpg")]
        assert sorted(blobs) == [b"a", b"b"]  # sensitive bytes never hit disk
        ev, why = v.add_frame("m1", _frame(5.0, "bank"), "")
        assert ev is None and why
        ev, why = v.add_frame("m1", _frame(5.0, "x", b""), "")
        assert ev is None


def test_fail_closed_without_shield() -> None:
    """Shield import fails -> default refuses every frame; a raising shield refuses too; untitled is refused."""
    with tempfile.TemporaryDirectory() as tmp:
        saved = sys.modules.get("perception.omni_watch", "<absent>")
        sys.modules["perception.omni_watch"] = None  # type: ignore[assignment]  # import now raises
        try:
            v = EvidenceVault(root=Path(tmp) / "ev")
            ev, why = v.add_frame("m", _frame(1.0, "Notepad", b"a"))
            assert ev is None and why == "gizlilik kalkani yok"
        finally:
            if saved == "<absent>":
                sys.modules.pop("perception.omni_watch", None)
            else:
                sys.modules["perception.omni_watch"] = saved  # type: ignore[assignment]

        def boom(_t: str) -> str:
            raise RuntimeError("shield broke")
        v = EvidenceVault(root=Path(tmp) / "ev", sensitive_fn=boom)
        ev, why = v.add_frame("m", _frame(1.0, "Notepad", b"a"))
        assert ev is None and why
        v = _vault(tmp)
        for title in ("", "   "):
            ev, why = v.add_frame("m", _frame(2.0, title, b"a"))
            assert ev is None and why == "pencere bilinmiyor"
        assert not list((Path(tmp) / "ev").rglob("*.jpg"))


def test_default_shield_blocks_meeting_titles() -> None:
    """The real omni_watch shield (default) refuses call/meeting windows."""
    with tempfile.TemporaryDirectory() as tmp:
        v = EvidenceVault(root=Path(tmp) / "ev")
        from perception.omni_watch import _sensitive_reason
        for title in ("Zoom Meeting", "Microsoft Teams - Toplantı", "Google Meet - abc-defg-hij"):
            assert _sensitive_reason(title), title
            ev, why = v.add_frame("m", _frame(1.0, title, b"a"))
            assert ev is None and why, title
        assert not list((Path(tmp) / "ev").rglob("*.jpg"))


def test_oversize_refused_and_dedup() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        v = _vault(tmp, cap=8)
        ev, why = v.add_frame("m", _frame(1.0, "Notepad", b"x" * 9))
        assert ev is None and why == "disk tavani"
        assert v.add_note("m", "y" * 9) is None
        assert not [p for p in (Path(tmp) / "ev").rglob("*") if p.is_file() and p.name != "index.json"]
        v = _vault(tmp)
        ring = FrameRing()
        ring.add(_frame(1.0, "Notepad", b"a"))
        first = v.capture_window("m", 0, 5, frames=ring)
        again = v.capture_window("m", 0, 5, frames=ring)
        assert first == again and len(v.items("m")) == 1


def test_reload_ids_unique_and_old_entry_evicted() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        v = _vault(tmp)
        a, _ = v.add_frame("m", _frame(1.0, "Notepad", b"a"))
        v2 = _vault(tmp)
        b, _ = v2.add_frame("m", _frame(1.0, "Notepad", b"b"))  # same ms, new process: id must not collide
        assert a.id != b.id and v2.read_bytes(a.id) == b"a" and v2.read_bytes(b.id) == b"b"
        v3 = _vault(tmp, cap=1)  # cap lowered on reload -> evicted at load
        assert v3.usage_bytes() <= 1


def test_orphans_swept_and_tampered_paths_dropped() -> None:
    """Files the index does not list are deleted (cap covers all of disk); a tampered index cannot reach
    files outside the root."""
    with tempfile.TemporaryDirectory() as tmp:
        outside = Path(tmp) / "outside.txt"
        outside.write_bytes(b"keep me")
        v = _vault(tmp)
        ev, _ = v.add_frame("m", _frame(1.0, "Notepad", b"a"))
        root = Path(tmp) / "ev"
        (root / "m" / "stray.jpg").write_bytes(b"orphan")
        (root / "m" / "half.part").write_bytes(b"crash")
        import json
        idx = json.loads((root / "index.json").read_text(encoding="utf-8"))
        bad = dict(idx["items"][0], id="evil", path="../outside.txt")
        idx["items"].append(bad)
        (root / "index.json").write_text(json.dumps(idx), encoding="utf-8")
        v2 = _vault(tmp)
        assert [e.id for e in v2.items()] == [ev.id] and v2.read_bytes("evil") is None
        assert not (root / "m" / "stray.jpg").exists() and not (root / "m" / "half.part").exists()
        assert outside.read_bytes() == b"keep me"
        v2.clear()
        assert outside.exists()


def test_corrupt_index_recovers_from_bak() -> None:
    """Review fix: a corrupt index recovers from index.json.bak; no evidence file is swept."""
    with tempfile.TemporaryDirectory() as tmp:
        v = _vault(tmp)
        ev, _ = v.add_frame("m", _frame(1.0, "Notepad", b"a" * 100))
        root = Path(tmp) / "ev"
        assert (root / "index.json.bak").exists()
        (root / "index.json").write_text("{broken", encoding="utf-8")
        v2 = _vault(tmp)
        assert [e.id for e in v2.items()] == [ev.id] and v2.verify(ev.id)
        assert (root / "index.corrupt").exists() and (root / "index.json").exists()


def test_corrupt_index_and_bak_rebuilds_and_keeps_cap() -> None:
    """Index and .bak both corrupt: files are adopted (never deleted without a trustworthy listing), `.part`
    leftovers go, and the cap still covers the adopted files."""
    with tempfile.TemporaryDirectory() as tmp:
        v = _vault(tmp)
        ev, _ = v.add_frame("m", _frame(1.0, "Notepad", b"a" * 100))
        root = Path(tmp) / "ev"
        (root / "m" / "half.part").write_bytes(b"crash")
        (root / "index.json").write_text("{broken", encoding="utf-8")
        (root / "index.json.bak").write_text("{broken", encoding="utf-8")
        v2 = _vault(tmp)
        got = v2.items()
        assert [e.id for e in got] == [ev.id] and got[0].note == "index rebuilt" and v2.verify(ev.id)
        assert v2.usage_bytes() == 100 and not (root / "m" / "half.part").exists()
        v3 = _vault(tmp)                      # the rebuilt index is now the trustworthy listing
        assert [e.id for e in v3.items()] == [ev.id]
        (root / "index.json").write_text("{broken", encoding="utf-8")
        (root / "index.json.bak").write_text("{broken", encoding="utf-8")
        v4 = _vault(tmp, cap=10)              # adopted files are evicted by the cap like any entry
        assert v4.usage_bytes() <= 10 and not list(root.rglob("*.jpg"))


def test_transient_unreadable_index_degrades_without_sweep() -> None:
    """Review fix: a present-but-unreadable index (AV lock) must not wipe evidence: degraded, read-only run."""
    import perception.evidence_vault as EV
    old = EV.INDEX_READ_RETRY_SN
    EV.INDEX_READ_RETRY_SN = 0.0
    try:
        with tempfile.TemporaryDirectory() as tmp:
            v = _vault(tmp)
            v.add_frame("m", _frame(1.0, "Notepad", b"a" * 100))
            root = Path(tmp) / "ev"
            good = (root / "index.json").read_bytes()
            (root / "index.json").rename(root / "index.saved")
            (root / "index.json").mkdir()     # read_text -> IsADirectoryError / PermissionError (non-FNF OSError)
            v2 = _vault(tmp)
            assert v2.items() == [] and list(root.rglob("*.jpg"))
            ev, why = v2.add_frame("m", _frame(2.0, "Notepad", b"b"))
            assert ev is None and why == "kanit dizini okunamadi"
            v2.clear()
            assert list(root.rglob("*.jpg")) and (root / "index.saved").read_bytes() == good
            (root / "index.json").rmdir()
            (root / "index.saved").rename(root / "index.json")
            v3 = _vault(tmp)
            assert len(v3.items()) == 1
    finally:
        EV.INDEX_READ_RETRY_SN = old


def test_default_root_isolated_in_tests() -> None:
    import os

    from core.data_paths import BASE_DIR
    old = os.environ.pop("JARVIS_EVIDENCE_DIR", None)
    try:
        v = EvidenceVault(sensitive_fn=lambda t: "")
        assert (BASE_DIR / "data") not in v.root.resolve().parents
    finally:
        if old is not None:
            os.environ["JARVIS_EVIDENCE_DIR"] = old


def test_real_looking_secrets_scrubbed_in_notes() -> None:
    secrets = {
        "PGPASSWORD=s3cr3tPg": "s3cr3tPg",
        "Authorization: Basic dXNlcjpwYXNzd29yZA==": "dXNlcjpwYXNzd29yZA",
        "AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY": "wJalrXUtnFEMI",
        "git clone https://eray:gh/pw9@github.com/x/y": "gh/pw9",
        "callback?code=4/0AbCdEf123&state=ok": "0AbCdEf123",
        "şifre: Kedi1234!": "Kedi1234",
        "token ghp_abcdefghijklmnopqrstuvwxyz0123456789": "ghp_abcdef",
    }
    with tempfile.TemporaryDirectory() as tmp:
        v = _vault(tmp)
        for text, leak in secrets.items():
            n = v.add_note("m", f"out: {text} done", title=text)
            body = v.read_bytes(n.id).decode("utf-8")
            assert leak not in body and leak not in n.title, (text, body, n.title)
            assert "done" in body


def test_passive_offline_source() -> None:
    """No threads, events, network or will/initiative hooks in the vault (G-SEC: nothing autonomous)."""
    src = (ROOT / "perception" / "evidence_vault.py").read_text(encoding="utf-8")
    for bad in ("Thread(", "socket", "urllib", "requests", "event_bus", ".publish(", "from soul", "core.mind", "core.will"):
        assert bad not in src, bad


def test_verify_detects_tamper_and_persists() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        v = _vault(tmp)
        ev, _ = v.add_frame("m1", _frame(1.0, "Notepad", b"original"))
        assert v.verify(ev.id) and v.verified("m1") == [ev]
        v2 = _vault(tmp)  # reload from the index
        assert v2.get(ev.id) == ev and v2.verify(ev.id)
        (Path(tmp) / "ev" / ev.path).write_bytes(b"tampered")
        assert not v2.verify(ev.id) and v2.verified("m1") == []
        (Path(tmp) / "ev" / ev.path).unlink()
        assert not v2.verify(ev.id) and v2.read_bytes(ev.id) is None
        assert not v2.verify("nope")


def test_disk_cap_evicts_oldest() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        v = _vault(tmp, cap=25)
        e1, _ = v.add_frame("m", _frame(1.0, "a", b"x" * 10))
        e2, _ = v.add_frame("m", _frame(2.0, "b", b"y" * 10))
        e3, _ = v.add_frame("m", _frame(3.0, "c", b"z" * 10))
        ids = [e.id for e in v.items("m")]
        assert e1.id not in ids and e2.id in ids and e3.id in ids
        assert v.usage_bytes() <= 25
        assert not (Path(tmp) / "ev" / e1.path).exists()


def test_notes_scrubbed_and_drop_mission() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        v = _vault(tmp)
        n = v.add_note("m/../x", "ok password: hunter2 and key sk-abcdefghijklmnopqrstuv end", title="tok=abc")
        body = v.read_bytes(n.id).decode()
        assert "hunter2" not in body and "sk-abcdefghijklmnop" not in body and "ok" in body
        assert ".." not in n.path and "/" in n.path and n.path.count("/") == 1
        assert v.drop_mission("m/../x") == 1 and v.items() == []
        assert not (Path(tmp) / "ev" / n.mission).exists()
        assert v.drop_mission("none") == 0
    assert scrub("plain text") == "plain text"


def test_corrupt_index_starts_empty() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "ev"
        root.mkdir()
        (root / "index.json").write_text("{broken", encoding="utf-8")
        v = EvidenceVault(root=root, sensitive_fn=lambda t: "")
        assert v.items() == []
        ev, _ = v.add_frame("m", _frame(1.0))
        assert ev is not None


def test_no_behaviour_caps_in_source() -> None:
    src = (ROOT / "perception" / "evidence_vault.py").read_text(encoding="utf-8")
    for bad in ("MAX_ROUNDS", "MAX_STEPS", "cooldown", "MAX_CALLS"):
        assert bad not in src


def main() -> int:
    test_frame_ring_between()
    test_capture_skips_sensitive_and_meeting()
    test_fail_closed_without_shield()
    test_default_shield_blocks_meeting_titles()
    test_oversize_refused_and_dedup()
    test_reload_ids_unique_and_old_entry_evicted()
    test_orphans_swept_and_tampered_paths_dropped()
    test_corrupt_index_recovers_from_bak()
    test_corrupt_index_and_bak_rebuilds_and_keeps_cap()
    test_transient_unreadable_index_degrades_without_sweep()
    test_default_root_isolated_in_tests()
    test_real_looking_secrets_scrubbed_in_notes()
    test_passive_offline_source()
    test_verify_detects_tamper_and_persists()
    test_disk_cap_evicts_oldest()
    test_notes_scrubbed_and_drop_mission()
    test_corrupt_index_starts_empty()
    test_no_behaviour_caps_in_source()
    print("evidence_vault_test OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
