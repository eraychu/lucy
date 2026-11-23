"""CORE proposal branch builder (ADR-056 S8, critic KRITIK 2 + YUKSEK CRLF + Round 2 b4).

Lucy never edits or merges the live CORE repository directly. A CORE proposal lives on a create-only branch
`refs/heads/lucy-oneri/<yyyymmdd>-<slug>` built purely with git plumbing against `HEAD` objects:
- `baslat(slug, amac, dosyalar)` / `ekle(slug, dosyalar)`: lazily export only the requested tracked files from
  `HEAD` objects (`git cat-file --batch`, LF — never from the working tree) to `dallar/<slug>/agac/` under the
  Gelistirme root. Lucy edits them there with her write tools.
- `bitir(slug, silinecek=None)`: computes changed paths vs `HEAD` blobs, refuses control/hook/config paths
  (`.githooks/**`, `.gitattributes`, `.gitmodules`, `.git/**`, `.claude/**`, `.vscode/**`, `CLAUDE.md` anywhere,
  `.mcp.json`, `.github/workflows/**`, case-insensitively after normalising `./` and backslashes), refuses symlink/
  submodule modes (`120000`/`160000`), reparse points, hard links and case-variant collisions (marks `supheli` in
  the registry with an honest reason, no commit), runs a strict secret scan (no ignore exemptions), detects
  locked-core touches (AI_HANDOFF §5 groups A/B/C), runs static `ruff` (`--no-cache`, main repo `pyproject.toml`,
  never importing/executing proposal code), builds the commit in a temp `GIT_INDEX_FILE` outside `.git`, updates
  the ref create-only (`0000...` old OID), verifies Eray's real index, HEAD and checked-out branch are untouched
  (with a log line), writes the review note (`inceleme/<slug>.md` = copy of commit facts + CORE-constant review
  commands), and moves the registry row to `inceleme_bekliyor`.

Every git call uses isolated env (`GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL=NUL`, `GIT_ATTR_NOSYSTEM=1`,
`GIT_PAGER=cat`, hijack vars stripped) and `--no-pager -c core.autocrlf=true -c core.hooksPath=NUL
-c core.fsmonitor=false -c core.attributesFile=NUL -c core.sshCommand=false`, `shell=False`, and timeouts;
`hash-object` runs with `--no-filters` after Python CRLF->LF normalization of non-binary blobs. Nothing is
ever merged; there is no merge tool.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat as _stat
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import uuid
from pathlib import Path

from core import gelistirme
from core.gelistirme import BaglantiVar, GecisHatasi, GelistirmeHatasi
from core.gelistirme import paths as gpaths
from core.gelistirme import snapshot as gsnap

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
REF_PREFIX = "refs/heads/lucy-oneri/"
_ZERO_OID = "0" * 40
_NUL = "NUL" if os.name == "nt" else "/dev/null"
_GIT_BASE = (
    "git",
    "--no-pager",
    "-c", "core.autocrlf=true",
    "-c", f"core.hooksPath={_NUL}",
    "-c", "core.fsmonitor=false",
    "-c", f"core.attributesFile={_NUL}",
    "-c", "core.sshCommand=false",
)
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
GIT_TIMEOUT_SN = 60
RUFF_TIMEOUT_SN = 60
BOYUT_MAX = gsnap.BOYUT_MAX
DOSYA_MAX = gsnap.DOSYA_MAX
_RUFF_MAX_LINES = 50
_RUFF_MAX_CHARS = 4000
_AMAC_MAX = 500
_DURUM_DOSYA = "durum.json"

_YASAK_MOD = frozenset({"120000", "160000"})
_YASAK_DIZIN = frozenset({".git", ".githooks", ".claude", ".vscode"})
_YASAK_DOSYA = frozenset({".gitattributes", ".gitmodules", "claude.md", ".mcp.json"})
_ATLA_DIZIN = frozenset({"__pycache__"})
_AYGIT = gpaths._AYGIT
_TARIH_RE = re.compile(r"\d{8}")
_SHORT_83_RE = re.compile(r"~[0-9]+(?:\.|$)")
_YASAK_UNICODE = frozenset({"\u034f", "\u115f", "\u1160", "\u3164", "\uffa0"})

_GIZLI_TAM_YOL = frozenset({"data/api_token.txt", "data/preferences.json", "memory/jarvis.db"})
_GIZLI_BASENAME_EK = frozenset({"preferences.json"})
_GIZLI_UZANTI_EK = (
    ".sqlite", ".sqlite3", ".db",
    ".sqlite-wal", ".sqlite-shm", ".sqlite-journal",
    ".sqlite3-wal", ".sqlite3-shm", ".sqlite3-journal",
    ".db-wal", ".db-shm", ".db-journal",
)
_PAROLA_YOKSAY = frozenset({"none", "null", "true", "false", "empty", "str", "int", "bool", "dict", "list", "any",
                            "optional", "pass", "placeholder", "example", "changeme"})
_SAHTE_YER_RE = re.compile(r"^[.*xX?<>_-]+$")
_STR_LIT_RE = re.compile(r'^(?:[bBrRfFuU]{1,2})?("""|\'\'\'|"|\')')
_PY_ATTR_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*$")

# Locked core (AI_HANDOFF §5, ADR-038): touch rules, flagged in commit facts + review note.
_KILITLI_A = frozenset({
    "frontend/js/vrm/springbonetuner.js",
    "frontend/js/vrm/springcolliders.js",
    "frontend/js/vrm/heldphysics.js",
    "frontend/js/vrm/physicsstates.js",
    "frontend/js/vrm/gazecontroller.js",
    "frontend/js/vrm/movementcontroller.js",
    "frontend/js/avatar.js",
})
_KILITLI_B = frozenset({
    "core/mind/voice_gate.py",
    "core/mind/repeat_guard.py",
    "body/ledge.py",
    "body/locomotion.py",
    "body/pet_windows.py",
    "body/pet_physics.py",
    "mind/dialog_loop.py",
    "mind/turn_control.py",
    "mind/bg_events.py",
    "mind/console_io.py",
})
_KILITLI_B_ONEK = ("core/posture/",)

_INCELEME_KOMUTLARI = (
    "## İnceleme komutları (çekirdek sabiti — kanca çalıştırmaz)\n\n"
    "```powershell\n"
    "# Farkı doğrudan gör (çalışma ağacına dokunmaz):\n"
    "git -c core.hooksPath=NUL diff {base_head}..{ref}\n"
    "# Ayrı bir geçici worktree içinde incele (kanca kapalı):\n"
    "git -c core.hooksPath=NUL worktree add ..\\incele-{slug} {ref}\n"
    "# İnceleme bitince geçici worktree'yi kaldır:\n"
    "git -c core.hooksPath=NUL worktree remove ..\\incele-{slug}\n"
    "# Öneriyi beğenmezsen dalı sil:\n"
    "git -c core.hooksPath=NUL branch -D {short_ref}\n"
    "```\n"
)

_LOCK = threading.RLock()


class OneriHatasi(GelistirmeHatasi):
    """A CORE proposal precondition or git plumbing step failed."""


class OneriReddedildi(GelistirmeHatasi):
    """A CORE proposal violated a safety rule (refused path, mode, link, case variant); marked `supheli`."""


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "gelistirme", msg)
    except (ImportError, OSError, ValueError, TypeError):
        return


