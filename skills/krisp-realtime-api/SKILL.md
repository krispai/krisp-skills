---
name: krisp-realtime-api
description: Builds and debugs integrations with Krisp's realtime WebSocket API at streaming.krisp.ai - Voice Translation (translating a microphone, call or file into another language), Voice Isolation (removing background voices and noise from a live stream) and Noise Cancellation (removing background noise with the nc-tel and nc-pro models) - including backend session-token auth, the hello and ready handshake, PCM streaming, audio playback and correct stream endings. Use it whenever someone wants to add, write, fix or review code that sends audio to Krisp or reads Krisp translated speech, transcripts or cleaned audio, or mentions Krisp session tokens, the Krisp noise cancellation API, nc-tel, nc-pro or VIVA-tel, even if they never say WebSocket. Not for audio work that does not involve Krisp, Krisp's on-device SDKs (VIVA, Browser, Desktop, RTC, Voice Translation SDK), the Krisp meeting app, or billing and dashboard questions.
---

# Krisp realtime API

Krisp serves its speech models as realtime WebSocket endpoints at `wss://streaming.krisp.ai`.
Every integration has the same three parts:

1. A **backend** that holds the API key and mints short-lived session tokens.
2. A **client** that opens the WebSocket with a session token, sends a JSON hello and waits for
   `ready`.
3. A **streaming loop** that sends audio (binary), reads results, and ends the session the way
   the endpoint expects.

The facts below come from Krisp's documentation; each reference file cites its pages. File paths
in this skill (`reference/...`, `examples/...`) are relative to the skill's own folder.
When a request depends on something the docs do not cover (listed near the end), say so and
leave a clearly marked TODO instead of guessing a field, endpoint or default.

## Choose the product and model

| The user wants | Endpoint | Configure | Reference |
| --- | --- | --- | --- |
| Speech in one language heard in another | `/vt` | Source and target BCP-47 codes, `male` or `female` voice | `reference/voice-translation.md` |
| Background voices and noise removed from a live stream | `/voice-isolation` | `VIVA-tel`, 8 or 16 kHz | `reference/voice-isolation.md` |
| Background noise removed from a live stream (voices stay) | `/noise-cancellation` | `nc-tel` (8 or 16 kHz) or `nc-pro` (32 kHz only) | `reference/noise-cancellation.md` |

- Voice Translation is one direction per session; a two-way call needs two sessions.
- Noise Cancellation removes background noise, not background voices; for voices use Voice
  Isolation. Telephony audio at 8 or 16 kHz uses `nc-tel`; wideband 32 kHz audio uses `nc-pro`.
- Out of scope: Krisp's on-device SDKs (VIVA, Browser, Desktop, RTC, Voice Translation SDK), which
  run models locally or ship their own client libraries. Point the user to those docs instead.

Before writing code, read the reference for the chosen product. Read `reference/auth.md` when
building the token endpoint, `reference/audio.md` when capturing or playing audio, and
`reference/errors.md` for error handling.

## Auth: the API key never leaves the backend

```text
backend (holds KRISP_API_KEY)                  client (browser, app, worker)
POST /v2/sdk/tokens/session  -- session token ->  wss://streaming.krisp.ai/<endpoint>
Authorization: api-key <API key>                Authorization: api-key <session token>
                                                browsers: ?authorization=api-key%20<session token>
```

```bash
curl -X POST "https://api.developers.krisp.ai/v2/sdk/tokens/session" \
  -H "Authorization: api-key $KRISP_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"usage_type": "vt", "expiration_ttl": 10}'
```

The token is `data.session_key` (expiry in `data.expires_at`). `usage_type` per endpoint: `vt` for
`/vt`, `viva` for `/voice-isolation`, `nc` for `/noise-cancellation`. `expiration_ttl` is in
minutes: 5-300, default 180, up to 1440 for `vt`.

- The API key is only for backend REST calls. It never goes on the WebSocket, in a URL, in browser
  or mobile code, or in a frontend env var (`VITE_*`, `NEXT_PUBLIC_*`, `REACT_APP_*`): those ship
  to every visitor. If the user asks for that, build the token endpoint and explain why.
