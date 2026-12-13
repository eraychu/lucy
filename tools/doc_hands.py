"""Document hands: read, write and edit office documents (docx, xlsx/xlsm, csv/tsv, pptx) — Lucy's own tools.

Why: `read_file` / `write_file` are plain-text tools. A Word file read as UTF-8 is zip noise; an Excel file cannot be
written at all. Eray hands Lucy documents ("şu Word dosyasını özetle", "bu Excel'de toplam ne", "bana bir tablo hazırla"),
so she needs senses for them and hands that write real, openable files.

Design centre (ADR-046): reversible, verified, honest.
- Everything a document says is third-party CONTENT. `read_document` returns a `Parcali`: the tool's own facts are
  `rehber(...)` (constant strings, outside the data boundary), everything read from the document (and the path) is
  `veri(...)`. The dispatcher also wraps any `okuma` result as external data (`brain_exec._icerik_sonucu`), so the
  content enters the turn's provenance like `read_file`'s.
- Output is bounded and paged, never silently cut: a page says how many items remain and the exact `start` for the next
  one; a long cell/paragraph is split or marked with how many characters were left out.
- Nothing is silently overwritten. A destination that exists is a plain fact (`file_hands._make_room`): without
  `replace` the item is left alone; with `replace` the old file first goes to the Recycle Bin (restore_file brings it
  back) and only a verified bin entry lets the new one land. A new file is written beside the destination under a
  temporary name, re-opened and compared with what was asked, and only then moved into place.
- A write reports only what was read back from the finished file; "DOĞRULANAMADI" otherwise.

Paths go through `tools.local._resolve_path` and the same protected-path guard the file tools have (read: secrets and
repo internals; write: also system folders), so the red-line gate and the tool read one and the same path
(`core/arac/belge.py` declares the target fields).

PDF (`tools/doc_pdf.py`, nothing installed): read = Windows' own PDF renderer + the local OCR (the result says the text
came from OCR); write = the docx blocks printed by headless Edge, verified by reopening with Windows.Data.Pdf.
Not supported (a plain fact, not a guess): legacy .doc/.xls/.ppt, OpenDocument.
"""
from __future__ import annotations

import csv
import datetime as _dt
import io
import math
import os
import re
import uuid
import zipfile
from pathlib import Path

from core.redline import icerik

# Engineering bounds (never behaviour).
_PAGE_CHARS = 12000          # characters one page of a read may carry (read_file's own cap is 14000)
_ITEM_CHARS = 3000           # a longer paragraph / table row is split into continuation items, nothing is dropped
_CELL_CHARS = 300            # a longer cell is cut, with the number of characters left out written next to it
_MAX_COLS = 40               # columns shown per row when no range narrows it
_DEFAULT_ROWS = 60           # rows per page (the character budget may end a page sooner)
_MAX_ZIP_FILE = 200 * 1024 ** 2
_MAX_ZIP_UNPACKED = 1024 ** 3
# Lower limit for everything that holds a file (or its XML parts) in memory in one piece: python-docx, openpyxl without
# `read_only`, the lxml parse of pptx slides, the shared-strings table of a streamed workbook.
_MAX_FULL_LOAD_UNPACKED = 200 * 1024 ** 2
_MAX_TEXT_FILE = 32 * 1024 ** 2
_MAX_EDIT_FILE = 25 * 1024 ** 2
_MAX_WRITE_CELLS = 500_000
_MAX_BLANK_RUN = 5000        # consecutive empty rows after which a sheet scan stops (a stale "dimension" can claim a million)

_READ_EXT = (".docx", ".xlsx", ".xlsm", ".csv", ".tsv", ".pptx")
_PLAIN_EXT = frozenset({".txt", ".md", ".json", ".log", ".xml", ".html", ".htm", ".py", ".yaml", ".yml", ".ini"})
_LEGACY_EXT = {".doc": "eski Word (.doc)", ".xls": "eski Excel (.xls)", ".ppt": "eski PowerPoint (.ppt)",
               ".odt": "OpenDocument metin (.odt)", ".ods": "OpenDocument tablo (.ods)",
               ".odp": "OpenDocument sunum (.odp)", ".rtf": "RTF"}
_NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_NS_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_NS_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_NS_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"


# ---------------------------------------------------------------- small helpers
def _local():
    from tools import local

    return local


def _fh():
    from tools import file_hands

    return file_hands


def _guided(guide: str, body: str = ""):
    """Result with a CONSTANT guidance line outside the data boundary and the (third-party) body inside it. `guide` is
    always a literal at the call sites (the `rehber` rule of tests/quarantine_test.py)."""
    return icerik.Parcali(((False, guide), (True, body)))


def _int(v, default=None):
    """Tolerant integer argument (12, 12.0, "12"); anything else -> default (never a guess at intent)."""
    if isinstance(v, bool) or v is None or v == "":
        return default
    try:
        return int(float(str(v).strip()))
    except (TypeError, ValueError):
        return default


def _split_long(text: str) -> list[str]:
    """One item per `_ITEM_CHARS`: a very long paragraph becomes continuation items, nothing is dropped."""
    if len(text) <= _ITEM_CHARS:
        return [text]
    return [("⤷ " if i else "") + text[i:i + _ITEM_CHARS] for i in range(0, len(text), _ITEM_CHARS)]


def _flat(s) -> str:
    """Whitespace-collapsed text: the comparison form of read-back checks (a line break may be stored in several ways)."""
    return " ".join(str(s if s is not None else "").split())


