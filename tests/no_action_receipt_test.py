"""No-action receipt for chat-only replies: an explicit short trail when a saved reply row has no tool calls.

Missing/older rows stay unknown (no invented receipt); an earlier assistant row never repeats it in history; a real
trail or a recovery (inner) call is never replaced; the streamed chat lane neither saves an intermediate said-aloud row
with a receipt nor drains a stale inner turn into its own receipt.
"""
import importlib.util
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
_DB = tempfile.mkdtemp(prefix="jarvis_no_action_db_") + "/t.db"
os.environ["JARVIS_DB_PATH"] = _DB
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_no_action_logs_"))

_spec = importlib.util.spec_from_file_location("_no_action_hints", ROOT / "tests" / "tool_hints_test.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

from core import brain as B  # noqa: E402
from core.turn import provenance, trail  # noqa: E402
from memory import database as D  # noqa: E402

D.initialize()

NO_ACTION = "(O cevabımda araçla değişiklik yapmadım. Bir işi konuşmak o işi bitirmez. Arka plan işleri ayrı.)"


def _chat_route(msg):
    from core.router import IntentType

    return {"intent": IntentType.CHAT, "needs_tools": False, "query": msg}


def _chunk(text=None, calls=None):
    delta = SimpleNamespace(content=text, tool_calls=calls)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta)])


def _run_chat(j, msg, stream=False):
    provenance.begin_turn(provenance.eray(msg))
    spoken = []

    def inner():
        with patch.object(B, "save_message", D.save_message), patch.object(B, "get_history", D.get_history), \
                patch.object(B, "get_latest_message_id", D.get_latest_message_id), \
                patch.object(B, "_after_lucy_reply"), patch.object(B, "remember_reply"):
            return j._ask_impl(msg, route_info=_chat_route(msg),
                               on_sentence=spoken.append if stream else None,
                               on_lane=lambda lane: True)

    return H.patched(inner)[0]


def _stream_jarvis(chunks):
    j, reqs, ran = H.fake_jarvis(lambda kw, n: H.Msg("Tamam."))
    typed_create = j.client.chat.completions.create

    def create(**kw):
        if kw.get("stream"):
            return iter(chunks)
        return typed_create(**kw)

    j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    j._stream_completion = lambda *a, **k: B.Jarvis._stream_completion(j, *a, **k)
    return j


def _rows():
    with D.connect() as db:
        return db.execute("SELECT m.id, m.role, m.content, t.trail FROM messages m LEFT JOIN message_trails t "
                          "ON t.message_id = m.id ORDER BY m.id").fetchall()


def test_build_and_for_context_stay_unchanged():
    assert trail.build([]) == "" and trail.build(None) == ""
    assert trail.NO_ACTION == NO_ACTION
    assert trail.for_context("Cevap", "") == "Cevap" and trail.for_context("Cevap", None) == "Cevap"
    assert trail.for_context("Cevap", NO_ACTION) == "Cevap\n" + NO_ACTION
    real = "write_file: ok"
    assert trail.for_context("Cevap", real) == "Cevap\n" + trail.HEAD + real + ")"
    assert trail.is_no_action(NO_ACTION) and not trail.is_no_action(real)


def test_empty_turn_gets_sentinel_but_real_and_inner_trails_win():
    D.clear_history()
    mid = D.save_message("assistant", "Konuştuk.")
    assert trail.record(mid, []) == NO_ACTION
    assert D.get_history(limit=5)[-1]["trail"] == NO_ACTION

    mid2 = D.save_message("assistant", "Yazdım.")
    got = trail.record(mid2, [("write_file", {}, "Dosya yazıldı: a")])
    assert got.startswith("write_file: ") and NO_ACTION not in got
    assert D.get_history(limit=5)[-1]["trail"] == got

    mid3 = D.save_message("assistant", "İç tur.")
    trail.note_inner([("read_file", {}, "okundu")])
    got3 = trail.record(mid3, [])
    assert got3.startswith("read_file: ") and NO_ACTION not in got3 and trail.take_inner() == []
    assert D.get_history(limit=5)[-1]["trail"] == got3


