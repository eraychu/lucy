# Judged permanent deletion (red line 1) — short design, 2026-11-24

**Intent (Eray):** "her basit silme işleminde onay istemesin, neye istemesi gerektiğini kendi düşünsün" — Lucy must
not ask before every simple delete; she decides what needs asking. Replaces the interim RL1 rule ("every permanent
delete outside her own area asks"). Needed before the G-SEC live test.

**Today (`core/redline/__init__.py::_kalici_silme`):** recycle-bin delete on Eray's request = free; Lucy's own area =
free; any other PERMANENT delete (Temp included) → `yikim` question naming target + item count; audited.

## Approaches (Eray picked 1)
1. **Lucy's judgment on facts** — the red-line judge decides ask / tell / just do from structural facts. ✔
2. Category rule (cache/temp/build free, personal content asks) — a list, not judgment (ADR-043 spirit), breaks on the
   first case it doesn't know.
3. Never ask — removes red line 1; not wanted.

## Design
- New `judge.silme(eylem, olgular, yetki) -> SilmeVerdict{karar: "serbest"|"soyle"|"sor", gerekce, guven} | None`
  on the existing judge role (`kirmizi_cizgi`, Sonnet, fallback chain, per-turn cache, fail-closed).
- `_kalici_silme`, only for a permanent delete of an `eray`/`gecici` target, **when the call's origin is clean**
  (Eray's request only — see review item 2; no content read this turn that taints it — existing `kaynak`/taint logic): ask
  the judge with facts only — path, owner, item count, total size, extension histogram, newest/oldest mtime, up to ~10
  sample names, whether it can be recreated (known cache/build/temp markers as *facts*, not a rule), whether Eray's
  request names this target. No raw file contents.
  - `serbest` → no barrier. `soyle` → no barrier + the result carries a note so Lucy mentions it in her reply.
  - `sor`, `None` (no judge / timeout / low confidence) → today's `yikim` question (unchanged text).
- Unchanged hard floors: `cekirdek`/`sistem` stay blocked; tainted or origin-less calls ask (red line 2); every
  executed delete is still audited (`audit.py`); the judge never sees or lifts other lines.
- The prompt states the purpose: irreversible loss of something Eray would miss → ask; regenerable / junk / clearly
  what he asked for → act. No word lists.

## Eray's review (2026-11-24) — folded in
1. **Learns, revisably** ("öğrensin ama değişebilir şekilde"): reuse `core/mind/rapport.py` (ADR-044), no new store.
   - Eray's explicit words ("temp'i sorma", "fotoğrafları silmeden hep sor") → a **rica** with new behavior
     `silme` in `DAVRANISLAR` (understanding schema), validity from his words; ends when he changes it /
     "eski haline dön".
   - His answers to her delete questions ("evet sil, bunu bir daha sorma" / "hayır, onlar lazımdı") → an
     **izlenim** with evidence, reinforced or weakened by later answers (no counters).
   - The judge gets the active `silme` ricalar + relevant izlenimler as facts (newest first; a newer one overrides).
2. **Lucy's own goal never deletes Eray's files** (agreed; existing K16 stays): the judge runs only for deletes Eray
   asked for. Lucy's own area and her own temp items stay free as today.
3. **"Biraz kendi olsun"** — the judge reasons as Lucy: it gets her identity summary (persona) and the relationship
   lines (ricalar/izlenimler), and writes `gerekce` in her first-person voice; her mood/affect is NOT given (safety
   must not loosen when she is excited or sulking). **No "doing it → can't":** the verdict is reached before the call
   runs; a `sor` becomes her own natural question in the same turn (the existing question text, phrased as her
   pause), never a silent refusal after she claimed success.

## Tests
`tests/redline_test.py` (+ `tools/redline_cases.py`): fake judge via `set_call` — serbest/soyle/sor/None paths;
tainted turn never reaches the judge; core/system never reach it; audit still records. Offline only; live check in
the G-SEC test on a throw-away folder.

## Left to the builder
Fact-gathering limits (sample size, time cap), exact `soyle` note plumbing, cache key.
