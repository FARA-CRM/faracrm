import asyncio

import httpx
import pytest

from backend.base.crm.video_kling.provider import Kling
from backend.base.crm.video_minimax.provider import MiniMax


@pytest.mark.unit
@pytest.mark.parametrize("provider_type", [MiniMax, Kling])
def test_video_provider_submit_and_poll_without_external_network(provider_type):
    async def scenario():
        provider = provider_type({"api_key": "test-key", "access_key": "test-ak", "secret_key": "test-sk"})

        def responder(request):
            assert request.headers["Authorization"].startswith("Bearer ")
            if provider_type is MiniMax:
                if request.method == "POST":
                    assert request.url.path == "/v2/video_generation"
                    assert b"first_frame" in request.content
                    return httpx.Response(200, json={"task_id": "job-1"})
                assert request.url.path == "/v2/query/video_generation/job-1"
                return httpx.Response(200, json={"task": {"status": "succeeded", "content": {"url": "https://cdn.example/video.mp4"}}})
            if request.method == "POST":
                assert request.url.path == "/image-to-video/kling-3.0"
                assert b"first_frame" in request.content
                return httpx.Response(200, json={"code": 0, "data": {"id": "job-1"}})
            assert request.url.params["task_ids"] == "job-1"
            return httpx.Response(200, json={"code": 0, "data": [{"id": "job-1", "status": "succeed", "outputs": [{"type": "video", "url": "https://cdn.example/video.mp4"}]}]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(responder)) as client:
            model = provider.models[0]
            task = await provider.submit(
                client, "A paper boat", ("image/png", b"frame"), "request-1",
                model_id=model.id, options=model.options("image", {}),
            )
            assert task == "job-1"
            result = await provider.poll(client, task)
            assert result.state == "done"
            assert result.url == "https://cdn.example/video.mp4"

    asyncio.run(scenario())
