"""Lucy's day digest: a factual, model-free read of what she actually did with a day.

Why: we measured proxies (test counts) and missed her lived day (dead life engine, blind screen capture, one goal
restarted 25 times). This reads the logs/data she already writes and answers, in one glance: did she stay up, what
happened with Eray, what did she do on her own, what did it cost, and what looks wrong.

Pure reader: no model call, no writes (the caller stores Eray's rating). Missing files are normal (section reports
`veri: false` or empty). Output: `build_digest()` -> JSON-able dict; `render_text()` -> readable Turkish text.

Log formats relied on (fragile; each is parsed in one place below):
- logs/system.log*   `[YYYY-MM-DD HH:MM:SS.mmm] [LEVEL] [tag] message` (+ unstamped continuation lines)
- logs/jarvis.log*   `YYYY-MM-DD HH:MM:SS | LEVEL | thread | message` (`ERAY (SES) > ...`, `LUCY > ...`)
- logs/canlilik_<date>.jsonl   life-engine events (`kind` karar/say/degerlendirme), epoch `t`
- logs/metrics.jsonl  one row per turn (`ts`, `mesaj`, `toplam` seconds)
- data/usage.json     `days[date]` usage/cost counters
- data/missions/(done/)*.json  mission store (`yetki.kaynak` eray_istegi | lucy_hedefi)
- logs/self_loop.jsonl  her life loop's journal (one row per wake moment; `cagri` = a fresh look, `karar`,
  `sonuc`); the older `self_loop_shadow.jsonl` is read too when present
- logs/launcher.jsonl  the launcher guard's trace (exit code, uptime, verdict, back-off) -> crashes / restarts
- logs/brain_fallback.jsonl  backup-brain periods (Claude unreachable -> free model); data/lucy_runs.json (her runs)
- logs/state_periods.jsonl  microphone-off and sleep periods; data/eray_marks.jsonl  Eray's marks on her lines
Usage: python tools/day_digest.py [--date YYYY-MM-DD | --son24] [--text | --markdown] [--write [--backfill]]
`--write` stores the English-headed record `logs/gun_ozeti/<date>.md` (the week-review file; records only).
"""
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import json
import os
import re
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

_SYS_RE = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)(?:\.\d+)?\] \[(\w+)\] \[([^\]]+)\] (.*)$")
_JAR_RE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) \| (\w+)\s*\| (.*?) \| (.*)$")
_LLM_RE = re.compile(r"^llm (\S+?)#(\d+) (\S+) (\S+) ([\d.]+)s ok=(True|False)")
_ERAY_RE = re.compile(r"^ERAY(?: \((\w+)\))? > (.*)$")
_LUCY_RE = re.compile(r"^LUCY > (.*)$")
_UNPROMPTED = (
    (re.compile(r"^\[LAF ATTI\] (.*)$"), "laf attı"),
    (re.compile(r"^\[İZLEME\] (.*)$"), "izleme"),
    (re.compile(r"^kendiliğinden yorum: (.*)$"), "yorum"),
    (re.compile(r"^\[ÖNERİ\] (.*)$"), "öneri"),
)
_FAIL_WORDS = re.compile(r"yapamadım|yapamadim|başaramadım|basaramadim", re.IGNORECASE)
_TERMINAL = ("tamamlandı", "başarısız", "vazgeçildi")
_OWN_FOLDERS = ("Lucy Günlüğü", "Lucy Eserleri", "Lucy Arşivi", "Lucy Notları", "Lucy Defteri")
_TUR_TR = {"soyle": "konuşma", "jest": "jest", "git": "yürüme", "izle": "birlikte izleme", "is": "kendi işi",
           "not": "defter", "hic": "hiçbir şey"}
_BLIND_GAP = 120      # capture errors closer than this (s) belong to one blind period
_BLIND_WARN = 600     # a blind period longer than this (s) is flagged
_SLOW_TURN = 30.0     # a turn slower than this (s) is flagged
_LIFE_GAP = 1800      # no fresh look of her life loop for this long inside one session is flagged


# ---------------------------------------------------------------- window / helpers
def _epoch(s: str) -> float:
    return time.mktime(time.strptime(s, "%Y-%m-%d %H:%M:%S"))


def _hm(t: float, multi: bool = False) -> str:
    return time.strftime("%d.%m %H:%M" if multi else "%H:%M", time.localtime(t))


def _clip(s: str, n: int) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _median(xs):
    return round(statistics.median(xs), 2) if xs else None


def make_window(date: str | None, now: float | None = None):
    """-> (start, end, dates, label). date: None/''/'bugun' = today, '24h'/'son24' = last 24 h, else YYYY-MM-DD."""
    now = now or time.time()
    d = (date or "").strip().lower()
    if d in ("24h", "son24"):
        start, end = now - 86400, now
        label = "son 24 saat"
    else:
        day = dt.date.fromtimestamp(now) if d in ("", "bugun", "bugün", "today") else dt.date.fromisoformat(d)
        start = time.mktime(day.timetuple())
        end = time.mktime((day + dt.timedelta(days=1)).timetuple())
        label = day.isoformat()
    dates, cur = [], dt.date.fromtimestamp(start)
    while time.mktime(cur.timetuple()) < min(end, now + 1):
        dates.append(cur.isoformat())
        cur += dt.timedelta(days=1)
    return start, end, dates, label


