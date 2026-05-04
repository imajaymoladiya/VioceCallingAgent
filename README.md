# Tender247 Voice Agent

A multilingual outbound calling agent for Tender247 customer support, built on
LiveKit Agents. Places real phone calls through a Vobiz SIP trunk and runs a
real-time AI conversation in Hindi, Gujarati, or English.

---

## Pipeline overview

```
+-------------+   audio   +-------------+   text   +-------------+   text   +-------------+   audio   +-------------+
|  Caller     | <-------> |  LiveKit    | <------> |  Sarvam STT | -------> |  Gemini LLM | -------> |  Sarvam TTS | <----- |  Caller     |
|  (mobile)   |    SIP    |  Cloud Room |   RTC    |  Saarika    |          |  2.5 Flash  |          |  Bulbul v2  |   RTC  |  (mobile)   |
+-------------+           +-------------+          +-------------+          +-------------+          +-------------+        +-------------+
                                                                  ^
                                                                  | turn detection
                                                          +-------------+
                                                          | Silero VAD  |
                                                          +-------------+
```

| Stage | Service | Why |
|---|---|---|
| Telephony | Vobiz SIP trunk | Indian outbound termination (~₹0.45/min) |
| Media routing | LiveKit Cloud | WebRTC room, SIP gateway, agent dispatch |
| VAD | Silero | Local turn detection — no API cost |
| STT | Sarvam Saarika v2.5 | Auto-detects across English + 10 Indian languages incl. Gujarati |
| LLM | Google Gemini 2.5 Flash | Multilingual, low-latency, cheap |
| TTS | Sarvam Bulbul v2 | Multilingual neural voice (`anushka` speaker), runtime language switching via tool call |

---

## Features

- Outbound dial-out to any Indian phone number via Vobiz SIP
- Auto-detects the caller's language (Hindi / Gujarati / English) from speech
- Switches its spoken voice to match the caller's language using a function tool
- Conversational system prompt tailored for Tender247 support (subscriptions,
  alerts, login issues, tender search, bid submission)
- Structured logging — console + rotating file logs with a separate
  errors-only file for fast triage
- Telemetry export disabled to keep logs clean
- Per-call cost ~₹4.40/min retail

---

## Project layout

```
VoiceAgent/
├── agent.py                 LiveKit worker — STT → LLM → TTS pipeline + tools
├── make_call.py             Triggers an outbound SIP call and dispatches the agent
├── setup_sip_trunk.py       One-time helper to create / list / delete LiveKit SIP trunks
├── prompts.py               System prompt + greeting instruction (multilingual)
├── logging_config.py        Centralised logging — console, info file, errors file
├── requirements.txt         Python dependencies
├── .env                     Secrets and configuration (gitignored)
├── .gitignore
├── logs/                    Runtime log files (gitignored)
└── myenv/                   Python virtualenv (gitignored)
```

---

## Prerequisites

