"""PDF hands: read PDFs (render + local OCR) and make PDFs (HTML -> headless Edge) with nothing installed.

Why: Eray will say "şu PDF'i oku / özetle" and "bunu PDF yap". Windows already has what is needed:
- Reading: `Windows.Data.Pdf` (the system PDF renderer) draws a page to a PNG, the Windows OCR engine used for the screen
  (`tools/screen_text._ocr_async`) reads it. OCR ONLY, on purpose: a hand-rolled text-layer extractor is right for simple
  files and silently wrong for the rest (ToUnicode CMaps, subset fonts, columns, ligatures); a correct slower path beats
  a wrong fast one. Every result says plainly that the text came from OCR (it can misread), so Lucy can pass that on.
  A page can also be rendered to a PNG in her own working folder (`as_image`) so she can look at figures / tables /
  scans herself.
- Writing: the blocks `write_document` already takes become a self-contained HTML page with print CSS (A4, Turkish
  characters, no remote resource, scripts and network blocked by CSP) and the installed Microsoft Edge prints it with
  `--headless=new --print-to-pdf`. Success is reported only after the file exists, is a PDF and Windows.Data.Pdf opens it
  with at least one page.

Design (same as `doc_hands`): everything the PDF says is third-party CONTENT (`veri`), the tool's own facts are `rehber`
literals; output is bounded (pages per call, time per call) and always says how to continue; a failure is a plain
"could not, because ..." and never a guess. No model call: OCR is local and free.
"""
from __future__ import annotations

import asyncio
import hashlib
import html
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from tools import doc_hands as D

# Engineering bounds (never behaviour).
_RENDER_WIDTH = 1800          # px: wide enough for the OCR engine to read body text on an A4 page
_MAX_SIDE = 9000              # px: below the OCR engine's own limit (10000) for very tall pages
_PAGES_DEFAULT = 3            # pages read per call when `limit` is not given
_PAGES_MAX = 8                # hard cap of pages per call
_READ_SECONDS = 90.0          # a read call stops starting new pages after this long and says where to continue
_PAGE_STUCK_SECONDS = 60.0    # one page that never finishes ends the call
_MAX_PDF_BYTES = 300 * 1024 ** 2
_EDGE_SECONDS = 90.0
_MAX_HTML_BYTES = 20 * 1024 ** 2
_IMAGE_MIN_W, _IMAGE_MAX_W = 600, 3000


# ---------------------------------------------------------------- Windows.Data.Pdf helpers
def available() -> bool:
    """True when the WinRT pieces (PDF renderer, OCR, storage) can be imported on this machine."""
    if sys.platform != "win32":
        return False
    try:
        import winsdk.windows.data.pdf  # noqa: F401
        import winsdk.windows.media.ocr  # noqa: F401
        import winsdk.windows.storage  # noqa: F401
    except ImportError:
        return False
    return True


def _run_thread(fn, timeout: float):
    """Run `fn()` in a fresh thread (WinRT wants its own apartment, like `screen_text.ocr_region`) -> (ok, value|exc).
    A thread that outlives `timeout` is abandoned (daemon) and reported as a timeout."""
    box: list = []

    def work():
        try:
            box.append((True, fn()))
        except BaseException as exc:  # noqa: BLE001 — carried to the caller as a plain fact
            box.append((False, exc))

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(timeout)
    return box[0] if box else (False, TimeoutError("zaman aşımı"))


async def _open_async(path: Path):
    from winsdk.windows.data.pdf import PdfDocument
    from winsdk.windows.storage import StorageFile

    f = await StorageFile.get_file_from_path_async(str(path))
    return await PdfDocument.load_from_file_async(f)


async def _page_png_async(doc, index: int, width: int) -> bytes:
    """PNG bytes of page `index` (0-based) drawn `width` px wide (reduced when the page is very tall)."""
    from winsdk.windows.data.pdf import PdfPageRenderOptions
    from winsdk.windows.storage.streams import DataReader, InMemoryRandomAccessStream

    page = doc.get_page(index)
    try:
        sz = page.size
        w = int(max(200, min(width, _MAX_SIDE)))
        if sz.width > 0 and sz.height > 0 and w * sz.height / sz.width > _MAX_SIDE:
            w = max(200, int(_MAX_SIDE * sz.width / sz.height))
        opts = PdfPageRenderOptions()
        opts.destination_width = w
        stream = InMemoryRandomAccessStream()
        await page.render_to_stream_async(stream, opts)
        size = int(stream.size)
        stream.seek(0)
        reader = DataReader(stream)
        await reader.load_async(size)
        buf = bytearray(size)
        reader.read_bytes(buf)
        return bytes(buf)
    finally:
        try:
            page.close()
        except Exception:  # noqa: BLE001 — closing is best effort
            from core.jarvis_log import swallowed

            swallowed()


