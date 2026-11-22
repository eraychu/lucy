"""Step 6 self-improvement (ADR-056): Lucy's own extensions and CORE proposals.

Modules (S0): `paths` (pinned root, layout, containment, tree hash), `manifest` (manifest.yaml v1), `registry`
(SQLite authority for extensions, versions, snapshots, jobs and CORE proposals). Later tasks add the sandbox,
runner, promotion and the CORE proposal branch.

Execution rule (§1.7): nothing under the Gelistirme root is ever executed outside `sandbox_win.spawn`.
G-SEC: in Lucy's own process nothing here creates folders or runs anything unless `autonomy.enabled()`
(`gsec_kontrol`); tests and tools work on per-process temp roots only.
"""
from __future__ import annotations


class GelistirmeHatasi(Exception):
    """Base error of the self-improvement layer (message is Lucy-facing Turkish)."""


class KokYok(GelistirmeHatasi):
    """The Gelistirme / backup root is unusable (not Lucy's, under OneDrive or a known folder, a planted link)."""


class GsecKapali(GelistirmeHatasi):
    """G-SEC: self-improvement is off in Lucy's process (`autonomy.enabled()` is false)."""


class ManifestHatasi(GelistirmeHatasi, ValueError):
    """manifest.yaml does not match schema v1."""


class GecisHatasi(GelistirmeHatasi):
    """A registry state transition or precondition was refused."""


class BaglantiVar(GelistirmeHatasi):
    """A junction / symlink (name-surrogate reparse point) sits inside a tree CORE was asked to hash or copy."""


def gercek_mod() -> bool:
    """Lucy's own process (real data), never a test script."""
    from core import data_paths

    return data_paths.real_data() and not data_paths.under_tests()


def gsec_kontrol(real: bool | None = None) -> None:
    """Raise `GsecKapali` in Lucy's real process unless `autonomy.enabled()`. Non-Lucy processes (tests, eval
    tools) pass: their roots are per-process temp dirs (`paths.root`)."""
    if not (gercek_mod() if real is None else real):
        return
    try:
        from core.mind import autonomy

        acik = bool(autonomy.enabled())
    except (ImportError, AttributeError, KeyError, ValueError):
        acik = False
    if not acik:
        raise GsecKapali("kendini geliştirme şu an kapalı (G-SEC)")
