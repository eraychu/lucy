"""Araç kaydı (ToolSpec) — ADR-040 yetenek kataloğunun ve ADR-018 Tool Runtime'ın ilk parçası (ADR-041 S3).

Yeni bir yetenek eklemek = bir `ToolSpec` kaydetmek: şema (model ne görür), alan (katalogda nerede), risk (bu
argümanlarla R0–R4 / "RUN"), işleyici. Motor ve planlayıcı listeyi buradan okur; kod değişmez.

Risk değerleri:
    R0 gözlem · R1 geri alınabilir yerel (serbest) · RUN kod çalıştırma (G-SEC kapanana kadar görev başına bir onay)
    R2 geri döndürülemez/sistem (her seferinde onay, ret hatırlanır) · R3 dışa giden · R4 para/kimlik
Bugün yalnız Görev Motoru'nun proje araçları kayıtlı; mevcut `core/brain_tools.py` araçları CU-1 kataloğuyla taşınır.

Araç kaydı (`core/arac`, spec 2026-11-22 §5): `REGISTRY` kayıttaki `gorev` kanalının görünümüdür (eski `register` API'si
korunur). `get()` YALNIZ çalışma alanına hapsedilmiş araçları döndürür (`gorev_calisma_alani`; `engine._tek_kapi`'nın T4
denetimi: `get() is None` ⇒ dış/beyin aracı). Tanımlar eski sırada (eski kayıt, tarifi çağrı anında), kayıt-yalnız araçlar
sonda. Kayıt aracının yürütücüsü burada çağrılmaz (`step_runner._tek_karar_yurut`); eski (bayrak kapalı) yolda kayıt-yalnız
araç çalışmaz (fail-closed).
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


def _yalniz_tek_kapi(_args: dict, _ctx: Any) -> str:
    return "HATA: bu araç yalnız tek karar kapısıyla (kirmizi_cizgi.v1) çalışır; işlem yapılmadı."


def _kayit_gorev() -> list:
    """Kayıttaki `gorev` kanalı araçlarının `(Arac, ToolSpec görünümü)` listesi (sırayla)."""
    try:
        from core.arac import kayit
    except ImportError:
        return []
    out = []
    for ad in kayit.adlar("gorev"):
        a = kayit.get(ad)
        if a is None:
            continue
        risk = a.eski_risk if a.eski_risk is not None else (lambda _a, _c: "R2")
        out.append((a, ToolSpec(ad, kayit.tarif(ad) or "", a.sema, _yalniz_tek_kapi,
                                "proje" if "gorev_calisma_alani" in a.kanallar else "genel", risk)))
    return out


class Registry:
    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}
        self._lock = threading.Lock()

    def register(self, spec: ToolSpec) -> ToolSpec:
        with self._lock:
            self._specs[spec.name] = spec
        return spec

    def eski_spec(self, name: str) -> ToolSpec | None:
        """`register()` ile kaydedilmiş eski spec (R2 proje yürütücüleri tek uygulama olarak bunu çağırır; R3'e dek)."""
        return self._specs.get(str(name or ""))

    def _hepsi(self) -> dict[str, ToolSpec]:
        """Eski kayıtlar (sırası korunur; tarif çağrı anında — Görev 9) + kayıt-yalnız `gorev` araçları sonda."""
        out = dict(self._specs)
        for _a, spec in _kayit_gorev():
            out.setdefault(spec.name, spec)
        return out

    def get(self, name: str) -> ToolSpec | None:
        n = str(name or "")
        for a, spec in _kayit_gorev():
            if a.ad == n:
                if "gorev_calisma_alani" not in a.kanallar:
                    return None          # kayıtlı ama çalışma alanına hapsedilmemiş: dış araç (T4 denetimi)
                return self._specs.get(n) or spec
        return self._specs.get(n)

    def names(self, domain: str | None = None) -> list[str]:
        return [n for n, s in self._hepsi().items() if domain is None or s.domain == domain]

    def definitions(self, names=None) -> list[dict]:
        return [s.definition() for n, s in self._hepsi().items() if names is None or n in names]

    def describe(self, names=None) -> str:
        return "\n".join(f"- {n}: {s.ozet()}" for n, s in self._hepsi().items() if names is None or n in names)

    def risk_of(self, name: str, args: dict, ctx: Any = None) -> str:
        spec = self.get(name)
        if spec is None:
            return "R2"
        r = spec.risk(args or {}, ctx)
        return r if r in RISKS else "R2"


REGISTRY = Registry()