def _why_not_open(path: Path, exc: BaseException) -> str:
    """The plain reason a PDF could not be opened (encrypted / damaged / not a PDF)."""
    try:
        with open(path, "rb") as f:
            head = f.read(1024)
            f.seek(max(0, path.stat().st_size - 4096))
            tail = f.read()
    except OSError as err:
        return f"dosya okunamadı: {err}"
    if b"%PDF-" not in head:
        return "bu dosya bir PDF değil (içinde PDF imzası yok; uzantı yanlış olabilir)"
    if b"/Encrypt" in tail or b"/Encrypt" in head:
        return "PDF parola korumalı ya da şifreli; parola olmadan açılamıyor"
    return f"PDF bozuk ya da açılamıyor ({type(exc).__name__}: {str(exc)[:120]})"


def page_count(path: Path) -> tuple[int | None, str]:
    """(pages, "") or (None, plain reason). Used to verify a freshly written PDF and by the reader."""
    if not available():
        return None, "Windows PDF çözücüsü bu bilgisayarda yok"

    def work():
        async def go():
            doc = await _open_async(path)
            return int(doc.page_count), bool(getattr(doc, "is_password_protected", False))

        return asyncio.run(go())

    ok, val = _run_thread(work, 30.0)
    if not ok:
        return None, _why_not_open(path, val)
    n, locked = val
    if locked:
        return None, "PDF parola korumalı; parola olmadan açılamıyor"
    return n, ""


# ---------------------------------------------------------------- reading
def _ocr_pages(path: Path, first: int, last: int, deadline: float) -> dict:
    """Render + OCR pages first..last (1-based, inclusive) in ONE worker thread. -> {"pages": [(n, text, lang)],
    "count": total pages, "stopped": next page not done | None} or {"error": plain reason}. New pages stop being
    started once `deadline` (monotonic) has passed."""
    from tools import screen_text

    def work():
        async def go():
            doc = await _open_async(path)
            if getattr(doc, "is_password_protected", False):
                return {"error": "PDF parola korumalı; parola olmadan açılamıyor"}
            count = int(doc.page_count)
            out, stopped = [], None
            for n in range(first, min(last, count) + 1):
                if out and time.monotonic() > deadline:
                    stopped = n
                    break
                png = await _page_png_async(doc, n - 1, _RENDER_WIDTH)
                res, tag = await screen_text._ocr_async(png, "")
                if res is None:
                    return {"error": "Windows OCR bu kullanıcı için kurulu bir dil paketi bulamadı"}
                lines = [ln.text for ln in res.lines if ln.text and ln.text.strip()]
                out.append((n, "\n".join(lines), tag))
            return {"pages": out, "count": count, "stopped": stopped}

        return asyncio.run(go())

    ok, val = _run_thread(work, max(5.0, deadline - time.monotonic()) + _PAGE_STUCK_SECONDS)
    if not ok:
        if isinstance(val, TimeoutError):
            return {"error": "sayfa işlenirken zaman aşımı (sayfa çok karmaşık olabilir); başka bir sayfadan dene"}
        return {"error": _why_not_open(path, val)}
    return val


def _image_path(p: Path, n: int, width: int) -> Path:
    from core.data_paths import data_dir

    st = p.stat()
    key = hashlib.sha1(f"{os.path.normcase(str(p))}|{st.st_size}|{st.st_mtime_ns}|{width}".encode("utf-8")).hexdigest()[:12]
    stem = "".join(ch if (ch.isalnum() or ch in "-_") else "_" for ch in p.stem)[:40] or "belge"
    return data_dir("JARVIS_PDF_PAGES_DIR", "pdf_pages") / f"{stem}-{key}-s{n}.png"


