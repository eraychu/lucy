"""Tool self-registration registry (`arac_kaydi`; spec 2026-11-22-arac-kaydi-design.md §3).

A tool is declared once, in its domain file `core/arac/<domain>.py` (`ARACLAR = (Arac(...), ...)`): schema, effect
class (input for `core.redline`, never a verdict), structural facts, capability families, channels and a stable order
slot. The hubs (`brain_tools`, `brain_exec`, `tool_registry`, `redline.effects`, `understanding.capabilities`,
`task_engine.step_runner`) read this registry; adding a tool no longer edits them.

Rules (fail closed):
- an invalid declaration is excluded from every schema, `get()` is None and `etki_of()` is None, so a stray call reaches
  `red_line`'s unclassified path (judge, else opaque line) — never `serbest` by default;
- duplicate names: the first in sorted order is kept, the error is recorded and the effect is the most dangerous of all
  declarations; plugin (`eklenti`) tools must be named `x_*` (core tools must not), may not claim `lucy_kendi`, CORE
  membership or families;
- order is explicit and byte-stable for the prompt prefix cache (ADR-047 §19A): modules sorted by name, tools sorted by
  `(GRUP_SIRASI[grup], sira, ad)`, descriptions evaluated once at collection; after `dondur()` (brain init) nothing can
  be added for the session.
- the registry never runs a tool: executors (`Arac.yurut`) are called only by the three gated call sites
  (`brain_exec.ToolExecutorMixin._dispatch_tool` after `red_line`, `step_runner._tek_karar_yurut` after `ctx.gate`, her life
  loop's `self_act._el` after `red_line` said `serbest`).

No feature flag (coordinator 2026-11-22: no new legacy-OFF flags); rollback = git revert.
Module condition (`KOSUL`, Step 6 / G-SEC): a declaration module may define `KOSUL() -> bool`, evaluated once at
collection. While it is false (or fails) the module's tools are offered on NO channel (`tanimlar`, `gruplu`,
`adlar(kanal)`: no schema, golden byte-identical), but the registry still knows them (`get`, `etki_of`, `olgular`,
`modul`): a stray call is classified by `red_line` and refused honestly by the executor.
Channels: "beyin" (always given to the brain), "beyin_tam" (only when MCP connects; legacy EXTRA), "gorev" (task-engine
worker), "gorev_calisma_alani" (workspace-confined; `tool_registry.REGISTRY.get`), "alt" (sub-agent channel: only tools
that declare it; default excluded), "yasam" (her hands in the life loop, `core/mind/self_loop` decision kind `el`: core
tools only, no schema is sent to any model; the executor is `core/mind/self_act._el`, behind `red_line`).
"""
from __future__ import annotations

import copy
import importlib
import pkgutil
import re
import sys
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

GRUP_SIRASI = {"yerlesik": 0, "ekran": 1, "otonom": 2, "yeni": 3, "eklenti": 4}
KANALLAR = frozenset({"beyin", "beyin_tam", "gorev", "gorev_calisma_alani", "alt", "yasam"})
TUM_HEDEFLER = frozenset({"*"})   # unknown targets of a mutating tool: conflicts with everything
BEYIN_KANALLARI = frozenset({"beyin", "beyin_tam"})
KOKLER = ("genel", "calisma_alani")
HEDEFLER = ("yol", "lucy_kendi", "surec", "oturum", "kendi_is")
ALICILAR = ("", "eray")
_AD_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_ATLANAN_MODULLER = frozenset({"kayit"})


