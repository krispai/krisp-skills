from __future__ import annotations

import argparse
import asyncio

from websockets.asyncio.client import ClientConnection

from krisp_common import (
    CLIENT_METADATA,
    SAMPLE_RATE,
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
    stream_silence,
    stream_wav,
)

VT_OUTPUT_SAMPLE_RATE = 16000
DRAIN_SECONDS = 5.0
# Final transcripts and translations arrive once the speaker stops; see reference/voice-translation.md.
TRAILING_SILENCE_SECONDS = 2.0
VOICES = ("female", "male")


def build_hello(source: str, target: str, voice: str) -> Frame:
    return {
        "config": {
            "audio": {
                "format": "pcm_s16le",
                "sample_rate": SAMPLE_RATE,
                "channels": 1,
            },
            "source_language": source,
            "target_language": target,
            "voice": voice,
            "transcript": {"interim": False, "final": True, "translate": True},
        },
        "metadata": CLIENT_METADATA,
    }


def check_language(code: str) -> str:
    if "-" not in code:
        raise KrispError(f"{code!r}: use a BCP-47 code with a region, such as en-US.")
    return code


async def send_then_close(websocket: ClientConnection, path: str) -> None:
    await stream_wav(websocket, path)
    await stream_silence(websocket, TRAILING_SILENCE_SECONDS)
    await asyncio.sleep(DRAIN_SECONDS)
    await websocket.close()


def print_text_event(frame: Frame, source: str, target: str) -> None:
    for key, language in (("transcript", source), ("translate", target)):
        event = frame.get(key)
        if isinstance(event, dict) and event.get("final"):
            print(f"[{language}] {event.get('text', '')}")


async def receive_translation(
    websocket: ClientConnection, wav: PcmWavWriter, source: str, target: str
) -> None:
    async for message in websocket:
        if isinstance(message, bytes):
            wav.write(message)
            continue
        frame = parse_frame(message)
        if is_error_frame(frame):
            raise KrispError(describe_error_frame(frame))
        print_text_event(frame, source, target)


async def translate(args: argparse.Namespace) -> None:
    require_api_key()
    check_wav(args.wav)
    check_output_path(args.out)
    source, target = check_language(args.source), check_language(args.target)
    hello = build_hello(source, target, args.voice)
    async with krisp_session("vt", "vt", hello) as (websocket, _ready):
        with PcmWavWriter(args.out, VT_OUTPUT_SAMPLE_RATE) as wav:
            await run_with_sender(
                send_then_close(websocket, args.wav),
                receive_translation(websocket, wav, source, target),
            )
    print(f"wrote {args.out}: {wav.seconds:.1f} s of translated audio")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Translate a 16 kHz mono WAV with Krisp Voice Translation."
    )
    parser.add_argument("wav", help="16 kHz, mono, 16-bit PCM WAV file")
    parser.add_argument("--source", default="en-US", help="BCP-47 source language")
    parser.add_argument("--target", default="es-ES", help="BCP-47 target language")
    parser.add_argument("--voice", choices=VOICES, default="female")
    parser.add_argument("--out", default="translated.wav")
    run(translate(parser.parse_args()))


if __name__ == "__main__":
    main()
