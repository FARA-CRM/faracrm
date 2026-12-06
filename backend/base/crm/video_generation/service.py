"""Credential storage and the durable video job lifecycle."""

import json
import os
from datetime import datetime, timedelta, timezone

import httpx
from cryptography.fernet import Fernet, InvalidToken

from backend.base.system.core.enviroment import env
from .provider import ProviderError, VideoConnector, download_result, download_video, image_file

FILE_MODEL = "video_generation"
POLL_INTERVAL = timedelta(minutes=1)
MAX_ATTEMPTS = 90


def cipher():
    try:
        return Fernet(os.environ["FARA_VIDEO_ENCRYPTION_KEY"].encode("ascii"))
    except (KeyError, ValueError, UnicodeError) as exc:
        raise ProviderError("Video encryption key is unavailable") from exc


def connectors() -> dict[str, tuple[str, VideoConnector]]:
    result = {}
    for code in env.apps.get_names():
        connector = getattr(env.apps.get(code), "video_connector", None)
        if isinstance(connector, VideoConnector):
            if connector.id in result:
                raise ValueError(f"Duplicate video connector: {connector.id}")
            result[connector.id] = (code, connector)
    return result


def configured_model(name):
    return getattr(env.models, connectors()[name][1].settings_model)


async def settings_record(name):
    return await configured_model(name).sudo().search_one(
        fields=["id", "encrypted_credentials"], sort="id", order="ASC"
    )


async def store_credentials(name, credentials):
    encoded = cipher().encrypt(json.dumps(credentials).encode()).decode("ascii")
    model = configured_model(name)
    async with env.apps.db.get_transaction() as db:
        # The table name comes from the registered ORM model.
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
    return connectors()[name][1].adapter(credentials)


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
        fields=["id", "provider", "external_id", "attempts", "generation_type"],
        limit=30, sort="next_poll", order="ASC",
    )
    if not pending:
        return
    registered = connectors()
    installed = await env.models.app.sudo().search(
        filter=[("code", "in", [code for code, _ in registered.values()]), ("installed", "=", True)],
        fields=["code"],
    )
    installed_codes = {app.code for app in installed}
    async with http_client() as client:
        for job in pending:
            if job.provider not in registered or registered[job.provider][0] not in installed_codes:
                await update_job(job, next_poll=now + timedelta(minutes=10))
                continue
            attempts = job.attempts + 1
            try:
                provider = await active_provider(job.provider)
                is_image = job.generation_type == "image"
                result = await (provider.poll_image if is_image else provider.poll)(client, job.external_id)
                if result.state == "done":
                    if is_image:
                        data = await download_result(client, result.url, provider.download_domains + ("inkwai.com",), 16 * 1024 * 1024)
                        filename, mime = image_file(data)
                    else:
                        data = await download_video(client, result.url, provider.download_domains)
                        filename, mime = "generation.mp4", "video/mp4"
                    async with env.apps.db.get_transaction() as db:
                        rows = await db.execute("SELECT status FROM video_generation WHERE id=%s FOR UPDATE", (job.id,))
                        if not rows or rows[0]["status"] != "running":
                            continue
                        await save_file(job.id, filename, data, mime)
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
