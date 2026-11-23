"""Taşınan yollar kaydı (final dalga C1) — `data/moved_paths.json`.

Lucy'nin alanı/geçici DIŞINDAN (Eray'ın, çekirdeğin, sistemin) taşınan ya da bağlanan bir yol yeni yerinde de kaynağın
sahibinindir (`Karar.tasinan`, `core.redline._iz`). Tur/görev kutusundaki örtü (`provenance.Box._tasinan`) yalnız o turu
görür: turda Eray'ın tezi Lucy'nin `work\\arsiv`'ine taşınır, sonraki turda `Remove-Item … -Force` serbest çıkıyordu.
Bu kayıt süreçler ve turlar arasında kalır; `provenance.moved()` kutunun örtüsüyle BİRLEŞTİRİR, `red_line`
`ctx["tasinan"]` olarak görür.

- Kayıt YALNIZ araç gerçekten çalışıp başarılı dönünce yazılır (`provenance.note_moved`; reddedilen / çalışmayan /
  hata veren taşıma yazılmaz).
- Yol artık yoksa kayıt düşer (yapısal: dosya yok = korunacak şey yok; sayaç ya da yaş sınırı YOK — ADR-044); yolun
  sürücüsü / ağ paylaşımı şu an erişilemiyorsa (çıkarılmış USB) kayıt kalır (yokluk kanıt değil). Bir
  komutun kendi kısmi başarısızlığı (taşıma olmadı ama komut "çalıştı") da bu yoldan düşer.
- Kayıt bir YETENEK/SAHİPLİK olgusudur (hangi yol kimin); Eray'ın sözünü okumaz (ADR-043).

Kalıcılık (rapport/will kalıbı): kilit; atomik yazım (tmp + os.replace); bozuk dosya ezilmeden önce `.bak` yedeği (yedek
alınamazsa üzerine yazılmaz); geçici okuma hatası kalıcı salt-okur yapmaz (sonraki çağrı yeniden dener; okunamazken
eklenenler bellekte bekler). Ortam: `JARVIS_MOVED_PATHS_FILE` (testler geçici yol; çağrı anında okunur).
Biçim: `{"surum": 1, "tasinan": {"C:\\\\Users\\\\…\\\\tez.docx": "eray"}}`.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path

from core import data_paths
from core.jarvis_log import swallowed as _swallowed

BASE_DIR = Path(__file__).resolve().parent.parent.parent
SAHIPLER = ("eray", "cekirdek", "sistem", "gecici")   # protected owners; lucy leaves no overlay. RL1: gecici kept
# (temp data moved into Lucy's area stays temp across restarts, so a later permanent delete still asks).

_LOCK = threading.RLock()
_S: dict = {"path": None, "tasinan": {}, "loaded": False}


def _store() -> Path:
    return Path(os.getenv("JARVIS_MOVED_PATHS_FILE") or (data_paths.data_base() / "moved_paths.json"))


def _reset_cache() -> None:
    """Bellekteki kaydı unut (testler; süreç yeniden başlamış gibi)."""
    with _LOCK:
        _S.update(path=None, tasinan={}, loaded=False)


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "kirmizi_cizgi", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def _var(path: str) -> bool:
    """Yol şu an var mı (salt okunur; bağlantının kendisi de sayılır). Okunamazsa VAR sayılır (kayıt korunur)."""
    try:
        return os.path.lexists(os.path.expandvars(path))
    except (OSError, ValueError, TypeError):
        return True


def _surucu_yok(path: str) -> bool:
    """The path's drive / network share is not reachable now (unplugged USB, offline share): the path's absence then
    proves nothing, so its entry stays (it was dropped before and the protection was gone when the drive came back)."""
    try:
        drive = os.path.splitdrive(os.path.expandvars(path))[0]
        return bool(drive) and not os.path.exists(drive + os.sep)
    except (OSError, ValueError, TypeError):
        return True


def _valid(entries) -> dict:
    if not isinstance(entries, dict):
        return {}
    return {k: v for k, v in entries.items() if isinstance(k, str) and k.strip() and v in SAHIPLER}


def _load() -> None:
    """`_LOCK` altında çağrılır."""
    p = _store()
    if _S["path"] != p:
        _S.update(path=p, tasinan={}, loaded=False)
    if _S["loaded"]:
        return
    pending = dict(_S["tasinan"])            # okunamazken eklenenler
    try:
        raw = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        _S["loaded"] = True                  # dosya yok = boş kayıt
        if pending:
            _save()
        return
    except OSError as exc:
        _log(f"taşınan yollar kaydı okunamadı, yeniden denenecek ({type(exc).__name__})")
        return
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    raw_t = data.get("tasinan") if isinstance(data, dict) else None
    entries = _valid(raw_t)
    lossy = (not isinstance(data, dict) or (raw_t is not None and not isinstance(raw_t, dict))
             or (isinstance(raw_t, dict) and len(entries) != len(raw_t)))
    if lossy:
        bak = p.with_name(f"{p.name}.{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}.bak")
        try:
            bak.write_text(raw, encoding="utf-8")
            _log(f"taşınan yollar kaydı kayıpla okundu; yedek: {bak.name}")
        except OSError:
            _swallowed()
            return   # yedeklenemeyen dosyanın üzerine yazılmaz; sonraki çağrı yeniden dener
    entries.update(pending)
    _S.update(tasinan=entries, loaded=True)
    if pending or lossy:
        _save()


def _save() -> None:
    """`_LOCK` altında, yalnız dosya okunduktan sonra."""
    if not _S["loaded"]:
        return
    p = _S["path"] or _store()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps({"surum": 1, "tasinan": _S["tasinan"]}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        _swallowed()


def record(pairs) -> None:
    """Başarıyla çalışan aracın `Karar.tasinan`'ı (`((yol, sahip), …)` ya da sözlük öğeleri) kayda eklenir."""
    items = pairs.items() if isinstance(pairs, dict) else (pairs or ())
    yeni = _valid({str(x[0]): str(x[1]) for x in items
                   if isinstance(x, (list, tuple)) and len(x) == 2 and x[0] and x[1]})
    if not yeni:
        return
    with _LOCK:
        _load()
        if all(_S["tasinan"].get(k) == v for k, v in yeni.items()):
            return
        _S["tasinan"].update(yeni)
        _save()


def kayitlar() -> dict:
    """Kayıtlı taşınan yollar → sahibi (kopya). Artık var olmayan yol kayıttan düşer (budama yazılır)."""
    with _LOCK:
        _load()
        gone = [k for k in _S["tasinan"] if not _var(k) and not _surucu_yok(k)]
        if gone:
            for k in gone:
                _S["tasinan"].pop(k, None)
            _save()
        return dict(_S["tasinan"])