- **Python 3.11+** (tested on 3.13)
- **Windows / macOS / Linux** (tested on Windows 10)
- Active accounts on:
  - [LiveKit Cloud](https://cloud.livekit.io/) — free tier works
  - [Vobiz](https://vobiz.ai/) SIP trunk with credit
  - [Deepgram](https://deepgram.com/) — kept as optional backup STT, not required
  - [Google AI Studio](https://aistudio.google.com/) — Gemini API key
  - [Sarvam AI](https://www.sarvam.ai/) — Saarika STT and Bulbul TTS

---

## Setup

### 1. Clone and create a virtual environment

```bash
cd D:\Ajay\Personal\VoiceAgent
python -m venv myenv
myenv\Scripts\activate          # Windows PowerShell / cmd
# source myenv/bin/activate     # macOS / Linux
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure `.env`

Copy the keys from your service dashboards into `.env`:

```env
# LiveKit Cloud
LIVEKIT_URL=wss://your-project.livekit.cloud
LIVEKIT_API_KEY=APIxxxxxxxxxxxx
LIVEKIT_API_SECRET=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx

# Speech / LLM / TTS
DEEPGRAM_API_KEY=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx     # optional fallback
GOOGLE_API_KEY=AIxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
SARVAM_API_KEY=sk_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxx

# Vobiz SIP trunk (filled by setup_sip_trunk.py)
VOBIZ_SIP_DOMAIN=86dcfcc6.sip.vobiz.ai
VOBIZ_USERNAME=ajay
VOBIZ_PASSWORD=Ajay@2242
VOBIZ_OUTBOUND_NUMBER=+911171366938
VOBIZ_TRUNK_UUID=86dcfcc6-2639-49a8-8b53-7ab10ff82527
VOBIZ_SIP_TRUNK_ID=ST_xxxxxxxxxxxx                            # set after step 4

AGENT_NAME=tender247-agent
```

**Important:** never commit `.env` — it contains secrets. The `.gitignore`
already excludes it.

### 4. Create the LiveKit SIP outbound trunk (one-time)

LiveKit needs a trunk that points at your Vobiz domain. Run:

```bash
python setup_sip_trunk.py list             # show current trunks
python setup_sip_trunk.py create           # creates a new trunk from .env values
# -> prints "Created trunk: ST_xxxxxxxxx"
```

Copy the printed `ST_xxxxxxxxx` into `.env` as `VOBIZ_SIP_TRUNK_ID`.

To delete an old trunk later:

```bash
python setup_sip_trunk.py delete ST_oldtrunk
```

---

## Running the agent

The system has two processes:

1. **Worker** ([agent.py](agent.py)) — long-running, listens for jobs from
   LiveKit Cloud.
2. **Caller** ([make_call.py](make_call.py)) — short-lived script that dials
   one phone number.

### Start the worker (terminal 1)

```bash
python agent.py dev          # development mode (hot reload on file changes)
# python agent.py start      # production mode
```

You should see:

```
INFO  starting worker
INFO  registered worker {"agent_name": "tender247-agent", ...}
```

Keep this terminal open.

### Place an outbound call (terminal 2)

```bash
python make_call.py +919876543210
```

Flow:

1. `make_call.py` creates an explicit agent dispatch in a fresh room.
2. `make_call.py` asks LiveKit's SIP service to dial the number through Vobiz.
3. When the callee answers, the agent worker (already waiting in the room)
   joins, runs the greeting, and starts the conversation.

Optional flags:

```bash
python make_call.py +919876543210 --room my-test-call
```

---

## How language switching works

1. The agent starts every call with `target_language_code="en-IN"` and a
   bilingual greeting: *"Hello, namaste! I'm Priya from Tender247 support…"*
2. Sarvam Saarika STT auto-detects the caller's language (`language="unknown"`)
   and tags every transcript with the detected language code.
3. Gemini receives the transcript + a system prompt that instructs it to:
   - Call the function tool `set_voice_language(language)` with `'hindi'`,
     `'gujarati'`, or `'english'` *before* generating the spoken reply.
   - Reply in the same language using the appropriate script
     (Devanagari for Hindi, Gujarati script for Gujarati, Latin for English).
4. The tool calls `tts.update_options(target_language_code=...)`, which
   re-routes Sarvam Bulbul v2 to pronounce the next reply in that language.

You can see this in the logs:

```
USER [hi-IN]: मुझे tender की जानकारी चाहिए
voice language switched -> hindi (hi-IN)
ASSISTANT: नमस्ते! Tender247 सरकारी और निजी टेंडर्स की जानकारी देता है ...
```

---

## Logging

All output goes to three sinks at once via [logging_config.py](logging_config.py):

| Sink | Level | Purpose |
|---|---|---|
| stdout (console) | INFO+ | Live monitoring while the worker runs |
| `logs/<name>.log` | INFO+ | Full transcript + plugin events. Rotates at 5 MB, keeps 5 backups. |
| `logs/<name>-errors.log` | WARNING+ | Errors only — fast triage when something fails. |

Names: `tender247-agent` for the worker, `make-call` for the dial script.

Quieted noisy loggers:

- OpenTelemetry exporters (LiveKit Cloud telemetry quota 429s)
- Adaptive interruption detector (falls back to VAD)
- `asyncio`, `urllib3`, `httpx`, `httpcore`, `charset_normalizer`

OpenTelemetry SDK is hard-disabled in `agent.py` via `OTEL_SDK_DISABLED=true`.

To wipe logs between test runs:

```bash
rm logs/*.log
```

---

## Cost breakdown (per minute, May 2026 rates, ₹84/USD)

| Service | Unit | Per-min ₹ | Notes |
|---|---|---|---|
| Vobiz SIP termination | Indian mobile | **0.45** | From actual invoice |
| LiveKit Cloud | SIP $0.005/min + 2× connection-min | 0.50 | Self-hosted worker → no agent compute fee |
| Sarvam Saarika STT | per minute | 0.45 | Multilingual streaming |
| Gemini 2.5 Flash | $0.30/M in, $2.50/M out | 0.30 | ~5 turns/min, 1.5K in / 100 out per turn |
| Sarvam Bulbul v2 TTS | ₹3 per 1k chars | 2.70 | ~150 wpm × 6 chars/word |
| **Total** | | **≈ ₹4.40 / min** | ~₹3.20/min on committed plans |

A 1-hour call ≈ ₹260. Sarvam TTS dominates (~60%) — keep agent replies short
to lower the cost.

---

## Customization

### Change the system prompt or greeting

Edit [prompts.py](prompts.py):

- `TENDER247_SUPPORT_PROMPT` — full system prompt that defines Priya's role,
  language rules, security boundaries.
- `GREETING_INSTRUCTION` — what the agent says on the very first turn.

### Add a new language

1. Add it to `LANGUAGE_TO_CODE` in [agent.py:46](agent.py:46), e.g.
   `"marathi": "mr-IN"`.
2. Add it to the `Literal[...]` type on `set_voice_language` in
   [agent.py:62](agent.py:62).
3. Mention it in the prompt's `LANGUAGES YOU SPEAK FLUENTLY` section.

### Swap to a different voice

Change `speaker` and `model` in the TTS init:

```python
tts=sarvam.TTS(
    target_language_code="en-IN",
    speaker="manisha",        # or vidya, arya, abhilash, karun, hitesh
    model="bulbul:v2",
)
```

### Swap to a different TTS provider (e.g. ElevenLabs, Cartesia, Smallest.ai)

```python
from livekit.plugins import elevenlabs

tts=elevenlabs.TTS(
    voice_id="<cloned_voice_id>",
    model="eleven_multilingual_v2",
)
```

Note: providers like ElevenLabs auto-detect language from text, so the
`set_voice_language` tool becomes redundant — you can simplify the prompt
back to *"reply in user's language"* without any tool call.

### Add function tools (e.g. lookup customer by email)

Inside `Tender247SupportAgent`:

```python
from livekit.agents import function_tool, RunContext

@function_tool
async def lookup_customer(self, context: RunContext, email: str) -> str:
    """Look up a Tender247 customer's subscription details by email."""
    # call your CRM / DB here
    return "Active subscription, plan: Gold, expires 2026-12-31"
```

The LLM will call it whenever it makes sense.

---

## Troubleshooting

### Worker starts but says `no warmed process available`

Harmless — LiveKit warms a worker process lazily on the first job. The next
call after worker startup is slightly slower; subsequent calls reuse the
warmed process.

### Sarvam TTS 403 `Invalid response status`

Almost always a model/speaker mismatch. Bulbul **v1 is deprecated** — use
`model="bulbul:v2"` and a v2 speaker (`anushka`, `manisha`, `vidya`, `arya`,
`abhilash`, `karun`, `hitesh`). `meera` is a v1-only speaker.

### `Cannot write to closing transport` from Sarvam plugin

Stale WebSocket from the connection pool — Sarvam server idle-closed it. The
plugin auto-retries within ~100 ms. Cosmetic.

### `interruption inference timed out after 0.7s`

Adaptive interruption detector cloud service timed out. The agent falls back
to local Silero VAD. Already silenced in `logging_config.py`.

### `Both GOOGLE_API_KEY and GEMINI_API_KEY are set`

Set only one. The current `.env` only has `GOOGLE_API_KEY`.

### Call connects but agent never speaks

Three things to check, in order:

1. Is the worker actually running? Look for `registered worker` in the
   console where `agent.py` runs.
2. Did the dispatch succeed? `make_call.py` should print
   `dispatching agent 'tender247-agent' to room ...` before the SIP request.
3. Does `agent_name` match in both files? `.env` `AGENT_NAME` is read by
   both `agent.py` (registers with that name) and `make_call.py` (dispatches
   to that name).

### Phone rings but nobody answers / immediate hangup

Vobiz trunk auth or domain misconfigured. Run:

```bash
python setup_sip_trunk.py list
```

and verify the `address` field matches `VOBIZ_SIP_DOMAIN` in `.env`.

### Logs only show stdout, no `logs/*.log` files

`logging_config.setup_logging()` must run **before** any `logging.getLogger()`
call elsewhere in the file. The current code does this correctly. If you add
new modules, import `setup_logging` first.

---

## Useful commands

```bash
# Start agent in dev mode
python agent.py dev

# Place a call
python make_call.py +919876543210

# Manage SIP trunks
python setup_sip_trunk.py list
python setup_sip_trunk.py create
python setup_sip_trunk.py delete ST_xxxxxxxx

# Wipe logs between tests
rm logs/*.log

# Tail the live conversation transcript
tail -f logs/tender247-agent.log

# Tail only errors
tail -f logs/tender247-agent-errors.log
```

---

## Roadmap / future improvements

- **Inbound calls** — currently outbound-only. Add a SIP inbound dispatch rule
  that routes incoming Vobiz calls to the same agent.
- **Voice cloning** — clone Priya's voice on Smallest.ai or ElevenLabs so the
  agent has a consistent recognisable voice across all three languages.
- **Customer-aware tools** — wire `lookup_customer`, `create_callback_ticket`,
  `send_pricing_email` function tools into the agent so it can act, not just
  describe.
- **Recording + transcript storage** — LiveKit Egress to S3 for compliance
  and QA review.
- **Call analytics** — capture call duration, language breakdown, fallback-to-
  human rate per call in a metrics database.
- **Concurrent call dispatching** — current setup handles one call per worker
  process. For volume, run multiple workers behind the same `agent_name` and
  LiveKit will load-balance.

---

## License / credits

Internal Tender247 project. Built on:

- [LiveKit Agents](https://github.com/livekit/agents)
- [Sarvam AI](https://www.sarvam.ai/) — Saarika STT, Bulbul TTS
- [Google Gemini](https://ai.google.dev/) — LLM
- [Silero VAD](https://github.com/snakers4/silero-vad)
- [Vobiz](https://vobiz.ai/) — SIP termination
