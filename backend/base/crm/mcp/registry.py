from dataclasses import dataclass
from collections.abc import Iterator
from typing import Any, Awaitable, Callable

from pydantic import BaseModel

from backend.base.system.core.enviroment import Environment


@dataclass(frozen=True)
class Tool[Arguments: BaseModel, Result: BaseModel]:
    name: str
    description: str
    input_model: type[Arguments]
    output_model: type[Result]
    handler: Callable[[Environment, Arguments], Awaitable[Result]]
    read_only: bool

    def describe(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_model.model_json_schema(
                mode="validation"
            ),
            "outputSchema": self.output_model.model_json_schema(
                mode="serialization"
            ),
            "annotations": {"readOnlyHint": self.read_only},
        }


@dataclass(frozen=True)
class AppTools:
    code: str
    name: str
    tools: tuple[Tool[Any, Any], ...]


def iter_app_tools(env: Environment) -> Iterator[AppTools]:
    seen: set[str] = set()
    for code in env.apps.get_names():
        if not env.is_installed(code):
            continue
        app = env.apps.get(code)
        provider = getattr(app, "mcp_tools", None)
        if provider is None:
            continue
        tools = tuple(provider())
        for tool in tools:
            if tool.name in seen or not tool.name.startswith(f"fara_{code}_"):
                raise RuntimeError(
                    f"Invalid MCP tool registration: {tool.name}"
                )
            seen.add(tool.name)
        if tools:
            yield AppTools(code, app.info.get("name", code), tools)


def collect_tools(env: Environment) -> dict[str, Tool[Any, Any]]:
    return {
        tool.name: tool
        for group in iter_app_tools(env)
        for tool in group.tools
    }
