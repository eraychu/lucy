"""manifest.yaml schema v1 for Lucy's extensions (ADR-056).

Lucy writes the manifest herself; CORE only reads it (`yaml.safe_load`, size-capped) and validates it strictly.
Permissions are a structural interface, not an approval: `izinler` declares `llm` / `ag`; the broker refuses an
undeclared request. Error messages are Lucy-facing Turkish (they come back to her as tool results).

Fields: sema_surumu (1), id `[a-z0-9_]{1,40}`, ad, surum (semver), tur ∈ {arac, kutuphane}, amac,
giris (`paket.modul:fonksiyon`; required for `arac`), araclar [{ad, tarif, sema}] (required for `arac`),
izinler {llm, ag}, bagimliliklar [`name==ver`], testler (>= 1 safe relative path), provides [taxonomy id].
"""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from core.gelistirme import ManifestHatasi
from core.gelistirme import paths as gpaths

DOSYA = "manifest.yaml"
SEMA_SURUMU = 1
MAX_BAYT = 64 * 1024            # engineering: manifest file size
TURLER = ("arac", "kutuphane")
IZINLER = ("llm", "ag")
ALANLAR = frozenset({"sema_surumu", "id", "ad", "surum", "tur", "amac", "giris", "araclar", "izinler",
                     "bagimliliklar", "testler", "provides"})
_MAX_LISTE = 64                 # engineering: tools / deps / tests / provides per manifest
_MAX_METIN = 1000
_MAX_DERINLIK = 32              # engineering: nesting depth of a tool schema

_GIRIS_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*")
_ARAC_RE = re.compile(r"[a-z0-9_]{1,40}")
_DEP_RE = re.compile(r"([A-Za-z0-9](?:[A-Za-z0-9._-]{0,98}[A-Za-z0-9])?)==([A-Za-z0-9][A-Za-z0-9.+!_-]{0,62})")
_PROVIDES_RE = re.compile(r"[a-z0-9_.:-]{1,60}")


@dataclass(frozen=True)
class Arac:
    ad: str
    tarif: str
    sema: dict = field(hash=False, compare=True)


@dataclass(frozen=True)
class Manifest:
    id: str
    ad: str
    surum: str
    tur: str
    amac: str
    giris: str
    araclar: tuple
    izinler: dict = field(hash=False)
    bagimliliklar: tuple = ()
    testler: tuple = ()
    provides: tuple = ()

    def deps_hash(self) -> str:
        """Key of the venv dir: sha256 of the normalised, sorted pins (order-free)."""
        lines = sorted(f"{_dep_name(d)}=={d.split('==', 1)[1]}" for d in self.bagimliliklar)
        return hashlib.sha256(("\n".join(lines) + "\n").encode()).hexdigest()


def _dep_name(dep: str) -> str:
    return re.sub(r"[-_.]+", "-", dep.split("==", 1)[0]).lower()


def _err(msg: str) -> ManifestHatasi:
    return ManifestHatasi(f"manifest.yaml: {msg}")


def _text(d: dict, key: str, *, required: bool = True) -> str:
    v = d.get(key)
    if v is None and not required:
        return ""
    if not isinstance(v, str) or not v.strip():
        raise _err(f"'{key}' boş olmayan bir metin olmalı")
    if len(v) > _MAX_METIN:
        raise _err(f"'{key}' çok uzun")
    return v.strip()


def _list(d: dict, key: str) -> list:
    v = d.get(key)
    if v is None:
        return []
    if not isinstance(v, list):
        raise _err(f"'{key}' bir liste olmalı")
    if len(v) > _MAX_LISTE:
        raise _err(f"'{key}' çok uzun")
    return v


def _safe_rel(v) -> str:
    if not isinstance(v, str) or not v.strip():
        raise _err("test yolu boş olmayan bir metin olmalı")
    s = v.strip().replace("\\", "/")
    p = PurePosixPath(s)
    if (s.startswith("/") or ":" in s or ".." in p.parts or s.startswith("~")
            or any(ord(ch) < 32 for ch in s)):
        raise _err(f"test yolu eklentinin içinde göreli olmalı: {v!r}")
    parts = [x for x in p.parts if x not in ("", ".")]
    if not parts:
        raise _err(f"geçersiz test yolu: {v!r}")
    return "/".join(parts)


def _araclar(d: dict) -> tuple:
    out = []
    seen = set()
    for a in _list(d, "araclar"):
        if not isinstance(a, dict) or set(a) - {"ad", "tarif", "sema"}:
            raise _err("her araç {ad, tarif, sema} olmalı")
        ad = a.get("ad")
        if not isinstance(ad, str) or not _ARAC_RE.fullmatch(ad):
            raise _err(f"geçersiz araç adı: {ad!r}")
        if ad in seen:
            raise _err(f"araç adı tekrar ediyor: {ad}")
        seen.add(ad)
        sema = a.get("sema")
        if not isinstance(sema, dict) or sema.get("type") != "object":
            raise _err(f"'{ad}' aracının şeması bir JSON şema nesnesi olmalı (type: object)")
        if not _json_uyumlu(sema, 0):
            raise _err(f"'{ad}' aracının şeması yalnız JSON değerleri içermeli (metin anahtar, liste, sayı...)")
        out.append(Arac(ad=ad, tarif=_text(a, "tarif"), sema=sema))
    return tuple(out)


