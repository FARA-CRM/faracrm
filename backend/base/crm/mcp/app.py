from backend.base.system.core.app import App


class MCPApp(App):
    info = {
        "name": "MCP",
        "summary": "Expose selected CRM tools to MCP clients",
        "author": "FARA ERP",
        "category": "Integration",
        "license": "FARA CRM License v1.0",
        "version": "1.0.0.0",
        "depends": ["auth", "security", "users", "db"],
    }
