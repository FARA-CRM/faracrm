from datetime import datetime

from pydantic import BaseModel, ConfigDict

from backend.base.crm.mcp.registry import Tool
from backend.base.crm.mcp.search import NamedRecord, SearchByName
from backend.base.system.core.enviroment import Environment


class TaskSearchRecord(NamedRecord):
    date_deadline: datetime | None = None


class SearchTasksResult(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")

    tasks: list[TaskSearchRecord]


async def search_tasks(
    env: Environment, args: SearchByName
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


TOOLS = (
    Tool(
        name="fara_task_search",
        description="Search active tasks by title.",
        input_model=SearchByName,
        output_model=SearchTasksResult,
        handler=search_tasks,
        read_only=True,
    ),
)
