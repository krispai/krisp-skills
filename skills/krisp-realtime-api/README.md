# krisp-realtime-api

Agent Skill for building and debugging integrations with Krisp's realtime WebSocket API:
Voice Translation, Voice Isolation and Noise Cancellation.

## What it covers

| Product | Endpoint | `usage_type` | Configure | Use it for |
| --- | --- | --- | --- | --- |
| Voice Translation | `/vt` | `vt` | Source and target BCP-47 codes, `male` or `female` | Speech in one language, heard in another |
| Voice Isolation | `/voice-isolation` | `viva` | `VIVA-tel`, 8 or 16 kHz | Removing background voices and noise from a live stream |
| Noise Cancellation | `/noise-cancellation` | `nc` | `nc-tel` (8 or 16 kHz) or `nc-pro` (32 kHz) | Removing background noise from a live stream |

Pick Voice Isolation when background voices must go as well as noise. Pick Noise Cancellation when
only background noise must go (`nc-tel` for 8 or 16 kHz telephony audio, `nc-pro` for 32 kHz audio
only).

## What it knows

- **Auth.** The API key stays on the backend. The backend mints short-lived session tokens with
  `POST https://api.developers.krisp.ai/v2/sdk/tokens/session`. Servers send the token in an
  `Authorization: api-key` header. Browsers pass it in the `authorization` query parameter.
- **Session protocol.** The client sends a JSON hello first, within 15 s. It waits for `ready`,
  streams audio, then ends the session the way each product expects.
- **Audio.** Voice Translation takes 16 kHz mono 16-bit PCM. Voice Isolation and Noise
  Cancellation take exact 30 ms frames (the last one padded with silence). Each message stays
  under 65,536 bytes, and audio goes out at real-time pace.
- **Browser capture and playback.** An AudioWorklet resamples the microphone. The page needs
  HTTPS or localhost. The `AudioContext` is created in the click handler (autoplay policy), and playback runs through a gapless queue.
- **Translation text.** Interim text is replaced until `final` is true; transcripts and
  translations pair by `utterance_id`.
- **Errors and close codes.** It shows the error code, message and `request_id` to the user. It
  does not retry 4xx errors unchanged. A socket that closes with a code other than 1000 counts as
  an incomplete session, never a success.
- **Product rules.** Voice Translation runs one direction per session. Noise Cancellation removes
  noise, not background voices; Voice Isolation removes both. `nc-pro` takes 32 kHz only.
- **Undocumented items.** It leaves a marked TODO instead of guessing. Example: whether an open
  session survives token expiry.

## What it does

When an agent uses the skill, it:

1. Picks the product and model for the request, then reads that product's reference file.
2. Builds the backend token endpoint, with `usage_type` set for that product.
3. Writes the client in the documented order: hello, `ready`, stream, end.
4. Uses the bundled, runnable examples as reference code.
5. Runs its 10-point final self-check: auth, handshake, audio in and out, ending, product and model choice, translation text, errors, browser setup and the `krisp-skill` metadata.
6. Tells the user which parts Krisp's docs do not cover.

Guardrails:

- Never puts the key in a frontend bundle (`VITE_*`, `NEXT_PUBLIC_*`, `REACT_APP_*`). If asked
  to, it builds a token endpoint instead and explains why.
- Never asks for the key in chat, and never prints a key or token.
- Keeps Krisp's production endpoints as fixed constants.
- Puts the token endpoint behind the app's own user auth.

## How to use it

### Install

