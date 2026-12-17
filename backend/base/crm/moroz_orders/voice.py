"""Fish Audio synthesis and validation for order voice takes."""

import asyncio
import math
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.base.crm.video_generation.provider import ProviderError
from backend.base.crm.video_generation.service import http_client

MAX_AUDIO = 8 * 1024 * 1024


def probe_duration(data):
    with TemporaryDirectory(prefix="moroz-voice-") as directory:
        path = Path(directory) / "voice.mp3"
        path.write_bytes(data)
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-f", "mp3", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, check=True, text=True, timeout=15,
        )
        duration = float(probe.stdout.strip())
    if not math.isfinite(duration) or not 1 <= duration <= 15:
        raise ProviderError("Voice take must be between 1 and 15 seconds")


def voice_key():
    if os.getenv("FARA_VIDEO_REHEARSAL") == "1":
        return "rehearsal-only"
    return os.getenv("FARA_MOROZ_FISH_API_KEY", "").strip()


async def synthesize(text, *, model, reference, key):
    async with http_client() as client:
        async with client.stream(
            "POST", "https://api.fish.audio/v1/tts",
            headers={"Authorization": f"Bearer {key}", "model": model, "Accept": "audio/mpeg"},
            json={"text": text, "reference_id": reference, "format": "mp3"}, timeout=90,
        ) as response:
            response.raise_for_status()
            data = bytearray()
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data) > MAX_AUDIO:
                    raise ProviderError("Voice take is too large")
    if len(data) < 4 or not (data.startswith(b"ID3") or data[0] == 255 and data[1] & 224 == 224):
        raise ProviderError("Fish Audio did not return MP3")
    await asyncio.to_thread(probe_duration, bytes(data))
    return bytes(data)
