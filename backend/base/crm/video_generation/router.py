"""Common private endpoints included independently by each provider app."""

import base64
import binascii
from datetime import datetime, timezone
from io import BytesIO
import os
from typing import Annotated, Literal
from uuid import UUID

import httpx
from asyncpg import UniqueViolationError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field, StrictBool, StrictInt, StrictStr, StringConstraints

from backend.base.crm.auth_token.app import AuthTokenApp
from .app import OPERATOR_ROLE
from .provider import InlineImage, ProviderError, VideoModel, image_file
from .service import (
    active_provider, connectors, http_client, save_file, settings_record,
    store_credentials, update_job,
)

MAX_FRAME = 8 * 1024 * 1024
Prompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class GenerationRequest(BaseModel):
    request_id: UUID
    prompt: Prompt
    frame_base64: str | None = Field(default=None, max_length=4 * ((MAX_FRAME + 2) // 3))


class CreatorRequest(GenerationRequest):
    generation_type: Literal["video", "image"] = "video"
    provider: str = Field(max_length=32)
    model: str = Field(max_length=100)
    options: dict[str, StrictStr | StrictInt | StrictBool] = Field(default_factory=dict, max_length=20)


class CatalogConnector(BaseModel):
    id: str
    label: str
    settings_path: str
    configured: bool
    models: tuple[VideoModel, ...]


class CatalogResponse(BaseModel):
    rehearsal: bool
    connectors: list[CatalogConnector]


class ConfigurationState(BaseModel):
    configured: bool
    rehearsal: bool


class GenerationReceipt(BaseModel):
    id: int
    status: str


class PrivateInputRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request):
            try:
                return await handler(request)
            except RequestValidationError:
                raise HTTPException(422, "INVALID_VIDEO_INPUT") from None

        return handle


def read_frame(encoded):
    if encoded is None:
        return None
    formats = {"PNG": "image/png", "JPEG": "image/jpeg"}
    try:
        data = base64.b64decode(encoded, validate=True)
        if not 0 < len(data) <= MAX_FRAME:
            raise ValueError()
        with Image.open(BytesIO(data), formats=list(formats)) as image:
            if image.width * image.height > 16_000_000:
                raise ValueError()
            mime = formats[image.format]
            image.verify()
        return mime, data
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, binascii.Error, Image.DecompressionBombError):
        raise HTTPException(422, "INVALID_FIRST_FRAME") from None


def require_operator(request):
    session = request.state.session
    if not session.is_system_admin and not any(
        role.code == OPERATOR_ROLE for role in (session.user_id.role_ids or [])
    ):
        raise HTTPException(403, "VIDEO_GENERATION_OPERATOR_REQUIRED")


async def configure_provider(request: Request, name: str, credentials: dict[str, str]):
    request.state.session.check_system_admin()
    values = {key: value.strip() for key, value in credentials.items()}
    if not values or not all(values.values()):
        raise HTTPException(422, "EMPTY_CREDENTIALS")
    try:
        await store_credentials(name, values)
    except ProviderError:
        raise HTTPException(503, "VIDEO_ENCRYPTION_UNAVAILABLE") from None
    return {"configured": True, "rehearsal": os.getenv("FARA_VIDEO_REHEARSAL") == "1"}


def make_router(name):
    router = APIRouter(
        prefix=f"/video/{name}", tags=[f"Video {name}"],
        dependencies=[Depends(AuthTokenApp.verify_access)],
        route_class=PrivateInputRoute,
    )

    @router.get("/configuration", response_model=ConfigurationState)
    async def configuration(request: Request):
        require_operator(request)
        record = await settings_record(name)
        return {"configured": bool(record), "rehearsal": os.getenv("FARA_VIDEO_REHEARSAL") == "1"}

    @router.get("/balance")
    async def balance(request: Request):
        require_operator(request)
        rehearsal = os.getenv("FARA_VIDEO_REHEARSAL") == "1"
        if not await settings_record(name):
            return {"configured": False, "rehearsal": rehearsal, "items": []}
        try:
            provider = await active_provider(name)
            async with http_client() as client:
                items = await provider.balance(client)
        except (ProviderError, ValueError, httpx.HTTPError):
            raise HTTPException(502, "VIDEO_BALANCE_UNAVAILABLE") from None
        return {"configured": True, "rehearsal": rehearsal, "items": items}

    @router.post("/check")
    async def check(request: Request):
        require_operator(request)
        try:
            provider = await active_provider(name)
            async with http_client() as client:
                await provider.check(client)
        except (ProviderError, ValueError, httpx.HTTPError):
            raise HTTPException(502, "VIDEO_CONNECTION_FAILED") from None
        return {"ok": True}

    @router.post("/generations", response_model=GenerationReceipt, status_code=202)
    async def generate(request: Request, body: GenerationRequest):
        return await create_generation(request, body, name, None, {})

    return router


