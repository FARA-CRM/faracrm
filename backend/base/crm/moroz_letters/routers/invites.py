"""Create a time-limited invitation and accept it from the specified child chat."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import re
from secrets import token_urlsafe

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from backend.base.crm.auth_token.app import AuthTokenApp
from backend.base.crm.users.models.users import SYSTEM_USER_ID
from .families import Family, PrivateTelegramChat, link_family, verified_chat

router_private = APIRouter(prefix="/moroz-letters", tags=["Moroz letters"],
                           dependencies=[Depends(AuthTokenApp.verify_access)])


class Invitation(BaseModel, extra="forbid"):
    child: PrivateTelegramChat
    parent: PrivateTelegramChat


@router_private.post("/invites")
async def issue_invitation(request: Request, body: Invitation):
    request.state.session.check_system_admin()
    env = request.app.state.env
    models = env.models
    if body.child.connector_id == body.parent.connector_id or body.child.external_key == body.parent.external_key:
        raise HTTPException(409, "MOROZ_FAMILY_CHAT_CONFLICT")
    async with env.apps.db.get_transaction() as db:
        parent = await verified_chat(db, body.parent, active_only=True)
        connector = await models.chat_connector.sudo().search_one(
            filter=[("id", "=", body.child.connector_id), ("type", "=", "telegram"), ("active", "=", True)],
            fields=["id"],
        )
        if not connector:
            raise HTTPException(409, "MOROZ_FAMILY_CHAT_UNVERIFIED")
        token = token_urlsafe(24)
        expires = datetime.now(timezone.utc) + timedelta(days=1)
        await models.moroz_family_invite.sudo().create(payload=models.moroz_family_invite(
            child_connector_id=connector.id, parent_connector_id=body.parent.connector_id,
            child_external_key=body.child.external_key, parent_external_key=body.parent.external_key,
            parent_chat_id=parent["chat_id"], digest=sha256(token.encode()).hexdigest(), expires_at=expires,
        ))
    return {"start_parameter": f"child_{token}", "expires_at": expires}


async def handle_invitation(ctx):
    if ctx.strategy.strategy_type != "telegram" or not ctx.author_partner_id:
        return False
    raw = ctx.adapter.raw.get("message", {})
    chat, sender = raw.get("chat", {}), raw.get("from", {})
    if chat.get("type") != "private" or chat.get("id") != sender.get("id"):
        return False
    text = raw.get("text", "").strip()
    match = re.fullmatch(r"(/start(?:@\w+)? child_|/family(?:@\w+)? )([A-Za-z0-9_-]{32})", text)
    if not match:
        return False
    command, token = match.groups()
    digest = sha256(token.encode()).hexdigest()
    models = ctx.env.models
    invites = models.moroz_family_invite.sudo()
    reply = "Приглашение недоступно. Попросите взрослого проверить ссылку."
    async with ctx.env.apps.db.get_transaction() as db:
        await db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"moroz:invite:{digest}",))
        invite = await invites.search_one(filter=[
            ("digest", "=", digest), ("child_connector_id", "=", ctx.connector.id),
            ("child_external_key", "=", str(ctx.adapter.chat_id)), ("consumed_at", "=", None),
            ("expires_at", ">", datetime.now(timezone.utc)),
        ], fields=["id", "child_connector_id", "parent_connector_id", "child_external_key",
                   "parent_external_key", "parent_chat_id"])
        if invite:
            child = PrivateTelegramChat(connector_id=invite.child_connector_id.id, external_key=invite.child_external_key)
            parent = PrivateTelegramChat(connector_id=invite.parent_connector_id.id, external_key=invite.parent_external_key)
            try:
                own = await verified_chat(db, child, active_only=True)
                grownup = await verified_chat(db, parent, active_only=True)
                if (own["chat_id"] != ctx.chat_id or own["partner_id"] != ctx.author_partner_id
                        or grownup["chat_id"] != invite.parent_chat_id.id):
                    raise HTTPException(409, "MOROZ_FAMILY_CHAT_CHANGED")
                if command.startswith("/start"):
                    reply = ("Ты можешь связать этот чат с приглашением взрослого. После подтверждения "
                             "новые письма будут пересылаться ему. Если согласен, отправь команду "
                             f"/family {token}")
                else:
                    # An exception aborts the transaction instead of consuming the invitation.
                    linked = await link_family(ctx.env, Family(
                        child=child, parent=parent, approval_reference=f"telegram-invite:{invite.id}",
                    ), state="approved")
                    if linked["state"] == "approved":
                        await invite.sudo().update(models.moroz_family_invite(consumed_at=datetime.now(timezone.utc)),
                                                   fields=["consumed_at"])
                        reply = "Привязка подтверждена. Теперь можно написать письмо."
            except HTTPException as error:
                if error.status_code != 409:
                    raise
    user = await models.user.sudo().search_one(filter=[("id", "=", SYSTEM_USER_ID)], fields=["id", "name"])
    await models.chat_message.sudo().send(chat_id=ctx.chat_id, author=user, body=reply, files=[],
                                          connector_id=ctx.connector.id)
    return True
