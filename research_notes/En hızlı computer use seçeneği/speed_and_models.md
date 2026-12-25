# Fast computer use: techniques and models (research notes, 2026-12-15)

Situation: Lucy's executor = screenshot -> LLM -> one action, ~3 s/call, 13-18 calls for "draw a circle in Paint and
save". Target: a 5-step task in a few seconds. Available: Bedrock Claude Sonnet 4.6, DeepSeek V4.1 Flash 1214
(OpenAI-compatible host), free Gemini (AI Studio API + app), OpenRouter free.

Bottom line first: per-call latency is not the main lever. **The call count is.** Sonnet 4.6 at ~3 s x 15 calls is
~45 s. Cutting it to 1-3 model calls (batching, code-as-action, UIA by name, replay) gets you to a few seconds.
Swapping models alone does not.

---

## A. Speed techniques: what is measured

### A1. Multi-action per response (speculative batching)
- **UFO2 (Microsoft, arXiv 2504.14603, 2025; older but the Windows reference design):** "speculative multi-action
  execution". One LLM call predicts several actions, and the runtime checks each one against live UIA control state
  before running it. Measured: success rate stays about the same as single-action mode, while average steps (LLM calls)
  drop "by up to 10% on WAA and ... 51.5% on OSWorld-W". The paper's example: select a heading in Word, then click
  Center. That is one LLM call instead of two.
  https://arxiv.org/html/2504.14603v2
- **Claude batch actions (Anthropic docs):** the computer toolset can return several tool_use blocks (click, type,
  screenshot) in one response, and the harness runs them in order. If one fails, the rest of the batch gets a halt
  result. Caveat for us: the docs say Sonnet 4.6 / Opus 4.6 / 4.7 support computer use **only via `computer_20251124`**
  (beta header). The batch-action text is written for the new `computer_toolset_20260801`. Whether Sonnet 4.6 emits
  multiple computer tool_use blocks per turn under 20251124 is **unverified**. Test it on our own Bedrock calls.
  The new toolset also adds about 4,500 input tokens of definition overhead.
  https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool
- **Windows community harness for DeepSeek (dsh-win-computer-use, BSD-3):** "one batch tool runs a whole
  find/click/type/wait/screenshot sequence in a single model round trip". Steps reference UIA elements by name
  (`{"op":"click","window":"X","name":"Save"}`), so there is no coordinate math. It drives windows through focus-free
  paths (PrintWindow, background typing). Two tools only, "a separate tool per verb costs schema tokens on every
  request". This is the closest existing design to what Lucy needs. https://github.com/wwwort/dsh-win-computer-use

### A2. Code-as-action
- **DeepSeek Harness's official CUA MCP profile** exposes `cua_get_api_reference`, `cua_run_code`, `cua_reset`. The
  model writes a program against an app/window object API, and the programs "retain application and window objects".
  The Windows provider is a ".NET helper using Windows UI Automation". So the vendor's own computer-use path for
  V4.1-Flash-1214 is **code-as-action over UIA**, not pixel-by-pixel.
  https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/docs/subsystems/computer-use.md
- **Agent JIT Compilation (arXiv 2605.21470, web agents):** caches generated code plans. It reports a 5.3x latency
  gap between the best and worst code-plan candidates, which means plan shape matters a lot. (From the search snippet;
  I did not read the full paper.)
- For Paint, "draw a circle and save" written as code looks like this: UIA-focus Paint, select the Ellipse tool by
  name, one `smooth_drag` with shift held, ctrl+s, type the name, enter, then one verification screenshot. That is 1
  model call plus 1 check, against 13-18 calls today.

### A3. Skill / trajectory caching and replay (learn once, replay without the model)
- **PreAct (arXiv 2606.17929, Pine AI, June 2026):** the first successful run is compiled into a state-machine
  program (states = screen predicates, transitions = actions). Later runs replay it with "no per-step language-model
  calls" and check the screen before every step. Control goes back to the agent "the moment something is off".
  Figure 5 calls warm runs "an order of magnitude faster", and on Android "a warm task that hits the corpus finishes in
  seconds". The one-time compile-and-verify step costs about one extra solve. Key lesson: **verify before storing.**
  With the gate off, "all 48 gate-off warm replays score 0" on WebArena, because faulty programs pile up. The second
  lesson: a cache miss must fall back to the full agent. With that fallback, PreAct was statistically indistinguishable
  from Muscle-Mem on WebArena. Tested on AndroidWorld, OSWorld and WebArena, with Gemini 3 Flash as the agent.
  https://arxiv.org/html/2606.17929v1
