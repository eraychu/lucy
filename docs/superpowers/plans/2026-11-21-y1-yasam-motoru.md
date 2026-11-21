# Y1 Life engine — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Everything Lucy does on her own (words, body, drifting into her memories, her own work, nothing) is chosen by
comparison in a single utility arbiter instead of independent dice and a hidden order; Lucy has likes that arise from
the persona and change with experience, habits, energy that follows Eray's day and small goals; every decision has a
number-free reason.

**Architecture:**
- **Existing authorities (unchanged owners):** urges → `core/mind/urges.py` (writer `initiative`); the ripening die and
  receptivity → `core/mind/initiative.py`; the speech gate → `core/mind/voice_gate.py` (B, UNCHANGED); wishes →
  `core/mind/will.py`; emotion/energy → `soul/mood.py`; autonomous work → `core/mind/autonomy.py` (step 4).
- **New modules:** `core/mind/utility.py` (pure utility math), `core/mind/life.py` (her own life store,
  `data/life.json`, single writer), `core/mind/arbiter.py` (arbiter: option registry, score, choice, execution,
  explanation; single writer: the decision ring), `core/mind/advertisers.py` (verb registry + built-in advertisers),
  `core/mind/life_review.py` (reflection at a meaningful boundary), `tools/life_sim.py` (seeded simulation).
- **Flow:** `initiative.tick` feeds → ripens → `arbiter.karar` → `arbiter.yurut`; event-driven speech paths
  (`watch`, `narration`) ask the arbiter at the gate (`allows_speech`) on a new ripening. Permission = the existing
  "ready" state.
- **Flag:** `yasam.v1` (default on; only a fuse, no old path).

**Tech Stack:** Python 3.12 (system; `.venv` is not used), existing project modules; no new dependency.

**Spec:** `docs/superpowers/specs/2026-11-21-y1-yasam-motoru-design.md` (the implementer reads both this and the spec).

## Global Constraints
- **Order:** step 4 must be finished and the cleanup of the old `canlilik.v1` path must be done. This plan assumes the
  flag-on path is the **only** path; a `JARVIS_CANLILIK_V1=0` run and a flag-off twin test are NOT WRITTEN (Eray
  2026-11-21). Before starting, the current state of `core/mind/initiative.py`, `urges.py`, `will.py`, `autonomy.py`,
  `config/persona.yaml` is read; if names differ, adapt while keeping the contract.
- **ADR-044:** clock, quota, counter, waiting time (cooldown), "every N s", "at least N s apart", "at most N per hour",
  numeric temperament setting are NOT WRITTEN. The time of day is learned context only in the `life` habit/rhythm
  kernel; with no history its effect is exactly 0.
- **Inner world numbers in one place:** `config/persona.yaml` → `ic_dunya.yasam` and `ic_dunya.irade.amac_tau_sn`; via
  `urges.params()`, with daily drift, added at the VERY END of `_compute`; the seeded drift of every existing value is
  exactly the same (test).
  Character data is `config/persona.yaml` → `yasam.etkinlikler` (reader `soul/persona.yasam()`).
- **Engineering values** are marked "engineering" with a comment in the code (ring sizes, band fuse `≤ 0.5`, section
  limits, retention).
- **ADR-043:** decisions and readings are not made with word lists. Eray's reaction is read from the existing
  Understanding/emotion events (`affect.changed` types); validation of the reflection output is structural.
- **ADR-010 / zero artificiality:** code does not write Lucy's sentences. `neden` phrases and hints are state
  statements for the model to read; they contain no numbers. No ready-made sentences, filler or exclamations.
- **A command is not proof of success:** when a wander command enters the queue the result is `basladi`; `yapildi`
  only with evidence.
- **Single authority and lock order:** only the `initiative` API (`satisfy`, `pass_over`, `feed_event`) writes to the
  urges; `arbiter` calls no other module under its own lock (first the `Durum` snapshot, then the lock is released);
  `life` does not write to another authority under its own lock and does not import `soul/mood`; `mood` → `life` is a
  one-way read.
- **G-SEC:** an `el` type option only while `ozerklik.enabled` AND `task_engine.enabled` are on, and via step 4's
  `autonomy`/`red_line`; while Eray is `present` there is no `el` (there is a proposal).
- **Locked core:** A (frontend), B (`core/posture/*`, `voice_gate.py`, `repeat_guard.py`, `body/ledge.py`
  `_tick_sitting`, `body/locomotion.py` `_pump_moves`, `body/pet_*`, `mind/dialog_loop.py` barge-in; also under the B
  rule `mind/turn_control.py`, `mind/bg_events.py`, `mind/console_io.py`) and C (`core/brain*.py`) are UNCHANGED.
