"""Normalize the two accepted scenes and join them in package order."""

import asyncio
import json
import math
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

LIMIT = 48 * 1024 * 1024


class AssemblyError(ValueError):
    pass


def join_scenes(first, second):
    with TemporaryDirectory(prefix="moroz-film-") as directory:
        root = Path(directory)
        target = root / "film.mp4"
        args = []
        filters = []
        try:
            for index, content in enumerate((first, second)):
                clip = root / f"scene-{index}.mp4"
                clip.write_bytes(content)
                info = json.loads(subprocess.check_output([
                    "ffprobe", "-v", "error", "-protocol_whitelist", "file",
                    "-show_entries", "stream=codec_type:format=duration",
                    "-of", "json", str(clip),
                ], timeout=15))
                seconds = float(info["format"]["duration"])
                if not math.isfinite(seconds) or not 0.3 < seconds < 90:
                    raise AssemblyError("Invalid scene duration")
                args.extend(["-protocol_whitelist", "file", "-threads", "2", "-i", str(clip)])
                fade = f"fade=t=out:st={seconds - .14:.3f}:d=0.14" if index == 0 else "fade=t=in:st=0:d=0.14"
                filters.append(
                    f"[{index}:v]scale=756:1344:force_original_aspect_ratio=increase,crop=756:1344,"
                    f"fps=24,setsar=1,format=yuv420p,setpts=PTS-STARTPTS,{fade}[v{index}]"
                )
                audio = (f"[{index}:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,apad"
                         if any(stream["codec_type"] == "audio" for stream in info["streams"])
                         else "anullsrc=r=48000:cl=stereo")
                filters.append(f"{audio},atrim=duration={seconds:.6f}[a{index}]")
            filters.append("[v0][a0][v1][a1]concat=n=2:v=1:a=1[video][audio]")
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", *args, "-filter_complex_threads", "2",
                "-filter_complex", ";".join(filters), "-map", "[video]", "-map", "[audio]",
                "-threads", "2", "-c:v", "libx264", "-preset", "fast", "-crf", "19",
                "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
                "-fs", str(LIMIT), str(target),
            ], capture_output=True, check=True, timeout=100)
            if not 0 < target.stat().st_size < LIMIT:
                raise AssemblyError("Invalid film size")
            return target.read_bytes()
        except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
            raise AssemblyError("Could not assemble the package film") from error


async def assemble_scene_video(first, second):
    return await asyncio.to_thread(join_scenes, first, second)