- **Muscle-Mem (pig.dev, open source):** a behaviour cache built for computer use on legacy Windows apps. It replays
  recorded tool-call sequences when `Check` callbacks match the environment and otherwise falls back to the agent. The
  launch thread noted that cache validation is the hard part. In PreAct's head-to-head it is a "blind linear cache"
  baseline. https://gh.r-mj.com/hypermodern-dev/muscle-mem
- Related work named in arXiv 2607.28399: Agent Workflow Memory (Wang 2024), ActionEngine (Zhong 2026), SkillDroid
  (Chen 2026), SKILL.nb (2026). All of them compile past successes into gated, reusable skills. Also "From Interaction
  Traces to Persistent Skills" (arXiv 2609.04869) and "Muscle Memory for Agents: Compile not Merely Retrieve"
  (arXiv 2608.08995). I did not read these.
- Vendor practice: Cyberdesk replays approved trajectories (blog, Apr 2026, not peer-reviewed).

### A4. Speculative / anticipatory execution
- **AAPT (arXiv 2607.28399, Jul 2026):** while the screen is quiet, the model pre-compiles a small conditional
  "policy tree" (guards, pre-authorized actions, deadlines). At event time a cheap observer only picks the matching
  branch, and anything off-tree halts and re-plans. Its claimed thesis is that missed transient GUI events are "a
  scheduling failure rather than a reasoning failure". The authors are candid that the gains are narrow: the positive
  end-to-end result is limited to two Qwen3.5-MoE checkpoints on one scenario family. They also found that flipping one
  schema token moved tree validity from 88.1% to 18.3%, and that "~100 ms latency shift" changes outcomes. Useful idea
  for waiting on dialogs (Save As), not a primary speed lever. https://www.alphaxiv.org/abs/2607.28399.md

### A5. Where latency actually goes
- **OSWorld-Human (arXiv 2506.16042, 2025):** on Agent S2, planning and reflection calls are 75-94% of total
  latency, step latency grows with trajectory length (history), and top agents take **1.4-2.7x more steps than
  necessary** compared with human-annotated efficient trajectories. The fixes it implies are fewer steps, cheaper
  planning/reflection calls, and short history. https://arxiv.org/html/2506.16042v1

### A6. Accessibility-tree first, pixels as fallback
- UFO2 (hybrid UIA plus vision), the DeepSeek Windows provider (UIA), and dsh-win-computer-use (UIA by name) all put
  UIA first on Windows. UIA lookups take milliseconds and need no model grounding. Pixels are for canvases (the Paint
  drawing area) and apps with poor UIA.

### A7. Grounding model as a fast click locator
Pattern: the planner says "click the Ellipse tool" and a small local grounding model returns x,y. This removes the
planner's need to output coordinates and lets the planner be text-only/cheap. Accuracy numbers are below (section B1).
Latency for a local 4-8B VLM on an RTX-class GPU was **not found in any source**. My estimate, not measured: a few
hundred ms per grounding call with vLLM or llama.cpp at 4-bit for a short coordinate output, plus image encoding.
Benchmark this before relying on it.

---

## B. Models

### B1. Local grounding models (open weights)
Holo2 (H Company, Sep 2025, model card): fine-tuned from Qwen3-VL-Thinking.
| Model | License | ScreenSpot-Pro | ScreenSpot-v2 | OSWorld-G | OSWorld (agent) |
|---|---|---|---|---|---|
| Holo2-4B | Apache 2.0 | 57.2% | 93.2% | 69.4% | 37.7% |
| Holo2-8B | Apache 2.0 | 58.9% | 93.2% | 70.1% | 39.9% |
| Holo2-30B-A3B | non-commercial | 66.1% | 94.9% | 76.1% | 37.4% |
| Holo1.5-7B | - | 57.9% | 93.3% | 66.2% | 6.4% |
| Qwen3-VL-8B-Thinking (base) | - | 38.5% | 91.5% | 56.0% | 28.8% |
Source: https://huggingface.co/Hcompany/Holo2-8B

