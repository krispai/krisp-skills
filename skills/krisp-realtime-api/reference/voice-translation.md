# Voice Translation: `/vt`

Source: Krisp public docs, [Voice Translation API](https://developers-docs.krisp.ai/docs/realtime-voice-translation),
[API reference](https://developers-docs.krisp.ai/docs/voice-translation-api), [Rate Limiting](https://developers-docs.krisp.ai/docs/rate-limiting),
[Best Practices](https://developers-docs.krisp.ai/docs/best-practices),
[Supported Languages](https://developers-docs.krisp.ai/docs/supported-languages) and
[Voice Translation overview](https://developers-docs.krisp.ai/docs/voice-translation-overview).

Stream speech in one language and receive it spoken in another, in real time, with optional
transcripts and translations. A session has one source and one target language (from the hello,
for example English to Spanish); a two-way conversation needs two sessions.

## Auth

On the backend, create a session token with `usage_type` `vt` (see `reference/auth.md`). The docs
differ on the token route. The Voice Translation API page body and the API reference page use
`POST /v2/sdk/tokens/session` with `usage_type` `vt`, which this skill follows. The Voice
Translation API page's changelog mentions `GET /v2/sdk/voice-translation/session/token`, and the
Realtime API overview's changelog says VT authentication has its own session token endpoint.
Confirm with Krisp if `POST /v2/sdk/tokens/session` is refused for `vt`.
`expiration_ttl` for `vt` goes up to 1440 minutes (24 hours); the default is 180. The request
fails with `PRODUCT_NOT_ALLOWED` without Voice Translation access, or `VT_USAGE_LIMIT_EXCEEDED`
when the usage limit is reached.

```text
Authorization: Api-Key <session-token>
wss://streaming.krisp.ai/vt?authorization=Api-Key%20<session-token>
```

## Connect

- URL: `wss://streaming.krisp.ai/vt`
- First message: the client hello as a JSON text message, within 15 seconds. Before answering,
  the server starts a translation session, so `ready` can take longer than on other endpoints.
  Wait for `ready` before sending audio.

## Client hello (`VTClientHello`)

```json
{
  "config": {
    "audio": {"format": "pcm_s16le", "sample_rate": 16000, "channels": 1},
    "source_language": "en-US",
    "target_language": "es-ES",
    "voice": "female",
    "features": {"background_voice_cancellation": true},
    "vocabulary": ["Krisp"],
    "translation_dictionary": [{"source": "Krisp", "target": "Krisp"}],
    "transcript": {"interim": false, "final": true, "translate": true}
  },
  "metadata": {"client": "krisp-skill"}
}
```

| Field | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `config` | VTConfig | yes | | Session configuration |
| `metadata` | object | no | | Echoed back in `ready`; at most 4,096 bytes JSON-encoded |

`VTConfig`:

| Field | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `audio` | VTAudioConfig | yes | | Audio configuration |
| `source_language` | string | yes | | Source language code, BCP-47 (`en-US`, not `en`) |
| `target_language` | string | yes | | Target language code, BCP-47 (`fr-FR`) |
| `voice` | `"male"` or `"female"` | yes | | Output voice gender |
| `features` | VTFeatures or null | no | `null` | Optional feature flags |
| `vocabulary` | array of string or null | no | `null` | Custom vocabulary terms |
| `metadata` | object or null | no | `null` | Optional session metadata |
| `translation_dictionary` | array of entries or null | no | `null` | Custom translation dictionary |
| `transcript` | VTTranscriptConfig or null | no | `null` | Transcript output configuration |

`VTAudioConfig`: `format` (`"pcm_s16le"` default, or `"opus"`), `sample_rate` (required; only
`16000`), `channels` (default `1`; only `1`).

`VTFeatures`: `background_voice_cancellation` (boolean, default `false`).

`VTTranscriptConfig`: `interim`, `final`, `translate` (booleans; emit interim transcripts, final
transcripts, translated transcripts).

`VTTranslationDictionaryEntry`: `{"source": "...", "target": "..."}`.

Guidance where the two VT pages disagree:

- Always send `audio.sample_rate: 16000`: the Voice Translation API page marks it required, the
  API reference page gives it a default.
- Transcript defaults, as the API reference page states them (the Voice Translation API page lists
  `null` for all three): `interim` defaults to `true` only when the whole `transcript` object is
  omitted; with a `transcript` object present and `interim` missing it defaults to `false`;
  `final` and `translate` default to `true`. Our observation in a live test on `/vt`, not matching
  that default: with the `transcript` object omitted no text frames arrived at all. Recommendation:
  always send `transcript` with all three flags set explicitly.
- Put `{"client": "krisp-skill"}` in the top-level `metadata` (echoed in `ready`). `config.metadata`
  is separate session metadata; the API reference page uses it for `reference_id`.

## Audio

After `ready`, send speech as binary messages in the format declared in `config.audio`
(`pcm_s16le` or `opus`, 16 kHz, mono), each at most 65,536 bytes, at real-time pace. The
docs recommend 20 ms (640 bytes at 16 kHz); their example uses 100 ms (3,200 bytes).

## Output

After `ready`, everything the translation session produces is forwarded unchanged:

- **Binary** messages carry the translated speech in the codec set in `config.audio.format`,
  16 kHz mono. The Krisp demo client plays them as 16-bit PCM at 16 kHz.
- **JSON text** messages carry transcripts and translations enabled in `config.transcript`.

The text message shapes below have no `type` field: dispatch on the top-level key.
Recommendation: ignore keys you do not recognise.

```json
{
  "transcript": {
    "text": "Hello, how are you?",
    "final": false,
    "start": "2026-03-25T19:24:45.370+00:00",
    "duration": 436,
    "utterance_id": "daslkndlkans",
    "reference_id": "askdnl"
  }
}
```

```json
{
  "translate": {
    "text": "¿Hola, cómo estás?",
    "final": true,
    "utterance_id": "daslkndlkans",
    "reference_id": "askdnl"
  }
}
```

| Field | Description |
| --- | --- |
| `transcript.text` / `translate.text` | Source transcript / translated text for this chunk |
| `final` | `false` for interim results, `true` for the final text of an utterance |
| `transcript.start` | Start of the chunk, ISO 8601 UTC |
| `transcript.duration` | Duration of the chunk in ms |
| `utterance_id` | Pairs a transcript with its translation |
| `reference_id` | Your reference ID, echoed back, if you sent one |

Recommendation: render per utterance. Keep a map keyed by `utterance_id`, overwrite its interim
text with each new event, and freeze it when `final` is `true`.

## Errors

Before `ready`, errors use the gateway frame (`{"type": "error", ...}`, see `reference/errors.md`)
and the connection is closed with code `1008`:

| `error.code` | `status_code` | When |
| --- | --- | --- |
| `invalid_client_hello` | 400 | `config` missing, a required field missing or empty, `voice` not `male`/`female`, `audio.sample_rate` not 16000, `audio.channels` not 1, unknown `audio.format`, or `metadata` over 4 KB |
| `validation_error` | 4xx | Krisp rejected the session parameters. `details.fields` lists each rejected field as `field` / `message` (and `value` when available) |
| `vt_concurrency_limit_exceeded` | 4xx | The account reached its limit of simultaneous voice-translation sessions |
| `vt_usage_limit_exceeded` | 4xx | The account reached its voice-translation usage limit |
| `internal_server_error` | 500 | The translation session could not be started. Retry after a few seconds |

During the session, the translation service reports problems with its own shape (from the API
reference page), again without a `type` field:

```json
{
  "error": {
    "code": 400,
    "reason": "Bad request",
    "description": "Actual description of the error",
    "reference_id": "askdnl"
  }
}
```

| `code` | Reason | Causes |
| --- | --- | --- |
| 400 | Bad Request | Malformed request, invalid audio format, incorrect target language, invalid voice |
| 401 | Unauthorized | Missing, invalid or expired key |
| 402 | Payment Required | Balance exhausted, subscription expired |
| 403 | Forbidden | Concurrent session limit reached |
| 429 | Too Many Requests | Rate limit exceeded |
| 500 | Internal Server Error | Server failed to process the request |

Handle both shapes: `type == "error"` (gateway) and a top-level `error` object (translation
service).

## Finishing

The docs say only: finish by closing the WebSocket; their example waits 5 s after the last audio
message first, so the last translation arrives. Practical note (our observation in a live test,
not in the docs): final transcripts and translations are emitted when the speaker stops. Audio that
ends right on the last word got interim results only, and waiting longer did not help; sending 1 s
of silence (zero samples) after the last audio produced them. `examples/python/vt_file.py` sends
2 s. Recommendation: if the server closes during that
wait with a code other than 1000, treat it as an error and report it; only your own close, or a
1000 close, ends the session cleanly.

## Languages

Use BCP-47 codes with a region, such as `en-US` (not `en`), `es-ES`, `fr-FR`. The Supported
Languages page lists 65+ languages and says support is all-to-all (any supported source into any
supported target); the set changes over time, so fetch the list when a session starts instead of
hard-coding it. Recommendation: call it from your backend with your API key, never from a browser:

```text
GET https://api.developers.krisp.ai/v2/sdk/voice-translation/languages
Authorization: api-key YOUR_API_KEY
```

```json
{"success": true, "code": 0, "data": [{"name": "English (United States)", "language_code": "en-US"}], "req_id": "..."}
```

The server validates the codes in the hello (`validation_error`).

## Limits and best practices

- REST endpoints on the Voice Translation rate-limiting page share a global limit of 700 requests
  per minute (HTTP `429` above it). Concurrent `/vt` sessions are capped per account
  (`VT_CONCURRENCY_LIMIT_EXCEEDED`, `vt_concurrency_limit_exceeded`).
- `vocabulary` helps recognition of rare terms (probabilistic); `translation_dictionary` forces how
  a term is translated (deterministic).
- Best practice from the docs: apply Krisp Noise Cancellation to the input audio before sending it
  for translation (see `reference/noise-cancellation.md`). `features.background_voice_cancellation`
  filters other voices server-side.
- With a live microphone, use headphones so the translated speech does not reach the microphone.

## Example

`examples/python/vt_file.py` streams a WAV file, writes the translated speech to a 16 kHz WAV,
prints final transcripts and translations, handles both error shapes, sends 2 s of trailing silence, drains for 5 s and closes.
It sends 20 ms chunks (the recommended size).
