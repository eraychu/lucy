"""Kalıcı durum dosyalarının şeması: sürüm + migration + güvenli okuma.

Her durum dosyası bir `schema` numarası taşır. Kod şemayı değiştirirse:
  1. CURRENT[ad] bir artırılır,
  2. MIGRATIONS'a (ad, eski_sürüm) -> fonksiyon eklenir.
Eski dosya açılışta adım adım güncellenir; kullanıcı verisi kaybolmaz.

`read_json` bozuk dosyayı sessizce varsayılanla EZMEZ: önce
`<dosya>.corrupt-<zaman>.json` olarak yedekler ve log'a yazar.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Callable

CURRENT: dict[str, int] = {
    "character_state": 2,
    "lucy_state": 2,
    "mood": 1,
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


MIGRATIONS: dict[tuple[str, int], Callable[[dict], dict]] = {
    ("character_state", 1): _character_v1_to_v2,
    ("lucy_state", 1): _lucy_v1_to_v2,
}


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "state", msg, echo_console=False)
    except Exception:
        pass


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
    return upgrade(name, raw)