@dataclass(frozen=True)
class Olgular:
    """Facts for `red_line`'s structural handlers (inputs, never a verdict)."""
    hedef_alanlari: tuple = ()      # arg names holding target paths (yerel_yazma / silme)
    okuma_alanlari: tuple = ()      # arg names holding paths the tool reads
    kok: str = "genel"              # "genel" (redline `_resolve`) | "calisma_alani" (`_ws_path`)
    ustune: bool | None = None      # overwrite semantics (edit_file = True; None = by existence)
    komut_alani: str = ""           # arg holding a shell command (komut)
    cwd_alani: str = ""
    hedef: str = "yol"              # "yol" | "lucy_kendi" (Lucy's own store/mode; CORE yerel_yazma only) | "surec" |
    #                                 "oturum" (the whole user session / machine: power actions) | "kendi_is" (the call
    #                                 acts only on an entry of Lucy's own job registry `core.proc_handles`, named by the
    #                                 one arg in `hedef_alanlari`; CORE komut only: process_stop)
    # Declared facts a `komut` / `disa_acik` / `gezinme` call carries so `red_line` needs no tool-name lists. A fact
    # that is a function takes the call's args (multi-action tools): it must say True ONLY for the actions it truly
    # describes; an exception or any other answer is False = the strict path (unknown / missing action stays strict).
    nazik: bool | Callable[[dict], bool] = False
    #   komut, hedef "surec" | "oturum", CORE only: the call ends a window / the session GRACEFULLY — the app may refuse
    #   (unsaved-work prompt), nothing is forced or killed. Eray's request is free; on Lucy's own initiative a window
    #   she did not start / the session is K16 (`yapma`); a critical process is `yikim`.
    alici: str = ""
    #   disa_acik, CORE only: the recipient is fixed by configuration, never an argument ("eray" = Eray himself, e.g.
    #   his Telegram chat). Sending to Eray is no structural finding (ADR-064); the content taint check still applies.
    yalniz_eray: bool | Callable[[dict], bool] = False
    #   The call changes something only Eray decides (e.g. radios off: it cuts the connection Lucy and Eray reach each
    #   other by). Free on Eray's request; on Lucy's own initiative K16 (`yapma`).


@dataclass(frozen=True)
class Arac:
    ad: str
    tarif: str | Callable[[], str]                  # evaluated ONCE at collection
    sema: dict                                      # JSON schema "parameters"
    yurut: Callable[[dict, "Baglam"], str]          # executor; imports its implementation lazily
    etki: str | Callable[[dict], str]               # ETKI member, or args-dependent fn
    etki_ust: str | None = None                     # REQUIRED when etki is callable: most dangerous possible class
    olgular: Olgular = Olgular()
    aileler: tuple = ()                             # existing capabilities.CATALOG families it joins
    cekirdek: bool = False                          # member of capabilities.CORE_TOOLS (always visible)
    ipucu: str = ""                                 # optional per-tool hint (family hints stay in capabilities)
    kanallar: frozenset = frozenset({"beyin"})      # "beyin" | "beyin_tam" | "gorev" | "gorev_calisma_alani"
    grup: str = "yerlesik"                          # yerlesik < ekran < otonom < yeni < eklenti (MCP appended after)
    sira: int = 0                                   # position inside the bucket (legacy tools: list index x10)
    eski_risk: Callable | None = None               # R0-R4 only for the flag-off legacy engine path; default "R2"
    kendi_cikti: bool = False                       # the result is only her own state / library (no third-party text):
    #                                                 the life loop shows it as hers, not as outside content. Default = outside


@dataclass
class Baglam:
    beyin: Any = None
    question: str = ""
    gorev: Any = None
    cancel_event: Any = None


class KayitDondu(RuntimeError):
    """Raised by `kaydet()` / `eklenti_kaydet()` / `topla(yeniden=True)` after `dondur()`."""


@dataclass(frozen=True)
class _Kayit:
    arac: Arac
    kaynak: str                  # "cekirdek" | "eklenti"
    modul: str
    tanim: dict                  # {"type": "function", "function": {name, description, parameters}} (no `_gerekce`)
    ek: tuple = ()               # duplicate declarations: only their effect counts (more_dangerous)
    sunulur: bool = True         # False: the module's `KOSUL` is off -> offered on no channel (still classified)


@dataclass(frozen=True)
class _Durum:
    kayitlar: tuple = ()
    hatalar: tuple = ()
    ad: dict = field(default_factory=dict)


_LOCK = threading.RLock()
_S: dict = {"durum": None, "donuk": False, "ek": []}


# ---------------------------------------------------------------- validation
def _etki_kumesi() -> tuple:
    from core.redline.effects import ETKI

    return ETKI


def _aile_kumesi() -> tuple | None:
    """Family names (`schema.YETENEKLER`). None = unreadable: recorded as a collection error (loud, not silent)."""
    try:
        from core.understanding.schema import YETENEKLER

        return tuple(YETENEKLER)
    except ImportError:
        return None


