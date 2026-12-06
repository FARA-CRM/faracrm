"""Common private endpoints included independently by each provider app."""

import base64
import binascii
from datetime import datetime, timezone
from io import BytesIO
import os
from typing import Annotated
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
from .provider import ProviderError, VideoModel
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


async def create_generation(request, body, name, model_id, supplied_options):
    require_operator(request)
    env = request.app.state.env
    entry = connectors().get(name)
    if entry is None or not env.is_installed(entry[0]):
        raise HTTPException(404, "VIDEO_PROVIDER_NOT_INSTALLED")
    model_specs = entry[1].adapter.models
    spec = model_specs[0] if model_id is None else next(
        (item for item in model_specs if item.id == model_id), None
    )
    if spec is None:
        raise HTTPException(422, "INVALID_VIDEO_MODEL")
    mode = "image" if body.frame_base64 is not None else "text"
    try:
        options = spec.options(mode, supplied_options)
    except ProviderError:
        raise HTTPException(422, "INVALID_VIDEO_OPTIONS") from None
    model = env.models.video_generation
    request_id = str(body.request_id)
    actor_id = request.state.session.user_id.id

    async def existing():
        return await model.sudo().search_one(filter=[
            ("request_id", "=", request_id), ("create_user_id", "=", actor_id),
            ("provider", "=", name),
        ], fields=["id", "status", "model", "options", "prompt"])

    def existing_receipt(previous):
        if previous.model != spec.id or previous.prompt != body.prompt or (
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
        async with env.apps.db.get_transaction():
            job_id = await model.sudo().create(payload=model(
                request_id=request_id, provider=name, model=spec.id, prompt=body.prompt, options=options,
                status="submitting", create_user_id=actor_id,
            ))
            if frame:
                mime, data = frame
                await save_file(job_id, "first-frame.png" if mime == "image/png" else "first-frame.jpg", data, mime)
    except UniqueViolationError:
        previous = await existing()
        if previous:
            return existing_receipt(previous)
        raise HTTPException(409, "VIDEO_REQUEST_CONFLICT") from None

    job = model(id=job_id)
    try:
        async with http_client() as client:
            external_id = await provider.submit(client, body.prompt, frame, request_id, model_id=spec.id, options=options)
    except (ProviderError, ValueError, httpx.HTTPError):
        # The provider may already have accepted the billable request.
        await update_job(job, status="unknown", error="submission_unconfirmed")
        return {"id": job_id, "status": "unknown"}
    await update_job(job, status="running", external_id=external_id, next_poll=datetime.now(timezone.utc))
    return {"id": job_id, "status": "running"}