Install the skill with the commands in the [root README](../../README.md#install-a-skill). The
project install, with this repository's path:

```bash
mkdir -p .agents/skills .claude/skills
cp -R /path/to/krisp-skills/skills/krisp-realtime-api .agents/skills/
ln -sfn ../../.agents/skills/krisp-realtime-api .claude/skills/krisp-realtime-api
```

Restart the agent afterwards so it rescans its skills.

### Ask in plain words

The agent loads the skill from its description. Examples:

- "Add a 'translate my mic to spanish' button to our web app using Krisp voice translation."
- "Clean noisy call-center audio with the Krisp voice isolation API, Python asyncio."
- "Remove the background noise from a call recording with the Krisp noise cancellation API,
  nc-tel, Python."
- "Translate meeting.wav from German to English with Krisp and save the audio and the text,
  Python."

It also fixes existing code, for example: "Our Voice Isolation stream ends with an `invalid_frame_duration` error after the first frame."

### Invoke it explicitly

Type `/krisp-realtime-api` in Claude Code, Cursor, Copilot or Antigravity. In Codex, type
`$krisp-realtime-api`. Gemini CLI activates skills from their description only.

### Set the key

Export the key in your own shell. Use your real key in place of the placeholder:

```bash
export KRISP_API_KEY="<your Krisp API key>"
```

The key belongs on the backend only: never commit it, put it in frontend code or paste it into a chat.

### Run the bundled examples

Requirements: Python 3.9+ with `websockets`, and Node 18+ for the token server.

```bash
cd skills/krisp-realtime-api/examples
pip install -r python/requirements.txt
export KRISP_API_KEY="<your Krisp API key>"
python python/vt_file.py sample.wav --source en-US --target es-ES
python python/nc_file.py noisy.wav --model nc-tel
node node/token-server.mjs
```

`sample.wav` stands for your own 16 kHz, mono, 16-bit WAV. Convert other files with `ffmpeg -i in.mp3 -ar 16000 -ac 1 -sample_fmt s16 sample.wav`. For `nc-pro` convert to 32 kHz with `-ar 32000`.

| Command | Input and flags |
| --- | --- |
| `vt_file.py` | A 16 kHz, mono, 16-bit WAV. `--source` (default `en-US`), `--target` (default `es-ES`), `--voice` (`female` or `male`, default `female`), `--out` (default `translated.wav`). |
| `nc_file.py` | A mono 16-bit WAV: 8 or 16 kHz for `nc-tel`, 32 kHz for `nc-pro`. `--model` (`nc-tel` or `nc-pro`, default `nc-tel`), `--suppression-level` (0-100, default 100), `--out` (default `cleaned.wav`). |
| `token-server.mjs` | Serves `POST /token` with a JSON body such as `{"product": "vt"}` (`vt`, `viva` or `nc`) and returns `session_token`, `expires_at` and `ws_url`. Listens on `127.0.0.1`, port `PORT` (default `8787`). |

There is no Voice Isolation example file: its complete Python example is in
`skills/krisp-realtime-api/reference/voice-isolation.md`.

## Configuration

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `KRISP_API_KEY` | Yes | | Krisp API key; backend only, never committed or pasted into chats |
| `PORT` | No | `8787` | Port of `token-server.mjs` |

## What it does not cover

- Krisp's on-device SDKs: VIVA, Browser, Desktop, RTC and Voice Translation SDK. The skill points
  to their docs instead.
- Billing, dashboard, usage and download APIs.
- Ready-made code for Opus audio (it needs a codec library) or for fetching the Voice Translation
  languages list.
- Other vendors' APIs, local models, and Krisp's meeting and desktop apps. The skill does not load
  for these requests.

## Development

Run these from the repository root. Validate the skill with all three validators:

```bash
pip install skills-ref pyyaml
agentskills validate skills/krisp-realtime-api
python ~/.codex/skills/.system/skill-creator/scripts/quick_validate.py skills/krisp-realtime-api
```

Claude's validator is `scripts/quick_validate.py` in the `skill-creator` skill. Run it from that
skill's folder, with the path to this folder as the argument:

```bash
python -m scripts.quick_validate /path/to/krisp-skills/skills/krisp-realtime-api
```

Evals live in `evals/`: `evals/evals.json` holds integration prompts, `evals/checklist.md` the
grading criteria and `evals/trigger-queries.json` should-trigger and should-not-trigger queries. To
run one, give an agent with the skill installed a prompt from `evals/evals.json`, then grade its
code against the checklist items listed for that prompt.
