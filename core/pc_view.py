"""Read-side facts for Eray's PC page (`/pc`): her own space (diary, notebook, works), what she knows about herself,
where her body is seen, and the body switch-off list. Nothing here decides for her; the only write is moving a move
between "kapali" and "suphe" in `config/body_off.json` (Eray's list).

Her own space is read only inside its own folders (`core/own_space` decides where they are; a path that leaves them is
refused). Text files only, bounded; nothing outside her space is ever listed or read.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

_OKU_MAX = 60_000          # engineering: characters of one file shown on the page
_LISTE_MAX = 200           # engineering: entries per list
_METIN = frozenset({".md", ".txt", ".py", ".json", ".csv", ".html", ".css", ".js", ".yaml", ".yml", ".log"})
_LOCK = threading.Lock()


def _entries(d: Path | None, files_only: bool = False) -> list[dict]:
    if d is None or not d.exists():
        return []
    out = []
    try:
        with os.scandir(d) as it:
            for e in it:
                if e.name.startswith((".", "_")) or (files_only and not e.is_file()):
                    continue
                try:
                    st = e.stat()
                except OSError:
                    continue
                out.append({"ad": e.name, "klasor": e.is_dir(), "t": float(st.st_mtime),
                            "boyut": int(st.st_size) if e.is_file() else 0})
    except OSError:
        _swallowed()
    out.sort(key=lambda x: -x["t"])
    return out[:_LISTE_MAX]


def life() -> dict:
    """Her diary days, notebook pages and works (names + times only)."""
    from core import own_space

    gunluk = []
    for e in _entries(own_space.diary_dir(), files_only=True):
        m = own_space.DIARY_RE.match(e["ad"])
        if m:
            gunluk.append({"gun": m.group(1), "ad": e["ad"], "t": e["t"], "boyut": e["boyut"]})
    gunluk.sort(key=lambda x: x["gun"], reverse=True)
    try:
        from core.mind import notebook

        # A page only reads: if her notebook does not exist yet, listing it must not seed it (`sayfalar` would).
        kok = notebook.klasor()
        defter = [{k: p.get(k) for k in ("kimlik", "baslik", "durum", "kapanis", "guncellendi", "mtime")}
                  for p in (notebook.sayfalar() if kok is not None and kok.exists() else [])]
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
        defter = []
    eserler = _entries(own_space.works_dir())
    gdir = own_space.diary_dir()   # where the diary files are, so Eray can open the folder himself (read only; not created)
    return {"gunluk": gunluk, "defter": defter, "eserler": eserler, "var": own_space.root() is not None,
            "gunluk_klasor": str(gdir) if gdir is not None else ""}


def _inside(base: Path | None, rel: str) -> Path | None:
    if base is None or not rel or "\x00" in rel:
        return None
    try:
        p = (base / rel).resolve()
        b = base.resolve()
    except (OSError, ValueError):
        return None
    return p if (p == b or b in p.parents) else None


def _text(p: Path) -> str:
    if p.suffix.lower() not in _METIN:
        return f"(Bu dosya metin değil: {p.name}. Sayfada gösterilmez.)"
    try:
        t = p.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"(Okunamadı: {type(exc).__name__})"
    return t if len(t) <= _OKU_MAX else t[:_OKU_MAX] + "\n…(kısaltıldı)"


def read(kind: str, name: str) -> dict:
    """One item of her space: kind `gunluk` (a diary day file), `defter` (a notebook page), `eser` (a file or a
    folder listing under her works). Refuses anything outside those folders."""
    from core import own_space

    name = str(name or "").strip()
    if kind == "defter":
        try:
            from core.mind import notebook

            kok = notebook.klasor()
            if kok is None or not kok.exists():   # reading never seeds her notebook
                return {"ok": False, "detail": "defterde böyle bir sayfa yok"}
            return {"ok": True, "baslik": name, "metin": notebook.oku(name)}
        except (ImportError, OSError, ValueError) as exc:
            return {"ok": False, "detail": f"okunamadı: {type(exc).__name__}"}
    base = own_space.diary_dir() if kind == "gunluk" else own_space.works_dir() if kind == "eser" else None
    p = _inside(base, name)
    if p is None or not p.exists():
        return {"ok": False, "detail": "kendi alanında böyle bir şey yok"}
    if kind == "gunluk" and not own_space.DIARY_RE.match(p.name):
        return {"ok": False, "detail": "günlük dosyası değil"}
    if p.is_dir():
        base_r = base.resolve() if base is not None else p
        return {"ok": True, "baslik": name, "klasor": True,
                "ogeler": [{**e, "yol": str((p / e["ad"]).relative_to(base_r)).replace("\\", "/")} for e in _entries(p)]}
    return {"ok": True, "baslik": name, "metin": _text(p)}


def self_view(now: float | None = None) -> dict:
    """What she knows about herself (the same facts her mind gets) + where her body is seen."""
    t = time.time() if now is None else float(now)
    from core import body_views, self_knowledge

    try:
        facts = self_knowledge.facts(t)
    except (OSError, ValueError, TypeError, KeyError):
        _swallowed()
        facts = []
    w = body_views.where(t)
    butce: dict = {}
    try:
        from core import llm_gateway, metrics

        kalan, havuz, gun = llm_gateway.own_work_pool()
        gercek = metrics.budget_facts()   # the real numbers of the day: today's line is floating, not a setting
        butce = {"gunluk_usd": gercek.get("gunluk_limit"), "harcanan_bugun_usd": gercek.get("harcanan_bugun"),
                 "ay_harcanan_usd": gercek.get("ay_harcanan"), "ay_tavan_usd": gercek.get("ay_tavan"),
                 "limit_turu": gercek.get("limit_turu"), "ekonomi": bool(llm_gateway.economy()),
                 "kendi_havuz_usd": havuz, "kendi_kalan_usd": (round(kalan, 2) if kalan != float("inf") else None),
                 "ay_bitimine_gun": gun, "kendi_pay_usd": havuz,   # `kendi_pay_usd`: old key the page still reads
                 "kendi_isi_durdu": bool(llm_gateway.own_work_paused())}
    except (ImportError, KeyError, OSError, ValueError, TypeError, AttributeError):
        _swallowed()
    return {"facts": facts, "butce": butce,
            "beden": {"yer": w["yer"], "since": w["since"], "masaustu_gizli": body_views.desktop_hidden()}}


# ---------------------------------------------------------------- the glance card (alive / hears / today's $ / answer time)
_GLANCE_MIN_TURNS = 3       # engineering: fewer answers than this say nothing (one turn is not a time)
_GLANCE_TURNS = 20          # engineering: the answer time is the median of her last this-many spoken turns of today
_GLANCE_CACHE_SEC = 30.0    # engineering: the latency file is re-read at most this often
_GLANCE_CACHE: dict = {"t": 0.0, "v": None}


def _dur_tr(sn: float) -> str:
    sn = max(0.0, float(sn))
    if sn < 60:
        return f"{sn:.0f} sn"
    dk = int(sn // 60)
    if dk < 60:
        return f"{dk} dk"
    s, d = divmod(dk, 60)
    return f"{s} sa {d} dk" if d else f"{s} sa"


def _usd(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".")


def _answer_view(now: float) -> dict | None:
    """Median time from the end of Eray's speech to the first sound of her answer, over her last spoken turns of today
    (`core/latency`'s record file: the one record that survives a restart). None while there are too few."""
    c = _GLANCE_CACHE
    if c["v"] is not None and now - c["t"] < _GLANCE_CACHE_SEC:
        return c["v"] or None
    out: dict | None = None
    try:
        from core import latency

        rows = latency.recent_from_file(_GLANCE_TURNS, "voice")
        vals = sorted(float(r["first_audio_at_ms"]) for r in rows)
        if len(vals) >= _GLANCE_MIN_TURNS:
            mid = vals[len(vals) // 2] if len(vals) % 2 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2
            out = {"p50_ms": round(mid), "n": len(vals), "metin": f"cevap ~{mid / 1000:.1f} sn (son {len(vals)})"}
    except Exception:  # noqa: BLE001 - a glance never fails the page
        _swallowed()
    c["t"], c["v"] = now, (out or {})
    return out


def _alive_view(now: float) -> dict:
    from core import self_knowledge

    run = self_knowledge.current_run()
    out: dict = {"durum": "bilinmiyor", "metin": "açıklık bilinmiyor"}
    if run:
        sn = now - float(run.get("baslangic") or now)
        asamalar = run.get("asamalar") if isinstance(run.get("asamalar"), dict) else {}
        if "ses" in asamalar:
            out = {"durum": "acik", "sn": round(sn), "metin": f"açık {_dur_tr(sn)}"}
        else:
            out = {"durum": "aciliyor", "sn": round(sn), "metin": "açılıyor: ses henüz yok"}
    try:   # a loop quiet past its own limit (the limits the watchdog ends a process by; read-only)
        from core import liveness

        stuck = liveness.frozen()
        if stuck:
            out = {**out, "durum": "donmus", "donmus": stuck[0], "metin": f"donmuş: {stuck[0]}"}
    except Exception:  # noqa: BLE001
        _swallowed()
    return out


def _hears_view() -> dict:
    try:
        from core import listening, mic_switch

        if mic_switch.is_off():
            return {"durum": "mikrofon_kapali", "metin": "mikrofon kapalı"}
        u = listening.state().get("uyuyor")
    except Exception:  # noqa: BLE001
        _swallowed()
        return {"durum": "bilinmiyor", "metin": "?"}
    if u is None:
        return {"durum": "yok", "metin": "ses döngüsü kapalı"}
    return {"durum": "uykuda", "metin": "uykuda"} if u else {"durum": "duyuyor", "metin": "duyuyor"}


def _cost_view() -> dict:
    """Today's spend is an ESTIMATE (tokens x price from `core/metrics`), hence the "~"; the daily line is the one the
    budget keeps (`metrics.budget_facts`)."""
    from core import metrics

    f = metrics.budget_facts()
    bugun = float(f.get("harcanan_bugun") or 0.0)
    cizgi = f.get("gunluk_limit")
    txt = f"bugün ~${_usd(bugun)}" + (f" / ${_usd(float(cizgi))} çizgi" if isinstance(cizgi, (int, float)) else "")
    return {"bugun_usd": bugun, "cizgi_usd": cizgi if isinstance(cizgi, (int, float)) else None, "tahmin": True, "metin": txt}


_PREV_WHY = {"kesildi": "kapanış kaydı yok", "konsol_kapatildi": "konsol kapatıldı", "oturum_kapandi": "oturum kapandı",
             "windows_kapaniyor": "Windows kapanıyor"}


def _previous_view(now: float) -> dict | None:
    """Only when the previous run did not end cleanly or ended before her voice opened (a normal quit is not news)."""
    from core import self_knowledge

    o = self_knowledge.previous_run()
    if not o:
        return None
    asamalar = o.get("asamalar") if isinstance(o.get("asamalar"), dict) else None
    ses_yok = asamalar is not None and "ses" not in asamalar
    nasil = str(o.get("nasil") or "")
    if nasil in ("kapatildi", "yeniden_baslatildi") and not ses_yok:
        return None
    bas = float(o.get("baslangic") or 0.0)
    son = float(o.get("bitis") or o.get("nabiz") or bas)
    parts = [f"önceki açılış {self_knowledge._gun_saat(bas, now)}", _dur_tr(son - bas)]
    if ses_yok:
        parts.append("ses açılmadan")
    if nasil in _PREV_WHY:
        parts.append(_PREV_WHY[nasil])
    return {"metin": " · ".join(parts)}


def glance(now: float | None = None) -> dict:
    """The `/pc` header card: is she alive, does she hear, today's estimated spend, how fast she answers, and (only when
    it did not end cleanly) how her previous run ended. Reads what other modules own; keeps no state of its own beyond a
    30 s cache of the latency file. Reads no model and no database."""
    t = time.time() if now is None else float(now)
    out: dict = {"t": t}
    for key, fn in (("acik", lambda: _alive_view(t)), ("duyuyor", _hears_view), ("maliyet", _cost_view),
                    ("cevap", lambda: _answer_view(t)), ("onceki", lambda: _previous_view(t))):
        try:
            out[key] = fn()
        except Exception:  # noqa: BLE001 - one broken source leaves its own pill out, never the card
            _swallowed()
            out[key] = None
    return out


# ---------------------------------------------------------------- body switch-off list (Eray's)

def _off_path() -> Path:
    from core.mind import gesture_catalog

    return Path(gesture_catalog.OFF_PATH)


def body_off() -> dict:
    """The list as written: {"kapali": {id: why}, "suphe": {id: why}} plus what each id shows (catalogue)."""
    try:
        d = json.loads(_off_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    kap = d.get("kapali") if isinstance(d.get("kapali"), dict) else {}
    sup = d.get("suphe") if isinstance(d.get("suphe"), dict) else {}
    try:
        from core.mind import gesture_catalog

        cat = gesture_catalog.raw_catalog()
    except (ImportError, OSError, ValueError):
        cat = {}
    acts, clips = cat.get("actions") or {}, cat.get("clips") or {}

    def ne(k: str) -> str:
        e = clips.get(acts.get(k, k)) or {}
        return str(e.get("short") or "")

    def rows(m: dict) -> list[dict]:
        return [{"id": k, "neden": str(v), "ne": ne(k), "ad": k.split("/")[-1].replace(".vrma", "")} for k, v in m.items()]

    return {"kapali": rows(kap), "suphe": rows(sup)}


def body_off_move(key: str, to: str) -> dict:
    """Move one entry between "kapali" (switched off) and "suphe" (only a note), keeping its reason text."""
    if to not in ("kapali", "suphe"):
        return {"ok": False, "detail": "hedef kapali ya da suphe olmalı"}
    p = _off_path()
    with _LOCK:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"ok": False, "detail": "liste okunamadı"}
        src = "suphe" if to == "kapali" else "kapali"
        a, b = d.setdefault(src, {}), d.setdefault(to, {})
        if key not in a:
            return {"ok": False, "detail": "bu kayıt orada yok"}
        b[key] = a.pop(key)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, p)
    try:
        from core.system_log import system_log

        system_log("info", "beden", f"hareket listesi: {key} -> {to} (Eray, PC sayfası)")
    except (ImportError, OSError):
        _swallowed()
    return {"ok": True}

