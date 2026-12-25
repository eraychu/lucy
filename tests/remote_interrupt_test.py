"""Queued typed commands seal the active spoken turn before its listener wakes."""
import threading


def test_remote_command_seals_dispatch_until_interruption_is_handled():
    from core.turn.voice_draft import SpeechHold, dispatch_guard, proposal
    from mind.dialog_loop import _release_dispatch_hold, _remote_interruption_callback

    hold = SpeechHold()
    wake = threading.Event()
    pending = threading.Event()
    lock = threading.Lock()
    observed = []
    callback = _remote_interruption_callback(hold, wake, pending, lock, observed.append)

    old_revision = hold.revision
    with proposal(hold, old_revision, None, None):
        allowed = dispatch_guard()
        callback("Yeni hedef")
        _release_dispatch_hold(hold, pending)

        assert observed == ["Yeni hedef"]
        assert wake.is_set() and pending.is_set()
        assert hold.listening()
        assert not allowed(), "a queued correction must invalidate a delayed proposal"

        pending.clear()
        _release_dispatch_hold(hold, pending)
        assert not hold.listening()
        assert old_revision != hold.revision


def test_command_acceptance_waits_for_a_file_effect_boundary():
    import server

    accepted = []
    original_callback = server.on_remote_command
    with server.remote_command_effect_lock:
        server.on_remote_command = accepted.append
        worker = threading.Thread(target=server._accept_command, args=("Yeni istek",))
        worker.start()
        assert server.remote_queue.empty()
        accepted.append("dosya etkisi tamamlandı")
    worker.join(timeout=2)
    try:
        assert not worker.is_alive()
        item = server.remote_queue.get_nowait()
        assert item["text"] == "Yeni istek"
        assert accepted == ["dosya etkisi tamamlandı", "Yeni istek"]
    finally:
        server.on_remote_command = original_callback

