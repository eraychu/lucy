"""Extension registry (ADR-056): the single authority for Lucy's extensions, versions, tested snapshots, jobs and
CORE proposals. SQLite in the memory DB (`memory/db.py`: temp DB under tests, the real `jarvis.db` only in Lucy's
process). Single writer: this module. Folders are written by promote/backup/snapshot (S5); this module only checks
them in `reconcile`.

States (transitions are validated; anything else -> `GecisHatasi`):
- eklenti: aday -> etkin -> devre_disi | emekli; supheli is terminal for Lucy.
- snapshot: aday -> test_ediliyor -> gecti | kaldi; gecti -> terfi_edildi (only through `terfi_isaretle`);
  supheli is terminal (a refused snapshot cannot be laundered by re-adding the same tree).
- surum: etkin / geri_yuklendi (active), pasif, bozuk, geri_alindi, elle_degisti, emekli. The active version is the
  `eklenti.aktif_surum` pointer; `terfi_isaretle` and `geri_al` flip it in ONE transaction.
- is: calisiyor -> bitti | hata -> alindi (the result text is dropped on fetch; fetched rows are pruned).
- cekirdek_onerisi: hazirlaniyor -> inceleme_bekliyor | supheli | terk; inceleme_bekliyor -> birlesti | reddedildi
  | terk.
`reconcile()` runs once per process on first use: stale `test_ediliyor` / `calisiyor` rows of a dead process,
leftover `.part` dirs, and a missing or mismatched active version folder (restored from its verified zip by
`core.gelistirme.backup.restore_version(eid, surum, yedek_yolu, yedek_hash) -> bool` when S5 provides it).
`nesil()` is a per-process generation counter bumped on every write (S7 caches its prompt line by it).
Privacy: `bekleyen_isler` returns CORE-made labels only (job id, extension id, islem, state), never extension text.
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
import time
import uuid

from core.gelistirme import BaglantiVar, GecisHatasi, GelistirmeHatasi, GsecKapali
from core.gelistirme import paths as gpaths

EKLENTI_TABLOSU = "gelistirme_eklenti"
SURUM_TABLOSU = "gelistirme_surum"
SNAPSHOT_TABLOSU = "gelistirme_snapshot"
IS_TABLOSU = "gelistirme_is"
ONERI_TABLOSU = "gelistirme_cekirdek_onerisi"

SONUC_MAX = 20_000        # engineering: stored job result characters
ALINDI_SAKLA = 50         # engineering: fetched job rows kept (labels only)
_KAYNAK_MAX = 500
_NEDEN_MAX = 500
_ISLEM_RE = re.compile(r"[a-z_]{1,20}")

_EKLENTI_GECIS = {
    "aday": {"etkin", "emekli", "supheli"},
    "etkin": {"devre_disi", "emekli", "supheli", "etkin"},
    "devre_disi": {"etkin", "emekli", "supheli"},
    "emekli": {"etkin", "aday"},
    "supheli": set(),
}
_SNAPSHOT_GECIS = {
    "aday": {"test_ediliyor", "supheli"},
    "test_ediliyor": {"gecti", "kaldi", "aday", "supheli"},
    "gecti": {"test_ediliyor", "supheli"},          # -> terfi_edildi only via terfi_isaretle
    "kaldi": {"test_ediliyor", "supheli"},
    "terfi_edildi": set(),
    "supheli": set(),
}
_AKTIF = ("etkin", "geri_yuklendi")
_SURUM_GECIS = {
    "etkin": {"pasif", "bozuk", "geri_alindi", "elle_degisti", "geri_yuklendi", "emekli"},
    "geri_yuklendi": {"etkin", "pasif", "bozuk", "geri_alindi", "elle_degisti", "emekli"},
    "pasif": {"etkin", "emekli", "elle_degisti"},
    "geri_alindi": {"etkin", "emekli"},
    "elle_degisti": {"geri_yuklendi", "bozuk", "emekli", "pasif"},
    "bozuk": {"emekli"},
    "emekli": set(),
}
_IS_GECIS = {"calisiyor": {"bitti", "hata"}, "bitti": {"alindi"}, "hata": {"alindi"}, "alindi": set()}
_ONERI_GECIS = {
    "hazirlaniyor": {"inceleme_bekliyor", "supheli", "terk"},
    "inceleme_bekliyor": {"birlesti", "reddedildi", "terk"},
    "supheli": {"terk"},
    "birlesti": set(), "reddedildi": set(), "terk": set(),
}

_LOCK = threading.RLock()
_RECONCILED: set[str] = set()
_NESIL = [0]


def _surec_token() -> str:
    ct = 0.0
    try:
        import psutil

        ct = float(psutil.Process(os.getpid()).create_time())
    except (ImportError, OSError, ValueError, AttributeError):
        ct = 0.0
    return f"{os.getpid()}:{ct:.2f}"


_SUREC = _surec_token()


def _canli(token: str | None) -> bool:
    """The process that wrote `token` is still running (our own process always is)."""
    if not token:
        return False
    if token == _SUREC:
        return True
    try:
        pid_s, ct_s = token.split(":", 1)
        pid, ct = int(pid_s), float(ct_s)
    except ValueError:
        return False
    try:
        import psutil
    except ImportError:
        return False
    try:
        if not psutil.pid_exists(pid):
            return False
        return abs(float(psutil.Process(pid).create_time()) - ct) < 1.0
    except psutil.AccessDenied:
        return True     # cannot tell: leave the row to its owner
    except (psutil.Error, OSError, ValueError):
        return False


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "gelistirme", msg)
    except (ImportError, OSError, ValueError, TypeError):
        pass


def _reset_for_tests() -> None:
    from memory import db

    with _LOCK:
        _RECONCILED.clear()
        db.reset_once_for_tests()
    gpaths._reset_for_tests()


def nesil() -> int:
    return _NESIL[0]


def _bump() -> None:
    with _LOCK:
        _NESIL[0] += 1


# ---------------------------------------------------------------- schema / connection
_DDL = f"""
CREATE TABLE IF NOT EXISTS {EKLENTI_TABLOSU}(
  id TEXT PRIMARY KEY, durum TEXT NOT NULL, aktif_surum TEXT, onceki_surum TEXT,
  kaynak TEXT NOT NULL DEFAULT 'lucy', neden TEXT NOT NULL DEFAULT '',
  olusturma REAL NOT NULL, guncelleme REAL NOT NULL);
