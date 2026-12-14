"""Faz 8 / Dalga 3: uçtan uca gecikme ölçümü, önbellek dostu prompt sırası, bağlam bütçesi, LLM geçidi.

Davranış testleri: gerçek `brain.ask` (sahte LLM ile), gerçek `core.latency`, gerçek geçit yardımcıları.
"""
from __future__ import annotations

import queue
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import latency as L  # noqa: E402

L.LOGS_DIR = Path(tempfile.mkdtemp(prefix="lucy_latency_test_"))  # gerçek logs/'u kirletme

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def test_voice_turn() -> None:
    L._reset_for_tests()
    t_end = time.monotonic() - 0.25  # kullanıcı 250 ms önce sustu
    L.turn_start(at=t_end, src="voice")
    L.mark_once("stt_done")
    L.ensure_turn()  # ask başı: sesli tur saati korunmalı
    L.mark_once("llm_first_token")
    L.mark_once("first_sentence")
    L.finish(expect_audio=True, model="x")
    check("ses gelmeden tur yazılmaz (ilk ses beklenir)", len(L._RECENT) == 0)
    L.mark_once("first_audio")
    check("ilk seste tur yazılır", len(L._RECENT) == 1)
    rec = L._RECENT[-1] if L._RECENT else {}
    check("saat kullanıcının sustuğu andan başlar", rec.get("stt_done_at_ms", 0) >= 240, str(rec))
    check("ilk ses ≥ ilk cümle ≥ STT", rec.get("first_audio_at_ms", -1) >= rec.get("first_sentence_at_ms", 0)
          >= rec.get("stt_done_at_ms", 0), str(rec))
    check("kaynak + şerit etiketi", rec.get("src") == "voice" and rec.get("lane") == "chat", str(rec))
    check("dosyaya bir satır", L.log_path().exists() and len(L.log_path().read_text(encoding="utf-8").splitlines()) == 1)


def test_edge_cases() -> None:
    L._reset_for_tests()
    L.turn_start(at=time.monotonic() - 60, src="voice")  # uyandırma sözcüğü yoktu, ask gelmedi
    L.ensure_turn()
    check("bayat sesli saat kullanılmaz (yeni 'ask' turu)", L._meta.get("src") == "ask")
    check("ask'a ulaşmayan sesli tur kaydedilmez", len(L._RECENT) == 0)
    L.finish(expect_audio=True)
    L.turn_start(src="voice")
    check("yeni tur başı bekleyen cevabı kapatmaz (sesi hâlâ çalabilir)", len(L._RECENT) == 0, str(list(L._RECENT)))
    old_max = L.AWAIT_MAX_SEC
    try:
        L.AWAIT_MAX_SEC = -1.0   # her bekleyen sınırı aşmış sayılır (saat çözünürlüğünden bağımsız)
        L.turn_start(src="voice")
    finally:
        L.AWAIT_MAX_SEC = old_max
    check("bekleme sınırını aşan cevap 'ses gelmedi' notuyla yazılır",
          len(L._RECENT) == 1 and L._RECENT[-1].get("note") == "ses gelmedi", str(list(L._RECENT)))
    L._reset_for_tests()
    for v in (100, 200, 300, 400, 1000):
        L.turn_start(at=time.monotonic() - v / 1000, src="voice")
        L.mark_once("first_audio")
        L.finish()
    s = L.summary("voice")
    check("p50/p95 özeti", s["turns"] == 5 and s["first_audio"]["p50"] >= 300 and s["first_audio"]["p95"] >= 1000,
          str(s))


