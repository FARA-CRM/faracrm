from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field

from backend.base.crm.mcp.registry import Tool
from backend.base.crm.mcp.search import NamedRecord, SearchByName, SearchLimit

if TYPE_CHECKING:
    from backend.base.system.core.enviroment import Environment


class ProductSearchRecord(NamedRecord):
    default_code: str | None = None
    type: str | None = None


class SearchProductsResult(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")

    products: list[ProductSearchRecord]


async def search_products(
    env: "Environment", args: SearchByName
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


class SearchBySku(SearchLimit):
    sku: str = Field(min_length=1, max_length=100)


async def search_products_by_sku(
    env: "Environment", args: SearchBySku
) -> SearchProductsResult:
    rows = await env.models.product.search(
        filter=[("active", "=", True), ("default_code", "=", args.sku)],
        fields=list(ProductSearchRecord.model_fields),
        limit=args.limit,
        raw=True,
    )
    return SearchProductsResult(
        products=[ProductSearchRecord.model_validate(row) for row in rows]
    )


TOOLS = (
    Tool(
        name="fara_products_search_sku",
        description="Find active products by exact internal SKU (default_code).",
        input_model=SearchBySku,
        output_model=SearchProductsResult,
        handler=search_products_by_sku,
        read_only=True,
    ),
    Tool(
        name="fara_products_search",
        description="Search active products by name. Returns the internal reference and product type when available.",
        input_model=SearchByName,
        output_model=SearchProductsResult,
        handler=search_products,
        read_only=True,
    ),
)
