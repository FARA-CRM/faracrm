from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

from backend.base.crm.mcp.registry import Tool
from backend.base.crm.mcp.search import NamedRecord, SearchByName

if TYPE_CHECKING:
    from backend.base.system.core.enviroment import Environment


class SearchCompaniesResult(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")

    companies: list[NamedRecord]


async def search_companies(
    env: "Environment", args: SearchByName
) -> SearchCompaniesResult:
    rows = await env.models.company.search(
        filter=args.active_name_filter(),
        fields=["id", "name"],
        limit=args.limit,
    )
    return SearchCompaniesResult(
        companies=[
            NamedRecord(
                id=row.id,
                name=row.name,
            )
            for row in rows
        ]
    )


TOOLS = (
    Tool(
        name="fara_company_search",
        description="Search active companies by name.",
        input_model=SearchByName,
        output_model=SearchCompaniesResult,
        handler=search_companies,
        read_only=True,
    ),
)