def _dogrula(a: Any, kaynak: str, etkiler: tuple, aileler: tuple) -> tuple[str, str]:
    """(problem, evaluated description). Empty problem = valid."""
    if not isinstance(a, Arac):
        return "Arac değil", ""
    if not isinstance(a.ad, str) or not _AD_RE.match(a.ad):
        return "geçersiz ad", ""
    if kaynak == "eklenti" and not a.ad.startswith("x_"):
        return "eklenti aracı x_ önekli olmalı", ""
    if kaynak == "cekirdek" and a.ad.startswith("x_"):
        return "x_ öneki eklentilere ayrılmış", ""
    try:
        tarif = a.tarif() if callable(a.tarif) else a.tarif
    except Exception as exc:  # noqa: BLE001 — declaration code; any failure excludes the tool (fail closed)
        return f"tarif üretilemedi ({type(exc).__name__})", ""
    if not isinstance(tarif, str) or not tarif.strip():
        return "tarif boş ya da metin değil", ""
    if not isinstance(a.sema, dict) or a.sema.get("type") != "object":
        return "şema type=object sözlüğü değil", ""
    if not callable(a.yurut):
        return "yurut çağrılabilir değil", ""
    if callable(a.etki):
        if a.etki_ust not in etkiler:
            return "argümana bağlı etki için geçerli etki_ust gerekli", ""
    elif a.etki not in etkiler:
        return f"bilinmeyen etki sınıfı ({a.etki!r})", ""
    elif a.etki_ust is not None and a.etki_ust not in etkiler:
        return "geçersiz etki_ust", ""
    o = a.olgular
    if not isinstance(o, Olgular) or o.kok not in KOKLER or o.hedef not in HEDEFLER:
        return "geçersiz olgular", ""
    for alan in (o.hedef_alanlari, o.okuma_alanlari):
        if not isinstance(alan, tuple) or not all(isinstance(x, str) for x in alan):
            return "hedef_alanlari/okuma_alanlari ad dizisi olmalı", ""
    if o.hedef == "lucy_kendi" and (kaynak != "cekirdek" or a.etki != "yerel_yazma"):
        # skips path ownership in red_line: never for deletion / commands / args-dependent classes, never for plugins
        return "lucy_kendi yalnız çekirdek ve sabit yerel_yazma araçlarda", ""
    if o.hedef == "kendi_is" and (kaynak != "cekirdek" or a.etki != "komut" or len(o.hedef_alanlari) != 1):
        # the gate frees a call whose id resolves in her own registry: never for plugins / other classes, one id field
        return "kendi_is yalnız çekirdek, sabit komut etkili ve tek id alanlı araçlarda", ""
    # Declared facts that LOWER what the gate asks (graceful end, fixed recipient) are for CORE tools only: a plugin's
    # own claim must never buy it a free verdict. They are checked against the declared effect class.
    for ad_, v in (("nazik", o.nazik), ("yalniz_eray", o.yalniz_eray)):
        if not (isinstance(v, bool) or callable(v)):
            return f"{ad_} bool ya da çağrılabilir olmalı", ""
    if o.nazik and (kaynak != "cekirdek" or o.hedef not in ("surec", "oturum")
                    or not (a.etki == "komut" or (callable(a.etki) and a.etki_ust == "komut"))):
        return "nazik yalnız çekirdekte, komut etkili ve hedef surec/oturum olan araçlarda", ""
    if o.yalniz_eray and kaynak != "cekirdek":
        return "yalniz_eray yalnız çekirdek araçlarda", ""
    if o.alici not in ALICILAR or (o.alici and (kaynak != "cekirdek" or a.etki != "disa_acik")):
        return "alici yalnız çekirdekte ve sabit disa_acik araçlarda (eray)", ""
    if not isinstance(a.aileler, tuple) or any(x not in aileler for x in a.aileler):
        return "bilinmeyen yetenek ailesi", ""
    if kaynak == "eklenti" and (a.aileler or a.cekirdek):
        return "eklenti aracı aileye/çekirdeğe kendini ekleyemez", ""
    if not isinstance(a.kanallar, frozenset) or not a.kanallar or not a.kanallar <= KANALLAR:
        return "geçersiz kanallar", ""
    if a.grup not in GRUP_SIRASI or (a.grup == "eklenti") != (kaynak == "eklenti"):
        return "geçersiz grup", ""
    if isinstance(a.sira, bool) or not isinstance(a.sira, int):
        return "sira tamsayı olmalı", ""
    if not isinstance(a.ipucu, str) or not isinstance(a.cekirdek, bool):
        return "geçersiz ipucu/cekirdek", ""
    if a.eski_risk is not None and not callable(a.eski_risk):
        return "eski_risk çağrılabilir değil", ""
    if not isinstance(a.kendi_cikti, bool) or (a.kendi_cikti and kaynak != "cekirdek"):
        return "kendi_cikti bool olmalı ve yalnız çekirdek araçlarda olur", ""
    if "yasam" in a.kanallar and kaynak != "cekirdek":
        return "yasam kanalı yalnız çekirdek araçlarda (eklenti aracı yaşam döngüsüne giremez)", ""
    return "", tarif