def _json_uyumlu(v, depth: int) -> bool:
    """Plain JSON only: YAML dates, binary, sets or a too deep tree would break the tool-schema serialisation."""
    if depth > _MAX_DERINLIK:
        return False
    if v is None or isinstance(v, (str, bool, int, float)):
        return True
    if isinstance(v, list):
        return all(_json_uyumlu(x, depth + 1) for x in v)
    if isinstance(v, dict):
        return all(isinstance(k, str) and _json_uyumlu(x, depth + 1) for k, x in v.items())
    return False


def _izinler(d: dict) -> dict:
    v = d.get("izinler") or {}
    if not isinstance(v, dict):
        raise _err("'izinler' bir eşleme olmalı")
    extra = set(v) - set(IZINLER)
    if extra:
        raise _err(f"bilinmeyen izin: {', '.join(sorted(map(str, extra)))} (yalnız llm, ag)")
    out = {}
    for k in IZINLER:
        x = v.get(k, False)
        if not isinstance(x, bool):
            raise _err(f"'izinler.{k}' true ya da false olmalı")
        out[k] = x
    return out


def _deps(d: dict) -> tuple:
    out = []
    seen = set()
    for x in _list(d, "bagimliliklar"):
        if not isinstance(x, str) or not _DEP_RE.fullmatch(x.strip()):
            raise _err(f"bağımlılık 'ad==sürüm' biçiminde sabitlenmeli: {x!r}")
        x = x.strip()
        n = _dep_name(x)
        if n in seen:
            raise _err(f"bağımlılık tekrar ediyor: {n}")
        seen.add(n)
        out.append(x)
    return tuple(out)


def validate(data) -> Manifest:
    """Validate a loaded mapping against schema v1."""
    if not isinstance(data, dict):
        raise _err("kök bir eşleme olmalı")
    if not all(isinstance(k, str) for k in data):
        raise _err("anahtarlar metin olmalı")
    extra = set(data) - ALANLAR
    if extra:
        raise _err(f"bilinmeyen alan: {', '.join(sorted(extra))}")
    if data.get("sema_surumu", SEMA_SURUMU) != SEMA_SURUMU:
        raise _err(f"sema_surumu {SEMA_SURUMU} olmalı")
    eid = data.get("id")
    try:
        gpaths.check_id(eid)
        surum = gpaths.check_surum(str(data.get("surum")) if isinstance(data.get("surum"), str) else "")
    except ValueError as e:
        raise _err(str(e)) from None
    tur = data.get("tur")
    if tur not in TURLER:
        raise _err(f"'tur' şunlardan biri olmalı: {', '.join(TURLER)}")
    giris = _text(data, "giris", required=(tur == "arac"))
    if giris and not _GIRIS_RE.fullmatch(giris):
        raise _err("'giris' 'paket.modul:fonksiyon' biçiminde olmalı")
    araclar = _araclar(data)
    if tur == "arac" and not araclar:
        raise _err("'arac' türünde en az bir araç tanımlanmalı")
    testler = tuple(dict.fromkeys(_safe_rel(t) for t in _list(data, "testler")))
    if not testler:
        raise _err("en az bir test gerekli ('testler')")
    provides = []
    for p in _list(data, "provides"):
        if not isinstance(p, str) or not _PROVIDES_RE.fullmatch(p):
            raise _err(f"geçersiz provides: {p!r}")
        provides.append(p)
    return Manifest(id=eid, ad=_text(data, "ad"), surum=surum, tur=tur, amac=_text(data, "amac"), giris=giris,
                    araclar=araclar, izinler=_izinler(data), bagimliliklar=_deps(data), testler=testler,
                    provides=tuple(provides))


def parse(text: str) -> Manifest:
    if not isinstance(text, str):
        raise _err("metin değil")
    if len(text.encode("utf-8", "replace")) > MAX_BAYT:
        raise _err("dosya çok büyük")
    import yaml

    class _Yukleyici(yaml.SafeLoader):
        """No anchors/aliases: a 64 KB alias tree ("billion laughs") expands exponentially when serialised."""

        def compose_node(self, parent, index):
            if self.check_event(yaml.AliasEvent):
                raise yaml.composer.ComposerError(None, None, "takma ad (alias) kullanılamaz",
                                                  self.peek_event().start_mark)
            return super().compose_node(parent, index)

    try:
        data = yaml.load(text, Loader=_Yukleyici)  # noqa: S506 - SafeLoader subclass
    except yaml.YAMLError as e:
        raise _err(f"YAML okunamadı ({type(e).__name__})") from None
    except RecursionError:
        raise _err("YAML çok derin") from None
    return validate(data)


def load(top: Path | str) -> Manifest:
    """Read and validate `<top>/manifest.yaml`; every declared test path must exist inside `top` (no links)."""
    top = Path(top)
    f = top / DOSYA
    if gpaths.is_link(f) or not f.is_file():
        raise _err("bulunamadı")
    try:
        with open(f, "rb") as fh:
            raw = fh.read(MAX_BAYT + 1)
        if len(raw) > MAX_BAYT:
            raise _err("dosya çok büyük")
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise _err(f"okunamadı ({type(e).__name__})") from None
    m = parse(text)
    for t in m.testler:
        p = top / t
        if gpaths.is_link(p) or not gpaths.inside(p, top) or not os.path.exists(p):
            raise _err(f"test bulunamadı: {t}")
    return m
