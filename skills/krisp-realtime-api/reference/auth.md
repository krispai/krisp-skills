# Authentication

Source: Krisp public docs, [Authentication](https://developers-docs.krisp.ai/docs/authentication),
[Realtime API overview](https://developers-docs.krisp.ai/docs/realtime-api-overview) and
[Voice Translation API](https://developers-docs.krisp.ai/docs/realtime-voice-translation).

## Two credentials

| Credential | Lifetime | Where it may live | Used for |
| --- | --- | --- | --- |
| API key (master token) | Long-lived | Backend only, as a secret (`KRISP_API_KEY`) | Calling the Developers Portal API, for example to create session tokens |
| Session token | Short-lived, scoped to one product | Any client | Opening the realtime WebSocket endpoints |

The docs are explicit: do not send the master token on the WebSocket, and never ship it in a
browser or mobile app. Frontend environment variables (`VITE_*`, `NEXT_PUBLIC_*`, `REACT_APP_*`,
`EXPO_PUBLIC_*`) are bundled into client code, so a key stored there is public. When a user asks
to use one that way, build the token endpoint below instead and explain why.

## Create a session token (backend)

`POST https://api.developers.krisp.ai/v2/sdk/tokens/session`

| Header | Required | Value |
| --- | --- | --- |
| `Authorization` | Yes | `api-key YOUR_API_KEY` |
| `Content-Type` | Yes | `application/json` |

| Body parameter | Type | Required | Description |
| --- | --- | --- | --- |
| `usage_type` | String | Yes | The product the token is for: `viva` (Voice Isolation), `nc` (Noise Cancellation) or `vt` (Voice Translation) |
| `expiration_ttl` | Integer | No | Lifetime in **minutes**. Minimum 5, maximum 300. Default 180. For `vt` the maximum is 1440 |
| `metadata.session_id` | String | No | Your own identifier for the session, up to 255 characters |

The team and user always come from the API key; they are never read from the request.

```bash
curl -X POST \
  'https://api.developers.krisp.ai/v2/sdk/tokens/session' \
  -H 'Authorization: api-key YOUR_API_KEY' \
  -H 'Content-Type: application/json' \
  -d '{"usage_type": "viva", "expiration_ttl": 100}'
```

Response:

```json
{
  "code": 0,
  "message": "Success",
  "data": {
    "session_key": "session_key_...",
    "expires_at": "2026-10-01T15:40:00.000Z",
    "key_id": 123,
    "status": "LICENSE_VALID",
    "type": "session",
    "usage_type": "viva"
  },
  "req_id": "..."
}
```

| Field | Description |
| --- | --- |
| `code` | `0` on success |
| `message` | `Success` |
| `data.session_key` | The session token. Use it as the API key when opening the WebSocket |
| `data.expires_at` | Expiry, ISO 8601 UTC |
| `data.key_id` | ID of the API key the token was created from |
| `data.status` | Status of the session token |
| `data.type` | Always `session` |
| `data.usage_type` | The product the token is scoped to |
| `req_id` | Request ID; include it when contacting Krisp support |

### Product, usage type and endpoint

| Product | `usage_type` | WebSocket |
| --- | --- | --- |
| Voice Translation | `vt` | `wss://streaming.krisp.ai/vt` |
| Voice Isolation | `viva` | `wss://streaming.krisp.ai/voice-isolation` |
| Noise Cancellation | `nc` | `wss://streaming.krisp.ai/noise-cancellation` |

Create a token for each product you use, and a new one before the current one expires. For `vt`
the request also fails with `PRODUCT_NOT_ALLOWED` when the account has no Voice Translation
access, or `VT_USAGE_LIMIT_EXCEEDED` when it reached its Voice Translation usage limit. For
`viva` and `nc` it fails with `USAGE_LIMIT_EXCEEDED` when the team used the minutes its contract
allows.

### Mint errors

```json
{
  "code": 1,
  "error_code": "AUTH_API_KEY_INVALID",
  "message": "...",
  "req_id": "..."
}
```

| HTTP | `error_code` | Meaning |
| --- | --- | --- |
| 400 | `VALIDATION_ERROR` | `usage_type` is missing or unknown, or `expiration_ttl` is out of range |
| 401 | `AUTH_HEADER_MISSING` | The `Authorization` header is missing or not in the `api-key YOUR_API_KEY` format |
| 401 | `AUTH_API_KEY_INVALID` | The API key is invalid, paused, suspended, or not attached to a team |
| 401 | `AUTH_API_KEY_EXPIRED` | The API key has expired |
| 401 | `AUTH_NO_LICENSE` | The API key is not assigned to a license |
| 403 | `PRODUCT_NOT_ALLOWED` | The team has no access to the requested product |
| 403 | `PAYMENT_PAST_DUE` | An invoice payment failed and the grace period has expired |
| 403 | `BALANCE_EXHAUSTED` | The prepaid credit balance is used up |
| 403 | `SPEND_CAP_REACHED` | The monthly spending limit is reached |
| 403 | `USAGE_LIMIT_EXCEEDED` | `viva` or `nc`: the team used the minutes its contract allows for Voice Isolation or Noise Cancellation |
| 403 | `VT_USAGE_LIMIT_EXCEEDED` | `vt` only: the team used its allowed Voice Translation hours |
| 502 | `CACHE_UNAVAILABLE` | The token could not be stored. Safe to retry |

The billing errors (`PAYMENT_PAST_DUE`, `BALANCE_EXHAUSTED`, `SPEND_CAP_REACHED`) are returned only
when usage checks are enabled for the account. Surface them to the user; retrying does not help.

The simultaneous-sessions limit is not checked when the token is created: it is checked when the
WebSocket opens (`concurrency_limit_exceeded`, 403, close 1008). Voice Translation reports
`vt_concurrency_limit_exceeded` instead (see `reference/errors.md`).

## Open the WebSocket with the session token

Send the token in the handshake's `Authorization` header with the `api-key` scheme. The scheme is
case-insensitive, so `Api-Key` also works.

```text
Authorization: api-key SESSION_TOKEN
```

When the client cannot set handshake headers (browsers), pass the same value URL-encoded in the
`authorization` query parameter:

```text
wss://streaming.krisp.ai/voice-isolation?authorization=api-key%20SESSION_TOKEN
```

The query parameter carries the session token only, never the master key.

| Runtime | How to send the token |
| --- | --- |
| Browser | `new WebSocket(url + "?authorization=" + encodeURIComponent("api-key " + token))` |
| Python `websockets` 14+ | `websockets.connect(url, additional_headers={"Authorization": f"api-key {token}"})` |
| Node with the `ws` package | `new WebSocket(url, { headers: { Authorization: \`api-key ${token}\` } })` |

If authentication fails, the server sends an `error` message and closes with code `1008`:

| `error.code` | HTTP status | Meaning |
| --- | --- | --- |
| `missing_authorization_header` | 401 | No `Authorization` header or `authorization` query parameter |
| `invalid_api_key` | 401 | The value does not use the `api-key` scheme |
| `unauthorized` | 403 | The session token is not valid or has expired |

## Endpoints

Krisp's endpoints are fixed; use them as constants:

| API | Base |
| --- | --- |
| REST (session tokens) | `https://api.developers.krisp.ai/v2/sdk` |
| Realtime WebSocket | `wss://streaming.krisp.ai` |

## Backend token endpoint pattern

Browser and mobile clients get session tokens from your backend:

1. Authenticate your own user (session cookie, JWT). Without this, anyone who finds the endpoint
   can open sessions billed to your account. Rate-limit it too.
2. Call `POST /v2/sdk/tokens/session` with the API key and the product's `usage_type`.
3. Return only what the client needs: the session token, its expiry and the WebSocket URL.
4. Never log the API key or the token. Also (not in the Krisp docs): Python `websockets` logs the
   `Authorization` header, token included, at DEBUG level, so keep its logger at INFO or above, and
   a session token in a browser WebSocket URL can reach proxy and access logs, which is one more
   reason for a short `expiration_ttl`.

Pick an `expiration_ttl` that covers the session you are about to open. The docs do not say
whether a session that is already open survives the token's expiry, so do not rely on either
behaviour.

Node 18+ (no dependencies):

```js
const KRISP_API_BASE = "https://api.developers.krisp.ai/v2/sdk";
const KRISP_WS_BASE = "wss://streaming.krisp.ai";
const WS_PATHS = { vt: "vt", viva: "voice-isolation", nc: "noise-cancellation" };

export async function mintSessionToken(usageType, ttlMinutes = 10) {
  const response = await fetch(`${KRISP_API_BASE}/tokens/session`, {
    method: "POST",
    headers: {
      Authorization: `api-key ${process.env.KRISP_API_KEY}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ usage_type: usageType, expiration_ttl: ttlMinutes }),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(`Krisp token request failed: ${response.status} ${body.error_code}`);
  }
  return {
    sessionToken: body.data.session_key,
    expiresAt: body.data.expires_at,
    wsUrl: `${KRISP_WS_BASE}/${WS_PATHS[usageType]}`,
  };
}
```

Wire it to a route that your own auth middleware protects, for example with Express:

```js
app.post("/api/krisp/token", requireUser, async (req, res) => {
  const product = req.body?.product;
  if (!(product in WS_PATHS)) return res.status(400).json({ error: "unknown product" });
  try {
    res.json(await mintSessionToken(product));
  } catch (error) {
    res.status(502).json({ error: error.message });
  }
});
```

Python (standard library only). The API rejects `urllib`'s default User-Agent (`Python-urllib/3.x`)
with HTTP 403, so send your own; `requests`, `httpx`, Node `fetch` and `curl` are not affected
(not in the Krisp docs; our observation).

```python
import json
import os
import urllib.request

KRISP_API_BASE = "https://api.developers.krisp.ai/v2/sdk"


def mint_session_token(usage_type: str, ttl_minutes: int = 10) -> str:
    request = urllib.request.Request(
        f"{KRISP_API_BASE}/tokens/session",
        data=json.dumps(
            {"usage_type": usage_type, "expiration_ttl": ttl_minutes}
        ).encode(),
        headers={
            "Authorization": f"api-key {os.environ['KRISP_API_KEY']}",
            "Content-Type": "application/json",
            "User-Agent": "your-app/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)["data"]["session_key"]
```

A complete server is in `examples/node/token-server.mjs`; complete Python clients mint their own
token in `examples/python/krisp_common.py`.
