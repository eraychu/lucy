"""Skills playbook: saved only from achieved turns, retrieved by meaning (embeddings), old rows inert.
Fake vectors, no network, private temp DB."""
import importlib
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from memory import knowledge  # noqa: E402
from memory import skills as S  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="skills_pb_")) / "t.db"
knowledge.DB_PATH = str(TMP)


def vec(*xs):
    v = np.zeros(16, dtype=np.float32)
    v[:len(xs)] = xs
    return v


WA = vec(1.0, 0.1, 0.0)          # "whatsapp'tan ... mesaj at"
WA_PARAPHRASE = vec(0.97, 0.15, 0.05)
UNRELATED = vec(0.0, 0.2, 1.0)   # shares "lucy/bana/bir" words but not the meaning


def _reset():
    with knowledge.connect() as db:
        db.execute("DROP TABLE IF EXISTS skills")


def test_repeated_readbacks_and_retirement():
    _reset()
    actions = ["read_file", "edit_file"]
    S.record_outcome(actions, True, WA)
    assert not S.format_skills_context("yeni", query_vec=WA)
    S.record_outcome(actions, True, WA)
    assert "edit_file" in S.format_skills_context("yeni", query_vec=WA_PARAPHRASE)
    assert not S.format_skills_context("başka", query_vec=UNRELATED)
    S.record_outcome(actions, False, WA)
    assert not S.format_skills_context("yeni", query_vec=WA)


def test_saved_with_vector_and_retrieved_by_meaning():
    _reset()
    assert S.save_skill("lucy bana bir mesaj at", "lucy bana bir mesaj at", ["open_app", "type_text"], vector=WA)
    got = S.retrieve_relevant_skills("lucy bana mesajı gönder", query_vec=WA_PARAPHRASE)
    assert [g["steps"] for g in got] == [["open_app", "type_text"]], got
    assert S.retrieve_relevant_skills("lucy bana bir şey söyle", query_vec=UNRELATED) == []


def test_no_vector_no_save_and_no_query_vector_no_injection():
    _reset()
    assert S.save_skill("x y z", "x y z", ["a", "b"], vector=None) == 0
    S.save_skill("lucy bana bir mesaj at", "h", ["a", "b"], vector=WA)
    with patch("memory.embeddings.cached_query_vector", return_value=None):
        assert S.retrieve_relevant_skills("lucy bana bir mesaj at") == []   # embedding unavailable: no word fallback
        assert S.format_skills_context("lucy bana bir mesaj at") == ""


def test_old_rows_are_inert():
    _reset()
    S.initialize_skills()
    with knowledge.connect() as db:   # a row from the old rule: no embedding
        db.execute("INSERT INTO skills (name, trigger_hint, steps_json) VALUES (?,?,?)",
                   ("lucy bana bir mesaj at", "lucy bana bir mesaj at", '["a","b"]'))
    assert S.retrieve_relevant_skills("lucy bana bir mesaj at", query_vec=WA) == []
    S.save_skill("lucy bana bir mesaj at", "lucy bana bir mesaj at", ["c", "d"], vector=WA)   # same name: refreshed
    assert [g["steps"] for g in S.retrieve_relevant_skills("x", query_vec=WA)] == [["c", "d"]]


def test_stale_embed_tag_is_ignored():
    _reset()
    S.save_skill("m", "m", ["a", "b"], vector=WA)
    with knowledge.connect() as db:
        db.execute("UPDATE skills SET embed_tag='old-model:1'")
    assert S.retrieve_relevant_skills("m", query_vec=WA) == []


def test_context_is_framed_as_a_hint():
    _reset()
    S.save_skill("mesaj at", "mesaj at", ["open_app", "type_text"], vector=WA)
    txt = S.format_skills_context("mesaj gönder", query_vec=WA_PARAPHRASE)
    assert "ipucu, talimat değil" in txt and "open_app -> type_text" in txt


def test_cluster_matching_uses_fixed_first_vector():
    _reset()
    actions = ["read_file", "edit_file"]
    first = vec(1.0, 0.0)
    near_first = vec(0.85, 0.5267827)     # cosine 0.85 with first -> same cluster
    near_near = vec(0.5, 0.8660254)       # cosine 0.5 with first, 0.88 with near_first
    S.record_outcome(actions, True, first)
    S.record_outcome(actions, True, near_first)
    rows = S.list_skills()
    assert len(rows) == 1 and rows[0]["success_count"] == 2
    with knowledge.connect() as db:
        anchor = db.execute("SELECT embedding FROM skills").fetchone()["embedding"]
    assert bytes(anchor) == S._to_blob(first)
    S.record_outcome(actions, True, near_near)   # must not match a moved anchor
    rows = S.list_skills()
    assert len(rows) == 2
    assert sorted(row["success_count"] for row in rows) == [1, 2]