class _Ctx:
    def __init__(self, root: Path, start: float, end: float, dates: list[str], own_root: Path | None, now: float):
        self.root, self.start, self.end, self.dates, self.now = root, start, end, dates, now
        self.logs, self.data = root / "logs", root / "data"
        self.multi = len(dates) > 1
        self.own_root = own_root
        self.sys = self._read_sys()
        self.jar = self._read_jar()
        self.events = self._read_events()
        self.metrics = self._read_metrics()
        self.sys_t = [x[0] for x in self.sys]

    def inwin(self, t: float) -> bool:
        return self.start <= t < self.end

    def _files(self, base: str) -> list[Path]:
        out = []
        for p in sorted(self.logs.glob(base + "*")):
            try:
                if p.is_file() and p.stat().st_mtime >= self.start - 60:
                    out.append(p)
            except OSError:
                continue
        return out

    def _lines(self, base: str):
        for p in self._files(base):
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    yield from fh
            except OSError:
                continue

    def _read_sys(self):
        rows, last = [], None
        for ln in self._lines("system.log"):
            ln = ln.rstrip("\n")
            m = _SYS_RE.match(ln)
            if m:
                try:
                    t = _epoch(m.group(1))
                except ValueError:
                    continue
                last = t if self.inwin(t) else None
                if last is not None:
                    rows.append((t, m.group(2), m.group(3), m.group(4)))
            elif last is not None and "Traceback (most recent call last)" in ln:
                rows.append((last, "TRACE", "traceback", ln.strip()))
        rows.sort(key=lambda r: r[0])
        return rows

    def _read_jar(self):
        rows = []
        for ln in self._lines("jarvis.log"):
            m = _JAR_RE.match(ln.rstrip("\n"))
            if not m:
                continue
            try:
                t = _epoch(m.group(1))
            except ValueError:
                continue
            if self.inwin(t):
                rows.append((t, m.group(2), m.group(3), m.group(4)))
        rows.sort(key=lambda r: r[0])
        return rows

    def _read_events(self):
        rows = []
        for d in self.dates:
            p = self.logs / f"canlilik_{d}.jsonl"
            if not p.is_file():
                continue
            try:
                for ln in open(p, encoding="utf-8", errors="replace"):
                    try:
                        j = json.loads(ln)
                    except ValueError:
                        continue
                    if isinstance(j, dict) and isinstance(j.get("t"), (int, float)) and self.inwin(j["t"]):
                        rows.append(j)
            except OSError:
                continue
        rows.sort(key=lambda j: j["t"])
        return rows

    def _read_metrics(self):
        rows, p = [], self.logs / "metrics.jsonl"
        if not p.is_file():
            return rows
        try:
            for ln in open(p, encoding="utf-8", errors="replace"):
                try:
                    j = json.loads(ln)
                    t = _epoch(str(j.get("ts")))
                except (ValueError, TypeError):
                    continue
                if self.inwin(t) and isinstance(j.get("toplam"), (int, float)):
                    rows.append((t, float(j["toplam"]), str(j.get("mesaj") or "")))
        except OSError:
            pass
        return rows


# ---------------------------------------------------------------- sections
def _ayakta(c: _Ctx, usage: dict) -> dict:
    out: dict = {"veri": bool(c.sys)}
    if not c.sys:
        return out
    starts = sorted(t for t, _, tag, msg in c.sys if tag == "jarvis" and msg.startswith("run_jarvis3d başlatıldı"))
    seg = sorted(set(starts))
    if not seg or c.sys_t[0] < seg[0]:
        seg = [c.sys_t[0]] + seg
    sessions = []
    for i, s in enumerate(seg):
        nxt = seg[i + 1] if i + 1 < len(seg) else float("inf")
        lo = bisect.bisect_left(c.sys_t, s)
        hi = bisect.bisect_left(c.sys_t, nxt)
        if hi > lo:
            sessions.append((s, c.sys_t[hi - 1]))
    c.sessions = sessions
    up = sum(b - a for a, b in sessions)
    out["calisma_sn"] = int(up)
    out["baslatma"] = len(starts)
    out["yeniden_baslatma"] = max(0, len(seg) - 1)
    out["kapanis_nedenleri"] = [
        {"saat": _hm(t, c.multi), "neden": _clip(msg.split(":", 1)[-1].strip(), 80)}
        for t, _, tag, msg in c.sys if tag == "lifecycle" and msg.startswith("kapanış istendi")][:8]
    errs = [r for r in c.sys if r[1] in ("ERROR", "CRITICAL")]
    out["hata_sayisi"] = len(errs)
    out["traceback"] = sum(1 for r in c.sys if r[1] == "TRACE")
    out["hatalar_top"] = [{"etiket": k, "adet": n} for k, n in Counter(r[2] for r in errs).most_common(3)]
    try:
        mt = (c.logs / "crash.log").stat().st_mtime
        out["crash_log_guncel"] = _hm(mt, c.multi) if c.inwin(mt) else None
    except OSError:
        out["crash_log_guncel"] = None
    # blind screen capture
    caps = [t for t, lv, tag, msg in c.sys if tag == "omni" and msg.startswith("yakalama hatası")]
    periods = []
    for t in caps:
        if periods and t - periods[-1][1] <= _BLIND_GAP:
            periods[-1][1] = t
            periods[-1][2] += 1
        else:
            periods.append([t, t, 1])
    out["kor_donemler"] = [{"bas": _hm(a, c.multi), "sn": int(b - a), "adet": n} for a, b, n in periods if b - a >= 60][:10]
    out["kor_en_uzun_sn"] = int(max((b - a for a, b, _ in periods), default=0))
    out["kor_toplam_sn"] = int(sum(b - a for a, b, _ in periods))
    out["anlasilamayan_soz"] = sum(1 for r in c.sys if r[2] == "anlama" and r[3].startswith("anlaşılamadı"))
    # models + budget fallback
    models: Counter = Counter()
    for d in c.dates:
        for k, v in ((usage.get(d) or {}).get("modeller") or {}).items():
            models[k] += int((v or {}).get("n", 0))
    out["model_kullanimi"] = dict(models.most_common(6))
    out["yedek_model_cagri"] = sum(n for k, n in models.items() if "claude" not in k.lower())
    out["butce_asimi"] = [_hm(t, c.multi) for t, _, tag, msg in c.sys if tag == "llm" and (
        "daily budget tripped" in msg or "daily soft budget passed" in msg)]
    # 2026-11-29 budget shape: past the soft daily budget she goes into economy mode (not cut off); the card says so.
    out["ekonomi_modu"] = [_hm(t, c.multi) for t, _, tag, msg in c.sys if tag == "llm" and "ECONOMY MODE" in msg]
    out["aylik_tavan"] = [_hm(t, c.multi) for t, _, tag, msg in c.sys if tag == "llm" and "monthly safety ceiling" in msg]
    out["dolar_sigortasi"] = [_hm(t, c.multi) for t, _, tag, msg in c.sys if tag == "llm" and "DOLLAR FUSE:" in msg]
    out["fiyatsiz_model"] = sorted({msg.split("UNPRICED MODEL: ", 1)[1].split(" ", 1)[0] for t, _, tag, msg in c.sys
                                    if tag == "llm" and "UNPRICED MODEL: " in msg})
    out["sunulan_model"] = sorted({msg.split("SERVED MODEL DIFFERS: ", 1)[1].split(";")[0][:90] for t, _, tag, msg in c.sys
                                   if tag == "llm" and "SERVED MODEL DIFFERS: " in msg})
    out["bakiye_hatasi"] = sorted({m.group(1) for _, _, tag, msg in c.sys if tag == "llm"
                                   for m in [re.match(r"(\w+)#\d+ hesap bakiyesi", msg)] if m})
    return out


def _unprompted(c: _Ctx) -> list[dict]:
    """Her unprompted lines (laf attı / izleme / yorum / öneri), merged across both logs; one text logged twice
    within a few seconds counts once, the same text at a different time is a repeat."""
    cand = []
    for t, _, tag, msg in c.jar + [(t, lv, tag, msg) for t, lv, tag, msg in c.sys if tag in ("stdout", "watch")]:
        for rx, kind in _UNPROMPTED:
            m = rx.match(msg)
            if m and m.group(1).strip():
                cand.append((t, kind, m.group(1).strip()))
                break
    cand.sort(key=lambda r: r[0])
    out: list[dict] = []
    for t, kind, text in cand:
        if any(o["_t"] >= t - 5 and o["metin"][:40] == text[:40] for o in out[-6:]):
            continue
        out.append({"_t": t, "saat": _hm(t, c.multi), "tur": kind, "metin": text})
    return out


