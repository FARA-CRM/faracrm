import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.base.crm.mcp.routers import api
from backend.base.crm.partners.mcp_tools import TOOLS
from backend.base.system.dotorm.dotorm.access import (
    get_access_memo,
    get_access_session,
    new_access_memo,
    set_access_session,
)

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_mcp_result_and_errors(monkeypatch):
    app = FastAPI()
    app.include_router(api.router_public)
    search = AsyncMock(return_value=[SimpleNamespace(id=42, name="Test MCP")])
    app.state.env = SimpleNamespace(
        models=SimpleNamespace(partner=SimpleNamespace(search=search))
    )
    tool = TOOLS[0]
    monkeypatch.setenv("FARA_MCP_ENABLED", "1")
    monkeypatch.setattr(api, "collect_tools", lambda env: {tool.name: tool})
    monkeypatch.setattr(
        api,
        "authenticate",
        AsyncMock(return_value={"id": 1, "user_id": 2, "tools": [tool.name]}),
    )
    monkeypatch.setattr(api, "mark_used", AsyncMock())
    monkeypatch.setattr(api, "allow_tool_call", AsyncMock(return_value=True))

    async def bind_user(env, user_id):
        set_access_session(object())
        new_access_memo()

    monkeypatch.setattr(api, "bind_user", bind_user)

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"MCP-Protocol-Version": "2025-11-25"},
    ) as client:

        async def rpc(method, params=None):
            return (
                await client.post(
                    "/mcp",
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": method,
                        "params": params or {},
                    },
                )
            ).json()

        for offered, expected in (
            ("2025-06-18", "2025-06-18"),
            ("2025-03-26", "2025-11-25"),
        ):
            initialized = await rpc(
                "initialize",
                {
                    "protocolVersion": offered,
                    "capabilities": {},
                    "clientInfo": {"name": "regression", "version": "1"},
                },
            )
            assert initialized["result"]["protocolVersion"] == expected
        listed = await rpc("tools/list")
        assert listed["result"]["tools"][0]["outputSchema"]["type"] == "object"
        params = {"name": tool.name, "arguments": {"query": " MCP "}}
        value = (await rpc("tools/call", params))["result"]
        assert value["structuredContent"] == {
            "partners": [{"id": 42, "name": "Test MCP"}]
        }
        assert (
            json.loads(value["content"][0]["text"])
            == value["structuredContent"]
        )
        assert get_access_session() is None
        assert get_access_memo() is None
        search.return_value = [SimpleNamespace(id=42, name=None)]
        result = (await rpc("tools/call", params))["result"]
        assert result["isError"] and "structuredContent" not in result
        params["arguments"]["query"] = " "
        assert (await rpc("tools/call", params))["result"]["isError"]
        assert (await rpc("tools/call", {"name": "unknown"}))["error"][
            "code"
        ] == -32602
        assert (await rpc("initialize"))["error"]["code"] == -32602
        assert (
            await client.post(
                "/mcp",
                json={
                    "jsonrpc": "2.0",
                    "method": "notifications/initialized",
                },
            )
        ).status_code == 202

        async def modern_post(method, metadata, extra_headers=None, **params):
            return await client.post(
                "/mcp",
                headers={
                    "MCP-Protocol-Version": api.MODERN_VERSION,
                    "Mcp-Method": method,
                    **(extra_headers or {}),
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": method,
                    "params": {"_meta": metadata, **params},
                },
            )

        metadata = {
            api.META_PREFIX + "protocolVersion": api.MODERN_VERSION,
            api.META_PREFIX + "clientCapabilities": {},
        }
        discovered = (await modern_post("server/discover", metadata)).json()[
            "result"
        ]
        assert discovered["supportedVersions"] == [api.MODERN_VERSION]
        assert discovered["resultType"] == "complete"
        malformed = await modern_post("tools/list", {})
        assert malformed.status_code == 400
        assert malformed.json()["error"]["code"] == -32602
        for extra in (
            {"Mcp-Method": "tools/list", "Mcp-Name": tool.name},
            {"Mcp-Name": "another_tool"},
            {"MCP-Protocol-Version": "2025-11-25", "Mcp-Name": tool.name},
        ):
            rejected = await modern_post(
                "tools/call", metadata, extra, name=tool.name
            )
            assert rejected.status_code == 400
            assert rejected.json()["error"]["code"] == -32020

        unsupported = "2099-01-01"
        rejected = await modern_post(
            "server/discover",
            {**metadata, api.META_PREFIX + "protocolVersion": unsupported},
            {"MCP-Protocol-Version": unsupported},
        )
        assert rejected.status_code == 400
        assert rejected.json()["error"]["code"] == -32022
        assert (
            api.MODERN_VERSION in rejected.json()["error"]["data"]["supported"]
        )