# ---------------------------------------------------------------- subprocess (git / ruff ONLY)
def _izinli_komut(argv: list[str]) -> None:
    """Only `git` or static `sys.executable -m ruff` may ever be invoked here, never anything under Gelistirme."""
    if not argv:
        raise OneriHatasi("boş komut")
    ok = (argv[0] == "git") or (len(argv) >= 3 and argv[0] == sys.executable and argv[1:3] == ["-m", "ruff"])
    if not ok:
        raise OneriHatasi("izin verilmeyen alt süreç")
    r = gpaths.root()
    resolved = shutil.which(argv[0]) if argv[0] == "git" else argv[0]
    if resolved and r is not None and gpaths.inside(resolved, r):
        raise OneriHatasi("geliştirme kökü altından süreç çalıştırılamaz")


def _clean_env(extra: dict[str, str] | None = None, *, for_ruff: bool = False) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith("GIT_") and k.upper() not in ("EDITOR", "VISUAL", "PAGER", "SSH_ASKPASS")}
    if for_ruff:
        env = {k: v for k, v in env.items() if not k.upper().startswith(("RUFF_", "PYTHON"))}
        env["PYTHONSAFEPATH"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
    else:
        env["GIT_CONFIG_NOSYSTEM"] = "1"
        env["GIT_CONFIG_GLOBAL"] = _NUL
        env["GIT_ATTR_NOSYSTEM"] = "1"
        env["GIT_PAGER"] = "cat"
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GIT_OPTIONAL_LOCKS"] = "0"
    if extra:
        env.update(extra)
    return env


def _run_proc(argv: list[str], *, cwd: Path, env: dict[str, str], timeout: int,
              input_bytes: bytes | None = None) -> subprocess.CompletedProcess:
    _izinli_komut(argv)
    kw: dict = {"cwd": str(cwd), "env": env, "capture_output": True, "timeout": timeout, "shell": False, "check": False}
    if _CREATE_NO_WINDOW:
        kw["creationflags"] = _CREATE_NO_WINDOW
    if input_bytes is not None:
        kw["input"] = input_bytes
    else:
        kw["stdin"] = subprocess.DEVNULL
    try:
        return subprocess.run(argv, **kw)  # noqa: S603
    except subprocess.TimeoutExpired:
        raise OneriHatasi(f"komut zaman aşımına uğradı ({argv[0]})") from None
    except OSError as e:
        raise OneriHatasi(f"komut çalıştırılamadı ({argv[0]}): {type(e).__name__}") from None


def _git(repo: Path, args: list[str], *, extra_env: dict[str, str] | None = None,
         input_bytes: bytes | None = None, check: bool = True) -> subprocess.CompletedProcess:
    argv = [*_GIT_BASE, *args]
    res = _run_proc(argv, cwd=repo, env=_clean_env(extra_env), timeout=GIT_TIMEOUT_SN, input_bytes=input_bytes)
    if check and res.returncode != 0:
        err = res.stderr.decode("utf-8", "replace").strip().splitlines()
        detail = err[-1][:200] if err else f"kod {res.returncode}"
        raise OneriHatasi(f"git {args[0]} başarısız: {detail}")
    return res


def _repo_coz(repo: Path | str | None) -> Path:
    p = Path(repo) if repo is not None else REPO_ROOT
    if not p.is_dir():
        raise OneriHatasi("depo klasörü bulunamadı")
    return Path(os.path.realpath(str(p)))


# ---------------------------------------------------------------- path rules + locked core
def _yasak_karakter(ch: str) -> bool:
    """True for C0/DEL/C1 controls, Unicode BiDi/format controls, surrogates, line/paragraph separators,
    and default-ignorable filler characters that can spoof filenames or hide control paths."""
    cp = ord(ch)
    if cp < 0x20 or 0x7F <= cp <= 0x9F:
        return True
    if unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zl", "Zp"):
        return True
    return ch in _YASAK_UNICODE


def _dir_prefixes(rel: str) -> list[str]:
    parts = rel.split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts))]


def _head_dir_map(head_tree: dict[str, tuple[str, str]]) -> dict[str, str]:
    dirs: dict[str, str] = {}
    for p in head_tree:
        for pref in _dir_prefixes(p):
            dirs.setdefault(pref.lower(), pref)
    return dirs


def _norm_refused(raw: str) -> list[str]:
    """Normalise backslashes, `./`, repeated slashes, ADS `:stream` suffixes and Win32 trailing dots/spaces."""
    s = str(raw or "").replace("\\", "/")
    out: list[str] = []
    for seg in s.split("/"):
        if not seg or seg == ".":
            continue
        cleaned = seg.split(":", 1)[0].rstrip(" .").lower()
        if cleaned:
            out.append(cleaned)
    return out


def yasak_yol_mu(raw: str) -> str | None:
    """Reason string when `raw` hits a refused control/hook/agent path (case-insensitive, normalised), else None."""
    s = str(raw or "")
    if ":" in s:
        return "yasaklı sürücü veya ADS akışı (:)"
    if any(_yasak_karakter(ch) for ch in s):
        return "yasaklı kontrol veya görünmez karakter"
    segs = _norm_refused(s)
    if not segs:
        return "boş yol"
    for seg in segs:
        if _SHORT_83_RE.search(seg):
            return f"yasaklı 8.3 kısa adı ({seg})"
        if seg in _YASAK_DIZIN:
            return f"yasaklı kontrol klasörü ({seg})"
    last = segs[-1]
    if last in _YASAK_DOSYA:
        return f"yasaklı kontrol dosyası ({last})"
    if any(segs[i] == ".github" and segs[i + 1] == "workflows" for i in range(len(segs) - 1)):
        return "yasaklı iş akışı dosyası (.github/workflows)"
    return None


def _strict_rel_path(raw: str) -> str:
    """Validate a repo-relative posix path strictly: no traversal, absolute path, `./`, backslash, drive/ADS,
    control/BiDi/zero-width chars, 8.3 short names, trailing Win32 dots/spaces or reserved device names."""
    if not isinstance(raw, str) or not raw or raw != raw.strip():
        raise ValueError(f"geçersiz dosya yolu: {raw!r}")
    if any(_yasak_karakter(ch) for ch in raw):
        raise ValueError(f"dosya yolunda kontrol veya görünmez karakter var: {raw!r}")
    if "\\" in raw:
        raise ValueError(f"dosya yolunda ters bölü (\\) kullanılamaz: {raw!r}")
    if ":" in raw:
        raise ValueError(f"dosya yolunda sürücü veya akış (:) kullanılamaz: {raw!r}")
    if raw.startswith("/") or raw.endswith("/") or "//" in raw:
        raise ValueError(f"dosya yolu mutlak ya da boş parçalı olamaz: {raw!r}")
    segs = raw.split("/")
    for seg in segs:
        if seg in ("", ".", ".."):
            raise ValueError(f"dosya yolunda '.' veya '..' kullanılamaz: {raw!r}")
        if seg != seg.rstrip(" ."):
            raise ValueError(f"dosya yolunda sonda nokta/boşluk kullanılamaz: {raw!r}")
        if _SHORT_83_RE.search(seg):
            raise ValueError(f"dosya yolunda 8.3 kısa adı kullanılamaz: {raw!r}")
        stem = seg.split(".", 1)[0].lower()
        if stem in _AYGIT:
            raise ValueError(f"dosya yolunda aygıt adı kullanılamaz: {raw!r}")
    return raw


def kilitli_cekirdek(paths_list: list[str]) -> dict[str, list[str]]:
    """Classify changed repo-relative paths against locked-core groups A / B / C (AI_HANDOFF §5)."""
    gruplar: dict[str, list[str]] = {"A": [], "B": [], "C": []}
    for rel in sorted(set(paths_list)):
        low = rel.replace("\\", "/").lower()
        if low in _KILITLI_A:
            gruplar["A"].append(rel)
        elif low in _KILITLI_B or low.startswith(_KILITLI_B_ONEK):
            gruplar["B"].append(rel)
        elif low == "core/brain.py" or (low.startswith("core/brain_") and low.endswith(".py")
                                        and "/" not in low[len("core/"):]):
            gruplar["C"].append(rel)
    return {k: v for k, v in gruplar.items() if v}


