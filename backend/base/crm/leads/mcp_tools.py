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


class LeadSearchRecord(NamedRecord):
    type: str | None = None


class SearchLeadsResult(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")

    leads: list[LeadSearchRecord]


async def search_leads(
    env: "Environment", args: SearchByName
) -> SearchLeadsResult:
    rows = await env.models.lead.search(
        filter=args.active_name_filter(),
        fields=["id", "name", "type"],
        limit=args.limit,
    )
    return SearchLeadsResult(
        leads=[
            LeadSearchRecord(
                id=row.id,
                name=row.name,
                type=row.type,
            )
            for row in rows
        ]
    )


class LeadCard(RecordCard):
    type: str | None = None


async def get_card(env: "Environment", args: ReadById) -> CardResult[LeadCard]:
    return CardResult[LeadCard](
        record=await read_active_card(env.models.lead, args, LeadCard)
    )


TOOLS = (
    Tool(
        name="fara_leads_get",
        description="Read an active lead card by ID. Returns null when unavailable.",
        input_model=ReadById,
        output_model=CardResult[LeadCard],
        handler=get_card,
        read_only=True,
    ),
    Tool(
        name="fara_leads_search",
        description="Search active leads and opportunities by name.",
        input_model=SearchByName,
        output_model=SearchLeadsResult,
        handler=search_leads,
        read_only=True,
    ),
)
