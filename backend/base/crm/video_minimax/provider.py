"""MiniMax Open Platform video adapter."""

from base64 import b64decode, b64encode
from urllib.parse import quote

from ..video_generation.provider import InlineImage, ProviderError, VideoModel, VideoParameter, balance_number, request_json, video_result


def minimax_model(identifier, label, resolutions):
    return VideoModel(identifier, label, (
        VideoParameter("duration", 6, tuple(range(4, 16))),
        VideoParameter("resolution", "768P", resolutions),
        VideoParameter("ratio", "16:9", ("16:9", "9:16", "1:1", "4:3", "3:4", "21:9"), ("text",)),
        VideoParameter("audio", False, (False, True)),
    ))


class MiniMax:
    base = "https://api.minimax.io"
    models = (
        minimax_model("MiniMax-H3", "MiniMax H3", ("480P", "768P", "2K")),
        minimax_model("MiniMax-H3-Highspeed", "MiniMax H3 Highspeed", ("480P", "768P")),
        VideoModel("image-01", "MiniMax Image-01", (
            VideoParameter("ratio", "1:1", ("1:1", "16:9", "9:16", "4:3", "3:4")),
        ), inputs=("text",), generation_type="image"),
    )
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

    async def balance(self, client):
        if self.api_key.startswith("sk-cp-"):
            body = await self.call(client, "GET", "/v1/token_plan/remains")
            records = body.get("model_remains")
            if not isinstance(records, list):
                raise ProviderError("MiniMax did not return plan quotas")
            items = []
            for item in records:
                if not isinstance(item, dict):
                    continue
                for period in ("current_interval", "current_weekly"):
                    remaining = balance_number(item.get(f"{period}_remaining_percent"))
                    if remaining is not None and 0 <= remaining <= 100:
                        items.append({"label": str(item.get("model_name") or "M Plan")[:110],
                                      "period": period, "remaining": remaining, "total": 100, "unit": "%"})
                        continue
                    total = balance_number(item.get(f"{period}_total_count"))
                    count = balance_number(item.get(f"{period}_usage_count"))
                    if total and count is not None and 0 <= count <= total:
                        items.append({"label": str(item.get("model_name") or "M Plan")[:110],
                                      "period": period, "remaining": count, "total": total})
            return items
        body = await self.call(client, "GET", "/account/query_balance")
        currency = str(body.get("currency") or "").upper()
        unit = currency if currency in {"USD", "CNY"} else ""
        if balance_number(body.get("available_amount")) is None:
            raise ProviderError("MiniMax did not return a balance")
        items = []
        for field in ("available_amount", "cash_balance", "voucher_balance", "credit_balance", "owed_amount"):
            value = balance_number(body.get(field))
            if value is not None and (field == "available_amount" or value != 0):
                items.append({"key": field, "remaining": value, "unit": unit})
        return items

    async def submit(self, client, prompt, frame, request_id, *, model_id, options, reference_audio=None):
        if model_id == "image-01":
            body = await self.call(client, "POST", "/v1/image_generation", json={
                "model": model_id, "prompt": prompt, "aspect_ratio": options["ratio"],
                "response_format": "base64", "n": 1,
            })
            images = (body.get("data") or {}).get("image_base64") or []
            if not isinstance(images, list) or not images or not isinstance(images[0], str):
                raise ProviderError("MiniMax did not return an image")
            task_id = body.get("id")
            return InlineImage(b64decode(images[0], validate=True), str(task_id) if task_id is not None else None)
        content = [{"type": "text", "text": prompt}]
        if frame:
            mime, raw = frame
            content.append({
                "type": "image_url",
                "role": "reference_image" if reference_audio is not None else "first_frame",
                "image_url": {"url": f"data:{mime};base64,{b64encode(raw).decode('ascii')}"},
            })
        if reference_audio is not None:
            encoded = b64encode(reference_audio).decode("ascii")
            content.append({
                "type": "audio_url", "role": "reference_audio",
                "audio_url": {"url": f"data:audio/mp3;base64,{encoded}"},
            })
        body = await self.call(client, "POST", "/v2/video_generation", json={
            "model": model_id,
            "content": content,
            "duration": options["duration"],
            "resolution": options["resolution"],
            "ratio": "adaptive" if frame and reference_audio is None else options.get("ratio", "9:16"),
            "generate_audio": options["audio"],
        })
        task_id = body.get("task_id")
        if not isinstance(task_id, str) or not task_id:
            raise ProviderError("MiniMax did not return a task ID")
        return task_id

    async def poll(self, client, task_id):
        body = await self.call(client, "GET", "/v2/query/video_generation/" + quote(task_id, safe=""))
        task = body.get("task") or {}
        return video_result(task.get("status"), (task.get("content") or {}).get("url"))