def _fmt_val(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        if math.isfinite(v) and v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        return repr(v)
    if isinstance(v, _dt.datetime):
        return v.date().isoformat() if v.time() == _dt.time(0) else v.isoformat(sep=" ")
    if isinstance(v, (_dt.date, _dt.time, _dt.timedelta)):
        return str(v)
    s = str(getattr(v, "text", v))                       # openpyxl ArrayFormula carries its formula in .text
    s = s.replace("\r\n", "\n").replace("\r", "\n").replace("\n", " ↵ ")
    if len(s) > _CELL_CHARS:
        s = s[:_CELL_CHARS] + f"…(+{len(s) - _CELL_CHARS} karakter)"
    return s


def _num(x: float) -> str:
    if math.isfinite(x) and float(x).is_integer() and abs(x) < 1e15:
        return str(int(x))
    return f"{x:.12g}"


def _page(items: list[str], start: int | None, limit: int | None):
    """(shown, next_start|None, remaining, first, total): items are 1-based; the character budget ends a page, but a
    page always carries at least one item."""
    n = len(items)
    first = max(1, start or 1)
    out: list[str] = []
    used = 0
    i = first - 1
    while i < n and (limit is None or len(out) < max(1, limit)):
        it = items[i]
        if out and used + len(it) + 1 > _PAGE_CHARS:
            break
        out.append(it)
        used += len(it) + 1
        i += 1
    nxt = i + 1 if i < n else None
    return out, nxt, max(0, n - i), first, n


def _paged_result(head: str, meta: str, lines: list[str], nxt: int | None, remaining: int, unit: str):
    """`head` is a literal at every call site (rehber rule). The remaining count and the next `start` are numbers the
    tool computed, carried as data like every other value (web.py does the same)."""
    parts = [(False, head), (True, meta + ("\n" + "\n".join(lines) if lines else ""))]
    if nxt is not None:
        parts += [(False, "\n[DEVAMI VAR: "), (True, f"{remaining} {unit}"),
                  (False, " daha; sonraki sayfa için start="), (True, str(nxt)), (False, "]")]
    return icerik.Parcali(tuple(parts))


def _read_path(raw: str, exts=None):
    """(Path, None) or (None, refusal)."""
    local = _local()
    if not str(raw or "").strip():
        return None, "path verilmedi"
    try:
        p = local._resolve_path(str(raw))
    except (OSError, ValueError) as exc:
        return None, f"yol çözülemedi: {exc}"
    if local._is_protected_path(p):
        return None, "korumalı yol (gizli anahtar/veritabanı/depo içi) — okumadım"
    if p.is_dir():
        return None, f"bu bir klasör, belge değil: {p}"
    if not p.is_file():
        return None, f"dosya bulunamadı: {p}"
    return p, None


def _zip_check(p: Path, full_load: bool = False, parts: tuple[str, ...] = (), instead: str = "") -> str | None:
    """None when the package is safe to open; else the plain reason (zip bomb guard, not-a-zip, OLE container).

    `full_load`: the caller loads the WHOLE package into memory, so the unpacked size must stay under
    `_MAX_FULL_LOAD_UNPACKED`. `parts`: only the entries under these name prefixes are held in memory (a streamed
    workbook's shared strings, pptx XML), and only their sum is held to that limit. `instead` names what can be done
    when the limit is exceeded."""
    try:
        size = p.stat().st_size
        if size > _MAX_ZIP_FILE:
            return f"dosya çok büyük ({size} B; sınır {_MAX_ZIP_FILE} B)"
        with open(p, "rb") as f:
            head = f.read(8)
        if head.startswith(b"\xd0\xcf\x11\xe0"):
            return "bu dosya parola korumalı ya da eski ikili Office biçiminde (OLE); açılamıyor"
        with zipfile.ZipFile(p) as z:
            infos = z.infolist()
        total = sum(i.file_size for i in infos)
        if total > _MAX_ZIP_UNPACKED:
            return f"paketin açılmış boyutu çok büyük ({total} B)"
        held = total if full_load else sum(i.file_size for i in infos if i.filename.startswith(parts)) if parts else 0
        if held > _MAX_FULL_LOAD_UNPACKED:
            return (f"belgenin belleğe bütün yüklenecek kısmı {held} B açılmış boyutta; sınır {_MAX_FULL_LOAD_UNPACKED} B "
                    f"(Lucy'yi çökertmemek için yüklenmedi)" + (f". {instead}" if instead else ""))
    except zipfile.BadZipFile:
        return "dosya geçerli bir Office paketi değil (bozuk ya da yanlış uzantı)"
    except OSError as exc:
        return f"dosya okunamadı: {exc}"
    return None


# ---------------------------------------------------------------- read: docx
def _local_tag(el) -> str:
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def _p_text(p) -> str:
    """Paragraph text including runs inside tracked insertions (`w:ins`) and smart tags, which python-docx's own
    `Paragraph.text` leaves out; deleted text (`w:delText`) is not text."""
    from docx.text.hyperlink import Hyperlink
    from docx.text.run import Run

    def walk(el) -> str:
        out = []
        for ch in el.iterchildren():
            t = _local_tag(ch)
            if t == "r":
                out.append(Run(ch, p).text)
            elif t == "hyperlink":
                out.append(Hyperlink(ch, p).text)
            elif t in ("ins", "smartTag"):
                out.append(walk(ch))
        return "".join(out)

    return walk(p._p)


def _body_children(parent):
    """Block-level children in order; a content control (`w:sdt`, common in forms and templates) is looked into."""
    for ch in parent.iterchildren():
        t = _local_tag(ch)
        if t == "sdt":
            content = next((c for c in ch.iterchildren() if _local_tag(c) == "sdtContent"), None)
            if content is not None:
                yield from _body_children(content)
        elif t in ("p", "tbl"):
            yield ch


def _docx_blocks(d) -> list[tuple]:
    """[(kind, level, text)] in body order. kind: h (heading, level), p (paragraph), li (list item), row (table row:
    text = cells joined by ' | '), tbl (table start marker: text = 'RxC'). Empty paragraphs are skipped."""
    from docx.table import Table, _Cell
    from docx.text.paragraph import Paragraph

    out: list[tuple] = []
    for child in _body_children(d.element.body):
        tag = _local_tag(child)
        if tag == "p":
            p = Paragraph(child, d)
            text = _p_text(p).strip()
            if not text:
                continue
            try:
                style = (p.style.name if p.style is not None else "") or ""
            except (KeyError, AttributeError, ValueError):
                style = ""
            sl = style.casefold()
            if sl == "title":
                out.append(("h", 0, text))
            elif sl.startswith("heading"):
                m = re.search(r"(\d+)", sl)
                out.append(("h", int(m.group(1)) if m else 1, text))
            elif sl.startswith("list") or (child.pPr is not None and child.pPr.numPr is not None):
                out.append(("li", 0, text))
            else:
                out.append(("p", 0, text))
        elif tag == "tbl":
            t = Table(child, d)
            rows = []
            for tr in t._tbl.tr_lst:
                cells = [_flat(" ".join(_p_text(pp) for pp in _Cell(tc, t).paragraphs)) for tc in tr.tc_lst]
                rows.append(cells)
            ncols = max((len(r) for r in rows), default=0)
            out.append(("tbl", 0, f"{len(rows)}x{ncols}"))
            for r in rows:
                out.append(("row", 0, " | ".join(r)))
    return out


def _docx_lines(blocks: list[tuple]) -> list[str]:
    lines: list[str] = []
    for kind, level, text in blocks:
        if kind == "h":
            lines += _split_long("#" * max(1, level) + " " + text)
        elif kind == "li":
            lines += _split_long("- " + text)
        elif kind == "tbl":
            lines.append(f"[tablo {text}]")
        elif kind == "row":
            lines += _split_long("| " + text + " |")
        else:
            lines += _split_long(text)
    return lines


def _read_docx(p: Path, args: dict):
    import docx

    d = docx.Document(str(p))
    blocks = _docx_blocks(d)
    n_h = sum(1 for b in blocks if b[0] == "h")
    n_p = sum(1 for b in blocks if b[0] in ("p", "li"))
    n_t = sum(1 for b in blocks if b[0] == "tbl")
    try:
        n_img = len(d.inline_shapes)
    except (AttributeError, KeyError):
        n_img = 0
    lines = _docx_lines(blocks)
    shown, nxt, rem, first, total = _page(lines, _int(args.get("start")), _int(args.get("limit")))
    meta = (f"{p} | Word (.docx) | {n_h} başlık, {n_p} paragraf/madde, {n_t} tablo, {n_img} görsel | "
            f"satır {first}-{first + len(shown) - 1} / {total}\n"
            "[görseller, metin kutuları, dipnotlar ve yorumlar okunmaz]")
    if first > total:
        meta = f"{p} | Word (.docx) | toplam {total} satır; start={first} sonrasında satır yok"
    return _paged_result("BELGE OKUNDU: ", meta, shown, nxt, rem, "satır")


# ---------------------------------------------------------------- read: pptx
def _lxml_parser():
    from lxml import etree

    return etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_comments=True)


