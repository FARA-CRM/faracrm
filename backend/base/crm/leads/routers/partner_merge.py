"""Reconcile two CRM client cards and optionally consolidate their active leads."""

import hashlib
import json
import logging

from asyncpg import PostgresError
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from backend.base.crm.auth_token.app import AuthTokenApp
from backend.base.crm.partners.models.contact import Contact
from backend.base.crm.leads.lead_merge import (
    MERGE_CONFLICT_STATES,
    PositiveId,
    conflict,
    require_admin,
)

log = logging.getLogger(__name__)
router_private = APIRouter(
    prefix="/partners/merge",
    tags=["Partners"],
    dependencies=[Depends(AuthTokenApp.verify_access)],
)


class Pair(BaseModel):
    target_id: PositiveId
    source_id: PositiveId


class MergeRequest(Pair):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    primary_lead_id: PositiveId | None = None
    duplicate_lead_ids: list[PositiveId] = Field(default_factory=list, max_length=100)


async def inspect_pair(db, pair: Pair) -> dict:
    if pair.source_id == pair.target_id:
        conflict("SAME_CLIENT")
    ids = [pair.target_id, pair.source_id]
    partners = await db.execute("""
        SELECT id, name, company_id, parent_id, active FROM partners WHERE id=ANY(%s) ORDER BY id
    """, (ids,))
    if len(partners) != 2 or not all(p["active"] for p in partners):
        conflict("CLIENT_UNAVAILABLE")
    if partners[0]["company_id"] != partners[1]["company_id"]:
        conflict("DIFFERENT_COMPANIES")
    if pair.source_id in {p["parent_id"] for p in partners} or await db.execute(
        "SELECT id FROM partners WHERE parent_id=%s LIMIT 1", (pair.source_id,),
    ):
        conflict("HAS_CHILD_CLIENTS")

    chats = await db.execute("""
        SELECT c.id, m.partner_id, c.team_id, c.default_can_read, c.default_can_write,
               c.default_can_invite, c.default_can_remove, c.default_can_pin, c.default_can_delete_others,
               c.is_public
        FROM chat AS c JOIN chat_member AS m ON m.chat_id=c.id AND m.is_active
        WHERE m.partner_id=ANY(%s) AND c.active AND NOT c.is_internal AND c.chat_type='group'
        ORDER BY c.id
    """, (ids,))
    by_partner = {row["partner_id"]: row for row in chats}
    if len(by_partner) != len(chats) or len({row["id"] for row in chats}) != len(chats):
        conflict("MULTIPLE_CLIENT_CHATS")
    chat_ids = [row["id"] for row in chats]
    target_chat = by_partner.get(pair.target_id)
    source_chat = by_partner.get(pair.source_id)
    if await db.execute("""
        SELECT m.id FROM chat_member AS m JOIN chat AS c ON c.id=m.chat_id
        WHERE m.partner_id=%s AND m.is_active AND c.active AND NOT (c.id=ANY(%s)) LIMIT 1
    """, (pair.source_id, chat_ids)):
        conflict("MULTIPLE_CLIENT_CHATS")
    members = await db.execute("""
        SELECT chat_id, user_id, partner_id, is_admin, can_read, can_write, can_invite,
               can_remove, can_pin, can_delete_others
        FROM chat_member WHERE chat_id=ANY(%s) AND is_active ORDER BY chat_id, user_id, partner_id
    """, (chat_ids,))
    expected_partners = {chat["id"]: chat["partner_id"] for chat in chats}
    if any(m["partner_id"] and expected_partners.get(m["chat_id"]) != m["partner_id"] for m in members):
        conflict("OTHER_CHAT_PARTICIPANTS")
    if target_chat and source_chat:
        policies = [{k: v for k, v in chat.items() if k not in ("id", "partner_id")} for chat in chats]
        access = [
            [{k: v for k, v in m.items() if k != "chat_id"}
             for m in members if m["user_id"] and m["chat_id"] == chat["id"]]
            for chat in chats
        ]
        if policies[0] != policies[1] or access[0] != access[1]:
            conflict("DIFFERENT_CHAT_ACCESS")

    links = await db.execute("""
        SELECT ec.id, ec.chat_id, ec.connector_id, cc.type
        FROM chat_external_chat AS ec JOIN chat_connector AS cc ON cc.id=ec.connector_id
        WHERE ec.chat_id=ANY(%s) ORDER BY ec.id
    """, (chat_ids,))
    if len({r["connector_id"] for r in links}) != len(links):
        conflict("SAME_CONNECTOR_TWICE")
    contacts = await db.execute("""
        SELECT id, partner_id, contact_type_id, value, is_primary
        FROM contact WHERE partner_id=ANY(%s) AND active
        ORDER BY partner_id <> %s, id
    """, (ids, pair.target_id))
    kept_contacts: dict[tuple[int, str], int] = {}
    contact_merges: list[tuple[int, int]] = []
    for contact in contacts:
        value = Contact._canonicalize(contact["value"] or "")
        if not value:
            continue
        key = (contact["contact_type_id"], value)
        kept_id = kept_contacts.setdefault(key, contact["id"])
        if kept_id != contact["id"]:
            contact_merges.append((contact["id"], kept_id))
    leads = await db.execute("""
        SELECT l.id, l.name, l.active, l.partner_id, l.merged_into_id, s.name AS stage
        FROM leads AS l LEFT JOIN lead_stage AS s ON s.id=l.stage_id WHERE l.partner_id=ANY(%s)
        ORDER BY l.id
    """, (ids,))
    orders = await db.execute("""
        SELECT id, name, partner_id, lead_id FROM sales WHERE partner_id=ANY(%s) ORDER BY id
    """, (ids,))
    messages = await db.execute("""
        SELECT chat_id, count(*) AS count, max(id) AS last_id
        FROM chat_message WHERE chat_id=ANY(%s) GROUP BY chat_id ORDER BY chat_id
    """, (chat_ids,))
    snapshot = (partners, chats, members, links, contacts, leads, orders, messages)
    return {
        "revision": hashlib.sha256(json.dumps(snapshot, sort_keys=True, default=str).encode()).hexdigest(),
        "partners": [{"id": p["id"], "name": p["name"]} for p in partners],
        "channels": sorted({r["type"] for r in links}),
        "contacts": len(contacts) - len(contact_merges),
        "contact_merges": contact_merges,
        "messages": sum(r["count"] for r in messages),
        "leads": [l for l in leads if l["active"] and not l["merged_into_id"]],
        "orders": orders,
        "target_chat": target_chat["id"] if target_chat else None,
        "source_chat": source_chat["id"] if source_chat else None,
    }


