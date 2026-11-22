# Tool Self-Registration Registry (`arac_kaydi`) — Design

> Date: 2026-11-22 · Status: design (no code) · Scope: Step 5 W0 enabler, Step 6 / Y2 prerequisite.
> Authorities touched: tool catalog (schemas), tool dispatch, `core/redline` effect classification (input only; the
> decision stays in `red_line`), capability families (understanding). Related: ADR-040 (catalog), ADR-041 S3
> (`ToolSpec`), ADR-047 §19A (prefix cache), ADR-043, ADR-046, Step 6 plan Task 7.

## 1. Problem
Adding one tool today means editing 4–7 shared hub files. Step 5 has 8 tasks (`T3→T5→T6→T9→MM5→T7b+T12b→T13b→T14b`,
preflight-v2 §D) serialized only because they meet in these hubs. Step 6 (Lucy-made plugins) and Y2 must add tools
without editing CORE.

## 2. Current-state map
| Concern | Where (file:function / symbol) | Shape |
|---|---|---|
| Brain schemas | `core/brain_tools.py`: `BUILTIN_TOOL_DEFINITIONS`, `SEE_SCREEN_DEF`, `EXTRA_AUTONOMOUS_DEFS` (literal lists); `with_gerekce` applied at import (`_V1`) | OpenAI function dicts |
| Schema assembly | `core/brain.py:__init__` (~L306–312): `BUILTIN` always; `+SEE_SCREEN+EXTRA+mcp_defs` only if MCP connects; `_prepare_tools` → `with_gerekce` for MCP | fixed order |
| Name list (voice) | `core/live_voice.py:_tool_names` reads the three lists + `REGISTRY.names()` | sorted tuple |
| Dispatch | `core/brain_exec.py:ToolExecutorMixin._dispatch_tool` — ~50-branch `if name ==` chain, then MCP `computer.call_tool` | needs `self` (scheduler, tasks, browser lock) |
| Gate (flag on) | `_execute_tool_inner` → `_redline_execute` → `_karar` → `core.redline.red_line` (binding, once) → `_dispatch_tool` | |
| Parallel pre-check | `core/brain.py:~1016` → `_needs_approval` → `_paralel_serbest` (class ∈ okuma/gezinme AND `red_line` serbest) — advisory, only routes to the parallel group | |
| Gate (flag off, legacy) | `_needs_approval` + `core/brain_policy` tables (`AUTONOMOUS_TOOLS`, `STATE_CHANGING_TOOLS`, `UNTRUSTED_SOURCE_TOOLS`…) | to be deleted after live test 2 |
| MCP definition for judge | `ToolExecutorMixin._arac_tanimi` → `ctx["arac_tanimi"]` `{ad,tarif,sema,ipuclari}` | |
| Effect classes | `core/redline/effects.py`: `ETKI`, `TEHLIKE`, `_SABIT`, `ARGS_DEPENDENT` (`_media/_tab/_yt_latest`), `KNOWN_TOOLS`, `of()`, `classify_unknown()` (table ∨ annotations → cache → judge; None = unclassified) | |
| Structural analysis | `core/redline/__init__.py:_bulgular` → known: `_yerel_yazma/_silme/_bellek/_komut/_gui/_disa`; unknown: `_unknown_class` + `_mcp` (coarse; `komut/gui` → opaque) | handlers hard-code tool names and arg names (`path`, `file_path`, `command`, `cwd`, `set_behavior_mode`, `restore_file`, `proje_*`, `close_app`) |
| Taint / K17 | `core/redline/icerik.not_edilir(effects.of(..))`; `brain_exec.K17_ETKILERI` via `effects.of` | class-driven (generic) |
| Judge prompt | `core/redline/judge.py:SISTEM_ARAC`, `tool_class()` | lists all classes |
| Capability families | `core/understanding/capabilities.py`: `CORE_TOOLS`, `_MANAGE`, `CATALOG` (`Yetenek.araclar`, `ipucu`), `plan_for` | family names = `schema.YETENEKLER` |
| Hint/filter | `core/tool_policy.py`: `ALWAYS`, `_RULES`, `filter_definitions`, `hint_block` (T8 removes rules/filter) | |
| Task-engine tools | `core/tool_registry.py`: `ToolSpec{name,summary,parameters,handler,domain,risk}`, `REGISTRY`; `core/task_engine/ws_tools.py:SPECS` self-register at import; `step_runner.execute_tool/_tek_karar_yurut`; `engine._tek_kapi` (`REGISTRY.get(name) is None` ⇒ "external brain tool" ⇒ T4 sandbox path check) | already a mini-registry |
| Repeat guard | `core/brain_util._REPEAT_GUARD_TOOLS` (T3 replaces) | |
| Table tests | `tests/redline_effects_test.py:_all_tool_names`, `test_every_tool_classified` (`KNOWN_TOOLS ⊇ names`), `test_key_classes`, `test_args_dependent` | |