- Browser and mobile clients fetch a session token from a small endpoint on your backend; protect
  that endpoint with the app's own user auth.
- Browsers cannot set WebSocket headers, so they pass the token in the `authorization` query
  parameter. Servers send the `Authorization` header.
- Never ask the user to paste a key into the chat and never print or log keys or tokens. To run
  something live, ask them to export `KRISP_API_KEY` in their own shell.
- General security advice, not from the Krisp docs: keep library debug logging off around the
  handshake (Python `websockets` logs the `Authorization` header, token included, at DEBUG level),
  and keep `expiration_ttl` short, because session tokens in browser URLs can reach proxy logs.
- Python's `urllib` sends a default User-Agent (`Python-urllib/3.x`) that the API rejects with HTTP 403; set your own `User-Agent` header. `requests`, `httpx`, Node `fetch` and `curl` work as is (our observation, not in the docs).

## Session protocol (every endpoint)

1. Connect to `wss://streaming.krisp.ai/<endpoint>` with the session token.
2. Send the client hello as the first message: one JSON text frame, within 15 s. `metadata` is
   optional in the API (at most 4 KB, echoed in `ready`); this skill adds
   `{"client": "krisp-skill"}` so Krisp can attribute traffic from code written with it, merged with
   any metadata the user needs.
3. Wait for `{"type": "ready", "request_id": "..."}` before sending any audio. Log
   `request_id`; Krisp support asks for it.
4. If `{"type": "error", "error": {"code", "status_code", "message", "details"}}` arrives instead
   (or later, for example `chunk_too_large` or `invalid_frame_duration`), the server closes the
   socket: code 1008 for auth and most hello errors, 1003 when the first message is binary. Show
   the code, message, `details.hint` and `request_id`; follow `details.retryable`.
5. Stream audio as binary frames, each at most 65,536 bytes, at real-time pace. Voice Isolation and
   Noise Cancellation take binary frames only: no text frames after the hello.
6. End the session the way the endpoint expects (cards below).

## Endpoint cards

### Voice Translation (`/vt`)

```json
{
  "config": {
    "audio": {"format": "pcm_s16le", "sample_rate": 16000, "channels": 1},
    "source_language": "en-US",
    "target_language": "es-ES",
    "voice": "female",
    "transcript": {"interim": true, "final": true, "translate": true}
  },
  "metadata": {"client": "krisp-skill"}
}
```

- Audio in: 16 kHz mono PCM; the docs recommend 20 ms (640 bytes at 16 kHz); their example sends
  100 ms (3,200 bytes).
- Audio out: binary translated speech, 16 kHz mono in `config.audio.format`; play it through a
  queue. With a live microphone, use headphones.
- Text out: `{"transcript": {...}}` and `{"translate": {...}}` frames with no `type` field. Pair
  them by `utterance_id` and replace interim text until `final` is `true`.
- Errors: the gateway `{"type": "error"}` frame before `ready`. The VT API reference page also
  describes `{"error": {"code": 402, "reason": "...", "description": "..."}}` (no `type`) during a
  session; handle both shapes.
- End: after the last audio send about 1-2 s of silence (zero samples; our observation in a live
  test, not in the docs: final transcripts and translations are emitted when the speaker stops, so
  a file that ends on the last word gets interim results only), keep reading a few seconds (the
  docs wait 5 s), then close. A close that arrives during the drain with a code other than 1000 is still an
  error: report it instead of "finished".

### Voice Isolation (`/voice-isolation`)

```json
{
  "model": "VIVA-tel",
  "sample_rate": 16000,
  "suppression_level": 100,
  "metadata": {"client": "krisp-skill"}
}
```

- Token `usage_type` is `viva`. After `ready`, send binary audio only, never text frames: 16-bit
  mono PCM in exact 30 ms frames (480 bytes at 8 kHz, 960 at 16 kHz). Any other size ends the
  session with `invalid_frame_duration` (400, close 1008, not retryable); pad a short last frame
  with silence.
