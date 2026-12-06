"""Transport and result types shared by the video providers."""

from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx


class ProviderError(Exception):
    """A provider rejected the request or returned an unusable reply."""


@dataclass(frozen=True)
class VideoResult:
    state: str
    url: str | None = None


def video_result(status, url) -> VideoResult:
    state = str(status).lower()
    if state in {"succeeded", "succeed", "success", "completed"}:
        if not isinstance(url, str) or not url:
            raise ProviderError("Provider did not return a video URL")
        return VideoResult("done", url)
    if state in {"failed", "error", "cancelled", "canceled", "fail"}:
        return VideoResult("failed")
    if state in {"pending", "preparing", "processing", "queued", "submitted", "running", "in_progress", "inprogress"}:
        return VideoResult("running")
    raise ProviderError("Unrecognized task status")


async def request_json(client: httpx.AsyncClient, method, url, token, **kwargs):
    response = await client.request(method, url, headers={"Authorization": f"Bearer {token}"}, **kwargs)
    response.raise_for_status()
    value = response.json()
    if not isinstance(value, dict):
        raise ProviderError("Unexpected provider response")
    return value


async def download_video(client: httpx.AsyncClient, url: str, domains: tuple[str, ...]) -> bytes:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if (
        parsed.scheme != "https"
        or parsed.port not in (None, 443)
        or parsed.username is not None
        or not any(host == domain or host.endswith("." + domain) for domain in domains)
    ):
        raise ProviderError("Unexpected video download host")
    limit = 64 * 1024 * 1024
    async with client.stream("GET", url, follow_redirects=False) as response:
        response.raise_for_status()
        data = bytearray()
        async for part in response.aiter_bytes():
            if len(data) + len(part) > limit:
                raise ProviderError("Video exceeds the download limit")
            data.extend(part)
    if data[4:8] != b"ftyp":
        raise ProviderError("Download is not an MP4 file")
    return bytes(data)