def _page_image(p: Path, args: dict):
    """`as_image`: one page drawn to a PNG in her own working folder; the result is the path (+ size read back)."""
    n = max(1, D._int(args.get("start"), 1) or 1)
    width = min(max(D._int(args.get("width"), 1400) or 1400, _IMAGE_MIN_W), _IMAGE_MAX_W)

    def work():
        async def go():
            doc = await _open_async(p)
            if getattr(doc, "is_password_protected", False):
                return None, 0
            count = int(doc.page_count)
            if n > count:
                return None, count
            return await _page_png_async(doc, n - 1, width), count

        return asyncio.run(go())

    ok, val = _run_thread(work, 60.0)
    if not ok:
        return D._guided("PDF SAYFASI GÖRSELLEŞTİRİLEMEDİ: ", f"{p} — {_why_not_open(p, val)}")
    png, count = val
    if png is None:
        if count:
            return D._guided("PDF SAYFASI YOK: ", f"{p} — {count} sayfa var, istenen sayfa {n}.")
        return D._guided("PDF SAYFASI GÖRSELLEŞTİRİLEMEDİ: ", f"{p} — PDF parola korumalı; parola olmadan açılamıyor")
    target = _image_path(p, n, width)
    tmp = D._tmp_name(target)
    try:
        tmp.write_bytes(png)
        from PIL import Image

        with Image.open(tmp) as back:
            back.load()
            size = back.size
        os.replace(tmp, target)
    except Exception as exc:  # noqa: BLE001 — a failed write must end as a plain fact
        D._unlink(tmp)
        return D._guided("PDF SAYFASI GÖRSELLEŞTİRİLEMEDİ: ", f"{p} — görsel yazılamadı ({type(exc).__name__}: {str(exc)[:120]})")
    return D.icerik.Parcali((
        (False, "PDF SAYFASI GÖRSEL OLARAK HAZIR (doğrulandı: PNG yeniden açıldı): "),
        (True, f"{p} | sayfa {n}/{count} | {size[0]}x{size[1]} px | görsel dosyası: {target}"),
        (False, "\n[Bu PNG'yi Eray'a show_beside (kind=image, path=görsel dosyası) ile gösterebilirsin; kendi gözünle "
                "bakmak için aynı yüzeyi açıp see_screen kullan. Şekil/tablo/taranmış sayfada OCR yetmezse böyle bak. "
                "Başka sayfa için start=sayfa no.]"),
    ))


def read_pdf(p: Path, args: dict):
    """`read_document` for a .pdf: pages `start`..`start+limit-1` as OCR text, or one page as an image (`as_image`)."""
    if not available():
        return D._guided("PDF OKUNAMADI: Windows'un PDF/OCR bileşenleri (winsdk) bu bilgisayarda yok. Dosya: ", str(p))
    try:
        size = p.stat().st_size
        with open(p, "rb") as f:
            head = f.read(1024)
    except OSError as exc:
        return D._guided("PDF OKUNAMADI: ", f"{p} — dosya okunamadı: {exc}")
    if size > _MAX_PDF_BYTES:
        return D._guided("PDF OKUNAMADI: ", f"{p} — dosya çok büyük ({size} B; sınır {_MAX_PDF_BYTES} B)")
    if size == 0 or b"%PDF-" not in head:
        return D._guided("PDF OKUNAMADI: ", f"{p} — bu dosya bir PDF değil (PDF imzası yok; uzantı yanlış ya da dosya "
                         "bozuk olabilir)")
    if args.get("as_image") is True:
        return _page_image(p, args)
    first = max(1, D._int(args.get("start"), 1) or 1)
    per_call = min(max(D._int(args.get("limit"), _PAGES_DEFAULT) or _PAGES_DEFAULT, 1), _PAGES_MAX)
    res = _ocr_pages(p, first, first + per_call - 1, time.monotonic() + _READ_SECONDS)
    if "error" in res:
        return D._guided("PDF OKUNAMADI: ", f"{p} — {res['error']}")
    count = res["count"]
    if count < 1:
        return D._guided("PDF OKUNAMADI: ", f"{p} — PDF'de hiç sayfa yok.")
    if first > count:
        return D._guided("PDF SAYFASI YOK: ", f"{p} — {count} sayfa var, start={first} sonrasında sayfa yok.")
    pages = res["pages"]
    last_done = pages[-1][0] if pages else first - 1
    lang = pages[0][2] if pages else ""
    lines = []
    for n, text, _tag in pages:
        lines.append(f"--- sayfa {n}/{count} ---")
        lines.append(text if text.strip() else "(bu sayfada OCR hiç metin bulamadı: boş, yalnız görsel ya da OCR'ın "
                                               "okuyamadığı bir sayfa olabilir; as_image=true ile sayfaya bak)")
    meta = (f"{p} | PDF | {count} sayfa | sayfa {first}-{last_done} okundu\n"
            f"[metin: OCR ile okundu (Windows yerel OCR, dil {lang or '?'}); OCR yanlış okuyabilir, özellikle sayılar, "
            "tablolar ve küçük yazılar. Şekiller ve görseller metne girmez.]")
    nxt = last_done + 1 if last_done < count else None
    remaining = count - last_done
    if nxt is not None:
        return D.icerik.Parcali((
            (False, "BELGE OKUNDU: "), (True, meta + "\n" + "\n".join(lines)),
            (False, "\n[DEVAMI VAR: "), (True, f"{remaining} sayfa"),
            (False, " daha; sonraki sayfalar için start="), (True, str(nxt)), (False, "]")))
    return D.icerik.Parcali(((False, "BELGE OKUNDU: "), (True, meta + "\n" + "\n".join(lines))))


