"""Transport and result types shared by the video providers."""

from dataclasses import dataclass
from io import BytesIO
from math import isfinite
from PIL import Image
from typing import ClassVar, Protocol
from urllib.parse import urlsplit

import httpx


class ProviderError(Exception):
    """A provider rejected the request or returned an unusable reply."""


Scalar = str | int | bool


def balance_number(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if isfinite(number) else None


@dataclass(frozen=True)
class VideoParameter:
    key: str
    default: Scalar
    choices: tuple[Scalar, ...]
    inputs: tuple[str, ...] = ("text", "image")


@dataclass(frozen=True)
class VideoModel:
    id: str
    label: str
    parameters: tuple[VideoParameter, ...]
    inputs: tuple[str, ...] = ("text", "image")

    generation_type: str = "video"

    def options(self, mode: str, supplied: dict[str, Scalar]) -> dict[str, Scalar]:
        if mode not in self.inputs:
            raise ProviderError("Unsupported input mode")
        allowed = {param.key: param for param in self.parameters if mode in param.inputs}
        if supplied.keys() - allowed.keys():
            raise ProviderError("Unsupported model parameter")
        result = {}
        for key, param in allowed.items():
            value = supplied.get(key, param.default)
            if not any(type(value) is type(choice) and value == choice for choice in param.choices):
                raise ProviderError(f"Invalid parameter: {key}")
            result[key] = value
        return result


@dataclass(frozen=True)
class VideoResult:
    state: str
    url: str | None = None


@dataclass(frozen=True)
class InlineImage:
    content: bytes
    task_id: str | None = None


class VideoProvider(Protocol):
    models: ClassVar[tuple[VideoModel, ...]]
    download_domains: ClassVar[tuple[str, ...]]

    def __init__(self, credentials: dict[str, str]): ...

    async def check(self, client: httpx.AsyncClient) -> None: ...

    async def submit(
        self, client: httpx.AsyncClient, prompt: str, frame: tuple[str, bytes] | None,
        request_id: str, *, model_id: str, options: dict[str, Scalar],
    ) -> str | InlineImage: ...

    async def poll(self, client: httpx.AsyncClient, task_id: str) -> VideoResult: ...


@dataclass(frozen=True)
class VideoConnector:
    id: str
    label: str
    settings_model: str
    adapter: type[VideoProvider]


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


def image_file(data: bytes) -> tuple[str, str]:
    formats = {"PNG": ("generation.png", "image/png"), "JPEG": ("generation.jpg", "image/jpeg")}
    if not 0 < len(data) <= 16 * 1024 * 1024:
        raise ProviderError("Invalid image size")
    with Image.open(BytesIO(data), formats=list(formats)) as image:
        if image.width * image.height > 32_000_000:
            raise ProviderError("Invalid image dimensions")
        result = formats[image.format]
        image.verify()
    return result


async def download_result(client: httpx.AsyncClient, url: str, domains: tuple[str, ...], limit: int) -> bytes:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if (
        parsed.scheme != "https"
        or parsed.port not in (None, 443)
        or parsed.username is not None
        or not any(host == domain or host.endswith("." + domain) for domain in domains)
    ):
        raise ProviderError("Unexpected video download host")
    async with client.stream("GET", url, follow_redirects=False) as response:
        response.raise_for_status()
        data = bytearray()
        async for part in response.aiter_bytes():
            if len(data) + len(part) > limit:
                raise ProviderError("Video exceeds the download limit")
            data.extend(part)
    return bytes(data)


async def download_video(client: httpx.AsyncClient, url: str, domains: tuple[str, ...]) -> bytes:
    data = await download_result(client, url, domains, 64 * 1024 * 1024)
    if data[4:8] != b"ftyp":
        raise ProviderError("Download is not an MP4 file")
    return bytes(data)
