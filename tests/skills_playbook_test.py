"""Skills playbook: saved only from achieved turns, retrieved by meaning (embeddings), old rows inert.
Fake vectors, no network, private temp DB."""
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
