"""Kalıcı durum dosyalarının şeması: sürüm + migration + güvenli okuma.

Her durum dosyası bir `schema` numarası taşır. Kod şemayı değiştirirse:
  1. CURRENT[ad] bir artırılır,
  2. MIGRATIONS'a (ad, eski_sürüm) -> fonksiyon eklenir.
Eski dosya açılışta adım adım güncellenir; kullanıcı verisi kaybolmaz.

`read_json` bozuk dosyayı sessizce varsayılanla EZMEZ: önce
`<dosya>.corrupt-<zaman>.json` olarak yedekler ve log'a yazar.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import json
import shutil
import time
from pathlib import Path
from typing import Callable

CURRENT: dict[str, int] = {
    "activity": 1,
    "character_state": 2,
    "lucy_state": 3,
    "mood": 2,
    "preferences": 1,
}


def _character_v1_to_v2(d: dict) -> dict:
    # Eski hata: pencere kenarında otururken duruş "sitting" yazılıyordu.
    if d.get("pose") == "sitting" and (d.get("ledge") or {}).get("title"):
        d["pose"] = "ledge_sitting"
    # Frontend artık duruş otoritesi değil; eski "animation" alanı ActionLedger'dan gelir.
    return d


def _lucy_v1_to_v2(d: dict) -> dict:
    # `pose` artık yalnız kayıtlı KURAL isteğidir (gerçek duruş: core.posture).
    d.pop("version", None)
    return d


def _lucy_v2_to_v3(d: dict) -> dict:
    # Katı "sessiz mod" kaldırıldı: kalıcı quiet_mode / yorum kapatma, inisiyatif motorunun
    # zamanla çözülen yumuşak kısıtlamasına çevrilir (activity "*": her etkinlikte, çözülerek).
    modes = d.get("modes") or {}
    if modes.get("quiet_mode") or modes.get("screen_comments") is False or modes.get("proactive_chat") is False:
        d["restraint"] = {"level": 0.7, "activity": "*", "at": time.time(), "reason": "eski sessiz mod kaydı"}
    for k in ("quiet_mode",):
        modes[k] = False
    modes["screen_comments"] = True
    modes["proactive_chat"] = True
    d["modes"] = modes
    return d


def _mood_v1_to_v2(d: dict) -> dict:
    # Duygu otoritesi v2 (ADR-031): nedenli değerlendirme halkası, kırgınlık defteri (K4'ün ilk dilimi),
    # son konuşmaların tonu. Eski eksenler aynen korunur.
    d.setdefault("appraisals", [])
    d.setdefault("grievances", [])
    d.setdefault("tone", [])
    return d


MIGRATIONS: dict[tuple[str, int], Callable[[dict], dict]] = {
    ("character_state", 1): _character_v1_to_v2,
    ("lucy_state", 1): _lucy_v1_to_v2,
    ("lucy_state", 2): _lucy_v2_to_v3,
    ("mood", 1): _mood_v1_to_v2,
}


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "state", msg, echo_console=False)
    except Exception:
        _swallowed()


def upgrade(name: str, data: dict) -> dict:
    """Veriyi güncel şemaya taşı. Şemasız (eski) dosya sürüm 1 sayılır."""
    if not isinstance(data, dict):
        return {}
    target = CURRENT[name]
    if not data:
        data["schema"] = target
        return data
    try:
        v = int(data.get("schema") or 1)
    except (TypeError, ValueError):
        v = 1
    while v < target:
        fn = MIGRATIONS.get((name, v))
        if fn is not None:
            data = fn(data) or data
        v += 1
        _log("info", f"{name}: şema {v - 1} -> {v}")
    data["schema"] = target
    return data


def stamp(name: str, data: dict) -> dict:
    """Kaydetmeden önce güncel şema numarasını yaz."""
    if isinstance(data, dict):
        data["schema"] = CURRENT[name]
    return data


def read_json(path: Path | str, name: str, *, encoding: str = "utf-8") -> dict:
    """Dosyayı oku + şemayı güncelle. Yoksa {}; bozuksa yedekle ve {} döndür."""
    p = Path(path)
    try:
        text = p.read_text(encoding=encoding)
    except FileNotFoundError:
        return {}
    except OSError:
        return {}
    try:
        raw = json.loads(text)
    except ValueError:
        backup = p.with_name(f"{p.stem}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}{p.suffix}")
        try:
            shutil.copy2(p, backup)
            _log("error", f"{name}: bozuk JSON yedeklendi -> {backup.name}")
        except OSError:
            _log("error", f"{name}: bozuk JSON, yedeklenemedi")
        return {}
    if not isinstance(raw, dict):
        return {}
    _backup_before_migration(p, name, raw)
    return upgrade(name, raw)


def _backup_before_migration(p: Path, name: str, raw: dict) -> None:
    """Veri göçünden önce doğrulanmış yedek (CLAUDE.md, ADR-029): `<ad>.v<eski>.bak.json`, bir kez."""
    try:
        old = int(raw.get("schema") or 1)
    except (TypeError, ValueError):
        old = 1
    if not raw or old >= CURRENT[name]:
        return
    backup = p.with_name(f"{p.stem}.v{old}.bak{p.suffix}")
    if backup.exists():
        return
    try:
        shutil.copy2(p, backup)
        ok = json.loads(backup.read_text(encoding="utf-8")) == raw   # doğrula
        _log("info" if ok else "error", f"{name}: göç öncesi yedek {backup.name} ({'doğrulandı' if ok else 'UYUŞMUYOR'})")
    except (OSError, ValueError):
        _log("error", f"{name}: göç öncesi yedek alınamadı")
