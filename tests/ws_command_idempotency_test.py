"""WS komut kabulü: aynı kimlikle tekrar gelen komut ikinci kez etki üretmez; reddedilen kimlik önbelleğe alınır.

Ayrıca eski (kimliksiz) istemcilerin ack almaması, geçersiz/boş komutların etkisizliği, telefon bekleyen-soru dalı,
token'sız oturumların ack bile almaması ve iki soketten eşzamanlı aynı kimlik yarışı doğrulanır.

Bağımsız çalışır: `python tests/ws_command_idempotency_test.py`
"""
from __future__ import annotations

import json
import os
import queue as _queue
import shutil
import sys
import tempfile
import threading
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="lucy_ws_idem_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
os.environ["JARVIS_API_TOKEN"] = "tok-ws-idem-AbCdEf0123456789_-xyZ"
os.environ["JARVIS_API_TOKEN_FILE"] = str(TMP / "api_token.txt")
os.environ["JARVIS_BRAIN_FALLBACK_FILE"] = str(TMP / "brain_fallback.json")
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(TMP / "tool_effects.json")
os.environ["JARVIS_MOVED_PATHS_FILE"] = str(TMP / "moved_paths.json")
os.environ.pop("JARVIS_REDLINE_PHONE_ASK", None)
TOKEN = os.environ["JARVIS_API_TOKEN"]

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from core.mind import pending as P  # noqa: E402
from core import presence  # noqa: E402

FAILS: list[str] = []
_ORIG_ON_REMOTE = server.on_remote_command


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"[OK] {name}")
    else:
        print(f"[FAIL] {name}" + (f" — {detail}" if detail else ""))
        FAILS.append(name)


def _drain() -> None:
    while True:
        try:
            server.remote_queue.get_nowait()
        except _queue.Empty:
            break


def _clean() -> None:
    _drain()
    server.chat_log.clear()
    with server._command_dedup_lock:
        server._command_dedup.clear()
    server.on_remote_command = _ORIG_ON_REMOTE
    P.reset_for_tests()


def _queued() -> list[dict]:
    with server.remote_queue.mutex:
        return list(server.remote_queue.queue)


def _user_chat() -> list[str]:
    return [e.get("text", "") for e in server.chat_log if e.get("role") == "user"]


def _handshake(ws) -> list[dict]:
    seen = []
    for _ in range(12):
        msg = ws.receive_json()
        seen.append(msg)
        if isinstance(msg, dict) and msg.get("type") == "outfit":
            return seen
    raise AssertionError(f"ilk mesajlarda outfit gelmedi: {seen!r}")


def _client(addr=None) -> TestClient:
    if addr is None:
        return TestClient(server.app)
    return TestClient(server.app, client=addr)


def _expect_ack(ws, cid: str, accepted: bool, reason: str | None = None) -> dict:
    ack = ws.receive_json()
    expected = {"type": "command_ack", "id": cid, "accepted": accepted}
    if not accepted:
        expected["reason"] = reason
    assert ack == expected, f"ack beklenenden farklı: {ack!r} != {expected!r}"
    assert "text" not in ack, f"ack metin sızdırdı: {ack!r}"
    return ack


def _no_leak(ack: dict, text: str) -> bool:
    return text not in json.dumps(ack, ensure_ascii=False)


