"""Show Eray the link that opens Lucy on his phone (6l, 6m).

The link carries the API token — the one key between his phone and the tools Lucy runs on this PC — so it is shown only in
this window and is never printed, logged or put in a file. 6m (F7): the window is excluded from screen capture
(`SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`: Lucy's own screenshots show it as nothing) and has no copy button and no
selectable text (the clipboard is readable by her tools): he scans the QR code (needs the `qrcode` package) or types the link.
Lucy's tool surface cannot run this script (`core/secret_guard`). Usage: `python tools/phone_link.py` (or `Telefon Linki.bat`).
Open the link on the phone once; it keeps the key in its browser.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

WDA_NONE = 0x0
WDA_MONITOR = 0x1                # older Windows: the window shows black in captures
WDA_EXCLUDEFROMCAPTURE = 0x11    # Windows 10 2004+: the window is simply absent from captures


def exclude_from_capture(hwnd: int) -> int:
    """Keep this window out of every screen capture. Returns the affinity that took (WDA_EXCLUDEFROMCAPTURE, the older
    WDA_MONITOR, or WDA_NONE when neither is supported / not Windows). A failure never stops the window from opening."""
    if sys.platform != "win32" or not hwnd:
        return WDA_NONE
    try:
        import ctypes

        user32 = ctypes.windll.user32
        for mode in (WDA_EXCLUDEFROMCAPTURE, WDA_MONITOR):
            if user32.SetWindowDisplayAffinity(ctypes.c_void_p(hwnd), mode):
                return mode
    except (OSError, AttributeError):
        pass
    return WDA_NONE


def _toplevel_hwnd(root) -> int:
    import ctypes

    inner = root.winfo_id()
    try:
        top = ctypes.windll.user32.GetAncestor(ctypes.c_void_p(inner), 2)   # GA_ROOT: tk's frame window is the real top-level
    except (OSError, AttributeError):
        top = 0
    return int(top or inner)


def _addresses() -> list:
    import socket

    from core import api_auth

    out = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            out.append(("Aynı Wi-Fi / LAN", s.getsockname()[0]))
    except OSError:
        pass
    for ip in sorted(api_auth.own_addresses()):
        if ip.startswith("100.") and ip.count(".") == 3:
            out.append(("Tailscale", ip))
    return out


def main() -> int:
    import tkinter as tk

    from body.pet_config import PORT
    from core import api_auth

    links = [(label, api_auth.phone_url(ip, PORT)) for label, ip in _addresses()]
    root = tk.Tk()
    root.title("Lucy - telefon bağlantısı")
    root.geometry("760x%d" % (160 + 70 * max(1, len(links))))
    tk.Label(root, text="Bu bağlantıyı telefonda bir kez aç (anahtarı içerir; kimseyle paylaşma). Bu pencere ekran "
                        "görüntüsünde görünmez; kopyalama yok: QR kodu okut ya da elle yaz.",
             anchor="w", justify="left", wraplength=720).pack(fill="x", padx=12, pady=(12, 6))
    if not links:
        tk.Label(root, text="Ağ adresi bulunamadı.").pack(padx=12, pady=6)
    for label, url in links:
        tk.Label(root, text=label, anchor="w", font=("Segoe UI", 9, "bold")).pack(fill="x", padx=12)
        # A Label, not an Entry: nothing here can be selected or copied to the clipboard.
        tk.Label(root, text=url, anchor="w", justify="left", font=("Consolas", 10)).pack(fill="x", padx=12, pady=(0, 8))
    try:
        import qrcode
        from PIL import ImageTk

        if links:
            img = qrcode.make(links[0][1]).resize((220, 220))
            photo = ImageTk.PhotoImage(img)
            lab = tk.Label(root, image=photo)
            lab.image = photo
            lab.pack(pady=6)
    except Exception:  # noqa: BLE001, S110 — the QR is a convenience; the link above can be typed
        tk.Label(root, text="(QR için `qrcode` ve `pillow` paketleri gerekir; yoksa bağlantıyı elle yaz.)",
                 anchor="w", fg="#666666").pack(fill="x", padx=12, pady=(0, 6))
    root.update()
    exclude_from_capture(_toplevel_hwnd(root))
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
