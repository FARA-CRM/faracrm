"""Network-free provider responses used only in the rehearsal environment."""

import secrets
from pathlib import Path

import httpx


def respond(request):
    host = request.url.host
    path = request.url.path
    task = f"rehearsal-{secrets.token_hex(8)}"
    if host == "video-product.cdn.minimax.io":
        return httpx.Response(200, content=Path("/run/fara-video/rehearsal.mp4").read_bytes())
    if host == "api.minimax.io":
        if request.method == "POST" and path == "/v2/video_generation":
            return httpx.Response(200, json={"task_id": task})
        if path == "/v2/query/video_generation":
            return httpx.Response(200, json={"items": []})
        if path.startswith("/v2/query/video_generation/"):
            return httpx.Response(200, json={"task": {
                "status": "succeeded", "content": {"url": "https://video-product.cdn.minimax.io/rehearsal.mp4"},
            }})
    if host == "api-singapore.klingai.com":
        if path == "/rehearsal.mp4":
            return httpx.Response(200, content=Path("/run/fara-video/rehearsal.mp4").read_bytes())
        if request.method == "POST" and path in {"/text-to-video/kling-3.0", "/image-to-video/kling-3.0"}:
            return httpx.Response(200, json={"code": 0, "data": {"id": task}})
        if path == "/tasks":
            task_id = request.url.params.get("task_ids")
            return httpx.Response(200, json={"code": 0, "data": [{
                "id": task_id, "status": "succeed", "outputs": [
                    {"type": "video", "url": "https://api-singapore.klingai.com/rehearsal.mp4"},
                ],
            }] if task_id else []})
    return httpx.Response(404, json={"error": "Unsupported rehearsal request"})
