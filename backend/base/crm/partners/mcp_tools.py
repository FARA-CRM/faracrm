from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field

from backend.base.crm.mcp.registry import Tool
from backend.base.crm.mcp.search import (
    CardResult,
    ReadById,
    RecordCard,
    read_active_card,
)

if TYPE_CHECKING:
    from backend.base.system.core.enviroment import Environment


class SearchPartners(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=2, max_length=100)
    limit: int = Field(default=20, ge=1, le=50, strict=True)


class PartnerSearchRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: int
    name: str


class SearchPartnersResult(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, revalidate_instances="always"
    )

    partners: list[PartnerSearchRecord]


async def search_partners(
    env: "Environment", args: SearchPartners
) -> SearchPartnersResult:
    rows = await env.models.partner.search(
        filter=[("active", "=", True), ("name", "ilike", args.query)],
        fields=["id", "name"],
        limit=args.limit,
    )
    return SearchPartnersResult(
        partners=[
            PartnerSearchRecord(id=row.id, name=row.name) for row in rows
        ]
    )


async def get_card(
    env: "Environment", args: ReadById
) -> CardResult[RecordCard]:
    return CardResult[RecordCard](
        record=await read_active_card(env.models.partner, args, RecordCard)
    )


TOOLS = (
    Tool(
        name="fara_partners_get",
        description="Read an active partner card by ID. Returns null when unavailable.",
        input_model=ReadById,
        output_model=CardResult[RecordCard],
        handler=get_card,
        read_only=True,
    ),
    Tool(
        name="fara_partners_search",
        description="Search active CRM partners by name.",
        input_model=SearchPartners,
        output_model=SearchPartnersResult,
        handler=search_partners,
        read_only=True,
    ),
)
