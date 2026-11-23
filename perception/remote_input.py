"""Uzak giriş — telefon/web arayüzünden gelen komutları alma."""

def pop_remote_command():
    """Telefon/web arayüzünden gelen yazılı komutu alır (yoksa None). Claude test mode (`core/claudetest`): the queue
    item's channel flag arms exactly this text (dev switch only); any other popped command disarms it."""
    try:
        import server
        item = server.remote_queue.get_nowait()
        text = (item.get("text") or "").strip() or None
        if text:
            server.set_source("phone")
            from core import claudetest
            if item.get("test") is True:
                claudetest.arm(text)
            else:
                claudetest.disarm()
        return text
    except Exception:
        return None