def test_audio_attribution() -> None:
    """stab1 (#3 "ses gelmedi"): Eray'ın oturumlarındaki 7 kaydın hiçbiri TTS kaybı değildi; ölçüm cevabı yanlış
    tura bağlıyordu. Gerçek dizilerin yeniden üretimi."""
    # E2 11-21 04:19: 37 sn'lik araç turunun cevabı, Eray'ın araya girdiği söz yeni tur olarak başladıktan SONRA
    # çaldı → eski kod: eski tur "ses gelmedi", yeni tur first_audio=657 ms (eski cevabın sesi).
    L._reset_for_tests()
    L.turn_start(at=time.monotonic() - 0.5, src="voice")
    L.ensure_turn()
    L.mark_once("first_sentence")
    L.finish(expect_audio=True)
    L.turn_start(src="voice")            # "Not al sonra bunu" sırada bekliyordu, hemen yeni tur
    L.ensure_turn()
    L.audio_started()                    # eski cevabın sesi şimdi çalıyor
    check("geç çalan ses kendi (eski) turuna yazılır", len(L._RECENT) == 1 and "note" not in L._RECENT[-1]
          and L._RECENT[-1].get("first_audio_at_ms", 0) >= 500, str(list(L._RECENT)))
    L.mark_once("first_sentence")
    L.finish(expect_audio=True)
    check("yeni tur eski sesi kendi ilk sesi saymaz", len(L._RECENT) == 1, str(list(L._RECENT)))
    L.audio_started()
    check("yeni turun kendi sesi ona yazılır", len(L._RECENT) == 2 and L._RECENT[-1]["turn"] == 2, str(list(L._RECENT)))

    # E1 11-23 01:07:17: söz başkasınaydı ("Lucy'ye söylenmedi") → ask "" döndü; eski kod sonraki tur başında
    # "ses gelmedi" yazıyordu. Sessiz tur hemen ve doğru notla yazılır, sonraki turun sesini çalmaz.
    L._reset_for_tests()
    L.turn_start(at=time.monotonic() - 0.2, src="voice")
    L.ensure_turn()
    L.finish(expect_audio=False, note="sessiz tur")
    check("sessiz tur hemen 'sessiz tur' notuyla yazılır",
          len(L._RECENT) == 1 and L._RECENT[-1].get("note") == "sessiz tur", str(list(L._RECENT)))
    L.turn_start(src="voice")
    L.ensure_turn()
    L.mark_once("first_sentence")
    L.audio_started()
    L.finish(expect_audio=True)
    check("sonraki tur kendi sesiyle notsuz yazılır", len(L._RECENT) == 2 and "note" not in L._RECENT[-1]
          and "first_audio_at_ms" in L._RECENT[-1], str(list(L._RECENT)))

    # E3 11-20 20:19:15: cevap ekrana yazıldı, Eray konuşmaya başladı, akış ilk sesten önce kesildi (barge-in).
    L._reset_for_tests()
    L.turn_start(src="voice")
    L.ensure_turn()
    L.mark_once("first_sentence")
    L.finish(expect_audio=True)
    L.audio_cut()
    check("çalmadan kesilen bekleyen cevap 'ses kesildi'",
          len(L._RECENT) == 1 and L._RECENT[-1].get("note") == "ses kesildi", str(list(L._RECENT)))
    L.turn_start(src="voice")            # sohbet şeridi: kesme tur sürerken
    L.ensure_turn()
    L.mark_once("first_sentence")
    L.audio_cut()
    L.finish(expect_audio=True)
    check("tur sürerken kesilen ses tur bitince beklemeden yazılır",
          len(L._RECENT) == 2 and L._RECENT[-1].get("note") == "ses kesildi", str(list(L._RECENT)))
    L.turn_start(src="voice")
    L.ensure_turn()
    L.mark_once("first_sentence")
    L.finish(expect_audio=True)
    L.audio_failed()
    check("hiç ses üretemeyen akış 'ses üretilemedi' (gerçek kayıp)",
          len(L._RECENT) == 3 and L._RECENT[-1].get("note") == "ses üretilemedi", str(list(L._RECENT)))


def test_speaker_reports_once_per_stream() -> None:
    """Hoparlör akış başına bir ilk ses bildirir; ses çalmadan kesilen akışı bildirir (gerçek Speaker, sahte TTS)."""
    from voice import speaker as S

    calls: list[str] = []
    sp = object.__new__(S.JarvisSpeaker)
    sp._audio_started_for = None
    sp._speaking = True
    sp._pending_texts = []
    sp._text_queue = None
    sp._epoch = 0
    sp._play_lock = threading.Lock()
    sp._mixer_ready = False
    sp._channel = None
    sp._last_interrupt = None
    sp._stream_completed = False
    ev = threading.Event()
    ev.has_speech = True
    sp._current_stop_event = ev
    sp._audio_queue = None
    with patch.object(L, "audio_cut", lambda: calls.append("cut")),          patch.object(L, "audio_started", lambda: calls.append("start")),          patch.object(S.jarvis_bridge, "send_audio_stop", lambda: None):
        S.JarvisSpeaker.stop(sp)
        check("ilk sesten önce kesilen akış bildirilir", calls == ["cut"], str(calls))
        calls.clear()
        ev2 = threading.Event()
        ev2.has_speech = True
        sp._current_stop_event, sp._speaking, sp._audio_started_for = ev2, True, ev2
        S.JarvisSpeaker.stop(sp)
        check("sesi çalmış akışın kesilmesi 'kesildi' sayılmaz", calls == [], str(calls))


