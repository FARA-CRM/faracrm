"""Lead merge planning and persistence."""

from typing import Annotated

from asyncpg import PostgresError
from pydantic import BaseModel, Field

from backend.base.system.core.enviroment import env
from backend.base.system.core.exceptions.environment import FaraException

PositiveId = Annotated[int, Field(gt=0, le=2**31 - 1)]
# Коды ошибок Postgres: блокировка занята/deadlock (55P03, 40P01) или нарушение констрейнтов
MERGE_CONFLICT_STATES = {"55P03", "40P01", "23503", "23505", "23514"}
REFERENCE_TABLES = ("sales", "chat_message", "call")


class LeadMergeRequest(BaseModel):
    duplicate_lead_ids: list[PositiveId] = Field(min_length=1, max_length=100)


def _assert_mergeable(leads: list, expected_count: int) -> None:
    """Проверяет, что все лиды существуют, активны и принадлежат одному клиенту/компании."""
    if len(leads) != expected_count or any(
        not r.active or r.merged_into_id for r in leads
    ):
        raise FaraException({"detail": "LEAD_UNAVAILABLE", "status_code": 409})

    if (
        any(not r.partner_id for r in leads)
        or len({r.partner_id.id for r in leads}) != 1
    ):
        raise FaraException(
            {"detail": "DIFFERENT_CLIENTS", "status_code": 409}
        )

    if len({r.company_id.id if r.company_id else None for r in leads}) != 1:
        raise FaraException(
            {"detail": "DIFFERENT_COMPANIES", "status_code": 409}
        )


async def preview_lead_merge(primary: int, duplicates: list[int]) -> dict:
    """Предпросмотр слияния через dotorm (чтение лидов и переносимых заказов)."""
    ids = sorted({primary, *duplicates})
    if len(ids) != len(duplicates) + 1:
        raise FaraException(
            {"detail": "INVALID_PRIMARY_LEAD", "status_code": 409}
        )

    leads = await env.models.lead.search(
        filter=[("id", "in", ids)],
        fields=[
            "id",
            "name",
            "active",
            "partner_id",
            "company_id",
            "merged_into_id",
            "stage_id",
        ],
        sort="id",
        order="ASC",
    )
    _assert_mergeable(leads, expected_count=len(ids))

    orders = await env.models.sale.sudo().search(
        filter=[("lead_id", "in", duplicates)],
        fields=["id", "name", "lead_id"],
        sort="id",
        order="ASC",
    )
    return {"leads": leads, "orders": orders}


async def confirm_lead_merge(
    database, primary: int, duplicates: list[int], actor: int, *, db=None
):
    """Транзакционное слияние с блокировкой строк (FOR UPDATE) и массовым UPDATE."""
    ids = sorted({primary, *duplicates})
    if len(ids) != len(duplicates) + 1:
        raise FaraException(
            {"detail": "INVALID_PRIMARY_LEAD", "status_code": 409}
        )

    async def _run(tx) -> dict[str, int]:
        await tx.execute("SET LOCAL lock_timeout = '4s'")
        leads = await tx.execute(
            """
            SELECT id, active, partner_id, company_id, merged_into_id
            FROM leads
            WHERE id = ANY(%s)
            ORDER BY id
            FOR UPDATE
            """,
            (ids,),
        )
        if len(leads) != len(ids) or any(
            not r["active"] or r["merged_into_id"] for r in leads
        ):
            raise FaraException(
                {"detail": "LEAD_UNAVAILABLE", "status_code": 409}
            )
        if (
            not leads[0]["partner_id"]
            or len({r["partner_id"] for r in leads}) != 1
        ):
            raise FaraException(
                {"detail": "DIFFERENT_CLIENTS", "status_code": 409}
            )
        if len({r["company_id"] for r in leads}) != 1:
            raise FaraException(
                {"detail": "DIFFERENT_COMPANIES", "status_code": 409}
            )

        for table in REFERENCE_TABLES:
            await tx.execute(
                f"UPDATE {table} SET lead_id = %s WHERE lead_id = ANY(%s)",
                (primary, duplicates),
            )

        await tx.execute(
            """
            UPDATE leads
            SET merged_into_id = %s, active = false, update_user_id = %s, update_datetime = now()
            WHERE id = ANY(%s)
            """,
            (primary, actor, duplicates),
        )
        return {"primary_lead_id": primary}

    try:
        if db is not None:
            return await _run(db)
        async with database.get_transaction() as tx:
            return await _run(tx)
    except PostgresError as exc:
        if exc.sqlstate not in MERGE_CONFLICT_STATES:
            raise
        raise FaraException({"detail": "MERGE_CONFLICT", "status_code": 409})
