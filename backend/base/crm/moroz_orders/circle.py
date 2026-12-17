"""Prepare the square version of an accepted video without changing the source."""

import asyncio
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

SIDE = 640
MAX_RUNTIME = 90
MAX_RESULT = 50 * 1024 * 1024


class CircleError(ValueError):
    pass


def render_square(content, *, include_floor=False):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise CircleError("FFmpeg is missing")
    offset = 0.58 if include_floor else 0.34
    with TemporaryDirectory(prefix="moroz-square-") as directory:
        source = Path(directory) / "source.mp4"
        target = Path(directory) / "square.mp4"
        source.write_bytes(content)
        try:
            subprocess.run(
                [ffmpeg, "-nostdin", "-loglevel", "error", "-protocol_whitelist", "file",
                 "-threads", "2", "-i", str(source), "-map", "0:v:0", "-map", "0:a:0?",
                 "-t", "59.9", "-vf",
                 f"crop='min(iw,ih)':'min(iw,ih)':(iw-ow)/2:(ih-oh)*{offset},scale={SIDE}:{SIDE}:flags=lanczos,setsar=1",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast", "-crf", "20",
                 "-threads", "2", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
                 "-fs", str(MAX_RESULT), str(target)],
                check=True, capture_output=True, timeout=MAX_RUNTIME,
            )
            if not 0 < target.stat().st_size < MAX_RESULT:
                raise CircleError("Square video has invalid size")
            return target.read_bytes()
        except (OSError, subprocess.SubprocessError) as error:
            raise CircleError("Could not prepare square video") from error


async def prepare_square(content, *, include_floor=False):
    return await asyncio.to_thread(render_square, content, include_floor=include_floor)
