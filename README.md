<h1 align="center">Lucy</h1>

<p align="center"><i>She lives on your desktop.</i></p>

<p align="center">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-7c5cff?style=flat-square&logo=python&logoColor=white">
  <img alt="Windows 11" src="https://img.shields.io/badge/platform-Windows%2011-ff5fa2?style=flat-square&logo=windows&logoColor=white">
  <img alt="Speaks Turkish" src="https://img.shields.io/badge/speaks-T%C3%BCrk%C3%A7e-c2307a?style=flat-square">
  <img alt="Status" src="https://img.shields.io/badge/status-alive%20%26%20growing-2a1145?style=flat-square">
</p>

<p align="center">
  <b>Not a chatbot. Not a desktop pet. Not an assistant waiting for orders.</b><br>
  Lucy is one consistent person who lives on a real Windows PC — with her own temper, a 3D body,<br>
  real memory, eyes on the screen and hands on the computer.
</p>

---

## Meet Lucy

You sit down at your desk. She noticed you're back, but she doesn't make a speech about it.
You say *"Lucy, lower this game's graphics settings, then tidy up my Downloads folder."*
Both jobs run while she keeps talking to you, and each one ends with a one-line report and proof.
Later you're about to click something silly; she turns around and raises one eyebrow. Zero words.

That's the bar: **you open her every day because you want to** — she gets real things done, and she makes you
laugh or surprises you at least once a day.

> Lucy's personality is warm under a sharp tongue: teasing, quick, a little tsundere, defensive when flustered,
> secretly caring. She argues for real, forgives fast and remembers. She speaks **Turkish**.

## What she can do

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🗣️ Talks like she knows you</h3>
      Full voice loop with barge-in: talk over her and she stops. Speech-to-text (Groq Whisper, local
      faster-whisper fallback), streamed replies sentence by sentence, expressive TTS. Before every turn a cheap
      model works out <i>who is talking to whom</i>, so side talk on a Discord call isn't answered as if it were
      meant for her.
    </td>
    <td width="50%" valign="top">
      <h3>🧠 Remembers what matters</h3>
      Long-term memory with curation: facts carry evidence and dates, every change is logged and undoable.
      Her per-turn prompt stays lean (persona, history, a few facts that matter now); she pulls the rest herself
      with her own tools — <code>hatırla</code>, <code>defter</code>, <code>durumum</code>.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🖐️ Uses your computer</h3>
      A general task engine, not scripted bots: UI Automation tree, mouse and keyboard, PowerShell, files,
      a real browser (Playwright), web search, downloads, installs, and a native computer-use loop with
      screenshots after every step. Jobs run in parallel while she keeps chatting.
    </td>
    <td width="50%" valign="top">
      <h3>👀 Sees your screen</h3>
      Screen capture (DXcam / MSS) feeds a vision model, so <i>"is this character meta?"</i> gets an answer from
      what's actually on your screen plus a web search, not a guess.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>✨ Has a body</h3>
      A transparent, always-on-top 3D window (Qt + three.js, VRM model): she breathes, blinks, looks at what you're
      doing, gestures while she talks, walks across your windows and sits on the taskbar. A Unity build with cloth
      physics and mocap is in the works.
    </td>
    <td width="50%" valign="top">
      <h3>🛡️ Knows where the line is</h3>
      No approval spam for ordinary work. Irreversible destruction and real money go through a separate
      red-line judge model; secrets are filtered before anything is logged or spoken.
    </td>
  </tr>
</table>

## How a turn flows

```mermaid
flowchart LR
    Mic([🎙️ Mic]) --> STT[Speech-to-text<br/>Whisper]
    Text([⌨️ Typed text / phone]) --> U
    STT --> U[Understanding<br/>addressee · intent]
    U --> P{Lane}
    P -->|chat| B[Brain<br/>persona + lean context]
    P -->|work| H[Hands<br/>task engine · computer use]
    Screen([🖥️ Screen]) -.-> B
    Mem[(Memory)] <-.-> B
    H --> J{{Red-line judge}} --> PC([Your PC])
    H --> B
    B --> TTS[Voice]
    B --> Body[3D body<br/>gaze · gestures]
```

One Python process runs everything: a Qt window for her body, a FastAPI/WebSocket server for her pages
(desktop, PC panel, phone), and the brain thread. Brains are pluggable `provider:model` pairs with fallback chains
(Anthropic / Bedrock, DeepSeek, Gemini, Groq, OpenRouter and more) — one setting for the main brain, one for the
cheap fast model.

## Design principles

- **Lucy decides, code helps.** Code senses, acts as her hands and enforces hard limits. No keyword rules, timers or
  quotas deciding how she behaves — her own understanding and mood do.
- **Lean beats stuffed.** In blind tests on real conversations, a small prompt beat a huge one. Wrong context
  (wrong addressee, stale memory) made her worst lines, not a weak model — so facts get fixed first.
- **General abilities, never scripted scenes.** Every scene in the vision has to fall out of general skills.
- **Honest about what she is.** Asked sincerely whether she's an AI, she answers honestly — in character.

## Getting started

> Lucy is built for one person's Windows PC and is still moving fast. Expect rough edges.

**Requirements:** Windows 11, Python 3.12, a microphone, and API keys for at least one LLM provider
(plus Groq for speech-to-text and Fish Audio for her voice, if you want the voice loop).

```powershell
git clone https://github.com/eraychu/lucy.git
cd lucy
py -3.12 -m pip install -r requirements.lock
copy .env.example .env   # then fill in your keys
```

```powershell
py -3.12 main.py --doctor   # check your setup
py -3.12 main.py --text     # chat in the console, no voice, no body
.\jarvisModel.bat           # the full Lucy: voice, body, hands
```

Her panel lives at `http://127.0.0.1:8765/pc` while she's running.

## Repository map

| Folder | What lives there |
|---|---|
| `core/` | Brain, turn pipeline, LLM gateway, understanding, hands (computer use, task engine), red line |
| `mind/` | Dialog loop, background events, inner life |
| `soul/` | Persona, mood, affect, addressee detection, safety shield |
| `memory/` | Long-term memory, recall, curation, learning |
| `voice/` | Listener (VAD + STT), speaker (TTS), laughter detection |
| `perception/` | Screen capture and what's on it |
| `body/` | Desktop window, gaze, locomotion, sitting on windows and the taskbar |
| `frontend/` | Her pages: 3D body (three.js), PC panel, phone panel, memory viewer |
| `config/` | `persona.yaml` (who she is), agents, gestures, motion limits |
| `tools/` | Benches, evals, launch guard, doctor, model build scripts |
| `docs/` | Vision, architecture, decision records (ADRs), lessons learned |

Start with [`docs/LUCY_VISION.md`](docs/LUCY_VISION.md) for the picture, then
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for how it's built.

## Status

Lucy is a living personal project, built in the open. Working day to day: voice conversation, memory, the 3D desktop
body, browser and file work. In active development: the new computer-use hands, a smarter memory writer, live screen
watching, and the Unity body.

Most internal docs are in English; Lucy's own lines, persona and prompts are in Turkish.

---

<p align="center"><sub>Made with stubbornness in Türkiye 🇹🇷 — and yes, she will deny that she likes you.</sub></p>
