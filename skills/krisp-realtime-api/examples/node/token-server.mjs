// Local development example: a token endpoint with no client authentication. It binds to
// 127.0.0.1 only; protect a real endpoint with your app's own auth. Needs Node 18+.
import { createServer } from "node:http";

const API_BASE = "https://api.developers.krisp.ai/v2/sdk";
const WS_BASE = "wss://streaming.krisp.ai";
const HOST = "127.0.0.1";
const PORT = Number(process.env.PORT ?? 8787);
if (!Number.isInteger(PORT) || PORT < 1 || PORT > 65535) {
  console.error(`PORT must be an integer from 1 to 65535, got "${process.env.PORT}".`);
  process.exit(1);
}
const TOKEN_TTL_MINUTES = 10;
const KRISP_TIMEOUT_MS = 15_000;
const MAX_BODY_BYTES = 1024;
const PRODUCTS = {
  vt: { usageType: "vt", path: "vt" },
  viva: { usageType: "viva", path: "voice-isolation" },
  nc: { usageType: "nc", path: "noise-cancellation" },
};
const ALLOWED_HOSTS = new Set([`127.0.0.1:${PORT}`, `localhost:${PORT}`]);

class HttpError extends Error {
  constructor(status, message, errorCode) {
    super(message);
    this.status = status;
    this.errorCode = errorCode;
  }
}

const apiKey = () => process.env.KRISP_API_KEY?.trim() ?? "";

const sendJson = (response, status, body) => {
  response.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "no-store" });
  response.end(JSON.stringify(body));
};

const readJsonBody = async (request) => {
  const chunks = [];
  let size = 0;
  for await (const chunk of request) {
    size += chunk.length;
    if (size > MAX_BODY_BYTES) throw new HttpError(413, "Request body is too large.");
    chunks.push(chunk);
  }
  let body;
  try {
    body = JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}");
  } catch {
    body = null;
  }
  if (typeof body !== "object" || body === null || Array.isArray(body)) {
    throw new HttpError(400, 'Send a JSON object such as {"product": "vt"}.');
  }
  return body;
};

const mintSessionToken = async (product) => {
  if (!apiKey()) {
    throw new HttpError(500, "KRISP_API_KEY is not set on the token server. Export it and restart the server.");
  }
  let response;
  try {
    response = await fetch(`${API_BASE}/tokens/session`, {
      method: "POST",
      headers: { Authorization: `api-key ${apiKey()}`, "Content-Type": "application/json" },
      body: JSON.stringify({ usage_type: product.usageType, expiration_ttl: TOKEN_TTL_MINUTES }),
      signal: AbortSignal.timeout(KRISP_TIMEOUT_MS),
    });
  } catch (error) {
    throw new HttpError(502, `Cannot reach ${API_BASE}: ${error.message}`);
  }
  const body = (await response.json().catch(() => null)) ?? {};
  if (!response.ok) {
    throw new HttpError(response.status, body.message ?? `Krisp returned HTTP ${response.status}.`, body.error_code);
  }
  if (!body.data?.session_key) throw new HttpError(502, "Krisp returned no data.session_key.");
  return {
    session_token: body.data.session_key,
    expires_at: body.data.expires_at,
    ws_url: `${WS_BASE}/${product.path}`,
  };
};

const handleToken = async (request, response) => {
  if (!request.headers["content-type"]?.startsWith("application/json")) {
    throw new HttpError(415, "Send the request with Content-Type: application/json.");
  }
  const { product } = await readJsonBody(request);
  if (typeof product !== "string" || !Object.hasOwn(PRODUCTS, product)) {
    throw new HttpError(400, `Unknown product. Use one of: ${Object.keys(PRODUCTS).join(", ")}.`);
  }
  sendJson(response, 200, await mintSessionToken(PRODUCTS[product]));
};

const route = async (request, response) => {
  if (!ALLOWED_HOSTS.has(request.headers.host ?? "")) throw new HttpError(403, "Unexpected Host header.");
  const { pathname } = new URL(request.url ?? "/", "http://localhost");
  if (request.method === "POST" && pathname === "/token") return handleToken(request, response);
  throw new HttpError(404, "Not found.");
};

const server = createServer((request, response) => {
  route(request, response).catch((error) => {
    const known = error instanceof HttpError;
    if (!known) console.error(error);
    if (response.headersSent) return response.end();
    sendJson(response, known ? error.status : 500, {
      error: known ? error.message : "Internal error. See the token server log.",
      error_code: known ? error.errorCode : undefined,
    });
  });
});

server.listen(PORT, HOST, () => {
  const keyState = apiKey() ? "set" : "NOT SET: POST /token will fail until you export it";
  console.log(`Krisp token server: POST http://${HOST}:${PORT}/token  {"product": "vt" | "viva" | "nc"}`);
  console.log(`Krisp API: ${API_BASE}  WebSocket: ${WS_BASE}  KRISP_API_KEY: ${keyState}`);
});
