from dataclasses import dataclass
from typing import Awaitable, Callable

from pydantic import BaseModel

from backend.base.system.core.enviroment import Environment


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: type[BaseModel]
    handler: Callable[[Environment, BaseModel], Awaitable[dict]]

    def describe(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.schema.model_json_schema(),
            "annotations": {"readOnlyHint": True},
        }


def collect_tools(env: Environment) -> dict[str, Tool]:
    tools = {}
    for code in env.apps.get_names():
        if not env.is_installed(code):
            continue
        provider = getattr(env.apps.get(code), "mcp_tools", None)
        if provider is None:
            continue
        for tool in provider():
            if tool.name in tools or not tool.name.startswith(f"fara_{code}_"):
                raise RuntimeError(f"Invalid MCP tool registration: {tool.name}")
            tools[tool.name] = tool
    return tools