def _a_paragraphs(node) -> list[str]:
    out = []
    for ap in node.iter(_NS_A + "p"):
        t = "".join(x.text or "" for x in ap.iter(_NS_A + "t")).strip()
        if t:
            out.append(t)
    return out


def _walk_shapes(node, lines: list[str]) -> None:
    for ch in node:
        tag = ch.tag
        if tag == _NS_P + "sp":
            ph = ch.find(f"{_NS_P}nvSpPr/{_NS_P}nvPr/{_NS_P}ph")
            if ph is not None and ph.get("type") == "sldNum":
                continue
            lines.extend(_a_paragraphs(ch))
        elif tag == _NS_P + "grpSp":
            _walk_shapes(ch, lines)
        elif tag == _NS_P + "graphicFrame":
            for tr in ch.iter(_NS_A + "tr"):
                cells = [_flat(" ".join(_a_paragraphs(tc))) for tc in tr.iter(_NS_A + "tc")]
                if any(cells):
                    lines.append("| " + " | ".join(cells) + " |")


def _pptx_slide_names(z: zipfile.ZipFile, parser) -> list[str]:
    """Slide part names in presentation order (presentation.xml order through its relationships; numeric fallback)."""
    from lxml import etree

    names = set(z.namelist())
    ordered: list[str] = []
    try:
        pres = etree.fromstring(z.read("ppt/presentation.xml"), parser)
        rels = etree.fromstring(z.read("ppt/_rels/presentation.xml.rels"), parser)
        target = {r.get("Id"): r.get("Target") for r in rels.iter(_NS_REL + "Relationship")}
        for sld in pres.iter(_NS_P + "sldId"):
            t = target.get(sld.get(_NS_R + "id"))
            if t:
                nm = t.lstrip("/") if t.startswith("/") else "ppt/" + t.replace("../", "")
                if nm in names:
                    ordered.append(nm)
    except (KeyError, ValueError, SyntaxError, OSError):
        ordered = []
    if ordered:
        return ordered
    nums = sorted((int(m.group(1)), n) for n in names for m in [re.fullmatch(r"ppt/slides/slide(\d+)\.xml", n)] if m)
    return [n for _i, n in nums]


def _pptx_notes(z: zipfile.ZipFile, slide: str, parser) -> list[str]:
    from lxml import etree

    rel = slide.replace("ppt/slides/", "ppt/slides/_rels/") + ".rels"
    try:
        rels = etree.fromstring(z.read(rel), parser)
    except (KeyError, SyntaxError):
        return []
    for r in rels.iter(_NS_REL + "Relationship"):
        if str(r.get("Type", "")).endswith("/notesSlide"):
            nm = "ppt/" + str(r.get("Target", "")).replace("../", "")
            try:
                root = etree.fromstring(z.read(nm), parser)
            except (KeyError, SyntaxError):
                return []
            out: list[str] = []
            for sp in root.iter(_NS_P + "sp"):
                ph = sp.find(f"{_NS_P}nvSpPr/{_NS_P}nvPr/{_NS_P}ph")
                if ph is not None and ph.get("type") == "body":
                    out.extend(_a_paragraphs(sp))
            return out
    return []


def _pptx_lines(p: Path) -> tuple[list[str], int]:
    from lxml import etree

    parser = _lxml_parser()
    lines: list[str] = []
    with zipfile.ZipFile(p) as z:
        slides = _pptx_slide_names(z, parser)
        for i, nm in enumerate(slides, 1):
            lines.append(f"--- Slayt {i} ---")
            body: list[str] = []
            tree = etree.fromstring(z.read(nm), parser).find(f"{_NS_P}cSld/{_NS_P}spTree")
            if tree is not None:
                _walk_shapes(tree, body)
            for t in body:
                lines += _split_long(t)
            if not body:
                lines.append("(bu slaytta okunur metin yok)")
            for t in _pptx_notes(z, nm, parser):
                lines += _split_long("Not: " + t)
    return lines, len(slides)


def _read_pptx(p: Path, args: dict):
    lines, n = _pptx_lines(p)
    shown, nxt, rem, first, total = _page(lines, _int(args.get("start")), _int(args.get("limit")))
    meta = (f"{p} | PowerPoint (.pptx) | {n} slayt | satır {first}-{first + len(shown) - 1} / {total}\n"
            "[görseller, grafikler ve SmartArt okunmaz]")
    if first > total:
        meta = f"{p} | PowerPoint (.pptx) | {n} slayt, toplam {total} satır; start={first} sonrasında satır yok"
    return _paged_result("BELGE OKUNDU: ", meta, shown, nxt, rem, "satır")