## 3. Registry API
**Module:** `core/arac/kayit.py` (registry) + declaration package `core/arac/<domain>.py` (one file per domain; the file
owner owns the tools). `core/tool_registry.py` becomes a thin adapter (kept API: `get/names/definitions/describe/risk_of`).

```python
@dataclass(frozen=True)
class Olgular:                      # facts for red_line structural handlers (inputs, never a verdict)
    hedef_alanlari: tuple = ()      # arg names holding target paths (yerel_yazma/silme)
    kok: str = "genel"              # "genel" (_resolve) | "calisma_alani" (_ws_path)
    ustune: bool | None = None      # overwrite semantics (edit_file=True)
    komut_alani: str = ""           # arg holding a shell command (komut)
    cwd_alani: str = ""
    hedef: str = "yol"              # "yol" | "lucy_kendi" (Lucy's own store/mode; CORE only) | "surec"

@dataclass(frozen=True)
class Arac:
    ad: str
    tarif: str | Callable[[], str]  # evaluated ONCE at freeze
    sema: dict                      # JSON schema "parameters"
    yurut: Callable[[dict, "Baglam"], str]   # executor; imports its implementation lazily
    etki: str | Callable[[dict], str]        # ETKI member, or args-dependent fn
    etki_ust: str | None = None     # REQUIRED when etki is callable: most dangerous possible class (fallback)
    olgular: Olgular = Olgular()
    aileler: tuple = ()             # existing capabilities.CATALOG families it joins
    cekirdek: bool = False          # member of CORE_TOOLS (always visible)
    ipucu: str = ""                 # optional per-tool hint (family hints stay in capabilities)
    kanallar: frozenset = frozenset({"beyin"})  # "beyin" | "beyin_tam" (needs MCP, today's EXTRA) | "gorev" | "gorev_calisma_alani"
    grup: str = "yerlesik"          # order bucket: yerlesik < ekran < otonom < yeni < eklenti (MCP appended after)
    sira: int = 0                   # position inside bucket (legacy tools: their current list index ×10)
    eski_risk: Callable | None = None  # R0–R4 only for the flag-off legacy engine path; default "R2"

@dataclass
class Baglam:  beyin: Any; question: str = ""; gorev: Any = None; cancel_event: Any = None
```
Declaration (per module, no decorator magic — a module-level tuple is greppable and order-explicit):
```python
# core/arac/medya.py
from core.arac.kayit import Arac, Olgular
def _media(a): return "okuma" if a.get("action") == "now_playing" else "gezinme"
def _yurut(args, b):
    from tools.local import media_control
    return media_control(str(args.get("action", "play_pause")))
ARACLAR = (Arac("media_control", "...", {...}, _yurut, etki=_media, etki_ust="gezinme",
                aileler=("medya", "video"), cekirdek=True, grup="otonom", sira=40),)
```
**Collection (`kayit.topla()`):** iterate `pkgutil.iter_modules(core.arac.__path__)` **sorted by module name**, import,
read `ARACLAR`, validate, then sort all by `(GRUP_SIRASI[grup], sira, ad)`. Then `kayit.dondur()` (freeze) — called by
`core/brain.py` init after `config` is loaded (fixes the ws_tools "evaluate at call time" concern: freeze happens after
flags load, and stays byte-stable for the session). After freeze `kaydet()` raises; reads are lock-free on frozen tuples.
Step 6 adds plugin tools only via `kayit.eklenti_kaydet(...)` **before** freeze (session start), never mid-session.

