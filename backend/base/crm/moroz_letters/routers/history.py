"""Archive historical messages in the original child chat without relaying them."""

from base64 import b64decode
from binascii import Error as Base64Error
from datetime import datetime, timezone
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, PositiveInt, StringConstraints, model_validator

from backend.base.crm.auth_token.app import AuthTokenApp
from backend.base.crm.users.models.users import SYSTEM_USER_ID
from .families import PrivateTelegramChat, verified_chat

router_private = APIRouter(prefix="/moroz-letters", tags=["Moroz letters"],
                           dependencies=[Depends(AuthTokenApp.verify_access)])

MEDIA_LIMIT = 20 * 1024 * 1024


class ArchiveEntry(BaseModel, extra="forbid"):
    message_id: Annotated[int, Field(ge=0, le=2**63 - 1)]
    timestamp: Annotated[int, Field(ge=946684800, le=4102444800)]
    direction: Literal["incoming", "outgoing"]
    kind: Literal["text", "system", "video_note"]
    text: Annotated[str, StringConstraints(max_length=16000)] = ""
    file: Annotated[str, StringConstraints(min_length=1, max_length=((MEDIA_LIMIT + 2) // 3) * 4)] | None = None

    @model_validator(mode="after")
    def validate_content(self):
        if (self.kind == "video_note") != (self.file is not None):
            raise ValueError("A video note requires a file")
        if self.kind != "video_note" and not self.text.strip():
            raise ValueError("A text entry requires content")
        if self.kind != "system" and not self.message_id:
            raise ValueError("An external message ID is required")
        return self


class ArchiveBatch(BaseModel, extra="forbid"):
    entries: list[ArchiveEntry] = Field(min_length=1, max_length=50)


def video_note_bytes(entry):
    if entry.kind != "video_note":
        return None
    try:
        data = b64decode(entry.file, validate=True)
    except (ValueError, Base64Error):
        raise HTTPException(422, "MOROZ_LETTER_ARCHIVE_FILE_INVALID") from None
    if not data or len(data) > MEDIA_LIMIT or data[4:8] != b"ftyp":
        raise HTTPException(422, "MOROZ_LETTER_ARCHIVE_FILE_INVALID")
    return data


@router_private.post("/families/{family_id}/history")
async def archive_letters(request: Request, family_id: PositiveInt, body: ArchiveBatch):
    request.state.session.check_system_admin()
    env = request.app.state.env
    models = env.models
    prepared = [(entry, video_note_bytes(entry)) for entry in sorted(body.entries, key=lambda item: item.timestamp)]
    async with env.apps.db.get_transaction() as db:
        family = await models.moroz_family_link.sudo().search_one(
            filter=[("id", "=", family_id), ("state", "=", "staged")],
            fields=["id", "child_chat_id", "child_connector_id", "child_external_key", "state"],
        )
        if not family:
            raise HTTPException(404, "MOROZ_FAMILY_LINK_NOT_FOUND")
        await db.execute("SELECT pg_advisory_xact_lock(%s, %s)", (84154, family.child_chat_id.id))
        current = await models.moroz_family_link.sudo().search_one(
            filter=[("id", "=", family_id), ("state", "=", "staged")], fields=["id"],
        )
        if not current:
            raise HTTPException(409, "MOROZ_FAMILY_LINK_CONFLICT")
        spec = PrivateTelegramChat(connector_id=family.child_connector_id.id, external_key=family.child_external_key)
        route = await verified_chat(db, spec)
        if route["chat_id"] != family.child_chat_id.id:
            raise HTTPException(409, "MOROZ_FAMILY_CHAT_CHANGED")

        imported = 0
        latest = None
        history = models.moroz_letter_archive.sudo()
        messages = models.chat_message.sudo()
        external = models.chat_external_message.sudo()
        for entry, data in prepared:
            key = sha256(f"legacy-child:{spec.external_key}:{entry.message_id}".encode()).hexdigest()
            fingerprint = sha256(entry.model_dump_json().encode()).hexdigest()
            existing = await history.search_one(filter=[("source_key", "=", key)], fields=["family_id", "fingerprint"])
            if existing:
                if existing.family_id.id != family_id or existing.fingerprint != fingerprint:
                    raise HTTPException(409, "MOROZ_LETTER_ARCHIVE_CONFLICT")
                continue
            if entry.kind != "system" and await external.exists(str(entry.message_id), spec.connector_id, spec.external_key):
                raise HTTPException(409, "MOROZ_LETTER_ARCHIVE_CONFLICT")
            timestamp = datetime.fromtimestamp(entry.timestamp, timezone.utc)
            incoming = entry.direction == "incoming" and entry.kind != "system"
            message_id = await messages.create(payload=models.chat_message(
                chat_id=route["chat_id"], connector_id=spec.connector_id, connector_type="telegram",
                message_type="system" if entry.kind == "system" else "comment",
                body=entry.text, author_user_id=None if incoming else SYSTEM_USER_ID,
                author_partner_id=route["partner_id"] if incoming else None,
                create_datetime=timestamp, update_datetime=timestamp,
            ))
            if data:
                await models.attachment.sudo().create(payload=models.attachment(
                    name="legacy-video-note.mp4", mimetype="video/mp4", content=data, public=False,
                    res_model="chat_message", res_id=message_id,
                ))
            if entry.kind != "system":
                await external.create_link(
                    external_id=str(entry.message_id), external_chat_id=spec.external_key,
                    connector_id=spec.connector_id, message_id=message_id,
                )
            await history.create(payload=models.moroz_letter_archive(
                family_id=family_id, message_id=message_id, source_key=key, fingerprint=fingerprint,
            ))
            latest = timestamp
            imported += 1
        if latest:
            await db.execute("UPDATE chat SET last_message_date=greatest(last_message_date,%s) WHERE id=%s",
                             (latest, route["chat_id"]))
        return {"chat_id": route["chat_id"], "imported": imported}
