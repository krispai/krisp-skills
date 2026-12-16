from __future__ import annotations

import argparse
import asyncio

from websockets.asyncio.client import ClientConnection

from krisp_common import (
    CLIENT_METADATA,
    Frame,
    KrispError,
    PcmWavWriter,
    check_output_path,
    check_wav,
    describe_error_frame,
    is_error_frame,
    krisp_session,
    parse_frame,
    require_api_key,
    run,
    run_with_sender,
    stream_wav_frames,
)

FRAME_MS = 30
# Real-time pacing can make the cleaned output lag behind the last frame sent, so wait longer.
DRAIN_SECONDS = 2.0
MODEL_RATES = {"nc-tel": (8000, 16000), "nc-pro": (32000,)}


def build_hello(model: str, sample_rate: int, suppression_level: float) -> Frame:
    return {
        "model": model,
        "sample_rate": sample_rate,
        "suppression_level": suppression_level,
        "metadata": CLIENT_METADATA,
    }


def check_suppression_level(value: float) -> float:
    if not 0 <= value <= 100:
        raise KrispError("--suppression-level must be between 0 and 100.")
    return value


async def send_then_close(
    websocket: ClientConnection, path: str, sample_rate: int
) -> None:
    await stream_wav_frames(websocket, path, sample_rate, FRAME_MS)
    await asyncio.sleep(DRAIN_SECONDS)
    await websocket.close()


async def receive_cleaned(websocket: ClientConnection, wav: PcmWavWriter) -> None:
    async for message in websocket:
        if isinstance(message, bytes):
            wav.write(message)
            continue
        frame = parse_frame(message)
        if is_error_frame(frame):
            raise KrispError(describe_error_frame(frame))
        print(message)


async def clean(args: argparse.Namespace) -> None:
    require_api_key()
    level = check_suppression_level(args.suppression_level)
    sample_rate = check_wav(args.wav, MODEL_RATES[args.model])
    check_output_path(args.out)
    hello = build_hello(args.model, sample_rate, level)
    async with krisp_session("noise-cancellation", "nc", hello) as (websocket, _ready):
        with PcmWavWriter(args.out, sample_rate) as wav:
            await run_with_sender(
                send_then_close(websocket, args.wav, sample_rate),
                receive_cleaned(websocket, wav),
            )
    print(f"wrote {args.out}: {wav.seconds:.1f} s of cleaned audio at {sample_rate} Hz")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Remove background noise from a WAV with Krisp Noise Cancellation."
    )
    parser.add_argument(
        "wav",
        help="mono 16-bit PCM WAV: 8 or 16 kHz for nc-tel, 32 kHz for nc-pro",
    )
    parser.add_argument("--model", choices=tuple(MODEL_RATES), default="nc-tel")
    parser.add_argument("--suppression-level", type=float, default=100.0)
    parser.add_argument("--out", default="cleaned.wav")
    run(clean(parser.parse_args()))


if __name__ == "__main__":
    main()