# ---------------------------------------------------------------- secret scan
def _gizli_dosya_adi(rel: str) -> bool:
    low = rel.replace("\\", "/").lower()
    if low in _GIZLI_TAM_YOL or gsnap._gizli_ad(low):
        return True
    segs = low.split("/")
    base = segs[-1]
    if base in _GIZLI_BASENAME_EK or base.endswith(_GIZLI_UZANTI_EK):
        return True
    return any(s == ".env" or s.startswith(".env.") for s in segs)


def _parola_degeri_gizli(line: str, pos: int) -> bool:
    """True when a `parola alanı` finding assigns a hardcoded non-placeholder literal (not `getpass()`, `None`, etc.)."""
    tail = line[pos:]
    m = re.search(r"([:=])\s*(.+)$", tail)
    if not m:
        return False
    sep, rhs = m.group(1), m.group(2).strip()
    if not rhs:
        return False
    mq = _STR_LIT_RE.match(rhs)
    if mq:
        prefix = rhs[:mq.start(1)].lower()
        q = mq.group(1)
        start = mq.end()
        end = rhs.find(q, start)
        val = (rhs[start:end] if end >= start else rhs[start:]).strip()
        if "f" in prefix and re.fullmatch(r"\{[^{}]+\}", val):
            return False
        return len(val) >= 6 and val.lower() not in _PAROLA_YOKSAY and not _SAHTE_YER_RE.fullmatch(val)
    val = rhs.split("#", 1)[0].strip().rstrip(",;)}]")
    if not val or "(" in val or "[" in val or val.startswith(("$", "{", "<")):
        return False
    if sep == "=" and _PY_ATTR_RE.fullmatch(val):
        return False
    min_len = 5 if "." in val else 6
    if len(val) < min_len:
        return False
    return val.lower() not in _PAROLA_YOKSAY and not _SAHTE_YER_RE.fullmatch(val)


def _decode_for_scan(raw: bytes) -> list[str]:
    """Decode `raw` as UTF-8 plus UTF-16LE/BE when a BOM or NUL-interleaved ASCII pattern is present."""
    texts = [raw.decode("utf-8", "replace")]
    if raw.startswith(b"\xff\xfe"):
        body = raw[2:]
        texts.append(body[:len(body) - (len(body) % 2)].decode("utf-16-le", "replace"))
    elif raw.startswith(b"\xfe\xff"):
        body = raw[2:]
        texts.append(body[:len(body) - (len(body) % 2)].decode("utf-16-be", "replace"))
    elif b"\x00" in raw and len(raw) >= 8:
        even_len = len(raw) - (len(raw) % 2)
        even_nul = raw[0:even_len:2].count(0)
        odd_nul = raw[1:even_len:2].count(0)
        half = even_len // 2
        if odd_nul >= 4 and odd_nul * 3 >= half:
            texts.append(raw[:even_len].decode("utf-16-le", "replace"))
        if even_nul >= 4 and even_nul * 3 >= half:
            texts.append(raw[:even_len].decode("utf-16-be", "replace"))
    return texts


def _gizli_ustveri_tara(text: str, where: str) -> list[dict]:
    """Scan metadata (`amac`, changed paths, rendered commit facts) with `secret_filter.findings`; any hit fails."""
    from core import secret_filter

    out: list[dict] = []
    for lineno, line in enumerate(str(text or "").splitlines(), 1):
        for kind, _pos in secret_filter.findings(line):
            out.append({"where": where, "line": lineno, "kind": kind})
    return out


def gizli_tara_degisen(files: dict[str, bytes]) -> list[dict]:
    """Secret scan over changed/added `{rel: raw_bytes}`: returns `[{where, line, kind}]` (never the secret text).
    Reuses `core.secret_filter` + `tools.secret_scan.KINDS` without ignore/fake exemptions, plus secret filenames,
    UTF-16 decoding, and hardcoded password literals."""
    from core import secret_filter
    from tools import secret_scan

    out: list[dict] = []
    for rel, raw in sorted(files.items()):
        if _gizli_dosya_adi(rel):
            out.append({"where": rel, "line": 0, "kind": "gizli dosya adı"})
            continue
        seen_hits: set[tuple[int, str]] = set()
        for text in _decode_for_scan(raw):
            for lineno, line in enumerate(text.splitlines(), 1):
                for kind, pos in secret_filter.findings(line):
                    if kind in secret_scan.KINDS or (kind == "parola alanı" and _parola_degeri_gizli(line, pos)):
                        key = (lineno, kind)
                        if key not in seen_hits:
                            seen_hits.add(key)
                            out.append({"where": rel, "line": lineno, "kind": kind})
    return out


# ---------------------------------------------------------------- git helpers
def _head_sha(repo: Path) -> str:
    sha = _git(repo, ["rev-parse", "--verify", "HEAD"]).stdout.decode("ascii", "replace").strip()
    if len(sha) != 40 or not all(c in "0123456789abcdef" for c in sha.lower()):
        raise OneriHatasi("HEAD özeti okunamadı")
    return sha


def _head_state(repo: Path, *, with_index: bool = False) -> tuple[str, str, Path | None]:
    """Read `(head_sha, branch_ref, index_path)` in a single `git rev-parse` spawn."""
    args: list[str] = []
    if with_index:
        args.extend(["--git-path", "index"])
    args.extend(["--revs-only", "HEAD^{commit}", "--symbolic-full-name", "HEAD"])
    lines = _git(repo, ["rev-parse", *args]).stdout.decode("utf-8", "replace").splitlines()
    pos = 0
    idx_path: Path | None = None
    if with_index:
        if not lines:
            raise OneriHatasi("indeks yolu okunamadı")
        p = Path(lines[0].strip())
        idx_path = p if p.is_absolute() else (repo / p).resolve()
        pos = 1
    if len(lines) <= pos:
        raise OneriHatasi("HEAD özeti okunamadı")
    sha = lines[pos].strip()
    if len(sha) != 40 or not all(c in "0123456789abcdef" for c in sha.lower()):
        raise OneriHatasi("HEAD özeti okunamadı")
    raw_branch = lines[pos + 1].strip() if len(lines) > pos + 1 else ""
    branch = raw_branch if raw_branch.startswith("refs/") else ""
    return sha, branch, idx_path


def _file_fingerprint(p: Path) -> tuple[bool, int, int, str]:
    if not p.exists():
        return (False, 0, 0, "")
    st = os.stat(p)
    return (True, st.st_size, st.st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())


def _ls_tree(repo: Path, rev: str) -> dict[str, tuple[str, str]]:
    res = _git(repo, ["ls-tree", "-r", "-z", rev])
    out: dict[str, tuple[str, str]] = {}
    for entry in res.stdout.split(b"\x00"):
        if not entry:
            continue
        meta, sep, path_b = entry.partition(b"\t")
        if not sep:
            continue
        parts = meta.decode("ascii", "replace").split(" ")
        if len(parts) < 3:
            continue
        out[path_b.decode("utf-8", "surrogateescape")] = (parts[0], parts[2])
    return out


