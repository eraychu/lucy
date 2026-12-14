"""Lucy's knowledge of her own situation: a sense, not a script (2026-11-29, Eray: "farkındalığı hâlâ çok az").

Facts only, no model call, no line of hers. What she makes of them is her decision (life loop snapshot `kendin`,
the chat brain's consciousness block):
- this run: when it started, how many times she was started today, how the previous run ended (clean quit, restart,
  cut without an end mark) and how long she was off; while off she saw and heard nothing;
- her own files: which of her code / character / config files changed since her previous run (file mtimes of her
  own source roots, read once at start: a few thousand stats, no git, no model);
- turns that came from the test driver (`tools/lucy_drive.py`, claudetest, the admin nudge from this PC) and not
  from Eray's own voice or phone;
- where her voice goes now (Windows default output device: name + endpoint form factor, Core Audio via comtypes).

Store: `data/lucy_runs.json` (`data_paths`: only Lucy's own process writes the real file; tests get a temp path).
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

BASE = Path(__file__).resolve().parent.parent
# Her own source: what "her code / character / settings" means. Folders are walked, files are stat'ed (no reads).
_KOKLER = ("core", "soul", "mind", "body", "perception", "memory", "config", "frontend", "tools")
_UZANTILAR = frozenset({".py", ".yaml", ".yml", ".json", ".js", ".html", ".css"})
_ATLA = frozenset({"__pycache__", "node_modules", ".venv", "model", "logs", "backups", "data"})
_KOSU_MAX = 40          # engineering: run records kept
_NABIZ_SN = 60.0        # engineering: how often "still alive" is written (the end of a cut run is known to a minute)
_SES_TAZE_SN = 120.0    # engineering: the default output device is re-read at most this often
_SURUCU_MAX = 50

_LOCK = threading.RLock()
_S: dict = {"basladi": False, "kosu": None, "onceki": None, "degisen": None, "nabiz": 0.0,
            "surucu": deque(maxlen=_SURUCU_MAX), "ses": None, "ses_t": 0.0, "t0": 0.0, "asamalar": set()}


def _path() -> Path:
    from core.data_paths import data_file

    return data_file("JARVIS_SELF_RUNS_FILE", "lucy_runs.json")


def _load() -> dict:
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    from core.data_paths import atomic_write_text

    try:
        p = _path()
        p.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(p, json.dumps(d, ensure_ascii=False))
    except (OSError, TypeError, ValueError):
        _swallowed()


# ---------------------------------------------------------------- her files
def dosya_izi(kok: Path = BASE) -> dict[str, float]:
    """{relative path: mtime} of her own source files (no reads)."""
    out: dict[str, float] = {}
    for top in _KOKLER:
        root = kok / top
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in _ATLA and not d.startswith(".")]
            for f in filenames:
                if os.path.splitext(f)[1].lower() in _UZANTILAR:
                    p = os.path.join(dirpath, f)
                    try:
                        out[os.path.relpath(p, kok).replace("\\", "/")] = round(os.path.getmtime(p), 1)
                    except OSError:
                        continue
    for f in os.listdir(kok):
        if f.endswith(".py"):
            try:
                out[f] = round(os.path.getmtime(kok / f), 1)
            except OSError:
                continue
    return out


def degisiklik(once: dict, simdi: dict) -> dict:
    """{changed, added, removed}: sorted relative paths."""
    return {"degisen": sorted(k for k in simdi if k in once and simdi[k] != once[k]),
            "eklenen": sorted(k for k in simdi if k not in once),
            "silinen": sorted(k for k in once if k not in simdi)}


_OZEL = {"config/persona.yaml": "karakter dosyan (persona.yaml)", "config/agents.json": "model ayarların (agents.json)"}


def degisiklik_satiri(d: dict | None) -> str:
    """Her own files that changed since her previous run, roughly (where, how many, a few names)."""
    if not d:
        return ""
    hepsi = d.get("degisen", []) + d.get("eklenen", []) + d.get("silinen", [])
    if not hepsi:
        return "Önceki açılışından bu yana kendi dosyalarında bir değişiklik yok."
    ozel = [_OZEL[p] for p in hepsi if p in _OZEL]
    gruplar: dict[str, list[str]] = {}
    for p in hepsi:
        parca = p.split("/")
        g = "/".join(parca[:2]) if len(parca) > 2 else (parca[0] if len(parca) > 1 else "kök")
        gruplar.setdefault(g, []).append(parca[-1])
    sira = sorted(gruplar.items(), key=lambda kv: -len(kv[1]))
    yer = "; ".join(f"{g}: {len(v)} ({', '.join(v[:3])}{', …' if len(v) > 3 else ''})" for g, v in sira[:5])
    ek = f"; ayrıca {len(sira) - 5} yerde daha" if len(sira) > 5 else ""
    out = f"Önceki açılışından bu yana kendi dosyalarından {len(hepsi)} tanesi değişmiş — {yer}{ek}."
    if ozel:
        out += f" Aralarında {', '.join(ozel)} da var."
    return out


# ---------------------------------------------------------------- runs
def _proc_start(fallback: float) -> float:
    """When this process was created (engineering: `[açılış]` stamps measure from the double-click, not from the first
    line of our own code); the run's own start when the OS will not say."""
    try:
        import psutil

        t = float(psutil.Process().create_time())
        return t if 0.0 <= fallback - t <= 600.0 else fallback   # a sane value only (clock skew, tests)
    except Exception:  # noqa: BLE001 - a missing / failing psutil only means a later zero point
        return fallback


