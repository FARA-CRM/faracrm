import logging
from fastapi import FastAPI

from backend.base.system.core.enviroment import Environment
from backend.base.system.core.service import Service
from backend.base.crm.mcp.tokens import ensure_mcp_schema

log = logging.getLogger(__name__)


class McpService(Service):
    """
    Сервис MCP (Model Context Protocol) для подключения внешних AI-агентов.
    """

    info = {
        "ui_menu": True,
        "ui_menu_name": "settings",
        "name": "MCP",
        "summary": "Model Context Protocol server and scoped tokens",
        "author": "FARA ERP",
        "category": "Integration",
        "version": "1.0.0.0",
        "license": "FARA CRM License v1.0",
        "post_init": True,
        "sequence": 10,
        "depends": ["apps", "users", "auth_token"],
        "service": True,
    }

    async def post_init(self, app: FastAPI):
        env: Environment = app.state.env

        # Если MCP включен в настройках — автоматически создаём/обновляем таблицу mcp_tokens
        if env.settings.mcp.enabled:
            await ensure_mcp_schema(env)
            log.info("MCP schema ensured in database")

        await super().post_init(app)
