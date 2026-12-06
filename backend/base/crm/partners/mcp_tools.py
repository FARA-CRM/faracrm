from pydantic import BaseModel, ConfigDict, Field

from backend.base.crm.mcp.registry import Tool


class SearchPartners(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=2, max_length=100)
    limit: int = Field(default=20, ge=1, le=50)

    def model_post_init(self, context):
        self.query = self.query.strip()
        if len(self.query) < 2:
            raise ValueError("Query must contain at least two characters")


async def search_partners(env, args: SearchPartners) -> dict:
    rows = await env.models.partner.search(
        filter=[("active", "=", True), ("name", "ilike", args.query)],
        fields=["id", "name"],
        limit=args.limit,
    )
    return {"partners": [{"id": row.id, "name": row.name} for row in rows]}


TOOLS = (
    Tool("fara_partners_search", "Search active CRM partners by name.", SearchPartners, search_partners),
)