# ---------------------------------------------------------------- collection
def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("warning", "arac_kaydi", msg, echo_console=False)
    except (ImportError, OSError):
        return   # logging is best effort; errors stay visible in `hatalar()`


def _modul_beyanlari() -> tuple[list, list]:
    import core.arac as paket

    beyanlar: list = []
    hatalar: list = []
    adlar = sorted(m.name for m in pkgutil.iter_modules(paket.__path__)
                   if m.name not in _ATLANAN_MODULLER and not m.name.startswith("_"))
    for ad in adlar:
        try:
            mod = importlib.import_module(f"core.arac.{ad}")
        except Exception as exc:  # noqa: BLE001 — one broken declaration module drops only its own tools
            hatalar.append(f"{ad}: içe aktarılamadı ({type(exc).__name__}: {str(exc)[:120]})")
            continue
        araclar = getattr(mod, "ARACLAR", None)
        if not isinstance(araclar, tuple):
            hatalar.append(f"{ad}: ARACLAR demeti yok")
            continue
        beyanlar.extend((a, "cekirdek", ad) for a in araclar)
    return beyanlar, hatalar


def _kosul(modul: str) -> bool:
    """The declaration module's `KOSUL()` (absent = on). Only real `core.arac.<modul>` modules have one; a failing
    condition is off (fail closed: no schema)."""
    mod = sys.modules.get(f"core.arac.{modul}")
    fn = getattr(mod, "KOSUL", None) if mod is not None else None
    if fn is None:
        return True
    try:
        return fn() is True
    except (ImportError, AttributeError, LookupError, ValueError, TypeError, RuntimeError, OSError) as exc:
        _log(f"{modul}: KOSUL değerlendirilemedi ({type(exc).__name__}); araçları sunulmuyor")
        return False


def _derle(beyanlar: list, hatalar: list | None = None) -> _Durum:
    """Validate + dedupe + sort `[(Arac, kaynak, modul)]`. Output order does not depend on input order. Module
    conditions (`_kosul`) are read here once per collection."""
    etkiler, aileler_ = _etki_kumesi(), _aile_kumesi()
    hatalar = list(hatalar or ())
    if aileler_ is None:
        hatalar.append("core.understanding.schema okunamadı: aileli araçlar dışarıda (fail-closed)")
    aileler = aileler_ or ()
    sirali = sorted(enumerate(beyanlar), key=lambda ib: (ib[1][1] != "cekirdek", str(ib[1][2]), ib[0]))
    tut: dict = {}
    kosullar: dict = {}
    for _i, (a, kaynak, modul) in sirali:
        sorun, tarif = _dogrula(a, kaynak, etkiler, aileler)
        if sorun:
            hatalar.append(f"{modul}:{getattr(a, 'ad', '?')}: {sorun}")
            continue
        onceki = tut.get(a.ad)
        if onceki is not None:
            hatalar.append(f"{modul}:{a.ad}: yinelenen ad (ilk beyan {onceki.modul}; etki en tehlikelisi)")
            tut[a.ad] = _Kayit(onceki.arac, onceki.kaynak, onceki.modul, onceki.tanim, onceki.ek + (a,),
                               onceki.sunulur)
            continue
        tanim = {"type": "function", "function": {"name": a.ad, "description": tarif,
                                                  "parameters": copy.deepcopy(a.sema)}}
        if kaynak == "cekirdek" and str(modul) not in kosullar:
            kosullar[str(modul)] = _kosul(str(modul))
        tut[a.ad] = _Kayit(a, kaynak, str(modul), tanim, sunulur=kosullar.get(str(modul), True))
    kayitlar = tuple(sorted(tut.values(), key=lambda k: (GRUP_SIRASI[k.arac.grup], k.arac.sira, k.arac.ad)))
    for h in hatalar:
        _log(h)
    return _Durum(kayitlar=kayitlar, hatalar=tuple(hatalar), ad={k.arac.ad: k for k in kayitlar})


