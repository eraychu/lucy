"""CORE side of the sandbox IPC (ADR-056 S6.2, protocol v1: one JSON object per line; see `boot_src`).

Everything that arrives here was produced by an extension: it is external data, validated for shape only (never
interpreted as an instruction; S6 wraps results with `provenance.note_content`). A line longer than `SATIR_SINIRI`,
undecodable bytes, invalid JSON, a non-object, an unknown `tur` or a malformed field is a protocol error: the runner
kills the job (`ProtokolHatasi`). Error messages never quote extension values (the runner's `neden` is CORE-made).
Text fields are cut to `METIN_SINIRI` characters.
No process is started here (§1.7); the reader threads only read pipes the sandbox already opened.
"""
from __future__ import annotations

import json
import queue
import re
import threading
from collections import deque

from core.gelistirme import GelistirmeHatasi
from core.gelistirme.boot_src import CORE_MESAJLARI, EXT_MESAJLARI, METIN_SINIRI, PROTOKOL, SATIR_SINIRI

METIN_SATIR_SINIRI = 8192      # engineering: bytes of one stderr / text-mode stdout line kept (rest is the next line)
_ISTEK_ID_MAX = 1 << 31
_API_AD_RE = re.compile(r"[a-z][a-z0-9_]{0,29}")      # one api call name; CORE decides which names exist


class ProtokolHatasi(GelistirmeHatasi):
    """An extension broke protocol v1 (the runner kills the job)."""


def _metin(v, alan: str) -> str:
    if v is None:
        return ""
    if not isinstance(v, str):
        raise ProtokolHatasi(f"'{alan}' metin değil")
    return v[:METIN_SINIRI]


def coz(satir: bytes) -> dict:
    """Parse and validate one extension -> CORE line. Returns a fresh dict with only the known fields."""
    if not isinstance(satir, (bytes, bytearray)):
        raise ProtokolHatasi("satır bayt değil")
    if len(satir) > SATIR_SINIRI:
        raise ProtokolHatasi("satır sınırı aşıldı")
    try:
        m = json.loads(bytes(satir).decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as e:
        raise ProtokolHatasi(f"çözülemeyen satır ({type(e).__name__})") from None
    if not isinstance(m, dict):
        raise ProtokolHatasi("mesaj bir nesne değil")
    tur = m.get("tur")
    if tur not in EXT_MESAJLARI:
        raise ProtokolHatasi("bilinmeyen mesaj türü")    # never echo extension text: `neden` is CORE-made
    if tur == "merhaba":
        surum = m.get("surum")
        if type(surum) is not int or surum != PROTOKOL:
            raise ProtokolHatasi("protokol sürümü uyuşmuyor")
        return {"tur": tur, "surum": surum, "kip": _metin(m.get("kip"), "kip")[:20]}
    if tur in ("ilerleme", "log"):
        return {"tur": tur, "metin": _metin(m.get("metin"), "metin")}
    if tur == "llm":
        iid = m.get("istek_id")
        if type(iid) is not int or not 0 < iid < _ISTEK_ID_MAX:
            raise ProtokolHatasi("geçersiz istek_id")
        mesajlar = m.get("mesajlar")
        if not isinstance(mesajlar, (list, str)):
            raise ProtokolHatasi("'mesajlar' liste değil")
        rol = m.get("rol")
        if rol is not None and not isinstance(rol, str):
            raise ProtokolHatasi("'rol' metin değil")
        return {"tur": tur, "istek_id": iid, "mesajlar": mesajlar, "rol": (rol or "")[:40]}
    if tur == "api":
        iid = m.get("istek_id")
        if type(iid) is not int or not 0 < iid < _ISTEK_ID_MAX:
            raise ProtokolHatasi("geçersiz istek_id")
        ad = m.get("ad")
        if not isinstance(ad, str) or not _API_AD_RE.fullmatch(ad):
            raise ProtokolHatasi("geçersiz api adı")
        args = m.get("args")
        if args is None:
            args = {}
        if not isinstance(args, (dict, list)):
            raise ProtokolHatasi("'args' nesne ya da liste değil")
        return {"tur": tur, "istek_id": iid, "ad": ad, "args": args}
    if tur == "sonuc":
        return {"tur": tur, "deger": m.get("deger")}
    if tur == "hata":
        return {"tur": tur, "tip": _metin(m.get("tip"), "tip")[:120], "metin": _metin(m.get("metin"), "metin"),
                "iz": _metin(m.get("iz"), "iz")[:200]}
    return {"tur": tur}                                   # bitti


def kodla(tur: str, **alan) -> bytes:
    """One CORE -> extension line (`cagri`, `cevap`, `dur`). Over the line cap -> `ValueError` (nothing sent)."""
    if tur not in CORE_MESAJLARI:
        raise ValueError(f"bilinmeyen CORE mesajı: {tur!r}")
    veri = (json.dumps({"tur": tur, **alan}, ensure_ascii=False) + "\n").encode("utf-8")
    if len(veri) > SATIR_SINIRI:
        raise ValueError("mesaj kum havuzu satır sınırını aşıyor")
    return veri


def satir_oku(akis, sinir: int = SATIR_SINIRI) -> bytes | None:
    """One raw line (without the newline), None at EOF. A line longer than `sinir` -> `ProtokolHatasi`."""
    b = akis.readline(sinir + 2)
    if not b:
        return None
    icerik = b.rstrip(b"\r\n")
    if len(icerik) > sinir:
        raise ProtokolHatasi("satır sınırı aşıldı")
    return icerik


class ProtokolOkuyucu(threading.Thread):
    """Reads protocol lines from the extension's stdout into `q` as ("mesaj", dict); a protocol error puts
    ("protokol", reason) and stops; EOF puts ("eof", None). Never raises into CORE."""

    def __init__(self, akis, q: queue.Queue) -> None:
        super().__init__(daemon=True, name="gelistirme-ipc")
        self._akis = akis
        self._q = q

    def run(self) -> None:
        try:
            while True:
                b = satir_oku(self._akis)
                if b is None:
                    break
                if not b.strip():
                    continue
                self._q.put(("mesaj", coz(b)))
        except ProtokolHatasi as e:
            self._q.put(("protokol", str(e)))
            return
        except (OSError, ValueError):
            pass                                          # pipe closed under the reader (kill / close)
        self._q.put(("eof", None))


class MetinOkuyucu(threading.Thread):
    """Reads free text lines (stderr, or stdout of a `modul` run) into a bounded deque; `on_satir()` is called per
    line (progress). With `q`, EOF is announced as ("eof", None)."""

    def __init__(self, akis, satirlar: deque, on_satir=None, q: queue.Queue | None = None) -> None:
        super().__init__(daemon=True, name="gelistirme-metin")
        self._akis = akis
        self.satirlar = satirlar
        self._on = on_satir
        self._q = q

    def run(self) -> None:
        try:
            while True:
                b = self._akis.readline(METIN_SATIR_SINIRI)
                if not b:
                    break
                t = b.decode("utf-8", "replace").rstrip("\r\n")
                if t:
                    self.satirlar.append(t[:METIN_SINIRI])
                if self._on is not None:
                    self._on()
        except (OSError, ValueError):
            pass
        if self._q is not None:
            self._q.put(("eof", None))
