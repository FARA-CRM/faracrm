from datetime import datetime
from typing import TYPE_CHECKING
from pydantic import BaseModel, ConfigDict

from backend.base.crm.mcp.registry import Tool
from backend.base.crm.mcp.search import (
    CardResult,
    ReadById,
    RecordCard,
    read_active_card,
    NamedRecord,
    SearchByName,
)

if TYPE_CHECKING:
    from backend.base.system.core.enviroment import Environment


class OrderSearchRecord(NamedRecord):
    date_order: datetime | None = None


class SearchOrdersResult(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")

    orders: list[OrderSearchRecord]


async def search_orders(
    env: "Environment", args: SearchByName
) -> SearchOrdersResult:
    rows = await env.models.sale.search(
        filter=args.active_name_filter(),
        fields=["id", "name", "date_order"],
        limit=args.limit,
    )
    return SearchOrdersResult(
        orders=[
            OrderSearchRecord(
                id=row.id,
                name=row.name,
                date_order=row.date_order,
            )
            for row in rows
        ]
    )


class OrderCard(RecordCard):
    date_order: datetime | None = None


async def get_card(
    env: "Environment", args: ReadById
) -> CardResult[OrderCard]:
    return CardResult[OrderCard](
        record=await read_active_card(env.models.sale, args, OrderCard)
    )


TOOLS = (
    Tool(
        name="fara_sales_get",
        description="Read an active sales order card by ID. Returns null when unavailable.",
        input_model=ReadById,
        output_model=CardResult[OrderCard],
        handler=get_card,
        read_only=True,
    ),
    Tool(
        name="fara_sales_search",
        description="Search active sales orders by order name or reference.",
        input_model=SearchByName,
        output_model=SearchOrdersResult,
        handler=search_orders,
        read_only=True,
    ),
)