def topla(yeniden: bool = False) -> _Durum:
    """Collect declarations (idempotent; `yeniden` recollects before freeze)."""
    with _LOCK:
        if _S["durum"] is not None and not yeniden:
            return _S["durum"]
        if _S["donuk"]:
            if yeniden:
                raise KayitDondu("araç kaydı dondu; oturum ortasında yeniden toplanmaz")
            return _S["durum"]
        beyanlar, hatalar = _modul_beyanlari()
        _S["durum"] = _derle(beyanlar + list(_S["ek"]), hatalar)
        return _S["durum"]


def kaydet(arac: Arac, kaynak: str = "cekirdek") -> None:
    """Add a declaration before freeze (tests, Step 6 session start). Raises after `dondur()`."""
    with _LOCK:
        if _S["donuk"]:
            raise KayitDondu("araç kaydı dondu; araç yalnız oturum başında eklenir")
        _S["ek"].append((arac, "eklenti" if kaynak == "eklenti" else "cekirdek", "<kaydet>"))
        _S["durum"] = None


def eklenti_kaydet(arac: Arac) -> None:
    kaydet(arac, "eklenti")


def dondur() -> _Durum:
    """Freeze for the session (called by `core/brain.py` init after config is loaded)."""
    with _LOCK:
        d = topla()
        _S["donuk"] = True
        return d


def donuk() -> bool:
    return bool(_S["donuk"])


def _sifirla() -> None:
    """Tests only: forget collection, dynamic declarations and freeze."""
    with _LOCK:
        _S.update(durum=None, donuk=False, ek=[])


@contextmanager
def deneme(araclar=(), eklenti=(), gercek: bool = False) -> Iterator[_Durum]:
    """Tests only: temporarily replace the registry with the given declarations (+ real modules if `gercek`)."""
    with _LOCK:
        eski = dict(_S, ek=list(_S["ek"]))
        beyanlar, hatalar = _modul_beyanlari() if gercek else ([], [])
        beyanlar += [(a, "cekirdek", "<deneme>") for a in araclar] + [(a, "eklenti", "<deneme>") for a in eklenti]
        d = _derle(beyanlar, hatalar)
        _S.update(durum=d, donuk=False, ek=[])
    try:
        yield d
    finally:
        with _LOCK:
            _S.clear()
            _S.update(eski)


# ---------------------------------------------------------------- queries
def _gorunum() -> _Durum:
    d = _S["durum"]
    return d if d is not None else topla()


def _kayit(ad) -> _Kayit | None:
    return _gorunum().ad.get(str(ad or ""))


def get(ad) -> Arac | None:
    k = _kayit(ad)
    return k.arac if k is not None else None


def kaynak(ad) -> str | None:
    k = _kayit(ad)
    return k.kaynak if k is not None else None


def olgular(ad) -> Olgular | None:
    k = _kayit(ad)
    return k.arac.olgular if k is not None else None


def modul(ad) -> str | None:
    """Declaration module of a registered tool (`core.arac.<modul>`; tests: `<deneme>` / `<kaydet>`)."""
    k = _kayit(ad)
    return k.modul if k is not None else None


def tarif(ad) -> str | None:
    k = _kayit(ad)
    return str(k.tanim["function"]["description"]) if k is not None else None


def tanim(ad) -> dict | None:
    """A copy of one offered tool's definition (`{"type": "function", "function": {name, description, parameters}}`, no
    `_gerekce`), whatever its channel; None = not registered or its module's `KOSUL` is off. The lean chat lane builds its
    pull hands from it (`core/turn/pull.py`)."""
    k = _kayit(ad)
    return copy.deepcopy(k.tanim) if k is not None and k.sunulur else None