def _seninle(c: _Ctx) -> dict:
    turns: Counter = Counter()
    fails = []
    for t, _, _, msg in c.jar:
        m = _ERAY_RE.match(msg)
        if m:
            turns[(m.group(1) or "diğer").lower()] += 1
            continue
        m = _LUCY_RE.match(msg)
        if m and _FAIL_WORDS.search(m.group(1)):
            fails.append({"saat": _hm(t, c.multi), "metin": _clip(m.group(1), 110)})
    out: dict = {
        "tur_toplam": sum(turns.values()), "tur_ses": turns.get("ses", 0), "tur_telefon": turns.get("telefon", 0),
        "tur_diger": sum(v for k, v in turns.items() if k not in ("ses", "telefon")),
        "hatali_tur": len(fails), "hatali_ornek": fails[:4],
    }
    secs = [m[1] for m in c.metrics]
    out["islenen_tur"] = len(secs)
    out["sure_medyan_sn"] = _median(secs)
    if c.metrics:
        w = max(c.metrics, key=lambda m: m[1])
        out["sure_en_kotu"] = {"sn": round(w[1], 1), "saat": _hm(w[0], c.multi), "mesaj": _clip(w[2], 70)}
    out["yavas_turlar"] = [{"sn": round(s, 1), "saat": _hm(t, c.multi), "mesaj": _clip(m, 70)}
                           for t, s, m in c.metrics if s > _SLOW_TURN][:5]
    lines = _unprompted(c)
    out["kendiliginden_sayi"] = len(lines)
    out["kendiliginden"] = [{k: v for k, v in x.items() if k != "_t"} for x in lines[:12]]
    texts = Counter(x["metin"][:60] for x in lines)
    out["tekrar_cumleler"] = [{"metin": k, "adet": n} for k, n in texts.items() if n >= 2][:5]
    out["ic_ses_sayi"] = sum(1 for _, _, _, msg in c.jar if msg.startswith("[İÇ SES]"))
    says = [e for e in c.events if e.get("kind") == "say"]
    out["say_olay"] = {"toplam": len(says), "kendiliginden": sum(1 for e in says if not e.get("reactive")),
                       "konusuldu": sum(1 for e in says if e.get("spoken"))}
    return out


def _load_missions(c: _Ctx) -> list[dict]:
    rows = []
    for sub in ("", "done"):
        d = c.data / "missions" / sub if sub else c.data / "missions"
        try:
            files = list(d.glob("*.json"))
        except OSError:
            continue
        for f in files:
            try:
                m = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(m, dict) and isinstance(m.get("created"), (int, float)):
                rows.append(m)
    rows.sort(key=lambda m: m["created"])
    return rows


def _in_scope(c: _Ctx, m: dict) -> bool:
    return c.inwin(m["created"]) or (m.get("phase") not in _TERMINAL and c.inwin(float(m.get("updated") or 0)))


def _own_files(c: _Ctx) -> list[dict]:
    root = c.own_root
    if root is None:
        la = os.environ.get("LOCALAPPDATA")
        root = Path(la) / "Lucy" if la else None
    out = []
    if root is None or not root.is_dir():
        return out
    for name in _OWN_FOLDERS:
        base = root / name
        if not base.is_dir():
            continue
        n = 0
        for dp, _, fns in os.walk(base):
            for fn in fns:
                n += 1
                if n > 3000:
                    break
                p = Path(dp) / fn
                try:
                    st = p.stat()
                except OSError:
                    continue
                if c.inwin(st.st_mtime):
                    out.append({"_t": st.st_mtime, "ad": str(p.relative_to(root)), "boyut": st.st_size,
                                "saat": _hm(st.st_mtime, c.multi)})
    out.sort(key=lambda r: r["_t"], reverse=True)
    return out


def _journal(c: _Ctx) -> list[dict]:
    """Her life loop's fresh looks inside the window (journal rows with `cagri`), oldest first."""
    out: list[dict] = []
    for name in ("self_loop_shadow.jsonl", "self_loop.jsonl.1", "self_loop.jsonl"):
        p = c.logs / name
        if not p.is_file():
            continue
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                for ln in fh:
                    try:
                        j = json.loads(ln)
                    except ValueError:
                        continue
                    t = j.get("t") if isinstance(j, dict) else None
                    if isinstance(t, (int, float)) and c.inwin(t) and j.get("cagri"):
                        out.append(j)
        except OSError:
            continue
    return sorted(out, key=lambda j: j["t"])


def _kendi(c: _Ctx, missions: list[dict]) -> dict:
    looks = _journal(c)
    by_tur: dict = {}
    for j in looks:
        k = j.get("karar") or {}
        d = by_tur.setdefault(_TUR_TR.get(k.get("tur"), str(k.get("tur") or "geçersiz")), Counter())
        d[str((j.get("sonuc") or {}).get("durum") or ("-" if k.get("tur") == "hic" else "yürütülmedi"))] += 1
    out: dict = {"karar_toplam": len(looks),
                 "kararlar": {k: dict(v) for k, v in sorted(by_tur.items(), key=lambda kv: -sum(kv[1].values()))}}
    out["maliyet_usd"] = round(sum(float(j.get("usd") or 0.0) for j in looks), 4)
    out["soyledikleri"] = [{"saat": _hm(j["t"], c.multi), "soz": _clip((j.get("karar") or {}).get("soz", ""), 150),
                            "sonuc": (j.get("sonuc") or {}).get("durum", "")}
                           for j in looks if (j.get("karar") or {}).get("tur") == "soyle"][:12]
    out["degerlendirme_sayi"] = sum(1 for e in c.events if e.get("kind") == "degerlendirme")
    goals = []
    for m in missions:
        if (m.get("yetki") or {}).get("kaynak") != "lucy_hedefi" or not _in_scope(c, m):
            continue
        ev = [str(x.get("detail")) for x in (m.get("evidence") or []) if isinstance(x, dict) and x.get("ok")
              and str(x.get("check", "")).startswith("file")][:2]
        goals.append({"id": m.get("id"), "saat": _hm(m["created"], c.multi), "hedef": _clip(m.get("goal", ""), 90),
                      "sonuc": m.get("phase"), "neden": _clip(_truthful(m, m.get("failure_reason")) or m.get("summary") or "", 110),
                      "kanit": ev})
    out["hedefler"] = goals
    out["hedef_baslayan"] = len(goals)
    out["hedef_biten"] = sum(1 for g in goals if g["sonuc"] == "tamamlandı")
    out["hedef_vazgecilen"] = sum(1 for g in goals if g["sonuc"] in ("vazgeçildi", "başarısız"))
    files = _own_files(c)
    out["dosya_sayi"] = len(files)
    out["dosyalar"] = [{k: v for k, v in f.items() if k != "_t"} for f in files[:15]]
    gb, seen = [], set()
    for t, _, _, msg in c.sys + c.jar:
        i = msg.find("geri_bakis:")
        if i < 0:
            continue
        txt = msg[i + len("geri_bakis:"):].strip()
        if txt[:50] not in seen:
            seen.add(txt[:50])
            gb.append({"saat": _hm(t, c.multi), "metin": _clip(txt, 260)})
    out["geri_bakis"] = gb[:6]
    # life-loop silence inside one session
    gaps, ts = [], [j["t"] for j in looks]
    for a, b in zip(ts, ts[1:]):
        if b - a > _LIFE_GAP and any(s <= a and b <= e2 for s, e2 in getattr(c, "sessions", [])):
            gaps.append({"bas": _hm(a, c.multi), "dk": int((b - a) / 60)})
    out["yasam_motoru_bosluk"] = gaps[:5]
    return out