- **Privacy:** no encounter/experience evidence is recorded from meeting and Omni pause moments; no window title in
  `life.json` (Eray's rhythm only as type + time); `data/life.json` and its backup are in `.gitignore`.
- **Way of working:** tests are in script form (`check(cond, msg)`, `main()`; `python tests/<ad>_test.py`); they do not
  go to the network (LLM `core.llm_gateway.create` is patched); fake clock (`now=` arguments + patching the modules'
  `time.time`); `JARVIS_LIFE_FILE`, `JARVIS_WILL_FILE`, `JARVIS_RAPPORT_FILE` point to temporary paths;
  `config/settings.py` loads `.env` with `override=True`, so env is written AFTER it. Write/Edit are used, no heredoc
  (the backslash trap).
  `data/browser_profile`, `.venv`, `model`, `logs`, `node_modules`, `backups` are not listed.
- **Test rule (CLAUDE.md):** in each task only the single tests of the touched modules are run. The full run
  (`python tests/run_all.py`) + `python tools/lint.py` ONLY in Task 11, once. The lint ceiling is not raised (BLE001 only
  downward).
- **No commit** (only when Eray asks). The last step of each task is a task report instead of "commit" (`.superpowers/sdd/
  2026-11-21-y1-yasam-motoru/progress.md`; "Ruling:" lines are Claude decisions).

## Review Focus
1. **Executor exception:** if an option's executor (speech, shell, thinking) throws, the tick must not crash, the urge
   must not be spent and the ongoing activity must not break → Task 4 `yurutucu_istisnasi`.
2. **A ripening from the gate while the arbiter is busy:** when a watch comment ripens on the VoiceGate thread while a
   tick decision is in progress, the comment must be dropped but the `yorum` urge must not be spent (so the scene can be
   weighed again) → Task 5 `kapi_mesgul`.
3. **The clock goes back / the system clock jumps** (NTP, daylight saving time): habit, satiation and liking age must
   not go negative and there must be no exception → Task 2 `saat_geri`.
4. **Broken `life.json` or missing persona `yasam:`:** Lucy must still decide (with built-in options); the broken file
   must be backed up, and a new write must not silently overwrite it → Task 2 `bozuk_dosya`, Task 4
   `katalog_yerlesik_cakismaz` (empty catalog).
5. **An open experience on restart:** an experience left unclosed must be closed without enjoyment in the new process,
   and must not change the liking with an invented result → Task 2 `yeniden_baslatma_acik_deneyim`.

---

### Task 0: Life simulation harness + today's baseline

**Why:** The frequency of speech, wandering and thinking is a statistical inner state. The Y1 criteria (spec
"Verification") are written against today's (arbiter-less) baseline; the baseline must be measured before the code
changes.

**Files:**
- Create: `tools/life_sim.py`, `tests/life_sim_test.py`, `tests/data/life_sim_taban.json` (produced by Step 2)

**Interfaces — Produces:**
- `run(senaryo: str, tohum: int, dakika: float = 60.0, adim_sn: float = 5.0, gun: int = 1) -> dict` — runs
  `initiative.tick()` with a fake clock; `initiative.register(speak=…, think=…, roam=…, audible=…)` with fake callbacks
  (utterances are counted, no sound); `presence`, the `urges` floor, Eray's activity (patching `initiative.sense`), the
  empty monitor (patching `body_urge.empty_monitor`), emotion (the real `soul/mood` in a temporary file) come from the
  scenario; real `urges`, `initiative` (and later `arbiter`, `life`). Returns: `{"soz": [(t, niyet)], "gezinme": [t], "dusunce": [t], "kararlar": [dict],
  "el": [t], "hic": int}` (`kararlar`/`hic` empty/0 while there is no arbiter).
- Scenarios: `bosta`, `lucy_ile` (intermittent `floor_note_turn("eray")` + `note_user_chat`), `kod` (`odaklı_iş`),
  `oyun`, `video` (`izliyor`), `yok` (`presence` away), `eray_konusuyor` (floor `eray`), `gorusme`, `ritim` (`gun` ≥ 2;
  every day 21:00–24:00 `oyun`, 09:00–12:00 `odaklı_iş`, the rest `boşta`/`yok`; fake local time).
- `sweep(senaryo: str, tohumlar=range(8), **kw) -> list[dict]`; `ozet(sonuclar: list[dict]) -> dict` (per-scenario
  averages of utterances/hour, wandering/hour, thoughts/hour).

- [ ] **Step 1: Tests** (`tests/life_sim_test.py`):
  - `duzenek_deterministik`: same seed → same `soz` and `gezinme`; different seed → different (`bosta`, 60 min).
  - `ag_yok`: patches that fail if `core.llm_gateway.create` and `tools.vision` are called are in place; 0 calls during
    the run.
  - `gorusme_sessiz`: `gorusme` → `soz == []`, `gezinme == []`.
- [ ] **Step 2:** With today's code, write the `sweep` → `ozet` output to `tests/data/life_sim_taban.json` (scenario → `{soz_sa,
  gezinme_sa, dusunce_sa}`); put the values in the report. The Task 11 criteria read this file.
- [ ] **Step 3:** `python tests/life_sim_test.py` → PASS.
- [ ] **Step 4:** Report (no commit).

### Task 1: Utility math (`core/mind/utility.py`)

**Files:**
- Create: `core/mind/utility.py`, `tests/utility_test.py`

**Interfaces — Produces:**
- `EGRI_TURLERI = ("dogrusal", "kuvvet", "lojistik", "ters_lojistik")`
- `@dataclass(frozen=True) class Egri: tur: str; a: float; b: float = 0.0`
- `egri(spec: Mapping | None, yedek: Egri) -> Egri` — unknown type, non-finite or missing parameter → `yedek`.
- `uygula(e: Egri, x: float) -> float` — `x` is first clipped to [0,1], 0 if not finite; `dogrusal`: `clamp(a·x + b)`;
  `kuvvet`: `x ** a` (`a > 0`); `lojistik`: `1 / (1 + exp(−a·(x − b)))`; `ters_lojistik`: `1 − lojistik`. Result [0,1].
- `birlestir(degerler: Sequence[float], kip: str) -> float` — `"ve"`: if any is ≤ 0 → 0, otherwise the geometric
  mean; `"veya"`: `1 − Π(1 − v)`; empty → 0; unknown mode `ValueError`.
- `@dataclass(frozen=True) class Puanli: ad: str; skor: float; katkilar: tuple[tuple[str, float], ...] = ()`
  (`katkilar`: component name → value after the curve).
- `sec(adaylar: Sequence[Puanli], bant: float, keskinlik: float, rng: random.Random) -> Puanli | None` — `E = max skor`;
  `E ≤ 0` or empty → None; `bant` is clipped to [0, 0.5] (engineering fuse); among those with `skor ≥ E·(1 − bant)`,
  a single die weighted by `skor ** keskinlik`.
- `en_cok_katki(p: Puanli, n: int = 2) -> list[str]`; `en_zayif(p: Puanli) -> str | None`.

- [ ] **Step 1: Failing tests** (`tests/utility_test.py`):
  - `egri_sinirlari`: for every type `uygula(e, -1) == uygula(e, 0)`, `uygula(e, 2) == uygula(e, 1)`, result [0,1].
  - `nan_sifir`: `uygula(Egri("dogrusal", 1.0), float("nan")) == 0.0`; `egri({"tur": "x"}, Y) is Y`.
  - `ve_geometrik`: `birlestir([1.0, 0.25], "ve") == 0.5`; `birlestir([0.7, 0.0], "ve") == 0.0`;
    `abs(birlestir([0.5]*4, "ve") - 0.5) < 1e-12` (the number of components does not penalize).
  - `veya`: `abs(birlestir([0.5, 0.5], "veya") - 0.75) < 1e-12`.
  - `sec_bant_disi_hic`: `[Puanli("a", 1.0), Puanli("b", 0.5)]`, `bant=0.2`, 10 000 seeded rolls → "b" 0 times.
  - `sec_cesitlilik`: `[1.0, 0.95]`, `bant=0.1`, `keskinlik=2` → each > 20%.
  - `sec_deterministik`: the same seeded `random.Random` → the same sequence; `sec([], …) is None`.
  - `bant_sigortasi`: with `bant=0.9`, `[1.0, 0.4]` → "0.4" is never chosen (the band was clipped to 0.5).
  - `kaynak_denetimi`: `utility.py` does not contain `import time`; no `per_hour`, `cooldown`, `min_gap`.
- [ ] **Step 2: RED** `python tests/utility_test.py`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: GREEN** `python tests/utility_test.py`
- [ ] **Step 5:** Report.

### Task 2: Inner world section, `tatmin`, persona catalog and her own life store (`core/mind/life.py`)

**Files:**
- Modify: `core/mind/urges.py` (`_YEDEK_YASAM`, the end of `_compute`, `tatmin`), `soul/persona.py` (`yasam()`),
  `config/persona.yaml` (`yasam:` + `ic_dunya.yasam` + `ic_dunya.irade.amac_tau_sn`), `.gitignore`
- Create: `core/mind/life.py`, `tests/life_store_test.py`
- Modify tests: `tests/urges_test.py`

**Interfaces — Produces:**
- `urges.params()["yasam"]` keys (starting values in the YAML below; Task 11 tunes them with the simulation):
  `onem`, `momentum`, `taban_bant`, `kararsizlik`, `keskinlik`, `efor`, `egriler`, `sevgi`, `doyma`, `aliskanlik`,
  `ritim` (including the `canlilik` table), `keyif`, `merak`; `params()["irade"]["amac_tau_sn"]`.
- `urges.tatmin(channel: str, pay: float, now: float | None = None) -> None` — level `× (1 − clamp(pay, 0, 1))`; a
  non-finite share is ignored; unknown channel `ValueError`.
- `soul.persona.yasam() -> dict` — `{"etkinlikler": {anahtar: {...}}}`; if it cannot be read, `{"etkinlikler": {}}`.
- `life` (single writer; `STORE = JARVIS_LIFE_FILE` or `data/life.json`; the `rapport`/`will` pattern: `RLock`, atomic
  writing, not going read-only on a read error, a `.bak` backup of a file read with loss):
  - `@dataclass class Etkinlik: anahtar: str; ad: str; fiil: str; konu: str = ""; baglam: str = ""; onsel: float = 0.5;
    kaynak: str = "persona"; ihtiyac: tuple = (); efor: str = "orta"; duygu: dict = field(default_factory=dict);
    edinme_at: float = 0.0; durum: str = "gecerli"`
  - `catalog(now=None) -> list[Etkinlik]` — persona + acquired ones that have not faded.
  - `sevgi(anahtar, now=None) -> float` — `(önsel·n0 + Σ w·k) / (n0 + Σ w)`, `k = (keyif + 1)/2`, `w = exp(−yaş /
    unutma_tau_sn)`; for an acquired one the prior is `onsel·exp(−yaş / edinilen_tau_sn)`.
  - `doyma(anahtar, now=None) -> float`; `aliskanlik(anahtar, eray_etkinlik: str, now=None) -> float` (the spec §5
    formula; kernel `K(d) = exp(−d² / (2σ²))`, `d` the circular hour difference, `σ = ritim_genislik_sa`).
  - `@dataclass(frozen=True) class Gorunum: etkinlikler: tuple; sevgi: Mapping[str, float]; doyma: Mapping[str, float];
    aliskanlik: Mapping[str, float]` — `view(eray_etkinlik: str, now=None) -> Gorunum` (a single pass through the lock).
  - `note_done(anahtar: str, eray_etkinlik: str, kanit: str = "", amac_id: str = "", now=None) -> str` (experience ID
    `"d<N>"`; satiation rises; the experience is open).
  - `note_outcome(deneyim_id: str, keyif: float | None, kanit: str = "", now=None) -> bool` (None → closes without
    learning).
  - `open_experiences() -> list[dict]`.
  - `note_encounter(konu: str, tur: str, guc: float, kanit: str, now=None) -> str` (`"k<N>"`).
  - `unreviewed() -> dict` — `{"karsilasmalar": [...], "deneyimler": [...yalnız amac_id dolu ve kapanmış]}`;
    `mark_reviewed(ids: Iterable[str]) -> None`.
  - `add_acquired(ad, fiil, konu, baglam, onsel, kanit, now=None) -> str`; `set_acquired_onsel(anahtar, onsel) -> bool`;
    `drop_acquired(anahtar, neden="") -> bool` (False for a persona key).
  - `note_eray_state(tur: str, now=None) -> None` (records only when the type changes; no title; retention is
    engineering); `expected_liveliness(now=None) -> float | None` (kernel × duration-weighted average of
    `ritim.canlilik`; no data → None); `rhythm_confidence(now=None) -> float` (`1 − exp(−veri_günü / guven_tau_gun)`).
  - `note_recalled(kaynak_id: str, now=None) -> None`; `recall_trace(kaynak_id: str, now=None) -> float`.
  - `prompt_line(now=None) -> str` (number-free; the section limit is engineering); `reset_for_tests(path=None) -> None`.

`config/persona.yaml` additions (comments in the persona style: "KURAL DEĞİL, ÖRNEK; önseldir, deneyim değiştirir" (NOT
A RULE, AN EXAMPLE; it is a prior, experience changes it)):

```yaml
yasam:
  etkinlikler:   # duygu: bu hissin isteği artırması (+) / azaltması (−); eksen adları oyunbazlik/ofke/kirginlik/utanma
    erayla_ugrasmak:    {ad: "Eray'la uğraşmak", fiil: takil, sevgi: 0.7, ihtiyac: [ilgi, sikilma], efor: orta, duygu: {oyunbazlik: 0.6, ofke: -0.4, kirginlik: -0.5}}
    gezinmek:           {ad: "boş ekranlarda gezinmek", fiil: gez, sevgi: 0.6, ihtiyac: [sikilma], efor: orta, duygu: {oyunbazlik: 0.3}}
    anilarini_dusunmek: {ad: "anılarını düşünmek", fiil: hatirla, sevgi: 0.45, ihtiyac: [sikilma], efor: hafif, duygu: {kirginlik: 0.3, oyunbazlik: -0.2}}
    erayin_oyununu_izlemek: {ad: "Eray'ın oyununu izlemek", fiil: izle, baglam: oyun, sevgi: 0.7, ihtiyac: [merak], efor: hafif}
    erayla_izlemek:     {ad: "Eray'la birlikte izlemek", fiil: izle, baglam: izliyor, sevgi: 0.65, ihtiyac: [merak], efor: hafif}
    imleci_kovalamak:   {ad: "imleci kovalamak", fiil: kovala, sevgi: 0.5, ihtiyac: [sikilma, ilgi], efor: yorucu, duygu: {oyunbazlik: 0.7}}
    pencere_kenarinda_oturmak: {ad: "pencere kenarında oturup bacak sallamak", fiil: otur, sevgi: 0.6, ihtiyac: [dinlenme], efor: hafif}
    bir_konuyu_kurcalamak: {ad: "bir konuyu kurcalamak", fiil: kurcala, sevgi: 0.6, ihtiyac: [merak], efor: orta}
    muzik_dinlemek:     {ad: "müzik dinlemek", fiil: dinle, sevgi: 0.55, ihtiyac: [dinlenme], efor: hafif}
    arsivini_duzenlemek: {ad: "müzik ve görsel arşivini düzenlemek", fiil: duzenle, sevgi: 0.5, ihtiyac: [uretme], efor: orta}
    gunluk_tutmak:      {ad: "günlük tutmak", fiil: yaz, sevgi: 0.5, ihtiyac: [ifade], efor: hafif}
    bir_sey_uretmek:    {ad: "bir şey üretmek", fiil: uret, sevgi: 0.55, ihtiyac: [uretme], efor: yorucu}
    kendi_videosunu_izlemek: {ad: "kendi seçtiği bir videoyu izlemek", fiil: izle_kendi, sevgi: 0.6, ihtiyac: [merak], efor: hafif}
