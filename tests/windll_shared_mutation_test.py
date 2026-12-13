"""Ratchet: nobody sets `.argtypes` / `.restype` on the PROCESS-WIDE `ctypes.windll.<dll>` function objects.

`ctypes.windll.user32.GetWindowRect` is one object for the whole process. A module that sets its `argtypes` to
`POINTER(wintypes.RECT)` makes every other module that passes its own (equivalent) `_RECT` fail with
`ctypes.ArgumentError` (tools/vision and tools/window_state broke this way for days). Each module must configure a
private `ctypes.WinDLL("user32", use_last_error=True)` instead. The allowlist is empty on purpose.

Flagged: an `argtypes`/`restype` assignment whose target is `windll.<dll>.<fn>.<attr>`, or `<name>.<fn>.<attr>` /
`<name>.<attr>` where `<name>` (or an alias of one of its functions) is bound to `windll.<dll>` in the same module.
Offline, static (AST), no Windows calls.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCAN_DIRS = ("core", "tools", "perception", "body", "mind", "voice", "soul")
SCAN_FILES = ("server.py", "run_jarvis3d.py", "main.py")
SKIP_PARTS = {".venv", "model", "logs", "node_modules", "backups", "data", "__pycache__", ".git", "tests"}
ALLOWLIST: set[str] = set()  # "relpath:lineno" entries; must stay empty

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _is_windll_dll(node, windll_names):
    """True for `ctypes.windll.<dll>` / `windll.<dll>` (the shared loader's DLL object)."""
    if not isinstance(node, ast.Attribute):
        return False
    base = node.value
    if isinstance(base, ast.Attribute) and base.attr == "windll":
        return True
    return isinstance(base, ast.Name) and base.id in windll_names


def _chain_root(node):
    """Root Name of an Attribute chain (`a.b.c.d` -> `a`) or None."""
    while isinstance(node, ast.Attribute):
        node = node.value
    return node.id if isinstance(node, ast.Name) else None


def _target_key(node):
    """Name/Attribute chain as a list (`self._u.Fn` -> ['self', '_u', 'Fn']) or None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return list(reversed(parts))
    return None


def _flatten(target):
    if isinstance(target, (ast.Tuple, ast.List)):
        for e in target.elts:
            yield from _flatten(e)
    else:
        yield target


def _pairs(node):
    """(target, value) pairs of an assignment; tuple targets are matched with tuple values element-wise."""
    if isinstance(node, ast.AnnAssign):
        if node.value is not None:
            yield node.target, node.value
        return
    for t in node.targets:
        if isinstance(t, (ast.Tuple, ast.List)) and isinstance(node.value, (ast.Tuple, ast.List)) \
                and len(t.elts) == len(node.value.elts):
            yield from zip(t.elts, node.value.elts)
        else:
            for leaf in _flatten(t):
                yield leaf, node.value


def _scope_nodes(scope):
    """Nodes inside `scope` without descending into nested function / class / lambda scopes."""
    stack = list(ast.iter_child_nodes(scope))
    while stack:
        n = stack.pop()
        yield n
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        stack.extend(ast.iter_child_nodes(n))


def _is_shared_value(value, windll_names, shared, attr_shared):
    if _is_windll_dll(value, windll_names):
        return True
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "getattr" and value.args:
        return _is_shared_value(value.args[0], windll_names, shared, attr_shared)   # getattr(u, "Fn")
    if isinstance(value, ast.Name):
        return value.id in shared
    if isinstance(value, ast.Attribute):
        key = _target_key(value)
        if not key:
            return False
        # `u.Fn` (alias of a function) / `self._u` / `self._u.Fn`
        return key[0] in shared or any(k in attr_shared for k in key[1:])
    return False


def scan_source(src: str):
    """Return [(lineno, text)] of argtypes/restype assignments on shared windll objects in one module."""
    tree = ast.parse(src)
    windll_names = set()   # names bound to `from ctypes import windll`
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "ctypes":
            for a in node.names:
                if a.name == "windll":
                    windll_names.add(a.asname or a.name)

    # attribute names (self._u) bound to windll.<dll> anywhere in the module: class-wide, not scope-bound
    attr_shared = set()
    for _ in range(2):
        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                for t, v in _pairs(node):
                    if isinstance(t, ast.Attribute) and _is_shared_value(v, windll_names, attr_shared, attr_shared):
                        attr_shared.add(t.attr)

    hits = []

    def visit(scope, inherited):
        shared = set(inherited)
        nodes = list(_scope_nodes(scope))
        for _ in range(2):  # a second pass resolves aliases of aliases
            for node in nodes:
                if isinstance(node, (ast.Assign, ast.AnnAssign)):
                    for t, v in _pairs(node):
                        if isinstance(t, ast.Name) and _is_shared_value(v, windll_names, shared, attr_shared):
                            shared.add(t.id)
        for node in nodes:
            if not isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                continue
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in (leaf for tt in targets for leaf in _flatten(tt)):
                if not (isinstance(t, ast.Attribute) and t.attr in ("argtypes", "restype", "errcheck")):
                    continue
                owner = t.value  # the function object (`<dll>.Fn`) or an alias of it
                key = _target_key(owner)
                hit = False
                if isinstance(owner, ast.Call):
                    hit = _is_shared_value(owner, windll_names, shared, attr_shared)   # getattr(u, fn).argtypes
                elif _is_windll_dll(owner, windll_names):
                    hit = True
                elif isinstance(owner, ast.Attribute) and _is_windll_dll(owner.value, windll_names):
                    hit = True  # windll.user32.Fn.argtypes
                elif key:
                    hit = key[0] in shared or any(k in attr_shared for k in key[1:])
                if hit:
                    hits.append((node.lineno, ast.unparse(t)))
        for node in nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                visit(node, shared)

    visit(tree, set())
    return hits


def scan_repo():
    out = []
    files = []
    for d in SCAN_DIRS:
        base = ROOT / d
        if base.is_dir():
            for p in base.rglob("*.py"):
                if not (set(p.relative_to(ROOT).parts) & SKIP_PARTS):
                    files.append(p)
    files += [ROOT / f for f in SCAN_FILES if (ROOT / f).is_file()]
    for p in sorted(files):
        try:
            src = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for lineno, text in scan_source(src):
            out.append((p.relative_to(ROOT).as_posix(), lineno, text))
    return out


def main():
    # the scanner itself: positives and negatives on synthetic modules
    check(scan_source("import ctypes\nctypes.windll.user32.GetWindowRect.argtypes = [1]\n"),
          "direct windll.user32.Fn.argtypes is flagged")
    check(scan_source("import ctypes\nu = ctypes.windll.user32\nu.IsWindow.restype = 1\n"),
          "alias bound to windll.<dll> is flagged")
    check(scan_source("from ctypes import windll\nk = windll.kernel32\nk.OpenProcess.restype = 1\n"),
          "`from ctypes import windll` form is flagged")
    check(scan_source("import ctypes\nclass A:\n    def __init__(self):\n        self._u = ctypes.windll.user32\n"
                      "        self._u.GetWindowRect.argtypes = [1]\n"),
          "attribute alias self._u is flagged")
    check(scan_source("import ctypes\nu = ctypes.windll.user32\nf = u.GetWindowRect\nf.argtypes = [1]\n"),
          "alias of a shared function is flagged")
    check(scan_source("import ctypes\ndef f():\n    u, g = ctypes.windll.user32, ctypes.windll.gdi32\n"
                      "    u.GetDC.restype, u.GetDC.argtypes = 1, [2]\n"),
          "tuple-unpacked bindings and tuple assignment targets are flagged")
    check(scan_source("import ctypes\nu = ctypes.windll.user32\nfor fn in ('A', 'B'):\n    getattr(u, fn).argtypes = [1]\n"),
          "getattr(<shared>, name).argtypes is flagged")
    check(scan_source("import ctypes\nu = ctypes.windll.user32\nf = getattr(u, 'A')\nf.restype = 1\n"),
          "alias via getattr is flagged")
    check(not scan_source("import ctypes\nu = ctypes.WinDLL('user32')\nfor fn in ('A', 'B'):\n    getattr(u, fn).argtypes = [1]\n"),
          "getattr on a private WinDLL is not flagged")
    check(not scan_source("import ctypes\ndef a():\n    u = ctypes.windll.user32\n    u.IsWindow(1)\n"
                          "def b():\n    u = ctypes.WinDLL('user32')\n    u.GetWindowRect.argtypes = [1]\n"),
          "same name bound to a private WinDLL in another function is not flagged")
    check(not scan_source("import ctypes\nu = ctypes.WinDLL('user32', use_last_error=True)\n"
                          "u.GetWindowRect.argtypes = [1]\nu.GetWindowRect.restype = 1\n"),
          "private WinDLL instance is not flagged")
    check(not scan_source("import ctypes\nu = ctypes.windll.user32\nu.IsWindow(1)\nx = u.IsWindow(2)\n"),
          "plain calls through the shared object are not flagged")

    # the repo
    hits = [h for h in scan_repo() if f"{h[0]}:{h[1]}" not in ALLOWLIST]
    check(not ALLOWLIST, "allowlist stays empty")
    detail = "\n".join(f"  {f}:{ln}  {t}" for f, ln, t in hits)
    check(not hits, f"argtypes/restype set on a process-wide windll function (use a private ctypes.WinDLL):\n{detail}")
    print(f"windll_shared_mutation_test: OK ({PASS} checks)")


if __name__ == "__main__":
    main()