Other self-reported ScreenSpot-Pro numbers (papers, not comparable across harnesses):
- Ferret-UI Lite 3B: 53.3% (Apple, Sep 2025). https://arxiv.org/html/2509.26539v1
- GUI-Actor 3B / 7B: 42.2 / 44.6 without verifier (2025, older).
- GUI-Eyes-3B: 44.8% (Jan 2026). GUI-G2-7B: 47.5%. GUI-ARP-7B: 60.8%. POINTS-GUI-G-8B: 59.9%.
- ZonUI-3B: ScreenSpot 84.9%, ScreenSpot-v2 86.4%, trained on a single RTX 4090.
- benchmarklist.com (entries dated around June 2026) shows 8B "zoom-in" systems around 77-79% (Indeed-UI-8B-zoom-in
  78.75%, MAI-UI-8B 78.75%, KV-Ground-GuiOwl1.5-8B-ZoomIn 77.5%, HuzzleWorld-3B zoom-in 77.5%), and UI-Venus-1.5-8B near
  the top. Its top row is 93.0% "with tools" / 79.3% "no tools". **Zoom-in / tools rows use a multi-pass crop strategy,
  so they are slower than single-pass.** https://benchmarklist.com/benchmarks/screenspot_pro/
- Takeaway: ScreenSpot-v2 (ordinary UIs like Paint's ribbon) is basically saturated at about 93% for 4-8B models.
  ScreenSpot-Pro (dense pro apps, 4K) is 57-79% depending on zoom. For Windows desktop chores, a local
  Holo2-4B/8B-class locator is accurate enough. Holo2-4B/8B are Apache 2.0.

### B2. Gemini (free tier): the biggest finding
- AI Studio docs (current): computer use is a tool (`{"type":"computer_use","environment":"desktop"|"browser"|mobile}`)
  on the Interactions API, with a **desktop environment** (`ENVIRONMENT_DESKTOP`, OS-level cursor commands). Actions
  use **normalized 0-999 x/y** and carry an `intent` field. Opt-in prompt-injection screenshot scanning and
  configurable safety policies are included. https://ai.google.dev/gemini-api/docs/computer-use
- Models supporting computer use: gemini-4-carbon, gemini-4-argon (deprecated; from 2026-12-15 it routes to Carbon),
  gemini-4-neon, **gemini-4-hydrogen**, gemini-3.8-flash, **gemini-3.5-flash-lite** ("low-latency, cost-effective model
  supporting computer use"), gemini-3-flash-preview.
- Free tier (pricing page, fetched 2026-12-15): **gemini-4-hydrogen free tier = "Free of charge"** (paid $1.50 in /
  $7.50 out per 1M). **gemini-3.8-flash free** (paid $0.75/$3.75 through 2026-12-31, then double).
  **gemini-3.5-flash-lite free** (paid $0.30/$2.50). **gemini-4-neon "not available on the Free tier"** ($3/$15).
  Free-tier rate limits (RPM/RPD) were not captured; check AI Studio. Note that free-tier data may be used by Google
  for training, so screenshots of his desktop would leave the machine. That is a privacy point to raise with Eray.
  https://ai.google.dev/gemini-api/docs/pricing
- Older context: Gemini 2.5 Computer Use (Oct 2025) was browser-only, paid-only, "not yet optimized for desktop OS".
  That is superseded.
- No measured per-step latency for Hydrogen / 3.5 Flash-Lite computer use was found. PreAct used Gemini 3 Flash as its
  CUA agent on OSWorld/AndroidWorld, so the Flash line is a working CUA backbone.

### B3. DeepSeek V4.1 Flash 1214
- Official computer-use guide: "DeepSeek-V4.1-Flash-1214 and later models support Computer Use. Older models,
  including ... -1017 and V4-Pro, were not specifically trained for computer use". Model id `deepseek-flash` on the
  DeepSeek platform. On third-party hosts, check that the host serves 1214 or later. It works out of the box in Codex
  and Cua Driver (trycua). https://api-docs.deepseek.com/guides/computer_use/
- Base model (Sep 10 2026): 552B MoE, native multimodal, 1M context. It replaced V4-Pro. Self-reported scores:
  Terminal-Bench 2.1 90.6%, DeepSWE v1.1 74.2%, AutomationBench 54.8% (third-party AutomationBench-AA 69%, 1st).
  https://api-docs.deepseek.com/news/news260910
- **No OSWorld / ScreenSpot number for 1214 was found anywhere.** No published latency for the computer-use variant,
  and no guidance on whether reasoning_effort affects GUI accuracy. Measure it ourselves (see C3).
- Its harness design (UIA-first, `cua_run_code`) suggests it was trained to act through code and accessibility, not
  pixels. That fits techniques A2 and A6.

### B4. Claude Sonnet 4.6 (Bedrock)
- OSWorld-Verified: 72.5% on the xlang board (BenchLM 72.1%; Steel 78.5% on Anthropic's revised harness). Human
  baseline is about 72%. Top of board in Aug 2026: 90.2% (an agent system), with Claude frontier models at 83-85%.
  Sonnet 4.6 is still a strong, reliable planner. Its cost is ~3 s per step plus token price.
  https://yutori.com/leaderboards/osworld-verified.md , https://llm-stats.com/benchmarks/osworld-verified
- Image limits for the 4.6 family: max long edge 1568 px, 1.15 MP. Bigger images are silently downscaled, so you must
  scale coordinates back. https://claude.com/resources/articles/best-practices-for-computer-and-browser-use-with-claude

---

## C. Recommendation inputs (speed x reliability on Windows)

C1. **Architecture beats model swap.** In priority order:
  1. Replay cache (PreAct-style). A known task with screen-predicate checks runs with 0 model calls, so a repeat
     "circle in Paint" finishes in about 1-2 s. Store only after a verified replay. A miss falls back to the agent.
  2. Batched or code actions over UIA. One planner call emits the whole sequence (dsh-win-computer-use `steps` or a
     `run_code` program); the runtime checks each step against UIA (UFO2). Expect 1-3 calls per 5-step task instead of
     5-15.
  3. Pixels only for canvas or unlabelled spots, via a local grounding model (Holo2-4B/8B, Apache 2.0) or the planner's
     own coordinates.
  4. One verification screenshot at the end (or a UIA/window-title/file-exists check) instead of a screenshot per step.
  5. Short history per call (OSWorld-Human: step latency grows with history).

C2. **Model roles (cost-sensitive):**
  - Planner / code writer: DeepSeek V4.1 Flash 1214 (computer-use-trained, very cheap) at low reasoning effort, or
    gemini-4-hydrogen on the free tier (native desktop computer_use, free, but screenshots go to Google). Sonnet 4.6
    stays as the escalation path when the cheap planner fails verification.
  - Fast locator: local Holo2-4B (about 93% ScreenSpot-v2) if the GPU is free. Note the conflict: Eray games on that
    GPU, and the no-heavy-load-while-gaming rule means it must yield. Fallback is gemini-3.5-flash-lite (free,
    "low-latency").
  - Verifier: a UIA or file check (free) first, and a cheap vision model only if that is ambiguous.

C3. **Unknowns to measure on our own bench (tools/work_eval.py), each free or cheap:**
  - DeepSeek 1214 reasoning_effort none vs low vs high: per-call latency and Paint/Notepad task success.
  - gemini-4-hydrogen vs gemini-3.5-flash-lite desktop computer_use: per-step latency and free-tier RPM limits.
  - Whether Sonnet 4.6 (computer_20251124 on Bedrock) returns multiple tool_use blocks per turn.
  - Holo2-4B local latency on his GPU at 4-bit.

Older-info markers: UFO2 (Apr 2025), OSWorld-Human (Jun 2025), GUI-Actor / ZonUI / Ferret-UI Lite (2025), Holo2
(Sep 2025), and Gemini 2.5 CU (Oct 2025) predate Dec 2026. The Holo2 model card is the latest open-grounding table I
could verify directly.