CREATE TABLE IF NOT EXISTS {SNAPSHOT_TABLOSU}(
  id INTEGER PRIMARY KEY AUTOINCREMENT, eklenti TEXT NOT NULL REFERENCES {EKLENTI_TABLOSU}(id),
  tree_hash TEXT NOT NULL, kaynak TEXT NOT NULL, boyut INTEGER NOT NULL, durum TEXT NOT NULL, surec TEXT,
  neden TEXT NOT NULL DEFAULT '', olusturma REAL NOT NULL, guncelleme REAL NOT NULL,
  UNIQUE(eklenti, tree_hash));
CREATE TABLE IF NOT EXISTS {SURUM_TABLOSU}(
  eklenti TEXT NOT NULL REFERENCES {EKLENTI_TABLOSU}(id), surum TEXT NOT NULL, tree_hash TEXT NOT NULL,
  snapshot_id INTEGER REFERENCES {SNAPSHOT_TABLOSU}(id), durum TEXT NOT NULL, yedek_yolu TEXT, yedek_hash TEXT,
  neden TEXT NOT NULL DEFAULT '', terfi_at REAL NOT NULL, guncelleme REAL NOT NULL,
  PRIMARY KEY(eklenti, surum));
CREATE TABLE IF NOT EXISTS {IS_TABLOSU}(
  id TEXT PRIMARY KEY, eklenti TEXT NOT NULL REFERENCES {EKLENTI_TABLOSU}(id), islem TEXT NOT NULL,
  durum TEXT NOT NULL, surec TEXT, sonuc TEXT, kirpildi INTEGER NOT NULL DEFAULT 0,
  baslama REAL NOT NULL, bitis REAL, alindi_at REAL);
CREATE INDEX IF NOT EXISTS {IS_TABLOSU}_durum ON {IS_TABLOSU}(durum);
CREATE TABLE IF NOT EXISTS {ONERI_TABLOSU}(
  slug TEXT PRIMARY KEY, durum TEXT NOT NULL, amac TEXT NOT NULL DEFAULT '', ref TEXT, commit_sha TEXT,
  base_head TEXT, neden TEXT NOT NULL DEFAULT '', olusturma REAL NOT NULL, guncelleme REAL NOT NULL);
