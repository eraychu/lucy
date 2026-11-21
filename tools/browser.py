import atexit
from core.jarvis_log import swallowed as _swallowed
from pathlib import Path
import queue
import threading
from playwright.sync_api import sync_playwright


PROFILE_DIR = Path(__file__).resolve().parent.parent / "data" / "browser_profile"

CAPTCHA_HINTS = (
    "verify you are human",
    "i'm not a robot",
    "ben robot değilim",
    "insan olduğunuzu doğrulayın",
    "recaptcha",
    "hcaptcha",
    "cloudflare",
    "security check",
    "güvenlik doğrulaması",
)

EXTRACT_DOM_JS = """
() => {
    document.querySelectorAll('[data-jarvis-id]').forEach(el => el.removeAttribute('data-jarvis-id'));
    const selector = 'a, button, input, textarea, select, [role="button"], [role="link"], [role="tab"], [contenteditable="true"]';
    const candidates = Array.from(document.querySelectorAll(selector));
    const items = [];
    let idx = 1;

    for (const el of candidates) {
        if (idx > 65) break;
        const rect = el.getBoundingClientRect();
        const style = window.getComputedStyle(el);
        if (rect.width < 6 || rect.height < 6) continue;
        if (style.visibility === 'hidden' || style.display === 'none' || style.opacity === '0') continue;
        if (rect.bottom < -120 || rect.top > window.innerHeight + 200) continue;

        el.setAttribute('data-jarvis-id', String(idx));
        const tag = el.tagName.toLowerCase();
        const type = el.getAttribute('type') || '';
        const role = el.getAttribute('role') || '';
        const aria = el.getAttribute('aria-label') || '';
        const placeholder = el.getAttribute('placeholder') || '';
        const name = el.getAttribute('name') || '';
        const href = tag === 'a' ? (el.getAttribute('href') || '') : '';
        const autocomplete = el.getAttribute('autocomplete') || '';
        let label = (el.innerText || el.value || aria || placeholder || name || '').replace(/\\s+/g, ' ').trim();
        if (label.length > 70) label = label.slice(0, 67) + '...';

        items.push({
            id: idx,
            tag,
            type,
            role,
            label,
            placeholder,
            href: href.slice(0, 90),
            autocomplete: autocomplete.slice(0, 60)
        });
        idx++;
    }

    const bodyText = (document.body ? document.body.innerText : '').replace(/\\n{3,}/g, '\\n\\n').trim();
    const scrollY = Math.round(window.scrollY || 0);
    const viewH = Math.round(window.innerHeight || 900);
    const totalH = Math.max(viewH, Math.round((document.documentElement && document.documentElement.scrollHeight) || viewH));
    const pct = Math.min(100, Math.round(((scrollY + viewH) / totalH) * 100));
    const frames = Array.from(document.querySelectorAll('iframe')).slice(0, 20).map(f => ({
        src: (f.getAttribute('src') || '').slice(0, 160),
        allow: (f.getAttribute('allow') || '').slice(0, 160)
    }));

    return {
        title: document.title || '',
        url: window.location.href || '',
        items,
        frames,
        text: bodyText.slice(0, 4800),
        scrollInfo: { scrollY, viewH, totalH, pct }
    };
}
"""


# Son DOM özeti (Adım 4 Görev 5: `core/redline/gui.py` tıklanacak öğenin türünü buradan okur — `[numara]` kimlikleri
# modelin son gördüğü durumla aynıdır). Yalnız yapı: url, başlık, öğeler (etiket dahil), iframe kaynak/izinleri; sayfanın
# gövde metni TUTULMAZ.
_LAST_DOM: dict | None = None
_LAST_DOM_LOCK = threading.Lock()


def _remember_dom(data) -> None:
    global _LAST_DOM
    if not isinstance(data, dict):
        return
    snap = {"url": str(data.get("url") or ""), "title": str(data.get("title") or ""),
            "items": [dict(i) for i in (data.get("items") or []) if isinstance(i, dict)],
            "frames": [dict(f) for f in (data.get("frames") or []) if isinstance(f, dict)]}
    with _LAST_DOM_LOCK:
        _LAST_DOM = snap


