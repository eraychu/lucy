"""Tool self-registration package (`arac_kaydi`, spec docs/archive/plans-2026-11/superpowers/specs/2026-11-22-arac-kaydi-design.md).

`kayit.py` is the registry; every other module here is a domain declaration file with a module-level `ARACLAR` tuple
of `kayit.Arac`. Declaration files import only `core.arac.kayit`, `__future__` and the stdlib at top level; executors
import their implementation lazily (no import cycles with `core.brain*` / `core.redline`).
"""
