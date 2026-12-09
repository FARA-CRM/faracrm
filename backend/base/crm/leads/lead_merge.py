"""Lead merge planning and persistence shared by the CRM entity actions."""

import hashlib
import json
from typing import Annotated, NoReturn

from asyncpg import PostgresError
from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

PositiveId = Annotated[int, Field(gt=0, le=2**31 - 1)]
MERGE_CONFLICT_STATES = {"55P03", "23503", "23505", "23514"}


class LeadMergeSelection(BaseModel):
    duplicate_lead_ids: list[PositiveId] = Field(min_length=1, max_length=100)


class LeadMergeRequest(LeadMergeSelection):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")


def conflict(code: str) -> NoReturn:
    raise HTTPException(409, detail=code)


def require_admin(request: Request) -> int:
    session = request.state.session
    session.check_system_admin()
    return session.user_id.id


async def lead_reference_tables(db) -> list[str]:
    rows = await db.execute("""
        SELECT to_regclass('chat_message') IS NOT NULL AS chat_messages,
               to_regclass('call') IS NOT NULL AS calls
    """)
    tables = ["sales"]
    if rows[0]["chat_messages"]:
        tables.append("chat_message")
    if rows[0]["calls"]:
        tables.append("call")
    return tables



async def inspect_leads(db, primary: int, duplicates: list[int]) -> dict:
    ids = sorted({primary, *duplicates})
    if len(ids) != len(duplicates) + 1:
        conflict("INVALID_PRIMARY_LEAD")
    leads = await db.execute("""
        SELECT l.id, l.name, l.active, l.partner_id, l.company_id, l.merged_into_id,
               l.update_datetime, s.name AS stage
        FROM leads AS l LEFT JOIN lead_stage AS s ON s.id=l.stage_id
        WHERE l.id=ANY(%s) ORDER BY l.id
    """, (ids,))
    if len(leads) != len(ids) or any(not row["active"] or row["merged_into_id"] for row in leads):
        conflict("LEAD_UNAVAILABLE")
    if not leads[0]["partner_id"] or len({row["partner_id"] for row in leads}) != 1:
        conflict("DIFFERENT_CLIENTS")
    if len({row["company_id"] for row in leads}) != 1:
        conflict("DIFFERENT_COMPANIES")
    orders = await db.execute("""
        SELECT id, name, lead_id FROM sales WHERE lead_id=ANY(%s) ORDER BY id
    """, (duplicates,))
    revision = hashlib.sha256(
        json.dumps((primary, leads, orders), sort_keys=True, default=str).encode()
    ).hexdigest()
    return {"revision": revision, "leads": leads, "orders": orders}


async def apply_lead_merge(db, primary: int, duplicates: list[int], actor: int, *, revision: str | None = None) -> dict[str, int]:
    """Run inside the caller's transaction after locking the affected tables."""
    plan = await inspect_leads(db, primary, duplicates)
    if revision is not None and revision != plan["revision"]:
        conflict("PREVIEW_CHANGED")
    for table in await lead_reference_tables(db):
        await db.execute(f"UPDATE {table} SET lead_id=%s WHERE lead_id=ANY(%s)", (primary, duplicates))
    await db.execute("""
        UPDATE leads SET merged_into_id=%s, active=false, update_user_id=%s, update_datetime=now()
        WHERE id=ANY(%s) OR merged_into_id=ANY(%s)
    """, (primary, actor, duplicates, duplicates))
    return {"primary_lead_id": primary}


async def preview_lead_merge(database, primary, duplicates):
    async with database.get_transaction() as db:
        await db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return await inspect_leads(db, primary, duplicates)


async def confirm_lead_merge(database, primary, duplicates, actor, revision):
    try:
        async with database.get_transaction() as db:
            await db.execute("SET LOCAL lock_timeout = '4s'")
            tables = sorted(["leads", *await lead_reference_tables(db)])
            await db.execute(
                f"LOCK TABLE {', '.join(tables)} IN SHARE ROW EXCLUSIVE MODE"
            )
            return await apply_lead_merge(db, primary, duplicates, actor, revision=revision)
    except PostgresError as exc:
        if exc.sqlstate not in MERGE_CONFLICT_STATES:
            raise
        conflict("MERGE_CONFLICT")
