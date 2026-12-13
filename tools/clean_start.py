"""Clean start before Eray's untouched week (2026-11-29; Eray approved: "denemeler, kırgınlıklar, istekler silinebilir",
old junk to the Recycle Bin). Run ONLY with Lucy stopped.

    python tools/clean_start.py            # dry run (default): lists what would change, changes nothing
    python tools/clean_start.py --apply    # backs everything up first, then applies

What it does (idempotent: a second run finds nothing):
- data/mood.json: test-caused feelings go — open grievances, recent causes (appraisals), mood axes, sulk and
  "ukde"/"kurcalama" traces, the mood history; the relationship stays (affinity, bond, Eray's tone ring, his last
  contact, turns).
- data/will.json: the stale recurring wishes (archive / "bir şey üretmek" / the note file / leg swinging) in every
  state.
- data/missions: her own missions about those wishes (cut M63/M64 and the finished / failed / dropped copies) move
  into the backup folder (out of the mission store). Eray's missions are never touched.
- memory/gist_tail.jsonl: lines labelled as said to the test driver (`test: true`) — only reliably identifiable test
  turns. Conversation DB and tanıma impressions: test turns cannot be told apart reliably, so they are LEFT (listed).
- Her own space (%LOCALAPPDATA%\\Lucy): the duplicate archive scripts (`Lucy Arşivi/*.py`), the
  `Lucy Eserleri/Lucy - bir şey üretmek …` folders and the 4 old wish pages in `Lucy Defteri` are MOVED TO THE
  RECYCLE BIN (never deleted permanently; nothing outside her own space).
Backup: `backups/clean-start-<YYYY-MM-DD>/` (copies of every file it changes or moves, before the change).
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import sys
import time
from ctypes import wintypes
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
GIST = BASE / "memory" / "gist_tail.jsonl"
LUCY = Path(os.environ.get("LOCALAPPDATA", "")) / "Lucy"

STALE = ("müzik ve görsel arşivini düzenlemek", "bir şey üretmek", "lucy eserleri\" klasörüne bugünle ilgili küçük",
         "lucy eserleri klasörüne bugünle ilgili küçük", "bir not dosyası eklemek", "pencere kenarında oturup bacak sallamak")
STALE_PAGES = ("bir not dosyası eklemek.md", "bir şey üretmek.md", "müzik ve görsel arşivini düzenlemek.md",
               "Lucy Eserleri klasörüne bugünle ilgili küçük bir not dosyası.md")
MOOD_KEEP = ("affinity", "bond_seen", "eray_ts", "turns", "tone", "leave_notice_at", "schema")


def _fold(s: object) -> str:
    return " ".join(str(s or "").replace("«", "\"").replace("»", "\"").split()).casefold()


def _stale(text: object) -> bool:
    t = _fold(text).strip("\"' ")
    return any(t.startswith(_fold(x)) or _fold(x) in t for x in STALE)


def _read_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(p: Path, d) -> None:
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def _inside_lucy(p: Path) -> bool:
    try:
        p.resolve().relative_to(LUCY.resolve())
        return LUCY.is_dir()
    except (ValueError, OSError):
        return False


def recycle(p: Path) -> bool:
    """Move to the Windows Recycle Bin (send2trash if installed, else SHFileOperationW with FOF_ALLOWUNDO)."""
    if not _inside_lucy(p):
        raise ValueError(f"refusing outside her own space: {p}")
    try:
        from send2trash import send2trash  # type: ignore

        send2trash(str(p))
        return True
    except ImportError:
        pass

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    fo_delete, allow_undo, no_confirm, silent, no_ui = 3, 0x40, 0x10, 0x04, 0x400
    op = SHFILEOPSTRUCTW(None, fo_delete, str(p.resolve()) + "\0", None, allow_undo | no_confirm | silent | no_ui,
                         False, None, None)
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.fAnyOperationsAborted


# ---------------------------------------------------------------- the plan
def plan() -> dict:
    out: dict = {"mood": [], "will": [], "missions": [], "gist": [], "space": [], "left": []}
    mood = _read_json(DATA / "mood.json")
    if isinstance(mood, dict):
        for g in mood.get("grievances") or []:
            out["mood"].append(f"kırgınlık: {g.get('kind')} — {str(g.get('cause'))[:80]}")
        if mood.get("appraisals"):
            out["mood"].append(f"{len(mood['appraisals'])} duygu nedeni kaydı (appraisals)")
        for k in ("axes", "valence", "patience", "kus", "kus_hal", "ukde_izi", "kurcalama_izi", "history",
                  "last_trigger", "short_streak"):
            if k in mood and mood[k] not in (None, [], {}, "", 0):
                out["mood"].append(f"sıfırlanacak: {k}")
    will = _read_json(DATA / "will.json")
    if isinstance(will, dict):
        for r in will.get("istekler") or []:
            if isinstance(r, dict) and _stale(r.get("metin")):
                out["will"].append(f"{r.get('id')} [{r.get('durum')}, {r.get('kaynak')}] {str(r.get('metin'))[:70]}")
    for f in sorted(list((DATA / "missions").glob("*.json")) + list((DATA / "missions" / "done").glob("*.json"))):
        d = _read_json(f)
        if not isinstance(d, dict):
            continue
        if (d.get("yetki") or {}).get("kaynak") == "lucy_hedefi" and (_stale(d.get("goal")) or
                                                                      d.get("phase") in ("yarıda_kaldı", "duraklatıldı")):
            out["missions"].append(f"{d.get('id')} [{d.get('phase')}] {str(d.get('goal'))[:70]} — {f.relative_to(BASE)}")
    if GIST.exists():
        n = 0
        for ln in GIST.read_text(encoding="utf-8").splitlines():
            try:
                if json.loads(ln).get("test") is True:
                    n += 1
            except ValueError:
                continue
        if n:
            out["gist"].append(f"{n} test-sürücüsü satırı (test: true)")
    out["left"].append("memory/jarvis.db sohbet kayıtları: test turları güvenilir biçimde ayrılamıyor (etiketli 0) — dokunulmadı")
    out["left"].append("data/acquaintance.json + rapport izlenimleri: hangisinin testten doğduğu güvenilir değil — dokunulmadı")
    if LUCY.is_dir():
        arsiv = LUCY / "Lucy Arşivi"
        for p in sorted(arsiv.glob("*.py")) if arsiv.is_dir() else []:
            out["space"].append(str(p.relative_to(LUCY)))
        eser = LUCY / "Lucy Eserleri"
        for p in sorted(eser.iterdir()) if eser.is_dir() else []:
            if p.is_dir() and p.name.startswith("Lucy - bir şey üretmek"):
                n = sum(len(fs) for _, _, fs in os.walk(p))
                out["space"].append(f"{p.relative_to(LUCY)} ({n} dosya)")
        defter = LUCY / "Lucy Defteri"
        for name in STALE_PAGES:
            if (defter / name).exists():
                out["space"].append(str((defter / name).relative_to(LUCY)))
        for p in sorted(arsiv.glob("*.md")) if arsiv.is_dir() else []:
            out["left"].append(f"{p.relative_to(LUCY)} (not / envanter metni; bırakıldı)")
    return out


# ---------------------------------------------------------------- apply
def apply(day: str) -> dict:
    bk = BASE / "backups" / f"clean-start-{day}"
    bk.mkdir(parents=True, exist_ok=True)
    done: dict = {"backup": str(bk.relative_to(BASE)), "mood": 0, "will": 0, "missions": 0, "gist": 0, "space": 0}
    mood_p = DATA / "mood.json"
    mood = _read_json(mood_p)
    if isinstance(mood, dict):
        shutil.copy2(mood_p, bk / "mood.json")
        kept = {k: mood[k] for k in MOOD_KEEP if k in mood}
        if kept != mood:
            _write_json(mood_p, kept)
            done["mood"] = 1
    will_p = DATA / "will.json"
    will = _read_json(will_p)
    if isinstance(will, dict):
        shutil.copy2(will_p, bk / "will.json")
        rows = will.get("istekler") or []
        keep = [r for r in rows if not (isinstance(r, dict) and _stale(r.get("metin")))]
        if len(keep) != len(rows):
            will["istekler"] = keep
            _write_json(will_p, will)
            done["will"] = len(rows) - len(keep)
    (bk / "missions").mkdir(exist_ok=True)
    for f in list((DATA / "missions").glob("*.json")) + list((DATA / "missions" / "done").glob("*.json")):
        d = _read_json(f)
        if isinstance(d, dict) and (d.get("yetki") or {}).get("kaynak") == "lucy_hedefi" and (
                _stale(d.get("goal")) or d.get("phase") in ("yarıda_kaldı", "duraklatıldı")):
            shutil.move(str(f), str(bk / "missions" / f.name))
            done["missions"] += 1
    if GIST.exists():
        lines = GIST.read_text(encoding="utf-8").splitlines()
        keep_l = []
        for ln in lines:
            try:
                if json.loads(ln).get("test") is True:
                    continue
            except ValueError:
                pass
            keep_l.append(ln)
        if len(keep_l) != len(lines):
            shutil.copy2(GIST, bk / GIST.name)
            GIST.write_text("\n".join(keep_l) + ("\n" if keep_l else ""), encoding="utf-8")
            done["gist"] = len(lines) - len(keep_l)
    if LUCY.is_dir():
        targets = []
        arsiv = LUCY / "Lucy Arşivi"
        targets += sorted(arsiv.glob("*.py")) if arsiv.is_dir() else []
        eser = LUCY / "Lucy Eserleri"
        targets += [p for p in sorted(eser.iterdir()) if p.is_dir() and p.name.startswith("Lucy - bir şey üretmek")] \
            if eser.is_dir() else []
        targets += [LUCY / "Lucy Defteri" / n for n in STALE_PAGES if (LUCY / "Lucy Defteri" / n).exists()]
        for p in targets:
            dest = bk / "lucy_alani" / p.relative_to(LUCY)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if p.is_dir():
                shutil.copytree(p, dest, dirs_exist_ok=True)
            else:
                shutil.copy2(p, dest)
            if recycle(p):
                done["space"] += 1
    return done


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true", help="back up, then apply (Lucy must be stopped)")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    p = plan()
    for k, title in (("mood", "Duygu (data/mood.json)"), ("will", "İstekler (data/will.json)"),
                     ("missions", "Kendi görevleri (data/missions)"), ("gist", "Konuşma kuyruğu (memory/gist_tail.jsonl)"),
                     ("space", "Kendi alanı -> Geri Dönüşüm Kutusu"), ("left", "Dokunulmayanlar")):
        print(f"\n## {title}: {len(p[k])}")
        for x in p[k]:
            print(f"  - {x}")
    if not a.apply:
        print("\n(dry run — nothing changed; --apply with Lucy stopped)")
        return 0
    print("\nAPPLY:", json.dumps(apply(time.strftime("%Y-%m-%d")), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