def _fake_jarvis(B, captured):
    j = object.__new__(B.Jarvis)
    j._agent_local = threading.local()
    j._session_min_id = 0
    j._learn_queue = queue.Queue()
    j.available_tools = []
    j.mcp_tool_names = set()
    j.tool_definitions = []
    j.scheduler = SimpleNamespace(list_jobs=lambda limit=6: [])
    j.tasks = SimpleNamespace(list_tasks=lambda: [])
    j._wants_job_management = lambda message: False

    def fake_stream(messages, on_sentence, cancel_event=None, pull=None):
        captured.append(messages)
        on_sentence("Merhaba.")
        return "Merhaba."

    j._stream_completion = fake_stream
    return j


def test_prompt_order_and_ask_latency() -> None:
    from core import brain as B
    from core import brain_context as BC   # istem kurulumu (Task 0 ayrıştırması)

    L._reset_for_tests()
    hist = [{"role": "user", "content": "dünkü soru"}, {"role": "assistant", "content": "x" * (B.HISTORY_MSG_CAP + 3000)},
            {"role": "user", "content": "selam canım"}]
    captured: list = []
    j = _fake_jarvis(B, captured)
    with patch.object(B, "get_history", return_value=hist), \
         patch.object(B, "save_message"), \
         patch.object(B, "format_memory_context", return_value=""), \
         patch.object(BC, "format_self_awareness_context", return_value=""), \
         patch.object(BC, "get_runtime_summary", return_value=""), \
         patch.object(B._mood, "tick_turn"), \
         patch.object(B._mood, "on_user_message", return_value={}), \
         patch.object(B._mood, "emotion_axes", return_value={}), \
         patch.object(B._mood, "on_lucy_reply"), \
         patch("core.emotion_sync.push"), \
         patch("core.jealousy_guard.mark_activity"), \
         patch("core.repair_loop.after_user_message"), \
         patch("core.agent_events.emit"):
        out = j.ask("selam canım", on_sentence=lambda s: None, fast_lane=True, voice_mode=False)
    msgs = captured[-1] if captured else []
    roles = [m["role"] for m in msgs]
    check("ask cevap döndü", out == "Merhaba.", str(out))
    # İstem önbelleği (Adım 2): dinamik blok son kullanıcı mesajından SONRA → statik önek + geçmiş + kullanıcı
    # turlar arası bayt bayt aynı kalır; Claude bağdaştırıcısı onu geçerli konuşma içi sistem mesajı olarak tutar.
    check("sıra: statik sistem → geçmiş → son kullanıcı → dinamik sistem",
          roles == ["system", "user", "assistant", "user", "system"], str(roles))
    check("dinamikten önceki mesaj güncel kullanıcı mesajı", len(msgs) > 1 and msgs[-2]["content"] == "selam canım")
    check("dinamik blok saat bilgisini taşır (en sonda, geçmişin önünde değil)",
          len(msgs) > 4 and "202" in msgs[4]["content"] and "202" not in msgs[0]["content"])
    check("eski uzun geçmiş mesajı kısaltılır", len(msgs[2]["content"]) < B.HISTORY_MSG_CAP + 100 if len(msgs) > 2 else False)
    check("D6: geçmiş penceresi derin (40-60 mesaj, uzun açıklama 6000'e kadar bütün)",
          B.HISTORY_MIN >= 40 and B.HISTORY_MAX >= 60 and B.HISTORY_MSG_CAP >= 6000)
    rec = L._RECENT[-1] if L._RECENT else {}
    L._reset_for_tests()
    j2 = _fake_jarvis(B, [])
    j2._ask_impl = lambda *a, **k: ""   # E1 01:07:17: söz başkasınaydı, Lucy sustu
    with patch("core.agent_events.emit"):
        j2.ask("Doruk diyor ki beni içeri almadı.", voice_mode=True)
    rec2 = L._RECENT[-1] if L._RECENT else {}
    check("sesli turda boş cevap: ses beklenmez, 'sessiz tur'", rec2.get("note") == "sessiz tur", str(rec2))
    check("yazılı turda ask kaydı (ses beklenmez)", rec.get("src") == "ask" and "first_sentence_at_ms" in rec
          and "answer_done_at_ms" in rec, str(rec))


