"""Run synthetic workspace fixture tasks in the real headless browser."""
import argparse, html, json, os, re, shutil, sys, tempfile, threading, time, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
MODEL, ENDPOINT = "deepseek-ai/deepseek-v4.1-flash-1214", "https://api-cdn.deploy.com/api/v1/chat/completions"
MAX_OUT, MAX_CALLS, COST_CAP = 256, 6, 0.05
IN_RATE, OUT_RATE = 0.10 / 1_000_000, 0.35 / 1_000_000
CONTRACT = "\n\nYalnızca istenen çıktıyı ver; ek açıklama veya tırnak ekleme."
FORMATS = {
    "cheapest-vendor": "Biçim: yalnızca <kırtasiye adı> — <toplam tutar> TL.",
    "aggregate-expenses": "Biçim: yalnızca <toplam tutar> TL.",
    "fabric-length": "Biçim: yalnızca <toplam uzunluk> cm.",
    "earliest-deadline": "Biçim: yalnızca <iş adı> — <tarih>.",
    "invoice-difference": "Biçim: yalnızca <tutar farkı> TL.",
    "common-slot": "Biçim: yalnızca <başlangıç saati>-<bitiş saati>; saatler SS:DD, boşluksuz.",
    "backup-restore": "Biçim: yalnızca <yedek adı>.",
    "mismatched-field": "Biçim: yalnızca <alan adı> — <formdaki değer>.",
    "meeting-room": "Biçim: yalnızca <salon adı>.",
    "stock-count": "Biçim: yalnızca <adet> adet.",
    "travel-time": "Biçim: yalnızca <süre> dakika.",
    "late-fee": "Biçim: yalnızca <ceza tutarı> TL.",
    "markdown-table": "Biçim: yalnızca Markdown tablo; başlık | Ürün | Adet |, ayırıcı |---|---|, her satır | <ürün> | <adet> |.",
    "exact-csv": "Biçim: yalnızca başlık dahil CSV; urun,adet,birim_fiyat, her kayıt <ürün>,<adet>,<birim_fiyat>; boşluk yok.",
    "long-chain-word-problem": "Biçim: yalnızca <adet> defter.",
}
HITS, LOCK = set(), threading.Lock()


class CostCap(Exception): pass


class _StripAuthRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_StripAuthRedirect())


def make_handler(cases):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def send(self, body, code=200):
            data = body.encode("utf-8"); self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

        def do_GET(self):
            p = urllib.parse.urlsplit(self.path).path.strip("/").split("/")
            try:
                if p[0] == "case" and len(p) == 2:
                    i = int(p[1]); links = "".join(f'<a href="/source/{i}/{j}">source {j}</a><br>' for j in range(len(cases[i][2])))
                    return self.send(f"<html><body><h1>{html.escape(cases[i][0])}</h1>{links}</body></html>")
                if p[0] == "source" and len(p) == 3:
                    i, j = int(p[1]), int(p[2]); text = cases[i][2][j]
                    with LOCK: HITS.add((i, j))
                    return self.send(f"<html><body><pre>{html.escape(text)}</pre></body></html>")
            except (ValueError, IndexError, TypeError):
                return self.send("not found", 404)
            self.send("not found", 404)
    return Handler


def load_key():
    key = os.environ.get("DEPLOY_API_KEY")
    if key: return key
    try:
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, "Environment") as k: value = winreg.QueryValueEx(k, "DEPLOY_API_KEY")[0]
            except OSError: value = ""
            if value: return str(value)
    except ImportError: return ""
    return ""


def build_tools():
    from core.brain_tools import BUILTIN_TOOL_DEFINITIONS
    tools, wanted = [], ("browser_open", "browser_click", "browser_state")
    for raw in BUILTIN_TOOL_DEFINITIONS:
        f = json.loads(json.dumps(raw["function"])); name = f["name"]
        if name not in wanted: continue
        if name == "browser_open": f["description"] = "Aktif vaka sayfasında izinli tam loopback URL'sini açar."
        elif name == "browser_click":
            f["description"] = "browser_state çıktısındaki numaralı öğeye (element_id) tıklar."
            f["parameters"] = {"type": "object", "required": ["element_id"], "properties": {
                "element_id": {"type": "integer", "description": "browser_state [numara]."}}}
        tools.append({"type": "function", "function": f})
    assert {t["function"]["name"] for t in tools} == set(wanted)
    return tools