- One cleaned frame comes back for each frame sent, at the same sample rate. End: close the socket
  after the last frames return.

### Noise Cancellation (`/noise-cancellation`)

```json
{
  "model": "nc-tel",
  "sample_rate": 16000,
  "suppression_level": 100,
  "metadata": {"client": "krisp-skill"}
}
```

- Token `usage_type` is `nc`. Removes background noise, not background voices (use Voice
  Isolation for voices). `model` defaults to `nc-tel`; `suppression_level` is 0-100 (0 =
  passthrough, default 100).
- Models: `nc-tel` (Noise Cancellation Telephony) takes 8,000 or 16,000 Hz (default 16,000);
  `nc-pro` (Noise Cancellation HD) takes 32,000 Hz only (default 32,000). A `sample_rate` the model
  does not support, such as 16000 with `nc-pro`, fails with `invalid_client_hello` (400).
- After `ready`, send binary audio only: 16-bit mono PCM at the hello's `sample_rate` in exact
  30 ms frames: 480 bytes at 8 kHz or 960 bytes at 16 kHz for `nc-tel`, 1,920 bytes at 32 kHz for
  `nc-pro`. Any other size ends the session with `invalid_frame_duration` (400, close 1008, not
  retryable); pad a short last frame with silence.
- One cleaned frame comes back for each frame sent, same format and rate. End: close the socket
  after the last frames return (the docs' example waits 1 s).
- Same endpoint shape as Voice Isolation, with a different `usage_type` (`nc`, not `viva`), models
  (`nc-tel`/`nc-pro`, not `VIVA-tel`) and a 32 kHz option.

## Audio essentials

- Files: send samples, not the WAV header. Check the WAV's rate against the endpoint (16 kHz for
  `/vt`; 8 or 16 kHz for `VIVA-tel` and `nc-tel`; 32 kHz for `nc-pro`), mono, 16-bit, or convert
  with `ffmpeg -i in.mp3 -ar 16000 -ac 1 -sample_fmt s16 out.wav` (`-ar 32000` for `nc-pro`).
  Pace sends against a clock.
