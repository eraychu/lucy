"""web_search: a result that is empty says WHY (live review 2026-12-08, 11:06:00).

Eray's session: `web_search` for a Marvel Rivals character returned "Arama bağlantı hatası: No results found." — the ddgs
library raises `DDGSException("No results found.")` for an EMPTY answer; the tool reported it as a connection error and the
region-less retry (which sits after the Turkish-region call) never ran because the raise skipped it. Pinned here:
- an empty first try (raising or returning []) is followed by the region-less try, and its results are used;
- both empty without any failure → `SONUÇ YOK` (empty), the text says it is not a connection problem;
- a real failure (timeout / rate limit / other) → `ARAMA HATASI` / `ARAMA ZAMAN AŞIMI`, saying nothing about "no results";
- the research backend (`search_results`) gets the same retry.
No network: fake ddgs client.
"""
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PASS = 0


def check(cond, msg=""):
    global PASS
    if not cond:
        raise AssertionError(msg)
    PASS += 1


class DDGSException(Exception):
    """Same class name as the library's (the classifier reads names/texts, not the library import)."""


class RatelimitException(DDGSException):
    pass


class TimeoutException(DDGSException):
    pass


ROW = [{"title": "T", "body": "B", "href": "https://x.example/a"}]


def fake(script):
    """A DDGS stand-in: `script` = list of outcomes per call (list → returned, Exception → raised)."""
    calls = []

    class _F:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def text(self, query, region=None, max_results=4):
            calls.append(region)
            out = script[min(len(calls) - 1, len(script) - 1)]
            if isinstance(out, Exception):
                raise out
            return out
    return _F, calls


def search(script, q="Marvel Rivals Invisible Woman tier list"):
    from tools import web as W

    cls, calls = fake(script)
    with patch.object(W, "DDGS", cls), patch.object(W, "_fetch_live_fx", return_value=None), \
            patch.object(W, "_fetch_live_weather", return_value=None):
        return W.search_web_live(q, max_results=4), calls