"""


def _hazirla() -> None:
    from memory import db

    p = db.default_path()

    def ddl() -> None:
        with db.connect(p) as c:
            c.executescript(_DDL)
            cols = {r[1] for r in c.execute(f"PRAGMA table_info({ONERI_TABLOSU})").fetchall()}  # noqa: S608
            if "base_head" not in cols:
                c.execute(f"ALTER TABLE {ONERI_TABLOSU} ADD COLUMN base_head TEXT")  # noqa: S608

    db.run_once("gelistirme.kayit.v2", p, ddl)
    key = os.path.normcase(str(p))
    with _LOCK:
        if key in _RECONCILED:
            return
        _RECONCILED.add(key)    # before reconcile: its own queries must not recurse
    try:
        reconcile()
    except (GelistirmeHatasi, OSError, sqlite3.Error, ValueError) as e:
        _log("warning", f"kayıt uzlaştırma başarısız: {type(e).__name__}: {e}")


def _db() -> sqlite3.Connection:
    """`with _db() as c:` = one transaction + close (memory/db.connect). G-SEC: in Lucy's process while
    `autonomy.enabled()` is false -> `GsecKapali` (no schema in jarvis.db, no reconcile, no read or write)."""
    from core import gelistirme
    from memory import db

    gelistirme.gsec_kontrol(real=gpaths._real_mode())
    _hazirla()
    return db.connect(rows=True)


def _now() -> float:
    return time.time()


def _row(r) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    if "commit_sha" in d:
        d["commit"] = d.pop("commit_sha")
    if "kirpildi" in d:
        d["kirpildi"] = bool(d["kirpildi"])
    return d


def _gecis(tablo: dict, eski: str, yeni: str, what: str) -> None:
    if yeni not in tablo:
        raise GecisHatasi(f"bilinmeyen {what} durumu: {yeni!r}")
    if yeni not in tablo.get(eski, set()):
        raise GecisHatasi(f"{what} {eski} -> {yeni} geçişi yapılamaz")


def _short(s: str, n: int) -> str:
    return str(s or "")[:n]


# ---------------------------------------------------------------- eklenti
def eklenti_ekle(eid: str, *, kaynak: str = "lucy") -> None:
    gpaths.check_id(eid)
    t = _now()
    with _LOCK, _db() as c:
        cur = c.execute(f"INSERT OR IGNORE INTO {EKLENTI_TABLOSU}(id, durum, kaynak, olusturma, guncelleme) "  # noqa: S608
                        "VALUES (?, 'aday', ?, ?, ?)", (eid, _short(kaynak, _KAYNAK_MAX), t, t))
        changed = cur.rowcount > 0
    if changed:
        _bump()


def eklenti(eid: str) -> dict | None:
    with _db() as c:
        return _row(c.execute(f"SELECT * FROM {EKLENTI_TABLOSU} WHERE id=?", (eid,)).fetchone())  # noqa: S608


def eklentiler() -> list[dict]:
    with _db() as c:
        return [_row(r) for r in c.execute(f"SELECT * FROM {EKLENTI_TABLOSU} ORDER BY id")]  # noqa: S608


def eklenti_durum(eid: str, yeni: str, *, neden: str = "") -> None:
    with _LOCK, _db() as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute(f"SELECT durum FROM {EKLENTI_TABLOSU} WHERE id=?", (eid,)).fetchone()  # noqa: S608
        if r is None:
            raise GecisHatasi(f"eklenti yok: {eid}")
        _gecis(_EKLENTI_GECIS, r["durum"], yeni, "eklenti")
        c.execute(f"UPDATE {EKLENTI_TABLOSU} SET durum=?, neden=?, guncelleme=? WHERE id=?",  # noqa: S608
                  (yeni, _short(neden, _NEDEN_MAX), _now(), eid))
    _bump()


def kaldir(eid: str, *, neden: str = "") -> None:
    """Retire an extension (`emekli`): the active version -> `pasif` and is kept as `onceki_surum` (the pointer is
    cleared); folders and zips stay."""
    with _LOCK, _db() as c:
        c.execute("BEGIN IMMEDIATE")
        e = c.execute(f"SELECT * FROM {EKLENTI_TABLOSU} WHERE id=?", (eid,)).fetchone()  # noqa: S608
        if e is None:
            raise GecisHatasi(f"eklenti yok: {eid}")
        _gecis(_EKLENTI_GECIS, e["durum"], "emekli", "eklenti")
        t = _now()
        if e["aktif_surum"]:
            c.execute(f"UPDATE {SURUM_TABLOSU} SET durum='pasif', guncelleme=? "  # noqa: S608
                      f"WHERE eklenti=? AND surum=? AND durum IN ('etkin','geri_yuklendi')", (t, eid, e["aktif_surum"]))
        c.execute(f"UPDATE {EKLENTI_TABLOSU} SET durum='emekli', onceki_surum=COALESCE(aktif_surum, onceki_surum), "  # noqa: S608
                  "aktif_surum=NULL, neden=?, guncelleme=? WHERE id=?", (_short(neden, _NEDEN_MAX), t, eid))
    _bump()


# ---------------------------------------------------------------- snapshot
def snapshot_ekle(eid: str, tree_hash: str, *, kaynak: str, boyut: int) -> int:
    """Record a CORE-made snapshot (`staging/<id>/<treehash>/`); the same tree returns the existing row."""
    gpaths.check_id(eid)
    gpaths.check_hash(tree_hash)
    t = _now()
    with _LOCK, _db() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute(f"SELECT 1 FROM {EKLENTI_TABLOSU} WHERE id=?", (eid,)).fetchone() is None:  # noqa: S608
            raise GecisHatasi(f"eklenti yok: {eid}")
        r = c.execute(f"SELECT id FROM {SNAPSHOT_TABLOSU} WHERE eklenti=? AND tree_hash=?",  # noqa: S608
                      (eid, tree_hash)).fetchone()
        if r is not None:
            return int(r["id"])
        cur = c.execute(f"INSERT INTO {SNAPSHOT_TABLOSU}(eklenti, tree_hash, kaynak, boyut, durum, olusturma, "  # noqa: S608
                        "guncelleme) VALUES (?, ?, ?, ?, 'aday', ?, ?)",
                        (eid, tree_hash, _short(kaynak, _KAYNAK_MAX), int(boyut), t, t))
        sid = int(cur.lastrowid)
    _bump()
    return sid


def snapshot(sid: int) -> dict | None:
    with _db() as c:
        return _row(c.execute(f"SELECT * FROM {SNAPSHOT_TABLOSU} WHERE id=?", (int(sid),)).fetchone())  # noqa: S608


def snapshotlar(eid: str) -> list[dict]:
    with _db() as c:
        return [_row(r) for r in c.execute(f"SELECT * FROM {SNAPSHOT_TABLOSU} WHERE eklenti=? ORDER BY id",  # noqa: S608
                                           (eid,))]


def snapshot_durum(sid: int, yeni: str, *, neden: str = "") -> None:
    with _LOCK, _db() as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute(f"SELECT durum FROM {SNAPSHOT_TABLOSU} WHERE id=?", (int(sid),)).fetchone()  # noqa: S608
        if r is None:
            raise GecisHatasi(f"anlık kopya yok: {sid}")
        _gecis(_SNAPSHOT_GECIS, r["durum"], yeni, "anlık kopya")
        c.execute(f"UPDATE {SNAPSHOT_TABLOSU} SET durum=?, surec=?, neden=?, guncelleme=? WHERE id=?",  # noqa: S608
                  (yeni, _SUREC if yeni == "test_ediliyor" else None, _short(neden, _NEDEN_MAX), _now(), int(sid)))
    _bump()


# ---------------------------------------------------------------- versions / pointer
def terfi_isaretle(eid: str, surum: str, snapshot_id: int, tree_hash: str, *, yedek_yolu: str,
                   yedek_hash: str) -> None:
    """ONE transaction: new version row `etkin`, previous active -> `pasif` (+ `onceki_surum`), snapshot ->
    `terfi_edildi`, pointer flipped. Only a `gecti` snapshot of this extension whose hash equals `tree_hash`."""
    gpaths.check_id(eid)
    gpaths.check_surum(surum)
    gpaths.check_hash(tree_hash)
    t = _now()
    with _LOCK, _db() as c:
        c.execute("BEGIN IMMEDIATE")
        e = c.execute(f"SELECT * FROM {EKLENTI_TABLOSU} WHERE id=?", (eid,)).fetchone()  # noqa: S608
        if e is None:
            raise GecisHatasi(f"eklenti yok: {eid}")
        if e["durum"] != "etkin":
            _gecis(_EKLENTI_GECIS, e["durum"], "etkin", "eklenti")
        s = c.execute(f"SELECT * FROM {SNAPSHOT_TABLOSU} WHERE id=?", (int(snapshot_id),)).fetchone()  # noqa: S608
        if s is None or s["eklenti"] != eid:
            raise GecisHatasi("anlık kopya bu eklentinin değil")
        if s["durum"] != "gecti":
            raise GecisHatasi(f"yalnız testi geçmiş anlık kopya terfi eder (durum: {s['durum']})")
        if s["tree_hash"] != tree_hash:
            raise GecisHatasi("test edilen ile terfi edilen aynı değil (özet farklı)")
        if c.execute(f"SELECT 1 FROM {SURUM_TABLOSU} WHERE eklenti=? AND surum=?",  # noqa: S608
                     (eid, surum)).fetchone() is not None:
            raise GecisHatasi(f"sürüm zaten var: {surum}")
        old = e["aktif_surum"]
        if old:
            c.execute(f"UPDATE {SURUM_TABLOSU} SET durum='pasif', guncelleme=? "  # noqa: S608
                      f"WHERE eklenti=? AND surum=? AND durum IN ('etkin','geri_yuklendi')", (t, eid, old))
        c.execute(f"INSERT INTO {SURUM_TABLOSU}(eklenti, surum, tree_hash, snapshot_id, durum, yedek_yolu, "  # noqa: S608
                  "yedek_hash, terfi_at, guncelleme) VALUES (?, ?, ?, ?, 'etkin', ?, ?, ?, ?)",
                  (eid, surum, tree_hash, int(snapshot_id), _short(yedek_yolu, _KAYNAK_MAX),
                   _short(yedek_hash, 128), t, t))
        c.execute(f"UPDATE {SNAPSHOT_TABLOSU} SET durum='terfi_edildi', surec=NULL, guncelleme=? WHERE id=?",  # noqa: S608
                  (t, int(snapshot_id)))
        c.execute(f"UPDATE {EKLENTI_TABLOSU} SET durum='etkin', aktif_surum=?, onceki_surum=?, neden='', "  # noqa: S608
                  "guncelleme=? WHERE id=?", (surum, old or e["onceki_surum"], t, eid))
    _bump()


def geri_al(eid: str, *, neden: str, hedef: str | None = None, bozuk: bool = True) -> str | None:
    """ONE transaction: the active version -> `bozuk` (or `geri_alindi`), `hedef` (default `onceki_surum`)
    -> `etkin`. No usable target -> the extension is disabled (`devre_disi`). Returns the new active version."""
    with _LOCK, _db() as c:
        c.execute("BEGIN IMMEDIATE")
        e = c.execute(f"SELECT * FROM {EKLENTI_TABLOSU} WHERE id=?", (eid,)).fetchone()  # noqa: S608
        if e is None:
            raise GecisHatasi(f"eklenti yok: {eid}")
        if e["durum"] not in ("etkin", "devre_disi"):
            raise GecisHatasi(f"eklenti {e['durum']}: geri alınamaz")
        t = _now()
        cur = e["aktif_surum"]
        if cur:
            c.execute(f"UPDATE {SURUM_TABLOSU} SET durum=?, neden=?, guncelleme=? WHERE eklenti=? AND surum=?",  # noqa: S608
                      ("bozuk" if bozuk else "geri_alindi", _short(neden, _NEDEN_MAX), t, eid, cur))
        target = hedef or e["onceki_surum"]
        row = None
        if target and target != cur:
            row = c.execute(f"SELECT * FROM {SURUM_TABLOSU} WHERE eklenti=? AND surum=?",  # noqa: S608
                            (eid, target)).fetchone()
            if row is not None and row["durum"] not in ("pasif", "geri_alindi"):
                row = None
        if row is None:
            if hedef:
                raise GecisHatasi(f"geri dönülecek sürüm kullanılamaz: {hedef}")
            c.execute(f"UPDATE {EKLENTI_TABLOSU} SET durum='devre_disi', aktif_surum=NULL, "  # noqa: S608
                      "onceki_surum=NULL, neden=?, guncelleme=? WHERE id=?", (_short(neden, _NEDEN_MAX), t, eid))
            new = None
        else:
            new = row["surum"]
            c.execute(f"UPDATE {SURUM_TABLOSU} SET durum='etkin', guncelleme=? WHERE eklenti=? AND surum=?",  # noqa: S608
                      (t, eid, new))
            nxt = c.execute(f"SELECT surum FROM {SURUM_TABLOSU} WHERE eklenti=? AND durum='pasif' AND surum<>? "  # noqa: S608
                            "ORDER BY terfi_at DESC LIMIT 1", (eid, new)).fetchone()
            c.execute(f"UPDATE {EKLENTI_TABLOSU} SET durum='etkin', aktif_surum=?, onceki_surum=?, neden=?, "  # noqa: S608
                      "guncelleme=? WHERE id=?", (new, nxt["surum"] if nxt else None, _short(neden, _NEDEN_MAX),
                                                  t, eid))
    _bump()
    return new


def surum_durum(eid: str, surum: str, yeni: str, *, neden: str = "") -> None:
    with _LOCK, _db() as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute(f"SELECT durum FROM {SURUM_TABLOSU} WHERE eklenti=? AND surum=?",  # noqa: S608
                      (eid, surum)).fetchone()
        if r is None:
            raise GecisHatasi(f"sürüm yok: {eid} {surum}")
        _gecis(_SURUM_GECIS, r["durum"], yeni, "sürüm")
        c.execute(f"UPDATE {SURUM_TABLOSU} SET durum=?, neden=?, guncelleme=? WHERE eklenti=? AND surum=?",  # noqa: S608
                  (yeni, _short(neden, _NEDEN_MAX), _now(), eid, surum))
    _bump()


def surumler(eid: str) -> list[dict]:
    with _db() as c:
        return [_row(r) for r in c.execute(f"SELECT * FROM {SURUM_TABLOSU} WHERE eklenti=? "  # noqa: S608
                                           "ORDER BY terfi_at, surum", (eid,))]


# ---------------------------------------------------------------- jobs
def is_baslat(eid: str, islem: str) -> str:
    gpaths.check_id(eid)
    if not isinstance(islem, str) or not _ISLEM_RE.fullmatch(islem):
        raise ValueError(f"geçersiz işlem: {islem!r}")
    jid = uuid.uuid4().hex[:16]
    with _LOCK, _db() as c:
        c.execute(f"INSERT INTO {IS_TABLOSU}(id, eklenti, islem, durum, surec, baslama) "  # noqa: S608
                  "VALUES (?, ?, ?, 'calisiyor', ?, ?)", (jid, eid, islem, _SUREC, _now()))
    _bump()
    return jid


def is_bitir(jid: str, sonuc: str, *, hata: bool = False) -> None:
    """Store a job's result (size-capped; extension output is external data for whoever fetches it)."""
    text = str(sonuc or "")
    kirp = len(text) > SONUC_MAX
    with _LOCK, _db() as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute(f"SELECT durum FROM {IS_TABLOSU} WHERE id=?", (jid,)).fetchone()  # noqa: S608
        if r is None:
            raise GecisHatasi(f"iş yok: {jid}")
        yeni = "hata" if hata else "bitti"
        _gecis(_IS_GECIS, r["durum"], yeni, "iş")
        c.execute(f"UPDATE {IS_TABLOSU} SET durum=?, sonuc=?, kirpildi=?, surec=NULL, bitis=? WHERE id=?",  # noqa: S608
                  (yeni, text[:SONUC_MAX], int(kirp), _now(), jid))
    _bump()


