from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sys
import urllib.error
import urllib.request
import wave
from collections.abc import AsyncIterator, Coroutine
from pathlib import Path
from types import TracebackType
from typing import Any

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidURI

API_BASE = "https://api.developers.krisp.ai/v2/sdk"
WS_BASE = "wss://streaming.krisp.ai"
USER_AGENT = "krisp-skill-example/1.0"
CLIENT_METADATA = {"client": "krisp-skill"}
SAMPLE_RATE = 16000
SAMPLE_WIDTH_BYTES = 2
STREAM_CHUNK_MS = 20  # the docs' recommended /vt chunk (640 bytes at 16 kHz)
TOKEN_TTL_MINUTES = 10
HTTP_TIMEOUT_SECONDS = 15
READY_TIMEOUT_SECONDS = 30
TEXT_PREVIEW_CHARS = 200

Frame = dict[str, Any]


class KrispError(Exception):
    pass


def require_api_key() -> str:
    api_key = os.environ.get("KRISP_API_KEY", "").strip()
    if not api_key:
        raise KrispError(
            "KRISP_API_KEY is not set. Export your Krisp API key in this shell "
            "(export KRISP_API_KEY=...) and run again."
        )
    return api_key


def mint_session_token(usage_type: str) -> str:
    api_key = require_api_key()
    request = urllib.request.Request(
        f"{API_BASE}/tokens/session",
        data=json.dumps(
            {"usage_type": usage_type, "expiration_ttl": TOKEN_TTL_MINUTES}
        ).encode(),
        headers={
            "Authorization": f"api-key {api_key}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as error:
        raise KrispError(
            f"Session token request failed: {describe_http_error(error)}"
        ) from error
    except urllib.error.URLError as error:
        raise KrispError(f"Cannot reach {API_BASE}: {error.reason}") from error
    except OSError as error:
        raise KrispError(f"Cannot reach {API_BASE}: {error}") from error
    except ValueError as error:
        raise KrispError(
            f"{API_BASE} answered with something other than JSON."
        ) from error
    data = payload.get("data") if isinstance(payload, dict) else None
    token = data.get("session_key") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        raise KrispError("The session token response has no data.session_key.")
    return token


def describe_http_error(error: urllib.error.HTTPError) -> str:
    try:
        body = json.loads(error.read().decode("utf-8") or "{}")
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    text = f"HTTP {error.code} {body.get('error_code') or error.reason}"
    if body.get("message"):
        text += f": {body['message']}"
    if body.get("req_id"):
        text += f" (req_id {body['req_id']})"
    return text


def parse_frame(message: str) -> Frame:
    try:
        frame = json.loads(message)
    except json.JSONDecodeError as error:
        preview = message[:TEXT_PREVIEW_CHARS]
        raise KrispError(f"Unexpected text frame: {preview}") from error
    if not isinstance(frame, dict):
        raise KrispError(f"Unexpected text frame: {message[:TEXT_PREVIEW_CHARS]}")
    return frame


def is_error_frame(frame: Frame) -> bool:
    if frame.get("type") == "error":
        return True
    return "type" not in frame and isinstance(frame.get("error"), dict)


def describe_error_frame(frame: Frame) -> str:
    error = frame.get("error")
    if not isinstance(error, dict):
        return f"Server error: {json.dumps(frame)[:TEXT_PREVIEW_CHARS]}"
    if frame.get("type") == "error":
        text = (
            f"{error.get('code')} ({error.get('status_code')}): {error.get('message')}"
        )
        details = error.get("details")
        if isinstance(details, dict) and details.get("hint"):
            text += f". Hint: {details['hint']}"
    else:
        text = f"{error.get('code')} {error.get('reason')}: {error.get('description')}"
    if frame.get("request_id"):
        text += f" [request_id {frame['request_id']}]"
    return text


async def wait_for_ready(websocket: ClientConnection) -> Frame:
    try:
        message = await asyncio.wait_for(websocket.recv(), READY_TIMEOUT_SECONDS)
    except asyncio.TimeoutError as error:
        raise KrispError(
            f"No ready message within {READY_TIMEOUT_SECONDS} s."
        ) from error
    except ConnectionClosed as error:
        raise KrispError(f"Connection closed before ready: {error}") from error
    if isinstance(message, bytes):
        raise KrispError("Expected a JSON ready message, got binary data.")
    frame = parse_frame(message)
    if frame.get("type") != "ready":
        raise KrispError(describe_error_frame(frame))
    print(f"session ready, request_id {frame.get('request_id')}", file=sys.stderr)
    return frame


@contextlib.asynccontextmanager
async def krisp_session(
    path: str, usage_type: str, hello: Frame
) -> AsyncIterator[tuple[ClientConnection, Frame]]:
    token = mint_session_token(usage_type)
    url = f"{WS_BASE}/{path}"
    try:
        websocket = await connect(
            url, additional_headers={"Authorization": f"api-key {token}"}
        )
    except (OSError, InvalidHandshake, InvalidURI) as error:
        raise KrispError(f"Cannot open {url}: {error}") from error
    try:
        await websocket.send(json.dumps(hello))
        ready = await wait_for_ready(websocket)
        yield websocket, ready
    finally:
        await websocket.close()


def convert_hint(sample_rate: int) -> str:
    return (
        f"Convert it with: ffmpeg -i input.mp3 -ar {sample_rate} -ac 1 "
        "-sample_fmt s16 output.wav"
    )


def check_wav(path: str, allowed_rates: tuple[int, ...] = (SAMPLE_RATE,)) -> int:
    """Check the WAV is mono 16-bit PCM at one of allowed_rates; return its rate."""
    hint = convert_hint(allowed_rates[-1])
    try:
        with wave.open(path, "rb") as wav:
            rate = wav.getframerate()
            channels = wav.getnchannels()
            width = wav.getsampwidth()
    except (wave.Error, EOFError) as error:
        raise KrispError(f"{path} is not a PCM WAV file ({error}). {hint}") from error
    except OSError as error:
        raise KrispError(f"Cannot read {path}: {error}") from error
    if rate not in allowed_rates or channels != 1 or width != SAMPLE_WIDTH_BYTES:
        wanted = " or ".join(str(item) for item in allowed_rates)
        raise KrispError(
            f"{path} is {rate} Hz, {channels} channel(s), {8 * width}-bit; "
            f"the API needs {wanted} Hz mono 16-bit. {hint}"
        )
    return rate


def check_output_path(path: str) -> None:
    if not Path(path).resolve().parent.is_dir():
        raise KrispError(f"The folder for {path} does not exist.")


async def stream_wav(websocket: ClientConnection, path: str) -> None:
    frames_per_chunk = SAMPLE_RATE * STREAM_CHUNK_MS // 1000
    loop = asyncio.get_running_loop()
    next_send = loop.time()
    with wave.open(path, "rb") as wav:
        while chunk := wav.readframes(frames_per_chunk):
            await websocket.send(chunk)
            next_send += STREAM_CHUNK_MS / 1000
            await asyncio.sleep(max(0.0, next_send - loop.time()))


async def stream_silence(websocket: ClientConnection, seconds: float) -> None:
    """Send digital silence at real-time pace (lets the last utterance finalize)."""
    frames_per_chunk = SAMPLE_RATE * STREAM_CHUNK_MS // 1000
    chunk = b"\x00" * frames_per_chunk * SAMPLE_WIDTH_BYTES
    loop = asyncio.get_running_loop()
    next_send = loop.time()
    for _ in range(round(seconds * 1000 / STREAM_CHUNK_MS)):
        await websocket.send(chunk)
        next_send += STREAM_CHUNK_MS / 1000
        await asyncio.sleep(max(0.0, next_send - loop.time()))


async def stream_wav_frames(
    websocket: ClientConnection, path: str, sample_rate: int, frame_ms: int
) -> None:
    """Send exact frame_ms frames at real-time pace; pad the last one with silence."""
    frames_per_chunk = sample_rate * frame_ms // 1000
    frame_bytes = frames_per_chunk * SAMPLE_WIDTH_BYTES
    loop = asyncio.get_running_loop()
    next_send = loop.time()
    with wave.open(path, "rb") as wav:
        while chunk := wav.readframes(frames_per_chunk):
            await websocket.send(chunk.ljust(frame_bytes, b"\x00"))
            next_send += frame_ms / 1000
            await asyncio.sleep(max(0.0, next_send - loop.time()))


class PcmWavWriter:
    def __init__(self, path: str, sample_rate: int) -> None:
        self.path = path
        self.sample_rate = sample_rate
        self.carry = b""
        self.bytes_written = 0
        self.wav: wave.Wave_write | None = None

    def __enter__(self) -> PcmWavWriter:
        self.wav = wave.open(self.path, "wb")
        self.wav.setnchannels(1)
        self.wav.setsampwidth(SAMPLE_WIDTH_BYTES)
        self.wav.setframerate(self.sample_rate)
        return self

    def write(self, chunk: bytes) -> None:
        data = self.carry + chunk
        whole = len(data) - len(data) % SAMPLE_WIDTH_BYTES
        self.carry = data[whole:]
        if self.wav is not None and whole:
            self.wav.writeframes(data[:whole])
            self.bytes_written += whole

    @property
    def seconds(self) -> float:
        return self.bytes_written / SAMPLE_WIDTH_BYTES / self.sample_rate

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self.wav is not None:
            self.wav.close()


async def run_with_sender(
    sender: Coroutine[Any, Any, None], receiver: Coroutine[Any, Any, None]
) -> None:
    tasks = [asyncio.create_task(sender), asyncio.create_task(receiver)]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def run(main: Coroutine[Any, Any, None]) -> None:
    try:
        asyncio.run(main)
    except KrispError as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(1)
    except ConnectionClosed as error:
        print(f"error: connection closed unexpectedly: {error}", file=sys.stderr)
        sys.exit(1)
    except OSError as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("stopped", file=sys.stderr)
        sys.exit(130)
