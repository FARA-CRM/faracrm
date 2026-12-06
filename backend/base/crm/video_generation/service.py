"""Credential storage and the durable video job lifecycle."""

import json
import os
from datetime import datetime, timedelta, timezone

import httpx
from cryptography.fernet import Fernet, InvalidToken

from backend.base.system.core.enviroment import env
from .provider import ProviderError, download_video

PROVIDER_APPS = {"minimax": "video_minimax", "kling": "video_kling"}
FILE_MODEL = "video_generation"
POLL_INTERVAL = timedelta(minutes=1)
MAX_ATTEMPTS = 90


def cipher():
    try:
        return Fernet(os.environ["FARA_VIDEO_ENCRYPTION_KEY"].encode("ascii"))
    except (KeyError, ValueError, UnicodeError) as exc:
        raise ProviderError("Video encryption key is unavailable") from exc


def provider_for(name, credentials):
    if name == "minimax":
        from ..video_minimax.provider import MiniMax

        return MiniMax(credentials)
    if name == "kling":
        from ..video_kling.provider import Kling

        return Kling(credentials)
    raise ProviderError("Unknown video provider")


def configured_model(name):
    return getattr(env.models, f"{PROVIDER_APPS[name]}_settings")


async def settings_record(name):
    return await configured_model(name).sudo().search_one(
        fields=["id", "encrypted_credentials"], sort="id", order="ASC"
    )


async def store_credentials(name, credentials):
    encoded = cipher().encrypt(json.dumps(credentials).encode()).decode("ascii")
    model = configured_model(name)
    async with env.apps.db.get_transaction() as db:
        # Only the two registry-owned table names can reach this lock.
        await db.execute(f"LOCK TABLE {model.__table__} IN SHARE ROW EXCLUSIVE MODE")
        previous = await settings_record(name)
        payload = model(encrypted_credentials=encoded)
        if previous:
            await previous.sudo().update(payload, fields=["encrypted_credentials"])
        else:
            await model.sudo().create(payload)


async def active_provider(name):
    settings = await settings_record(name)
    if not settings or not settings.encrypted_credentials:
        raise ProviderError("Video provider has no credentials")
    try:
        credentials = json.loads(cipher().decrypt(settings.encrypted_credentials.encode("ascii")))
    except (InvalidToken, ValueError, UnicodeError) as exc:
        raise ProviderError("Video credentials cannot be decrypted") from exc
    return provider_for(name, credentials)


def http_client():
    transport = None
    if os.getenv("FARA_VIDEO_REHEARSAL") == "1":
        from .rehearsal import respond

        transport = httpx.MockTransport(respond)
    return httpx.AsyncClient(
        timeout=httpx.Timeout(30, connect=5), transport=transport,
        follow_redirects=False, trust_env=False,
    )


async def save_file(job_id, name, content, mime):
    model = env.models.attachment
    return await model.sudo().create(payload=model(
        name=name, content=content, mimetype=mime, public=False,
        res_model=FILE_MODEL, res_id=job_id,
    ))


async def update_job(job, **changes):
    await job.sudo().update(env.models.video_generation(**changes), fields=list(changes))


async def sync_generations():
    now = datetime.now(timezone.utc)
    model = env.models.video_generation
    abandoned = await model.sudo().search(
        filter=[("status", "=", "submitting"), ("create_datetime", "<", now - timedelta(minutes=5))],
        fields=["id"], limit=30, sort="id", order="ASC",
    )
    for job in abandoned:
        await update_job(job, status="unknown", error="submission_unconfirmed")

    pending = await model.sudo().search(
        filter=[("status", "=", "running"), ("next_poll", "<=", now)],
        fields=["id", "provider", "external_id", "attempts"],
        limit=30, sort="next_poll", order="ASC",
    )
    if not pending:
        return
    installed = await env.models.app.sudo().search(
        filter=[("code", "in", list(PROVIDER_APPS.values())), ("installed", "=", True)],
        fields=["code"],
    )
    installed_codes = {app.code for app in installed}
    async with http_client() as client:
        for job in pending:
            if PROVIDER_APPS[job.provider] not in installed_codes:
                await update_job(job, next_poll=now + timedelta(minutes=10))
                continue
            attempts = job.attempts + 1
            try:
                provider = await active_provider(job.provider)
                result = await provider.poll(client, job.external_id)
                if result.state == "done":
                    video = await download_video(client, result.url, provider.download_domains)
                    async with env.apps.db.get_transaction() as db:
                        rows = await db.execute("SELECT status FROM video_generation WHERE id=%s FOR UPDATE", (job.id,))
                        if not rows or rows[0]["status"] != "running":
                            continue
                        await save_file(job.id, "generation.mp4", video, "video/mp4")
                        await update_job(job, status="done", error=None, next_poll=None, attempts=attempts)
                    continue
                if result.state == "failed":
                    await update_job(job, status="failed", error="provider_failed", next_poll=None, attempts=attempts)
                    continue
                error = None
            except (ProviderError, httpx.HTTPError, ValueError, OSError):
                error = "poll_or_download_failed"
            if attempts >= MAX_ATTEMPTS:
                await update_job(job, status="unknown", error=error or "poll_limit", next_poll=None, attempts=attempts)
            else:
                await update_job(job, next_poll=now + POLL_INTERVAL, error=error, attempts=attempts)