_STOP_LINES: dict = {}


def _truthful(m: dict, reason) -> str:
    """The old bare "Eray durdurdu" label proves nothing (the arbiter used it too): resolve it from the log."""
    from core.task_engine import stop_reason

    if not _STOP_LINES:
        _STOP_LINES.update(stop_reason.log_lines() or {"": ""})
    return stop_reason.truthful(str(m.get("id") or ""), str(reason or ""), _STOP_LINES)


def _isler(c: _Ctx, missions: list[dict]) -> list[dict]:
    out = []
    for m in missions:
        if (m.get("yetki") or {}).get("kaynak") != "eray_istegi" or not _in_scope(c, m):
            continue
        ph = m.get("phase") or "?"
        out.append({"id": m.get("id"), "saat": _hm(m["created"], c.multi), "istek": _clip(m.get("goal", ""), 100),
                    "durum": ph if ph in _TERMINAL else "bekliyor (" + ph + ")",
                    "sure_sn": int(max(0, float(m.get("updated") or m["created"]) - m["created"])),
                    "neden": _clip(_truthful(m, m.get("failure_reason")), 140)})
    return out


def _maliyet(c: _Ctx, usage: dict) -> dict:
    out: dict = {"tam_gun": not c.multi}
    days = [usage.get(d) or {} for d in c.dates]
    out["veri"] = any(days)
    usd, model_usd, calls, tokens, prov = 0.0, Counter(), Counter(), Counter(), {}
    amac_usd: Counter = Counter()
    model_tok: dict = {}
    vision = merak = 0
    for d in days:
        mal = d.get("maliyet") or {}
        usd += float(mal.get("toplam_usd") or 0)
        for k, v in (mal.get("model") or {}).items():
            model_usd[k] += float(v)
        for k, v in (d.get("amaç_ayrım") or {}).items():
            amac_usd[k] += float((v or {}).get("usd") or 0)
        for k, v in (d.get("model_tokens") or {}).items():
            row = model_tok.setdefault(k, {"n": 0, "uncached": 0, "cache_write_5m": 0, "cache_write_1h": 0,
                                           "cache_read": 0, "out": 0})
            for col in row:
                row[col] += int((v or {}).get(col) or 0)
        for k, v in (d.get("amaç_çağrı") or {}).items():
            calls[k] += int(v)
        for k, v in (d.get("amaç") or {}).items():
            tokens[k] += int(v)
        for k, v in (d.get("çağrılar") or {}).items():
            p = prov.setdefault(k, [0, 0])
            p[0] += int((v or {}).get("n", 0))
            p[1] += int((v or {}).get("fail", 0))
        merak += int(((d.get("birimler") or {}).get("merak_bakis")) or 0)
    vision = calls.get("vision", 0)
    # 6i: which model carried the spoken paths (chat / live / yasam), calls and the span between first and last answer.
    voice: dict = {}
    for d in days:
        for pur, mods in (d.get("konusma_modeli") or {}).items():
            for mod, row in (mods or {}).items():
                r = voice.setdefault(pur, {}).setdefault(mod, {"n": 0, "ilk": None, "son": None})
                r["n"] += int((row or {}).get("n") or 0)
                ilk, son = (row or {}).get("ilk"), (row or {}).get("son")
                r["ilk"] = ilk if r["ilk"] is None else min(r["ilk"], ilk or r["ilk"])
                r["son"] = son if r["son"] is None else max(r["son"], son or r["son"])
    for mods in voice.values():
        for r in mods.values():
            r["dk"] = round(((r["son"] or 0) - (r["ilk"] or 0)) / 60) if r["ilk"] and r["son"] else 0
    out["konusma_modeli"] = voice
    # Where the money went: $ per purpose. The split is recorded per call; older days (or calls before the split
    # existed) show up as one honest "kayıt dışı" remainder instead of being hidden.
    out["usd_amac"] = {k: round(v, 3) for k, v in amac_usd.most_common() if v >= 0.0005}
    kalan = round(usd - sum(amac_usd.values()), 3)
    if kalan >= 0.01:
        out["usd_amac"]["kayıt dışı"] = kalan
    out.update(usd=round(usd, 3), usd_model={k: round(v, 3) for k, v in model_usd.most_common()},
               cagri_amac=dict(calls.most_common()), token_top3=[{"amac": k, "token": v} for k, v in tokens.most_common(3)],
               saglayici={k: {"n": n, "hata": f} for k, (n, f) in prov.items()}, vision_cagri=vision, merak_bakis=merak,
               model_token=model_tok)
    # per-purpose latency / failures from the debug call lines
    per: dict = {}
    for _, lv, tag, msg in c.sys:
        if tag != "llm":
            continue
        m = _LLM_RE.match(msg)
        if m:
            p = per.setdefault(m.group(4), {"n": 0, "hata": 0, "sn": []})
            p["n"] += 1
            p["hata"] += m.group(6) == "False"
            if m.group(6) == "True":
                p["sn"].append(float(m.group(5)))
    out["amac_istatistik"] = {k: {"n": v["n"], "hata": v["hata"], "medyan_sn": _median(v["sn"])} for k, v in per.items()}
    jd = per.get("kirmizi_cizgi") or {"n": 0, "sn": []}
    out["yargic"] = {"cagri": calls.get("kirmizi_cizgi", 0), "medyan_sn": _median(jd["sn"]),
                     "zaman_asimi": sum(1 for _, _, tag, msg in c.sys if tag == "kirmizi_cizgi" and "zaman aşımı" in msg)}
    return out


