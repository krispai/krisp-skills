# Voice Isolation: `/voice-isolation`

Source: Krisp public docs, [Voice Isolation API](https://developers-docs.krisp.ai/docs/realtime-voice-isolation),
[Voice Isolation overview](https://developers-docs.krisp.ai/docs/voice-isolation-overview) and
[Audio formats](https://developers-docs.krisp.ai/docs/audio-formats).

Stream noisy audio and get the same audio back, frame by frame, with background noise and voices
removed. Typical use: clean telephony or contact-center audio before it reaches a listener, a
recorder or downstream analysis. This is the cloud endpoint; the VIVA SDK runs
Voice Isolation on your own servers and is out of scope here. For noise only (background voices
stay), see `reference/noise-cancellation.md`.

## Connect

- URL: `wss://streaming.krisp.ai/voice-isolation`
- Auth: a session token with `usage_type` **`viva`**, sent as `Authorization: api-key
  SESSION_TOKEN` or the `authorization` query parameter. See `reference/auth.md`.
- First message: the client hello as a JSON text message, within 15 seconds. Wait for `ready`
  before sending audio.

## Client hello (`VIVAVIClientHello`)

| Field | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `model` | string | no | `"VIVA-tel"` | Model identifier |
| `sample_rate` | `8000` or `16000` | no | `16000` | Sample rate in Hz |
| `suppression_level` | number | no | `100.0` | Noise suppression level, 0–100 (0 = passthrough) |
| `metadata` | object or null | no | `null` | Echoed back in `ready` when set; at most 4 KB JSON-encoded |

```json
{
  "model": "VIVA-tel",
  "sample_rate": 16000,
  "suppression_level": 100,
  "metadata": {"client": "krisp-skill"}
}
```

`VIVA-tel` is the only documented model; requesting an unavailable model fails with
`upstream_initialization_failed`.

## Audio in and out

- After `ready`, send audio as **binary messages only**. Do not send text messages after the
  hello.
- 16-bit mono PCM at the hello's `sample_rate`, in exact 30 ms frames: 960 bytes at 16 kHz,
  480 bytes at 8 kHz. Any other size ends the session with `invalid_frame_duration`; pad a short
  last frame with silence. Each message at most 65,536 bytes.
- The cleaned audio comes back as binary messages: 16-bit mono PCM at the same sample rate, one
  frame back for each frame you send.

## Finishing

Close the WebSocket. The docs' example waits 1 s after the last frame so the last cleaned frames
arrive.

## Errors

Besides the common errors in `reference/errors.md`, the most frequent:

| `error.code` | `status_code` | When |
| --- | --- | --- |
| `invalid_client_hello` | 400 | `sample_rate` is not 8000 or 16000, `suppression_level` is outside 0–100, or `metadata` larger than 4 KB. `details.errors` names the field |
| `upstream_initialization_failed` | 500 | The requested `model` is not available, or the session could not be started |
| `chunk_too_large` | 413 | An audio message was larger than 65,536 bytes; the connection closes with code 1009. Send 30 ms frames |
| `invalid_frame_duration` | 400 | An audio message was not exactly 30 ms. Sent after `ready`; the connection closes with code 1008. `details` has `expected_frame_ms`, `received_frame_ms` and `sample_rate`. Not retryable: fix the frame size and reconnect |
| `upstream_connection_lost` | 502 | The noise cancellation session was lost during the call (a server restarted or the connection to it dropped). Sent after `ready`; closed with 1011. Retryable: wait `details.retry_after_ms`, then open a new session |
| `service_shutting_down` | 503 | Sent after `ready`; closed with 1012. Retryable: wait `details.retry_after_ms`, then open a new session |

Follow `details.retryable` rather than the close code. A session that ends normally closes with
`1000` and no `error` message.

## Example (Python)

Adapted from the docs' example: streams a 16 kHz mono 16-bit WAV in exact 30 ms frames and writes
the cleaned audio to `cleaned.wav`. `mint_session_token` is the backend helper from
`reference/auth.md` (or `examples/python/krisp_common.py`).

```python
import asyncio
import json
import sys
import wave

import websockets

WS_URL = "wss://streaming.krisp.ai/voice-isolation"
SAMPLE_RATE = 16000
FRAME_MS = 30


async def main(path: str) -> None:
    with wave.open(path, "rb") as wf:
        if (wf.getframerate(), wf.getnchannels(), wf.getsampwidth()) != (SAMPLE_RATE, 1, 2):
            raise ValueError(f"{path} must be a 16 kHz, mono, 16-bit PCM WAV file")
    headers = {"Authorization": f"api-key {mint_session_token('viva')}"}
    async with websockets.connect(WS_URL, additional_headers=headers) as ws:
        await ws.send(json.dumps({
            "model": "VIVA-tel",
            "sample_rate": SAMPLE_RATE,
            "suppression_level": 100,
            "metadata": {"client": "krisp-skill"},
        }))
        hello = json.loads(await ws.recv())
        if hello.get("type") != "ready":
            raise RuntimeError(hello)

        async def send_audio() -> None:
            with wave.open(path, "rb") as wf:
                frames_per_chunk = SAMPLE_RATE * FRAME_MS // 1000
                frame_bytes = frames_per_chunk * 2  # 16-bit samples
                while chunk := wf.readframes(frames_per_chunk):
                    # Every message must be exactly 30 ms: pad the last one with silence.
                    await ws.send(chunk.ljust(frame_bytes, b"\x00"))
                    await asyncio.sleep(FRAME_MS / 1000)  # realtime pace
            await asyncio.sleep(1)
            await ws.close()

        sender = asyncio.create_task(send_audio())
        try:
            with wave.open("cleaned.wav", "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(SAMPLE_RATE)
                async for message in ws:
                    if isinstance(message, bytes):
                        out.writeframes(message)
                        continue
                    frame = json.loads(message)
                    if frame.get("type") == "error":
                        raise RuntimeError(frame["error"])
                    print(message)
            await sender
        finally:
            sender.cancel()


asyncio.run(main(sys.argv[1]))
```

For a live stream (telephony, WebRTC), send each 30 ms frame as it is captured and forward each
returned frame downstream in order. Recommendation: resample to 16 kHz or 8 kHz first if the
source runs at another rate (`reference/audio.md`). The docs describe no text frames after `ready`
other than errors. Recommendation: treat `{"type": "error"}` as fatal (`reference/errors.md`) and
log anything else.