- Browser microphone: an `AudioWorklet` at the device's sample rate that resamples to 16 kHz,
  converts to 16-bit little-endian and posts fixed-size chunks: `/vt` 320 samples = 20 ms at 16 kHz
  (recommended; the docs' example uses 1,600 samples = 100 ms); `/voice-isolation` and `nc-tel` 480
  samples = 30 ms at 16 kHz (240 at 8 kHz); `nc-pro` 960 samples = 30 ms at 32 kHz (resample to
  32 kHz). Forcing `new AudioContext({sampleRate: 16000})` breaks microphone capture in Firefox,
  and `getUserMedia` needs HTTPS or localhost (practical notes, not from the Krisp docs).
- Browser playback: create the `AudioContext` inside the click handler (autoplay policy), carry
  odd bytes between chunks, and start each buffer at the playhead while audio is queued.
  Recommendation: start 0.1 s ahead of `currentTime` only when the queue has run dry.

`reference/audio.md` has complete code for all three.

## Errors and limits

| Situation | Response |
| --- | --- |
| `unauthorized` (403) on connect | Token invalid or expired: mint a new one |
| `invalid_client_hello` (400) | Fix the hello; `details.errors` names each field |
| `client_hello_timeout` (408) | Send the hello as soon as the socket opens |
| `chunk_too_large` (413, close 1009) | Keep every message under 65,536 bytes |
| `invalid_frame_duration` (400, close 1008) | Voice Isolation / Noise Cancellation frames must be exactly 30 ms: fix the frame size and reconnect |
| `internal_server_error`, `upstream_*` (500, 502 or 503 per the overview) | Follow `details.retryable`; when true, wait `details.retry_after_ms` before reconnecting |
| `upstream_connection_lost` (502, close 1011, retryable) | Sent after `ready`: wait `details.retry_after_ms`, then open a new session |
| `service_shutting_down` (503, close 1012) | Reconnect with a new session |
| `concurrency_limit_exceeded` (403, close 1008) | Too many simultaneous sessions for the plan |
| Mint `BALANCE_EXHAUSTED`, `SPEND_CAP_REACHED`, `PAYMENT_PAST_DUE`, `USAGE_LIMIT_EXCEEDED` (403) | Billing or usage state: tell the user, do not retry |
| Socket closes with a code other than 1000 | Report an error, also while draining; never success |

When you retry or reconnect, still show the user the error code and message that caused it.

`reference/errors.md` has the full tables, close codes, Voice Translation errors and the
700 requests-per-minute limit on the Voice Translation REST endpoints.

## Runnable examples

Paths are relative to this skill's folder.

| File | Shows |
| --- | --- |
| `examples/node/token-server.mjs` | Backend token endpoint (`POST /token {"product": "vt"}`; `vt`, `viva` or `nc`) |
| `examples/python/vt_file.py` | WAV translation with transcripts, both error shapes, drain and close |
| `examples/python/nc_file.py` | WAV to cleaned WAV through Noise Cancellation: exact 30 ms frames, last frame padded, `--model nc-tel` or `nc-pro` |
| `examples/python/krisp_common.py` | Shared token mint, connect, hello and `ready`, error formatting |

A complete Voice Isolation Python example is in `reference/voice-isolation.md`.

```bash
pip install -r examples/python/requirements.txt
python examples/python/vt_file.py sample.wav --source en-US --target es-ES
python examples/python/nc_file.py noisy.wav --model nc-tel
node examples/node/token-server.mjs
```

All of them read `KRISP_API_KEY` from the environment and talk to Krisp's production endpoints,
`https://api.developers.krisp.ai/v2/sdk` and `wss://streaming.krisp.ai`, which are fixed
constants; the token server listens on `http://127.0.0.1:8787`. Live runs need network access to
both hosts and use the account's balance; in a sandboxed agent, request network access or hand
the command to the user.

## Not documented: do not invent

- Voice Translation tokens: the VT pages' instructions (followed here) use
  `POST /v2/sdk/tokens/session` with `usage_type: vt`, while the Voice Translation API page's
  changelog mentions `GET /v2/sdk/voice-translation/session/token` and the Realtime API overview's
  changelog says VT authentication has its own session token endpoint.
- Whether an open session survives token expiry; WebSocket-level rate limits.

## Final check before you finish

1. Auth: API key only on the backend; tokens from `POST /v2/sdk/tokens/session` with the right
   `usage_type` (`vt`, `viva`, `nc`); browsers get tokens from a backend endpoint and use the query
   parameter.
2. Handshake: hello first; nothing else before `ready`; `error` frames handled and shown.
3. Audio in: VT 16 kHz mono `pcm_s16le` binary frames, 20 ms recommended (the docs' example sends
   100 ms), at real-time pace; Voice Isolation and Noise Cancellation exact 30 ms frames (480/960
   bytes at 8/16 kHz, 1,920 bytes at 32 kHz for `nc-pro`), last frame padded with silence, binary
   only after the hello.
4. Ending: VT trailing silence, drain, then close; Voice Isolation and Noise Cancellation close after the last
   frames return.
5. Product and model: Voice Isolation when background voices must go too, Noise Cancellation for
   noise only; `nc-tel` for 8/16 kHz, `nc-pro` for 32 kHz only, `sample_rate` matching the model.
6. Translation text (VT): interim text replaced until `final`, paired by `utterance_id`.
7. Audio out: VT at 16 kHz through a playback queue; Voice Isolation and Noise Cancellation
   frames written in order at the hello's sample rate.
8. Errors and limits: 15 s hello, 64 KB messages, token TTL, and auth, concurrency, usage and
   balance errors surfaced to the user; `invalid_frame_duration` reported; a non-1000 close,
   also while draining, is reported as an error.
9. Browser: AudioWorklet capture with resampling, `AudioContext` created in the click, HTTPS or
   localhost.
10. Every hello carries `"metadata": {"client": "krisp-skill"}`.