def _cat_blobs(repo: Path, oids: list[str]) -> list[bytes]:
    if not oids:
        return []
    inp = ("\n".join(oids) + "\n").encode("ascii")
    data = _git(repo, ["cat-file", "--batch"], input_bytes=inp).stdout
    out: list[bytes] = []
    pos, n = 0, len(data)
    for oid in oids:
        nl = data.find(b"\n", pos)
        if nl < 0:
            raise OneriHatasi("git cat-file çıktısı eksik")
        parts = data[pos:nl].decode("ascii", "replace").split(" ")
        if len(parts) != 3 or parts[1] != "blob":
            raise OneriHatasi(f"HEAD nesnesi okunamadı: {oid[:12]}")
        size = int(parts[2])
        start = nl + 1
        end = start + size
        if end > n:
            raise OneriHatasi("git cat-file gövdesi eksik")
        out.append(data[start:end])
        pos = end + (1 if end < n and data[end:end + 1] == b"\n" else 0)
    return out


def _normalize_blob(raw: bytes) -> bytes:
    """Normalize CRLF -> LF in Python for non-binary blobs (`b'\\x00'` heuristic), avoiding git filters."""
    if b"\x00" not in raw[:8000]:
        return raw.replace(b"\r\n", b"\n")
    return raw


def _blob_oid(raw: bytes) -> str:
    """Compute the exact git SHA-1 blob OID of `_normalize_blob(raw)` in pure Python (identical to `--no-filters`)."""
    norm = _normalize_blob(raw)
    h = hashlib.sha1(usedforsecurity=False)
    h.update(f"blob {len(norm)}\x00".encode("ascii"))
    h.update(norm)
    return h.hexdigest()


def _hash_object(repo: Path, rel: str, raw: bytes, *, write: bool) -> str:
    args = ["hash-object"]
    if write:
        args.append("-w")
    args.extend(["--no-filters", "--stdin"])
    oid = _git(repo, args, input_bytes=_normalize_blob(raw)).stdout.decode("ascii", "replace").strip()
    if len(oid) != 40:
        raise OneriHatasi(f"nesne özeti üretilemedi: {rel}")
    return oid


def _hash_objects_write(repo: Path, items: list[tuple[str, bytes]], tmp_dir: Path) -> dict[str, str]:
    """Write normalized blobs to git's object store in minimal `hash-object -w --no-filters` spawns."""
    if not items:
        return {}
    if len(items) == 1:
        rel, raw = items[0]
        oid = _hash_object(repo, rel, raw, write=True)
        if oid != _blob_oid(raw):
            raise OneriHatasi(f"nesne özeti uyuşmadı: {rel}")
        return {rel: oid}
    out: dict[str, str] = {}
    blob_dir = tmp_dir / "blobs"
    blob_dir.mkdir(exist_ok=True)
    chunk = 64
    for start in range(0, len(items), chunk):
        batch = items[start:start + chunk]
        paths_arg: list[str] = []
        expected: list[str] = []
        for idx, (_rel, raw) in enumerate(batch):
            norm = _normalize_blob(raw)
            f = blob_dir / f"b_{start + idx}"
            with open(f, "xb") as fh:
                fh.write(norm)
            paths_arg.append(str(f))
            expected.append(_blob_oid(raw))
        res = _git(repo, ["hash-object", "-w", "--no-filters", "--", *paths_arg])
        oids = [ln.strip() for ln in res.stdout.decode("ascii", "replace").splitlines() if ln.strip()]
        if len(oids) != len(batch) or any(len(o) != 40 for o in oids):
            raise OneriHatasi("toplu nesne özeti üretilemedi")
        for (rel, _raw), oid, exp in zip(batch, oids, expected):
            if oid != exp:
                raise OneriHatasi(f"nesne özeti uyuşmadı: {rel}")
            out[rel] = oid
    return out


def _diff_tree_check(repo: Path, base_head: str, tree_sha: str,
                     expected_paths: set[str] | None = None) -> str | None:
    """Verify the built tree introduces no forbidden modes (120000/160000), invalid/refused paths,
    or unexpected path changes (e.g. D/F conflict deletions)."""
    res = _git(repo, ["diff-tree", "-r", "--no-renames", "-z", base_head, tree_sha])
    toks = res.stdout.split(b"\x00")
    seen_paths: set[str] = set()
    i = 0
    while i + 1 < len(toks):
        meta = toks[i]
        if not meta:
            i += 1
            continue
        path = toks[i + 1].decode("utf-8", "surrogateescape")
        i += 2
        seen_paths.add(path)
        parts = meta.lstrip(b":").decode("ascii", "replace").split(" ")
        if len(parts) >= 2 and (parts[0] in _YASAK_MOD or parts[1] in _YASAK_MOD):
            return f"yasaklı git modu ({parts[0]}/{parts[1]}): {path}"
        try:
            _strict_rel_path(path)
        except ValueError as e:
            return str(e)
        neden = yasak_yol_mu(path)
        if neden:
            return f"{neden}: {path}"
    if expected_paths is not None and seen_paths != expected_paths:
        extra = sorted(seen_paths - expected_paths)
        missing = sorted(expected_paths - seen_paths)
        return f"beklenmeyen ağaç farkı (fazla={extra[:5]}, eksik={missing[:5]})"
    return None


def _ref_exists(repo: Path, ref: str) -> bool:
    return _git(repo, ["show-ref", "--verify", "--quiet", ref], check=False).returncode == 0


# ---------------------------------------------------------------- static ruff
def _ruff_config(repo: Path) -> Path | None:
    for cand in (repo / "pyproject.toml", REPO_ROOT / "pyproject.toml"):
        if cand.is_file():
            return cand
    return None


