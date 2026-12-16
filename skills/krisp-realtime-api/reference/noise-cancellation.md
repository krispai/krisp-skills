# Noise Cancellation: `/noise-cancellation`

Source: Krisp public docs, [Noise Cancellation API](https://developers-docs.krisp.ai/docs/realtime-noise-cancellation),
[Voice Isolation API](https://developers-docs.krisp.ai/docs/realtime-voice-isolation) (for the comparison
table) and [Audio formats](https://developers-docs.krisp.ai/docs/audio-formats).

Stream noisy audio and get the same audio back, frame by frame, with background noise removed. It
removes background noise, not background voices: to remove background voices as well, use Voice
Isolation (`reference/voice-isolation.md`). Typical use: telephony, contact-center and voice-agent
pipelines. This is the cloud endpoint; this skill does not cover Krisp's on-device SDKs.

## Connect

- URL: `wss://streaming.krisp.ai/noise-cancellation`
- Auth: a session token with `usage_type` **`nc`**, sent as `Authorization: api-key
  SESSION_TOKEN` or the `authorization` query parameter. Never send the API key (master token) on
  the WebSocket. See `reference/auth.md`.
- First message: the client hello as a JSON text message, within 15 seconds. Wait for `ready`
  before sending audio.

## Client hello (`NCClientHello`)

| Field | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `model` | string | no | `"nc-tel"` | Noise Cancellation model identifier |
| `sample_rate` | `8000`, `16000`, `32000` or null | no | `null` | Sample rate in Hz (8000 or 16000 for `nc-tel`, 32000 for `nc-pro`) |
| `suppression_level` | number | no | `100.0` | Noise suppression level, 0-100 (0 = passthrough) |
| `metadata` | object or null | no | `null` | Echoed back in `ready` when set; at most 4 KB JSON-encoded |

```json
{
  "model": "nc-pro",
  "sample_rate": 32000,
  "suppression_level": 100,
  "metadata": {"client": "krisp-skill"}
}
```

## Models

| Model | Name | Sample rate | Frame (30 ms) | Notes |
| --- | --- | --- | --- | --- |
| `nc-tel` | Noise Cancellation Telephony | 8,000 or 16,000 Hz | 480 bytes at 8 kHz, 960 bytes at 16 kHz | Default when `model` is omitted. Default sample rate 16,000 Hz |
| `nc-pro` | Noise Cancellation HD | 32,000 Hz only | 1,920 bytes (960 samples) | Wideband. Default sample rate 32,000 Hz |

A `sample_rate` the chosen model does not support is refused with `invalid_client_hello` (400),
and `details.errors` names `sample_rate`: for example, 16000 with `nc-pro`. Any other `model` is
refused with `invalid_client_hello`, and `details.errors` names `model`.

## Audio in and out

- After `ready`, send audio as **binary messages only**. Do not send text messages after the
  hello.
- 16-bit mono PCM at the hello's `sample_rate`, in **exactly 30 ms** frames: 480 bytes at 8 kHz or
  960 bytes at 16 kHz for `nc-tel`, 1,920 bytes at 32 kHz for `nc-pro`. Any other size ends the
  session with `invalid_frame_duration`. If the last frame of your audio is shorter, pad it with
  silence. Each message at most 65,536 bytes.
- The cleaned audio comes back as binary messages: 16-bit mono PCM at the same sample rate, one
  frame back for each frame you send.

## Finishing

To finish, close the WebSocket. The docs' example waits 1 s after sending the last frame so the
last cleaned frames arrive, then closes.

## Errors

Besides the common errors in `reference/errors.md`, the most frequent:

| `error.code` | `status_code` | When |
| --- | --- | --- |
| `invalid_client_hello` | 400 | `model` is not `nc-tel` or `nc-pro`, `sample_rate` is not supported by the model, `suppression_level` is outside 0-100, or `metadata` larger than 4 KB. `details.errors` names the field |
| `upstream_initialization_failed` | 500 | The session could not be started |
| `chunk_too_large` | 413 | An audio message was larger than 65,536 bytes; the connection closes with code 1009. Send 30 ms frames |
| `invalid_frame_duration` | 400 | An audio message was not exactly 30 ms. Sent after `ready`; the connection closes with code 1008. `details` has `expected_frame_ms`, `received_frame_ms` and `sample_rate`. Not retryable: fix the frame size and reconnect |

```json
{
  "type": "error",
  "request_id": "fbaa55b8-9130-4b16-a780-a384bbdf4130",
  "error": {
    "code": "invalid_frame_duration",
    "status_code": 400,
    "message": "Expected 30 ms at 32 kHz, received 40 ms at 32 kHz.",
    "details": {"expected_frame_ms": 30, "received_frame_ms": 40, "sample_rate": 32000, "retryable": false}
  }
}
```

## Difference from Voice Isolation

| | Noise Cancellation | Voice Isolation |
| --- | --- | --- |
| Endpoint | `/noise-cancellation` | `/voice-isolation` |
| Token `usage_type` | `nc` | `viva` |
| Models | `nc-tel` (8/16 kHz), `nc-pro` (32 kHz only) | `VIVA-tel` (8/16 kHz) |
| Removes | Background noise | Background voices and noise |
| Frames | Exactly 30 ms (1,920 bytes at 32 kHz) | Exactly 30 ms |

## Example (Python)

Adapted from the docs' example: streams a mono 16-bit PCM WAV in exact 30 ms frames and writes
the cleaned audio to `cleaned.wav`. The WAV must have the sample rate set in `SAMPLE_RATE`.
`SESSION_TOKEN` is a session token your backend minted with `usage_type` `nc`
(`reference/auth.md`); `examples/python/nc_file.py` mints one from `KRISP_API_KEY` and is a
complete runnable version.

```python
import asyncio
import json
import sys
import wave

import websockets

SESSION_TOKEN = "YOUR_SESSION_TOKEN"  # usage_type "nc", minted by your backend
URL = "wss://streaming.krisp.ai/noise-cancellation"
MODEL = "nc-tel"  # nc-tel takes 8000 or 16000 Hz; nc-pro takes 32000 Hz only
SAMPLE_RATE = 16000
FRAME_MS = 30


async def main(path: str) -> None:
    headers = {"Authorization": f"api-key {SESSION_TOKEN}"}
    async with websockets.connect(URL, additional_headers=headers) as ws:
        await ws.send(json.dumps({
            "model": MODEL,
            "sample_rate": SAMPLE_RATE,
            "suppression_level": 100,
            "metadata": {"client": "krisp-skill"},
        }))
        hello = json.loads(await ws.recv())
        if hello["type"] != "ready":
            raise RuntimeError(hello)

        async def send_audio() -> None:
            with wave.open(path, "rb") as wf:  # mono, 16-bit PCM at SAMPLE_RATE
                frames_per_chunk = SAMPLE_RATE * FRAME_MS // 1000
                frame_bytes = frames_per_chunk * 2  # 16-bit samples
                while chunk := wf.readframes(frames_per_chunk):
                    # Every message must be exactly 30 ms: pad the last one with silence.
                    await ws.send(chunk.ljust(frame_bytes, b"\x00"))
                    await asyncio.sleep(FRAME_MS / 1000)  # realtime pace
            await asyncio.sleep(1)  # let the last frames arrive
            await ws.close()

        sender = asyncio.create_task(send_audio())
        with wave.open("cleaned.wav", "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(SAMPLE_RATE)
            async for message in ws:
                if isinstance(message, bytes):
                    out.writeframes(message)
                else:
                    print(message)
        await sender


asyncio.run(main(sys.argv[1]))
```

For a live stream (telephony, WebRTC), send each 30 ms frame as it is captured and forward each
returned frame downstream in order; resample to the model's rate first if the source runs at
another rate (`reference/audio.md`). Recommendation: treat a `{"type": "error"}` text message as
fatal (`reference/errors.md`) and log any other text message.
