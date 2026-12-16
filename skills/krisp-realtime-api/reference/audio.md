# Audio

Source: Krisp public docs, [Audio formats](https://developers-docs.krisp.ai/docs/audio-formats) and the endpoint pages
([Voice Translation](https://developers-docs.krisp.ai/docs/realtime-voice-translation), [Voice Isolation](https://developers-docs.krisp.ai/docs/realtime-voice-isolation),
[Noise Cancellation](https://developers-docs.krisp.ai/docs/realtime-noise-cancellation)). The browser
techniques in the second half are standard Web Audio practice, not Krisp API facts.

## Formats per endpoint

Audio travels as **binary** WebSocket messages after `ready`; JSON travels as **text** messages
on the same connection.

| Endpoint | Input codec | Sample rate | Channels | Recommended chunk | Set in the hello |
| --- | --- | --- | --- | --- | --- |
| `/vt` | `pcm_s16le` (default) or `opus` | 16,000 Hz only | 1 | 20 ms (640 bytes at 16 kHz); the docs' example sends 100 ms | `config.audio.format`, `config.audio.sample_rate`, `config.audio.channels` |
| `/voice-isolation` | 16-bit PCM | 8,000 or 16,000 Hz (default 16,000) | 1 | Exactly 30 ms per message (480 bytes at 8 kHz, 960 at 16 kHz); other sizes end the session with `invalid_frame_duration` | `sample_rate` |
| `/noise-cancellation` | 16-bit PCM | `nc-tel`: 8,000 or 16,000 Hz (default 16,000); `nc-pro`: 32,000 Hz only (default 32,000) | 1 | Exactly 30 ms per message (480 / 960 bytes at 8 / 16 kHz for `nc-tel`, 1,920 bytes at 32 kHz for `nc-pro`); other sizes end the session with `invalid_frame_duration` | `model`, `sample_rate` |

| Endpoint | What comes back |
| --- | --- |
| `/vt` | Translated speech as binary, in the codec of `config.audio.format`, 16 kHz mono. Optional transcripts and translations as JSON |
| `/voice-isolation` | Cleaned audio as binary: 16-bit mono PCM at the same rate, one frame back per frame sent |
| `/noise-cancellation` | Cleaned audio as binary: 16-bit mono PCM at the same rate, one frame back per frame sent |

`pcm_s16le` is raw PCM: signed 16-bit little-endian samples, no WAV header. With `opus`, send one
Opus packet per message.

## Chunk sizes and limits

One millisecond of 16-bit mono PCM is `sample_rate / 1000 × 2` bytes.

| Sample rate | 20 ms | 30 ms | 80 ms | 100 ms |
| --- | ---: | ---: | ---: | ---: |
| 8,000 Hz | 320 bytes | 480 bytes | 1,280 bytes | 1,600 bytes |
| 16,000 Hz | 640 bytes | 960 bytes | 2,560 bytes | 3,200 bytes |
| 32,000 Hz | 1,280 bytes | 1,920 bytes | 5,120 bytes | 6,400 bytes |

- `/voice-isolation` and `/noise-cancellation` need exactly 30 ms frames (480 samples at 16 kHz);
  pad a short last frame with silence. `/vt` has no fixed size: the docs recommend 20 ms (320
  samples at 16 kHz), and their examples use 20 ms and 100 ms.
- Each message after the hello can be at most 65,536 bytes; larger ones get `chunk_too_large`
  and the connection closes with code `1009`.
- `metadata` in the hello can be at most 4 KB.
- Stream at real-time pace: send each frame once per frame duration (30 ms frames every 30 ms;
  20 ms chunks every 20 ms). A live microphone paces itself; when streaming a file, schedule sends
  against a clock (`next += 0.03; sleep(next - now)`) so delays do not accumulate.

## Files

Convert any audio file to 16 kHz, mono, 16-bit PCM WAV:

```bash
ffmpeg -i input.mp3 -ar 16000 -ac 1 -sample_fmt s16 output.wav
```

For `nc-pro`, which takes 32 kHz audio, use `-ar 32000` instead.

Send only the samples, never the WAV header. In Python, `wave.readframes(n)` returns raw frames;
check that `getframerate()` matches the model's rate (16000 for `/vt`; 8000 or 16000 for
`nc-tel` and `VIVA-tel`; 32000 for `nc-pro`), `getnchannels() == 1` and `getsampwidth() == 2`
first. In Node,
walk the RIFF chunks instead of assuming a 44-byte header. The helper throws unless the file is
PCM, mono and 16-bit; the caller still checks `format.sampleRate` against the endpoint:

```js
function pcmFromWav(buffer) {
  if (buffer.toString("ascii", 0, 4) !== "RIFF" || buffer.toString("ascii", 8, 12) !== "WAVE") {
    throw new Error("Not a WAV file");
  }
  let format = null;
  for (let offset = 12; offset + 8 <= buffer.length; ) {
    const id = buffer.toString("ascii", offset, offset + 4);
    const size = buffer.readUInt32LE(offset + 4);
    const body = offset + 8;
    if (id === "fmt ") {
      format = {
        audioFormat: buffer.readUInt16LE(body),
        channels: buffer.readUInt16LE(body + 2),
        sampleRate: buffer.readUInt32LE(body + 4),
        bitsPerSample: buffer.readUInt16LE(body + 14),
      };
    }
    if (id === "data") {
      if (!format) throw new Error("WAV file has no fmt chunk before its data chunk");
      if (format.audioFormat !== 1 || format.channels !== 1 || format.bitsPerSample !== 16) {
        throw new Error("Need a PCM, mono, 16-bit WAV file");
      }
      return { format, pcm: buffer.subarray(body, body + size) };
    }
    offset = body + size + (size % 2);
  }
  throw new Error("WAV file has no data chunk");
}
```

Other sources must be converted before sending. Practical note (not in the docs): telephony
streams that carry 8 kHz μ-law must be decoded to 16-bit PCM and resampled to 16 kHz for `/vt`
(`/voice-isolation` and `nc-tel` accept 8 kHz PCM directly).

## Browser microphone capture

This is the capture path for `/vt` (16 kHz in). Set `targetRate` and `chunkSamples` per endpoint:

| Endpoint | `targetRate` | `chunkSamples` | Hello |
| --- | ---: | ---: | --- |
| `/vt` | 16000 | 320 (20 ms, recommended; the docs' example uses 1,600 = 100 ms) | `sample_rate` 16000 |
| `/voice-isolation`, `nc-tel` at 16 kHz | 16000 | 480 (30 ms) | `sample_rate` 16000 |
| `/voice-isolation`, `nc-tel` at 8 kHz | 8000 | 240 (30 ms) | `sample_rate` 8000 |
| `nc-pro` | 32000 | 960 (30 ms) | `sample_rate` 32000 |

Use an `AudioWorklet` (`ScriptProcessorNode` is deprecated) and these rules:

1. Create the `AudioContext` synchronously inside the click handler, before any `await`, so the
   browser lets it run.
2. Keep the context at the device's default rate and resample to `targetRate` inside the worklet.
   Firefox refuses to connect a microphone stream to an `AudioContext` whose sample rate differs
   from the device ("Connecting AudioNodes from AudioContexts with different sample-rate is
   currently not supported"), so `new AudioContext({ sampleRate: 16000 })` breaks there.
3. Convert float samples to 16-bit little-endian and post fixed-size chunks (`chunkSamples` from
   the table above) to the main thread, which sends each one as a binary WebSocket message after
   `ready`.
4. `getUserMedia` needs a secure context: HTTPS or `http://localhost`.

Worklet (load it with a `Blob` URL or a separate file):

```js
class Pcm16Capture extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const { targetRate, chunkSamples } = options.processorOptions;
    this.step = sampleRate / targetRate;
    this.position = 0;
    this.previous = 0;
    this.chunkSamples = chunkSamples;
    this.chunk = new DataView(new ArrayBuffer(chunkSamples * 2));
    this.filled = 0;
  }

  push(sample) {
    const clamped = Math.max(-1, Math.min(1, sample));
    this.chunk.setInt16(this.filled * 2, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
    this.filled += 1;
    if (this.filled === this.chunkSamples) {
      this.port.postMessage(this.chunk.buffer, [this.chunk.buffer]);
      this.chunk = new DataView(new ArrayBuffer(this.chunkSamples * 2));
      this.filled = 0;
    }
  }

  process(inputs) {
    const input = inputs[0][0];
    if (!input) return true;
    let position = this.position;
    while (position < input.length - 1) {
      const index = Math.floor(position);
      const fraction = position - index;
      const left = index < 0 ? this.previous : input[index];
      this.push(left + (input[index + 1] - left) * fraction);
      position += this.step;
    }
    this.position = position - input.length;
    this.previous = input[input.length - 1];
    return true;
  }
}

registerProcessor("pcm16-capture", Pcm16Capture);
```

Main thread:

```js
const socket = new WebSocket(url); // your connection, already past hello and `ready`
const context = new AudioContext();
await context.audioWorklet.addModule(workletUrl);
const stream = await navigator.mediaDevices.getUserMedia({
  audio: { channelCount: 1, echoCancellation: true },
});
const source = context.createMediaStreamSource(stream);
const capture = new AudioWorkletNode(context, "pcm16-capture", {
  processorOptions: { targetRate: 16000, chunkSamples: 320 }, // /vt: 20 ms
});
const mute = context.createGain();
mute.gain.value = 0;
source.connect(capture).connect(mute).connect(context.destination);
capture.port.onmessage = (event) => {
  if (socket.readyState === WebSocket.OPEN) socket.send(event.data);
};
```

Practical notes (not from the Krisp docs): the muted path to the destination keeps the worklet
running in every browser, and linear interpolation is adequate for speech; add a low-pass filter
before decimating if you need higher fidelity. On stop: disconnect the nodes, stop the tracks, close the context.

In React, keep the socket, context and stream in refs, start them from the click handler (not from
an effect on mount), and tear them down in the effect cleanup.

## Playback (VT output, 16 kHz)

Browsers only start audio after a user gesture: create (or `resume()`) the playback
`AudioContext` inside the click that starts the session. Then schedule each chunk right after the
previous one so playback is gapless however the stream is chunked:

```js
function createPcmPlayer(context, sampleRate) {
  let playhead = 0;
  let carry = null;
  return {
    enqueue(arrayBuffer) {
      let bytes = new Uint8Array(arrayBuffer);
      if (carry) {
        const joined = new Uint8Array(carry.length + bytes.length);
        joined.set(carry);
        joined.set(bytes, carry.length);
        bytes = joined;
        carry = null;
      }
      const usable = bytes.length - (bytes.length % 2);
      if (usable < bytes.length) carry = bytes.slice(usable);
      if (usable === 0) return;
      const view = new DataView(bytes.buffer, bytes.byteOffset, usable);
      const buffer = context.createBuffer(1, usable / 2, sampleRate);
      const channel = buffer.getChannelData(0);
      for (let i = 0; i < channel.length; i += 1) channel[i] = view.getInt16(i * 2, true) / 0x8000;
      const node = context.createBufferSource();
      node.buffer = buffer;
      node.connect(context.destination);
      const now = context.currentTime;
      const startAt = playhead > now ? playhead : now + 0.1;
      node.start(startAt);
      playhead = startAt + buffer.duration;
    },
    secondsQueued() {
      return Math.max(0, playhead - context.currentTime);
    },
  };
}
```

This player decodes raw signed 16-bit little-endian PCM, so for VT set `config.audio.format` to
`pcm_s16le` in the hello (an `opus` stream needs a decoder first).

`createBuffer` takes the stream's own sample rate (16,000 for VT; the hello's `sample_rate` for
cleaned audio from VI or NC), and the browser resamples on playback, so the `AudioContext` can
stay at its default rate. While audio is still queued, each chunk starts exactly where the
previous one ends. Recommendation: only when the queue has run dry
(the first chunk, or an underrun on a slow network), start the next chunk 0.1 s ahead to
absorb network jitter. Writing `Math.max(playhead, currentTime + 0.1)` instead would insert a gap
whenever less than 0.1 s is queued.

Server-side, write the bytes to a WAV file with the matching header (Python `wave`: 1 channel,
sample width 2, frame rate 16,000 for VT or the hello's sample rate for VI/NC) or forward them to your telephony or
WebRTC leg, resampling to that leg's rate.