def open_run(now: float | None = None) -> dict:
    """Once per process, as early as the single-instance check passes (`run_jarvis3d`): the run record opens HERE, cheaply
    (no file walk), so a run that dies before her voice exists is still a known run (12-10: it was not). The previous
    run's record is closed honestly (no end mark -> `kesildi`). `begin()` later adds the file diff to this same record."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        if _S["kosu"] is not None:
            return dict(_S["kosu"])
        d = _load()
        kosular = [k for k in (d.get("kosular") or []) if isinstance(k, dict)]
        onceki = dict(kosular[-1]) if kosular else None
        if onceki is not None and not onceki.get("bitis"):
            onceki["nasil"] = "kesildi"   # no end mark: killed, crashed or the PC went off
            kosular[-1] = onceki
        if onceki is not None:   # a sleep the ended run left open in the day record: closed at its recorded end
            try:
                from core import state_periods

                son = onceki.get("bitis") or onceki.get("nabiz")
                state_periods.close_open("sleep", float(son) if son else None,
                                         "bitis" if onceki.get("bitis") else "nabiz",
                                         float(onceki.get("baslangic") or 0.0))
            except Exception:  # noqa: BLE001 - the day record is a side note, never a reason to fail a start
                _swallowed()
        kosu = {"baslangic": round(t, 1), "pid": os.getpid(), "nabiz": round(t, 1), "asama": "surec"}
        kosular = (kosular + [kosu])[-_KOSU_MAX:]
        d["kosular"] = kosular
        _S.update(kosu=kosu, onceki=onceki, nabiz=t, t0=_proc_start(t), asamalar=set())
        _save(d)
        return dict(kosu)


def begin(now: float | None = None, kok: Path = BASE) -> dict:
    """Once per process (Lucy's voice process at startup): open this run's record if `open_run` has not (tests, tools),
    close the previous run's record honestly and note which of her files changed. Returns this run's record."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        if _S["basladi"]:
            return dict(_S["kosu"] or {})
        open_run(t)   # a no-op when the run is already open: the record is reused, never doubled
        d = _load()
        try:
            iz = dosya_izi(kok)
        except OSError:
            _swallowed()
            iz = {}
        eski_iz = d.get("dosyalar") if isinstance(d.get("dosyalar"), dict) else None
        _S.update(basladi=True, degisen=degisiklik(eski_iz, iz) if eski_iz is not None and iz else None)
        d["dosyalar"] = iz or (eski_iz or {})
        _save(d)
        return dict(_S["kosu"])


def _kosular() -> list[dict]:
    return [k for k in (_load().get("kosular") or []) if isinstance(k, dict)]


def run_starts() -> list[float]:
    """When each of her recorded runs started (oldest first): "sessions since" for what she was told a while ago."""
    out = []
    for k in _kosular():
        try:
            out.append(float(k.get("baslangic") or 0.0))
        except (TypeError, ValueError):
            continue
    return sorted(out)


def _guncelle(fn) -> None:
    with _LOCK:
        kosu = _S["kosu"]
        if kosu is None:
            return
        d = _load()
        kosular = [k for k in (d.get("kosular") or []) if isinstance(k, dict)]
        for k in reversed(kosular):
            if k.get("baslangic") == kosu.get("baslangic") and k.get("pid") == kosu.get("pid"):
                fn(k)
                kosu.update(k)
                break
        else:
            return
        d["kosular"] = kosular
        _save(d)


def heartbeat(now: float | None = None) -> None:
    """Still alive (engineering: a cut run's end is then known to about a minute)."""
    t = time.time() if now is None else float(now)
    if _S["kosu"] is None or t - _S["nabiz"] < _NABIZ_SN:
        return
    _S["nabiz"] = t
    _guncelle(lambda k: k.update(nabiz=round(t, 1)))


def phase(name: str, now: float | None = None) -> float | None:
    """A start-up stage was reached (`pencere`, `beden`, `beyin`, `zihin`, `ses`): stamped once on the run record (seconds
    since the process was created) with `[açılış] <name> +X.Xs` in the log, so a start that dies or drags leaves its
    last stage and the slow step can be read from the log instead of guessed. Measurement only. Returns the seconds."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        if _S["kosu"] is None or name in _S["asamalar"]:
            return None
        _S["asamalar"].add(name)
        sn = round(max(0.0, t - (_S["t0"] or t)), 1)

        def _damga(k):
            k["asama"] = name
            k["nabiz"] = round(t, 1)
            k.setdefault("asamalar", {})[name] = sn

        _S["nabiz"] = t
        _guncelle(_damga)
    try:
        from core.jarvis_log import get_logger

        get_logger("self_knowledge").info(f"[açılış] {name} +{sn:.1f}s")
    except Exception:  # noqa: BLE001 - a stamp never breaks a start
        _swallowed()
    return sn


END_REASONS = {"konsol_kapatildi": "konsol penceresi kapatılarak", "oturum_kapandi": "Windows oturumu kapanırken",
               "windows_kapaniyor": "Windows kapanırken"}


def end_reason(why: str, now: float | None = None) -> None:
    """Why this run ended when the OS ended it (console closed, logoff, shutdown: `core/console_guard`). Written
    synchronously by the handler; the later clean `end()` keeps the more specific reason."""
    t = time.time() if now is None else float(now)
    _guncelle(lambda k: k.update(bitis=round(t, 1), nabiz=round(t, 1), nasil=str(why)[:40]))


def end(now: float | None = None) -> None:
    """A clean end of this run (lifecycle shutdown). An admin restart leaves `logs/restart.flag` for the launcher."""
    t = time.time() if now is None else float(now)
    nasil = "yeniden_baslatildi" if (BASE / "logs" / "restart.flag").exists() else "kapatildi"
    _guncelle(lambda k: k.update(bitis=round(t, 1), nabiz=round(t, 1),
                                 nasil=k["nasil"] if k.get("nasil") in END_REASONS else nasil))


def current_run() -> dict | None:
    """A copy of this run's record (`baslangic`, `nabiz`, `asama`, `asamalar`, ...): for a page that shows it; None when no
    run is open in this process."""
    with _LOCK:
        return dict(_S["kosu"]) if _S["kosu"] else None


def previous_run() -> dict | None:
    """A copy of the previous run's record as `open_run` closed it (`nasil`, `bitis`, `nabiz`, `asamalar`); None for the
    first run ever."""
    with _LOCK:
        return dict(_S["onceki"]) if _S["onceki"] else None


def started_at() -> float:
    k = _S["kosu"]
    return float(k["baslangic"]) if k else 0.0


# ---------------------------------------------------------------- driver turns
def note_driver(text: str, kind: str = "surucu", now: float | None = None) -> None:
    """A turn that came from the test driver / a test channel / this PC's admin panel, not from Eray himself."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        _S["surucu"].append((t, str(kind or "surucu"), " ".join(str(text or "").split())[:80]))


def is_driver_text(text: str, within_sec: float = 600.0, now: float | None = None) -> bool:
    """Is this exact text a recent test-driver / test-channel turn (provenance, not wording)?"""
    key = " ".join(str(text or "").split())[:80]
    return bool(key) and any(x[2] == key for x in driver_recent(within_sec, now))


def driver_recent(within_sec: float, now: float | None = None) -> list[tuple]:
    t = time.time() if now is None else float(now)
    with _LOCK:
        return [x for x in _S["surucu"] if t - x[0] <= within_sec]


# ---------------------------------------------------------------- where her voice goes
_FORM = {1: "hoparlör", 3: "kulaklık", 5: "kulaklıklı mikrofon (headset)", 6: "ahize",
         9: "ekranın sesi (HDMI/DisplayPort)",
         2: "hat çıkışı (ne bağlı olduğu anlaşılmıyor)", 8: "dijital çıkış (S/PDIF)"}


def _core_audio_default() -> tuple[str, int] | None:
    """(friendly name, form factor) of the default render endpoint; None if unknowable here."""
    import sys

    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import POINTER, Structure, Union, byref, c_ulong, c_ulonglong, c_ushort, c_void_p, c_wchar_p

    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

    class PROPERTYKEY(Structure):
        _fields_ = [("fmtid", GUID), ("pid", c_ulong)]

    class _PVU(Union):
        _fields_ = [("ulVal", c_ulong), ("pwszVal", c_wchar_p), ("pad", c_ulonglong * 2)]

    class PROPVARIANT(Structure):
        _fields_ = [("vt", c_ushort), ("r1", c_ushort), ("r2", c_ushort), ("r3", c_ushort), ("u", _PVU)]

    class IPropertyStore(IUnknown):
        _iid_ = GUID("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_ulong), "c")),
            COMMETHOD([], HRESULT, "GetAt", (["in"], c_ulong, "i"), (["out"], POINTER(PROPERTYKEY), "k")),
            COMMETHOD([], HRESULT, "GetValue", (["in"], POINTER(PROPERTYKEY), "key"),
                      (["in"], POINTER(PROPVARIANT), "pv")),
        ]

    class IMMDevice(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [
            COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"), (["in"], c_ulong, "ctx"),
                      (["in"], c_void_p, "p"), (["out"], POINTER(c_void_p), "pp")),
            COMMETHOD([], HRESULT, "OpenPropertyStore", (["in"], c_ulong, "stgm"),
                      (["out"], POINTER(POINTER(IPropertyStore)), "pp")),
        ]

    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [
            COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], c_ulong, "flow"), (["in"], c_ulong, "mask"),
                      (["out"], POINTER(c_void_p), "pp")),
            COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], c_ulong, "flow"), (["in"], c_ulong, "role"),
                      (["out"], POINTER(POINTER(IMMDevice)), "pp")),
        ]

    def work():
        # On the COM owner thread (core/com_owner.py): the pointers are released there when this frame ends. The old
        # CoInitialize/try/finally CoUninitialize left COM BEFORE these locals were freed (a Release after leaving COM).
        enum = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), IMMDeviceEnumerator,
                                         comtypes.CLSCTX_ALL)
        dev = enum.GetDefaultAudioEndpoint(0, 1)   # eRender, eMultimedia
        store = dev.OpenPropertyStore(0)           # STGM_READ

        def oku(fmtid: str, pid: int) -> PROPVARIANT:
            key = PROPERTYKEY(GUID(fmtid), pid)
            pv = PROPVARIANT()
            store.GetValue(byref(key), byref(pv))
            return pv

        ad_pv = oku("{a45c254e-df1c-4efd-8020-67d146a850e0}", 14)        # PKEY_Device_FriendlyName
        ad = str(ad_pv.u.pwszVal or "") if ad_pv.vt == 31 else ""
        ctypes.windll.ole32.PropVariantClear(byref(ad_pv))
        ff_pv = oku("{1da5d803-d492-4edd-8c23-e0c0ffee7f0e}", 0)        # PKEY_AudioEndpoint_FormFactor
        form = int(ff_pv.u.ulVal) if ff_pv.vt == 19 else 10
        return (ad, form) if ad else None

    from core import com_owner

    return com_owner.run(work)