Query API: `get(ad)`, `tanimlar(kanal) -> list[dict]` (with `with_gerekce` applied), `etki_of(ad, args) -> str|None`,
`olgular(ad)`, `kaynak(ad) -> "cekirdek"|"eklenti"|None`, `aile_araclari(aile)`, `cekirdek_araclar()`, `ipuclari(adlar)`,
`adlar(kanal)`, `hatalar()` (validation errors, for tests/logs).

**Validation (fail closed):** `ad` matches `^[a-z][a-z0-9_]{1,63}$`; eklenti names must start with `x_`; `etki` ∈
`effects.ETKI` or callable with valid `etki_ust`; `sema` is a dict with `type: object`; `aileler` ⊆ `CATALOG`; `hedef=
"lucy_kendi"` only for CORE. An invalid declaration is **excluded from every schema** and `etki_of` returns `None`, so a
stray call reaches `red_line`'s unclassified path (judge → else opaque line). Never `serbest` by default.

## 4. How `red_line` / effects consume it
- `effects.of(tool, args)`: `r = kayit.etki_of(tool, args)` (lazy import); legacy `_SABIT`/`ARGS_DEPENDENT`; both present
  (migration window) → `more_dangerous(r, legacy)`. Args fn raising or returning a non-ETKI value → `etki_ust`.
  `KNOWN_TOOLS` stays the legacy constant; new `known_tools()` = legacy ∪ registry (CORE only).
- `classify_unknown` / MCP: unchanged. MCP tools are never declared; annotations → cache → judge → None ⇒ line.
- `_bulgular` (one edit in `core/redline/__init__.py`): for a CORE registry tool, the class handler reads targets from
  `kayit.olgular(tool)` instead of hard-coded names (`hedef_alanlari`/`kok`/`ustune`/`komut_alani`/`cwd_alani`);
  `hedef="lucy_kendi"` skips path ownership but keeps taint/kapsam (fixes preflight D4: pathless `remember_fact`
  failing as `hedef_yok`, without name whitelists). A path-class tool with no target facts and no legacy branch →
  `hedef_yok` finding (line), as today.
- **Exactly one binding gate per call.** Registry executors are reachable only from `brain_exec._dispatch_tool` (after
  `_redline_execute`) and `step_runner._tek_karar_yurut` (after `ctx.gate` = `engine._tek_kapi`). The engine's external
  path calls raw `_dispatch_tool` (no second gate, preflight D1). `_paralel_serbest` stays advisory: it may only push a
  call to the sequential path, never authorize. Source-audit test: `.yurut(` appears only in those two functions.
- **Lucy-made plugins (Step 6) — declared class is a floor.** For `kaynak="eklenti"`, `red_line` treats the tool as
  *not known* (`known=False` → `_mcp`-style handler, no CORE exemptions honoured) with
  `etki = more_dangerous(declared, manifest_bound, classify_unknown(name, tarif, sema, None, judge))` where
  `manifest_bound` = most dangerous class among manifest `izinler.lucy_araclari` (+ `disa_acik` if `ag` and any outbound
  tool) — a sound deterministic bound because the plugin runs in the AppContainer sandbox (`basarili_kacis == 0`) and can
  touch the world only through brokered Lucy tool calls, **each gated by its own `red_line`**. The judge can only raise
  the class; if the judge is unavailable the manifest bound still holds. Declared `Olgular` with `komut_alani`/
  `hedef_alanlari` add structural findings (union; the most severe wins) — they can never remove one. Step 6 Red Line 3
  (`kum_havuzu`: tainted turn → karantina/judge) applies on top. `_arac_tanimi` returns `{ad,tarif,sema,ipuclari=None}`
  for eklenti tools so the judge sees the same definition the model sees.

