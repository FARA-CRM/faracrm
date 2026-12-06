from pydantic import BaseModel, ConfigDict

from backend.base.crm.mcp.registry import Tool
from backend.base.crm.mcp.search import NamedRecord, SearchByName
from backend.base.system.core.enviroment import Environment


class ProductSearchRecord(NamedRecord):
    default_code: str | None = None
    type: str | None = None


class SearchProductsResult(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")

    products: list[ProductSearchRecord]


async def search_products(
    env: Environment, args: SearchByName
) -> SearchProductsResult:
    rows = await env.models.product.search(
        filter=args.active_name_filter(),
        fields=["id", "name", "default_code", "type"],
        limit=args.limit,
    )
    return SearchProductsResult(
        products=[
            ProductSearchRecord(
                id=row.id,
                name=row.name,
                default_code=row.default_code,
                type=row.type,
            )
            for row in rows
        ]
    )


TOOLS = (
    Tool(
        name="fara_products_search",
        description="Search active products by name. Returns the internal reference and product type when available.",
        input_model=SearchByName,
        output_model=SearchProductsResult,
        handler=search_products,
        read_only=True,
    ),
)