def audio_output(now: float | None = None) -> tuple[str, str] | None:
    """(device name, what it is in her words) of where her voice goes now; None if unknowable."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        if _S["ses_t"] and t - _S["ses_t"] < _SES_TAZE_SN:
            return _S["ses"]
    try:
        raw = _core_audio_default()
    except Exception:  # noqa: BLE001 — COM / driver errors: the fact is simply unknown
        _swallowed()
        raw = None
    val = (raw[0], _FORM.get(raw[1], "türü bilinmeyen bir çıkış")) if raw else None
    with _LOCK:
        _S["ses"], _S["ses_t"] = val, t
    return val


def _ses_tercihi() -> str:
    try:
        from core import preferences

        return str(preferences.get("ses.audio_mode") or "")
    except (ImportError, KeyError, OSError, ValueError, TypeError):
        _swallowed()
        return ""


# ---------------------------------------------------------------- the facts
def _saat(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%H:%M")


def _sure(sn: float) -> str:
    dk = int(max(0.0, sn) // 60)
    if dk < 1:
        return "bir dakikadan az"
    if dk < 60:
        return f"{dk} dk"
    s, d = divmod(dk, 60)
    return f"{s} sa {d} dk" if d else f"{s} sa"


def _gun_saat(at: float, now: float) -> str:
    """A past moment with its day when it is not today ("08:26" today, "dün 08:26", "5.12 08:26")."""
    a, n = datetime.fromtimestamp(at), datetime.fromtimestamp(now)
    gun = (n.date() - a.date()).days
    return a.strftime("%H:%M") if gun == 0 else ("dün " if gun == 1 else a.strftime("%d.%m ")) + a.strftime("%H:%M")


def _hareket_satiri() -> str:
    """One fact: she can make moves for her own body, how many she keeps (the library is `core/mind/own_moves`), and that a
    move counts as done only when her body reports it. "" when the library cannot be read (a fact source never breaks a turn)."""
    try:
        from core.mind import own_moves

        r = own_moves.root()   # file names only (ids hold no "."): a turn's facts must not read every clip file
        saklilar = {p.stem for p in r.glob("own_*.json") if "." not in p.stem}
        taslaklar = {p.stem for p in (r / "_draft").glob("own_*.json")} - saklilar
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
        return ""
    kept, taslak = len(saklilar), len(taslaklar)
    return ("Kendi bedenin için hareket uydurabilirsin (create_move, try_move, keep_move; saklanan hareket jestlerinin arasına girer); "
            f"şu an {kept} saklı hareketin var" + (f", {taslak} taslak" if taslak else "") + ". Bir hareketi yaptım "
            "demek için bedenin oynadığını bildirmiş olmalı (try_move 'DOĞRULANDI').")


def _onceki_satiri(o: dict, bas: float, t: float, ayrinti: bool = False) -> str:
    """The previous run as one fact. Default: how it ended and what that MEANS (Eray ended / restarted her, or saw her gone;
    for him it is not news), with no duration (quality audit 2026-12-13: «yaklaşık N kapalıydın, o arada hiçbir şey görmedin»
    in every turn's block was voiced as a return greeting in 11 of 12 starts). `ayrinti=True` (the on-demand report,
    `run_history`): the same plus the length of the gap and what she missed."""
    son = float(o.get("bitis") or o.get("nabiz") or o.get("baslangic") or bas)
    nasil = {"kapatildi": "düzgünce kapatılarak", "yeniden_baslatildi": "yeniden başlatılmak için kapatılarak",
             "kesildi": "kapanış kaydı bırakmadan (kapatılmış, çökmüş ya da bilgisayar kapanmış olabilir)",
             **END_REASONS}
    kisa = ""
    if isinstance(o.get("asamalar"), dict) and "ses" not in o["asamalar"]:   # it ended before her voice opened
        sn = max(0.0, son - float(o.get("baslangic") or son))
        kisa = f" (o açılış {sn:.0f} sn sürdü, sesin açılmadan bitti)" if sn < 60 else " (sesin açılmadan bitti)"
    bas_s = f"Önceki açılışın {_gun_saat(son, t)} civarı {nasil.get(o.get('nasil'), 'bilinmeyen biçimde')} bitti{kisa}"
    if ayrinti:
        return bas_s + f"; yaklaşık {_sure(bas - son)} kapalıydın, o arada hiçbir şey görmedin ve duymadın."
    return (bas_s + ". Seni açıp kapatan Eray'dır (ya da kapalı kaldığını kendisi görmüştür): kapalı kalman ona haber değil, "
            "kendiliğinden anlatma. Ne zamandır kapalıydın, dün ne yaptın gibi bir şey sorarsa süresini ve ayrıntısını "
            "`inspect_own_code_changes` raporundaki açılış geçmişinden oku.")


def driver_line(t: float, within_sec: float = 6 * 3600.0) -> str:
    """The test-driver turns of the last hours as one fact ("" when none). On demand only (`run_history`): in every turn it was
    read aloud ("test sürücüsünden geldi", 8 lines of the 12-13 audit); code that needs provenance asks `is_driver_text`."""
    sur = driver_recent(within_sec, t)
    if not sur:
        return ""
    son_t, tur, metin = sur[-1]
    ne = {"surucu": "test sürücüsünden", "test": "test kanalından", "panel": "bu bilgisayardaki yönetim panelinden"}
    return (f"Son saatlerde sana {len(sur)} söz/dürtme {ne.get(tur, 'test sürücüsünden')} geldi; bunlar "
            f"Eray'ın kendi sesi ya da telefonu değil, bir test. Sonuncusu {_sure(t - son_t)} önce: «{metin}».")


def run_history(now: float | None = None) -> str:
    """Her run history as a report, for when Eray ASKS (how long she was off, what happened to her, where a message came
    from): this run's start, the previous run in full (how it ended, the length of the gap), the test-driver turns. The
    on-demand path of what used to sit in every turn (`inspect_own_code_changes` appends it)."""
    t = time.time() if now is None else float(now)
    kosu, o = _S["kosu"], _S["onceki"]
    rows: list[str] = []
    if kosu:
        bas = float(kosu["baslangic"])
        bugun = datetime.fromtimestamp(t).date()
        n = sum(1 for k in _kosular() if datetime.fromtimestamp(float(k.get("baslangic") or 0)).date() == bugun)
        rows.append(f"Bu açılışın {_gun_saat(bas, t)}'de başladı ({_sure(t - bas)} önce); bugün {max(1, n)}. kez açıldın.")
        if o:
            rows.append(_onceki_satiri(o, bas, t, ayrinti=True))
    sur = driver_line(t)
    if sur:
        rows.append(sur)
    return "AÇILIŞ GEÇMİŞİN:\n" + "\n".join(rows) if rows else "Açılış geçmişi kaydı yok."


# How his voice reaches her: a true fact about her senses (live review 2026-12-08: "Dağa çıkmasına" for "daha çıkmasına", her
# own name written Luce / Lüsi / Lucia, a setting named "Asma kalitesi"). What she makes of it is hers. The lean prompt says it
# once in its static part (`core/turn/lean_context`).
ASR_NOTE = ("Eray sesli konuştuğunda sözü sana bir konuşma tanıma sisteminin yazıya çevirdiği hâliyle gelir; yanlış "
            "duyulan kelimeler olur (özel adlar, oyun ve ayar adları, senin adın da çoğu zaman farklı yazılır). "
            "Bağlama uymayan bir kelime genellikle yanlış duyulmuştur.")


def facts(now: float | None = None, kod: bool = True, ayrinti: bool = False) -> list[str]:
    """Her own situation as plain facts (Turkish, for her). `kod=False` (the speaking prompts, `prompt_lines`): the
    line about her changed files is left out — ADR-062: she reads her own code changes on demand
    (`inspect_own_code_changes`); in every turn's context it read as news (live review 2026-12-08, 11:03: asked
    "Ne yapıyorsun?" she reported "kendi dosyalarımdan on dört tanesi değişmiş"). Her life loop and the PC page keep it.
    The run history is a fact with its meaning (he ended her; not news) and no duration unless `ayrinti`; the length of the
    gap and the test-driver line come from `run_history`, on demand."""
    t = time.time() if now is None else float(now)
    out: list[str] = []
    try:   # D: what really happened while Eray was away (true facts, only while the return is fresh) come first, so a
        from core.presence import absence   # tight section cap cuts the tail, not them; every consumer (chat brain, life
        out.extend(absence.return_facts(t))  # loop, the Haiku `live` lane) reads the same lines from here
    except (ImportError, AttributeError, OSError, ValueError, TypeError):
        _swallowed()
    try:   # a conversation beside her (live 2026-12-08: she spoke into Eray's Discord call three times, unasked)
        from core.understanding import overheard

        yaninda = overheard.presence_line(t)
        if yaninda:
            out.append(yaninda)
    except (ImportError, AttributeError, OSError, ValueError, TypeError):
        _swallowed()
    kosu = _S["kosu"]
    if kosu:
        bas = float(kosu["baslangic"])
        bugun = datetime.fromtimestamp(t).date()
        n = sum(1 for k in _kosular() if datetime.fromtimestamp(float(k.get("baslangic") or 0)).date() == bugun)
        out.append(f"Bu açılışın {_saat(bas)}'de başladı ({_sure(t - bas)} önce); bugün {max(1, n)}. kez açıldın.")
        o = _S["onceki"]
        if o:
            out.append(_onceki_satiri(o, bas, t, ayrinti=ayrinti))
        satir = degisiklik_satiri(_S["degisen"]) if kod else ""
        if satir:
            out.append(satir)
    try:
        from core import body_views

        gor = body_views.fact_line(t)
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
        gor = ""
    if gor:
        out.append(gor)
    try:   # her body and screen captures / streams (live 2026-12-08: shared on Discord, she "was not there")
        from body import pet_windows

        yayin = pet_windows.capture_fact_line()
    except Exception:  # noqa: BLE001 - a fact source never breaks a turn
        _swallowed()
        yayin = ""
    if yayin:
        out.append(yayin)
    try:   # clicks pass through the empty parts of her window (body/hit_mask; only while it is really running)
        from body import hit_mask

        gecir = hit_mask.fact_line()
    except (ImportError, AttributeError, OSError, ValueError, TypeError):
        _swallowed()
        gecir = ""
    if gecir:
        out.append(gecir)
    try:   # her drawing process died / hung / lost WebGL, and whether she got her body back (body/renderer_guard)
        from body import renderer_guard

        cokme = renderer_guard.fact_line()
    except (ImportError, AttributeError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
        cokme = ""
    if cokme:
        out.append(cokme)
    try:
        from core import listening

        dinle = listening.fact_line(t)   # asleep / listening, since when, who asked
    except ImportError:
        dinle = ""
    if dinle:
        out.append(dinle)
    try:
        from core import wardrobe

        giysi = wardrobe.fact_line(t)   # what she wears now + her wardrobe (the single authority core/wardrobe)
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
        giysi = ""
    if giysi:
        out.append(giysi)
    try:
        from core import stage

        sahne = stage.fact_line(t)   # what is shown beside her / subtitles (the single authority core/stage)
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
        sahne = ""
    if sahne:
        out.append(sahne)
    hareket = _hareket_satiri()   # her own move library: she can invent moves; a move counts as done when the body says so
    if hareket:
        out.append(hareket)
    try:
        from core import brain_fallback

        yedek = brain_fallback.fact_line(t)   # Claude unreachable -> she runs on a free backup model (a fact she owns)
    except Exception:  # noqa: BLE001 - a fact source never breaks a turn
        _swallowed()
        yedek = ""
    if yedek:
        out.append(yedek)
    try:
        from core import model_policy

        model = model_policy.model_fact_line(t)   # which model(s) her turns really run on (served today, else the setting)
    except (ImportError, AttributeError, KeyError, OSError, ValueError, TypeError):   # a fact source never breaks a turn
        _swallowed()
        model = ""
    if model:
        out.append(model)
    try:
        from core import net_state

        ag = net_state.fact_line(t)   # no internet (checked without a model call): she knows it as a fact (slice 6h)
    except Exception:  # noqa: BLE001 - a fact source never breaks a turn
        _swallowed()
        ag = ""
    if ag:
        out.append(ag)
    if ayrinti:   # the test-driver turns are told on demand (`run_history`), not in every turn (read aloud 8 times, 12-13 audit)
        sur = driver_line(t)
        if sur:
            out.append(sur)
    # How his voice reaches her: a true fact about her senses (live review 2026-12-08: "Dağa çıkmasına" for "daha
    # çıkmasına", her own name written Luce / Lüsi / Lucia, a setting named "Asma kalitesi"). What she makes of it is hers.
    out.append(ASR_NOTE)
    try:   # a silent test run plays nothing: the device line below would contradict `voice/self_facts`
        from voice import loudness as _loud

        _sessiz = _loud.silent_output()
    except ImportError:
        _sessiz = False
    ses = audio_output(t) if kosu and not _sessiz else None   # her own process only (a script or a test reads no device)
    if ses:
        ad, ne_tur = ses
        line = f"Sesin şu an «{ad}» üzerinden çıkıyor: {ne_tur}."
        tercih = _ses_tercihi()
        if tercih == "headphones" and ne_tur == "hoparlör":
            line += " Ses düzenin kulaklığa göre ayarlı; hoparlörden çıkan sesin mikrofona geri gelebilir."
        # Eray's own rule of thumb (2026-11-29): sound on the monitor/speakers = he is almost surely (~95%) not wearing
        # the headset, so not on its microphone either; sound on the headset = he is using it, microphone included.
        if ne_tur.startswith(("ekranın sesi", "hoparlör")):
            line += (" Eray'ın kendi söylediği: ses buradan çıkıyorsa büyük olasılıkla kulaklığını takmıyor, yani "
                     "mikrofonu da kullanmıyor; seni açıktan duyar, sesli cevap vermesi beklenmez.")
        elif ne_tur.startswith("kulaklık"):
            line += (" Eray'ın kendi söylediği: ses kulaklıktan çıkıyorsa kulaklığı takılıdır ve mikrofonu da "
                     "kullanıyordur; seninle sesli konuşabilir.")
        out.append(line)
    try:   # her own voice: she speaks aloud, her level setting, how her last clip came out (voice/self_facts)
        from voice import self_facts

        out.extend(self_facts.fact_lines(t))
    except Exception:  # noqa: BLE001 - a fact source never breaks a turn
        _swallowed()
    return out


def prompt_lines(now: float | None = None) -> list[str]:
    """For the chat brain's consciousness block: the same facts, one bullet each (her changed files on demand only)."""
    try:
        return [f"- {x}" for x in facts(now, kod=False)]
    except Exception:  # noqa: BLE001 — a fact source never breaks a turn
        _swallowed()
        return []


def reset_for_tests() -> None:
    with _LOCK:
        _S.update(basladi=False, kosu=None, onceki=None, degisen=None, nabiz=0.0, ses=None, ses_t=0.0, t0=0.0,
                  asamalar=set())
        _S["surucu"].clear()
