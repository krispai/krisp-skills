# Errors and limits

Source: Krisp public docs, [Realtime API overview](https://developers-docs.krisp.ai/docs/realtime-api-overview),
[Authentication](https://developers-docs.krisp.ai/docs/authentication), the endpoint pages, and for VT the
[Voice Translation API reference](https://developers-docs.krisp.ai/docs/voice-translation-api) and
[Rate Limiting](https://developers-docs.krisp.ai/docs/rate-limiting).

## The gateway `error` frame

Any endpoint can answer the hello with an error instead of `ready`. Errors in the common table
below such as `chunk_too_large` and `service_shutting_down` end a running session the same way.

```json
{
  "type": "error",
  "request_id": "3f2a9c1e-7b4d-4c2a-9e51-0d6f8a2b7c90",
  "error": {
    "code": "invalid_client_hello",
    "status_code": 400,
    "message": "Invalid ClientHello: sample_rate: Input should be less than or equal to 16000",
    "details": {
      "hint": "Check documentation for the correct ClientHello message format",
      "errors": [{"field": "sample_rate", "message": "Input should be less than or equal to 16000"}]
    }
  }
}
```

| Field | Type | Description |
| --- | --- | --- |
| `type` | string | `"error"` |
| `request_id` | string or null | Session ID if available; include it when contacting support |
| `error.code` | string | Error code identifier |
| `error.status_code` | integer | HTTP status code |
| `error.message` | string | Human-readable message |
| `error.details` | object or null | Optional details such as `hint`, `errors` (`field` / `message`) |

After an `error` frame the server closes the WebSocket; the close reason equals `error.message`.
Authentication failures arrive this way too: the WebSocket opens, then the error frame, then
close code `1008`. Handle errors as frames, not as failed HTTP upgrades.

## Common errors (every endpoint)

| `error.code` | `status_code` | Close code | Meaning | What to do |
| --- | --- | --- | --- | --- |
| `missing_authorization_header` | 401 | 1008 | No `Authorization` header or `authorization` query parameter | Send the session token |
| `invalid_api_key` | 401 | 1008 | The value does not use the `api-key` scheme | Send `api-key <token>` |
| `unauthorized` | 403 | 1008 | Session token or key not valid, or expired | Mint a new token on the backend |
| `client_hello_timeout` | 408 | 1008 | No hello within 15 s of connecting | Send the hello right after the socket opens |
| `invalid_client_hello` | 400 | 1003 / 1008 | First message was binary (1003), or not valid JSON or failed validation (1008). `details.errors` lists each invalid field | Fix the hello; do not retry unchanged |
| `internal_server_error` | 500 | 1008 / 1011 | The session could not be created | Retry after a few seconds |
| `upstream_connection_failed` | 500 | 1011 | The model could not be reached | Retry after a few seconds |
| `upstream_initialization_failed` | 500 | 1011 | The model rejected or failed to start the session | Retry after a few seconds |
| `chunk_too_large` | 413 | 1009 | A message was larger than 65,536 bytes | Send smaller chunks (30 ms frames on Voice Isolation and Noise Cancellation) |
| `service_shutting_down` | 503 | 1012 | The server instance is restarting | Reconnect to start a new session |
| `concurrency_limit_exceeded` | 403 | 1008 | The team reached the maximum number of simultaneous sessions for its plan | Wait for sessions to end; do not retry unchanged |

### Capacity, billing and model errors

| `error.code` | `status_code` | Close code | Meaning |
| --- | --- | --- | --- |
| `product_not_enabled` | 403 | 1008 | The product is not enabled for the team |
| `usage_limit_exceeded` | 403 | 1008 | The team used the usage its contract allows |
| `balance_exhausted` | 403 | 1008 | The prepaid balance is used up |
| `spend_cap_reached` | 403 | 1008 | The monthly spending limit is reached |
| `payment_past_due` | 403 | 1008 | A payment failed and the 7-day grace period ended |
| `capacity_exhausted` | 503 | 1013 | No capacity right now; retryable |
| `model_unavailable` | 503 | 1013 | The model is unavailable; retryable |
| `upstream_unreachable` | 502 | 1013 | The model could not be reached; retryable |
| `upstream_backpressure` | 503 | 1013 | The model was not keeping up with the audio, so the session was closed; try again |
| `client_too_slow` | 429 | 1008 | The client reads results too slowly |
| `model_not_found` | 404 | 1008 | The model deployment was not found |
| `upstream_handshake_failed`, `upstream_connection_rejected`, `upstream_closed_during_init`, `upstream_invalid_ready`, `upstream_rejected_session` | 502 | 1011 | The model connection failed while the session started |
| `upstream_authentication_failed`, `model_not_configured` | 500 | 1011 | A server-side configuration problem |

`details.retryable` says whether to try again; retryable errors include `details.retry_after_ms`,
a suggested wait before reconnecting. Errors with status 500 or 502 are on Krisp's side: if one
persists, contact Krisp support with the `request_id`.

## Endpoint-specific errors

| Endpoint | `error.code` | `status_code` | When |
| --- | --- | --- | --- |
| `/vt` | `validation_error` | 4xx | Krisp rejected the session parameters; `details.fields` lists `field` / `message` / `value` |
| `/vt` | `vt_concurrency_limit_exceeded` | 4xx | Simultaneous voice-translation session limit reached |
| `/vt` | `vt_usage_limit_exceeded` | 4xx | Voice-translation usage limit reached |
| `/voice-isolation` | `invalid_client_hello` | 400 | `sample_rate` not 8000 or 16000, `suppression_level` outside 0-100, or `metadata` over 4 KB |
| `/voice-isolation` | `upstream_initialization_failed` | 500 | Unavailable `model`, or the session could not start |
| `/voice-isolation` | `invalid_frame_duration` | 400 | A message was not exactly 30 ms; sent after `ready`, close 1008; `details` has `expected_frame_ms`, `received_frame_ms`, `sample_rate`; not retryable: fix the frame size and reconnect |
| `/voice-isolation` | `upstream_connection_lost` | 502 | The noise cancellation session was lost during the call; sent after `ready`, close 1011; retryable after `details.retry_after_ms` |
| `/noise-cancellation` | `invalid_client_hello` | 400 | `model` not `nc-tel`/`nc-pro`, `sample_rate` not supported by the model (for example 16000 with `nc-pro`), `suppression_level` outside 0-100, or `metadata` over 4 KB; `details.errors` names the field |
| `/noise-cancellation` | `upstream_initialization_failed` | 500 | The session could not be started |
| `/noise-cancellation` | `invalid_frame_duration` | 400 | A message was not exactly 30 ms; sent after `ready`, close 1008; not retryable |

The `/vt` errors are sent before `ready`, and the connection is then closed with code `1008`.
`invalid_frame_duration` and `upstream_connection_lost` arrive after `ready`. Always follow
`details.retryable` rather than the close code. On `/voice-isolation`, a session that ends
normally closes with 1000 and no `error` message.

The Voice Translation API reference also describes an error object
`{"error": {"code": 402, "reason": "...", "description": "...", "reference_id": "..."}}` with no
`type` field (400 bad request, 401 key problem, 402 balance exhausted or subscription expired,
403 concurrent session limit, 429 rate limit, 500 server error). The current VT page lists errors
only before `ready`, so handle both shapes. See `reference/voice-translation.md`.

Voice Translation REST endpoints (not the WebSocket) return their own errors, listed in the
Rate Limiting page: HTTP 429 above the global 700 requests per minute, 403
`VT_CONCURRENCY_LIMIT_EXCEEDED` (too many simultaneous sessions for the account; not the same
surface as the WebSocket `vt_concurrency_limit_exceeded`), and 402 (balance exhausted or
subscription expired, no `error_code`).

## Session-token errors (backend)

`POST /v2/sdk/tokens/session` fails with `{"code": 1, "error_code": "...", "message": "...",
"req_id": "..."}`:

| HTTP | `error_code` | What to do |
| --- | --- | --- |
| 400 | `VALIDATION_ERROR` | Fix `usage_type` or `expiration_ttl` (5–300 minutes; up to 1440 for `vt`) |
| 401 | `AUTH_HEADER_MISSING`, `AUTH_API_KEY_INVALID`, `AUTH_API_KEY_EXPIRED`, `AUTH_NO_LICENSE` | Check the API key on the backend |
| 403 | `PRODUCT_NOT_ALLOWED` | The team has no access to this product |
| 403 | `PAYMENT_PAST_DUE`, `BALANCE_EXHAUSTED`, `SPEND_CAP_REACHED` | Billing state; tell the user, do not retry |
| 403 | `USAGE_LIMIT_EXCEEDED` | `viva` or `nc` minutes used up |
| 403 | `VT_USAGE_LIMIT_EXCEEDED` | `vt` hours used up |
| 502 | `CACHE_UNAVAILABLE` | Safe to retry |

The billing errors appear only when usage checks are enabled for the account. The
simultaneous-sessions limit is not checked here: it is checked when the WebSocket opens
(`concurrency_limit_exceeded`).

## Limits

| Limit | Value |
| --- | --- |
| Client hello | Within 15 s of connecting; JSON text frame |
| Message size after the hello | 65,536 bytes |
| `metadata` in the hello | 4 KB (4,096 bytes JSON-encoded), echoed in `ready` |
| Session token lifetime | 5–300 minutes, default 180; `vt` up to 1440 |
| Concurrent sessions | Per plan (`concurrency_limit_exceeded` when the WebSocket opens); VT has its own cap |
| VT REST rate limit | 700 requests per minute (HTTP 429), per the VT rate-limiting page |

The docs give no WebSocket-level rate limit, and they do not say whether an open session ends when
its token expires.

## Handling pattern

```text
on text frame:
    frame = parse JSON
    if frame.type == "error":           gateway error: show code, message, details.hint, request_id
                                        stop sending; the server closes the socket
    elif frame has "error" and no type: VT translation-service error, same treatment
on close:
    if no ready yet:                     report close code and reason (the error frame came first)
    if the code is not 1000:             report an error, also while draining (VT, Voice Isolation, Noise Cancellation)
on retry or reconnect:
    still show the user the error code and message that triggered it
```

Keep `request_id` from `ready` or `error` in logs; Krisp support asks for it.