def _dikkat(c: _Ctx, d: dict) -> list[dict]:
    out: list[dict] = []

    def add(metin, seviye="uyari"):
        out.append({"seviye": seviye, "metin": metin})

    a, s, k, m = d["ayakta"], d["seninle"], d["kendi"], d["maliyet"]
    goals = Counter(re.sub(r"\s+", " ", g["hedef"]).strip()[:50] for g in k.get("hedefler", []))
    for g, n in goals.items():
        if n > 2:
            add(f"Aynı hedef {n} kez başlatıldı: «{g}»")
    stopped = sum(1 for g in k.get("hedefler", []) if g["neden"].startswith("Eray durdurdu"))
    if stopped >= 2:
        add(f"Eray kendi başına başladığı {stopped} işini durdurdu")
    if k.get("hedef_baslayan", 0) >= 3 and k.get("hedef_biten", 0) == 0:
        add(f"Kendi başladığı {k['hedef_baslayan']} işin hiçbiri tamamlanmadı")
    for r in s.get("tekrar_cumleler", []):
        add(f"Aynı cümle {r['adet']} kez söylendi: «{_clip(r['metin'], 70)}»")
    if a.get("kor_en_uzun_sn", 0) > _BLIND_WARN:
        add(f"Ekranı {a['kor_en_uzun_sn'] // 60} dakika göremedi (yakalama hatası); toplam {a['kor_toplam_sn'] // 60} dk")
    for pur, v in (m.get("amac_istatistik") or {}).items():
        if v["n"] >= 5 and v["hata"] / v["n"] > 0.3:
            add(f"«{pur}» çağrılarının %{round(100 * v['hata'] / v['n'])}'i başarısız ({v['hata']}/{v['n']})")
    eks = a.get("butce_asimi", [])   # one line however often the log repeated it (a restart re-logs it)
    for t in eks[:1]:
        try:
            hh = int(t[-5:-3])
        except ValueError:
            continue
        kez = f" (günde {len(eks)} kez kaydedildi)" if len(eks) > 1 else ""
        if hh < 12:
            add(f"Günlük bütçe öğleden önce ({t}) doldu; arka plan işleri yedek modele düştü{kez}")
        else:
            add(f"Günlük bütçe {t}'de doldu; arka plan işleri yedek modele düştü{kez}", "bilgi")
    if a.get("calisma_sn", 0) >= 7200 and s.get("kendiliginden_sayi", 0) == 0:
        add("Hiç kendiliğinden söz söylemedi (iki saatten uzun çalıştığı hâlde)")
    for tt in s.get("yavas_turlar", [])[:3]:
        add(f"{tt['sn']} sn süren tur ({tt['saat']}): «{tt['mesaj']}»")
    if a.get("yeniden_baslatma", 0) >= 3:
        add(f"{a['yeniden_baslatma']} kez yeniden başladı")
    kay = d.get("kayit") or {}
    if kay.get("cokme_sayi"):
        add(f"Başlatıcı {kay['cokme_sayi']} beklenmedik kapanış kaydetti (logs/launcher.jsonl)")
    for p in kay.get("yedek_beyin", []):
        add(f"Yedek beyin dönemi: {p['bas']}–{p['bit']} ({p['model']}): {p['neden']}", "bilgi")
    if a.get("traceback"):
        add(f"{a['traceback']} traceback kaydı, {a.get('hata_sayisi', 0)} ERROR satırı")
    for g in k.get("yasam_motoru_bosluk", []):
        add(f"Yaşam döngüsü {g['dk']} dk hiç bakmadı ({g['bas']}'den sonra) — süreç ayaktayken", "bilgi")
    if m.get("yargic", {}).get("zaman_asimi", 0) >= 3:
        add(f"Yargıç {m['yargic']['zaman_asimi']} kez zaman aşımına uğradı")
    for p in a.get("bakiye_hatasi", []):
        add(f"{p}: bakiye/ödeme hatası (HTTP 402)", "bilgi")
    if s.get("hatali_tur", 0):
        add(f"{s['hatali_tur']} turda «yapamadım» dedi", "bilgi")
    return out


