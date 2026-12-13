"""True facts about her own voice, for her context (`core/self_knowledge.facts` calls `fact_lines`).

That Eray HEARS her (through his speakers or headset) and does not read her words is stated in `[SESLİ MOD]` (persona,
cached prefix) and in the live identity; it is not repeated here. These lines are the conditional facts only (what is so,
how her last clip came out); what she makes of them is hers. Short on purpose: they are paid on every turn, so the level
line shows only when she has changed it and the last-clip line only when there is something to say (a hot delivery tag, a
raw clip well above her normal level, or a playback level above normal). Her normal level is her TYPICAL clip level
(`loudness.TARGET_RMS`, measured 2026-12-08: the median clip sits at 0 dB), so "hot" means hotter than she usually sounds. The
playback only turns a hot clip DOWN to that level; a soft clip stays as soft as it was made, so the lines say what the
playback did, not what she did.
"""
from __future__ import annotations

import time

from voice import loudness

RAW_EXCESS_DB = 3.0    # engineering: a raw clip this far above her typical raw level is worth a line (the top of the 81 measured clips was +3.1 dB)
OUT_EXCESS_DB = 1.5    # engineering: a playback level this far above her normal one (loudness.NORMAL_OUT_DB) is "hot"


def _ago(sec: float) -> str:
    sec = max(0.0, float(sec))
    return "az önce" if sec < 90 else f"{int(sec // 60)} dk önce"


def _over(c: dict) -> float | None:
    """dB the clip was played above her normal playback level (None = not measured)."""
    d = c.get("out_db")
    return None if d is None else float(d) - loudness.NORMAL_OUT_DB


def window(now: float | None = None) -> dict | None:
    """How her last sentences came out: count, mean playback level, hottest, how many were hot / drove the limiter."""
    clips = loudness.recent_clips(now)
    if not clips:
        return None
    dbs = [c["out_db"] for c in clips if c.get("out_db") is not None]
    overs = [o for o in (_over(c) for c in clips) if o is not None]
    tags = sorted({t for c in clips for t in c["tags"] if t in loudness.HOT_TAGS})
    return {"n": len(clips), "mean_db": sum(dbs) / len(dbs) if dbs else None, "max_over": max(overs) if overs else None,
            "hot": sum(1 for o in overs if o >= OUT_EXCESS_DB), "limited": sum(1 for c in clips if c["limited"]),
            "hot_tags": tags, "last": clips[-1]}


def measure_text(now: float | None = None) -> str:
    """The measurement of her last sentences as plain facts (what the voice hand returns when she reads it); "" without clips."""
    w = window(now)
    if not w:
        return ""
    bits = [f"{w['n']} cümle ölçüldü"]
    if w["mean_db"] is not None:
        bits.append(f"ortalama çalınan düzey {w['mean_db']:.0f} dBFS (normal düzeyim ≈ {loudness.NORMAL_OUT_DB:.0f}; "
                    f"en yüksek normalin {w['max_over']:+.0f} dB {'üstünde' if w['max_over'] >= 0 else 'altında'})")
    bits.append(f"{w['hot']} tanesi normalden belirgin yüksek çalındı")
    bits.append(f"{w['limited']} tanesinde tepe sınırlayıcı devreye girdi")
    if w["hot_tags"]:
        bits.append("sert ton etiketleri: " + ", ".join(w["hot_tags"]))
    return "Son sözlerimin ölçümü: " + "; ".join(bits) + "."


def fact_lines(now: float | None = None) -> list[str]:
    if not loudness.is_ready():
        return []   # no speaker in this process (a script, a test): she has no voice to tell about
    out: list[str] = []
    if loudness.silent_output():   # a driven test copy: JARVIS_SILENT_OUTPUT (plain fact; what she makes of it is hers)
        out.append("Bu çalıştırmada sesin hoparlörlerden çalınmıyor (sessiz bir test çalıştırması); söylediklerin kayda "
                   "geçer ama kimse seni duymaz.")
    level = loudness.level_percent()
    if abs(level - loudness.LEVEL_NORMAL) >= 1.0:
        how = "kısık" if level < loudness.LEVEL_NORMAL else "yüksek"
        out.append(f"Konuşma sesin normale göre {how} ayarlı: normalin %{level:.0f}'inde (ayar kalıcı; `system_settings` "
                   "action=voice, level ile değişir; Windows sesinden ayrı).")
    w = window(now)
    if not w:
        return out
    c = w["last"]
    hot = [t for t in c["tags"] if t in loudness.HOT_TAGS]
    raw = c.get("raw_db")
    raw_hot = raw is not None and raw >= RAW_EXCESS_DB
    over = _over(c)
    out_hot = over is not None and over >= OUT_EXCESS_DB
    windowed = w["n"] >= 2 and (w["hot"] > 0 or w["limited"] > 0)
    if not (hot or raw_hot or out_hot or windowed or c["limited"]):
        return out
    when = _ago((now if now is not None else time.time()) - float(c["t"]))
    parts = []
    if hot:
        parts.append("«" + ", ".join(hot) + "» tonuyla söylendi (bu ton sert duyulabilir)")
    if raw_hot:
        parts.append(f"ham sesi normalden {raw:.0f} dB yüksek çıktı; oynatmada bastırıldı")
    if windowed:
        hotter = (f"normalden belirgin yüksek çalındı (en yüksek normalin {w['max_over']:.0f} dB üstünde)" if w["hot"]
                  else "normalden belirgin yüksek çalınmadı")
        parts.append(f"son {w['n']} cümleden {w['hot']} tanesi {hotter}, {w['limited']} tanesinde tepe sınırlayıcı devreye girdi")
    else:
        if out_hot:
            parts.append(f"çalma düzeyi normalin {over:.0f} dB üstündeydi")
        if c["limited"]:
            parts.append("tepe sınırlayıcı devreye girdi")
    out.append(f"Son sözün ({when}): " + "; ".join(parts) + ".")
    return out