def test_budget() -> None:
    from core.brain import _fit_budget

    secs = ["kısa bölüm", "A" * 5000, "B" * 2000, "DIREKTIF" * 100]
    out, n = _fit_budget(secs, budget=4000, section_cap=3000, protect=(secs[3],))
    check("toplam bütçe korunur", sum(len(s) for s in out) <= 4000 + 3 * 20, str(sum(len(s) for s in out)))
    check("korunan bölüm ve kısa bölüm değişmez", out[3] == secs[3] and out[0] == secs[0])
    check("bölüm atılmaz, kısaltılır", len(out) == 4 and out[1].startswith("AAA") and n >= 1)
    same, n0 = _fit_budget(["a", "b"], budget=9000, section_cap=3000)
    check("bütçe içindeyse dokunulmaz", same == ["a", "b"] and n0 == 0)


def test_memory_section_not_cut_by_section_cap() -> None:
    """D5 (audit 2026-12-13): [HAFIZA] (her memory of Eray, ~6000 chars real) has its own cap and is protected from
    the generic section cap / total-budget cut, like the consciousness block."""
    from core import config as C
    from core.brain_context import memory_section
    from core.brain_prompt import _fit_budget

    cap = int(C.get("prompt.memory_cap_chars"))
    check("HAFIZA kendi sınırı genel bölüm sınırından büyük", cap >= 2 * int(C.get("prompt.section_cap_chars")),
          f"{cap}")
    mem = "[HAFIZA — Eray hakkında]\n" + "\n".join(f"- bilgi {i}: " + "x" * 60 for i in range(90))   # ~6400 chars
    check("gerçek boy (~6300) HAFIZA olduğu gibi kalır", memory_section(mem) == mem, str(len(mem)))
    big = "[HAFIZA]\n" + "\n".join("- " + "y" * 98 for _ in range(cap // 50))
    capped = memory_section(big)
    check("sınırı aşan HAFIZA kendi sınırında, satır sınırında kesilir", len(capped) <= cap
          and capped.endswith("…(kısaltıldı)") and len(capped) > int(C.get("prompt.section_cap_chars")), str(len(capped)))
    others = ["Z" * 5000, "kısa"]
    out, _ = _fit_budget([mem] + others, int(C.get("prompt.dynamic_budget_chars")) // 3,
                         int(C.get("prompt.section_cap_chars")), protect=(mem,))
    check("korunan HAFIZA toplam bütçe kesiminde bile bütün", out[0] == mem and len(out[1]) < 5000)
    src = (ROOT / "core" / "brain_context.py").read_text(encoding="utf-8")
    check("brain_context HAFIZA'yı korur", "_bilinc, _hafiza)" in src and "memory_section(memory_context)" in src)


def test_gateway() -> None:
    from core import llm_gateway as G

    check("sohbet zaman aşımı 60 → 40 sn", G.timeout_for("chat") == 40.0)
    check("router/live hızlı düşer", G.timeout_for("router") <= 6 and G.timeout_for("live") <= 12)
    check("açık verilen zaman aşımı korunur", G.timeout_for("chat", 7) == 7.0)
    t = G._stream_timeout(40.0)
    check("akışta ilk parça zaman aşımı 12 sn", getattr(t, "read", None) == 12.0, str(t))

    sent = {}

    class FakeCompletions:
        def create(self, **kw):
            sent.update(kw)
            chunk = SimpleNamespace(choices=[], usage={"prompt_tokens": 10, "completion_tokens": 3})
            return iter([chunk])

    slot = SimpleNamespace(provider="deepseek", key_id="t", calls=0, errors=0, cooldown=0.0,
                           client=SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions())))
    recorded = []
    with patch.object(G, "_pick", lambda p: slot), \
         patch.object(G.metrics, "record_llm", lambda prov, purpose, usage: recorded.append(usage)), \
         patch.object(G.metrics, "record_call", lambda *a, **k: None):
        list(G._stream_iter("chat", 0, {"messages": []}, 40.0, [("deepseek", "deepseek-chat")]))
    check("akışta usage istenir (stream_options)", sent.get("stream_options") == {"include_usage": True}, str(sent))
    check("akış usage'ı metriklere yazılır", recorded and recorded[0]["prompt_tokens"] == 10, str(recorded))


def main() -> int:
    for fn in (test_voice_turn, test_edge_cases, test_audio_attribution, test_speaker_reports_once_per_stream, test_prompt_order_and_ask_latency, test_budget,
               test_memory_section_not_cut_by_section_cap, test_gateway):
        try:
            fn()
        except Exception as exc:
            import traceback
            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    L._reset_for_tests()
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nGECİKME/PROMPT TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
