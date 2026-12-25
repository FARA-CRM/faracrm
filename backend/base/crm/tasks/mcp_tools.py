from datetime import datetime, timezone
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
    SearchLimit,
)

if TYPE_CHECKING:
    from backend.base.system.core.enviroment import Environment


class TaskSearchRecord(NamedRecord):
    date_deadline: datetime | None = None


class SearchTasksResult(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")

    tasks: list[TaskSearchRecord]


async def search_tasks(
    env: "Environment", args: SearchByName
) -> SearchTasksResult:
    rows = await env.models.task.search(
        filter=args.active_name_filter(),
        fields=["id", "name", "date_deadline"],
        limit=args.limit,
    )
    return SearchTasksResult(
        tasks=[
            TaskSearchRecord(
                id=row.id,
                name=row.name,
                date_deadline=row.date_deadline,
            )
            for row in rows
        ]
    )


class TaskCard(RecordCard):
    date_deadline: datetime | None = None


async def get_card(env: "Environment", args: ReadById) -> CardResult[TaskCard]:
    return CardResult[TaskCard](
        record=await read_active_card(env.models.task, args, TaskCard)
    )


async def overdue_tasks(
    env: "Environment", args: SearchLimit
) -> SearchTasksResult:
    open_stages = await env.models.task_stage.search(
        filter=[("is_closed", "=", False)],
        fields=["id"],
    )
    rows = await env.models.task.search(
        filter=[
            ("active", "=", True),
            ("date_deadline", "<", datetime.now(timezone.utc)),
            ("stage_id", "in", [stage.id for stage in open_stages]),
        ],
        fields=list(TaskSearchRecord.model_fields),
        limit=args.limit,
        sort="date_deadline",
        order="asc",
        raw=True,
    )
    return SearchTasksResult(
        tasks=[TaskSearchRecord.model_validate(row) for row in rows]
    )


TOOLS = (
    Tool(
        name="fara_task_overdue",
        description="List visible active tasks past their deadline in non-closing stages, oldest deadline first.",
        input_model=SearchLimit,
        output_model=SearchTasksResult,
        handler=overdue_tasks,
        read_only=True,
    ),
    Tool(
        name="fara_task_get",
        description="Read an active task card by ID. Returns null when unavailable.",
        input_model=ReadById,
        output_model=CardResult[TaskCard],
        handler=get_card,
        read_only=True,
    ),
    Tool(
        name="fara_task_search",
        description="Search active tasks by title.",
        input_model=SearchByName,
        output_model=SearchTasksResult,
        handler=search_tasks,
        read_only=True,
    ),
)