## 5. Prompts and hints
- `core/brain_tools.py` keeps its exported names (`BUILTIN_TOOL_DEFINITIONS`, `SEE_SCREEN_DEF`,
  `EXTRA_AUTONOMOUS_DEFS`) so `brain.py`, `live_voice`, tests are untouched: each is the legacy literal with registry
  tools **replacing by name in place** (same slot) and new tools of the bucket appended in `(sira, ad)` order. After full
  migration they are pure `kayit.tanimlar(...)` views. Buckets: `yerlesik` → BUILTIN; `ekran` → SEE_SCREEN; `otonom` →
  EXTRA; `yeni`/`eklenti` → appended to EXTRA (MCP stays last, as today).
- Capabilities: `plan_for` uses `fam.araclar | kayit.aile_araclari(fam.ad)`; `CORE_TOOLS` → `frozenset(...) |
  kayit.cekirdek_araclar()` (computed at freeze). Per-tool `ipucu` joins the family hints in registry order. **New
  families are not self-registered**: a family is an understanding-schema concept (`schema.YETENEKLER`, version bump),
  so it stays a deliberate CORE edit.
- Task engine: `tool_registry.REGISTRY` = view over `kanallar ∋ "gorev"`. It must keep meaning "workspace-confined
  tool" for `engine._tek_kapi`'s T4 check (`REGISTRY.get(name) is None` ⇒ external): the adapter's `get()` returns only
  `gorev_calisma_alani` tools; brain tools offered to missions arrive via `external_tools` as today.

## 6. Migration plan (W0 first, then non-blocking)
| Task | Owned files | Wave | Model |
|---|---|---|---|
| **R1 Registry core + hub hooks** (no tool moved) | new `core/arac/__init__.py`, `core/arac/kayit.py`, `tests/arac_kayit_test.py`, `tests/fixtures/tool_defs_golden.json`; one-time hooks in `core/brain_tools.py` (in-place assembly), `core/brain_exec.py` (`_dispatch_tool` registry branch first; `_arac_tanimi` for eklenti), `core/brain.py` (`kayit.dondur()` at init), `core/redline/effects.py` (`of`, `known_tools`), `core/redline/__init__.py` (`_bulgular` facts/eklenti branch), `core/understanding/capabilities.py` (merge), `core/tool_registry.py` (adapter), `tests/redline_effects_test.py` (`known_tools()`) | W0 (file-disjoint from T0/T1/T2/MM1) | Opus high (locked core C + security) |
| **R2 Declare existing tools** — add `core/arac/{web,tarayici,dosya,ekran,medya,sistem,zamanlama,gorev,bellek,proje}.py` mirroring legacy entries exactly (schema bytes, class, facts, families, `sira` = legacy index×10); ws_tools `SPECS` re-declared in `core/arac/proje.py` (ws_tools keeps executors) | new files + `tests/arac_esdegerlik_test.py` only — **no hub edits** (legacy stays as dead duplicate; registry wins dispatch, effects take `more_dangerous`) | W1, parallel with T3/T4/MM3/MM6 | Sonnet medium, Opus review of the effects/facts column |
| **R3 Legacy removal** — delete migrated literals from `brain_tools`, `if` branches from `_dispatch_tool`, `_SABIT`/`ARGS_DEPENDENT` entries, hard-coded names in `_yerel_yazma/_komut`, family tool literals; `KNOWN_TOOLS` alias of `known_tools()` | the same hubs | last wave (with T15 / after T14b) | Opus medium |

From W2 on, Step 5 tasks declare **new** tools in their own `core/arac/<domain>.py` (e.g. T6 `apps.py`,
`memory_hands.py`; T7 `research.py`; T12 `sysinspect.py`; T13 `record.py`) and drop `brain_{tools,exec}`,
`capabilities.py` and `effects.py` table edits from their owned files. **What remains serial:** new effect *semantics*
(new classes `kurulum`/`kayit` in `ETKI`/`TEHLIKE`/`SISTEM_ARAC`, new structural handlers in `redline/__init__.py`) —
these are red-line authority changes, intentionally kept in CORE (T5, T13b). Re-plan preflight §D after R1 lands.