def test_history_shows_receipt_only_on_the_latest_assistant_row_and_never_invents_it():
    D.clear_history()
    a1 = D.save_message("assistant", "İlk cevap.")
    D.save_trail(a1, NO_ACTION)
    D.save_message("user", "Sonraki soru.")
    a2 = D.save_message("assistant", "İkinci cevap.")
    D.save_trail(a2, "write_file: ok")
    D.save_message("user", "Şimdi?")
    hist = D.get_history(limit=10)
    seen = B._sanitize_history(hist, with_trail=True)
    assistants = [m for m in seen if m["role"] == "assistant"]
    assert assistants[0]["content"] == "İlk cevap." and NO_ACTION not in assistants[0]["content"]
    assert assistants[1]["content"].startswith("İkinci cevap.\n(O cevabımın iş kaydı") and "write_file: ok" in assistants[1]["content"]
    plain = B._sanitize_history(hist)
    assert all(NO_ACTION not in m["content"] and "iş kaydı" not in m["content"] for m in plain)

    D.save_message("assistant", "Receipt'siz eski cevap.")
    D.save_message("user", "Yeni soru.")
    old_only = B._sanitize_history([{"role": "assistant", "content": "Eski"},
                                    {"role": "user", "content": "Yeni"}], with_trail=True)
    assert old_only[0]["content"] == "Eski" and NO_ACTION not in old_only[0]["content"]
    latest_missing = B._sanitize_history([{"role": "user", "content": "Soru"},
                                          {"role": "assistant", "content": "Cevap"}], with_trail=True)
    assert latest_missing[-1]["content"] == "Cevap" and NO_ACTION not in latest_missing[-1]["content"]


def test_trail_reads_anchored_hata_and_missing_name_stays_unknown():
    D.clear_history()
    provenance.begin_turn(provenance.eray("x"))
    assert trail.build([("write_file", {}, "Hata: disk dolu")]) == "write_file: error «Hata: disk dolu»"
    assert trail.build([("write_file", {}, "Dosya yazıldı: Hata: yok")]) == "write_file: ok «Dosya yazıldı: Hata: yok»"
    assert trail.build([("write_file", {}, "Hatalı satırlar düzeltildi")]) == "write_file: ok «Hatalı satırlar düzeltildi»"

    mid = D.save_message("assistant", "Adsız çağrı.")
    assert trail.record(mid, [("", {}, "Hata: adsız")]) == ""
    assert "trail" not in D.get_history(limit=5)[-1]


def test_worker_record_is_not_a_delivered_reply():
    rows = [{"role": "assistant", "content": "Sadece konuştuk.", "trail": NO_ACTION},
            {"role": "assistant", "content": "[Arka Plan Özeti] [pause] Toplam 57."},
            {"role": "user", "content": "[Arka Plan Özeti] Benim yazdığım."}]
    out = B._sanitize_history(rows, with_trail=True)
    assert NO_ACTION in out[0]["content"]
    assert "İç işçi kaydı" in out[1]["content"] and out[1]["content"].endswith("Toplam 57.")
    assert out[1]["role"] == "assistant" and "[pause]" not in out[1]["content"]
    assert out[2] == rows[2] and rows[1]["content"].startswith("[Arka Plan Özeti]")


def test_typed_chat_only_reply_saves_sentinel():
    D.clear_history()
    j, _reqs, _ran = H.fake_jarvis(lambda kw, n: H.Msg("Sadece konuştuk."))
    out = _run_chat(j, "nasılsın?")
    rows = [r for r in _rows() if r[1] == "assistant"]
    assert out == "Sadece konuştuk." and len(rows) == 1 and rows[0][2] == "Sadece konuştuk."
    assert rows[0][3] == NO_ACTION, rows


def test_streamed_chat_saves_sentinel_and_does_not_drain_stale_inner():
    D.clear_history()
    trail.note_inner([("write_file", {}, "Dosya yazıldı: eski iç tur")])
    j = _stream_jarvis([_chunk("Tamam, "), _chunk("anlattım.")])
    out = _run_chat(j, "sohbet edelim", stream=True)
    rows = [r for r in _rows() if r[1] == "assistant"]
    assert out == "Tamam, anlattım." and len(rows) == 1, (out, rows)
    assert rows[0][3] == NO_ACTION, rows[0][3]
    assert trail.peek_inner() == [("write_file", {}, "Dosya yazıldı: eski iç tur")]
    trail.take_inner()


def test_intermediate_said_aloud_row_has_no_receipt():
    D.clear_history()
    esc = [SimpleNamespace(id="toolu_esc", function=SimpleNamespace(name="need_hands", arguments="{}"))]
    j = _stream_jarvis([_chunk("Bir bakayım. "), _chunk(None, esc)])
    out = _run_chat(j, "bir iş yap", stream=True)
    rows = [r for r in _rows() if r[1] == "assistant"]
    assert out == "Tamam." and len(rows) == 2, (out, rows)
    assert rows[0][2] == "Bir bakayım." and rows[0][3] is None, rows
    assert rows[1][2] == "Tamam." and rows[1][3] is None, rows


if __name__ == "__main__":
    fails = 0
    for n, f in sorted(globals().items()):
        if n.startswith("test_") and callable(f):
            try:
                f()
                print("ok  ", n)
            except Exception as e:  # noqa: BLE001
                import traceback

                traceback.print_exc()
                fails += 1
                print("FAIL", n, repr(e))
    print("NO ACTION RECEIPT TESTI", "GECTI" if not fails else f"BASARISIZ ({fails})")
    sys.exit(1 if fails else 0)