def blank_row():
    return {"calls": 0, "input": 0, "output": 0, "cached": 0, "api_seconds": 0.0, "seconds": 0.0,
            "errors": 0, "response_ok": False, "sources_ok": False}


def call_model(key, messages, tools, row, spend, cap):
    data = json.dumps({"model": MODEL, "messages": messages, "tools": tools, "tool_choice": "auto",
                       "max_tokens": MAX_OUT}, ensure_ascii=False).encode("utf-8")
    est = len(data) * IN_RATE + MAX_OUT * OUT_RATE
    if spend["usd"] + est > cap + 1e-12: raise CostCap()
    spend["usd"] += est; row["calls"] += 1
    req = urllib.request.Request(ENDPOINT, data=data, method="POST",
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    t0 = time.monotonic()
    with _OPENER.open(req, timeout=60) as resp: out = json.loads(resp.read().decode("utf-8"))
    row["api_seconds"] += time.monotonic() - t0
    u = out.get("usage") or {}; d = u.get("prompt_tokens_details") or {}
    row["input"] += int(u.get("prompt_tokens") or 0); row["output"] += int(u.get("completion_tokens") or 0)
    row["cached"] += int(d.get("cached_tokens") or u.get("prompt_cache_hit_tokens") or 0)
    return out


def run_tool(actor, allowed, base, name, args):
    if name == "browser_open":
        url = args.get("url", ""); parsed = urllib.parse.urlsplit(url) if isinstance(url, str) else None
        if url not in allowed or parsed is None or parsed.scheme != "http" or parsed.netloc != urllib.parse.urlsplit(base).netloc:
            return "error: url not allowed"
        return actor.call("open", url=url)
    if name == "browser_click":
        eid = args.get("element_id")
        if not isinstance(eid, int) or isinstance(eid, bool): return "error: element_id must be a numeric ID from browser_state"
        return actor.call("click", element_id=eid)
    if name == "browser_state":
        kw = {}
        if isinstance(args.get("wait_text"), str): kw["wait_text"] = args["wait_text"]
        wu = args.get("wait_url")
        if isinstance(wu, str) and wu:
            if wu not in allowed and (not wu.startswith("/") or base + wu not in allowed): return "error: wait_url not allowed"
            kw["wait_url"] = wu
        if isinstance(args.get("timeout_ms"), int) and not isinstance(args.get("timeout_ms"), bool):
            kw["timeout_ms"] = max(100, min(15000, args["timeout_ms"]))
        return actor.call("state", **kw)
    return "error: unknown tool"


def quiet(fn, *a, **k):
    try: return fn(*a, **k)
    except Exception: return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true"); ap.add_argument("--run", action="store_true")
    ap.add_argument("--explicit-format", action="store_true")
    ap.add_argument("--cost-cap", type=float, default=COST_CAP)
    args = ap.parse_args()
    if args.smoke == args.run: ap.error("use --smoke or --run")
    if args.run and os.environ.get("LUCY_DEV_PAID") != "1": ap.error("--run requires LUCY_DEV_PAID=1")
    key = "" if args.smoke else load_key()
    if args.run and not key: ap.error("DEPLOY_API_KEY missing")
    tmp = tempfile.mkdtemp(prefix="lucy_workspace_eval_"); os.environ["JARVIS_DATA_ROOT"] = tmp
    profile = os.path.join(tmp, "profile"); os.makedirs(profile, exist_ok=True)
    from tools.browser import _BrowserActor
    from tools.workspace_eval_cases import CASES
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(CASES))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    origin = urllib.parse.urlsplit(base)

    class EvalActor(_BrowserActor):
        def _launch_managed_context(self):
            self._page = None; self._reset_engine()
            ctx = self._pw.chromium.launch_persistent_context(
                user_data_dir=profile, headless=True, chromium_sandbox=True)

            def route_only_fixture(route):
                url = urllib.parse.urlsplit(route.request.url)
                if url.scheme == origin.scheme and url.netloc == origin.netloc:
                    route.continue_()
                else:
                    route.abort()

            ctx.route("**/*", route_only_fixture)
            self._context = ctx
            self._engine = "Chromium"; self._engine_mode = "headless"; self._engine_fallback = ""
            self._opera_managed = False

    totals, spend = {**blank_row(), "rows": 0}, {"usd": 0.0}

    def close_actor(actor): quiet(actor.call, "close", _timeout=10); quiet(actor.close)

    try:
        if args.smoke:
            slug, _, texts, _ = CASES[0]; actor = EvalActor(headed=False)
            try:
                state = actor.call("open", url=f"{base}/case/0")
                m = re.search(r"\[(\d+)\] <a>[^\n]*?/source/0/0(?:\s|$)", state)
                assert m, "source link missing from fixture page"
                assert (0, 0) not in HITS, "source hit before click"
                state = actor.call("click", element_id=int(m.group(1)))
                assert (0, 0) in HITS and texts[0] in state, "source read not confirmed"
                print(json.dumps({"smoke": "ok", "case": slug, "confirmed": sorted([list(h) for h in HITS])}))
            finally:
                close_actor(actor)
            return
        tools, stop = build_tools(), False
        for idx, (slug, goal, texts, expected) in enumerate(CASES):
            if stop: break
            row, started = blank_row(), time.monotonic()
            allowed = {f"{base}/case/{idx}"} | {f"{base}/source/{idx}/{j}" for j in range(len(texts))}
            actor = EvalActor(headed=False)
            try:
                actor.call("open", url=f"{base}/case/{idx}")
                prompt = goal + ("\n\n" + FORMATS[slug] if args.explicit_format else "") + CONTRACT
                messages = [{"role": "user", "content": prompt}]
                for _ in range(MAX_CALLS):
                    msg = call_model(key, messages, tools, row, spend, args.cost_cap)["choices"][0]["message"]
                    tcs = msg.get("tool_calls") or []
                    assistant = {"role": "assistant", "content": msg.get("content") or ""}
                    if tcs: assistant["tool_calls"] = tcs
                    messages.append(assistant)
                    if not tcs:
                        row["response_ok"] = str(msg.get("content") or "") == str(expected)
                        row["sources_ok"] = all((idx, j) in HITS for j in range(len(texts)))
                        break
                    for tc in tcs:
                        fn = tc.get("function") or {}
                        try: targs = json.loads(fn.get("arguments") or "{}")
                        except (TypeError, ValueError): targs = {}
                        if not isinstance(targs, dict): targs = {}
                        res = run_tool(actor, allowed, base, str(fn.get("name") or ""), targs)
                        messages.append({"role": "tool", "tool_call_id": tc.get("id") or "", "content": res})
                else:
                    row["error"] = "call_cap"
            except CostCap:
                row["error"] = "cost_cap"; stop = True
            except Exception as exc:
                row["errors"] += 1; row["error"] = type(exc).__name__
            finally:
                close_actor(actor)
            row["seconds"] = round(time.monotonic() - started, 3)
            for k in totals:
                if k == "rows": totals[k] += 1
                elif k in ("response_ok", "sources_ok"): totals[k] += int(bool(row[k]))
                else: totals[k] += row[k]
            safe = {k: row[k] for k in ("response_ok", "sources_ok", "calls", "input", "output", "cached",
                                         "api_seconds", "seconds", "errors", "error") if k in row}
            print(json.dumps({"case": slug, **safe}, ensure_ascii=False), flush=True)
        print(json.dumps({"totals": totals, "cost_bound": round(spend["usd"], 6)}, ensure_ascii=False), flush=True)
    finally:
        server.shutdown(); shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