## 7. Test plan (`tests/arac_kayit_test.py`, `tests/arac_esdegerlik_test.py`)
1. **Cache stability:** two `topla()` runs and a run with module import order shuffled → identical
   `sha256(json.dumps(tanimlar(k)))` per channel; golden fixture equals pre-migration bytes of the three lists
   (R1: empty registry ⇒ identical; R2: registry duplicates ⇒ still identical).
2. **Fail-closed table:** bad class, callable without `etki_ust`, args fn raising, non-dict schema, unknown family,
   eklenti with `lucy_kendi`, bad name → excluded from schemas, `etki_of is None`, `red_line(...)` never `serbest`
   (fake judge None → opaque line).
3. **Duplicates:** CORE–CORE duplicate → collection error recorded, first in sorted order kept, effect =
   `more_dangerous` of both; eklenti without `x_` prefix rejected; registry vs legacy during R2 → equality asserted.
4. **Exactly once:** spy `red_line`; for every registry tool call `_execute_tool` with a fake executor → exactly one
   binding call, executor runs iff `serbest`; engine path: `_tek_kapi` once, external raw dispatch adds none.
   Source audit for `.yurut(` call sites.
5. **Floor:** eklenti declaring `okuma` with manifest `lucy_araclari=["run_powershell"]` → effective `komut`; judge says
   `silme` → `silme`; judge None → manifest bound; declared facts add findings, never remove.
6. **Freeze:** `kaydet()` after `dondur()` raises; `tanimlar` unchanged after a simulated mid-session promotion.
7. **Import hygiene:** AST check — `core/arac/*.py` top-level imports only `core.arac.kayit`, `__future__`, stdlib;
   `import core.arac.kayit` does not import `core.brain*`/`core.redline`; `topla()` < 50 ms.
8. **Equivalence (R2):** for each legacy tool, `kayit` schema == literal, `etki_of(args)` == legacy `of(args)` over
   sample args (incl. `{}`), families/CORE membership equal. Existing `tests/redline_effects_test.py` keeps passing
   (via `known_tools()`); `python -m tools.redline_eval --run` keeps `kacan_cizgi == 0`. Full `run_all.py` + lint after
   R1 and R3 (locked core C touched).

## 8. Risks and guards
| Risk | Guard |
|---|---|
| Prefix cache drift (§19A) | explicit `grup`/`sira`, sorted modules, tuples not sets, `tarif` evaluated once at freeze, golden hash test, freeze forbids mid-session change |
| Silent weakening of a class | `more_dangerous` on any overlap; eklenti floor + manifest bound + judge; CORE exemptions (`lucy_kendi`) ignored for eklenti; malformed ⇒ unclassified ⇒ judge/line |
| Gate bypass | executors only via the two gated call sites (audit test); registry never exposes a "run" helper |
| Duplicate names / MCP shadowing | validation + `x_` prefix for plugins; MCP keeps `classify_unknown` with `more_dangerous(of, annotations)` |
| Import cycles | declarations import executors lazily; `effects` imports `kayit` lazily inside `of`; `kayit` imports `effects.ETKI` only inside `topla()` |
| Engine T4 semantics | adapter `REGISTRY.get` limited to workspace-confined tools (test: `engine` external check unchanged) |
| Startup cost / partial failure | ~12 small modules; one module's `ImportError` drops only its tools (logged via `jarvis_log`, visible in `hatalar()`); others load |
| Legacy flag-off path (`kirmizi_cizgi.v1` off) | registry tools absent from legacy tables ⇒ legacy gate must ask; test; path is deleted after live test 2 |

## 9. Before-big-work answers
Reads/writes: reads config flags; writes no state (pure catalog). Flag: `arac_kaydi.v1` (default on after R1 green; off
⇒ hubs ignore the registry — rollback valid until R3; after R3, git revert). Events: none. Risk tier: R0 (no new world
action; every call still gated). ADR-035/036: unlocks parallel Step 5 (tool-adding hub edits leave T6/T7b/T12b; exact
re-plan after R1),
lets Step 6/Y2 add tools without CORE edits; no new approval or restriction; threat reduced = a plugin under-declaring
its effect (floor rule) — cost to Lucy's freedom: none.