def test_accept_replay_same_socket_and_reconnect() -> None:
    _clean()
    calls: list[str] = []
    server.on_remote_command = lambda text: calls.append(text)
    client = _client()
    try:
        with client.websocket_connect("/ws?token=" + TOKEN) as ws:
            _handshake(ws)
            cid = "cmd-deliver-1"
            ws.send_json({"type": "command", "id": cid, "text": "merhaba dünya"})
            ack1 = _expect_ack(ws, cid, True)
            check("geçerli kimlikli komut kabul ack'i döner (metinsiz)", ack1 == {"type": "command_ack", "id": cid, "accepted": True})
            check("kabul ack'i ham metni sızdırmaz", _no_leak(ack1, "merhaba dünya"), repr(ack1))
            q = _queued()
            check("komut kuyruğa bir kez düştü",
                  len(q) == 1 and q[0].get("text") == "merhaba dünya" and q[0].get("source") == "ws"
                  and q[0].get("remote") is False, repr(q))
            check("sohbete bir kez kullanıcı satırı eklendi", _user_chat() == ["merhaba dünya"], repr(_user_chat()))
            check("on_remote_command bir kez çağrıldı", calls == ["merhaba dünya"], repr(calls))

            # Aynı sokette aynı kimlik (farklı metinle bile) ikinci etki üretmez; aynı kabul ack'i döner.
            ws.send_json({"type": "command", "id": cid, "text": "ikinci metin aynı kimlik"})
            ack2 = _expect_ack(ws, cid, True)
            check("aynı sokette tekrar aynı kimlik aynı kabul ack'ini döner", ack2 == ack1, repr(ack2))
            check("aynı sokette tekrar kuyruk/sohbet/geri çağrı üretmedi",
                  len(_queued()) == 1 and _user_chat() == ["merhaba dünya"] and calls == ["merhaba dünya"],
                  f"q={_queued()!r} chat={_user_chat()!r} calls={calls!r}")

            # Farklı kimlik aynı metinle bağımsız kabul edilir.
            ws.send_json({"type": "command", "id": "cmd-deliver-2", "text": "merhaba dünya"})
            ack3 = _expect_ack(ws, "cmd-deliver-2", True)
            check("farklı kimlik aynı metinle yeni komut üretir",
                  ack3.get("id") == "cmd-deliver-2" and len(_queued()) == 2
                  and _user_chat() == ["merhaba dünya", "merhaba dünya"]
                  and calls == ["merhaba dünya", "merhaba dünya"],
                  f"ack={ack3!r} q={_queued()!r} chat={_user_chat()!r} calls={calls!r}")

        # Yeni soket (yeniden bağlanma) aynı kimliği tekrar yollar: yine etki yok, aynı kabul ack'i.
        with client.websocket_connect("/ws?token=" + TOKEN) as ws2:
            _handshake(ws2)
            ws2.send_json({"type": "command", "id": cid, "text": "merhaba dünya"})
            ack4 = _expect_ack(ws2, cid, True)
            check("yeniden bağlanan sokette aynı kimlik aynı kabul ack'ini döner", ack4 == ack1, repr(ack4))
            check("yeniden bağlanma ikinci etki üretmedi",
                  len(_queued()) == 2 and len(_user_chat()) == 2 and len(calls) == 2,
                  f"q={_queued()!r} chat={_user_chat()!r} calls={calls!r}")
    finally:
        client.close()
        _clean()


def test_invalid_ids_rejected_without_effects_or_echo() -> None:
    _clean()
    calls: list[str] = []
    server.on_remote_command = lambda text: calls.append(text)
    client = _client()
    bad_ids = ["", "has space", "a" * 129, "é", "line\nbreak", "slash/id", 123, None, True, ["x"], {"x": 1}]
    try:
        with client.websocket_connect("/ws?token=" + TOKEN) as ws:
            _handshake(ws)
            for bad in bad_ids:
                ws.send_json({"type": "command", "id": bad, "text": "gizli mesaj"})
                ack = ws.receive_json()
                expected = {"type": "command_ack", "accepted": False, "reason": "invalid_id"}
                check(f"geçersiz kimlik reddedildi: {bad!r}", ack == expected, repr(ack))
                check(f"geçersiz kimlik ack'i ham kimliği/metni yansıtmadı: {bad!r}",
                      "id" not in ack and "gizli mesaj" not in json.dumps(ack, ensure_ascii=False), repr(ack))
            check("geçersiz kimlikler kuyruk/sohbet/geri çağrı üretmedi",
                  _queued() == [] and _user_chat() == [] and calls == [],
                  f"q={_queued()!r} chat={_user_chat()!r} calls={calls!r}")
    finally:
        client.close()
        _clean()