def last_dom() -> dict | None:
    """Son `browser_state`/eylem çıktısının yapısal DOM özeti (kopya) ya da None (tarayıcı henüz okunmadı)."""
    with _LAST_DOM_LOCK:
        if _LAST_DOM is None:
            return None
        return {"url": _LAST_DOM["url"], "title": _LAST_DOM["title"],
                "items": [dict(i) for i in _LAST_DOM["items"]], "frames": [dict(f) for f in _LAST_DOM["frames"]]}


class _BrowserActor:
    def __init__(self):
        self._cmd_q = queue.Queue()
        self._thread = None
        self._lock = threading.Lock()
        self._pw = None
        self._context = None
        self._page = None
        atexit.register(self.close)

    def _ensure_worker(self):
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._cmd_q = queue.Queue()
                self._thread = threading.Thread(target=self._loop, daemon=True)
                self._thread.start()

    def _ensure_page(self):
        if self._pw is None:
            self._pw = sync_playwright().start()
        if self._context is None:
            PROFILE_DIR.mkdir(parents=True, exist_ok=True)
            last_err = None
            # Otomasyon tarayıcısı tercih edilebilir (data/preferences.json -> browser.automation).
            # Not: Playwright Opera'yı desteklemez; Opera için connect_over_cdp gerekir.
            order = []
            try:
                from core import preferences
                pref = preferences.normalize_browser(preferences.get("browser.automation", "") or "")
                if pref in ("edge", "chrome"):
                    order.append({"channel": "msedge" if pref == "edge" else "chrome"})
            except Exception:
                _swallowed()
            order += [{"channel": "msedge"}, {"channel": "chrome"}, {}]
            for opts in order:
                try:
                    self._context = self._pw.chromium.launch_persistent_context(
                        user_data_dir=str(PROFILE_DIR),
                        headless=False,
                        no_viewport=True,
                        args=["--start-maximized"],
                        timeout=12000,
                        **opts,
                    )
                    break
                except Exception as exc:
                    last_err = exc
            if self._context is None:
                raise RuntimeError(f"Tarayıcı başlatılamadı: {last_err}")

        pages = [p for p in self._context.pages if not p.is_closed()]
        if self._page is None or self._page.is_closed():
            self._page = pages[0] if pages else self._context.new_page()
        return self._page

    def _format_state(self, page):
        try:
            page.wait_for_load_state("domcontentloaded", timeout=4000)
        except Exception:
            _swallowed()
        data = page.evaluate(EXTRACT_DOM_JS)
        _remember_dom(data)
        title = data.get("title", "")
        url = data.get("url", "")
        items = data.get("items", [])
        text = data.get("text", "")
        sinfo = data.get("scrollInfo") or {}

        low_all = (title + "\n" + text).lower()
        captcha_warn = any(h in low_all for h in CAPTCHA_HINTS)

        lines = [
            f"[TARAYICI] Başlık: {title}",
            f"URL: {url}",
            f"[SAYFA KONUMU: %{sinfo.get('pct', 100)} | {sinfo.get('scrollY', 0)}/{sinfo.get('totalH', 0)} px]",
        ]
        if captcha_warn:
            lines.append("[DİKKAT: Doğrulama / CAPTCHA ekranı algılandı! Eray'dan bu adımı geçmesini iste.]")

        lines.append("\n[ETKİLEŞİMLİ ÖĞELER]:")
        if not items:
            lines.append("- Görünür alanda tıklanabilir öğe bulunamadı.")
        else:
            for it in items:
                meta = it["tag"]
                if it["type"]:
                    meta += f":{it['type']}"
                elif it["role"]:
                    meta += f":{it['role']}"
                desc = it["label"] or it["placeholder"] or "(etiketsiz)"
                extra = f" -> {it['href']}" if it["href"] else ""
                lines.append(f"[{it['id']}] <{meta}> {desc}{extra}")

        if text:
            lines.append(f"\n[GÖRÜNÜR METİN ÖZETİ]:\n{text}")
        return "\n".join(lines)

    def _handle(self, action, kwargs):
        if action == "close":
            self._shutdown_sync()
            return "Tarayıcı kapatıldı."

        page = self._ensure_page()

        if action == "open":
            url = (kwargs.get("url") or "").strip()
            if not url:
                return "HATA: URL belirtilmedi."
            if not url.startswith(("http://", "https://", "data:", "file://")):
                url = "https://" + url
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
            page.wait_for_timeout(500)
            return self._format_state(page)

        if action == "state":
            return self._format_state(page)

        if action == "click":
            el_id = kwargs.get("element_id")
            text = (kwargs.get("text") or "").strip()
            if el_id is not None:
                loc = page.locator(f'[data-jarvis-id="{int(el_id)}"]').first
                loc.scroll_into_view_if_needed(timeout=4000)
                loc.click(timeout=7000)
            elif text:
                page.get_by_text(text, exact=False).first.click(timeout=7000)
            else:
                return "HATA: element_id veya text gerekli."
            page.wait_for_timeout(600)
            return self._format_state(page)

        if action == "type":
            el_id = kwargs.get("element_id")
            text = str(kwargs.get("text") or "")
            clear = bool(kwargs.get("clear", True))
            press_enter = bool(kwargs.get("press_enter", False))
            if el_id is not None:
                loc = page.locator(f'[data-jarvis-id="{int(el_id)}"]').first
                loc.scroll_into_view_if_needed(timeout=4000)
                loc.click(timeout=5000)
                if clear:
                    loc.fill(text, timeout=5000)
                else:
                    loc.type(text, delay=20)
            else:
                page.keyboard.type(text, delay=20)
            if press_enter:
                page.keyboard.press("Enter")
                page.wait_for_timeout(800)
            else:
                page.wait_for_timeout(250)
            return self._format_state(page)

        if action == "scroll":
            direction = (kwargs.get("direction") or "down").lower()
            amount = int(kwargs.get("amount") or 1100)
            delta = amount if direction != "up" else -amount
            page.mouse.wheel(0, delta)
            page.wait_for_timeout(350)
            return self._format_state(page)

        if action == "back":
            page.go_back(wait_until="domcontentloaded", timeout=10000)
            page.wait_for_timeout(400)
            return self._format_state(page)

        return f"HATA: Bilinmeyen tarayıcı işlemi: {action}"

    def _shutdown_sync(self):
        for obj, method in ((self._context, "close"), (self._pw, "stop")):
            if obj is not None:
                try:
                    getattr(obj, method)()
                except Exception:
                    _swallowed()
        self._page = None
        self._context = None
        self._pw = None

    def _loop(self):
        while True:
            item = self._cmd_q.get()
            if item is None:
                self._shutdown_sync()
                self._cmd_q.task_done()
                break
            action, kwargs, done_ev, box = item
            try:
                box["res"] = self._handle(action, kwargs)
            except Exception as exc:
                box["res"] = f"TARAYICI HATASI ({action}): {exc}"
            finally:
                done_ev.set()
                self._cmd_q.task_done()

    def call(self, action, **kwargs):
        self._ensure_worker()
        done_ev = threading.Event()
        box = {"res": ""}
        self._cmd_q.put((action, kwargs, done_ev, box))
        if not done_ev.wait(timeout=35.0):
            return "TARAYICI ZAMAN AŞIMI: İşlem 35 saniyede tamamlanamadı."
        return box["res"]

    def close(self):
        if self._thread is not None and self._thread.is_alive():
            try:
                self._cmd_q.put(None)
                self._thread.join(timeout=4.0)
            except Exception:
                _swallowed()


_ACTOR = _BrowserActor()


def browser_open(url: str) -> str:
    return _ACTOR.call("open", url=url)


def browser_state() -> str:
    return _ACTOR.call("state")


def browser_click(element_id=None, text: str = "") -> str:
    return _ACTOR.call("click", element_id=element_id, text=text)


def browser_type(text: str, element_id=None, clear: bool = True, press_enter: bool = False) -> str:
    return _ACTOR.call("type", text=text, element_id=element_id, clear=clear, press_enter=press_enter)


def browser_scroll(direction: str = "down", amount: int = 1100) -> str:
    return _ACTOR.call("scroll", direction=direction, amount=amount)


def browser_back() -> str:
    return _ACTOR.call("back")


def browser_close() -> str:
    return _ACTOR.call("close")