"""Modül sözleşmesi (manifest) ve kayıt defteri.

Her takılabilir özellik kendini bir `Manifest` ile tanıtır:

    MANIFEST = modules.register(modules.Manifest(
        name="watch_react",
        summary="Ekranda yeni sahne görünce kısa yorum",
        reads=("mood", "posture"), writes=("voice",),
        subscribes=(bus.SCENE_OBSERVED, bus.SCREEN_STATE), publishes=(bus.LUCY_SPOKE,),
        flag="JARVIS_MODULE_WATCH_REACT",
    ))

* `flag`: ortam değişkeni "0/false/off" ise modül kapalıdır (`enabled()` False);
  modül olay aboneliklerinde bunu kontrol eder. Yeni özellik kapalı doğabilir
  (`default_on=False`).
* `shutdown`: modülü durduran fonksiyon (thread'li modüller için).
Yeni özellik eklerken bu 5 soruya cevap verilir: ne okur, ne yazar, hangi
bayrağın arkasında, hangi olayları yayınlar/dinler, nasıl kapatılır.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import os
import threading
from dataclasses import dataclass
from typing import Callable

_OFF = {"0", "false", "off", "no", "hayir", "hayır"}


@dataclass(frozen=True)
class Manifest:
    name: str
    summary: str
    reads: tuple = ()
    writes: tuple = ()
    subscribes: tuple = ()
    publishes: tuple = ()
    flag: str = ""
    default_on: bool = True
    shutdown: Callable[[], None] | None = None

    def enabled(self) -> bool:
        if not self.flag:
            return True
        raw = os.getenv(self.flag)
        if raw is None or raw.strip() == "":
            return self.default_on
        return raw.strip().casefold() not in _OFF

    def describe(self) -> dict:
        return {"name": self.name, "summary": self.summary, "enabled": self.enabled(),
                "reads": list(self.reads), "writes": list(self.writes),
                "subscribes": list(self.subscribes), "publishes": list(self.publishes),
                "flag": self.flag}


_LOCK = threading.Lock()
_REGISTRY: dict[str, Manifest] = {}


def register(manifest: Manifest) -> Manifest:
    with _LOCK:
        _REGISTRY[manifest.name] = manifest
    return manifest


def get(name: str) -> Manifest | None:
    with _LOCK:
        return _REGISTRY.get(name)


def enabled(name: str) -> bool:
    m = get(name)
    return bool(m and m.enabled())


def all_modules() -> list[dict]:
    with _LOCK:
        items = list(_REGISTRY.values())
    return [m.describe() for m in sorted(items, key=lambda m: m.name)]


BUILTIN = ("core.inner_monologue", "core.watch_react", "core.interaction_react", "perception.reflex",
           "body.activity_gaze")


def load_builtin() -> list[str]:
    """Yerleşik modülleri yükle (import = manifest kaydı + olay abonelikleri)."""
    import importlib

    loaded = []
    for name in BUILTIN:
        try:
            importlib.import_module(name)
            loaded.append(name)
        except Exception:
            _swallowed()
    return loaded


def shutdown_all() -> None:
    with _LOCK:
        items = list(_REGISTRY.values())
    for m in items:
        if m.shutdown:
            try:
                m.shutdown()
            except Exception:
                _swallowed()