# ---------------------------------------------------------------- week-review record (slice 6a)
def _jsonl(path: Path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                try:
                    j = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(j, dict):
                    yield j
    except OSError:
        return


def _periods(rows: list[dict], key: str, c: _Ctx) -> list[dict]:
    """[{bas, bit, sn, ayrinti}] clipped to the window from change rows `{t, key: bool}` (a period still open runs to
    now / the window end; one open at the window start counts from the window start)."""
    out, cur = [], None
    for j in sorted(rows, key=lambda r: r.get("t", 0)):
        t = float(j.get("t") or 0)
        if j.get(key):
            if cur is None:
                cur = (t, j)
        elif cur is not None:
            # a closing line marked `son_bilinmiyor` (core/state_periods.close_open): the run ended with no record of
            # when this period did -> the end stays unknown, it is not stretched to the window end
            out.append((cur[0], None if j.get("son_bilinmiyor") else t, cur[1]))
            cur = None
    if cur is not None:
        out.append((cur[0], min(c.end, c.now), cur[1]))
    res = []
    for a, b, j in out:
        if b is None:
            if c.start <= a < c.end:
                res.append({"bas": _hm(a, c.multi), "bit": None, "sn": None, "ayrinti": j})
            continue
        a2, b2 = max(a, c.start), min(b, c.end)
        if b2 > a2:
            res.append({"bas": _hm(a2, c.multi), "bit": _hm(b2, c.multi), "sn": int(b2 - a2), "ayrinti": j})
    return res


def _span(x: dict) -> str:
    """"09:00 to 10:00 (1 h)", or "09:00 to unknown (the run ended with no record of when it stopped)"."""
    if x.get("sn") is None:
        return f"{x['bas']} to unknown (the run ended with no record of when it stopped)"
    return f"{x['bas']} to {x['bit']} ({_dur(x['sn'])})"


def _kayit(c: _Ctx) -> dict:
    """Model-free facts the other sections do not carry: speech by path, launcher crashes, backup-brain periods, Eray's
    marks, microphone-off / sleep periods, her runs that ended without an end mark."""
    out: dict = {}
    # speech by path (the `say` events of the single speech path: intent family, reactive or not, actually spoken)
    paths: dict = {}
    for e in c.events:
        if e.get("kind") != "say":
            continue
        fam = str(e.get("intent") or "?").split(":")[0] or "?"
        row = paths.setdefault(fam, {"toplam": 0, "konusuldu": 0, "reaktif": 0})
        row["toplam"] += 1
        row["konusuldu"] += bool(e.get("spoken"))
        row["reaktif"] += bool(e.get("reactive"))
    out["konusma_yollari"] = dict(sorted(paths.items(), key=lambda kv: -kv[1]["toplam"]))
    out["lucy_cevap_satiri"] = sum(1 for _, _, _, msg in c.jar if _LUCY_RE.match(msg))
    # launcher trace
    exits = [j for j in _jsonl(c.logs / "launcher.jsonl") if isinstance(j.get("t"), (int, float)) and c.inwin(j["t"])]
    out["baslatici"] = [{"saat": _hm(j["t"], c.multi), "karar": j.get("verdict"), "kod": j.get("hex"),
                         "calisma_sn": j.get("uptime_sec"), "bekleme_sn": j.get("delay_sec"),
                         "neden": j.get("quit_reason", ""), "iz": [str(x)[:160] for x in (j.get("log_tail") or [])[-4:]]}
                        for j in exits]
    out["cokme_sayi"] = sum(1 for j in exits if j.get("verdict") in ("crash", "already_running_retry"))
    # runs without a clean end (killed / crashed / PC off), from her own run record
    runs = []
    try:
        d = json.loads((c.data / "lucy_runs.json").read_text(encoding="utf-8"))
        for k in d.get("kosular") or []:
            if isinstance(k, dict) and isinstance(k.get("baslangic"), (int, float)) and c.inwin(k["baslangic"]):
                runs.append({"saat": _hm(k["baslangic"], c.multi), "nasil": k.get("nasil") or "devam ediyor",
                             "bitis": _hm(k.get("bitis") or k.get("nabiz") or k["baslangic"], c.multi)})
    except (OSError, ValueError, AttributeError):
        pass
    out["acilislar"] = runs
    out["kesilen_acilis"] = sum(1 for r in runs if r["nasil"] == "kesildi")
    # backup brain periods
    fb = [j for j in _jsonl(c.logs / "brain_fallback.jsonl") if j.get("event") in ("enter", "leave")]
    rows = [{"t": j.get("t"), "on": j["event"] == "enter", "model": j.get("model"), "reason": j.get("reason", "")} for j in fb]
    out["yedek_beyin"] = [{"bas": p["bas"], "bit": p["bit"], "sn": p["sn"], "model": p["ayrinti"].get("model"),
                           "neden": p["ayrinti"].get("reason")} for p in _periods(rows, "on", c)]
    # microphone-off and sleep periods
    sp = list(_jsonl(c.logs / "state_periods.jsonl"))
    for kind, name in (("mic", "mikrofon_kapali"), ("sleep", "uyku"), ("mic_device", "mikrofon_cihaz_sorunu"),
                       ("net", "internet_yok")):   # (the last two: slice 6h, device trouble the switch did not cause / no network)
        out[name] = [{k: v for k, v in p.items() if k != "ayrinti"}
                     for p in _periods([j for j in sp if j.get("kind") == kind], "on", c)]
    # Eray's marks of the day
    out["isaretler"] = [{"saat": _hm(j["t"], c.multi), "isaret": j.get("isaret"), "soz": _clip(j.get("soz", ""), 140),
                         "not": _clip(j.get("not", ""), 100)}
                        for j in _jsonl(c.data / "eray_marks.jsonl")
                        if isinstance(j.get("t"), (int, float)) and c.inwin(j["t"])]
    return out


def render_markdown(d: dict) -> str:
    """The week-review record: English headings, facts only (her own words stay as she said them)."""
    a, s, k, m, r = d["ayakta"], d["seninle"], d["kendi"], d["maliyet"], d.get("kayit") or {}
    L: list[str] = [f"# Lucy day record: {d['tarih']}", "",
                    f"Window {d['pencere']['bas']} to {d['pencere']['bit']}; generated {d['uretildi']} from records only "
                    "(no model call).", ""]
    L += ["## Attention", ""]
    L += [f"- {x['metin']}" for x in d["dikkat"]] or ["- nothing stood out"]
    L += ["", "## Uptime, restarts and crashes", ""]
    if not a.get("veri"):
        L.append("- no system log for this window")
    else:
        L.append(f"- running {_dur(a['calisma_sn'])}; {a['baslatma']} starts, {a['yeniden_baslatma']} restarts, "
                 f"{a['hata_sayisi']} ERROR lines, {a['traceback']} tracebacks")
        L += [f"- shutdown requested {x['saat']}: {x['neden']}" for x in a["kapanis_nedenleri"][:8]]
        if a["kor_donemler"]:
            L.append("- screen blind: " + "; ".join(f"{x['bas']} ({x['sn'] // 60} min)" for x in a["kor_donemler"][:6]))
    L.append(f"- launcher: {r.get('cokme_sayi', 0)} unexpected exits; runs cut without an end mark: "
             f"{r.get('kesilen_acilis', 0)}")
    for x in (r.get("baslatici") or [])[:12]:
        L.append(f"  - {x['saat']} {x['karar']} code {x['kod']} after {x['calisma_sn']} s"
                 + (f", waited {x['bekleme_sn']:.0f} s" if x.get("bekleme_sn") else "")
                 + (f", asked to quit by: {x['neden']}" if x.get("neden") else ""))
        if x["karar"] == "crash":
            L += [f"      {ln}" for ln in x["iz"][-2:]]
    L += ["", "## Backup brain (Claude unreachable, free model)", ""]
    L += [f"- {x['bas']} to {x['bit']} ({_dur(x['sn'])}) on {x['model']}: {x['neden']}" for x in r.get("yedek_beyin", [])] \
        or ["- none: she stayed on Claude"]
    L += ["", "## Talk with Eray", "",
          f"- {s['tur_toplam']} turns (voice {s['tur_ses']}, phone {s['tur_telefon']}, other {s['tur_diger']}); "
          f"median {s['sure_medyan_sn']} s" + (f", worst {s['sure_en_kotu']['sn']} s at {s['sure_en_kotu']['saat']}"
                                                if s.get("sure_en_kotu") else ""),
          f"- her reply lines: {r.get('lucy_cevap_satiri', 0)}; turns where she said she could not: {s['hatali_tur']}"]
    L += ["", "## What she said, by path", ""]
    sp = r.get("konusma_yollari") or {}
    L += [f"- {fam}: {v['toplam']} (spoken aloud {v['konusuldu']}, in reaction to Eray {v['reaktif']})"
          for fam, v in sp.items()] or ["- no speech events recorded"]
    L.append(f"- unprompted lines: {s['kendiliginden_sayi']}, inner-voice notes: {s['ic_ses_sayi']}")
    for x in s["kendiliginden"][:10]:
        L.append(f"  - {x['saat']} [{x['tur']}] {_clip(x['metin'], 150)}")
    L += ["", "## What she did on her own", "",
          f"- {k['karar_toplam']} own looks (${k.get('maliyet_usd', 0)}): "
          + (", ".join(f"{t} {sum(v.values())}" for t, v in k["kararlar"].items()) or "none"),
          f"- own goals: {k['hedef_baslayan']} started, {k['hedef_biten']} finished, "
          f"{k['hedef_vazgecilen']} dropped or failed"]
    for g in k["hedefler"][:15]:
        L.append(f"  - {g['saat']} {g['id']} {g['sonuc']}: {_clip(g['hedef'], 80)}"
                 + (f" ({g['neden']})" if g["neden"] else ""))
    L.append(f"- files in her own space touched: {k['dosya_sayi']}")
    L += [f"  - {f['saat']} {f['ad']}" for f in k["dosyalar"][:10]]
    L += ["", "## Jobs for Eray", ""]
    L += [f"- {x['saat']} {x['id']} {x['durum']} ({_dur(x['sure_sn'])}): {_clip(x['istek'], 80)}"
          + (f" ({x['neden']})" if x["neden"] else "") for x in d["isler"]] or ["- none today"]
    L += ["", "## Model calls and cost by purpose", ""]
    if not m.get("veri"):
        L.append("- no usage record")
    else:
        L.append(f"- total ${m['usd']}" + (" (the day)" if m["tam_gun"] else " (covered days)")
                 + "; by model: " + (", ".join(f"{x} ${v}" for x, v in list(m["usd_model"].items())[:6]) or "none"))
        for mod, t in (m.get("model_token") or {}).items():
            L.append(f"  - tokens {mod} (console columns): uncached {t['uncached']} · cache write 5m {t['cache_write_5m']} · "
                     f"1h {t['cache_write_1h']} · cache read {t['cache_read']} · output {t['out']} ({t['n']} calls)")
        calls, usd = m.get("cagri_amac") or {}, m.get("usd_amac") or {}
        for pur in sorted(set(calls) | set(usd), key=lambda p: -float(usd.get(p, 0))):
            L.append(f"  - {pur}: {calls.get(pur, 0)} calls, ${usd.get(pur, 0)}")
        L.append(f"- judge: {m['yargic']['cagri']} calls, {m['yargic']['zaman_asimi']} timeouts; vision {m['vision_cagri']}")
        if a.get("ekonomi_modu"):
            L.append("- economy mode began at " + ", ".join(a["ekonomi_modu"][:3]))
        if a.get("dolar_sigortasi"):
            L.append("- DOLLAR fuse (background spend runaway) tripped at " + ", ".join(a["dolar_sigortasi"][:3]))
        if a.get("fiyatsiz_model"):
            L.append("- model(s) NOT in the price table, booked at the dearest Claude rate: " + ", ".join(a["fiyatsiz_model"]))
        if a.get("sunulan_model"):
            L.append("- the API answered with another model than asked (server-side fallback): " + "; ".join(a["sunulan_model"]))
    L += ["", "## Eray's marks", ""]
    L += [f"- {x['saat']} {x['isaret']}: {x['soz']}" + (f" (note: {x['not']})" if x["not"] else "")
          for x in r.get("isaretler", [])] or ["- none today"]
    L += ["", "## Microphone off and sleep", ""]
    mic, slp = r.get("mikrofon_kapali") or [], r.get("uyku") or []
    L += [f"- microphone off {_span(x)}" for x in mic]
    L += [f"- asleep {_span(x)}" for x in slp]
    dev, net = r.get("mikrofon_cihaz_sorunu") or [], r.get("internet_yok") or []
    L += [f"- microphone device gave no sound {x['bas']} to {x['bit']} ({_dur(x['sn'])}), not switched off by Eray" for x in dev]
    L += [f"- no internet {x['bas']} to {x['bit']} ({_dur(x['sn'])})" for x in net]
    if not mic and not slp and not dev and not net:
        L.append("- none recorded")
    return "\n".join(L) + "\n"


def record_dir(root: Path | str | None = None) -> Path:
    return Path(root or BASE_DIR) / "logs" / "gun_ozeti"


def write_daily(date: str | None = None, root: Path | str | None = None, now: float | None = None,
                own_root: Path | str | None = None) -> Path:
    """Write `logs/gun_ozeti/<day>.md` for one day (default: today) from records only. Returns the file."""
    t = now or time.time()
    d = build_digest(date, root=root, now=t, own_root=own_root)
    out = record_dir(root)
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"{d['tarih']}.md"
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    tmp.write_text(render_markdown(d), encoding="utf-8")
    os.replace(tmp, p)
    return p


def _has_records(root: Path, day: dt.date) -> bool:
    """Is there any record of that day (an own-look file, or a stamped line in the rotating logs)?"""
    if (root / "logs" / f"canlilik_{day.isoformat()}.jsonl").is_file():
        return True
    stamp = day.isoformat().encode()
    for name in ("system.log", "system.log.1", "system.log.2", "system.log.3", "jarvis.log", "jarvis.log.1"):
        try:
            with open(root / "logs" / name, "rb") as fh:
                if stamp in fh.read():
                    return True
        except OSError:
            continue
    return False


def write_pending(root: Path | str | None = None, now: float | None = None, max_days: int = 10,
                  own_root: Path | str | None = None) -> list[Path]:
    """Today's record (rewritten every call) plus every earlier day (within `max_days`) whose file is missing or was
    written before that day ended (finalised once). One unreadable day never stops the others. A process with its own
    log folder (`JARVIS_LOG_DIR`: a driven rehearsal copy) and no explicit `root` writes nothing: the day record in the
    repo `logs/` belongs to the real Lucy."""
    if root is None and os.getenv("JARVIS_LOG_DIR"):
        return []
    t = now or time.time()
    base = record_dir(root)
    done = []
    today = dt.date.fromtimestamp(t)
    for back in range(max_days, -1, -1):
        day = today - dt.timedelta(days=back)
        p = base / f"{day.isoformat()}.md"
        if back > 0:
            day_end = time.mktime((day + dt.timedelta(days=1)).timetuple())
            try:
                if p.is_file() and p.stat().st_mtime >= day_end:
                    continue
                if not p.is_file() and not _has_records(Path(root or BASE_DIR), day):
                    continue
            except OSError:
                continue
        try:
            done.append(write_daily(day.isoformat(), root=root, now=t, own_root=own_root))
        except Exception:  # noqa: BLE001
            continue
    return done


# ---------------------------------------------------------------- public API
def build_digest(date: str | None = None, root: Path | str | None = None, now: float | None = None,
                 own_root: Path | str | None = None) -> dict:
    root = Path(root) if root else BASE_DIR
    now = now or time.time()
    start, end, dates, label = make_window(date, now)
    c = _Ctx(root, start, end, dates, Path(own_root) if own_root else None, now)
    c.sessions = []
    try:
        usage = json.loads((c.data / "usage.json").read_text(encoding="utf-8")).get("days") or {}
    except (OSError, ValueError, AttributeError):
        usage = {}
    missions = _load_missions(c)
    d = {"tarih": label, "pencere": {"bas": _hm(start, True), "bit": _hm(min(end, now), True)}, "uretildi": _hm(now, True)}
    d["ayakta"] = _ayakta(c, usage)
    d["seninle"] = _seninle(c)
    d["kendi"] = _kendi(c, missions)
    d["isler"] = _isler(c, missions)
    d["maliyet"] = _maliyet(c, usage)
    d["kayit"] = _kayit(c)
    d["dikkat"] = _dikkat(c, d)
    return d


def _dur(sn) -> str:
    sn = int(sn or 0)
    return f"{sn // 3600} sa {sn % 3600 // 60} dk" if sn >= 3600 else f"{sn // 60} dk"


def render_text(d: dict) -> str:
    L: list[str] = []
    a, s, k, m = d["ayakta"], d["seninle"], d["kendi"], d["maliyet"]
    L.append(f"LUCY'NİN GÜNÜ — {d['tarih']}  ({d['pencere']['bas']} → {d['pencere']['bit']})")
    L.append("")
    L.append("DİKKAT")
    L += [f"  ! {x['metin']}" if x["seviye"] == "uyari" else f"  · {x['metin']}" for x in d["dikkat"]] or ["  (göze çarpan bir şey yok)"]
    L.append("")
    L.append("AYAKTA KALMA")
    if not a.get("veri"):
        L.append("  kayıt yok")
    else:
        L.append(f"  çalışma {_dur(a['calisma_sn'])} · {a['baslatma']} başlatma · {a['yeniden_baslatma']} yeniden başlama"
                 f" · {a['hata_sayisi']} ERROR · {a['traceback']} traceback")
        for x in a["kapanis_nedenleri"][:4]:
            L.append(f"  kapanış {x['saat']}: {x['neden']}")
        if a["kor_donemler"]:
            L.append("  ekranı göremediği dönemler: " + "; ".join(f"{x['bas']} ({x['sn'] // 60} dk)" for x in a["kor_donemler"][:5]))
        L.append(f"  modeller: {', '.join(f'{k2} ×{v}' for k2, v in a['model_kullanimi'].items()) or '—'}"
                 + (f" · ekonomi moduna geçti: {', '.join(a['butce_asimi'])}" if a["butce_asimi"] else ""))
    L.append("")
    L.append("SENİNLE")
    L.append(f"  {s['tur_toplam']} tur (ses {s['tur_ses']}, telefon {s['tur_telefon']}, diğer {s['tur_diger']})"
             f" · medyan {s['sure_medyan_sn']} sn" + (f" · en kötü {s['sure_en_kotu']['sn']} sn ({s['sure_en_kotu']['saat']})"
                                                       if s.get("sure_en_kotu") else ""))
    L.append(f"  «yapamadım» turu: {s['hatali_tur']} · kendiliğinden söz: {s['kendiliginden_sayi']}"
             f" · iç ses notu: {s['ic_ses_sayi']}")
    for x in s["kendiliginden"]:
        L.append(f"    {x['saat']} [{x['tur']}] {_clip(x['metin'], 150)}")
    L.append("")
    L.append("KENDİ BAŞINA")
    L.append(f"  {k['karar_toplam']} kendi bakışı (${k.get('maliyet_usd', 0)}): "
             + (", ".join(f"{t} {sum(v.values())}" for t, v in k["kararlar"].items()) or "—"))
    for x in k.get("soyledikleri", [])[:6]:
        L.append(f"    {x['saat']} «{x['soz']}» → {x['sonuc'] or '-'}")
    L.append(f"  hedef: {k['hedef_baslayan']} başladı · {k['hedef_biten']} bitti · {k['hedef_vazgecilen']} bırakıldı/başarısız")
    for g in k["hedefler"][:10]:
        L.append(f"    {g['saat']} {g['id']} {g['sonuc']}: {_clip(g['hedef'], 60)}" + (f" — {g['neden']}" if g["neden"] else ""))
    L.append(f"  kendi alanında dosya: {k['dosya_sayi']}" + "".join(f"\n    {f['saat']} {f['ad']} ({f['boyut']} B)" for f in k["dosyalar"][:6]))
    for gbk in k["geri_bakis"][:3]:
        L.append(f"  geri bakış {gbk['saat']}: {gbk['metin']}")
    L.append("")
    L.append("İŞLER (Eray için)")
    L += [f"  {x['saat']} {x['id']} {x['durum']} ({_dur(x['sure_sn'])}): {_clip(x['istek'], 60)}" + (f" — {x['neden']}" if x["neden"] else "")
          for x in d["isler"]] or ["  bu gün Eray'dan iş yok"]
    L.append("")
    L.append("MALİYET")
    if not m.get("veri"):
        L.append("  kayıt yok")
    else:
        L.append(f"  ${m['usd']}" + (" (o günün toplamı)" if m["tam_gun"] else " (kapsanan günlerin toplamı)")
                 + " · " + ", ".join(f"{k2} ${v}" for k2, v in list(m["usd_model"].items())[:3]))
        if m.get("usd_amac"):
            L.append("  nereye gitti: " + ", ".join(f"{k2} ${v}" for k2, v in m["usd_amac"].items()))
        for pur, mods in (m.get("konusma_modeli") or {}).items():
            L.append(f"  ses yolu {pur}: " + ", ".join(f"{mod} ×{r['n']} (~{r['dk']} dk aralık)" for mod, r in mods.items()))
        for mod, t in (m.get("model_token") or {}).items():
            L.append(f"  token {mod} (konsol sütunları): önbelleksiz {t['uncached']} · yazma 5dk {t['cache_write_5m']} · "
                     f"1sa {t['cache_write_1h']} · okuma {t['cache_read']} · çıktı {t['out']} ({t['n']} çağrı)")
        L.append("  çağrılar: " + ", ".join(f"{k2} {v}" for k2, v in list(m["cagri_amac"].items())[:8]))
        L.append("  en çok token: " + ", ".join(f"{x['amac']} {x['token']}" for x in m["token_top3"]))
        L.append(f"  yargıç {m['yargic']['cagri']} çağrı, medyan {m['yargic']['medyan_sn']} sn, "
                 f"{m['yargic']['zaman_asimi']} zaman aşımı · vision {m['vision_cagri']} (merak bakışı {m['merak_bakis']})")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Lucy's day digest (no model call)")
    ap.add_argument("--date", help="YYYY-MM-DD (default: today)")
    ap.add_argument("--son24", action="store_true", help="last 24 hours")
    ap.add_argument("--text", action="store_true", help="readable Turkish text instead of JSON")
    ap.add_argument("--markdown", action="store_true", help="the English-headed week-review record")
    ap.add_argument("--write", action="store_true", help="write logs/gun_ozeti/<date>.md (today by default)")
    ap.add_argument("--backfill", action="store_true", help="with --write: also write/finalise earlier days")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass
    if a.write:
        for path in (write_pending() if a.backfill else [write_daily(a.date)]):
            print(path)
        return 0
    d = build_digest("24h" if a.son24 else a.date)
    print(render_markdown(d) if a.markdown else render_text(d) if a.text else json.dumps(d, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
