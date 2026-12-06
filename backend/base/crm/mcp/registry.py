from dataclasses import dataclass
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


def collect_tools(env: Environment) -> dict[str, Tool[Any, Any]]:
    tools = {}
    for code in env.apps.get_names():
        if not env.is_installed(code):
            continue
        provider = getattr(env.apps.get(code), "mcp_tools", None)
        if provider is None:
            continue
        for tool in provider():
            if tool.name in tools or not tool.name.startswith(f"fara_{code}_"):
                raise RuntimeError(
                    f"Invalid MCP tool registration: {tool.name}"
                )
            tools[tool.name] = tool
    return tools
