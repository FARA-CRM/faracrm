import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

VIDEO_NOTE_SECONDS = 60
RECORDING_MAX_BYTES = 32 * 1024 * 1024


async def encode_recording(content: bytes, *, video: bool, mp3: bool = False) -> bytes:
    """Prepare a Telegram voice recording or a square video for either bot."""
    if len(content) > RECORDING_MAX_BYTES:
        raise ValueError("Chat recording exceeds 32 MiB")

    with TemporaryDirectory(prefix="fara-recording-") as directory:
        source = Path(directory) / "recording"
        source.write_bytes(content)
        if video:
            output = source.with_suffix(".mp4")
            encoding = (
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
                "-vf",
                "crop=min(iw\\,ih):min(iw\\,ih),scale=384:384,setsar=1",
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
                "-movflags",
                "+faststart",
            )
        elif mp3:
            output = source.with_suffix(".mp3")
            encoding = ("-map", "0:a:0", "-c:a", "libmp3lame", "-ac", "1")
        else:
            output = source.with_suffix(".ogg")
            encoding = ("-map", "0:a:0", "-c:a", "libopus", "-ac", "1")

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
            "matroska,webm,mov,mp4,m4a,3gp,3g2,mj2,ogg,wav,mp3",
            "-i",
            str(source),
            *encoding,
            "-threads",
            "2",
            str(output),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            await asyncio.wait_for(process.wait(), timeout=45)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode:
            raise ValueError("Could not encode chat recording")
        return output.read_bytes()
