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

import math
import time

from voice import loudness

RAW_EXCESS_DB = 3.0    # engineering: a raw clip this far above her typical level is worth a line (the top of the 81 measured clips was +3.1 dB)
OUT_EXCESS_DB = 1.5    # engineering: an output level this far above normal is worth a line


def _ago(sec: float) -> str:
    sec = max(0.0, float(sec))
    return "az önce" if sec < 90 else f"{int(sec // 60)} dk önce"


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
    c = loudness.last_clip(now)
    if not c:
        return out
    hot = [t for t in c["tags"] if t in loudness.HOT_TAGS]
    raw = c.get("raw_db")
    raw_hot = raw is not None and raw >= RAW_EXCESS_DB
    # where the playback level sits against her normal: only a hot clip is turned down to normal, a softer clip keeps its
    # own (lower) level; the level setting and the expression gain scale it afterwards. None = the clip was not measured.
    out_db = None if raw is None else min(0.0, raw) + 20.0 * math.log10(max(1e-6, c["level"] / loudness.LEVEL_NORMAL
                                                                          * c["expr_gain"]))
    out_hot = out_db is not None and out_db >= OUT_EXCESS_DB
    if not (hot or raw_hot or out_hot):
        return out
    when = _ago((now if now is not None else time.time()) - float(c["t"]))
    parts = []
    if hot:
        parts.append("«" + ", ".join(hot) + "» tonuyla söylendi (bu ton sert duyulabilir)")
    if raw_hot:
        parts.append(f"ham sesi normalden {raw:.0f} dB yüksek çıktı; oynatmada normal düzeye indirildi")
    if out_hot:
        parts.append(f"çalma düzeyi normalin {out_db:.0f} dB üstündeydi")
    out.append(f"Son sözün ({when}): " + "; ".join(parts) + ".")
    return out
