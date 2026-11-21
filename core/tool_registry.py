"""Araç kaydı (ToolSpec) — ADR-040 yetenek kataloğunun ve ADR-018 Tool Runtime'ın ilk parçası (ADR-041 S3).

Yeni bir yetenek eklemek = bir `ToolSpec` kaydetmek: şema (model ne görür), alan (katalogda nerede), risk (bu
argümanlarla R0–R4 / "RUN"), işleyici. Motor ve planlayıcı listeyi buradan okur; kod değişmez.

Risk değerleri:
    R0 gözlem · R1 geri alınabilir yerel (serbest) · RUN kod çalıştırma (G-SEC kapanana kadar görev başına bir onay)
    R2 geri döndürülemez/sistem (her seferinde onay, ret hatırlanır) · R3 dışa giden · R4 para/kimlik
Bugün yalnız Görev Motoru'nun proje araçları kayıtlı; mevcut `core/brain_tools.py` araçları CU-1 kataloğuyla taşınır.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Callable

RISKS = ("R0", "R1", "RUN", "R2", "R3", "R4")


@dataclass(frozen=True)
class ToolSpec:
    name: str
    summary: str | Callable[[], str]               # Türkçe tek satır (planlayıcı/katalog); işlev → çağrı anında
    parameters: dict                               # JSON şeması (properties/required)
    handler: Callable[[dict, Any], str]            # (argümanlar, bağlam) -> sonuç metni (tool_result önekli)
    domain: str = "genel"
    risk: Callable[[dict, Any], str] = lambda _a, _c: "R1"

    def ozet(self) -> str:
        """Tarif metni; işlevse ÇAĞRI anında üretilir (bayrağa bağlı tarif içe aktarmada donmasın; Görev 9)."""
        return str(self.summary() if callable(self.summary) else self.summary)

    def definition(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.ozet(),
                                                 "parameters": self.parameters}}


class Registry:
    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}
        self._lock = threading.Lock()

    def register(self, spec: ToolSpec) -> ToolSpec:
        with self._lock:
            self._specs[spec.name] = spec
        return spec

    def get(self, name: str) -> ToolSpec | None:
        return self._specs.get(str(name or ""))

    def names(self, domain: str | None = None) -> list[str]:
        return [n for n, s in self._specs.items() if domain is None or s.domain == domain]

    def definitions(self, names=None) -> list[dict]:
        return [s.definition() for n, s in self._specs.items() if names is None or n in names]

    def describe(self, names=None) -> str:
        return "\n".join(f"- {n}: {s.ozet()}" for n, s in self._specs.items() if names is None or n in names)

    def risk_of(self, name: str, args: dict, ctx: Any = None) -> str:
        spec = self.get(name)
        if spec is None:
            return "R2"
        r = spec.risk(args or {}, ctx)
        return r if r in RISKS else "R2"


REGISTRY = Registry()
