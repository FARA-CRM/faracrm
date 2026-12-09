"""Kling Open Platform video adapter."""

from base64 import b64encode, urlsafe_b64encode
import hashlib
import hmac
import json
import time

from ..video_generation.provider import ProviderError, VideoModel, VideoParameter, request_json, video_result


def jwt_segment(data: bytes) -> bytes:
    return urlsafe_b64encode(data).rstrip(b"=")


class Kling:
    base = "https://api-singapore.klingai.com"
    models = (VideoModel("kling-3.0", "Kling 3.0", (
        VideoParameter("duration", 5, tuple(range(3, 16))),
        VideoParameter("resolution", "720p", ("720p", "1080p")),
        VideoParameter("ratio", "16:9", ("16:9", "9:16", "1:1"), ("text",)),
        VideoParameter("audio", False, (False, True)),
    )),)
    download_domains = ("klingai.com", "kwaicdn.com", "kspkg.com")

    def __init__(self, credentials):
        self.access_key = credentials["access_key"]
        self.secret_key = credentials["secret_key"]

    def token(self):
        now = int(time.time())
        payload = json.dumps({"iss": self.access_key, "exp": now + 300, "nbf": now - 5}).encode()
        header = jwt_segment(b'{"alg":"HS256","typ":"JWT"}')
        message = b".".join((header, jwt_segment(payload)))
        signature = hmac.new(self.secret_key.encode(), message, hashlib.sha256).digest()
        return b".".join((message, jwt_segment(signature))).decode()

    async def call(self, client, method, path, **kwargs):
        body = await request_json(client, method, self.base + path, self.token(), **kwargs)
        if body.get("code") not in (0, "0"):
            raise ProviderError("Kling rejected the request")
        return body.get("data")

    async def check(self, client):
        # A lookup for a fictional external ID exercises auth without submitting a job.
        await self.call(client, "GET", "/tasks", params={"external_task_ids": "fara-connection-check"})

    async def submit(self, client, prompt, frame, request_id, *, model_id, options):
        settings = {
            "duration": options["duration"],
            "resolution": options["resolution"],
            "audio": "native" if options["audio"] else "off",
            "multi_shot": False,
        }
        payload = {"settings": settings, "options": {"external_task_id": request_id}}
        if frame:
            payload["contents"] = [
                {"type": "prompt", "text": prompt},
                {"type": "first_frame", "url": b64encode(frame[1]).decode("ascii")},
            ]
            path = "/image-to-video/"
        else:
            settings["aspect_ratio"] = options["ratio"]
            payload["prompt"] = prompt
            path = "/text-to-video/"
        task = await self.call(client, "POST", path + model_id, json=payload)
        task_id = (task or {}).get("id")
        if not isinstance(task_id, str) or not task_id:
            raise ProviderError("Kling did not return a task ID")
        return task_id

    async def poll(self, client, task_id):
        records = await self.call(client, "GET", "/tasks", params={"task_ids": task_id})
        if not isinstance(records, list):
            raise ProviderError("Kling did not return task records")
        task = next((row for row in records if row.get("id") == task_id), None)
        if task is None:
            raise ProviderError("Kling did not return the requested task")
        url = next((item.get("url") for item in (task.get("outputs") or []) if item.get("type") == "video"), None)
        return video_result(task.get("status"), url)