ic_dunya:
  irade:
    amac_tau_sn: 604800
  yasam:
    onem: {konus: 1.0, takil: 1.0, oner: 1.0, gez: 1.0, hatirla: 0.7, kendi_isi: 1.0, hic: 0.55, hobi: 1.0}
    momentum: 0.5
    taban_bant: 0.15
    kararsizlik: 1.0
    keskinlik: 2.0
    efor: {hafif: 0.3, orta: 0.6, yorucu: 0.9}
    egriler:
      istek: {tur: kuvvet, a: 0.5}
      alicilik: {tur: kuvvet, a: 0.5}
      gorgu: {tur: kuvvet, a: 0.5}
      sevgi: {tur: dogrusal, a: 0.8, b: 0.2}
      doyma: {tur: ters_lojistik, a: 8.0, b: 0.6}
      duygu_uyumu: {tur: dogrusal, a: 1.0, b: 0.0}
      enerji_uyumu: {tur: dogrusal, a: 0.6, b: 0.4}
      sessizlik: {tur: dogrusal, a: 0.7, b: 0.3}
      aliskanlik: {tur: dogrusal, a: 0.6, b: 0.0}   # katkı
      amac: {tur: dogrusal, a: 0.5, b: 0.0}         # katkı
      bos_alan: {tur: dogrusal, a: 0.5, b: 0.0}     # katkı
      huzur: {tur: lojistik, a: 8.0, b: 0.6}
      gorgu_baskisi: {tur: lojistik, a: 8.0, b: 0.7}
      yorgunluk: {tur: lojistik, a: 8.0, b: 0.7}
    sevgi: {n0: 3.0, unutma_tau_sn: 1209600, edinilen_tau_sn: 604800, unutma_esigi: 0.1}
    doyma: {artis: 0.35, tau_sn: 1800}
    aliskanlik: {tau_sn: 1209600, ritim_genislik_sa: 1.5, etkinlik_benzerlik: 0.3}
    ritim: {pay: 0.5, alt: 0.45, ust: 0.8, guven_tau_gun: 4, canlilik: {oyun: 1.0, lucy_ile: 1.0, izliyor: 0.7, geziniyor: 0.6, diğer: 0.5, odaklı_iş: 0.5, boşta: 0.2, yok: 0.0}}
    keyif: {sikilma: 0.5, duygu: 0.5, eray: 1.0, kesilme: 0.8, dogal_bitis: 0.1, cevapsiz: 0.3}
    merak: {zayif: 0.25, orta: 0.45, guclu: 0.65}
