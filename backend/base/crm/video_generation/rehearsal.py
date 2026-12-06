"""Network-free provider responses used only in the rehearsal environment."""

import json
import secrets
import subprocess
from functools import lru_cache
from base64 import b64encode
from pathlib import Path

import httpx


@lru_cache(maxsize=1)
def fixture_mp3():
    return subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
        "-f", "mp3", "pipe:1",
    ], timeout=15)


def respond(request):
    host = request.url.host
    path = request.url.path
    task = f"rehearsal-{secrets.token_hex(8)}"
    if host == "video-product.cdn.minimax.io":
        return httpx.Response(200, content=Path("/run/fara-video/rehearsal.mp4").read_bytes())
    if host == "api.fish.audio" and request.method == "POST" and path == "/v1/tts":
        return httpx.Response(200, content=fixture_mp3(), headers={"Content-Type": "audio/mpeg"})
    if host == "api.minimax.io":
        if request.method == "GET" and path == "/account/query_balance":
            return httpx.Response(200, json={"available_amount": 12.5, "currency": "USD"})
        if request.method == "GET" and path == "/v1/token_plan/remains":
            return httpx.Response(200, json={"model_remains": [
                {"model_name": "M Plan", "current_interval_remaining_percent": 75},
            ]})
        if request.method == "POST" and path == "/v1/image_generation":
            image = b64encode(Path("/run/fara-video/rehearsal.png").read_bytes()).decode("ascii")
            return httpx.Response(200, json={"id": task, "data": {"image_base64": [image]}})
        if request.method == "POST" and path == "/v2/video_generation":
            payload = json.loads(request.content)
            content = payload.get("content", [])
            if any(row.get("text") == "Fixture with approved frame and voice" for row in content):
                roles = {row.get("role") for row in content}
                if not {"reference_image", "reference_audio"} <= roles or not payload.get("generate_audio"):
                    return httpx.Response(422, json={"base_resp": {"status_code": 422}})
            return httpx.Response(200, json={"task_id": task})
        if path == "/v2/query/video_generation":
            return httpx.Response(200, json={"items": []})
        if path.startswith("/v2/query/video_generation/"):
            return httpx.Response(200, json={"task": {
                "status": "succeeded", "content": {"url": "https://video-product.cdn.minimax.io/rehearsal.mp4"},
            }})
    if host == "api-singapore.klingai.com":
        if request.method == "POST" and path == "/v1/images/generations":
            return httpx.Response(200, json={"code": 0, "data": {"task_id": task}})
        if path.startswith("/v1/images/generations/"):
            return httpx.Response(200, json={"code": 0, "data": {
                "task_id": path.rsplit("/", 1)[1], "task_status": "succeed",
                "task_result": {"images": [{"url": "https://api-singapore.klingai.com/rehearsal.png"}]},
            }})
        if path == "/rehearsal.png":
            return httpx.Response(200, content=Path("/run/fara-video/rehearsal.png").read_bytes())
        if path == "/rehearsal.mp4":
            return httpx.Response(200, content=Path("/run/fara-video/rehearsal.mp4").read_bytes())
        if request.method == "POST" and path in {"/text-to-video/kling-3.0", "/image-to-video/kling-3.0"}:
            return httpx.Response(200, json={"code": 0, "data": {"id": task}})
        if request.method == "GET" and path == "/account/costs":
            return httpx.Response(200, json={"code": 0, "data": {"resource_pack_subscribe_infos": [
                {"resource_pack_name": "Kling", "status": "online", "remaining_quantity": 120},
            ]}})
        if path == "/tasks":
            task_id = request.url.params.get("task_ids")
            return httpx.Response(200, json={"code": 0, "data": [{
                "id": task_id, "status": "succeed", "outputs": [
                    {"type": "video", "url": "https://api-singapore.klingai.com/rehearsal.mp4"},
                ],
            }] if task_id else []})
    return httpx.Response(404, json={"error": "Unsupported rehearsal request"})