def is_kaydi(jid: str) -> dict | None:
    """A job row without its result text."""
    with _db() as c:
        r = c.execute(f"SELECT id, eklenti, islem, durum, kirpildi, baslama, bitis, alindi_at FROM {IS_TABLOSU} "  # noqa: S608
                      "WHERE id=?", (jid,)).fetchone()
        return _row(r)


def is_al(jid: str) -> dict | None:
    """Fetch a finished job: returns its row WITH the result once, then the stored text is dropped (`alindi`) and
    old fetched rows are pruned. A running / already fetched job returns its row without a result."""
    with _LOCK, _db() as c:
        c.execute("BEGIN IMMEDIATE")
        r = _row(c.execute(f"SELECT * FROM {IS_TABLOSU} WHERE id=?", (jid,)).fetchone())  # noqa: S608
        if r is None or r["durum"] not in ("bitti", "hata"):
            return r
        c.execute(f"UPDATE {IS_TABLOSU} SET durum='alindi', sonuc=NULL, alindi_at=? WHERE id=?",  # noqa: S608
                  (_now(), jid))
        c.execute(f"DELETE FROM {IS_TABLOSU} WHERE durum='alindi' AND id NOT IN "  # noqa: S608
                  f"(SELECT id FROM {IS_TABLOSU} WHERE durum='alindi' ORDER BY alindi_at DESC LIMIT ?)",
                  (ALINDI_SAKLA,))
    _bump()
    return r