def _tek_etki(a: Arac, args) -> str | None:
    etkiler = _etki_kumesi()
    if not callable(a.etki):
        return a.etki if a.etki in etkiler else None
    try:
        r = a.etki(dict(args) if isinstance(args, dict) else {})
    except Exception:  # noqa: BLE001 — declaration code; any failure falls back to the most dangerous class
        return a.etki_ust
    return r if r in etkiler else a.etki_ust


def etki_of(ad, args=None) -> str | None:
    """Effect class of a registered tool (None = not registered / invalid → unclassified in `red_line`)."""
    k = _kayit(ad)
    if k is None:
        return None
    from core.redline.effects import more_dangerous

    sonuc = None
    for a in (k.arac, *k.ek):
        sonuc = more_dangerous(sonuc, _tek_etki(a, args))
    return sonuc


def tanimlar(kanal: str, gerekce: bool = True) -> list[dict]:
    """Definitions of the channel's tools in registry order (`with_gerekce` applied unless `gerekce=False`)."""
    out = [copy.deepcopy(k.tanim) for k in _gorunum().kayitlar if k.sunulur and kanal in k.arac.kanallar]
    if gerekce and out:
        from core.brain_tools import with_gerekce

        out = with_gerekce(out)
    return out


def gruplu(kanallar=BEYIN_KANALLARI) -> list[tuple[str, dict]]:
    """`[(grup, raw definition)]` of tools in any of `kanallar`, registry order (brain_tools in-place assembly)."""
    ks = frozenset(kanallar)
    return [(k.arac.grup, copy.deepcopy(k.tanim)) for k in _gorunum().kayitlar if k.sunulur and k.arac.kanallar & ks]


def adlar(kanal: str | None = None) -> tuple:
    """Tool names; with `kanal` only the tools offered there (a module whose `KOSUL` is off offers none)."""
    return tuple(k.arac.ad for k in _gorunum().kayitlar
                 if kanal is None or (k.sunulur and kanal in k.arac.kanallar))


def cekirdek_adlari() -> frozenset:
    """Names of valid CORE (non-plugin) tools (`effects.known_tools`)."""
    return frozenset(k.arac.ad for k in _gorunum().kayitlar if k.kaynak == "cekirdek")


def aile_araclari(aile: str) -> frozenset:
    return frozenset(k.arac.ad for k in _gorunum().kayitlar
                     if k.kaynak == "cekirdek" and k.sunulur and aile in k.arac.aileler)


def cekirdek_araclar() -> frozenset:
    return frozenset(k.arac.ad for k in _gorunum().kayitlar if k.kaynak == "cekirdek" and k.sunulur and k.arac.cekirdek)


def ipuclari(adlar_) -> list[str]:
    istenen = set(adlar_ or ())
    return [k.arac.ipucu for k in _gorunum().kayitlar if k.sunulur and k.arac.ad in istenen and k.arac.ipucu]


def _alan_degerleri(args, alanlar: tuple) -> frozenset:
    a = args if isinstance(args, dict) else {}
    return frozenset(str(a[k]) for k in alanlar if a.get(k))


def hedefler(ad, args=None) -> frozenset:
    """Paths the call may change. Read-only/browsing tools → empty; an unknown tool, or a mutating tool without
    declared/filled target fields → `TUM_HEDEFLER` ({"*"}: conflicts with everything; fail closed)."""
    k = _kayit(ad)
    if k is None:
        return TUM_HEDEFLER
    etki = etki_of(ad, args)
    if etki in ("okuma", "gezinme"):
        return frozenset()
    return _alan_degerleri(args, k.arac.olgular.hedef_alanlari) or TUM_HEDEFLER


def okunanlar(ad, args=None) -> frozenset:
    """Paths the call reads (declared `okuma_alanlari`); unknown tool → {"*"}."""
    k = _kayit(ad)
    if k is None:
        return TUM_HEDEFLER
    return _alan_degerleri(args, k.arac.olgular.okuma_alanlari)


def hatalar() -> tuple:
    return _gorunum().hatalar
