from pydantic import BaseModel, ConfigDict, Field

from backend.base.system.dotorm.dotorm.components.filter_parser import (
    FilterExpression,
)


class SearchByName(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=2, max_length=100)
    limit: int = Field(default=20, ge=1, le=50, strict=True)

    def active_name_filter(self) -> FilterExpression:
        return [("active", "=", True), ("name", "ilike", self.query)]


class NamedRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: int
    name: str