def bekleyen_isler() -> list[dict]:
    """Finished, not yet fetched jobs: CORE-made labels only (never extension-produced text)."""
    with _db() as c:
        return [{"is_id": r["id"], "eklenti": r["eklenti"], "islem": r["islem"], "durum": r["durum"]}
                for r in c.execute(f"SELECT id, eklenti, islem, durum FROM {IS_TABLOSU} "  # noqa: S608
                                   "WHERE durum IN ('bitti','hata') ORDER BY bitis, id")]


# ---------------------------------------------------------------- CORE proposals
def oneri_ekle(slug: str, *, amac: str, base_head: str | None = None) -> None:
    gpaths.check_slug(slug)
    t = _now()
    with _LOCK, _db() as c:
        cur = c.execute(f"INSERT OR IGNORE INTO {ONERI_TABLOSU}(slug, durum, amac, base_head, olusturma, guncelleme) "  # noqa: S608
                        "VALUES (?, 'hazirlaniyor', ?, ?, ?, ?)",
                        (slug, _short(amac, _NEDEN_MAX), base_head, t, t))
        if cur.rowcount == 0:
            raise GecisHatasi(f"bu öneri adı kullanılmış: {slug}")
    _bump()


def oneri_taban(slug: str, base_head: str) -> None:
    """Persist `base_head` on an existing proposal row only if not yet recorded (never overwrites)."""
    gpaths.check_slug(slug)
    with _LOCK, _db() as c:
        cur = c.execute(f"UPDATE {ONERI_TABLOSU} SET base_head=?, guncelleme=? "  # noqa: S608
                        "WHERE slug=? AND base_head IS NULL", (base_head, _now(), slug))
        changed = cur.rowcount > 0
    if changed:
        _bump()