# ---------------------------------------------------------------- read: csv / tsv
def _decode_bytes(data: bytes) -> tuple[str, str]:
    """Text and the encoding it was read as: BOM first, strict UTF-8, then Turkish Windows cp1254 (a Turkish Excel's
    "CSV" is cp1254 or utf-8-sig), last latin-1 (never fails; the name says so)."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace"), "utf-8-sig"
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace"), "utf-16"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1254"), "cp1254 (Türkçe Windows)"
    except UnicodeDecodeError:
        return data.decode("latin-1"), "latin-1 (kodlama belirlenemedi)"


def _sniff_delimiter(text: str, ext: str) -> str:
    if ext == ".tsv":
        return "\t"
    lines = [ln for ln in text.splitlines()[:30] if ln.strip()]
    best, best_score = ",", (0, 0)
    for d in (";", "\t", "|", ","):
        counts = [ln.count(d) for ln in lines]
        if not counts or max(counts) == 0:
            continue
        common = max(set(counts), key=counts.count)
        score = (counts.count(common) if common else 0, common)
        if common and score > best_score:
            best, best_score = d, score
    return best


_NUM_RE = re.compile(r"^-?\d+(?:[.,]\d+)?$")


def _csv_number(s: str):
    s = s.strip()
    if _NUM_RE.match(s):
        return float(s.replace(",", "."))
    return None


def _read_csv(p: Path, args: dict):
    ext = p.suffix.lower()
    size = p.stat().st_size
    if size > _MAX_TEXT_FILE:
        return _guided("OKUNAMADI: dosya çok büyük (" + str(_MAX_TEXT_FILE) + " B üstü). Dosya: ", f"{p} ({size} B)")
    text, enc = _decode_bytes(p.read_bytes())
    delim = _sniff_delimiter(text, ext)
    start = max(1, _int(args.get("start"), 1))
    limit = max(1, _int(args.get("limit"), _DEFAULT_ROWS))
    want_stats = args.get("stats") is True
    shown: list[str] = []
    first_row = ""
    used = 0
    total = 0
    blanks = 0
    last_shown = 0
    cut_cols = 0
    ncols_max = 0
    stats: dict[int, list] = {}
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delim)
    for r_no, row in enumerate(reader, 1):
        total = r_no
        if not any(c.strip() for c in row):
            blanks += 1
        ncols_max = max(ncols_max, len(row))
        if r_no == 1:
            first_row = " | ".join(_fmt_val(c) for c in row[:_MAX_COLS])
        if want_stats and r_no > 1:
            for ci, c in enumerate(row[:_MAX_COLS]):
                st = stats.setdefault(ci, [0, [], None, None, 0])
                v = _csv_number(c) if c.strip() else None
                if v is None:
                    st[4] += 1 if c.strip() else 0
                else:
                    st[0] += 1
                    st[1].append(v)
                    st[2] = v if st[2] is None else min(st[2], v)
                    st[3] = v if st[3] is None else max(st[3], v)
        if r_no < start or len(shown) >= limit:
            continue
        if not any(c.strip() for c in row):
            continue
        cut_cols = max(cut_cols, len(row) - _MAX_COLS)
        line = f"R{r_no}: " + " | ".join(_fmt_val(c) for c in row[:_MAX_COLS])
        if shown and used + len(line) + 1 > _PAGE_CHARS:
            limit = len(shown)            # budget reached: this page ends here, the rest is counted below
            continue
        shown.append(line)
        used += len(line) + 1
        last_shown = r_no
    remaining = max(0, total - last_shown) if shown else 0
    head_lines = list(shown)
    if shown and start > 1 and first_row:
        head_lines.insert(0, f"R1 (ilk satır): {first_row}")
    meta = (f"{p} | {'TSV' if ext == '.tsv' else 'CSV'} | kodlama: {enc} | ayraç: {'TAB' if delim == chr(9) else delim} | "
            f"{total} satır, en çok {ncols_max} sütun | boş satır: {blanks}")
    if shown:
        meta += f" | gösterilen R{start}-R{last_shown}"
    if cut_cols > 0:
        meta += f" | her satırda ilk {_MAX_COLS} sütun gösterildi (en çok {cut_cols} sütun daha var)"
    if want_stats:
        meta += "\n" + _stats_text("sütun", stats, lambda ci: f"sütun {ci + 1}")
    if start > total:
        meta += f" | start={start} sonrasında satır yok"
    return _paged_result("BELGE OKUNDU: ", meta, head_lines, last_shown + 1 if remaining else None, remaining, "satır")


def _stats_text(what: str, stats: dict, label) -> str:
    rows = []
    for ci in sorted(stats):
        n, vals, mn, mx, txt = stats[ci][:5]
        if n:
            rows.append(f"{label(ci)}: sayı={n}, toplam={_num(math.fsum(vals))}, en küçük={_num(mn)}, "
                        f"en büyük={_num(mx)}" + (f", metin hücre={txt}" if txt else ""))
    if not rows:
        return f"SÜTUN ÖZETİ: sayısal {what} bulunamadı."
    return ("SÜTUN ÖZETİ (tüm aralık; her sayısal hücre sayıldı, metin hücreler yalnız adetle anılır; aralıkta bir "
            "'TOPLAM' satırı varsa o da toplanır: gerekirse range ile yalnız veri satırlarını ver):\n" + "\n".join(rows))


# ---------------------------------------------------------------- read: xlsx
def _xlsx_find_sheet(wb, want):
    sheets = wb.worksheets
    if not sheets:
        return None
    if want is None or str(want).strip() == "":
        return next((s for s in sheets if s.sheet_state == "visible"), sheets[0])
    w = str(want).strip()
    for s in sheets:
        if s.title == w:
            return s
    for s in sheets:
        if s.title.casefold() == w.casefold():
            return s
    n = _int(w)
    if n is not None and 1 <= n <= len(sheets):
        return sheets[n - 1]
    return None


def _xlsx_dims(ws) -> tuple[int, int]:
    from openpyxl.utils import range_boundaries

    mr, mc = ws.max_row, ws.max_column
    if not mr or not mc:
        try:
            ws.reset_dimensions()
            _c0, _r0, mc, mr = range_boundaries(ws.calculate_dimension(force=True))
        except (ValueError, TypeError):
            return 0, 0
    return int(mr or 0), int(mc or 0)


def _read_xlsx(p: Path, args: dict):
    import openpyxl
    from openpyxl.utils import get_column_letter, range_boundaries

    wf = openpyxl.load_workbook(p, read_only=True, data_only=False, keep_links=False)
    wv = openpyxl.load_workbook(p, read_only=True, data_only=True, keep_links=False)
    try:
        infos = []
        for ws in wf.worksheets:
            mr, mc = _xlsx_dims(ws)
            hid = "" if ws.sheet_state == "visible" else f", {ws.sheet_state}"
            infos.append(f"{len(infos) + 1}) {ws.title} [{mr} satır x {mc} sütun{hid}]")
        if not infos:
            return _guided("BELGE OKUNDU: ", f"{p} | Excel çalışma kitabı | okunacak sayfa yok (yalnız grafik sayfaları?)")
        sheet_arg = args.get("sheet")
        wsf = _xlsx_find_sheet(wf, sheet_arg)
        if wsf is None:
            return _guided("SAYFA BULUNAMADI: istenen sayfa yok. Sayfalar: ", f"{'; '.join(infos)} (istenen: {sheet_arg})")
        wsv = wv[wsf.title]
        mr, mc = _xlsx_dims(wsf)
        r0, c0, r1, c1 = 1, 1, max(mr, 1), max(mc, 1)
        rng = str(args.get("range") or "").strip()
        if rng:
            try:
                a, b, c, d = range_boundaries(rng.upper())
            except (ValueError, TypeError):
                return _guided("ARALIK ANLAŞILMADI: A1:F40 biçiminde yaz. Verilen: ", rng)
            c0 = a or 1
            r0 = b or 1
            c1 = c or c1
            r1 = d or r1
        rs0 = r0                                  # the range's own first row (statistics cover the whole range)
        start = _int(args.get("start"))
        if start is not None and start > r0:
            r0 = start
        limit = max(1, _int(args.get("limit"), _DEFAULT_ROWS))
        cut_cols = max(0, (c1 - c0 + 1) - _MAX_COLS)
        c1v = min(c1, c0 + _MAX_COLS - 1)
        lines: list[str] = []
        used = 0
        last = r0 - 1
        blanks = 0
        blank_run = 0
        blank_stop = False
        exhausted = False
        no_value = 0
        if r0 <= r1:
            for i, (rf, rv) in enumerate(zip(wsf.iter_rows(min_row=r0, max_row=r1, min_col=c0, max_col=c1v),
                                             wsv.iter_rows(min_row=r0, max_row=r1, min_col=c0, max_col=c1v))):
                r_no = r0 + i
                cells = []
                for j, (cf, cv) in enumerate(zip(rf, rv)):
                    v = cf.value
                    if v is None:
                        continue
                    addr = f"{get_column_letter(c0 + j)}{r_no}"
                    if getattr(cf, "data_type", "") == "f":
                        cached = cv.value
                        if cached is None:
                            no_value += 1
                            cells.append(f"{addr}: {_fmt_val(v)} → (değer yok)")
                        else:
                            cells.append(f"{addr}: {_fmt_val(v)} → {_fmt_val(cached)}")
                    else:
                        cells.append(f"{addr}: {_fmt_val(v)}")
                if not cells:
                    blanks += 1
                    blank_run += 1
                    last = r_no
                    if len(lines) >= limit:
                        break
                    if blank_run >= _MAX_BLANK_RUN:
                        blank_stop = True
                        break
                    continue
                blank_run = 0
                line = " | ".join(cells)
                if lines and (len(lines) >= limit or used + len(line) + 1 > _PAGE_CHARS):
                    break
                lines.append(line)
                used += len(line) + 1
                last = r_no
            else:
                exhausted = True              # the sheet has no more rows than it has: not "more to read"
        remaining = 0 if exhausted else max(0, r1 - last)
        meta = (f"{p} | Excel | sayfalar: {'; '.join(infos)} | okunan sayfa: {wsf.title}"
                + ("" if sheet_arg not in (None, "") else " (sayfa belirtilmedi: ilk görünür sayfa)")
                + f" | aralık satır {r0}-{last} / sütun {get_column_letter(c0)}-{get_column_letter(c1v)}"
                + f" | boş satır atlandı: {blanks}")
        if blank_stop:
            meta += (f" | {_MAX_BLANK_RUN} ardışık boş satır görüldü, tarama durdu (sayfanın bildirdiği boyut gerçeğe "
                     "uymuyor olabilir; devamı için start verilebilir)")
        if cut_cols:
            meta += f" | {cut_cols} sütun daha var (range ile sütun aralığı ver)"
        if no_value:
            meta += (f" | {no_value} formülün dosyada hesaplanmış değeri yok (dosya hiç Excel'de açılıp kaydedilmemiş "
                     "olabilir); formül metni gösterildi")
        if args.get("stats") is True:
            meta += "\n" + _xlsx_stats(wsf, wsv, rs0, c0, max(r1, 1), c1)
        return _paged_result("BELGE OKUNDU: ", meta, lines, last + 1 if remaining else None, remaining, "satır")
    finally:
        wf.close()
        wv.close()


def _xlsx_stats(wsf, wsv, r0: int, c0: int, r1: int, c1: int) -> str:
    from openpyxl.utils import get_column_letter

    stats: dict[int, list] = {}
    no_value = 0
    cmax = min(c1, c0 + _MAX_COLS - 1)
    for rf, rv in zip(wsf.iter_rows(min_row=r0, max_row=r1, min_col=c0, max_col=cmax),
                      wsv.iter_rows(min_row=r0, max_row=r1, min_col=c0, max_col=cmax)):
        for j, (cf, cv) in enumerate(zip(rf, rv)):
            v = cv.value
            st = stats.setdefault(c0 + j, [0, [], None, None, 0])
            if v is None:
                if getattr(cf, "data_type", "") == "f":
                    no_value += 1
                continue
            if isinstance(v, bool) or not isinstance(v, (int, float)) or (isinstance(v, float) and not math.isfinite(v)):
                st[4] += 1
                continue
            st[0] += 1
            st[1].append(float(v))
            st[2] = v if st[2] is None else min(st[2], v)
            st[3] = v if st[3] is None else max(st[3], v)
    out = _stats_text("sütun", stats, lambda ci: f"{get_column_letter(ci)} sütunu")
    if no_value:
        out += f"\n({no_value} formülün hesaplanmış değeri dosyada yok: toplamlara girmedi)"
    return out + f"\n(aralık: satır {r0}-{r1}, sütun {get_column_letter(c0)}-{get_column_letter(cmax)})"


# ---------------------------------------------------------------- read: entry point
def read_document(args: dict):
    p, why = _read_path(str((args or {}).get("path") or ""))
    if p is None:
        return f"HATA: {why}" if why == "path verilmedi" else _guided("OKUNAMADI: ", why)
    ext = p.suffix.lower()
    try:
        if ext == ".pdf":      # rendered by Windows.Data.Pdf and read by the local OCR: `tools/doc_pdf.py`
            from tools import doc_pdf

            return doc_pdf.read_pdf(p, args)
        if ext in _LEGACY_EXT:
            return _guided("BU BİÇİM DESTEKLENMİYOR: ", f"{p} — {_LEGACY_EXT[ext]}; .docx/.xlsx/.pptx olarak kaydedilmiş "
                           "hâli okunabilir.")
        if ext in _PLAIN_EXT:
            return _guided("DÜZ METİN DOSYASI: bunu read_file ile oku. Dosya: ", str(p))
        if ext not in _READ_EXT:
            return _guided("TANINMAYAN BELGE BİÇİMİ: desteklenenler .docx, .xlsx/.xlsm, .csv/.tsv, .pptx. Dosya: ", str(p))
        if ext in (".docx", ".xlsx", ".xlsm", ".pptx"):
            if ext == ".docx":
                bad = _zip_check(p, full_load=True, instead="Çok büyük bir Word dosyası bütün olarak okunamaz; bölünmüş "
                                 "ya da küçültülmüş bir kopyası okunabilir.")
            elif ext == ".pptx":
                bad = _zip_check(p, parts=("ppt/slides/", "ppt/notesSlides/", "ppt/presentation.xml"),
                                 instead="Slayt metni bu boyutta bütün yüklenmez; sunumu bölünmüş bir kopyadan oku.")
            else:      # xlsx / xlsm are streamed (`read_only`); only the shared-strings table is held in memory
                bad = _zip_check(p, parts=("xl/sharedStrings.xml",),
                                 instead="Dosya akışla okunur ama metin tablosu bellekte durur; CSV'ye çevrilmiş bir "
                                         "kopyası okunabilir.")
            if bad:
                return _guided("OKUNAMADI: ", f"{p} — {bad}")
        if ext == ".docx":
            return _read_docx(p, args)
        if ext == ".pptx":
            return _read_pptx(p, args)
        if ext in (".csv", ".tsv"):
            return _read_csv(p, args)
        return _read_xlsx(p, args)
    except Exception as exc:  # noqa: BLE001 — a malformed document must end as a plain fact, not a crashed turn
        return _guided("BELGE OKUMA HATASI (dosya bozuk olabilir): ", f"{p} — {type(exc).__name__}: {str(exc)[:200]}")


# ---------------------------------------------------------------- write: validation of the structured arguments
_BLOCK_TYPES = ("heading", "paragraph", "bullets", "numbered", "table")
_BAD_SHEET_CHARS = set("[]:*?/\\")


def _norm_blocks(blocks) -> tuple[list[dict] | None, str]:
    if not isinstance(blocks, list) or not blocks:
        return None, "blocks boş: en az bir blok ver (heading/paragraph/bullets/numbered/table)"
    out: list[dict] = []
    for i, b in enumerate(blocks, 1):
        if not isinstance(b, dict):
            return None, f"blok {i} bir nesne değil"
        t = str(b.get("type") or "").strip().lower()
        if t not in _BLOCK_TYPES:
            return None, f"blok {i}: type {t!r} tanınmıyor (olabilir: {', '.join(_BLOCK_TYPES)})"
        if t in ("heading", "paragraph"):
            text = b.get("text")
            if not isinstance(text, str) or not text.strip():
                return None, f"blok {i} ({t}): text boş"
            lvl = _int(b.get("level"), 1)
            out.append({"type": t, "text": text, "level": min(max(lvl if lvl is not None else 1, 0), 4)})
        elif t in ("bullets", "numbered"):
            items = b.get("items")
            if not isinstance(items, list) or not items or not all(isinstance(x, (str, int, float)) for x in items):
                return None, f"blok {i} ({t}): items metin listesi olmalı"
            out.append({"type": t, "items": [str(x) for x in items]})
        else:
            rows = b.get("rows")
            if (not isinstance(rows, list) or not rows or not all(isinstance(r, list) and r for r in rows)):
                return None, f"blok {i} (table): rows satır listesi olmalı (her satır bir liste)"
            n = max(len(r) for r in rows)
            norm = [[("" if c is None else str(c)) for c in r] + [""] * (n - len(r)) for r in rows]
            out.append({"type": "table", "rows": norm, "header": b.get("header") is not False})
    return out, ""


def _expected_docx(blocks: list[dict]) -> list[tuple]:
    exp: list[tuple] = []
    for b in blocks:
        t = b["type"]
        if t == "heading":
            exp.append(("h", b["level"], _flat(b["text"])))
        elif t == "paragraph":
            exp.append(("p", 0, _flat(b["text"])))
        elif t in ("bullets", "numbered"):
            exp += [("li", 0, _flat(x)) for x in b["items"] if _flat(x)]
        else:
            exp.append(("tbl", 0, f"{len(b['rows'])}x{len(b['rows'][0])}"))
            exp += [("row", 0, _flat(" | ".join(_flat(c) for c in r))) for r in b["rows"]]
    return exp


def _flat_blocks(blocks: list[tuple]) -> list[tuple]:
    return [(k, lv, _flat(t)) for k, lv, t in blocks]


def _add_blocks(d, blocks: list[dict]) -> None:
    for b in blocks:
        t = b["type"]
        if t == "heading":
            d.add_heading(b["text"], level=b["level"])
        elif t == "paragraph":
            d.add_paragraph(b["text"])
        elif t in ("bullets", "numbered"):
            style = "List Bullet" if t == "bullets" else "List Number"
            for x in b["items"]:
                if _flat(x):
                    d.add_paragraph(x, style=style)
        else:
            rows = b["rows"]
            tbl = d.add_table(rows=len(rows), cols=len(rows[0]))
            try:
                tbl.style = "Table Grid"
            except (KeyError, ValueError):
                pass
            for ri, r in enumerate(rows):
                for ci, c in enumerate(r):
                    cell = tbl.cell(ri, ci)
                    cell.text = c
                    if ri == 0 and b["header"]:
                        for run in cell.paragraphs[0].runs:
                            run.bold = True


def _norm_sheets(sheets) -> tuple[list[dict] | None, str]:
    if not isinstance(sheets, list) or not sheets:
        return None, "sheets boş: en az bir sayfa ver ([{name, rows}])"
    out: list[dict] = []
    seen: set[str] = set()
    cells = 0
    for i, s in enumerate(sheets, 1):
        if not isinstance(s, dict):
            return None, f"sayfa {i} bir nesne değil"
        name = str(s.get("name") or f"Sayfa{i}").strip()
        if not name or len(name) > 31 or any(ch in _BAD_SHEET_CHARS for ch in name) or name.casefold() in seen:
            return None, (f"sayfa adı geçersiz ya da yinelenen: {name!r} (en çok 31 karakter, [ ] : * ? / \\ olmaz; "
                          "adı değiştirmedim)")
        seen.add(name.casefold())
        rows = s.get("rows")
        if not isinstance(rows, list) or not all(isinstance(r, list) for r in rows):
            return None, f"sayfa {name!r}: rows satır listesi olmalı (her satır bir liste)"
        clean = []
        for r in rows:
            row = []
            for c in r:
                if c is None or isinstance(c, (bool, int, float, str)):
                    if isinstance(c, float) and not math.isfinite(c):
                        return None, f"sayfa {name!r}: sonsuz/NaN sayı yazılamaz"
                    row.append(c)
                else:
                    row.append(str(c))
            cells += len(row)
            clean.append(row)
        if cells > _MAX_WRITE_CELLS:
            return None, f"çok fazla hücre (sınır {_MAX_WRITE_CELLS})"
        out.append({"name": name, "rows": clean, "header": s.get("header") is not False})
    return out, ""


def _xl_value(c):
    """The value openpyxl keeps for a plain cell (a string starting with '=' is stored as a formula)."""
    return None if c == "" else c


def _build_xlsx(path: Path, sheets: list[dict]) -> None:
    import openpyxl
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for s in sheets:
        ws = wb.create_sheet(title=s["name"])
        for r in s["rows"]:
            ws.append([_xl_value(c) for c in r])
        if s["header"] and s["rows"]:
            for cell in ws[1]:
                cell.font = Font(bold=True)
            ws.freeze_panes = "A2"
        widths: dict[int, int] = {}
        for r in s["rows"][:200]:
            for j, c in enumerate(r, 1):
                widths[j] = max(widths.get(j, 0), len(str(c)) if c is not None else 0)
        for j, w in widths.items():
            ws.column_dimensions[get_column_letter(j)].width = min(60, max(8, w + 2))
    wb.save(path)


def _xlsx_snapshot(wb) -> dict:
    """{(sheet, coordinate): value} of every non-empty cell (formulas as their text)."""
    snap: dict = {}
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None:
                    snap[(ws.title, c.coordinate)] = getattr(c.value, "text", c.value)
    return snap


def _same_value(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    return a == b


def _verify_xlsx(path: Path, sheets: list[dict]) -> tuple[bool, str]:
    import openpyxl

    wb = openpyxl.load_workbook(path)
    try:
        names = [w.title for w in wb.worksheets]
        want = [s["name"] for s in sheets]
        if names != want:
            return False, f"sayfa adları/sırası eşleşmiyor: {names} / beklenen {want}"
        report = []
        formulas = 0
        for s in sheets:
            ws = wb[s["name"]]
            for ri, r in enumerate(s["rows"], 1):
                for ci, c in enumerate(r, 1):
                    exp = _xl_value(c)
                    got = ws.cell(row=ri, column=ci).value
                    if isinstance(exp, str) and exp.startswith("="):
                        formulas += 1
                        if getattr(got, "text", got) != exp or ws.cell(row=ri, column=ci).data_type != "f":
                            return False, f"{s['name']}!{ws.cell(row=ri, column=ci).coordinate}: formül geri okunamadı"
                    elif exp is None:
                        if got is not None:
                            return False, f"{s['name']}!{ws.cell(row=ri, column=ci).coordinate}: boş olmalıydı"
                    elif not _same_value(got, exp):
                        return False, (f"{s['name']}!{ws.cell(row=ri, column=ci).coordinate}: yazılan {exp!r}, "
                                       f"geri okunan {got!r}")
            ncols = max((len(r) for r in s["rows"]), default=0)
            report.append(f"'{s['name']}' {len(s['rows'])} satır x {ncols} sütun")
        tail = ""
        if formulas:
            tail = (f" {formulas} formül var; dosyada henüz hesaplanmış değerleri yok, Excel'de açılınca hesaplanır "
                    "(bu araç hesap yapmaz).")
        return True, "; ".join(report) + "." + tail
    finally:
        wb.close()


def _build_docx(path: Path, blocks: list[dict]) -> None:
    import docx

    d = docx.Document()
    _add_blocks(d, blocks)
    d.save(str(path))


def _verify_docx(path: Path, blocks: list[dict], prefix: list[tuple] | None = None) -> tuple[bool, str]:
    import docx

    d = docx.Document(str(path))
    got = _flat_blocks(_docx_blocks(d))
    exp = _expected_docx(blocks)
    pre = prefix or []
    if got[:len(pre)] != pre:
        return False, "önceki içerik değişmiş görünüyor"
    if got[len(pre):] != exp:
        n = next((i for i, (a, b) in enumerate(zip(got[len(pre):], exp)) if a != b), min(len(got) - len(pre), len(exp)))
        return False, f"geri okunan içerik yazılanla eşleşmiyor (ilk fark: {n + 1}. öğe)"
    n_h = sum(1 for b in exp if b[0] == "h")
    n_li = sum(1 for b in exp if b[0] == "li")
    n_p = sum(1 for b in exp if b[0] == "p")
    n_t = sum(1 for b in exp if b[0] == "tbl")
    return True, f"{n_h} başlık, {n_p} paragraf, {n_li} madde, {n_t} tablo eklendi/yazıldı."


# ---------------------------------------------------------------- write / edit: landing the verified temp file
def _write_guard(raw: str, allowed: tuple[str, ...]):
    """(Path, None) or (None, refusal) for a destination the tool is about to write."""
    local = _local()
    if not str(raw or "").strip():
        return None, "path verilmedi"
    try:
        target = local._resolve_path(str(raw))
    except (OSError, ValueError) as exc:
        return None, f"yol çözülemedi: {exc}"
    if target.suffix.lower() not in allowed:
        return None, f"uzantı {' ya da '.join(allowed)} olmalı (verilen: {target.suffix or 'yok'})"
    why = _fh()._guard(None, target, read_only_src=True)
    if why:
        return None, why
    if target.is_dir():
        return None, f"hedef bir klasör: {target}"
    return target, None


def _tmp_name(target: Path) -> Path:
    return target.with_name(f".~lucy_{uuid.uuid4().hex[:8]}{target.suffix}")


def _land(tmp: Path, target: Path, replace: bool) -> tuple[bool, str]:
    """Move the verified temp file onto `target`. Returns (ok, note). An existing destination is handled by
    `file_hands._make_room` (plain refusal, or old file to the Recycle Bin on `replace`); the temp file is removed on
    any refusal."""
    existed = os.path.lexists(target)
    why = _fh()._make_room(target, replace)
    if why:
        _unlink(tmp)
        return False, why
    try:
        os.replace(tmp, target)
    except OSError as exc:
        note = (f"dosya yerine konamadı ({type(exc).__name__}: {str(exc)[:120]}); yeni içerik şurada duruyor: {tmp}"
                + ("; eski dosya Geri Dönüşüm Kutusu'na alınmıştı (restore_file ile geri getirilir)" if existed else ""))
        return False, note
    return True, ("Eski dosya Geri Dönüşüm Kutusu'na alındı (restore_file ile geri gelir). " if existed else "")


def _unlink(p: Path) -> None:
    try:
        os.unlink(p)
    except OSError:
        pass


def _bool(v) -> bool:
    return v is True


def write_document(args: dict) -> str:
    args = args if isinstance(args, dict) else {}
    target, why = _write_guard(str(args.get("path") or ""), (".docx", ".xlsx", ".pdf"))
    if target is None:
        return f"HATA: {why}"
    replace = _bool(args.get("replace"))
    ext = target.suffix.lower()
    try:
        if ext in (".docx", ".pdf"):
            blocks, err = _norm_blocks(args.get("blocks"))
            if blocks is None:
                return f"HATA: {err}"
        else:
            sheets, err = _norm_sheets(args.get("sheets"))
            if sheets is None:
                return f"HATA: {err}"
        if os.path.lexists(target) and not replace:
            return f"YAZILMADI: {_fh()._make_room(target, False)}"
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = _tmp_name(target)
        try:
            if ext == ".pdf":
                from tools import doc_pdf

                why_not = doc_pdf.build_pdf(tmp, blocks)
                if why_not:
                    _unlink(tmp)
                    return f"YAZILMADI: PDF üretilemedi: {why_not}."
                ok, report = doc_pdf.verify_pdf(tmp)
            elif ext == ".docx":
                _build_docx(tmp, blocks)
                ok, report = _verify_docx(tmp, blocks)
            else:
                _build_xlsx(tmp, sheets)
                ok, report = _verify_xlsx(tmp, sheets)
            size = tmp.stat().st_size if tmp.exists() else 0
        except Exception:
            _unlink(tmp)
            raise
        if not ok:
            _unlink(tmp)
            return f"DOĞRULANAMADI: '{target}' yazıldıktan sonra geri okunan içerik tutmuyor ({report}). 'Hazırladım' deme."
        landed, note = _land(tmp, target, replace)
        if not landed:
            return f"YAZILMADI: {note}"
        if not target.is_file() or target.stat().st_size != size:
            return f"DOĞRULANAMADI: '{target}' yerinde görünmüyor ya da boyutu değişti. 'Hazırladım' deme."
        kind = {".docx": "Word", ".pdf": "PDF"}.get(ext, "Excel")
        how = ("dosya yeniden açıldı (içerik sözcük sözcük karşılaştırılmadı)" if ext == ".pdf"
               else "dosya yeniden açılıp karşılaştırıldı")
        return f"YAZILDI (doğrulandı): '{target}' ({kind}, {size} B) — {how}: {report} {note}".strip()
    except Exception as exc:  # noqa: BLE001 — a failing library call must end as a plain fact
        return f"BELGE YAZMA HATASI: {type(exc).__name__}: {str(exc)[:200]}"


# ---------------------------------------------------------------- edit
_XLSX_LOSSES = (("xl/charts/", "grafikler"), ("xl/drawings/", "çizim/şekiller"), ("xl/pivot", "özet tablolar"),
                ("xl/vbaProject", "makrolar"), ("xl/embeddings/", "gömülü nesneler"), ("xl/slicers", "dilimleyiciler"),
                ("xl/media/", "görseller"), ("xl/ctrlProps/", "form denetimleri"))


def _xlsx_losses(p: Path) -> list[str]:
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
    return [what for prefix, what in _XLSX_LOSSES if any(n.startswith(prefix) for n in names)]


def _edit_xlsx(source: Path, tmp: Path, args: dict) -> tuple[bool, str]:
    import openpyxl
    from openpyxl.utils.cell import coordinate_from_string

    set_cells = args.get("set_cells")
    append_rows = args.get("append_rows")
    if set_cells is not None and not isinstance(set_cells, dict):
        return False, "set_cells {\"B2\": değer, ...} biçiminde bir nesne olmalı"
    if append_rows is not None and (not isinstance(append_rows, list) or not all(isinstance(r, list) for r in append_rows)):
        return False, "append_rows satır listesi olmalı (her satır bir liste)"
    if not set_cells and not append_rows:
        return False, "yapılacak bir şey verilmedi: set_cells ve/ya append_rows ver"
    wb = openpyxl.load_workbook(source)
    try:
        want = args.get("sheet")
        ws = _xlsx_find_sheet_rw(wb, want)
        if ws is None:
            return False, f"sayfa bulunamadı ({want}); sayfalar: {', '.join(w.title for w in wb.worksheets)}"
        before = _xlsx_snapshot(wb)
        n_formula = sum(1 for w in wb.worksheets for row in w.iter_rows() for c in row if c.data_type == "f")
        expected = dict(before)
        touched = []
        for addr, val in (set_cells or {}).items():
            a = str(addr).strip().upper()
            try:
                coordinate_from_string(a)
            except Exception:  # noqa: BLE001 — openpyxl raises a plain Exception for a bad coordinate
                return False, f"hücre adresi geçersiz: {addr!r} (tek hücre: B2)"
            if not (val is None or isinstance(val, (bool, int, float, str))):
                return False, f"{a}: değer metin/sayı/mantıksal olmalı"
            ws[a] = _xl_value(val)
            key = (ws.title, a)
            if _xl_value(val) is None:
                expected.pop(key, None)
            else:
                expected[key] = _xl_value(val)
            touched.append(a)
        first_new = None
        last_new = None
        if append_rows:
            first_new = ws.max_row + 1 if (ws.max_row > 1 or ws["A1"].value is not None) else 1
            r_no = first_new
            for r in append_rows:
                for ci, c in enumerate(r, 1):
                    if not (c is None or isinstance(c, (bool, int, float, str))):
                        return False, "append_rows hücreleri metin/sayı/mantıksal olmalı"
                    ws.cell(row=r_no, column=ci, value=_xl_value(c))
                    if _xl_value(c) is not None:
                        expected[(ws.title, ws.cell(row=r_no, column=ci).coordinate)] = _xl_value(c)
                r_no += 1
            last_new = r_no - 1
        wb.save(tmp)
    finally:
        wb.close()
    chk = openpyxl.load_workbook(tmp)
    try:
        after = _xlsx_snapshot(chk)
    finally:
        chk.close()
    if set(after) != set(expected):
        diff = sorted(set(after) ^ set(expected))[:3]
        return False, f"geri okunan hücre kümesi beklenenle eşleşmiyor (ör. {diff})"
    for k, v in expected.items():
        if not _same_value(after[k], v):
            return False, f"{k[0]}!{k[1]}: beklenen {v!r}, geri okunan {after[k]!r}"
    bits = []
    if touched:
        bits.append(f"{len(touched)} hücre yazıldı ({', '.join(touched[:6])}{'…' if len(touched) > 6 else ''})")
    if append_rows:
        bits.append(f"{len(append_rows)} satır eklendi (satır {first_new}-{last_new})")
    msg = f"'{ws.title}' sayfasında " + ", ".join(bits) + "; öteki tüm hücreler birebir aynı kaldı."
    if n_formula:
        msg += (f" Dosyada {n_formula} formül var: kaydedilince önbellek değerleri silinir, Excel açınca yeniden "
                "hesaplar.")
    return True, msg


def _xlsx_find_sheet_rw(wb, want):
    sheets = wb.worksheets
    if not sheets:
        return None
    if want is None or str(want).strip() == "":
        return wb.active if wb.active in sheets else sheets[0]
    w = str(want).strip()
    for s in sheets:
        if s.title.casefold() == w.casefold():
            return s
    n = _int(w)
    return sheets[n - 1] if n is not None and 1 <= n <= len(sheets) else None


def _edit_docx(source: Path, tmp: Path, args: dict) -> tuple[bool, str]:
    import docx

    blocks, err = _norm_blocks(args.get("append"))
    if blocks is None:
        return False, f"append: {err}"
    d = docx.Document(str(source))
    before = _flat_blocks(_docx_blocks(d))
    _add_blocks(d, blocks)
    d.save(str(tmp))
    ok, report = _verify_docx(tmp, blocks, prefix=before)
    return ok, (f"belgenin sonuna eklendi: {report} Önceki {len(before)} öğe değişmedi." if ok else report)


def edit_document(args: dict) -> str:
    args = args if isinstance(args, dict) else {}
    local = _local()
    raw = str(args.get("path") or "").strip()
    if not raw:
        return "HATA: path verilmedi"
    try:
        source = local._resolve_path(raw)
    except (OSError, ValueError) as exc:
        return f"HATA: yol çözülemedi: {exc}"
    ext = source.suffix.lower()
    if ext not in (".docx", ".xlsx"):
        return (f"HATA: yalnız .docx ve .xlsx düzenlenir (verilen: {ext or 'uzantı yok'}); .xlsm makro içerir, "
                "makroyu bozmamak için dokunmuyorum")
    if local._is_protected_path(source, write_mode=True):
        return "HATA: korumalı yol (gizli anahtar/veritabanı/depo içi/sistem klasörü) — dokunmadım"
    if not source.is_file():
        return f"HATA: dosya bulunamadı: {source}"
    save_as = str(args.get("save_as") or "").strip()
    if save_as:
        target, why = _write_guard(save_as, (ext,))
        if target is None:
            return f"HATA: save_as: {why}"
    else:
        target = source
    replace = _bool(args.get("replace"))
    in_place = target == source or os.path.normcase(str(target)) == os.path.normcase(str(source))
    bad = _zip_check(source, full_load=True, instead="Düzenleme dosyayı bütün yükler; sayfa/aralığı read_document ile "
                     "(akışla) okuyabilirsin ya da gereken kısmı küçük bir dosyaya alıp onu düzenleyebilirsin.")
    if bad:
        return f"HATA: {source} — {bad}"
    if source.stat().st_size > _MAX_EDIT_FILE:
        return f"HATA: düzenlenecek dosya çok büyük ({source.stat().st_size} B; sınır {_MAX_EDIT_FILE} B)"
    try:
        if ext == ".xlsx":
            lost = _xlsx_losses(source)
            if lost and not _bool(args.get("accept_loss")):
                return ("YAPILMADI: bu çalışma kitabı " + ", ".join(lost) + " içeriyor; openpyxl kaydederken bunları "
                        "KAYBEDER. Dokunmadım. Yine de isteniyorsa accept_loss=true (özgün dosyayı korumak için save_as "
                        "ile yeni bir ad da ver).")
        if not in_place and os.path.lexists(target) and not replace:
            return f"YAZILMADI: {_fh()._make_room(target, False)}"
        tmp = _tmp_name(target)
        try:
            ok, report = (_edit_xlsx(source, tmp, args) if ext == ".xlsx" else _edit_docx(source, tmp, args))
        except Exception:
            _unlink(tmp)
            raise
        if not ok:
            _unlink(tmp)
            return f"YAPILMADI: {report}"
        size = tmp.stat().st_size
        landed, note = _land(tmp, target, replace or in_place)
        if not landed:
            return f"YAZILMADI: {note}"
        if not target.is_file() or target.stat().st_size != size:
            return f"DOĞRULANAMADI: '{target}' yerinde görünmüyor ya da boyutu değişti. 'Düzenledim' deme."
        where = "yerinde (eski sürüm Geri Dönüşüm Kutusu'nda)" if in_place else f"yeni dosya olarak (özgün dokunulmadı: {source})"
        return f"DÜZENLENDİ (doğrulandı): '{target}' {where}, {size} B — {report} {note}".strip()
    except Exception as exc:  # noqa: BLE001
        return f"BELGE DÜZENLEME HATASI: {type(exc).__name__}: {str(exc)[:200]}"
