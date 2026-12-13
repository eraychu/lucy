"""Proof that a typed message comes from Lucy's OWN window (slice 6m, F1/F2/F3).

The API token sits in `data/api_token.txt` under Eray's own Windows account, so any process Lucy starts can read it: it
proves "this caller holds the file", not "this is Eray at the keyboard". A red-line approval at the PC must therefore rest
on something her tool surface cannot produce: his voice through the microphone loop, or text typed into the Qt window the
desktop shell itself owns. This module is the second half.

At process start a random secret is generated and kept in MEMORY ONLY: never written to disk, never in the environment, a
URL, a log or a tool result (`core/secret_filter.redact_token` masks it like the token). The Qt shell (`body/bridge.py`)
hands it, together with the API token, to the page it loads by running a script inside that page (`runJavaScript` /
`QWebEngineScript`, only for this server's own origin). The page puts the secret on the WebSocket `command` messages it
sends; the server accepts a message as "typed in Lucy's own window" only when the secret matches (`proves`). Text that
arrives without it — the browser `/pc` page, `tools/lucy_drive.py`, anything holding only the API token — is ordinary chat:
a request, never an approval.

Known limit (stated honestly): a process running as the same Windows user with debug rights could read this process's
memory; that is outside what a text filter or a token can stop. The secret is a speed bump with a much higher step than the
token file, not a boundary against the OS.
"""
from __future__ import annotations

import hmac
import json
import secrets

_SECRET: str = secrets.token_urlsafe(32)   # generated at import (process start); never persisted anywhere


def proves(candidate) -> bool:
    """The message carries this process's secret (constant-time compare). A non-string / empty value never proves."""
    c = candidate if isinstance(candidate, str) else ""
    # bytes: `hmac.compare_digest` raises TypeError on a str with non-ASCII characters (a hostile message must not crash the socket)
    return bool(c) and hmac.compare_digest(c.encode("utf-8", "surrogatepass"), _SECRET.encode("utf-8"))


def known_secret() -> str:
    """For the log/result filter only (`secret_filter.redact_token`): the current value so it can be masked."""
    return _SECRET


def page_script(port: int) -> str:
    """The script the Qt shell runs inside the page it loaded: `window.__lucyQt = {s: secret, t: api token}`. It does
    nothing outside this server's own origin (a link to an external site gets nothing). The caller never logs it."""
    from core import api_auth

    origins = [f"http://127.0.0.1:{int(port)}", f"http://localhost:{int(port)}"]
    return ("(function(){try{if(" + json.dumps(origins) + ".indexOf(location.origin)<0)return;"
            "window.__lucyQt={s:" + json.dumps(_SECRET) + ",t:" + json.dumps(api_auth.token()) + "};}catch(e){}})();")