def oneri_durum(slug: str, yeni: str, *, ref: str | None = None, commit: str | None = None,
                neden: str = "") -> None:
    with _LOCK, _db() as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute(f"SELECT durum FROM {ONERI_TABLOSU} WHERE slug=?", (slug,)).fetchone()  # noqa: S608
        if r is None:
            raise GecisHatasi(f"öneri yok: {slug}")
        _gecis(_ONERI_GECIS, r["durum"], yeni, "öneri")
        c.execute(f"UPDATE {ONERI_TABLOSU} SET durum=?, ref=COALESCE(?, ref), commit_sha=COALESCE(?, commit_sha), "  # noqa: S608
                  "neden=?, guncelleme=? WHERE slug=?", (yeni, ref, commit, _short(neden, _NEDEN_MAX), _now(), slug))
    _bump()


def oneri(slug: str) -> dict | None:
    with _db() as c:
        return _row(c.execute(f"SELECT * FROM {ONERI_TABLOSU} WHERE slug=?", (slug,)).fetchone())  # noqa: S608


def oneriler() -> list[dict]:
    with _db() as c:
        return [_row(r) for r in c.execute(f"SELECT * FROM {ONERI_TABLOSU} ORDER BY olusturma")]  # noqa: S608


# ---------------------------------------------------------------- reconcile
def _default_restore(eid: str, surum: str, yedek_yolu: str, yedek_hash: str) -> bool:
    try:
        from core.gelistirme import backup  # S5
    except ImportError:
        return False
    fn = getattr(backup, "restore_version", None)
    return bool(fn(eid, surum, yedek_yolu, yedek_hash)) if callable(fn) else False


