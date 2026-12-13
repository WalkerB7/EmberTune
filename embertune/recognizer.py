"""Track recognition via Shazam.

A single excerpt easily lands on an intro, a remix part or a wrong match, so
several excerpts from different parts of the track are recognized and the
most frequent answer wins. Recognition stops as soon as two excerpts agree.
"""
import asyncio
import contextlib
import tempfile
from collections import Counter
from pathlib import Path

import aiohttp
from aiohttp_retry import ExponentialRetry
from mutagen.mp3 import MP3
from shazamio import HTTPClient, RateLimited, Shazam
from shazamio_core import Recognizer

from . import tools
from .formatter import UNKNOWN_ALBUM

EXCERPT_SECONDS = 12  # the window Shazam's own clients send
EXCERPT_POSITIONS = (0.5, 0.3, 0.7, 0.2, 0.8)  # fractions of the track, best guesses first
GIVE_UP_AFTER_MISSES = 3
REQUEST_SPACING_SECONDS = 1
RATE_LIMIT_PAUSE_SECONDS = 45


class ShazamUnavailable(Exception):
    """Shazam couldn't be reached or keeps refusing requests (rate limit)."""


@contextlib.asynccontextmanager
async def open_session():
    # shazamio's default retries a refused request up to 20 times with growing
    # pauses (minutes per request). Fail fast instead and handle the rate
    # limit in recognize(), where one pause covers the whole track.
    retry = ExponentialRetry(attempts=3, max_timeout=10, statuses={500, 502, 503, 504})
    async with HTTPClient(retry_options=retry) as http_client:
        yield Shazam(http_client=http_client)


async def recognize(shazam: Shazam, file_path: Path) -> dict | None:
    """Return {"title", "artist", "album", "confidence"}, or None if Shazam
    doesn't know the track. Raises ShazamUnavailable on network trouble."""
    starts = _excerpt_starts(MP3(file_path).info.length)
    matches, misses, failures = [], 0, 0

    for attempt, start in enumerate(starts):
        if attempt:
            await asyncio.sleep(REQUEST_SPACING_SECONDS)
        excerpt = await asyncio.to_thread(_cut_excerpt, file_path, start)
        try:
            match = await _recognize_excerpt(shazam, excerpt)
        except (aiohttp.ClientError, asyncio.TimeoutError):
            failures += 1
            continue

        if match is None:
            misses += 1
            if not matches and misses >= GIVE_UP_AFTER_MISSES:
                break
            continue
        matches.append(match)
        if Counter(_vote_key(item) for item in matches).most_common(1)[0][1] >= 2:
            break

    if not matches:
        if failures and not misses:
            raise ShazamUnavailable("Shazam is unreachable, check the internet connection.")
        return None

    # A single unconfirmed match (incl. short tracks with one excerpt) is often
    # a false positive, so only agreeing excerpts count as "high".
    winning_key, votes = Counter(_vote_key(item) for item in matches).most_common(1)[0]
    winner = next(item for item in matches if _vote_key(item) == winning_key)
    return {**winner, "confidence": "high" if votes >= 2 else "low"}


def _excerpt_starts(duration_seconds: float) -> list[float]:
    if duration_seconds <= 2 * EXCERPT_SECONDS:
        return [0.0]
    latest_start = duration_seconds - EXCERPT_SECONDS
    return [min(latest_start, duration_seconds * position) for position in EXCERPT_POSITIONS]


async def check_setup() -> str:
    """Self-test: cut an excerpt of a generated tone and fingerprint it locally
    (exercises ffmpeg + shazamio_core without contacting Shazam)."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        sample = Path(folder) / "tone.mp3"
        tools.run(tools.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=30", str(sample))
        excerpt = _cut_excerpt(sample, _excerpt_starts(MP3(sample).info.length)[0])
    await Recognizer().recognize_bytes(excerpt)
    return f"{len(excerpt)} byte excerpt fingerprinted"


def _cut_excerpt(file_path: Path, start_seconds: float) -> bytes:
    """Decode a short excerpt to 16 kHz mono WAV in memory (what Shazam
    fingerprints anyway) - no temp files, constant memory for long mixes."""
    wav = bytearray(tools.run(
        tools.FFMPEG, "-v", "error",
        "-ss", f"{start_seconds:.1f}", "-t", str(EXCERPT_SECONDS), "-i", str(file_path),
        "-ac", "1", "-ar", "16000", "-f", "wav", "pipe:1",
    ))
    # Written to a pipe, ffmpeg can't go back and fill in the WAV header's
    # sizes; set them here, or the decoder treats the data as truncated.
    data_chunk = wav.find(b"data", 12)
    if wav[:4] != b"RIFF" or data_chunk < 0:
        raise ValueError("ffmpeg didn't produce a WAV excerpt")
    wav[4:8] = (len(wav) - 8).to_bytes(4, "little")
    wav[data_chunk + 4:data_chunk + 8] = (len(wav) - data_chunk - 8).to_bytes(4, "little")
    return bytes(wav)


async def _recognize_excerpt(shazam: Shazam, excerpt: bytes) -> dict | None:
    try:
        response = await shazam.recognize(excerpt)
    except RateLimited:
        await asyncio.sleep(RATE_LIMIT_PAUSE_SECONDS)
        try:
            response = await shazam.recognize(excerpt)
        except RateLimited as error:
            raise ShazamUnavailable("Shazam is limiting requests, try again in a few minutes.") from error

    track = response.get("track")
    if not track:
        return None
    return {"title": track.get("title") or "", "artist": track.get("subtitle") or "", "album": _album(track)}


def _album(track: dict) -> str:
    for section in track.get("sections", []):
        if section.get("type") == "SONG":
            for item in section.get("metadata", []):
                if item.get("title") == "Album":
                    return item.get("text") or UNKNOWN_ALBUM
    return UNKNOWN_ALBUM


def _vote_key(match: dict) -> tuple[str, str]:
    return match["title"].strip().lower(), match["artist"].strip().lower()
