import asyncio
import logging
from pathlib import Path
from tempfile import TemporaryDirectory

logger = logging.getLogger(__name__)

VIDEO_NOTE_SECONDS = 60
RECORDING_MAX_BYTES = 32 * 1024 * 1024
ALLOWED_FORMATS = "matroska,webm,mov,mp4,m4a,3gp,3g2,mj2,ogg,mp3,wav"


async def encode_recording(content: bytes, *, video: bool) -> bytes:
    """Prepare a Telegram voice recording or a square video note."""
    if len(content) > RECORDING_MAX_BYTES:
        raise ValueError("Chat recording exceeds 32 MiB")

    with TemporaryDirectory(prefix="fara-recording-") as directory:
        source = Path(directory) / "recording"
        await asyncio.to_thread(source.write_bytes, content)

        if video:
            output = source.with_suffix(".mp4")
            encoding = (
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
                "-vf",
                "crop=min(iw\\,ih):min(iw\\,ih),scale=640:640,setsar=1",
                "-t",
                str(VIDEO_NOTE_SECONDS),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-preset",
                "fast",
                "-r",
                "30",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
            )
        else:
            output = source.with_suffix(".ogg")
            encoding = (
                "-map",
                "0:a:0",
                "-c:a",
                "libopus",
                "-b:a",
                "48k",
                "-ac",
                "1",
            )

        process = await asyncio.create_subprocess_exec(
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-threads",
            "2",
            "-filter_threads",
            "1",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            ALLOWED_FORMATS,
            "-i",
            str(source),
            *encoding,
            "-threads",
            "2",
            str(output),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )

        try:
            _, stderr = await asyncio.wait_for(
                process.communicate(), timeout=45
            )
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            raise TimeoutError("FFmpeg encoding timed out after 45 seconds")
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()

        if process.returncode != 0:
            err_msg = stderr.decode("utf-8", errors="replace").strip()
            logger.error(
                "FFmpeg encoding failed (code %s): %s",
                process.returncode,
                err_msg,
            )
            raise ValueError(f"Could not encode chat recording: {err_msg}")

        return await asyncio.to_thread(output.read_bytes)
