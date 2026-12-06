import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend.base.crm.security.models.sessions import SystemSession
from backend.base.system.dotorm.dotorm.access import (
    set_access_checker,
    set_access_session,
)
from backend.base.crm.security.access_control import SecurityAccessChecker

pytestmark = pytest.mark.integration
TOOL = "fara_partners_search"
MIGRATION = Path("migrations/2026-12-06_mcp_tokens.sql")


async def test_mcp_with_real_acl_and_token_lifecycle(
    app, client, test_env, db_pool, user_factory, monkeypatch, caplog
):
    async with db_pool.acquire() as db:
        sql = MIGRATION.read_text(encoding="utf-8")
        # Fresh install, then simulate upgrading the initial MCP schema.
        await db.execute(sql)
        await db.execute(
            "ALTER TABLE mcp_tokens DROP COLUMN call_window, DROP COLUMN call_count"
        )
        await db.execute(sql)
        await db.execute(sql)

    monkeypatch.delenv("FARA_MCP_ENABLED", raising=False)
    assert (await client.post("/mcp")).status_code == 404
    assert (await client.get("/openapi.json")).status_code == 200
    monkeypatch.setenv("FARA_MCP_ENABLED", "1")
    assert (await client.get("/openapi.json")).status_code == 200
    assert (await client.post("/mcp")).status_code == 401
    assert (await client.get("/mcp-admin/tokens")).status_code == 401

    owner = await user_factory()
    env = test_env
    set_access_checker(SecurityAccessChecker(env))
    role_id = await env.models.role.create(
        env.models.role(
            name="MCP reader",
            code="mcp_test_reader",
        )
    )
    model_id = await env.models.model.create(env.models.model(name="partner"))
    await env.models.access_list.create(
        env.models.access_list(
            name="Read synthetic partners",
            model_id=model_id,
            role_id=role_id,
            perm_read=True,
            active=True,
        )
    )
    partner_id = await env.models.partner.create(
        env.models.partner(name="MCP synthetic")
    )
    await env.models.partner.create(
        env.models.partner(name="MCP synthetic inactive", active=False)
    )
    admin_token = secrets.token_urlsafe(64)
    cookie = secrets.token_urlsafe(64)
    await env.models.session.create(
        env.models.session(
            user_id=1,
            token=admin_token,
            cookie_token=cookie,
            active=True,
            ttl=3600,
            expired_datetime=datetime.now(timezone.utc) + timedelta(hours=1),
            create_user_id=1,
            update_user_id=1,
        )
    )
    admin_headers = {
        "Authorization": f"Bearer {admin_token}",
        "Cookie": f"{env.settings.auth.cookie_name}={cookie}",
    }
    catalog = await client.get("/mcp-admin/tools", headers=admin_headers)
    assert catalog.status_code == 200
    partner_tool = next(
        tool for tool in catalog.json() if tool["name"] == TOOL
    )
    assert partner_tool["app_code"] == "partners"
    assert partner_tool["app_name"]
    assert partner_tool["description"]
    assert partner_tool["annotations"]["readOnlyHint"] is True

    issued = await client.post(
        "/mcp-admin/tokens",
        headers=admin_headers,
        json={
            "label": "MCP test",
            "user_id": owner.id,
            "tools": [TOOL],
        },
    )
    assert issued.status_code == 201
    assert issued.headers["cache-control"] == "no-store"
    token = issued.json()
    assert token["expires_at"] is None
    listed_tokens = await client.get(
        "/mcp-admin/tokens", headers=admin_headers
    )
    assert listed_tokens.status_code == 200
    assert "token" not in listed_tokens.json()[0]
    assert "secret_hash" not in listed_tokens.json()[0]

    headers = {
        "Authorization": f"Bearer {token['token']}",
        "MCP-Protocol-Version": "2026-07-28",
    }
    metadata = {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {},
    }

    async def call():
        return await client.post(
            "/mcp",
            headers={**headers, "Mcp-Method": "tools/call", "Mcp-Name": TOOL},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": TOOL,
                    "arguments": {"query": "synthetic"},
                    "_meta": metadata,
                },
            },
        )

    denied = (await call()).json()["result"]
    assert (
        denied["isError"] and denied["content"][0]["text"] == "Access denied"
    )

    set_access_session(SystemSession(user_id=2))
    await owner.update(env.models.user(role_ids={"selected": [role_id]}))
    result = (await call()).json()["result"]
    assert result["structuredContent"] == {
        "partners": [{"id": partner_id, "name": "MCP synthetic"}]
    }
    assert (
        json.loads(result["content"][0]["text"]) == result["structuredContent"]
    )

    if os.getenv("FARA_MCP_TEST_SDK") == "1":
        from httpx2 import ASGITransport, AsyncClient
        from mcp import Client
        from mcp.client.streamable_http import streamable_http_client

        async with AsyncClient(
            transport=ASGITransport(app=app),
            headers={"Authorization": headers["Authorization"]},
        ) as sdk_http:
            transport = streamable_http_client(
                "http://test/mcp",
                http_client=sdk_http,
            )
            async with Client(transport, mode="auto") as sdk:
                assert sdk.protocol_version == "2026-07-28"
                assert sdk.server_info.name == "FARA CRM"
                assert [
                    item.name for item in (await sdk.list_tools()).tools
                ] == [TOOL]
                called = await sdk.call_tool(TOOL, {"query": "synthetic"})
                assert called.structured_content == result["structuredContent"]

    async with db_pool.acquire() as db:
        await db.execute(
            "UPDATE mcp_tokens SET call_window = date_trunc('minute', now()), "
            "call_count = 60 WHERE id = $1",
            token["id"],
        )
    limited = (await call()).json()["result"]
    assert limited["isError"] and "limit" in limited["content"][0]["text"]

    async with db_pool.acquire() as db:
        await db.execute(
            "UPDATE mcp_tokens SET tools = ARRAY['other'] WHERE id = $1",
            token["id"],
        )
    assert (await call()).json()["error"]["code"] == -32602
    listed = await client.post(
        "/mcp",
        headers={**headers, "Mcp-Method": "tools/list"},
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/list",
            "params": {"_meta": metadata},
        },
    )
    assert listed.json()["result"]["tools"] == []
    async with db_pool.acquire() as db:
        await db.execute(
            "UPDATE users SET active = false WHERE id = $1", owner.id
        )
    assert (await call()).status_code == 401
    async with db_pool.acquire() as db:
        await db.execute(
            "UPDATE users SET active = true WHERE id = $1", owner.id
        )
        await db.execute(
            "UPDATE mcp_tokens SET expires_at = now() - interval '1 day' WHERE id = $1",
            token["id"],
        )
    assert (await call()).status_code == 401
    async with db_pool.acquire() as db:
        await db.execute(
            "UPDATE mcp_tokens SET expires_at = now() + interval '1 day' WHERE id = $1",
            token["id"],
        )
    revoked = await client.delete(
        f"/mcp-admin/tokens/{token['id']}", headers=admin_headers
    )
    assert revoked.status_code == 204
    assert (await call()).status_code == 401
    assert token["token"] not in caplog.text
    assert admin_token not in caplog.text
