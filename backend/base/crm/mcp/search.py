from pydantic import BaseModel, ConfigDict, Field

from backend.base.system.dotorm.dotorm.components.filter_parser import (
    FilterExpression,
)


from backend.base.system.dotorm.dotorm.model import DotModel


class SearchLimit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    limit: int = Field(default=20, ge=1, le=50, strict=True)


class SearchByName(SearchLimit):
    query: str = Field(min_length=2, max_length=100)

    def active_name_filter(self) -> FilterExpression:
        return [("active", "=", True), ("name", "ilike", self.query)]


class NamedRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: int
    name: str


class ReadById(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int = Field(gt=0, le=2**63 - 1, strict=True)


class RecordCard(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: int
    name: str | None = None


class CardResult[Record: RecordCard](BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")

    record: Record | None


async def read_active_card[Record: RecordCard](
    model: DotModel, args: ReadById, record_type: type[Record]
) -> Record | None:
    # Search applies ACL and record rules before selecting the row. A row
    # filtered out by those rules is indistinguishable from a missing row.
    rows = await model.search(
        filter=[("active", "=", True), ("id", "=", args.id)],
        fields=list(record_type.model_fields),
        limit=1,
        raw=True,
    )
    return record_type.model_validate(rows[0]) if rows else None