def test_empty_and_cached_rejection() -> None:
    _clean()
    calls: list[str] = []
    server.on_remote_command = lambda text: calls.append(text)
    client = _client()
    try:
        with client.websocket_connect("/ws?token=" + TOKEN) as ws:
            _handshake(ws)
            ws.send_json({"type": "command", "id": "empty-1", "text": "   \t\n"})
            ack1 = _expect_ack(ws, "empty-1", False, "empty")
            check("boş metin red ack'i metin sızdırmaz", _no_leak(ack1, "   "), repr(ack1))
            # Aynı kimlik sonradan dolu metinle gelse bile önbellekteki ret sonucu döner; etki yok.
            ws.send_json({"type": "command", "id": "empty-1", "text": "sonradan dolu"})
            ack2 = _expect_ack(ws, "empty-1", False, "empty")
            check("reddedilen kimlik önbellekten aynı ret ack'ini döner", ack2 == ack1, repr(ack2))
            ws.send_json({"type": "command", "id": "empty-2", "text": ""})
            _expect_ack(ws, "empty-2", False, "empty")
            ws.send_json({"type": "command", "id": "empty-3"})
            _expect_ack(ws, "empty-3", False, "empty")
            check("boş komutlar kuyruk/sohbet/geri çağrı üretmedi",
                  _queued() == [] and _user_chat() == [] and calls == [],
                  f"q={_queued()!r} chat={_user_chat()!r} calls={calls!r}")
    finally:
        client.close()
        _clean()


def test_legacy_no_id_command_gets_no_ack() -> None:
    _clean()
    calls: list[str] = []
    server.on_remote_command = lambda text: calls.append(text)
    client = _client()
    try:
        with client.websocket_connect("/ws?token=" + TOKEN) as ws:
            _handshake(ws)
            ws.send_json({"type": "command", "text": "eski istemci komutu"})
            ws.send_json({"type": "ping"})
            msg = ws.receive_json()
            check("kimliksiz eski komut ack almaz; sıradaki mesaj pong olur", msg == {"type": "pong"}, repr(msg))
            q = _queued()
            check("kimliksiz eski komut normal kabul edilir",
                  len(q) == 1 and q[0].get("text") == "eski istemci komutu" and q[0].get("source") == "ws"
                  and _user_chat() == ["eski istemci komutu"] and calls == ["eski istemci komutu"],
                  f"q={q!r} chat={_user_chat()!r} calls={calls!r}")
            # Bozuk JSON ve liste de sessizce yok sayılmaya devam eder.
            ws.send_text("not json")
            ws.send_json(["command", "x"])
            ws.send_json({"type": "ping"})
            check("bozuk JSON/liste sonrası sokak çalışmaya devam eder", ws.receive_json() == {"type": "pong"})
    finally:
        client.close()
        _clean()


def test_concurrent_same_id_across_two_sockets() -> None:
    _clean()
    calls: list[str] = []
    server.on_remote_command = lambda text: calls.append(text)
    cid = "cmd-concurrent-1"
    barrier = threading.Barrier(2)
    results: list[dict | None] = [None, None]
    errors: list[str] = []

    def worker(i: int) -> None:
        client = _client()
        try:
            with client.websocket_connect("/ws?token=" + TOKEN) as ws:
                _handshake(ws)
                barrier.wait(timeout=5)
                ws.send_json({"type": "command", "id": cid, "text": "aynı anda"})
                results[i] = ws.receive_json()
        except Exception:
            errors.append(traceback.format_exc())
        finally:
            client.close()

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(2)]
    try:
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)
        check("eşzamanlı iki soket iş parçacığı takılmadı", all(not t.is_alive() for t in threads),
              f"yaşayan={[t.name for t in threads if t.is_alive()]}")
        check("eşzamanlı iş parçacıkları hata vermedi", not errors, "\n".join(errors)[:600])
        expected = {"type": "command_ack", "id": cid, "accepted": True}
        check("iki soket de aynı kabul ack'ini aldı",
              results[0] == expected and results[1] == expected, repr(results))
        q = _queued()
        check("eşzamanlı aynı kimlik tek etki üretti",
              len(q) == 1 and q[0].get("text") == "aynı anda"
              and _user_chat() == ["aynı anda"] and calls == ["aynı anda"],
              f"q={q!r} chat={_user_chat()!r} calls={calls!r}")
    finally:
        for t in threads:
            t.join(timeout=2)
        _clean()