def _ruff_tara(py_files: dict[str, bytes], repo: Path) -> dict:
    """Static ruff check (`--no-cache`, main repo config or `--isolated`) on copies of already-read `.py` bytes
    written to a private temp dir outside Gelistirme (no TOCTOU on `agac/`, no import/exec)."""
    if not py_files:
        return {"durum": "atlandi", "bulgular": [], "ozet": "değişen .py dosyası yok"}
    cfg = _ruff_config(repo)
    tmp_dir = Path(tempfile.mkdtemp(prefix="lucy_ruff_"))
    try:
        abs_files: list[str] = []
        for rel in sorted(py_files):
            dst = tmp_dir.joinpath(*rel.split("/"))
            dst.parent.mkdir(parents=True, exist_ok=True)
            with open(dst, "xb") as fh:
                fh.write(_normalize_blob(py_files[rel]))
            abs_files.append(str(dst))
        argv = [sys.executable, "-m", "ruff", "check", "--no-cache", "--output-format", "concise"]
        if cfg is not None:
            argv.extend(["--config", str(cfg)])
        else:
            argv.append("--isolated")
        argv.append("--")
        argv.extend(abs_files)
        try:
            res = _run_proc(argv, cwd=tmp_dir, env=_clean_env(for_ruff=True), timeout=RUFF_TIMEOUT_SN)
        except OneriHatasi as e:
            return {"durum": "hata", "bulgular": [], "ozet": str(e)}
        prefixes = {
            str(tmp_dir).replace("\\", "/").rstrip("/").lower() + "/",
            os.path.realpath(str(tmp_dir)).replace("\\", "/").rstrip("/").lower() + "/",
        }
        raw_out = res.stdout.decode("utf-8", "replace")
        raw_err = res.stderr.decode("utf-8", "replace").strip()
        if res.returncode == 0:
            return {"durum": "temiz", "bulgular": [], "ozet": f"temiz ({len(py_files)} .py dosyası)"}
        if res.returncode == 1:
            lines: list[str] = []
            total = 0
            for ln in raw_out.splitlines():
                s = ln.strip()
                if not s or s.startswith("Found ") or s.startswith("[*]"):
                    continue
                s_norm = s.replace("\\", "/")
                s_low = s_norm.lower()
                for pref in prefixes:
                    if s_low.startswith(pref):
                        s = s_norm[len(pref):]
                        break
                else:
                    s = s_norm
                if len(lines) < _RUFF_MAX_LINES and total + len(s) <= _RUFF_MAX_CHARS:
                    lines.append(s)
                    total += len(s) + 1
            return {"durum": "bulgu", "bulgular": lines, "ozet": f"{len(lines)} bulgu"}
        return {"durum": "hata", "bulgular": [], "ozet": f"ruff çalıştırılamadı: {raw_err[:160] or f'kod {res.returncode}'}"}
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ---------------------------------------------------------------- durum / agac helpers
def _durum_oku(dal: Path) -> dict:
    f = dal / _DURUM_DOSYA
    if gpaths.is_link(f) or gpaths._hardlinked(str(f)):
        raise BaglantiVar("öneri durum dosyası bir bağlantı veya sabit bağlantı")
    if not f.is_file():
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _durum_yaz(dal: Path, data: dict) -> None:
    if gpaths.is_link(dal) or not dal.is_dir():
        raise BaglantiVar("öneri klasörü geçersiz veya bağlantı")
    f = dal / _DURUM_DOSYA
    if gpaths.is_link(f) or gpaths._hardlinked(str(f)):
        raise BaglantiVar("öneri durum dosyası bir bağlantı veya sabit bağlantı")
    tmp = dal / f".{_DURUM_DOSYA}.{uuid.uuid4().hex}.tmp"
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    try:
        with open(tmp, "x", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
        if gpaths.is_link(f) or gpaths._hardlinked(str(f)):
            raise BaglantiVar("öneri durum dosyası bir bağlantı veya sabit bağlantı")
        os.replace(tmp, f)
    except BaseException:
        try:
            if os.path.lexists(tmp):
                os.unlink(tmp)
        except OSError:
            _log("warning", f"geçici durum dosyası silinemedi: {tmp.name}")
        raise


def _note_path_dogrula(note_path: Path, r: Path, *, must_not_exist: bool = True) -> None:
    inceleme_dir = r / "inceleme"
    if (gpaths.is_link(inceleme_dir) or not gpaths.inside(inceleme_dir, r)
            or gpaths.is_link(note_path) or gpaths._hardlinked(str(note_path))
            or not gpaths.inside(note_path, inceleme_dir)):
        raise BaglantiVar("inceleme notu yolu bağlantı, sabit bağlantı veya alan dışı")
    if must_not_exist and os.path.lexists(note_path):
        raise BaglantiVar("inceleme notu zaten var")


def _dosya_listesi_dogrula(dosyalar: list[str]) -> list[str]:
    if not isinstance(dosyalar, (list, tuple)):
        raise ValueError("dosyalar bir liste olmalı")
    wanted: list[str] = []
    seen: set[str] = set()
    for raw in dosyalar:
        rel = _strict_rel_path(raw)
        neden = yasak_yol_mu(rel)
        if neden:
            raise OneriReddedildi(f"yasaklı yol dışa aktarılamaz ({neden}): {rel}")
        if rel not in seen:
            seen.add(rel)
            wanted.append(rel)
    if len(wanted) > DOSYA_MAX:
        raise OneriHatasi(f"çok fazla dosya istendi (en çok {DOSYA_MAX})")
    return wanted


def _agac_ekle(agac: Path, repo: Path, head_tree: dict[str, tuple[str, str]], head_lower: dict[str, str],
               dosyalar: list[str]) -> tuple[list[str], list[str]]:
    """Validate and export `dosyalar` from HEAD objects (LF) into `agac`. Never overwrites existing files."""
    wanted = _dosya_listesi_dogrula(dosyalar)
    for rel in wanted:
        if rel not in head_tree:
            low = rel.lower()
            if low in head_lower:
                raise OneriReddedildi(f"yolun büyük/küçük harfi HEAD ile uyuşmuyor: {rel}")
            raise OneriHatasi(f"HEAD'de böyle bir dosya yok: {rel}")
        mode, _oid = head_tree[rel]
        if mode in _YASAK_MOD or mode not in ("100644", "100755"):
            raise OneriReddedildi(f"sembolik bağ veya alt modül dışa aktarılamaz ({mode}): {rel}")
    mevcut: list[str] = []
    to_export: list[tuple[str, str]] = []
    for rel in wanted:
        dst = agac.joinpath(*rel.split("/"))
        if os.path.lexists(dst):
            if gpaths.is_link(dst) or gpaths._hardlinked(str(dst)) or not gpaths.inside(dst, agac):
                raise BaglantiVar(f"öneri ağacında bağlantı var: {rel}")
            mevcut.append(rel)
        else:
            to_export.append((rel, head_tree[rel][1]))
    blobs = _cat_blobs(repo, [oid for _rel, oid in to_export])
    toplam = 0
    eklenen: list[str] = []
    for (rel, _oid), raw in zip(to_export, blobs):
        toplam += len(raw)
        if toplam > BOYUT_MAX:
            raise OneriHatasi(f"dışa aktarılan dosyalar çok büyük (en çok {BOYUT_MAX // (1024 * 1024)} MB)")
        cur = agac
        parts = rel.split("/")
        for seg in parts[:-1]:
            cur = cur / seg
            if gpaths.is_link(cur):
                raise BaglantiVar(f"öneri ağacında bağlantı var: {rel}")
            cur.mkdir(exist_ok=True)
            if gpaths.is_link(cur) or not gpaths.inside(cur, agac):
                raise BaglantiVar(f"öneri ağacında bağlantı var: {rel}")
        dst = cur / parts[-1]
        if gpaths.is_link(dst) or gpaths._hardlinked(str(dst)) or not gpaths.inside(dst, agac):
            raise BaglantiVar(f"öneri ağacında bağlantı var: {rel}")
        try:
            with open(dst, "xb") as f:
                f.write(raw)
        except FileExistsError:
            raise BaglantiVar(f"öneri ağacında beklenmeyen dosya/bağlantı: {rel}") from None
        eklenen.append(rel)
    return eklenen, mevcut


def _supheli(slug: str, neden: str) -> None:
    from core.gelistirme import registry

    try:
        registry.oneri_durum(slug, "supheli", neden=neden)
    except GecisHatasi:
        return
    _log("warning", f"cekirdek_onerisi {slug} supheli işaretlendi: {neden}")


def _agac_tara(agac: Path) -> list[tuple[str, str, int]]:
    """Walk `agac` without following links. Refuses name-surrogate links, hard links, special files and refused
    directory names (`.git`, `.githooks`, `.claude`, `.vscode`). Returns sorted `(rel_posix, abspath, size)`."""
    if gpaths.is_link(agac):
        raise BaglantiVar("öneri ağacı bir bağlantı")
    if not agac.is_dir():
        raise OneriHatasi("öneri ağacı bulunamadı")
    out: list[tuple[str, str, int]] = []
    toplam = 0
    stack = [""]
    while stack:
        rel = stack.pop()
        with os.scandir(os.path.join(str(agac), rel) if rel else str(agac)) as it:
            for e in it:
                r = f"{rel}/{e.name}" if rel else e.name
                st = os.lstat(e.path)
                if gpaths._st_is_link(st):
                    raise BaglantiVar(f"öneri ağacında bağlantı/reparse noktası var: {r}")
                if _stat.S_ISDIR(st.st_mode):
                    if e.name in _ATLA_DIZIN:
                        continue
                    neden = yasak_yol_mu(r)
                    if neden:
                        raise OneriReddedildi(f"yasaklı klasör ({neden}): {r}")
                    stack.append(r)
                    continue
                if not _stat.S_ISREG(st.st_mode):
                    raise BaglantiVar(f"öneri ağacında düzenli olmayan dosya var: {r}")
                if st.st_nlink > 1:
                    raise BaglantiVar(f"öneri ağacında sabit bağlantılı dosya var: {r}")
                toplam += st.st_size
                out.append((r, e.path, st.st_size))
                if len(out) > DOSYA_MAX:
                    raise OneriHatasi(f"öneri ağacında çok fazla dosya var (en çok {DOSYA_MAX})")
                if toplam > BOYUT_MAX:
                    raise OneriHatasi(f"öneri ağacı çok büyük (en çok {BOYUT_MAX // (1024 * 1024)} MB)")
    out.sort()
    return out


# ---------------------------------------------------------------- facts + note
def _olgular_metni(slug: str, amac: str, ref: str, base_head: str, eklenen: list[str], degisen: list[str],
                   silinen: list[str], kilitli: dict[str, list[str]], ruff_sonuc: dict) -> str:
    amac_tek = " ".join(str(amac or "").split())[:200]
    satirlar = [
        f"lucy-oneri({slug}): {amac_tek}",
        "",
        f"Oneri: {slug}",
        f"Ref: {ref}",
        f"Taban HEAD: {base_head}",
        f"Degisen dosyalar ({len(eklenen) + len(degisen) + len(silinen)}):",
    ]
    for p in eklenen:
        satirlar.append(f"- A {p}")
    for p in degisen:
        satirlar.append(f"- M {p}")
    for p in silinen:
        satirlar.append(f"- D {p}")
    if kilitli:
        parca = " | ".join(f"{g}: {', '.join(fs)}" for g, fs in sorted(kilitli.items()))
        satirlar.append(f"Kilitli cekirdek: {parca}")
    else:
        satirlar.append("Kilitli cekirdek: yok")
    satirlar.append("Gizli bilgi taramasi: temiz")
    satirlar.append(f"Ruff: {ruff_sonuc.get('ozet', '-')}")
    for b in ruff_sonuc.get("bulgular") or []:
        satirlar.append(f"  {b}")
    return "\n".join(satirlar) + "\n"


def _not_metni(olgular: str, commit_sha: str, slug: str, ref: str, base_head: str) -> str:
    short_ref = ref.removeprefix("refs/heads/")
    komutlar = _INCELEME_KOMUTLARI.format(base_head=base_head, ref=ref, short_ref=short_ref, slug=slug)
    return (
        f"# Çekirdek önerisi: {slug}\n\n"
        f"Commit: `{commit_sha}`\n\n"
        "## Commit olguları (değişmez kopya)\n\n"
        "```text\n"
        f"{olgular}"
        "```\n\n"
        f"{komutlar}"
    )


def inceleme_dogrula(slug: str, *, repo: Path | str | None = None) -> bool:
    """Verify the review note still carries an exact copy of the immutable commit message facts."""
    from core.gelistirme import registry

    gelistirme.gsec_kontrol(real=gpaths._real_mode())
    gpaths.check_slug(slug)
    row = registry.oneri(slug)
    if row is None or not row.get("commit"):
        return False
    r = gpaths.root()
    if r is None:
        return False
    note = gpaths.inceleme_file(slug)
    if (not note.is_file() or gpaths.is_link(note) or gpaths._hardlinked(str(note))
            or not gpaths.inside(note, r / "inceleme")):
        return False
    repo_p = _repo_coz(repo)
    msg = _git(repo_p, ["log", "-1", "--format=%B", row["commit"]]).stdout.decode("utf-8", "replace")
    return msg.strip() in note.read_text(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------- public API
def baslat(slug: str, amac: str, dosyalar: list[str] | None = None, *, repo: Path | str | None = None) -> dict:
    """Start a CORE proposal: export named tracked files from HEAD objects (LF) to `dallar/<slug>/agac/`."""
    from core.gelistirme import registry

    gelistirme.gsec_kontrol(real=gpaths._real_mode())
    gpaths.check_slug(slug)
    amac_s = " ".join(str(amac or "").split())[:_AMAC_MAX]
    if not amac_s:
        raise ValueError("öneri amacı boş olamaz")
    amac_bulgu = _gizli_ustveri_tara(amac_s, "amac")
    if amac_bulgu:
        raise gsnap._gizli_hata(amac_bulgu)
    wanted = _dosya_listesi_dogrula(list(dosyalar or []))
    repo_p = _repo_coz(repo)
    with _LOCK:
        if registry.oneri(slug) is not None:
            raise GecisHatasi(f"bu öneri adı kullanılmış: {slug}")
        r = gpaths.ensure_layout()
        dallar_dir = r / "dallar"
        dal = gpaths.dal_dir(slug)
        if gpaths.is_link(dal.parent) or gpaths.is_link(dal) or not gpaths.inside(dal, dallar_dir):
            raise BaglantiVar("öneri klasörü bir bağlantı veya alan dışı")
        if dal.exists():
            raise GecisHatasi(f"öneri klasörü zaten var: {slug}")
        base_head = _head_sha(repo_p)
        head_tree = _ls_tree(repo_p, base_head) if wanted else {}
        head_lower = {p.lower(): p for p in head_tree}
        agac = dal / "agac"
        dal.mkdir(parents=False, exist_ok=False)
        try:
            if gpaths.is_link(dal) or not gpaths.inside(dal, dallar_dir):
                raise BaglantiVar("öneri klasörü geliştirme alanının dışında")
            agac.mkdir(parents=False, exist_ok=False)
            if gpaths.is_link(agac) or not gpaths.inside(agac, dallar_dir):
                raise BaglantiVar("öneri ağacı geliştirme alanının dışında")
            eklenen, _mevcut = _agac_ekle(agac, repo_p, head_tree, head_lower, wanted)
            _durum_yaz(dal, {"slug": slug, "amac": amac_s, "base_head": base_head, "exported": eklenen})
            registry.oneri_ekle(slug, amac=amac_s)
        except BaseException:
            try:
                gsnap.sil(dal, dallar_dir)
            except (OSError, GelistirmeHatasi):
                _log("warning", f"yarım öneri klasörü temizlenemedi: {slug}")
            raise
    _log("info", f"cekirdek_onerisi baslat: {slug} ({len(eklenen)} dosya, head={base_head[:12]})")
    return {"slug": slug, "agac": str(agac), "base_head": base_head, "dosyalar": eklenen, "durum": "hazirlaniyor"}


def ekle(slug: str, dosyalar: list[str], *, repo: Path | str | None = None) -> dict:
    """Export additional tracked files from HEAD objects (LF) into an in-progress proposal's `agac/`."""
    from core.gelistirme import registry

    gelistirme.gsec_kontrol(real=gpaths._real_mode())
    gpaths.check_slug(slug)
    if not isinstance(dosyalar, (list, tuple)) or not dosyalar:
        raise ValueError("eklenecek dosya listesi boş olamaz")
    wanted = _dosya_listesi_dogrula(list(dosyalar))
    repo_p = _repo_coz(repo)
    with _LOCK:
        row = registry.oneri(slug)
        if row is None:
            raise GecisHatasi(f"öneri yok: {slug}")
        if row["durum"] != "hazirlaniyor":
            raise GecisHatasi(f"öneri eklemeye kapalı (durum: {row['durum']})")
        r = gpaths.require_root()
        dallar_dir = r / "dallar"
        dal = gpaths.dal_dir(slug)
        agac = dal / "agac"
        if (gpaths.is_link(dal.parent) or gpaths.is_link(dal) or gpaths.is_link(agac)
                or not gpaths.inside(dal, dallar_dir) or not gpaths.inside(agac, dallar_dir)
                or not agac.is_dir()):
            raise BaglantiVar("öneri ağacı geçersiz ya da bağlantı")
        durum = _durum_oku(dal)
        base_head = _head_sha(repo_p)
        head_tree = _ls_tree(repo_p, base_head)
        head_lower = {p.lower(): p for p in head_tree}
        eklenen, mevcut = _agac_ekle(agac, repo_p, head_tree, head_lower, wanted)
        eski = list(durum.get("exported") or [])
        for rel in eklenen:
            if rel not in eski:
                eski.append(rel)
        durum.update({"slug": slug, "amac": row.get("amac", ""), "base_head": base_head, "exported": eski})
        _durum_yaz(dal, durum)
    _log("info", f"cekirdek_onerisi ekle: {slug} (+{len(eklenen)} dosya)")
    return {"slug": slug, "agac": str(agac), "eklenen": eklenen, "mevcut": mevcut}


def bitir(slug: str, *, silinecek: list[str] | None = None, repo: Path | str | None = None,
          tarih: str | None = None) -> dict:
    """Validate proposal changes, scan for secrets, run static ruff, build a plumbing commit on a create-only
    `refs/heads/lucy-oneri/<yyyymmdd>-<slug>` ref, verify real HEAD/branch/index unchanged, write review note."""
    from core.gelistirme import registry

    gelistirme.gsec_kontrol(real=gpaths._real_mode())
    gpaths.check_slug(slug)
    date_str = str(tarih) if tarih is not None else time.strftime("%Y%m%d")
    if not _TARIH_RE.fullmatch(date_str):
        raise ValueError(f"geçersiz tarih: {date_str!r}")
    repo_p = _repo_coz(repo)

    with _LOCK:
        row = registry.oneri(slug)
        if row is None:
            raise GecisHatasi(f"öneri yok: {slug}")
        if row["durum"] != "hazirlaniyor":
            raise GecisHatasi(f"öneri bitirilemez (durum: {row['durum']})")
        r = gpaths.require_root()
        dallar_dir = r / "dallar"
        dal = gpaths.dal_dir(slug)
        agac = dal / "agac"
        if (gpaths.is_link(dal.parent) or gpaths.is_link(dal) or gpaths.is_link(agac)
                or not gpaths.inside(dal, dallar_dir) or not gpaths.inside(agac, dallar_dir)):
            _supheli(slug, "öneri klasörü bir bağlantı veya alan dışı")
            raise BaglantiVar("öneri klasörü bir bağlantı veya geliştirme alanının dışında")
        if not agac.is_dir():
            raise OneriHatasi("öneri ağacı bulunamadı")

        note_path = gpaths.inceleme_file(slug)
        try:
            _note_path_dogrula(note_path, r)
            durum = _durum_oku(dal)
        except BaglantiVar as e:
            _supheli(slug, str(e))
            raise

        amac_val = str(row.get("amac") or "")
        amac_bulgu = _gizli_ustveri_tara(amac_val, "amac")
        if not amac_bulgu and durum.get("amac"):
            amac_bulgu = _gizli_ustveri_tara(str(durum.get("amac") or ""), "amac")
        if amac_bulgu:
            _supheli(slug, "öneri amacında gizli bilgi bulundu")
            raise gsnap._gizli_hata(amac_bulgu)

        # 1) Walk agac (no symlinks/junctions/hardlinks/refused dirs)
        try:
            entries = _agac_tara(agac)
        except (BaglantiVar, OneriReddedildi) as e:
            _supheli(slug, str(e))
            raise

        # 2) Pre-validate paths before touching git
        clean_sil: list[str] = []
        for raw in (silinecek or []):
            neden = yasak_yol_mu(str(raw))
            if neden:
                msg = f"yasaklı yol silinemez ({neden}): {raw}"
                _supheli(slug, msg)
                raise OneriReddedildi(msg)
            try:
                clean_sil.append(_strict_rel_path(str(raw)))
            except ValueError as e:
                _supheli(slug, str(e))
                raise OneriReddedildi(str(e)) from None

        for rel, ap, _size in entries:
            if not gpaths.inside(ap, agac):
                msg = f"öneri ağacı dışına taşan dosya: {rel}"
                _supheli(slug, msg)
                raise BaglantiVar(msg)
            neden = yasak_yol_mu(rel)
            if neden:
                msg = f"yasaklı yol değiştirilemez ({neden}): {rel}"
                _supheli(slug, msg)
                raise OneriReddedildi(msg)
            try:
                _strict_rel_path(rel)
            except ValueError as e:
                _supheli(slug, str(e))
                raise OneriReddedildi(str(e)) from None

        head_before, branch_before, idx_path = _head_state(repo_p, with_index=True)
        if idx_path is None:
            raise OneriHatasi("indeks yolu okunamadı")
        idx_before = _file_fingerprint(idx_path)

        head_tree = _ls_tree(repo_p, head_before)
        head_lower = {p.lower(): p for p in head_tree}
        head_dir_lower = _head_dir_map(head_tree)
        exported = [p for p in (durum.get("exported") or []) if isinstance(p, str) and p in head_tree]

        explicit_del: set[str] = set()
        for rel in clean_sil:
            if rel not in head_tree and rel.lower() in head_lower:
                msg = f"yolun büyük/küçük harfi HEAD ile uyuşmuyor: {rel}"
                _supheli(slug, msg)
                raise OneriReddedildi(msg)
            if rel in head_tree and head_tree[rel][0] in _YASAK_MOD:
                msg = f"sembolik bağ veya alt modül silinemez ({head_tree[rel][0]}): {rel}"
                _supheli(slug, msg)
                raise OneriReddedildi(msg)
            if rel in head_tree:
                explicit_del.add(rel)

        # 3) Inspect files in agac & compute diff vs HEAD blobs (without writing objects yet!)
        present_rels: set[str] = set()
        seen_files_lower: set[str] = set()
        seen_dirs_lower: dict[str, str] = {}
        added: dict[str, tuple[bytes, str]] = {}
        modified: dict[str, tuple[bytes, str]] = {}
        for rel, ap, _size in entries:
            rel_low = rel.lower()
            if rel_low in seen_files_lower:
                msg = f"öneri içinde büyük/küçük harf çakışması var: {rel}"
                _supheli(slug, msg)
                raise OneriReddedildi(msg)
            seen_files_lower.add(rel_low)
            for pref in _dir_prefixes(rel):
                pref_low = pref.lower()
                if pref_low in seen_dirs_lower and seen_dirs_lower[pref_low] != pref:
                    msg = f"öneri içinde klasör büyük/küçük harf çakışması var: {rel}"
                    _supheli(slug, msg)
                    raise OneriReddedildi(msg)
                seen_dirs_lower.setdefault(pref_low, pref)
            if rel not in head_tree:
                if rel_low in head_lower:
                    msg = f"HEAD ile yalnız büyük/küçük harf farkı var (case-variant): {rel}"
                    _supheli(slug, msg)
                    raise OneriReddedildi(msg)
                if rel_low in head_dir_lower:
                    msg = f"dosya/klasör çakışması (HEAD'de klasör var): {rel}"
                    _supheli(slug, msg)
                    raise OneriReddedildi(msg)
                for pref in _dir_prefixes(rel):
                    pref_low = pref.lower()
                    if pref_low in head_lower:
                        msg = f"dosya/klasör çakışması (HEAD'de dosya var): {rel}"
                        _supheli(slug, msg)
                        raise OneriReddedildi(msg)
                    if pref_low in head_dir_lower and head_dir_lower[pref_low] != pref:
                        msg = f"klasörün büyük/küçük harfi HEAD ile uyuşmuyor (case-variant): {rel}"
                        _supheli(slug, msg)
                        raise OneriReddedildi(msg)
            elif head_tree[rel][0] in _YASAK_MOD:
                msg = f"sembolik bağ veya alt modül değiştirilemez ({head_tree[rel][0]}): {rel}"
                _supheli(slug, msg)
                raise OneriReddedildi(msg)
            present_rels.add(rel)
            if rel in explicit_del:
                continue
            try:
                with gsnap.guvenli_ac(ap) as f:
                    raw = f.read()
            except BaglantiVar as e:
                _supheli(slug, f"{e}: {rel}")
                raise
            if rel not in head_tree:
                added[rel] = (raw, "100644")
            else:
                oid = _blob_oid(raw)
                if oid != head_tree[rel][1]:
                    mode = "100755" if head_tree[rel][0] == "100755" else "100644"
                    modified[rel] = (raw, mode)

        deleted_set = explicit_del | {p for p in exported if p not in present_rels and p in head_tree}
        for rel in sorted(deleted_set):
            neden = yasak_yol_mu(rel)
            if neden:
                msg = f"yasaklı yol silinemez ({neden}): {rel}"
                _supheli(slug, msg)
                raise OneriReddedildi(msg)
            if head_tree[rel][0] in _YASAK_MOD:
                msg = f"sembolik bağ veya alt modül silinemez ({head_tree[rel][0]}): {rel}"
                _supheli(slug, msg)
                raise OneriReddedildi(msg)

        eklenen_ad = sorted(added)
        degisen_ad = sorted(modified)
        silinen_ad = sorted(deleted_set)
        tum_degisen = eklenen_ad + degisen_ad + silinen_ad
        if not tum_degisen:
            raise OneriHatasi("HEAD'e göre değişen dosya yok; önce öneri ağacında değişiklik yap")

        # 4) Secret scan over changed/added content and changed path names BEFORE writing any git object
        degisen_icerik = {rel: raw for rel, (raw, _m) in (*added.items(), *modified.items())}
        bulgular = gizli_tara_degisen(degisen_icerik)
        for rel in tum_degisen:
            bulgular.extend(_gizli_ustveri_tara(rel, "dosya_yolu"))
        if bulgular:
            _supheli(slug, "öneride gizli bilgi bulundu")
            raise gsnap._gizli_hata(bulgular)

        # 5) Create-only ref pre-check
        ref = f"{REF_PREFIX}{date_str}-{slug}"
        if _ref_exists(repo_p, ref):
            raise OneriHatasi(f"öneri dalı zaten var ({ref}); yeni bir öneri adı seç")

        # 6) Locked-core detection + static ruff on in-memory changed .py bytes + scan rendered facts
        kilitli = kilitli_cekirdek(tum_degisen)
        py_files = {p: (added[p][0] if p in added else modified[p][0])
                    for p in (*eklenen_ad, *degisen_ad) if p.lower().endswith(".py")}
        ruff_sonuc = _ruff_tara(py_files, repo_p)
        olgular = _olgular_metni(slug, amac_val, ref, head_before, eklenen_ad, degisen_ad, silinen_ad,
                                 kilitli, ruff_sonuc)
        olgu_bulgu = _gizli_ustveri_tara(olgular, "commit_mesaji")
        if olgu_bulgu:
            _supheli(slug, "commit olgularında gizli bilgi bulundu")
            raise gsnap._gizli_hata(olgu_bulgu)

        # 7) Git plumbing build in a temp GIT_INDEX_FILE (outside .git)
        tmp_dir = Path(tempfile.mkdtemp(prefix="lucy_git_idx_"))
        tmp_index = tmp_dir / "index"
        idx_env = {"GIT_INDEX_FILE": str(tmp_index)}
        try:
            _git(repo_p, ["read-tree", head_before], extra_env=idx_env)
            write_items = [(rel, added[rel][0] if rel in added else modified[rel][0])
                           for rel in (*eklenen_ad, *degisen_ad)]
            written_oids = _hash_objects_write(repo_p, write_items, tmp_dir)
            index_lines: list[bytes] = []
            for rel in (*eklenen_ad, *degisen_ad):
                mode = added[rel][1] if rel in added else modified[rel][1]
                index_lines.append(f"{mode} {written_oids[rel]}\t{rel}\x00".encode("utf-8"))
            for rel in silinen_ad:
                index_lines.append(f"0 {_ZERO_OID}\t{rel}\x00".encode("utf-8"))
            if index_lines:
                _git(repo_p, ["update-index", "-z", "--index-info"], extra_env=idx_env,
                     input_bytes=b"".join(index_lines))
            tree_sha = _git(repo_p, ["write-tree"], extra_env=idx_env).stdout.decode("ascii", "replace").strip()
            sorun = _diff_tree_check(repo_p, head_before, tree_sha, expected_paths=set(tum_degisen))
            if sorun:
                _supheli(slug, sorun)
                raise OneriReddedildi(sorun)
            commit_env = {
                "GIT_AUTHOR_NAME": "Lucy",
                "GIT_AUTHOR_EMAIL": "lucy@local.invalid",
                "GIT_COMMITTER_NAME": "Lucy",
                "GIT_COMMITTER_EMAIL": "lucy@local.invalid",
            }
            commit_sha = _git(repo_p, ["commit-tree", tree_sha, "-p", head_before], extra_env=commit_env,
                              input_bytes=olgular.encode("utf-8")).stdout.decode("ascii", "replace").strip()
            # Create-only ref update: fails if ref already exists (zero old OID)
            upd = _git(repo_p, ["update-ref", ref, commit_sha, _ZERO_OID], check=False)
            if upd.returncode != 0:
                raise OneriHatasi(f"öneri dalı oluşturulamadı (dal zaten var olabilir): {ref}")
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        # 8) Verify Eray's real HEAD, checked-out branch and index did not change + log
        head_after, branch_after, _ = _head_state(repo_p, with_index=False)
        idx_after = _file_fingerprint(idx_path)
        head_ok = head_after == head_before
        branch_ok = branch_after == branch_before
        idx_ok = idx_after == idx_before
        if head_ok and branch_ok and idx_ok:
            _log("info", f"cekirdek_onerisi {slug}: gerçek HEAD/dal/indeks değişmediği doğrulandı "
                         f"(head={head_after[:12]}, dal={branch_after or 'detached'})")
        else:
            _log("warning", f"cekirdek_onerisi {slug}: gerçek depo durumu işlem sırasında değişti "
                            f"(head_ok={head_ok}, branch_ok={branch_ok}, idx_ok={idx_ok})")

        # 9) Write review note (facts copy + CORE-constant commands) + update registry
        inceleme_dir = r / "inceleme"
        if gpaths.is_link(inceleme_dir) or not gpaths.inside(inceleme_dir, r):
            raise BaglantiVar("inceleme klasörü bağlantı veya alan dışı")
        inceleme_dir.mkdir(exist_ok=True)
        _note_path_dogrula(note_path, r)
        note_text = _not_metni(olgular, commit_sha, slug, ref, head_before)
        with open(note_path, "x", encoding="utf-8", newline="\n") as f:
            f.write(note_text)
        registry.oneri_durum(slug, "inceleme_bekliyor", ref=ref, commit=commit_sha, neden="")

    _log("info", f"cekirdek_onerisi bitir: {slug} -> {ref} ({commit_sha[:12]})")
    return {
        "slug": slug,
        "ref": ref,
        "commit": commit_sha,
        "base_head": head_before,
        "degisen": {"eklenen": eklenen_ad, "degisen": degisen_ad, "silinen": silinen_ad},
        "kilitli_cekirdek": kilitli,
        "ruff": ruff_sonuc,
        "not_yolu": str(note_path),
        "not_metni": note_text,
        "gercek_indeks_degismedi": idx_ok,
        "gercek_head_degismedi": head_ok,
        "gercek_dal_degismedi": branch_ok,
    }