```

- [ ] **Step 0:** Before the change, record the `urges.params()` output for 3 seeds (`"2026-11-21"`, `"a"`, `"b"`) as
  golden values in `tests/urges_test.py` (only the existing keys).
- [ ] **Step 1: Failing tests:**
  - `tests/urges_test.py`: `kayma_dizisi_korunur` (every existing value in 3 seeds equal to the golden one within 1e-12), `yasam_bolumu`
    (`params()["yasam"]["egriler"]["istek"]["tur"] == "kuvvet"`; `momentum` differs between two seeds), `yasam_yedek`
    (persona cannot be read → fallback values, no crash; `taban_bant ≤ 0.5`), `tatmin` (level 1.0 → `tatmin(…, 0.4)` → 0.6; share 1.5 → 0;
    `nan` → unchanged; `tatmin("yok", …)` → `ValueError`).
  - `tests/life_store_test.py`:
    - `sevgi_onsel`: no experience → `sevgi("gezinmek") == 0.6`.
    - `sevgi_ogrenir`: five experiences with enjoyment +1 → liking > 0.6; five experiences −1 (on another key) → < prior.
    - `sevgi_soner`: `10 × unutma_tau_sn` after the last experience, `abs(sevgi − önsel) < 0.01`.
    - `edinilen_duser`: `add_acquired(..., onsel=0.45)`; after `edinilen_tau_sn · ln(0.45/0.1)` it is not in the
      catalog.
    - `persona_birakilamaz`: `drop_acquired("gezinmek") is False`, it stays in the catalog.
    - `doyma`: two `note_done` → satiation rises and is < 1; after `10 × doyma_tau` it is < 0.01.
    - `aliskanlik_sifir_gecmis`: no history → `aliskanlik(...) == 0.0` for each of the 24 hours (exact equality).
    - `aliskanlik_saat`: 10 days, every day at 23:00 enjoyment 0.8 → `aliskanlik(23:00) > 3 × aliskanlik(10:00)`; lower
      for another Eray activity.
    - `saat_geri` (Review Focus 3): record `at` = 3600 s ahead of now → `sevgi`, `doyma`, `aliskanlik` without exception,
      finite, [0,1].
    - `ritim_veri_yok`: `expected_liveliness() is None`, `rhythm_confidence() == 0.0`.
    - `ritim_aksam_oyun`: 14 days of `note_eray_state` with Task 0's `ritim` calendar → `expected(22:00) > expected(10:00)`.
    - `kalicilik`: write → new-process equivalent (`reset_for_tests(path)`, read again) → the same liking/satiation.
    - `bozuk_dosya` (Review Focus 4): broken JSON in the file → a `.bak` backup is created while reading; then
      `note_done` writes the file and the backup stays in place.
    - `yeniden_baslatma_acik_deneyim` (Review Focus 5): an open experience is persistent; when read again it is closed,
      `keyif is None`, liking unchanged.
    - `prompt_sayisiz`: `prompt_line()` contains no digits.
    - `kaynak_denetimi`: inside `life.py` there is no `.hour ==`, `.hour <`, `per_hour`, `cooldown`, `min_gap`, `sleep(`, `from soul
      import mood`.
- [ ] **Step 2: RED** `python tests/urges_test.py` + `python tests/life_store_test.py`
- [ ] **Step 3: Implement.** Add `data/life.json` and `data/life.json.*.bak` to `.gitignore`.
- [ ] **Step 4: GREEN** the same two tests + `python tests/initiative_urges_test.py` (the drift sequence consumers were
  not affected).
- [ ] **Step 5:** Report.

### Task 3: Arbiter (`core/mind/arbiter.py`) + small `initiative` APIs

**Files:**
- Create: `core/mind/arbiter.py`, `tests/arbiter_test.py`
- Modify: `core/mind/initiative.py` (only the new public functions `satisfy`, `pass_over`, `perform`), `core/config.py`
  (`yasam.v1`), `core/nervous_system/event_bus.py` (`YASAM_KARAR`)

**Interfaces — Consumes:** Task 1 (`utility`), Task 2 (`life.view`, `life.note_done`, `life.note_outcome`, `params()["yasam"]`).

**Interfaces — Produces:**
- `core/config.py`: `"yasam.v1": Setting(bool, True, "Yaşam motoru (Y1, ADR-058): kendiliğinden davranış fayda hakeminden; kapalıyken Lucy kendiliğinden hiçbir şey başlatmaz (sigorta; eski yol yok)")`.
- `event_bus.YASAM_KARAR = "yasam.karar"` (added to `TOPICS`); payload `{v, secenek, tur, etkinlik, neden, kaynak}`.
- `initiative.satisfy(kanal: str, pay: float) -> None` (`urges.tatmin`; `pay ≥ 1` → `note_spoken(kanal, "spoke")`
  equivalent, the ready state ends); `initiative.pass_over(kanal: str) -> None` (`clear_ready` + `discharge(kanal, "silent")`);
  `initiative.perform(ad: str, *args) -> object` (the raw return of the registered callback; if missing or on error →
  None, logged).
- Arbiter types:
  - `TURLER = ("soz", "beden", "ifade", "ic", "el", "hic")`; `SONUCLAR = ("yapildi", "basladi", "engellendi", "bos")`.
  - `@dataclass(frozen=True) class Bilesen: ad: str; x: float; kip: str = "gerekli"; neden: str = ""` (`kip ∈ {"gerekli",
    "katki"}`; curve name = `ad`).
  - `@dataclass(frozen=True) class Sonuc: durum: str; kanit: str = ""`.
  - `@dataclass(frozen=True) class Secenek: ad: str; tur: str; tetik: frozenset; bilesenler: tuple = (); birlesim: str =
    "ve"; onem: str = ""; etkinlik: str = ""; kanal: str = ""; surer: bool = False; bolunebilir: bool = True; tatmin:
    Mapping[str, float] = field(default_factory=dict); yap: Callable[["Secim"], Sonuc] | None = None; bitir:
    Callable[["Secim"], None] | None = None; ipucu: str = ""` (`onem`: an `ic_dunya.yasam.onem` key; empty → 1.0;
    `ipucu`: a short name in human language, for the runner-up in the explanation).
  - `@dataclass(frozen=True) class Durum: now: float; kaynak: str; olgun: frozenset; olaylar: tuple; ctx: object;
    duzey: Mapping[str, float]; alicilik: Mapping[str, float]; beden_alicilik: float; zemin: Mapping; varlik: str;
    duygu: Mapping[str, float]; sikilma: float; enerji: float; yorgunluk: float; eray_etkinlik: str; eray_tonu: str;
    simdiki: "Secim | None"; yasam: "life.Gorunum"; amaclar: tuple; ozerklik: bool; gorev_motoru: bool;
    bos_monitor: bool; ses_caliyor: bool` (`alicilik` keyed by speech channel name).
  - `@dataclass class Secim: id: str; secenek: Secenek; skor: float; neden_tr: str; ikinci: str; ikinci_engel: str;
    olgun: frozenset; olaylar: tuple; kaynak: str; at: float; deneyim_id: str = ""`.
- Functions:
  - `register(ad: str, reklamci: Callable[[Durum], Iterable[Secenek]]) -> None`; `unregister(ad: str) -> None`.
  - `olay_bildir(tur: str) -> None`; `bekleyen_olaylar() -> tuple[str, ...]` (empties it; queue length is engineering).
  - `durum_al(olgun, olaylar, kaynak: str, ctx=None, now=None) -> Durum` (reads without holding the arbiter lock; `amaclar =
    tuple(will.goals())`, empty until Task 8 if `will.goals` does not exist; `eray_tonu = soul/affect` latest tone; `bos_monitor =
    body_urge.empty_monitor()`; `ses_caliyor = initiative._lucy_audible()` via a public wrapper).
  - `karar(olgun=(), olaylar=(), kaynak: str = "tick", ctx=None, now=None, rng=None) -> Secim | None` — flag off
    or single flight busy → None. Gates (spec §3): speech → `kanal ∈ olgun`, floor not `eray`/`lucy`, `varlik` audible,
    not `ses_caliyor`; body → `beden_alicilik > 0`; hand → `ozerklik and gorev_motoru`; `yap is not None`; `tetik ∩
    (olgun ∪ olaylar) ≠ ∅` or `tur == "hic"` or the ongoing option; if the ongoing option cannot be interrupted, others
    of the same type are closed. Score: the spec §3 formula (`gerekli` → `utility.birlestir(…, birlesim)`, `katki` → `Π(1 + u)`, ongoing option
    `× (1 + momentum · sevgi · (1 − doyma))`); choice `utility.sec` (`bant = taban_bant · (1 + kararsizlik ·
    duygu["playful"])`). Record: the decision ring (engineering size).
  - `yurut(secim: Secim) -> Sonuc` — calls the executor (exception → `Sonuc("engellendi", "yürütücü hatası")`, logged);
    `yapildi`/`basladi` → `initiative.satisfy` for `secenek.tatmin`, for unchosen ripe channels
    `initiative.pass_over`, if `secenek.etkinlik` exists `life.note_done` (`deneyim_id` is written to the Secim), `surer` → it becomes the ongoing
    option (the previous one's `bitir` is called); `bos` → only `pass_over` (including the chosen channel); `engellendi` → no
    urge is spent. Publishes `YASAM_KARAR` outside the lock.
  - `bitti(secim_id: str, keyif: float | None = None, kanit: str = "") -> None`; `simdiki() -> Secim | None`.
  - `son_kararlar(n: int = 8) -> list[dict]`; `prompt_line(now=None) -> str` (only the latest non-`hic` decision: "Az önce
    kendiliğinden yaptığın: <ipucu> (<neden_tr>)" (What you just did on your own: <ipucu> (<neden_tr>)); age with the
    words "az önce" (just now)/"biraz önce" (a little while ago); no digits).
  - `reset_for_tests() -> None`.
- `neden_tr`: the `neden` phrases of the chosen option's two `utility.en_cok_katki` components joined with `"; "` + if there is a runner-up
  `" — <ikinci.ipucu> da aklından geçti ama <ikincinin en_zayif bileşeninin neden sözü>"`. A component with an empty `neden` is skipped.

- [ ] **Step 1: Failing tests** (`tests/arbiter_test.py`; fake advertisers, fake `initiative.satisfy/pass_over`
  recorders, a test hook `_durum=` on `karar` for a hand-built `Durum` instead of `durum_al`):
  - `kapilar_zemin`: floor `eray` → the `soz` option 0 times in 1000 decisions; `hic` is chosen.
  - `kapilar_olgun`: a speech option whose channel is not ripe is not a candidate.
  - `kapilar_el`: `ozerklik=False` → `el` 0 times; `True, gorev_motoru=False` → 0 times.
  - `yurutucusuz_yok`: an option with `yap=None` is never chosen.
  - `hic_her_zaman`: only the `hic` advertiser → `hic`.
  - `bant_ve_en_iyi`: with known inputs the strong option mostly, an option scored `E·0.4` 0 times in 10 000 decisions.
  - `katki_ceza_degil`: the score of an option whose `aliskanlik` contribution has x=0 equals the same option without the
    contribution.
  - `surdurme`: of two options with equal base scores, the ongoing one is chosen > 60%; if the ongoing option cannot be
    interrupted, the other one of the same type is not a candidate.
  - `tek_ucus`: during a decision held inside an advertiser with a `threading.Event`, a second `karar` → None.
  - `yurutucu_istisnasi` (Review Focus 1): `yap` throws → `Sonuc.durum == "engellendi"`, `satisfy`/`pass_over`
    not called, the exception did not leak out, `simdiki()` unchanged.
  - `tatmin_ve_kismi`: ripe `{seslenme, hareket}`, chosen `tatmin={"seslenme": 1.0}` → `satisfy("seslenme", 1.0)` and
    `pass_over("hareket")`.
  - `engellendi_harcamaz` / `bos_kismi`: `engellendi` → no calls at all; `bos` → only `pass_over`.
  - `neden_sayisiz`: `neden_tr` not empty, `re.search(r"\d", neden_tr) is None`, contains the `neden` of the chosen option's strongest component;
    `prompt_line()` has no digits.
  - `bayrak_kapali`: `yasam.v1=False` → `karar(...) is None`.
  - `olay_kuyrugu`: three `olay_bildir` → `bekleyen_olaylar()` gives three, then empty.
  - `olay_yayini`: one `YASAM_KARAR` per `yurut`, with `secenek`, `neden`, `kaynak` in the payload.
  - `kilit_disi_cagri`: calling `arbiter.son_kararlar()` from inside an advertiser does not deadlock (snapshot rule).
  - `kaynak_denetimi`: no `per_hour`, `cooldown`, `min_gap`, `MAX_`, `sleep(`, `.hour` inside `arbiter.py`.
  - `tests/initiative_urges_test.py` addition: `satisfy` / `pass_over` / `perform` (error swallowed, None).
- [ ] **Step 2: RED** `python tests/arbiter_test.py`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: GREEN** `python tests/arbiter_test.py` + `python tests/initiative_urges_test.py`
- [ ] **Step 5:** Report.

### Task 4: Verbs and built-in advertisers (`core/mind/advertisers.py`)

**Files:**
- Create: `core/mind/advertisers.py`, `tests/advertisers_test.py`

**Interfaces — Consumes:** Task 3 (`Secenek`, `Bilesen`, `Durum`, `Sonuc`, `register`, `initiative.perform`), Task 2
(`life.Gorunum`, `life.recall_trace`, `life.note_recalled`, `soul.persona.yasam`), `will.next_proposal`,
`will.propose`, `will.desire`, `memory/sessions.get_recent_summaries`, step 4's `autonomy` candidates and start function
(its name is read from the current code).

**Interfaces — Produces:**
- `@dataclass(frozen=True) class Fiil: ad: str; tur: str; tetik: frozenset; uygun: Callable[[Durum], bool]; yap:
  Callable[[Secim], Sonuc]; bitir: Callable[[Secim], None] | None = None; surer: bool = False; bolunebilir: bool = True`
- `register_fiil(f: Fiil) -> None`; `fiiller() -> dict[str, Fiil]`; `install() -> None` (registers the built-in verbs
  and advertisers with the arbiter; calling it again is safe). Later slices (C4/C5/Y2/step 5) only call `register_fiil`.
- Built-in verbs (the spec §4 table): `takil`, `oner`, `gez`, `hatirla`, `kendi_isi`; built-in options
  `konus:<kanal>` (`seslenme`, `kiskanclik`, `ic_ses`, `yorum`, `anlatim`), `oner`, `hic`.
- Option names: `konus:<kanal>`, `oner`, `hobi:<anahtar>`, `beden:gez` (fallback if there is no `gez` in the catalog),
  `el:kendi_isi:<will_id>`, `hic`.
- Component inputs (all clipped to [0,1], 0 if not finite): `istek = min(1, duzey[kanal])`; `alicilik =
  alicilik[kanal]`; `gorgu = beden_alicilik`; `sevgi`, `doyma` (from `Gorunum`); `aliskanlik` (contributing); `duygu_uyumu =
  0.5 + 0.5 · Σ eğilim_e · eksen_e` (`oyunbazlik→playful`, `ofke→anger`, `kirginlik→hurt`, `utanma→flustered`; interface
  mapping); `enerji_uyumu = 1 − |efor − enerji|` (`ic_dunya.yasam.efor`); `amac` (contributing) = the strength of the
  related active goal; `bos_alan` (contributing) = `bos_monitor`; `sessizlik = 1 − exp(−ctx.idle_sec / ozel_ses.girdi_tau_sn)`; `hic` (`veya`):
  `huzur = 1 − max(olgun kanalların istek'i, 0)`, `gorgu_baskisi = 1 − max(alicilik)`, `yorgunluk = max(yorgunluk,
  1 − enerji)`. For each component the advertiser gives a number-free `neden` phrase (e.g. `bos_alan` → "sol ekran
  boştu" (the left screen was empty) — which monitor comes from `perception/screen_state`; `gorgu_baskisi` → "Eray
  <etkinlik>").
- Executors (today's `tick` side effects move here; spec §3a):
  - `konus:seslenme` (`kaynak == "tick"`): `perform("speak", "callout", ipucu)`; True → `initiative.note_callout_unanswered()`
    + `engaged(_spoke_relief("seslenme", 0.6))` → `yapildi`; otherwise `engellendi`. `takil` takes the same path, with a
    wish to tease Eray affectionately added to the hint (prompt text; not Lucy's sentence).
  - `konus:kiskanclik` / `konus:ic_ses`: today's `speak("jealousy", … _jealousy_hint())` / `speak("inner_monologue", …)`
    + the same `engaged` shares.
  - While `kaynak.startswith("kapi:")`, the speech option's executor is giving permission: `Sonuc("basladi", "söz kapıdan
    üretiliyor")` (the caller produces the words).
  - `oner`: the body of today's `initiative._propose` (the permission passes through the ready state).
  - `gez`: `perform("roam", {"niyet": "kesif"})` True → `engaged(0.25)`, `Sonuc("basladi", "gezinme komutu kabukta")`;
    otherwise `engellendi`.
  - `hatirla`: available = `get_recent_summaries` is not empty; summary choice: among the latest summaries, the one with
    the lowest `recall_trace` (if there is root-based context similarity, that first; the implementer uses the 0-token
    path of `memory/retrieval` and does not call embeddings); `perform("recall", reason, extra)` → if text comes back,
    `life.note_recalled(id)`, `yapildi`; otherwise `bos`.
    `recall` is a separate registration: it calls `inner_monologue.think(reason, extra)` directly (Task 5 registers it);
    today's `think=` (`consider`) trigger path does not change.
  - `el:kendi_isi:<id>`: available = `ozerklik and gorev_motoru and varlik == "away"` and the candidate passes `may_pursue`/K1;
    the executor is step 4's start function → task ID → `Sonuc("basladi", "görev <id>")`, `surer=True`, `bitir` = stop via the
    task ledger (ADR-049).
  - An `el` type activity in the catalog (if its verb `kurcala`/`dinle`/`uret`… is registered): the executor `will.desire(metin=ad, siddet=
    secim.skor kırpılmış, kaynak="yasam", is_tanimi=<etkinlik tarifi>)` → `Sonuc("yapildi", "istek doğdu")` (spec K9).
  - `hic`: `Sonuc("yapildi")`.

- [ ] **Step 1: Failing tests** (`tests/advertisers_test.py`; fake `Durum`, fake `perform`):
  - `soz_yalniz_olgun`: ripe `{seslenme}` → `konus:seslenme` and `hobi:erayla_ugrasmak` exist, `konus:yorum` does not.
  - `katalog_yerlesik_cakismaz`: `gezinmek` in the catalog → the only option with the `gez` verb is `hobi:gezinmek`,
    no `beden:gez`; empty catalog → `beden:gez` exists and the `sevgi` component is neutral (Review Focus 4
    `bos_katalog`).
  - `yeteneksiz_fiil_yok`: `imleci_kovalamak` (`kovala` unregistered) → no option.
  - `el_kapilari`: `ozerklik=False` → no `el:`; `True` + `varlik="present"` → no `el:`, and with a ripe `oneri` there is `oner`.
  - `el_hobi_istek_dogurur`: a fake `kurcala` verb registered, `ozerklik=True` → when the option is executed `will.desire(...,
    kaynak="yasam")` was called once; no tool was called.
  - `hatirla_ozetsiz_yok` / `hatirla_az_anilan`: no summary → no option; of two summaries, the one with the lower
    `recall_trace` is chosen.
  - `hic_oyunda_guclu`: `eray_etkinlik="oyun"`, `alicilik≈0.003` → `hic` score > `konus:seslenme` score.
  - `girdiler_sinirli`: 200 random `Durum` (including NaN) → every `x` in [0,1], finite.
  - `yurutuculer`: `konus:seslenme` → `perform("speak", "callout", …)` once, `yapildi` if `speak` is True, `engellendi`
    if False; with the gate source `perform` is never called; `gez` → `perform("roam", {"niyet": "kesif"})`.
  - `neden_sozleri`: the `neden` of every component with a contribution > 0 is filled and has no digits.
  - `kaynak_denetimi`: no `per_hour`, `cooldown`, `min_gap`, `.hour`, `sleep(` inside `advertisers.py`.
- [ ] **Step 2: RED** `python tests/advertisers_test.py`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: GREEN** `python tests/advertisers_test.py` + `python tests/arbiter_test.py`
- [ ] **Step 5:** Report.

### Task 5: `initiative` wiring — tick and the speech gate go through the arbiter

**Files:**
- Modify: `core/mind/initiative.py` (`tick`, `allows_speech`, event reporting in `_triggers` + `life.note_eray_state`,
  `_motion_step` is deleted, `_propose` stays in its form moved into the executor), `core/mind/autonomy.py` (its own die
  is removed; the tick call is removed), `core/inner_monologue.py` (`register(…, recall=…)`), `core/mind/arbiter.py` (bus subscriptions:
  `presence.changed` → `olay_bildir("varlik")` + `life.note_eray_state`, `affect.changed` → `olay_bildir("duygu")`,
  `activity.changed` `ended` → `olay_bildir("etkinlik_bitti")`), `advertisers.install()` at startup (the place that
  first imports the arbiter: `initiative`)
- Modify tests: `tests/initiative_urges_test.py`, `tests/consumers_urges_test.py`, `tests/ct1_motion_test.py`,
  `tests/autonomy_test.py` (items that assume order/dice move to arbiter semantics; content changes justified in the
  report)
- Create: `tests/arbiter_initiative_test.py`

**Interfaces — Consumes:** Task 3, Task 4.

**Interfaces — Produces:**
- `tick() -> str` (spec §3a): `ctx = sense()`; `_triggers(ctx)` → every trigger `arbiter.olay_bildir(tur)` (`etkinlik_degisti`,
  `bosa_dustu`, `sohbet_bitti`, `ilginc_an`, `sikilma`) and, if there is a trigger, today's `_call("think", why)` (thinking in parallel,
  K2); feeders unchanged; ripening: `seslenme`, `kiskanclik`, `ic_ses`, `oneri` → `_roll(kanal, receptivity(niyet),
  now)`, `hareket` → today's body die (`body_receptivity`); if `olgun` and `bekleyen_olaylar()` are empty, `""`; otherwise
  `arbiter.karar(olgun, olaylar, "tick", ctx)` → `""` if None (no spending); `yurut` → the option name if
  `yapildi`/`basladi`, otherwise `""`.
- `allows_speech(niyet, ctx=None) -> tuple[bool, str]`: presence / floor / voice checks unchanged; if the channel is
  already ready, today's `_roll` ready path (the arbiter is not asked); if `_roll` newly fires while not ready, `arbiter.karar({kanal}, (),
  f"kapi:{niyet}", ctx)`: None → `clear_ready(kanal)`, `(False, "susar: karar verilemedi")` (no spending); chosen
  `konus:<kanal>` → `(True, …)`; another option → `arbiter.yurut(sec)`, `(False, "susar: başka bir şey seçti: <ad>")`.
- `autonomy`: `candidates(now)` and the start function unchanged; the probabilistic start in `tick(now)` is removed (K15).

- [ ] **Step 1: Failing tests** (`tests/arbiter_initiative_test.py`; fake callbacks, fake clock, seeded):
  - `tick_tek_karar`: `seslenme` and `hareket` levels high, receptivity open → in one tick `arbiter.karar` exactly
    once, `olgun ⊇ {"seslenme", "hareket"}` (counter patch).
  - `tick_bos`: no ripening and no event → `karar` is not called, `tick() == ""`.
  - `tetik_dusunce_paralel`: the "sohbet bitti" (chat ended) trigger → the `think` callback once AND `sohbet_bitti` in
    the event queue.
  - `kapi_soz_secildi`: `allows_speech("watch")`, `yorum` newly fired, the arbiter chooses `konus:yorum` → True; in the
    same trial a second call is True without opening a new decision.
  - `kapi_alternatif`: the arbiter chooses `hic` → False, reason "başka bir şey seçti" (chose something else), the
    `yorum` level dropped by `kismi_tuketim`.
  - `kapi_mesgul` (Review Focus 2): the arbiter lock is held → False "karar verilemedi" (the decision could not be
    made), the `yorum` level unchanged.
  - `zemin_dolu_hakem_yok`: floor `eray` → `allows_speech` False, `karar` call count 0.
  - `seslenme_yan_etkileri`: when `konus:seslenme` is executed, `note_callout_unanswered` and `engaged` with today's
    shares.
  - `gezinme_hakemden`: `hareket` ripe, the arbiter chooses `hobi:gezinmek` → `roam` `{"niyet": "kesif"}` once; no
    `_motion_step` (source audit).
  - `kendi_isi_uzakta`: `away` + `ozerklik` + `task_engine` + a candidate → within 200 seeded ticks the start function is
    called with `Yetki` `lucy_hedefi` and the correct `ref`; `present` → never called, the proposal path works.
  - `bayrak_kapali_sessiz`: `yasam.v1=False`, 10 000 ticks with high urges → `speak`, `roam`, start 0 (the single fuse
    test).
  - `varlik_olayi`: when `presence.changed` is published, the next tick has `varlik` in `olaylar`; a record in the `life`
    rhythm ring.
  - `kaynak_denetimi`: no fixed-order `allows_speech("callout")` … `_motion_step` sequence in the `initiative.tick`
    source.
- [ ] **Step 2: RED** `python tests/arbiter_initiative_test.py`
- [ ] **Step 3: Implement;** convert the items in the old tests that assume order/dice to arbiter semantics (what
  changed and why: in the report).
- [ ] **Step 4: GREEN** `python tests/arbiter_initiative_test.py` + `python tests/initiative_urges_test.py` +
  `python tests/consumers_urges_test.py` + `python tests/ct1_motion_test.py` + `python tests/autonomy_test.py` +
  `python tests/life_sim_test.py`
- [ ] **Step 5:** Report.

### Task 6: Enjoyment and closing the experience

**Files:**
- Modify: `core/mind/life.py` (`KeyifGirdisi`, `keyif`), `core/mind/arbiter.py` (tracking open experiences, closing),
  `core/mind/initiative.py` (`note_user_chat` → `arbiter.note_user_turn()`), `soul/self_control.py` (`arbiter.note_silenced()`
  when a request for silence/less talking is applied)
- Test: `tests/life_keyif_test.py`

**Interfaces — Produces:**
- `@dataclass(frozen=True) class KeyifGirdisi: sikilma_once: float; sikilma_sonra: float; valens_once: float;
  valens_sonra: float; oyunbaz_once: float; oyunbaz_sonra: float; eray_arti: float = 0.0; eray_eksi: float = 0.0;
  kesildi: bool = False; dogal_bitti: bool = False; cevapsiz: bool = False`
- `life.keyif(g: KeyifGirdisi) -> float | None` — weights `ic_dunya.yasam.keyif`: `sikilma·(once − sonra) +
  duygu·((Δvalens + Δoyunbaz)/2) + eray·(eray_arti − eray_eksi) − kesilme·kesildi + dogal_bitis·dogal_bitti −
  cevapsiz·cevapsiz`, clipped to [−1, 1]; None if all differences are 0, there is no Eray signal and no flag is set.
- `arbiter.note_user_turn() -> None`; `arbiter.note_silenced() -> None`; `arbiter.note_affect(kind: str) -> None`
  (called by the `affect.changed` subscription; `joke`, `affection`, `thanks`, `apology` → plus; `insult`, `ai_label`, `ignored`,
  `short_reply` → minus — a structural mapping of the emotion event types that Understanding already provides).
- Closing rule (spec §3a): a speech experience closes at Eray's next utterance (`note_user_turn`); if the next
  spontaneous decision comes without Eray speaking, it closes with `cevapsiz=True`; a non-speech instant experience at
  the next decision; an ongoing experience at `bitti`. Every closing is `life.note_outcome(deneyim_id, life.keyif(...))`.

- [ ] **Step 1: Failing tests** (`tests/life_keyif_test.py`):
  - `kanitsiz_none`: unchanged input → None; `note_outcome(…, None)` does not change the liking.
  - `takil_guldu`: `hobi:erayla_ugrasmak` is executed → `note_affect("joke")` → `note_user_turn()` → enjoyment > 0, liking rose.
  - `takil_terslendi`: `note_affect("insult")` → enjoyment < 0, liking fell.
  - `cevapsiz`: utterance → no utterance from Eray → new decision → enjoyment < 0 and `|keyif| ≤ cevapsiz` weight.
  - `sus_kesti`: utterance → `note_silenced()` → enjoyment ≤ −half of the kesilme weight.
  - `gez_sikilma_dustu`: boredom before/after `hobi:gezinmek` 0.8 → 0.4 → enjoyment > 0.
  - `kirpma`: extreme inputs → enjoyment exactly −1 or 1.
- [ ] **Step 2: RED** `python tests/life_keyif_test.py`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: GREEN** `python tests/life_keyif_test.py` + `python tests/arbiter_test.py` + `python tests/self_control_test.py`
  (if it exists; otherwise `python tests/rapport_test.py`)
- [ ] **Step 5:** Report.

### Task 7: Rhythm → energy (`soul/mood.py`)

**Files:**
- Modify: `soul/mood.py` (`_decay` energy target; new `_ritim_hedef`)
- Test: `tests/rhythm_energy_test.py`

**Interfaces — Consumes:** `life.expected_liveliness`, `life.rhythm_confidence`, `params()["yasam"]["ritim"]`.

**Interfaces — Produces:**
- `mood._ritim_hedef(taban: float, now: float) -> float` — `beklenen is None` → `taban` (exactly); otherwise
  `taban + pay · güven · (alt + (ust − alt) · beklenen − taban)`, [0,1]. The `target` in `_decay` passes through here
  after today's computation. A `life` read error → `taban` (swallowed, logged).

- [ ] **Step 1: Failing tests** (`tests/rhythm_energy_test.py`; temporary `mood.json` and `life.json`):
  - `veri_yok_birebir`: with an empty `life`, the energy sequence over a 2 h fake flow equals, within 1e-12, its twin
    where `_ritim_hedef` is patched to return `taban`.
  - `aksam_hevesli`: 14 days of the `ritim` calendar → `_ritim_hedef(0.45, 22:00) > _ritim_hedef(0.45, 10:00)`.
  - `guven_kademeli`: the effect with 1 day of data is smaller than with 14 days.
  - `kilit_tek_yon`: no `soul.mood` / `from soul import mood` in the `life.py` source (source audit).
- [ ] **Step 2: RED** `python tests/rhythm_energy_test.py`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: GREEN** `python tests/rhythm_energy_test.py` + `python tests/affect_test.py` + `python tests/affect_sim_test.py`
- [ ] **Step 5:** Report.

### Task 8: Small goals (`core/mind/will.py`)

**Files:**
- Modify: `core/mind/will.py` (`Istek` fields, `DURUMLAR += "tamamlandi"`, goal functions, `strength`, `feed_strength`,
  `next_proposal`, `prompt_line`), `core/mind/advertisers.py` (the `amac` contributing input from `will.goals`)
- Test: `tests/will_goal_test.py`

**Interfaces — Produces:**
- New `Istek` fields (with defaults; the old `will.json` is read without migration): `tur: str = "istek"` (`"istek" | "amac"`),
  `ilgili: list = field(default_factory=list)` (catalog keys), `ilerleme: list = field(default_factory=list)`
  (`{at, not, kanit}`).
- `goal(metin: str, siddet: float, ilgili: Iterable[str] = (), kaynak: str = "yansima", now=None) -> dict`;
  `goal_progress(gid: str, not_: str, kanit: str, now=None) -> bool` (empty evidence → False);
  `goal_close(gid: str, durum: str, neden: str = "", now=None) -> bool` (`durum ∈ {"tamamlandi", "vazgecti"}`);
  `goals(now=None) -> list[dict]` (live goals, strength with `amac_tau_sn`).
- `strength` uses `amac_tau_sn` for a goal; `feed_strength` and `next_proposal` exclude goals; at the end of `prompt_line`
  "Amaçların: …" (Your goals: …) (number-free, within `BOLUM_SINIRI`).

- [ ] **Step 1: Failing tests** (`tests/will_goal_test.py`):
  - `amac_onerilmez`: a single record that is a goal → `next_proposal() is None`, `feed_strength() == 0`.
  - `amac_yavas_soner`: a wish and a goal with the same intensity; after `istek_tau_sn` the goal's strength > the wish's
    strength.
  - `ilerleme_kanitli`: `goal_progress(id, "…", "")` False; with evidence True and `ilerleme` has one item.
  - `kapanis`: `goal_close(id, "tamamlandi")` → not in `goals()`; invalid status → False.
  - `eski_dosya_gocsuz`: old JSON without a `tur` field → the record is `istek`, behavior the same.
  - `prompt_amac_sayisiz`: `prompt_line()` contains "Amaçların" (Your goals), no digits.
  - `advertisers_amac_katkisi`: in the related activity's option the `amac` contributing input is > 0, in an unrelated
    one 0.
- [ ] **Step 2: RED** `python tests/will_goal_test.py`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: GREEN** `python tests/will_goal_test.py` + `python tests/will_test.py` + `python tests/advertisers_test.py`
- [ ] **Step 5:** Report.

### Task 9: Reflection (`core/mind/life_review.py`) + encounter producer

**Files:**
- Create: `core/mind/life_review.py`, `tests/life_review_test.py`
- Modify: `config/agents.json` (purpose `yasam_yansima`: a copy of the `learn` chain, its own runaway fuse), `core/model_policy.py`
  (if needed, if it recognizes purposes), `core/mind/arbiter.py` (`life_review.maybe_review(...)` when the ongoing option ends and on the
  `sohbet_bitti` event; the same in the `presence` `away` subscription), `core/watch_react.py` (if a voiced comment has
  `interest ≥ 2/3` and the activity is not `görüşme` and Omni is not paused, `life.note_encounter(konu=medya ya da sayfa
  başlığı, tur="izleme", guc=interest, kanit=sahne özeti)`)

**Interfaces — Produces:**
- `maybe_review(sinir: str, now=None) -> bool` — False if `life.unreviewed()` is empty or a reflection is running;
  otherwise `review_now` on a background thread, True.
- `review_now(now=None) -> dict` — `{"uygulanan": [...], "reddedilen": [...], "cagri": bool}` (directly in the test).
- `build_messages(girdi: dict, gorunum: life.Gorunum, amaclar: list[dict]) -> list[dict]` — a fixed system prefix (Lucy's
  point of view, rules, schema; spec §8) + a variable user part.
- `parse(text: str) -> dict | None` (single-line JSON; a format job); `validate(cikti: dict, girdi: dict, gorunum) ->
  tuple[list[dict], list[dict]]` (spec §8 rules); `apply(ogeler: list[dict], now=None) -> None` (`life.add_acquired`
  — prior `ic_dunya.yasam.merak[merak]`, `life.set_acquired_onsel`, `life.drop_acquired`, `will.goal`, `goal_progress`,
  `goal_close`); after a successful call `life.mark_reviewed(girdi kimlikleri)`.

- [ ] **Step 1: Failing tests** (`tests/life_review_test.py`; `core.llm_gateway.create` patched, with a counter):
  - `girdi_yoksa_cagri_yok`: only closed experiences without goals → `maybe_review` False, 0 calls.
  - `tur_basina_cagri_yok`: 50 `note_user_turn` without a boundary → 0 calls.
  - `karsilasma_tek_cagri`: one encounter + two boundaries in a row → 1 call; then `unreviewed()` is empty.
  - `yeni_ilgi`: output `{"ilgiler":[{"islem":"yeni","ad":"Valorant maçları","fiil":"izle","konu":"Valorant",
    "baglam":"oyun","merak":"orta","kanit":["k1"]}],"amaclar":[]}` → an acquired activity in the catalog, prior 0.45.
  - `kanitsiz_reddedilir`, `bilinmeyen_fiil_reddedilir` (`"fiil":"ucak_kullan"`), `persona_birakilamaz`
    (`"islem":"birak","anahtar":"gezinmek"`) → not applied, in `reddedilen`.
  - `kayitsiz_fiil_kabul`: `fiil: "kurcala"` (present in the verb registry but its executor is not available) → the
    interest is written, no option arises.
  - `bozuk_json`: the model returns `"{bozuk"` → nothing is applied, the inputs stay unreviewed.
  - `amac_yeni_ve_ilerle`: a `yeni` goal → in `will.goals()`, `ilgili` filled; in the next call `ilerle` + evidence →
    `ilerleme` has one item.
  - `onek_sabit`: for two different inputs the system message is exactly the same (cache).
  - `karsilasma_mahremiyet`: on the `watch_react` path, if the activity is `görüşme` or Omni is paused → `note_encounter`
    is not called.
- [ ] **Step 2: RED** `python tests/life_review_test.py`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: GREEN** `python tests/life_review_test.py` + `python tests/consumers_urges_test.py` (the watch_react touch) +
  `python tests/llm_fallback_test.py` (agents.json)
- [ ] **Step 5:** Report.

### Task 10: Consciousness, persona and the inner voice's wish context

**Files:**
- Modify: `core/nervous_system/consciousness.py` (`arbiter.prompt_line()` and `life.prompt_line()` after the private
  inner voice and the `will` line), `config/persona.yaml` ("### 9. Kendi hayatın" (Your own life) after `{irade}` in
  `identity`), `core/inner_monologue.py` (likes and goals at the end of `_desire_context`)
- Test: `tests/life_prompt_test.py`

**Interfaces — Produces:**
- Persona text (verbatim; in the persona style):

```yaml
  ### 9. Kendi hayatın
  - Sevdiğin şeyler var; bilincinde "Sevdiğin şeyler" diye görünür. Bunlar senin zevkindir ve yaşadıkça değişir: keyif
    aldıkça daha çok seversin, kötü geçtikçe soğursun, yeni şeylere merak salarsın.
  - Onlardan dürüstçe söz edersin; yapmadığın bir şeyi yaptım demezsin, yalnız sevdiğini söylersin.
  - Kendiliğinden yaptığın bir şeyin nedeni sorulursa bilincindeki "Az önce kendiliğinden yaptığın" satırından, kendi
    sözünle anlatırsın; sorulmadıkça kendini açıklamazsın.
```

- `inner_monologue._desire_context()` additional part: "Sevdiğin şeyler: …" (Things you like: …) (the names of the
  three activities with the highest liking) and "Amaçların: …" (Your goals: …) (if any); no numbers.

- [ ] **Step 1: Failing tests** (`tests/life_prompt_test.py`):
  - `bilinc_satirlari`: after a `hobi:gezinmek` decision, `consciousness.prompt_block()` contains "Az önce
    kendiliğinden" (Just now, on your own) and "Sevdiğin şeyler" (Things you like); these two lines have no digits; the
    block does not exceed `BLOCK_MAX`; the "Son cümlelerin" (Your last sentences) line is still in the block.
  - `hic_satiri_yok`: only `hic` decisions → no "Az önce kendiliğinden" (Just now, on your own) line.
  - `persona_bolumu`: `soul.persona.identity()` contains "### 9. Kendi hayatın".
  - `istek_baglami`: `inner_monologue._desire_context()` contains the name of the most liked activity.
- [ ] **Step 2: RED** `python tests/life_prompt_test.py`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: GREEN** `python tests/life_prompt_test.py` + `python tests/consciousness_test.py` + `python tests/will_test.py`
- [ ] **Step 5:** Report.

### Task 11: Simulation criteria, tuning, full run

**Files:**
- Modify: `config/persona.yaml` (tuning `ic_dunya.yasam`; `urges._YEDEK_YASAM` the same), `tests/life_sim_test.py`

- [ ] **Step 1: Tests** (`tests/life_sim_test.py`; 8 seeds; baseline `tests/data/life_sim_taban.json`; spec "Verification"):
  - `soz_tavan_ve_taban`: in every scenario utterances/hour ≤ 1.0 times the baseline; in `bosta` and `lucy_ile` ≥ 0.5
    times.
  - `gezinme_seyreklesmez`: `bosta`, `lucy_ile` wandering/hour ≥ 0.8 times the baseline.
  - `oyun_kod_sessiz`: `oyun`, `kod` utterances/hour ≤ baseline (≈ 0).
  - `zemin_dolu`: `eray_konusuyor` → 0 speech decisions (10 000 decisions).
  - `gorusme_ve_el`: `gorusme` 0 speech, 0 body; in all scenarios `ozerklik` off → `el == []`.
  - `hic_var`: in every scenario `hic > 0`; in `oyun` the most frequent choice is `hic`.
  - `cokme_yok`: with two in-band options in the same `Durum`, each > 10% in 1000 decisions.
  - `neden_var`: the `neden_tr` of every non-`hic` decision is filled and has no digits.
  - `dusunce_ayni`: thoughts/hour has the same distribution as the baseline (the difference of seed averages is smaller
    than 20% of the baseline).
  - `sevgi_degisir`: 14 simulated days, a fake `joke` after `takil` → the liking of `erayla_ugrasmak` higher than the
    prior; lower in the `insult` twin.
  - `aliskanlik_ve_ritim`: in the `ritim` scenario on day 14 `expected(22:00) > expected(10:00)` and the energy target
    evening > morning.
- [ ] **Step 2:** Tune the `ic_dunya.yasam` values with the simulation until the criteria are green; the values found
  and the comparison with the baseline (utterances/hour, wandering/hour, `hic` share) go into the report.
- [ ] **Step 3:** `python tests/run_all.py` → all tests PASS (those needing a live server SKIP).
- [ ] **Step 4:** `python tools/lint.py` → passed, ceiling not raised.
- [ ] **Step 5:** Report (values, full run counts).

### Task 12: Documents
- **ADR-058:** the draft in the spec goes into `docs/ARCHITECTURE_DECISIONS.md` (after ADR-057); "in code, unit-tested;
  not tried live"; the Task 11 measurement numbers; K1–K16; E1–E6 defaults. If the step 4 agent is working in that file,
  its latest state is read first and no conflict is created. **ADR-037** "Durum" (Status): a note that L1 and L6 were
  realized by ADR-058; **ADR-044**: a Y1 note; **ADR-048**: a "ripening ≠ decision" note; the step 4 ADR: the `autonomy`
  die became an arbiter option (K15).
- `docs/ARCHITECTURE.md`: the arbiter (decision ring) and her own life (`data/life.json`) into the "Tek otoriteler"
  (single authorities) table; inventory rows #16 "Kişilik evrimi" (personality evolution), #18 "İnisiyatif"
  (initiative), #20 "Lucy'nin kendi etkinlikleri" (Lucy's own activities) ("in code, unit-tested; not tried live");
  `yasam.karar` into the event catalog.
- `docs/MODULE_MAP.md`: `utility`, `arbiter`, `advertisers` (new verb registration = new capability), `life`, `life_review`,
  `tools/life_sim.py`, `ic_dunya.yasam`, persona `yasam:`.
- `docs/LUCY_STATE_CONTRACT.md`: a new §10 "Her own life — `data/life.json`" (records, single writer, retention), goal
  fields and `tamamlandi` into §9, `tatmin` and "ripening ≠ decision" into §8.
- `docs/DEVELOPMENT_ROADMAP.md`: Y1 in code ✅, waiting for the live test; next C4 ∥ C6.
- `docs/ERAY_VIZYON_VE_KARARLAR.md` §8: the Y1 Claude decisions (K1–K16) in one line; E1–E6 into §11.
- `AI_HANDOFF.md`: Section 1/2/3 update; live items into 3B (spec "Verification → Live"); memory record (the `MEMORY.md`
  active plan line).
- No test (documents).