def test_phone_pending_question_branch_is_idempotent() -> None:
    _clean()
    remote_calls: list[str] = []
    submit_calls: list[str] = []
    presence_calls: list[bool] = []
    server.on_remote_command = lambda text: remote_calls.append(text)
    orig_submit = P.submit_remote_open
    orig_note = presence.note_remote

    def fake_submit(text, now=None):
        submit_calls.append(text)
        if mode["took"]:
            return True, ""
        return False, "yok"

    def fake_note(*args, **kwargs):
        presence_calls.append(True)

    mode = {"took": True}
    P.submit_remote_open = fake_submit
    presence.note_remote = fake_note
    client = _client(("203.0.113.7", 50123))
    try:
        with client.websocket_connect("/ws?token=" + TOKEN) as ws:
            _handshake(ws)
            # Telefon token'lı: açık telefon sorusu metni yutarsa kuyruğa/geri çağrıya gitmez, sohbete yazılır.
            ws.send_json({"type": "command", "id": "phone-ask-1", "text": "evet sil"})
            ack1 = _expect_ack(ws, "phone-ask-1", True)
            check("telefon sorusu cevabı kabul ack'i döner", ack1 == {"type": "command_ack", "id": "phone-ask-1", "accepted": True}, repr(ack1))
            check("telefon sorusu cevabı pending.submit_remote_open'a bir kez gitti",
                  submit_calls == ["evet sil"], repr(submit_calls))
            check("telefon sorusu cevabı presence.note_remote'u bir kez çağırdı", len(presence_calls) == 1, repr(presence_calls))
            check("telefon sorusu cevabı kuyruğa/on_remote_command'a gitmez",
                  _queued() == [] and remote_calls == [], f"q={_queued()!r} remote={remote_calls!r}")
            check("telefon sorusu cevabı sohbete bir kez yazıldı", _user_chat() == ["evet sil"], repr(_user_chat()))

            # Aynı kimlik tekrarı (farklı metinle bile) submit/presence/chat/kuyruk etkisi üretmez.
            ws.send_json({"type": "command", "id": "phone-ask-1", "text": "hayır"})
            ack2 = _expect_ack(ws, "phone-ask-1", True)
            check("telefon sorusu cevabı tekrarı aynı kabul ack'ini döner", ack2 == ack1, repr(ack2))
            check("telefon sorusu cevabı tekrarı ikinci etki üretmedi",
                  submit_calls == ["evet sil"] and len(presence_calls) == 1
                  and _user_chat() == ["evet sil"] and _queued() == [] and remote_calls == [],
                  f"submit={submit_calls!r} presence={presence_calls!r} chat={_user_chat()!r} q={_queued()!r}")

            # Açık telefon sorusu yoksa (submit False) normal WS komutuna düşer: kuyruk + callback + sohbet.
            mode["took"] = False
            ws.send_json({"type": "command", "id": "phone-chat-2", "text": "sohbet"})
            _expect_ack(ws, "phone-chat-2", True)
            q = _queued()
            check("telefon sorusu yokken komut normal kuyruğa düşer",
                  len(q) == 1 and q[0].get("text") == "sohbet" and q[0].get("source") == "ws"
                  and q[0].get("remote") is True, repr(q))
            check("telefon sorusu yokken normal komut callback/chat üretir",
                  remote_calls == ["sohbet"] and _user_chat() == ["evet sil", "sohbet"]
                  and len(presence_calls) == 1,
                  f"remote={remote_calls!r} chat={_user_chat()!r} presence={presence_calls!r}")
            check("telefon sorusu yokken submit ikinci kez denendi", submit_calls == ["evet sil", "sohbet"], repr(submit_calls))
    finally:
        P.submit_remote_open = orig_submit
        presence.note_remote = orig_note
        client.close()
        _clean()