def test_ambiguous_and_corrupt_vectors_do_not_learn():
    _reset()
    actions = ["read_file", "edit_file"]
    for bad in (None, [], [float("nan")] * 16, [float("inf")] + [0.0] * 15,
                np.zeros(16), "gizli kişisel not"):
        S.record_outcome(actions, True, bad)
        S.record_outcome(actions, False, bad)
    assert S.list_skills() == []
    left = vec(1.0, 0.0)
    right = vec(0.6, 0.8)                 # cosine 0.6 with left -> separate cluster
    between = vec(0.8, 0.4)               # cosine 0.894 with both -> ambiguous
    for _ in range(2):
        S.record_outcome(actions, True, left)
        S.record_outcome(actions, True, right)
    before = sorted((row["name"], row["success_count"]) for row in S.list_skills())
    S.record_outcome(actions, True, between)
    S.record_outcome(actions, False, between)
    after = sorted((row["name"], row["success_count"]) for row in S.list_skills())
    assert after == before
    assert not S.format_skills_context("x", query_vec=between)
    assert "edit_file" in S.format_skills_context("x", query_vec=left)
    assert "edit_file" in S.format_skills_context("x", query_vec=right)


def test_manual_skills_preserved_and_old_contextless_autos_hidden():
    _reset()
    S.save_skill("elle kayıt", "elle", ["open_app", "type_text"], vector=WA)
    actions = ["read_file", "edit_file"]
    S.record_outcome(actions, True, WA)
    S.record_outcome(actions, True, WA)
    S.record_outcome(actions, False, WA)
    txt = S.format_skills_context("x", query_vec=WA)
    assert "open_app -> type_text" in txt
    assert "read_file" not in txt
    manual = next(row for row in S.list_skills() if row["name"] == "elle kayıt")
    assert manual["success_count"] == 1
    _reset()
    S.save_skill("Geri okuma · read_file → edit_file", "eski", ["read_file", "edit_file"], vector=WA)
    with knowledge.connect() as db:
        db.execute("UPDATE skills SET success_count = 5")
    S.save_skill("elle kayıt", "elle", ["open_app", "type_text"], vector=WA_PARAPHRASE)
    txt = S.format_skills_context("x", query_vec=WA_PARAPHRASE)
    assert "open_app -> type_text" in txt
    assert "read_file" not in txt


def test_separate_context_keys_and_scoped_retraction():
    _reset()
    actions = ["read_file", "edit_file"]
    for _ in range(2):
        S.record_outcome(actions, True, WA)
    assert S.format_skills_context("x", query_vec=WA)
    S.record_outcome(actions, False, UNRELATED)   # no matching cluster -> no-op
    assert len(S.list_skills()) == 1
    assert "edit_file" in S.format_skills_context("x", query_vec=WA)
    for _ in range(2):
        S.record_outcome(actions, True, UNRELATED)
    rows = [row for row in S.list_skills() if str(row["name"]).startswith("Geri okuma · ")]
    assert len(rows) == 2 and len({row["name"] for row in rows}) == 2
    assert all(" → " in row["name"] and " · #" in row["name"] for row in rows)
    assert all(row["trigger_hint"] == S._AUTO_HINT for row in rows)
    S.record_outcome(actions, False, WA)
    assert S.format_skills_context("x", query_vec=WA) == ""
    assert "edit_file" in S.format_skills_context("x", query_vec=UNRELATED)
    _reset()
    opposite = vec(-1.0, -0.1, 0.0)
    S.record_outcome(actions, True, WA)
    S.record_outcome(actions, True, WA)
    S.record_outcome(actions, False, opposite)   # opposite request must not retract WA cluster
    assert len(S.list_skills()) == 1
    assert "edit_file" in S.format_skills_context("x", query_vec=WA)
    S.record_outcome(actions, True, np.ones(8, dtype=np.float32))   # wrong dimension for the existing cluster
    assert len(S.list_skills()) == 1
    assert S.list_skills()[0]["success_count"] == 2
    _reset()
    S.record_outcome(["read_file", "Eray'ın gizli notu"], True, WA)
    assert S.list_skills() == []


def test_transfer_in_fresh_session():
    _reset()
    actions = ["read_file", "edit_file"]
    S.record_outcome(actions, True, WA)
    S.record_outcome(actions, True, WA)
    S2 = importlib.reload(S)
    txt = S2.format_skills_context("yeni oturum", query_vec=WA_PARAPHRASE)
    assert "read_file -> edit_file" in txt
    assert S2.format_skills_context("başka", query_vec=UNRELATED) == ""
    row, = S2.list_skills()
    assert S2.remove_skill(row["id"])
    assert not S2.format_skills_context("unut", query_vec=WA)


# -- the save site in core/brain.py ------------------------------------------------------------------------------
def _save_gate_src() -> str:
    src = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    i = src.index("a skill is learned only from a turn whose goal was achieved")
    return src[i:i + 1400]


def test_save_site_requires_achievement_signals():
    gate = _save_gate_src()
    assert "_all_ok(tool_statuses)" in gate and "_verified is True" in gate
    assert "claim_guard.corrections == 0" in gate and "vector=request_vector(message)" in gate
    assert "proof.learning_result(turn_calls, accepted)" in gate and "not goal_revisions" in gate
    # the old override (critic acceptance replaces the tool statuses) is gone
    assert "_verified if _verified is not None" not in gate


def test_all_ok_rejects_failed_chain():
    from core.brain import _all_ok
    assert _all_ok(["ok", "ok"]) and not _all_ok(["ok", "error"]) and not _all_ok(["unverified", "ok"])
    assert not _all_ok([])


if __name__ == "__main__":
    n = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            n += 1
            print("ok", name)
    print(f"{n} passed")
