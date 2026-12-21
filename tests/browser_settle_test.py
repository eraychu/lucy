"""Playwright with a throwaway context and routed fixtures. No profile, network or desktop input."""
from __future__ import annotations

import statistics
import sys
import time
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import browser as B  # noqa: E402

ORIGIN = "https://lucy-fixture.invalid"
FORM = """
<!doctype html><title>Fixture</title>
<form onsubmit="event.preventDefault(); location.href='/result'">
  <input aria-label="Sorgu">
  <button type="button" onclick="document.querySelector('output').textContent='OK'">Önizle</button>
</form>
<output></output>
<div style="height:2400px"></div><button>Son</button>
"""

_ITEM = re.compile(r"^\[(\d+)\] <[^>]+> (.+)$", re.MULTILINE)
PROOF = "Alan geri okundu, istenen metinle eşleşti. Bu kontrol yalnız alan değerini kapsar."
FAIL = "DOĞRULANAMADI — "


def _fresh_id(state, label):
    ids = [int(item_id) for item_id, text in _ITEM.findall(state) if text.strip() == label]
    assert len(ids) == 1, (label, ids, state)
    return ids[0]


def _fixture(route):
    path = route.request.url.removeprefix(ORIGIN)
    html = {
        "/": FORM,
        "/result": "<title>Result</title><p>Ready</p>",
        "/async": """<title>Loading</title><p>Pending</p>
            <script>fetch('/detail').then(r => r.text()).then(t => {
                document.querySelector('p').textContent=t;
            })</script>""",
        "/busy": """<main aria-busy="true">Pending</main>
            <script>setTimeout(() => {
                document.querySelector('main').outerHTML='<main>Ready</main>';
            }, 235)</script>""",
        "/shell": """<main></main>
            <script>setTimeout(() => document.querySelector('main').textContent='Ready', 200)</script>""",
        "/changing": """<main>Updating</main>
            <script>setInterval(() => document.querySelector('main').textContent =
                'Updating ' + Date.now(), 20)</script>""",
        "/private": """<input type="password" aria-label="Parola" value="fixture-private">
            <textarea>fixture-content</textarea><input type="submit" value="Devam">""",
        "/changed": """<title>Changed</title><input aria-label="Sorgu"><output></output>
            <script>
            const el = document.querySelector('input');
            el.addEventListener('input', () => setTimeout(() => {
                el.value = 'değişti';
                document.querySelector('output').textContent = 'changed';
            }, 80));
            </script>""",
        "/detached": """<title>Detached</title><input aria-label="Sorgu"><output></output>
            <script>
            const el = document.querySelector('input');
            el.addEventListener('input', () => setTimeout(() => {
                const fresh = document.createElement('input');
                fresh.setAttribute('aria-label', 'Sorgu');
                fresh.addEventListener('input', () => {
                    document.querySelector('output').textContent = 'rewrote:' + fresh.value;
                });
                el.replaceWith(fresh);
                document.querySelector('output').textContent = 'replaced';
            }, 80));
            </script>""",
        "/echo": """<title>Echo</title><input aria-label="Sorgu"><output></output>
            <script>
            document.querySelector('input').addEventListener('input', e => {
                document.querySelector('output').textContent = 'V:' + e.target.value;
            });
            </script>""",
        "/noisy": """<title>Noisy</title><input aria-label="Sorgu"><b></b><output>0</output>
            <script>
            let n = 0;
            setInterval(() => {
                document.querySelector('output').textContent = String(++n);
            }, 20);
            document.querySelector('input').addEventListener('input', e => {
                document.querySelector('b').textContent = 'V:' + e.target.value;
            });
            </script>""",
    }.get(path)
    if path == "/detail":
        time.sleep(0.23)
        route.fulfill(content_type="text/plain; charset=utf-8", body="Ready")
    elif html:
        route.fulfill(content_type="text/html; charset=utf-8", body=html)
    else:
        route.abort()


def _flow(actor):
    start = time.monotonic()
    state = actor.call("open", url=ORIGIN + "/")
    assert "Sorgu" in state and "Önizle" in state, state
    state = actor.call("type", element_id=_fresh_id(state, "Sorgu"), text="test")
    assert "Önizle" in state, state
    assert state.startswith(PROOF) and state.count(PROOF) == 1, state
    assert "test" not in state, state
    state = actor.call("click", element_id=_fresh_id(state, "Önizle"))
    assert "OK" in state, state
    state = actor.call("type", element_id=_fresh_id(state, "Sorgu"), text="test", press_enter=True)
    assert "Ready" in state and "/result" in state, state
    assert PROOF not in state, state
    state = actor.call("back")
    assert "Önizle" in state, state
    state = actor.call("scroll", direction="down", amount=2400)
    assert "<button> Son" in state and "KONUMU: %100" in state, state
    return time.monotonic() - start


def _run(bench: bool):
    actor = B._BrowserActor(headed=False)

    def isolated_page():
        if actor._page is None:
            actor._context = actor._ensure_headless().new_context(service_workers="block")
            actor._context.route("**/*", _fixture)
            actor._page = actor._context.new_page()
        return actor._page

    actor._ensure_page = isolated_page
    try:
        times = [_flow(actor) for _ in range(3 if bench else 1)]
        print("Six actions (s)", [round(t, 3) for t in times], "median", round(statistics.median(times), 3))
        for path in ("/async", "/busy", "/shell"):
            state = actor.call("open", url=ORIGIN + path)
            assert "Ready" in state and "Pending" not in state, state
        state = actor.call("open", url=ORIGIN + "/changing", _timeout=4)
        assert "Updating" in state and "browser_state" in state and "Yapıldı" not in state, state
        state = actor.call("open", url=ORIGIN + "/private")
        assert "Parola" in state and "Devam" in state, state
        assert "fixture-" not in state and "fixture-" not in str(B.last_dom()), state
        state = actor.call("open", url=ORIGIN + "/echo")
        state = actor.call("type", element_id=_fresh_id(state, "Sorgu"), text="ek", clear=False)
        assert PROOF not in state and "V:ek" in state, state
        state = actor.call("open", url=ORIGIN + "/echo")
        state = actor.call("click", element_id=_fresh_id(state, "Sorgu"))
        state = actor.call("type", text="odak")
        assert PROOF not in state and "V:odak" in state, state
        for path in ("/changed", "/detached"):
            state = actor.call("open", url=ORIGIN + path)
            state = actor.call("type", element_id=_fresh_id(state, "Sorgu"), text="gizli-hedef")
            assert state.startswith(FAIL) and PROOF not in state and "gizli-hedef" not in state, state
            state = actor.call("state")
            if path == "/changed":
                assert "changed" in state, state
            else:
                assert "replaced" in state and "rewrote:" not in state, state
        state = actor.call("open", url=ORIGIN + "/noisy", _timeout=4)
        state = actor.call("type", element_id=_fresh_id(state, "Sorgu"), text="sabit")
        assert PROOF not in state and "Sayfa hâlâ değişiyor" in state and "V:sabit" in state, state
        assert actor.call("click").startswith("HATA:"), "a missing target must not act"
    finally:
        actor.close()
        B.forget_dom()


if __name__ == "__main__":
    _run("--bench" in sys.argv)
    print("browser_settle_test OK")
