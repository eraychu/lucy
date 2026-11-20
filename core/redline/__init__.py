"""Kırmızı çizgi — tek karar işlevi (Adım 4, S4.1; spec `docs/superpowers/specs/2026-11-20-adim4-onaylar-ozerklik-design.md`).

`red_line(tool, args, yetki, ctx=None) -> Karar` her araç çağrısının tek kararıdır. Katmanlar:
1. araç etki sınıfı — `core/redline/effects.py`;
2. hedefin yapısı — `core/redline/paths.py` (yol sahipliği, geri alınabilirlik), `shell.py` (Görev 4), `gui.py` (Görev 5);
3. niyet yargıcı — `core/redline/judge.py` (Görev 5).

Bu dosyada şimdilik yalnız `Karar` ve İSKELET `red_line` vardır; karar mantığı Görev 6'da dolar. İskelet FAIL-CLOSED'dır:
hiçbir çağrıyı serbest bırakmaz, her şeye `onay` döner (`kaynak="yargic_yok"`, `guven=0.0`). Bugün hiçbir yol bunu
çağırmaz (`kirmizi_cizgi.v1` Görev 6'da eklenir, varsayılan kapalı); yanlışlıkla bağlanırsa her iş onaya düşer, sessizce
serbest kalmaz.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Karar:
    """Tek kararın sonucu.

    - `cizgi` ∈ {None, "yikim", "para", "disa_giden", "icerik"};
    - `eylem` ∈ {"serbest", "onay", "taslak", "karantina", "ertele", "yapma"};
    - `ne` / `neden`: insan dilinde etki + hedefin adı ve gerekçe (onay sorusu buradan);
    - `kanit`: kararı doğuran yapısal olgular (tuple);
    - `guven`: 0..1;
    - `kaynak` ∈ {"yapisal", "yargic", "yargic_yok"};
    - `hazirlik`: çalıştırmadan önce alınacak anlık görüntü / `reg export` adımları (tuple).
    """
    cizgi: str | None
    eylem: str
    ne: str = ""
    neden: str = ""
    kanit: tuple = ()
    guven: float = 0.0
    kaynak: str = "yapisal"
    hazirlik: tuple = ()


def red_line(tool: str, args: dict | None, yetki, ctx: dict | None = None) -> Karar:
    """İSKELET (Görev 6 doldurur): fail-closed — her çağrı `onay`. Çizgi bilinmediği için `cizgi=None` yazılır; eylem
    yine de serbest DEĞİLDİR (kanal yoksa ADR-049 gereği ret)."""
    return Karar(cizgi=None, eylem="onay", ne=str(tool or ""), neden="karar işlevi henüz kurulmadı (Görev 6)",
                 kanit=("iskelet",), guven=0.0, kaynak="yargic_yok")