# ---------------------------------------------------------------- writing
def edge_path() -> Path | None:
    """The installed Microsoft Edge: registry App Paths first (machine, then user), then the usual folders."""
    if sys.platform != "win32":
        return None
    try:
        import winreg

        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
                try:
                    with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe", 0,
                                        winreg.KEY_READ | view) as k:
                        val, _t = winreg.QueryValueEx(k, "")
                except OSError:
                    continue
                if val and Path(val).is_file():
                    return Path(val)
    except ImportError:
        pass
    for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            cand = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if cand.is_file():
                return cand
    return None


_CSS = """
@page { size: A4; margin: 20mm 18mm; }
html { font-family: "Segoe UI", Arial, sans-serif; font-size: 11pt; line-height: 1.45; color: #111; }
h1, h2, h3, h4 { line-height: 1.2; margin: 1.1em 0 .4em; break-after: avoid; }
h1 { font-size: 20pt; } h2 { font-size: 16pt; } h3 { font-size: 13pt; } h4 { font-size: 11.5pt; }
h1.baslik { font-size: 24pt; margin-top: 0; }
p { margin: .5em 0; orphans: 3; widows: 3; }
ul, ol { margin: .5em 0; padding-left: 1.6em; }
table { border-collapse: collapse; width: 100%; margin: .8em 0; break-inside: auto; }
tr { break-inside: avoid; }
th, td { border: 1px solid #555; padding: 4px 7px; text-align: left; vertical-align: top; overflow-wrap: anywhere; }
th { background: #eee; font-weight: 700; }
"""


def build_html(blocks: list[dict]) -> str:
    """Self-contained HTML (no remote resource; a CSP forbids network and scripts) for the `write_document` blocks."""
    esc = html.escape
    body: list[str] = []
    for b in blocks:
        t = b["type"]
        if t == "heading":
            lvl = b["level"]
            body.append(f'<h1 class="baslik">{esc(b["text"])}</h1>' if lvl <= 0 else f"<h{min(lvl, 4)}>{esc(b['text'])}</h{min(lvl, 4)}>")
        elif t == "paragraph":
            body.append("<p>" + esc(b["text"]).replace("\n", "<br>") + "</p>")
        elif t in ("bullets", "numbered"):
            tag = "ul" if t == "bullets" else "ol"
            body.append(f"<{tag}>" + "".join(f"<li>{esc(x)}</li>" for x in b["items"] if D._flat(x)) + f"</{tag}>")
        else:
            rows = b["rows"]
            out = ["<table>"]
            for ri, r in enumerate(rows):
                cell = "th" if (ri == 0 and b["header"]) else "td"
                out.append("<tr>" + "".join(f"<{cell}>{esc(c).replace(chr(10), '<br>')}</{cell}>" for c in r) + "</tr>")
            out.append("</table>")
            body.append("".join(out))
    return ('<!DOCTYPE html>\n<html lang="tr"><head><meta charset="utf-8">'
            "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
            f"<title>Belge</title><style>{_CSS}</style></head><body>" + "\n".join(body) + "</body></html>")