def main():
    from core import tool_result as T

    # 1) the 11:06 case: the Turkish-region try raises "No results found." → the region-less try runs and answers
    out, calls = search([DDGSException("No results found."), ROW])
    check(calls == ["tr-tr", None], f"ikinci (bölgesiz) deneme çalıştı: {calls}")
    check("x.example/a" in out and T.is_ok(out), f"ikinci denemenin sonucu verildi: {out[:80]}")

    # 2) first try returns [] (no raise) → same retry
    out, calls = search([[], ROW])
    check(calls == ["tr-tr", None] and "x.example/a" in out, "boş liste de ikinci denemeye gider")

    # 3) both empty, no failure → SONUÇ YOK (empty), says it is not a connection error, names the query
    out, calls = search([DDGSException("No results found."), DDGSException("No results found.")])
    check(out.startswith("SONUÇ YOK") and T.classify(out).status == "empty", f"boş sonuç 'empty' sınıfı: {out[:60]}")
    check("bağlantı sorunu değil" in out and "Marvel Rivals Invisible Woman" in out, out)
    check("bağlantı hatası" not in out.lower(), "boş sonuç bağlantı hatası diye anılmaz")
    out, _ = search([[], []])
    check(out.startswith("SONUÇ YOK"), "iki boş liste de SONUÇ YOK")

    # 4) real failures state themselves
    out, _ = search([TimeoutException("operation timed out"), TimeoutException("operation timed out")])
    check(out.startswith("ARAMA ZAMAN AŞIMI") and T.classify(out).status == "timeout", f"zaman aşımı: {out[:70]}")
    check("olmadığı anlamına gelmez" in out and "SONUÇ YOK" not in out, out)
    out, _ = search([RatelimitException("429"), RatelimitException("429")])
    check(out.startswith("ARAMA HATASI") and T.classify(out).status == "error" and "istek sınırı" in out, out[:90])
    out, _ = search([ConnectionError("getaddrinfo failed"), ConnectionError("getaddrinfo failed")])
    check(out.startswith("ARAMA HATASI") and "ConnectionError" in out, out[:100])
    # a real failure on the first try, empty on the second: the failure is what is reported (it may be why it is empty)
    out, _ = search([TimeoutException("timed out"), []])
    check(out.startswith("ARAMA ZAMAN AŞIMI"), out[:60])
    # a failure on the first try, results on the second: the results win
    out, _ = search([TimeoutException("timed out"), ROW])
    check("x.example/a" in out and T.is_ok(out), "ilk deneme hata, ikinci sonuç: sonuç verilir")

    # 5) the client itself cannot start → a stated failure, not a crash
    from tools import web as W

    class _Boom:
        def __init__(self, *a, **k):
            raise OSError("proxy refused")
    with patch.object(W, "DDGS", _Boom), patch.object(W, "_fetch_live_fx", return_value=None), \
            patch.object(W, "_fetch_live_weather", return_value=None):
        out = W.search_web_live("x y z")
    check(out.startswith("ARAMA HATASI") and "proxy refused" in out, out[:100])

    # 6) the live FX line survives a failed search (unchanged behaviour)
    cls, _ = fake([TimeoutException("timed out")])
    with patch.object(W, "DDGS", cls), patch.object(W, "_fetch_live_fx", return_value="[CANLI DÖVİZ PİYASASI]: 1 USD = 41.00 TL"), \
            patch.object(W, "_fetch_live_weather", return_value=None):
        out = W.search_web_live("dolar kaç TL")
    check("CANLI DÖVİZ" in out and "ARAMA" not in out, out[:80])

    # 7) research backend: same retry (it used to return [] when the first try raised)
    cls, calls = fake([DDGSException("No results found."), ROW])
    rows = W.search_results("Marvel Rivals meta", 4, ddgs_factory=lambda: cls())
    check(calls == ["tr-tr", None] and rows and rows[0]["href"] == "https://x.example/a", f"{calls} {rows}")
    cls, _ = fake([TimeoutException("timed out")])
    check(W.search_results("x y", 4, ddgs_factory=lambda: cls()) == [], "araştırma: hep hata → boş liste (eski sözleşme)")

    # 8) one budget for the whole search (review #17): a first try that burned its whole timeout is NOT followed by a second
    #    one; a first try that failed fast still gets its region-less retry; the stated reason stays the first one
    clock = [100.0]
    tries = []

    class _Slow:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def text(self, query, region=None, max_results=4):
            tries.append(region)
            clock[0] += 8.0
            raise TimeoutException("operation timed out")
    with patch.object(W, "DDGS", _Slow), patch.object(W, "_fetch_live_fx", return_value=None),             patch.object(W, "_fetch_live_weather", return_value=None), patch.object(W.time, "monotonic", lambda: clock[0]):
        out = W.search_web_live("x y z")
    check(tries == ["tr-tr"], f"a timed-out first try is not repeated: {tries}")
    check(out.startswith("ARAMA ZAMAN AŞIMI") and T.classify(out).status == "timeout", out[:60])
    tries.clear()
    clock[0] = 100.0
    seen_deadline = []
    real_left = W._left

    def _spy(deadline, cap, floor=1.0):
        seen_deadline.append(deadline)
        return real_left(deadline, cap, floor)
    cls, calls = fake([DDGSException("No results found."), ROW])
    with patch.object(W, "DDGS", cls), patch.object(W, "_fetch_live_fx", return_value=None),             patch.object(W, "_fetch_live_weather", return_value=None), patch.object(W, "_left", _spy):
        out = W.search_web_live("x y z")
    check(calls == ["tr-tr", None] and "x.example/a" in out and seen_deadline and seen_deadline[0] is not None,
          f"a fast first answer still gets the region-less retry: {calls}")

    print(f"WEB SEARCH NEDEN TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
