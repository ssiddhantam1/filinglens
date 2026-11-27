"""Narration audio: Google Chirp 3 HD with a key, otherwise Edge TTS or the Mac's `say`.

Every engine returns 48 kHz mono 16-bit samples. Each sentence is made once and kept.
"""

import asyncio
import base64
import hashlib
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

import httpx
import imageio_ffmpeg

from pipeline.config import BUILD, setting

RATE = 48_000
GAP = 0.25  # seconds between the sentences of one narration
VOICES = {
    "google": "en-US-Chirp3-HD-Charon",
    "edge": "en-US-AndrewNeural",
    "say": "Samantha",
}


def _decoded(path: Path) -> bytes:
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(path),
               "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"]  # fmt: skip
    return subprocess.run(command, check=True, capture_output=True).stdout


def _google(text: str, voice: str, folder: Path) -> bytes:
    reply = httpx.post(
        "https://texttospeech.googleapis.com/v1/text:synthesize",
        headers={"X-Goog-Api-Key": setting("GOOGLE_TTS_API_KEY")},  # never in the address
        json={
            "input": {"text": text},
            "voice": {"languageCode": voice[:5], "name": voice},
            "audioConfig": {
                "audioEncoding": "LINEAR16",
                "sampleRateHertz": RATE,
            },
        },
        timeout=60,
    )
    if reply.is_error:
        message = reply.json().get("error", {}).get("message", reply.reason_phrase)
        raise RuntimeError(f"Google Text-to-Speech refused ({reply.status_code}): {message}")
    path = folder / "voice.wav"
    path.write_bytes(base64.b64decode(reply.json()["audioContent"]))
    return _decoded(path)


def _edge(text: str, voice: str, folder: Path) -> bytes:
    import edge_tts

    path = folder / "voice.mp3"
    asyncio.run(edge_tts.Communicate(text, voice).save(str(path)))
    return _decoded(path)


def _say(text: str, voice: str, folder: Path) -> bytes:
    path = folder / "voice.aiff"
    subprocess.run(["say", "-v", voice, "-o", str(path), text], check=True)
    return _decoded(path)


ENGINES: dict[str, Callable[[str, str, Path], bytes]] = {
    "google": _google,
    "edge": _edge,
    "say": _say,
}


def narrator(sentences: list[str]) -> tuple[str, dict[str, bytes]]:
    """The audio of every sentence, all in one voice, and the engine that made it."""
    chosen = setting("DEMO_VOICE")
    if chosen:
        tries = [chosen]
    elif setting("GOOGLE_TTS_API_KEY"):
        tries = ["google"]  # a refusal is reported, not quietly replaced by another voice
    else:
        tries = ["edge", "say"]
    for engine in tries:
        try:
            return engine, {s: _spoken(engine, s) for s in sentences}
        except Exception as error:
            if engine == tries[-1]:
                raise
            print(f"{engine} narration failed ({error}); trying the next voice.")
    raise AssertionError("no voice")


def _spoken(engine: str, sentence: str) -> bytes:
    voice = setting("DEMO_VOICE_NAME") or VOICES[engine]
    digest = hashlib.sha256(f"{engine}|{voice}|{sentence}".encode()).hexdigest()[:24]
    kept = BUILD / "voice" / f"{digest}.pcm"
    if not kept.is_file():
        with tempfile.TemporaryDirectory() as folder:
            samples = ENGINES[engine](sentence, voice, Path(folder))
        if not samples:
            raise RuntimeError("no audio came back")
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(samples)
    return kept.read_bytes()


def sentences(line: str) -> list[str]:
    parts = line.replace("? ", "?\n").replace(". ", ".\n").split("\n")
    return [part.strip() for part in parts if part.strip()]


def seconds(samples: bytes) -> float:
    return len(samples) / 2 / RATE


def spoken_seconds(line: str, audio: dict[str, bytes]) -> float:
    """How long a line of narration takes, with the gaps between its sentences."""
    said = sentences(line)
    return sum(seconds(audio[s]) for s in said) + GAP * (len(said) - 1)
