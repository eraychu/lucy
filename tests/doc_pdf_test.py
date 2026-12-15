"""PDF hands (2026-12-05): `read_document` on .pdf (Windows.Data.Pdf render + local Windows OCR) and `write_document` to
.pdf (HTML -> headless Edge), `tools/doc_pdf.py`.

REAL pieces, all local and free: the PDFs are made through the real Edge path inside a temp folder and read back with the
real renderer + OCR. OCR is not exact, so text is compared LOOSELY: ASCII-folded words, at least `MIN_RECALL` (80 %) of
the words that were written must be found, and at least `MIN_TR_CHARS` (5 of 7) of the Turkish letters ç ğ ı İ ö ş ü
must survive. Covers: Turkish text round trip, multi-page paging (`start` / `limit`, "DEVAMI VAR"), the page image file
(`as_image`), a non-PDF renamed to .pdf, a damaged PDF, a missing file, a page past the end, external-data marking by the
dispatcher, no silent overwrite (and `replace` going through a fake Recycle Bin), Edge missing -> plain failure.

If Windows' PDF/OCR pieces or Edge are missing the test SKIPS with a clear line (exit 0). No network, no model, no API.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tempfile
import time
import uuid
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)
_LOGS = tempfile.mkdtemp(prefix="jarvis_test_logs_")
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or _LOGS
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(Path(_LOGS) / "tool_effects.json")
os.environ["JARVIS_MOVED_PATHS_FILE"] = str(Path(_LOGS) / "moved_paths.json")
BASE = Path(tempfile.mkdtemp(prefix="docpdf_"))
os.environ["JARVIS_PDF_PAGES_DIR"] = str(BASE / "pdf_pages")

from core.redline import icerik  # noqa: E402
from tools import doc_hands as D  # noqa: E402
from tools import doc_pdf as P  # noqa: E402

MIN_RECALL = 0.80
MIN_TR_CHARS = 5
RESULTS: list[str] = []
FAILS: list[str] = []
_TR = str.maketrans("çğıöşüÇĞİÖŞÜâîû", "cgiosucgiosuaiu")


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}"[:400] if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def fresh(name: str) -> Path:
    d = BASE / (name + "_" + uuid.uuid4().hex[:6])
    d.mkdir(parents=True)
    return d


def veri_of(r) -> str:
    return icerik.veri_metni(r)


def guide_of(r) -> str:
    return "".join(t for v, t in r.parcalar if not v) if isinstance(r, icerik.Parcali) else ""


def words(s: str) -> list[str]:
    import re

    return [w for w in re.findall(r"[0-9a-z]+", s.translate(_TR).lower()) if len(w) >= 3]


def recall(written: str, read: str) -> float:
    want = words(written)
    have = set(words(read))
    return sum(1 for w in want if w in have) / max(1, len(want))


class FakeBin:
    def __init__(self):
        self.dir = fresh("fakebin")
        self.calls: list[str] = []

    def __call__(self, path: str) -> str:
        self.calls.append(path)
        p = Path(path)
        shutil.move(str(p), str(self.dir / (uuid.uuid4().hex[:4] + "_" + p.name)))
        return f"SİLİNDİ (doğrulandı): Geri Dönüşüm Kutusu'nda, geri alınabilir — {path}"


def bin_patch(fb: FakeBin):
    st = ExitStack()
    st.enter_context(patch("tools.local.delete_file", fb))
    st.enter_context(patch("core.redline.paths.recycle_supported", lambda *a, **k: True))
    return st


TR_TEXT = ("Bu belge İstanbul'daki öğrencilerin şükrü ağabeyin güzel çiçeklerini göğüsleyerek ölçtüğü sonuçları içerir. "
           "ÇĞİÖŞÜ çğıöşü Iğdır Şişli.")
SHORT_BLOCKS = [
    {"type": "heading", "text": "Çalışma Raporu: Işık ve Gölge", "level": 0},
    {"type": "paragraph", "text": TR_TEXT},
    {"type": "bullets", "items": ["Birinci madde: ığdır", "İkinci madde: Şişli"]},
    {"type": "table", "rows": [["Ad", "Değer"], ["Öğe", "12"], ["Çay", "7,5"]], "header": True},
]
_CACHE: dict = {}


def short_pdf() -> Path:
    if "short" not in _CACHE:
        p = fresh("short") / "rapor.pdf"
        out = D.write_document({"path": str(p), "blocks": SHORT_BLOCKS})
        _CACHE["short"] = (p, out)
    return _CACHE["short"][0]


def long_pdf() -> Path:
    """A document of several pages: each page-sized chunk starts with a numbered heading."""
    if "long" not in _CACHE:
        blocks = []
        for i in range(1, 5):
            blocks.append({"type": "heading", "text": f"Bölüm {i} başlığı", "level": 1})
            for j in range(1, 19):
                blocks.append({"type": "paragraph", "text": f"Bölüm {i} satır {j}: yeşil çay ve şeker üzerine kısa bir not."})
        p = fresh("long") / "uzun.pdf"
        _CACHE["long_out"] = D.write_document({"path": str(p), "blocks": blocks})
        _CACHE["long"] = p
    return _CACHE["long"]


# ---------------------------------------------------------------- write
def test_write_pdf_is_verified() -> None:
    p = short_pdf()
    out = _CACHE["short"][1]
    head = p.read_bytes()[:5] if p.exists() else b""
    check("write pdf: verified, says the page count", out.startswith("YAZILDI (doğrulandı)") and "1 sayfa" in out, out)
    check("write pdf: the file is a PDF (magic bytes)", head == b"%PDF-", repr(head))
    check("write pdf: no temp file left beside it", not [x for x in p.parent.iterdir() if x.name.startswith(".~lucy_")])
    check("write pdf: says the content was not compared word by word (honest)", "karşılaştırılmadı" in out, out)


def test_html_is_self_contained() -> None:
    html = P.build_html(D._norm_blocks(SHORT_BLOCKS + [{"type": "paragraph", "text": "<script>x()</script> & <b>"}])[0])
    check("html: no remote resource, no script", "http://" not in html and "https://" not in html and "<script" not in html.replace("&lt;script", ""))
    check("html: CSP forbids network and scripts", "default-src 'none'" in html)
    check("html: text is escaped", "&lt;script&gt;x()&lt;/script&gt; &amp; &lt;b&gt;" in html)
    check("html: Turkish characters kept as text", "Işık ve Gölge" in html and 'charset="utf-8"' in html)


def test_write_refusals() -> None:
    d = fresh("wref")
    check("write pdf: empty blocks is a plain error", D.write_document({"path": str(d / "a.pdf")}).startswith("HATA"))
    p = short_pdf()
    before = hashlib.sha1(p.read_bytes()).hexdigest()
    out = D.write_document({"path": str(p), "blocks": [{"type": "paragraph", "text": "BAŞKA"}]})
    check("existing PDF is not overwritten silently", out.startswith("YAZILMADI") and "replace=true" in out, out)
    check("…and the old file is untouched", hashlib.sha1(p.read_bytes()).hexdigest() == before)
    q = d / "r.pdf"
    D.write_document({"path": str(q), "blocks": [{"type": "paragraph", "text": "ESKİ SÜRÜM"}]})
    fb = FakeBin()
    with bin_patch(fb):
        out = D.write_document({"path": str(q), "replace": True, "blocks": [{"type": "paragraph", "text": "YENİ SÜRÜM"}]})
    check("replace: old PDF went to the (fake) Recycle Bin, new one landed",
          out.startswith("YAZILDI (doğrulandı)") and len(fb.calls) == 1 and q.is_file(), out)
    check("replace: the new file differs from the old one", "yeni" in " ".join(
        words(veri_of(D.read_document({"path": str(q)})))), "")


def test_write_edge_missing_and_timeout() -> None:
    d = fresh("wedge")
    with patch.object(P, "edge_path", lambda: None):
        out = D.write_document({"path": str(d / "a.pdf"), "blocks": [{"type": "paragraph", "text": "x"}]})
    check("Edge missing: plain failure that names Edge, nothing written", out.startswith("YAZILMADI") and "Edge" in out
          and not (d / "a.pdf").exists() and not list(d.iterdir()), out)
    with patch.object(P, "_EDGE_SECONDS", 0.2):
        t = time.time()
        out = D.write_document({"path": str(d / "b.pdf"), "blocks": [{"type": "paragraph", "text": "x"}]})
    # a 0.2 s budget either times out (plain failure, process killed) or - on a very fast PC - finishes; never a half file
    check("tiny time budget: ends as a plain fact within seconds, no half file",
          (out.startswith("YAZILMADI") and not (d / "b.pdf").exists() and "Edge" in out) or out.startswith("YAZILDI"),
          out)
    check("tiny time budget: returned promptly", time.time() - t < 30)
    check("no leftover temp file after a timeout", not [x for x in d.iterdir() if x.name.startswith(".~lucy_")])


# ---------------------------------------------------------------- read
def test_read_turkish_roundtrip() -> None:
    p = short_pdf()
    t = time.time()
    r = D.read_document({"path": str(p)})
    dt = time.time() - t
    text = veri_of(r)
    written = " ".join(["Çalışma Raporu: Işık ve Gölge", TR_TEXT, "Birinci madde ığdır İkinci madde Şişli Ad Değer Öğe 12 Çay"])
    rc = recall(written, text)
    check(f"read pdf: loose word recall >= {MIN_RECALL:.0%} (got {rc:.0%})", rc >= MIN_RECALL, text[:500])
    got = sum(1 for ch in "çğıöşüİ" if ch in text)
    check(f"read pdf: >= {MIN_TR_CHARS}/7 Turkish letters survive OCR (got {got})", got >= MIN_TR_CHARS, text[:500])
    check("read pdf: says plainly the text came from OCR", "OCR ile okundu" in text and "yanlış okuyabilir" in text, text[:300])
    check("read pdf: page header and total", "--- sayfa 1/1 ---" in text and "1 sayfa" in text, text[:300])
    check("read pdf: single page -> no 'DEVAMI VAR'", "DEVAMI VAR" not in str(r))
    check("read pdf: guide outside, content inside the boundary",
          isinstance(r, icerik.Parcali) and guide_of(r).startswith("BELGE OKUNDU") and str(p) not in guide_of(r))
    print(f"      (info) one page render+OCR through read_document: {dt:.2f} s")


def test_read_paging() -> None:
    p = long_pdf()
    out = _CACHE["long_out"]
    import re

    m = re.search(r"(\d+) sayfa", out)
    n = int(m.group(1)) if m else 0
    check("long pdf made with several pages", out.startswith("YAZILDI") and n >= 3, out)
    r1 = D.read_document({"path": str(p), "limit": 2})
    s1 = str(r1)
    check("paging: first call reads pages 1-2 and offers start=3", "--- sayfa 1/" in s1 and "--- sayfa 2/" in s1
          and "--- sayfa 3/" not in s1 and "DEVAMI VAR" in s1 and "start=3" in s1, s1[-300:])
    check("paging: page 1 holds section 1", "bolum 1" in " ".join(words(veri_of(r1))[:40]).replace("  ", " ") or "Bölüm 1" in s1, s1[:300])
    r2 = D.read_document({"path": str(p), "start": 3, "limit": 8})
    s2 = str(r2)
    check("paging: start=3 begins at page 3 and runs to the end without 'DEVAMI VAR'",
          "--- sayfa 3/" in s2 and f"--- sayfa {n}/" in s2 and "DEVAMI VAR" not in s2, s2[-300:])
    r3 = D.read_document({"path": str(p), "start": n + 5})
    check("page past the end: plain fact with the page count", "PDF SAYFASI YOK" in str(r3) and str(n) in str(r3), str(r3))
    r4 = D.read_document({"path": str(p), "limit": 999})
    c4 = str(r4).count("--- sayfa ")
    check(f"per-call page cap holds (read {c4} pages, cap {P._PAGES_MAX})", c4 <= P._PAGES_MAX)
    with patch.object(P, "_READ_SECONDS", 0.0):
        r5 = D.read_document({"path": str(p), "limit": 4})
    s5 = str(r5)
    check("time cap: stops after at least one page and says where to continue",
          s5.count("--- sayfa ") >= 1 and ("DEVAMI VAR" in s5 or s5.count("--- sayfa ") == min(4, n)), s5[-200:])


def test_page_image() -> None:
    p = long_pdf()
    r = D.read_document({"path": str(p), "as_image": True, "start": 2})
    s = str(r)
    from PIL import Image

    files = list((BASE / "pdf_pages").glob("*.png")) if (BASE / "pdf_pages").is_dir() else []
    check("as_image: a PNG exists in the working folder, not beside Eray's file", len(files) == 1 and files[0].parent != p.parent, s)
    if files:
        with Image.open(files[0]) as im:
            check("as_image: the PNG opens, has the asked width, is not blank", im.size[0] == 1400 and im.size[1] > 1400
                  and im.convert("L").getextrema()[0] < 100, str(im.size))
        check("as_image: result names the file and the page", str(files[0]) in s and "sayfa 2/" in s and "show_beside" in s, s)
    again = D.read_document({"path": str(p), "as_image": True, "start": 2, "width": 800})
    check("as_image: another width makes another file", len(list((BASE / "pdf_pages").glob("*.png"))) == 2, str(again))
    r2 = D.read_document({"path": str(p), "as_image": True, "start": 99})
    check("as_image: a page past the end is a plain fact", "PDF SAYFASI YOK" in str(r2), str(r2))


def test_read_failures() -> None:
    d = fresh("fail")
    (d / "not.pdf").write_text("bu bir metin dosyası, PDF değil", encoding="utf-8")
    r = D.read_document({"path": str(d / "not.pdf")})
    check("a text file renamed .pdf fails plainly", "PDF OKUNAMADI" in str(r) and "bir PDF değil" in str(r), str(r))
    (d / "bad.pdf").write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Broken >>\nendobj\n")
    r = D.read_document({"path": str(d / "bad.pdf")})
    check("a damaged PDF fails plainly (no guess)", "PDF OKUNAMADI" in str(r) and "bozuk" in str(r), str(r))
    (d / "enc.pdf").write_bytes(b"%PDF-1.6\n1 0 obj\n<< /Filter /Standard >>\nendobj\ntrailer\n<< /Encrypt 1 0 R >>\n%%EOF\n")
    r = D.read_document({"path": str(d / "enc.pdf")})
    check("an encrypted-looking PDF that cannot be opened says why", "PDF OKUNAMADI" in str(r) and "parola" in str(r), str(r))
    (d / "empty.pdf").write_bytes(b"")
    check("an empty file fails plainly", "PDF OKUNAMADI" in str(D.read_document({"path": str(d / "empty.pdf")})))
    check("a missing file fails plainly", "bulunamadı" in str(D.read_document({"path": str(d / "yok.pdf")})))
    with patch.object(P, "available", lambda: False):
        check("no Windows PDF pieces: plain failure",
              "PDF OKUNAMADI" in str(D.read_document({"path": str(short_pdf())})))


def test_content_is_quarantined() -> None:
    from core import brain_exec

    p = short_pdf()
    res = D.read_document({"path": str(p)})
    out = brain_exec._icerik_sonucu("read_document", {"path": str(p)}, res)
    check("dispatcher wraps the PDF text as external data", "<dis_veri" in out and "</dis_veri>" in out, out[:300])
    check("the tool's own guide stays outside the boundary", out.startswith("BELGE OKUNDU: "), out[:80])
    check("the OCR note about unreliability is inside the data part too", "OCR ile okundu" in veri_of(res))


def test_registry_declarations() -> None:
    from core.arac import kayit

    a = kayit.get("read_document")
    props = a.sema["properties"]
    check("read_document declares as_image and still reads", "as_image" in props and a.etki == "okuma")
    check("read_document description names PDF", "PDF" in a.tarif)
    w = kayit.get("write_document")
    check("write_document names .pdf and stays a local write", ".pdf" in w.sema["properties"]["path"]["description"]
          and w.etki == "yerel_yazma" and w.olgular.ustune is False)


def main() -> int:
    if not P.available():
        print("[SKIP] Windows.Data.Pdf / Windows OCR (winsdk) not available here: PDF hands test skipped")
        return 0
    if P.edge_path() is None:
        print("[SKIP] Microsoft Edge not found: PDF hands test skipped")
        return 0
    for t in [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]:
        try:
            t()
        except Exception as exc:  # noqa: BLE001 — a crashing test is a failure, not a pass
            import traceback

            check(f"{t.__name__} ran without crashing", False, traceback.format_exc()[-700:] + str(exc))
    shutil.rmtree(BASE, ignore_errors=True)
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
