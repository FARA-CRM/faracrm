"""MiniMax Open Platform video adapter."""

from base64 import b64encode
from urllib.parse import quote

from ..video_generation.provider import ProviderError, request_json, video_result


class MiniMax:
    base = "https://api.minimax.io"
    model = "MiniMax-H3"
    download_domains = ("minimax.io", "minimaxi.com", "hailuoai.video", "minimax-cdn.com")

    def __init__(self, credentials):
        self.api_key = credentials["api_key"]

    async def call(self, client, method, path, **kwargs):
        body = await request_json(client, method, self.base + path, self.api_key, **kwargs)
        base = body.get("base_resp", {})
        if base.get("status_code", 0) not in (0, "0"):
            raise ProviderError("MiniMax rejected the request")
        return body

    async def check(self, client):
        await self.call(client, "GET", "/v2/query/video_generation", params={"page_num": 1, "page_size": 1})

    async def submit(self, client, prompt, frame, request_id):
        content = [{"type": "text", "text": prompt}]
        if frame:
            mime, raw = frame
            content.append({
                "type": "image_url",
                "role": "first_frame",
                "image_url": {"url": f"data:{mime};base64,{b64encode(raw).decode('ascii')}"},
            })
        body = await self.call(client, "POST", "/v2/video_generation", json={
            "model": self.model,
            "content": content,
            "duration": 6,
            "resolution": "768P",
            "ratio": "adaptive" if frame else "16:9",
            "generate_audio": False,
        })
        task_id = body.get("task_id")
        if not isinstance(task_id, str) or not task_id:
            raise ProviderError("MiniMax did not return a task ID")
        return task_id

    async def poll(self, client, task_id):
        body = await self.call(client, "GET", "/v2/query/video_generation/" + quote(task_id, safe=""))
        task = body.get("task") or {}
        return video_result(task.get("status"), (task.get("content") or {}).get("url"))