async def create_generation(
    request, body, name, model_id, supplied_options, *, job_context=None, before_submit=None, reference_audio=None,
):
    require_operator(request)
    env = request.app.state.env
    entry = connectors().get(name)
    if entry is None or not env.is_installed(entry[0]):
        raise HTTPException(404, "VIDEO_PROVIDER_NOT_INSTALLED")
    model_specs = entry[1].adapter.models
    spec = model_specs[0] if model_id is None else next(
        (item for item in model_specs if item.id == model_id), None
    )
    if spec is None or spec.generation_type != getattr(body, "generation_type", "video"):
        raise HTTPException(422, "INVALID_VIDEO_MODEL")
    mode = "image" if body.frame_base64 is not None else "text"
    try:
        options = spec.options(mode, supplied_options)
    except ProviderError:
        raise HTTPException(422, "INVALID_VIDEO_OPTIONS") from None
    if reference_audio is not None and (name != "minimax" or spec.generation_type != "video" or mode != "image" or not options.get("audio")):
        raise HTTPException(422, "VIDEO_REFERENCE_AUDIO_UNSUPPORTED")
    model = env.models.video_generation
    job_context = job_context or {}
    request_id = str(body.request_id)
    actor_id = request.state.session.user_id.id

    async def existing():
        return await model.sudo().search_one(filter=[
            ("request_id", "=", request_id), ("create_user_id", "=", actor_id),
            ("provider", "=", name),
            *((field, "=", value) for field, value in job_context.items()),
        ], fields=["id", "status", "model", "options", "prompt", "generation_type"])

    def existing_receipt(previous):
        if previous.generation_type != spec.generation_type or previous.model != spec.id or previous.prompt != body.prompt or (
            previous.options is not None and previous.options != options
        ):
            raise HTTPException(409, "VIDEO_REQUEST_CONFLICT")
        return {"id": previous.id, "status": previous.status}

    previous = await existing()
    if previous:
        return existing_receipt(previous)
    frame = read_frame(body.frame_base64)
    try:
        provider = await active_provider(name)
    except ProviderError:
        raise HTTPException(409, "VIDEO_PROVIDER_NOT_READY") from None
    try:
        async with env.apps.db.get_transaction() as db:
            if before_submit is not None:
                await before_submit(db)
            job_id = await model.sudo().create(payload=model(
                request_id=request_id, provider=name, model=spec.id, prompt=body.prompt,
                generation_type=spec.generation_type, options=options,
                status="submitting", create_user_id=actor_id, **job_context,
            ))
            if frame:
                mime, data = frame
                name_prefix = "reference" if spec.generation_type == "image" else "first-frame"
                await save_file(job_id, name_prefix + (".png" if mime == "image/png" else ".jpg"), data, mime)
            if reference_audio is not None:
                await save_file(job_id, "reference-audio.mp3", reference_audio, "audio/mpeg")
    except UniqueViolationError:
        previous = await existing()
        if previous:
            return existing_receipt(previous)
        raise HTTPException(409, "VIDEO_REQUEST_CONFLICT") from None

    job = model(id=job_id)
    try:
        async with http_client() as client:
            inputs = {"reference_audio": reference_audio} if reference_audio is not None else {}
            result = await provider.submit(
                client, body.prompt, frame, request_id, model_id=spec.id, options=options, **inputs,
            )
        if isinstance(result, InlineImage):
            filename, mime = image_file(result.content)
            async with env.apps.db.get_transaction():
                await save_file(job_id, filename, result.content, mime)
                await update_job(job, status="done", external_id=result.task_id)
            return {"id": job_id, "status": "done"}
    except (ProviderError, ValueError, OSError, Image.DecompressionBombError, httpx.HTTPError):
        # The provider may already have accepted the billable request.
        await update_job(job, status="unknown", error="submission_unconfirmed")
        return {"id": job_id, "status": "unknown"}
    await update_job(job, status="running", external_id=result, next_poll=datetime.now(timezone.utc))
    return {"id": job_id, "status": "running"}