def test_untrusted_and_unverified_are_dropped_before_ack() -> None:
    _clean()
    calls: list[str] = []
    server.on_remote_command = lambda text: calls.append(text)
    local = _client()
    remote = _client(("203.0.113.9", 50001))
    try:
        # Yerel ama token'sız: güvenilir sayılır fakat doğrulanmış değildir; komut ack bile almaz.
        with local.websocket_connect("/ws") as ws:
            _handshake(ws)
            ws.send_json({"type": "command", "id": "unverified-1", "text": "gizli"})
            ws.send_json({"type": "ping"})
            check("yerel token'sız geçerli komut ack almaz; sonraki mesaj pong", ws.receive_json() == {"type": "pong"})
            ws.send_json({"type": "command", "id": "bad id", "text": "gizli"})
            ws.send_json({"type": "ping"})
            check("yerel token'sız geçersiz kimlik invalid_id ack'i bile almaz", ws.receive_json() == {"type": "pong"})

        # Uzak token'sız: güvenilir de doğrulanmış da değil; yine sessizce düşer.
        with remote.websocket_connect("/ws") as ws:
            _handshake(ws)
            ws.send_json({"type": "command", "id": "unverified-remote", "text": "gizli"})
            ws.send_json({"type": "ping"})
            check("uzak token'sız komut ack almaz; sonraki mesaj pong", ws.receive_json() == {"type": "pong"})

        check("token'sız komutlar kuyruk/sohbet/geri çağrı üretmedi",
              _queued() == [] and _user_chat() == [] and calls == [],
              f"q={_queued()!r} chat={_user_chat()!r} calls={calls!r}")
    finally:
        local.close()
        remote.close()
        _clean()


def test_approval_note_only_on_fresh_acceptance() -> None:
    _clean()
    calls: list[str] = []
    server.on_remote_command = lambda text: calls.append(text)
    orig_open = server._pc_approval_open
    server._pc_approval_open = lambda: True
    client = _client()
    try:
        with client.websocket_connect("/ws?token=" + TOKEN) as ws:
            _handshake(ws)
            ws.send_json({"type": "command", "id": "approval-1", "text": "onayla"})
            ack = _expect_ack(ws, "approval-1", True)
            note = ws.receive_json()
            check("taze kabul approval_note gönderir",
                  ack == {"type": "command_ack", "id": "approval-1", "accepted": True}
                  and note.get("type") == "approval_note" and "text" in note, f"ack={ack!r} note={note!r}")
            # Tekrar aynı kimlik: yalnız ack; approval_note yeniden yollanmaz.
            ws.send_json({"type": "command", "id": "approval-1", "text": "onayla"})
            ack2 = _expect_ack(ws, "approval-1", True)
            ws.send_json({"type": "ping"})
            msg = ws.receive_json()
            check("tekrar kabulde approval_note ve yeni etki yok",
                  ack2 == ack and msg == {"type": "pong"} and len(_queued()) == 1
                  and _user_chat() == ["onayla"] and calls == ["onayla"],
                  f"ack2={ack2!r} msg={msg!r} q={_queued()!r} chat={_user_chat()!r}")
            # Yeni kimlik yine taze kabul + approval_note alır.
            ws.send_json({"type": "command", "id": "approval-2", "text": "onayla"})
            _expect_ack(ws, "approval-2", True)
            note2 = ws.receive_json()
            check("yeni kimlikle taze kabul yeniden approval_note alır",
                  note2.get("type") == "approval_note" and len(_queued()) == 2 and len(calls) == 2,
                  f"note={note2!r} q={_queued()!r} calls={calls!r}")
    finally:
        server._pc_approval_open = orig_open
        client.close()
        _clean()