@router_private.post("/preview")
async def preview(request: Request, pair: Pair):
    require_admin(request)
    env = request.app.state.env
    await env.models.partner.get(pair.target_id)
    await env.models.partner.get(pair.source_id)
    async with env.apps.db.get_transaction() as db:
        await db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        plan = await inspect_pair(db, pair)
        plan["duplicate_contacts"] = len(plan.pop("contact_merges"))
        return plan


@router_private.post("")
async def merge(request: Request, body: MergeRequest):
    actor = require_admin(request)
    target, source = body.target_id, body.source_id
    env = request.app.state.env
    await env.models.partner.get(target)
    await env.models.partner.get(source)
    try:
        async with env.apps.db.get_transaction() as db:
            await db.execute("SET LOCAL lock_timeout = '4s'")
            await db.execute("""
                LOCK TABLE attachments, call, chat, chat_connector, chat_external_account,
                    chat_external_chat, chat_member,
                    chat_message, contact, contract, leads, partners, project_member, sales
                IN SHARE ROW EXCLUSIVE MODE
            """)
            plan = await inspect_pair(db, body)
            if body.revision != plan["revision"]:
                conflict("PREVIEW_CHANGED")
            primary = body.primary_lead_id
            lead_ids = {row["id"] for row in plan["leads"]}
            aliases = sorted(set(body.duplicate_lead_ids))
            if bool(primary) != bool(aliases) or (
                primary is not None and (primary not in lead_ids or primary in aliases or set(aliases) - lead_ids)
            ):
                conflict("INVALID_PRIMARY_LEAD")

            target_chat, source_chat = plan["target_chat"], plan["source_chat"]
            if target_chat and source_chat:
                await db.execute("UPDATE chat_external_chat SET chat_id=%s WHERE chat_id=%s",
                                 (target_chat, source_chat))
                await db.execute("UPDATE chat_message SET chat_id=%s WHERE chat_id=%s",
                                 (target_chat, source_chat))
                await db.execute("UPDATE attachments SET res_id=%s WHERE res_model='chat' AND res_id=%s",
                                 (target_chat, source_chat))
                await db.execute("""
                    UPDATE chat SET last_message_date=greatest(last_message_date,
                        (SELECT last_message_date FROM chat WHERE id=%s)), update_user_id=%s, update_datetime=now()
                    WHERE id=%s
                """, (source_chat, actor, target_chat))
                await db.execute("UPDATE chat SET active=false, update_user_id=%s, update_datetime=now() WHERE id=%s",
                                 (actor, source_chat))
            else:
                await db.execute("UPDATE chat_member SET partner_id=%s WHERE partner_id=%s AND chat_id=%s",
                                 (target, source, source_chat))

            archived_contacts = []
            for duplicate_contact, kept_contact in plan["contact_merges"]:
                await db.execute("""
                    UPDATE chat_external_account SET contact_id=%s
                    WHERE contact_id=%s
                """, (kept_contact, duplicate_contact))
                await db.execute("""
                    UPDATE contact AS kept
                    SET is_primary=kept.is_primary OR duplicate.is_primary,
                        update_user_id=%s, update_datetime=now()
                    FROM contact AS duplicate
                    WHERE kept.id=%s AND duplicate.id=%s AND duplicate.is_primary
                """, (actor, kept_contact, duplicate_contact))
                archived_contacts.append(duplicate_contact)
            if archived_contacts:
                await db.execute("""
                    UPDATE contact SET active=false, update_user_id=%s,
                        update_datetime=now()
                    WHERE id=ANY(%s)
                """, (actor, archived_contacts))
            await db.execute("""
                UPDATE contact SET partner_id=%s
                WHERE partner_id=%s AND NOT (id=ANY(%s))
            """, (target, source, archived_contacts))


            for table, field in (
                ("leads", "partner_id"), ("sales", "partner_id"),
                ("call", "partner_id"), ("contract", "partner_id"), ("project_member", "partner_id"),
                ("chat_message", "author_partner_id"),
            ):
                await db.execute(f"UPDATE {table} SET {field}=%s WHERE {field}=%s", (target, source))

            if primary is not None:
                lead = env.models.lead(id=primary)
                await lead.merge_duplicates(aliases, actor, db=db)
            await db.execute("UPDATE partners SET active=false, update_user_id=%s, update_datetime=now() WHERE id=%s",
                             (actor, source))
    except PostgresError as exc:
        if exc.sqlstate not in MERGE_CONFLICT_STATES:
            raise
        conflict("MERGE_CONFLICT")
    log.info("Merged partner %s into %s by user %s (primary lead %s)", source, target, actor, primary)
    return {"partner_id": target, "chat_id": target_chat or source_chat, "primary_lead_id": primary}