def _remove_parts(r) -> int:
    """Remove leftover `<name>.part` dirs at `extensions/<id>/` and `staging/<id>/` (CORE's own temp copies). A
    link (including a dangling junction) is removed as a link via `snapshot.sil` (never entered)."""
    from core.gelistirme import snapshot as gsnap

    n = 0
    for top in ("extensions", "staging"):
        base = r / top
        if gpaths.is_link(base) or not base.is_dir():
            continue
        for d in base.iterdir():
            if gpaths.is_link(d) or not d.is_dir():
                continue
            for p in d.iterdir():
                if not p.name.endswith(gpaths.PART) or not gpaths.inside(d, r):
                    continue
                try:
                    gsnap.sil(p, d)
                    n += 1
                except (OSError, GelistirmeHatasi) as e:
                    _log("warning", f".part kaldırılamadı: {p.name}: {e}")
    return n


def _folder_ok(eid: str, surum: str, h: str) -> bool:
    try:
        d = gpaths.version_dir(eid, surum)
        return d.is_dir() and not gpaths.is_link(d) and gpaths.tree_hash(d, cache=False) == h
    except (OSError, ValueError, BaglantiVar, GelistirmeHatasi):
        return False


def reconcile(restore_fn=None) -> dict:
    """Bring the registry and the disk back in line after a crash or a manual change (Lucy's own area; no
    question). Folder repair runs only when the root exists and G-SEC allows it."""
    out = {"test": 0, "is": 0, "part": 0, "geri_yuklendi": 0, "elle_degisti": 0}
    with _LOCK, _db() as c:
        for r in c.execute(f"SELECT id, surec FROM {SNAPSHOT_TABLOSU} WHERE durum='test_ediliyor'").fetchall():  # noqa: S608
            if not _canli(r["surec"]):
                c.execute(f"UPDATE {SNAPSHOT_TABLOSU} SET durum='aday', surec=NULL, neden=?, guncelleme=? "  # noqa: S608
                          "WHERE id=?", ("test yarım kaldı (süreç kapandı)", _now(), r["id"]))
                out["test"] += 1
        for r in c.execute(f"SELECT id, surec FROM {IS_TABLOSU} WHERE durum='calisiyor'").fetchall():  # noqa: S608
            if not _canli(r["surec"]):
                c.execute(f"UPDATE {IS_TABLOSU} SET durum='hata', surec=NULL, sonuc=?, bitis=? WHERE id=?",  # noqa: S608
                          ("iş yarım kaldı: süreç kapandı", _now(), r["id"]))
                out["is"] += 1
        aktif = c.execute(f"SELECT s.eklenti, s.surum, s.tree_hash, s.durum, s.yedek_yolu, s.yedek_hash "  # noqa: S608
                          f"FROM {EKLENTI_TABLOSU} e JOIN {SURUM_TABLOSU} s "
                          "ON s.eklenti=e.id AND s.surum=e.aktif_surum WHERE e.durum='etkin'").fetchall()
    r = gpaths.root()
    folders = r is not None and r.is_dir() and not gpaths.is_link(r)
    if folders:
        try:
            from core import gelistirme

            gelistirme.gsec_kontrol(real=gpaths._real_mode())
        except GsecKapali:
            folders = False
    if folders:
        out["part"] = _remove_parts(r)
        restore = restore_fn or _default_restore
        for a in aktif:
            if _folder_ok(a["eklenti"], a["surum"], a["tree_hash"]):
                continue
            try:
                done = bool(restore(a["eklenti"], a["surum"], a["yedek_yolu"], a["yedek_hash"]))
            except (OSError, ValueError, GelistirmeHatasi) as e:
                _log("warning", f"geri yükleme başarısız: {a['eklenti']} {a['surum']}: {type(e).__name__}")
                done = False
            yeni = "geri_yuklendi" if done and _folder_ok(a["eklenti"], a["surum"], a["tree_hash"]) else "elle_degisti"
            if yeni != a["durum"]:
                try:
                    surum_durum(a["eklenti"], a["surum"], yeni, neden="klasör eksik ya da değişmiş")
                    out[yeni] += 1
                except GecisHatasi:
                    pass
            _log("warning", f"etkin sürüm klasörü uyuşmuyor: {a['eklenti']} {a['surum']} -> {yeni}")
    if out["test"] or out["is"]:
        _bump()
    return out