def _kill_tree(pid: int) -> None:
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        from core.jarvis_log import swallowed

        swallowed()


def build_pdf(out: Path, blocks: list[dict]) -> str:
    """Print `blocks` to `out` with headless Edge. -> "" on success (the file exists), else the plain reason."""
    edge = edge_path()
    if edge is None:
        return "Microsoft Edge bu bilgisayarda bulunamadı (PDF'i Edge'in yazıcısı üretir)"
    page = build_html(blocks)
    if len(page.encode("utf-8")) > _MAX_HTML_BYTES:
        return f"içerik çok büyük (HTML {_MAX_HTML_BYTES} B sınırını aşıyor)"
    work = Path(tempfile.mkdtemp(prefix="lucy_pdf_"))
    try:
        src = work / "belge.html"
        src.write_text(page, encoding="utf-8")
        cmd = [str(edge), "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--no-first-run",
               "--disable-extensions", "--disable-sync", "--no-default-browser-check",
               f"--user-data-dir={work / 'profil'}", f"--print-to-pdf={out}", src.as_uri()]
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            # The launcher process may exit BEFORE the printing process has written the file, so the file (complete and
            # no longer growing) is the evidence, not the exit code.
            end = time.monotonic() + _EDGE_SECONDS
            last = -1
            idle_since = None
            while time.monotonic() < end:
                time.sleep(0.25)
                size = out.stat().st_size if out.is_file() else 0
                if size > 0 and size == last and _has_eof(out):
                    return ""
                last = size
                if size == 0 and proc.poll() is not None and not _profile_procs(work):
                    idle_since = idle_since or time.monotonic()
                    if time.monotonic() - idle_since > 5.0:     # nothing of Edge left and still no file
                        return f"Edge çıktı üretmeden bitti (çıkış kodu {proc.returncode})"
                else:
                    idle_since = None
            return f"Edge {int(_EDGE_SECONDS)} sn içinde PDF'i üretemedi (işlem sonlandırıldı)"
        finally:
            _kill_tree(proc.pid)
            _kill_profile_procs(work)
    finally:
        _rmtree_quiet(work)


def _has_eof(path: Path) -> bool:
    try:
        size = path.stat().st_size
        with open(path, "rb") as f:
            f.seek(max(0, size - 1024))
            return b"%%EOF" in f.read()
    except OSError:
        return False


def _profile_procs(work: Path) -> list:
    """Processes still running with our private profile folder on their command line (Edge's helpers)."""
    try:
        import psutil
    except ImportError:
        return []
    key = str(work).lower()
    found = []
    for pr in psutil.process_iter(["name", "cmdline"]):
        try:
            if (pr.info["name"] or "").lower() == "msedge.exe" and key in " ".join(pr.info["cmdline"] or []).lower():
                found.append(pr)
        except Exception:  # noqa: BLE001 — a process that vanished while listing is not an error
            continue
    return found


def _kill_profile_procs(work: Path) -> None:
    for pr in _profile_procs(work):
        try:
            pr.kill()
        except Exception:  # noqa: BLE001 — already gone
            continue


def _rmtree_quiet(d: Path) -> None:
    import shutil

    for _ in range(5):       # Edge's helper processes can hold the profile folder for a moment after exit
        try:
            shutil.rmtree(d)
            return
        except OSError:
            time.sleep(0.4)
    shutil.rmtree(d, ignore_errors=True)


def verify_pdf(path: Path) -> tuple[bool, str]:
    """(ok, report): the file is a PDF (magic bytes + end marker) and Windows.Data.Pdf opens it with >= 1 page."""
    try:
        size = path.stat().st_size
        with open(path, "rb") as f:
            head = f.read(8)
            f.seek(max(0, size - 1024))
            tail = f.read()
    except OSError as exc:
        return False, f"dosya okunamadı: {exc}"
    if not head.startswith(b"%PDF-"):
        return False, "çıktı bir PDF değil (PDF imzası yok)"
    if b"%%EOF" not in tail:
        return False, "PDF yarım görünüyor (dosya sonu işareti yok)"
    n, why = page_count(path)
    if n is None:
        return False, f"Windows PDF çözücüsü dosyayı açamadı: {why}"
    if n < 1:
        return False, "PDF'de hiç sayfa yok"
    return True, f"PDF Windows'un PDF çözücüsüyle yeniden açıldı: {n} sayfa."
