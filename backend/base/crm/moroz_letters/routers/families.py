"""Stage a confirmed legacy family without creating or sending messages."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, PositiveInt, StringConstraints

from backend.base.crm.auth_token.app import AuthTokenApp

router_private = APIRouter(prefix="/moroz-letters", tags=["Moroz letters"],
                           dependencies=[Depends(AuthTokenApp.verify_access)])


class PrivateTelegramChat(BaseModel, extra="forbid"):
    connector_id: PositiveInt
    external_key: Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{0,15}$")]


class Family(BaseModel, extra="forbid"):
    child: PrivateTelegramChat
    parent: PrivateTelegramChat
    approval_reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


async def verified_chat(db, spec, *, active_only=False):
    rows = await db.execute("""
        SELECT link.chat_id, person.partner_id
        FROM chat_external_chat AS link
        JOIN chat_connector AS connector ON connector.id=link.connector_id AND connector.type='telegram'
        JOIN chat_external_account AS account ON account.connector_id=connector.id
            AND account.external_id=link.external_id AND account.active
        JOIN contact AS person ON person.id=account.contact_id AND person.user_id IS NULL
        JOIN chat_member AS member ON member.chat_id=link.chat_id AND member.partner_id=person.partner_id AND member.is_active
        WHERE link.connector_id=%s AND link.external_id=%s AND (NOT %s OR connector.active)
          AND (SELECT count(*) FROM chat_external_chat AS scoped
               WHERE scoped.connector_id=link.connector_id AND scoped.chat_id=link.chat_id)=1
          AND (SELECT count(*) FROM chat_member AS participant
               WHERE participant.chat_id=link.chat_id AND participant.partner_id IS NOT NULL AND participant.is_active)=1
        LIMIT 2
    """, (spec.connector_id, spec.external_key, active_only))
    if len(rows) != 1:
        raise HTTPException(409, "MOROZ_FAMILY_CHAT_UNVERIFIED")
    return rows[0]


@router_private.post("/families")
async def stage_family(request: Request, body: Family):
    request.state.session.check_system_admin()
    env = request.app.state.env
    return await link_family(env, body)


async def link_family(env, body, *, state="staged"):
    if body.child.connector_id == body.parent.connector_id or body.child.external_key == body.parent.external_key:
        raise HTTPException(409, "MOROZ_FAMILY_CHAT_CONFLICT")

    async with env.apps.db.get_transaction() as db:
        child = await verified_chat(db, body.child, active_only=state == "approved")
        parent = await verified_chat(db, body.parent, active_only=state == "approved")
        if child["chat_id"] == parent["chat_id"] or child["partner_id"] == parent["partner_id"]:
            raise HTTPException(409, "MOROZ_FAMILY_CHAT_CONFLICT")
        for chat_id in sorted((child["chat_id"], parent["chat_id"])):
            await db.execute("SELECT pg_advisory_xact_lock(%s, %s)", (84154, chat_id))
        if child != await verified_chat(db, body.child, active_only=state == "approved") or parent != await verified_chat(db, body.parent, active_only=state == "approved"):
            raise HTTPException(409, "MOROZ_FAMILY_CHAT_CHANGED")

        families = env.models.moroz_family_link.sudo()
        existing = await families.search_one(filter=[("child_chat_id", "=", child["chat_id"])], fields=[
            "id", "state", "parent_chat_id", "child_connector_id", "parent_connector_id",
            "child_external_key", "parent_external_key", "approval_reference",
        ])
        if existing:
            if (existing.parent_chat_id.id != parent["chat_id"]
                    or existing.child_connector_id.id != body.child.connector_id
                    or existing.parent_connector_id.id != body.parent.connector_id
                    or existing.child_external_key != body.child.external_key
                    or existing.parent_external_key != body.parent.external_key
                    or existing.approval_reference != body.approval_reference):
                raise HTTPException(409, "MOROZ_FAMILY_LINK_CONFLICT")
            return {"id": existing.id, "state": existing.state}

        reverse = await families.search_one(filter=[
            ("parent_chat_id", "=", child["chat_id"]), "or", ("child_chat_id", "=", parent["chat_id"]),
        ], fields=["id"])
        if reverse:
            raise HTTPException(409, "MOROZ_FAMILY_LINK_CONFLICT")

        family_id = await families.create(payload=env.models.moroz_family_link(
            child_chat_id=child["chat_id"], parent_chat_id=parent["chat_id"],
            child_connector_id=body.child.connector_id, parent_connector_id=body.parent.connector_id,
            child_external_key=body.child.external_key, parent_external_key=body.parent.external_key,
            approval_reference=body.approval_reference, state=state,
        ))
        return {"id": family_id, "state": state}


class ApproveFamily(BaseModel, extra="forbid"):
    approval_reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


@router_private.post("/families/{family_id}/approve")
async def approve_family(request: Request, family_id: PositiveInt, body: ApproveFamily):
    request.state.session.check_system_admin()
    env = request.app.state.env
    families = env.models.moroz_family_link.sudo()
    async with env.apps.db.get_transaction() as db:
        family = await families.search_one(filter=[("id", "=", family_id)], fields=[
            "id", "state", "approval_reference", "child_chat_id", "parent_chat_id", "child_connector_id",
            "parent_connector_id", "child_external_key", "parent_external_key",
        ])
        if not family:
            raise HTTPException(404, "MOROZ_FAMILY_LINK_NOT_FOUND")
        if family.approval_reference != body.approval_reference or family.state == "revoked":
            raise HTTPException(409, "MOROZ_FAMILY_LINK_CONFLICT")
        for chat_id in sorted((family.child_chat_id.id, family.parent_chat_id.id)):
            await db.execute("SELECT pg_advisory_xact_lock(%s, %s)", (84154, chat_id))
        family = await families.search_one(filter=[("id", "=", family_id)], fields=[
            "id", "state", "child_chat_id", "parent_chat_id", "child_connector_id", "parent_connector_id",
            "child_external_key", "parent_external_key",
        ])
        if family.state == "revoked":
            raise HTTPException(409, "MOROZ_FAMILY_LINK_CONFLICT")
        for side in ("child", "parent"):
            spec = PrivateTelegramChat(connector_id=getattr(family, f"{side}_connector_id").id,
                                       external_key=getattr(family, f"{side}_external_key"))
            route = await verified_chat(db, spec, active_only=True)
            if route["chat_id"] != getattr(family, f"{side}_chat_id").id:
                raise HTTPException(409, "MOROZ_FAMILY_CHAT_CHANGED")
        await family.sudo().update(env.models.moroz_family_link(state="approved"), fields=["state"])
    return {"id": family_id, "state": "approved"}


@router_private.post("/families/{family_id}/revoke")
async def revoke_family(request: Request, family_id: PositiveInt):
    request.state.session.check_system_admin()
    env = request.app.state.env
    async with env.apps.db.get_transaction() as db:
        family = await env.models.moroz_family_link.sudo().search_one(
            filter=[("id", "=", family_id)], fields=["id", "child_chat_id", "parent_chat_id"],
        )
        if not family:
            raise HTTPException(404, "MOROZ_FAMILY_LINK_NOT_FOUND")
        for chat_id in sorted((family.child_chat_id.id, family.parent_chat_id.id)):
            await db.execute("SELECT pg_advisory_xact_lock(%s, %s)", (84154, chat_id))
        await family.sudo().update(env.models.moroz_family_link(state="revoked"), fields=["state"])
    return {"id": family_id, "state": "revoked"}
