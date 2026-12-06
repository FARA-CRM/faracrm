from datetime import datetime

from pydantic import BaseModel, ConfigDict

from backend.base.crm.mcp.registry import Tool
from backend.base.crm.mcp.search import NamedRecord, SearchByName
from backend.base.system.core.enviroment import Environment


class OrderSearchRecord(NamedRecord):
    date_order: datetime | None = None


class SearchOrdersResult(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")

    orders: list[OrderSearchRecord]


async def search_orders(
    env: Environment, args: SearchByName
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


TOOLS = (
    Tool(
        name="fara_sales_search",
        description="Search active sales orders by order name or reference.",
        input_model=SearchByName,
        output_model=SearchOrdersResult,
        handler=search_orders,
        read_only=True,
    ),
)
