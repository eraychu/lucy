"""Uzak giriş — telefon/web arayüzünden gelen komutları alma."""

def pop_remote_command():
    """Telefon/web arayüzünden gelen yazılı komutu alır (yoksa None)."""
    try:
        import server
        item = server.remote_queue.get_nowait()
        text = (item.get("text") or "").strip() or None
        if text:
            server.set_source("phone")
        return text
    except Exception:
        return None