def test_on_remote_command_sees_chat_entry_committed() -> None:
    _clean()
    seen: list[tuple[str, list[str], list[dict]]] = []

    def fake_remote(text: str) -> None:
        seen.append((text, _user_chat(), _queued()))

    server.on_remote_command = fake_remote
    client = _client()
    try:
        with client.websocket_connect("/ws?token=" + TOKEN) as ws:
            _handshake(ws)
            ws.send_json({"type": "command", "id": "order-chat-1", "text": "önce sohbet"})
            _expect_ack(ws, "order-chat-1", True)
        check("on_remote_command çağrıldığında yeni kullanıcı sohbet satırı kayıtlıydı",
              len(seen) == 1 and seen[0][0] == "önce sohbet" and seen[0][1] == ["önce sohbet"],
              repr(seen))
        check("on_remote_command çağrıldığında komut kuyruktaydı",
              len(seen) == 1 and len(seen[0][2]) == 1 and seen[0][2][0].get("text") == "önce sohbet"
              and seen[0][2][0].get("source") == "ws",
              repr(seen))
        check("geri çağrı sonrası sohbette tek satır kaldı",
              len(server.chat_log) == 1 and _user_chat() == ["önce sohbet"],
              repr(server.chat_log))
    finally:
        client.close()
        _clean()


def test_concurrent_remember_chat_unique_sequential_ids() -> None:
    _clean()
    start = server._CHAT_SEQ[0]
    workers = 4
    per_worker = 10
    total = workers * per_worker  # _CHAT_MAX (80) altında kalır; kırpma satır kaybettirmez
    barrier = threading.Barrier(workers)
    returned: list[dict] = []
    returned_lock = threading.Lock()
    errors: list[str] = []

    def worker(i: int) -> None:
        try:
            barrier.wait(timeout=5)
            local = [server.remember_chat("user", f"yarış-{i}-{j}") for j in range(per_worker)]
            with returned_lock:
                returned.extend(local)
        except Exception:
            errors.append(traceback.format_exc())

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(workers)]
    try:
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)
        check("eşzamanlı remember_chat iş parçacıkları takılmadı",
              all(not t.is_alive() for t in threads),
              f"yaşayan={[t.name for t in threads if t.is_alive()]}")
        check("eşzamanlı remember_chat hata vermedi", not errors, "\n".join(errors)[:600])
        ids = sorted(e.get("id") for e in returned if isinstance(e, dict))
        expected_ids = list(range(start + 1, start + total + 1))
        check("eşzamanlı remember_chat benzersiz ardışık kimlikler üretti",
              len(returned) == total and all(isinstance(e, dict) for e in returned)
              and len(set(ids)) == total and ids == expected_ids,
              f"ids={ids!r} beklenen={expected_ids!r}")
        expected_texts = {f"yarış-{i}-{j}" for i in range(workers) for j in range(per_worker)}
        log = list(server.chat_log)
        log_ids = sorted(e.get("id") for e in log)
        check("eşzamanlı remember_chat tüm beklenen satırları kaydetti",
              len(log) == total and log_ids == expected_ids
              and {e.get("text") for e in log} == expected_texts
              and all(e.get("role") == "user" for e in log),
              f"len={len(log)} ids={log_ids!r} texts={sorted(e.get('text') for e in log)!r}")
    finally:
        for t in threads:
            t.join(timeout=2)
        _clean()


TESTS = [
    test_accept_replay_same_socket_and_reconnect,
    test_invalid_ids_rejected_without_effects_or_echo,
    test_empty_and_cached_rejection,
    test_legacy_no_id_command_gets_no_ack,
    test_concurrent_same_id_across_two_sockets,
    test_phone_pending_question_branch_is_idempotent,
    test_untrusted_and_unverified_are_dropped_before_ack,
    test_approval_note_only_on_fresh_acceptance,
    test_on_remote_command_sees_chat_entry_committed,
    test_concurrent_remember_chat_unique_sequential_ids,
]


def main() -> int:
    try:
        for fn in TESTS:
            print(f"\n--- {fn.__name__} ---")
            try:
                fn()
            except Exception:
                traceback.print_exc()
                FAILS.append(f"{fn.__name__} (istisna)")
    finally:
        _clean()
        shutil.rmtree(TMP, ignore_errors=True)
    if FAILS:
        print(f"\n{len(FAILS)} kontrol başarısız:")
        for f in FAILS:
            print(" -", f)
        return 1
    print("\nTüm WS komut idempotency kontrolleri geçti.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
