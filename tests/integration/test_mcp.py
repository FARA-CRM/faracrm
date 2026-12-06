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


@pytest.fixture
async def mcp_schema(db_pool):
    async with db_pool.acquire() as db:
        await db.execute(MIGRATION.read_text(encoding="utf-8"))
    yield
    # The shared test reset resets sequences of migration-managed tables,
    # but does not truncate tables outside the DotORM model registry.
    async with db_pool.acquire() as db:
        await db.execute(
            "DELETE FROM mcp_tokens WHERE label IN ('MCP test', 'MCP isolation', 'MCP cards')"
        )


async def test_mcp_with_real_acl_and_token_lifecycle(
    app,
    client,
    test_env,
    db_pool,
    user_factory,
    monkeypatch,
    caplog,
    mcp_schema,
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


async def test_mcp_enforces_record_rules_field_access_and_current_roles(
    client, test_env, user_factory, monkeypatch, mcp_schema
):
    from backend.base.crm.mcp.tokens import TokenIssue, issue_token

    env = test_env
    set_access_checker(SecurityAccessChecker(env))
    monkeypatch.setenv("FARA_MCP_ENABLED", "1")
    set_access_session(SystemSession(user_id=2))

    owner = await user_factory(name="MCP owner")
    colleague = await user_factory(name="MCP colleague")
    role_id = await env.models.role.create(
        env.models.role(name="MCP own partners", code="mcp_own_partners")
    )
    model_id = await env.models.model.create(env.models.model(name="partner"))
    await env.models.access_list.create(
        env.models.access_list(
            name="Read partners with MCP",
            model_id=model_id,
            role_id=role_id,
            perm_read=True,
            active=True,
        )
    )
    await env.models.rule.create(
        env.models.rule(
            name="Read only owned partners",
            model_id=model_id,
            role_id=role_id,
            domain=[["user_id", "=", "{{user_id}}"]],
            perm_read=True,
            active=True,
        )
    )
    await owner.update(env.models.user(role_ids={"selected": [role_id]}))
    owned_name = "MCP isolation owned"
    foreign_name = "MCP isolation foreign"
    own_id = await env.models.partner.create(
        env.models.partner(name=owned_name, user_id=owner.id)
    )
    await env.models.partner.create(
        env.models.partner(name=foreign_name, user_id=colleague.id)
    )
    token = await issue_token(
        env,
        TokenIssue(label="MCP isolation", user_id=owner.id, tools=[TOOL]),
        issuer_id=1,
    )

    async def search(query: str) -> dict:
        response = await client.post(
            "/mcp",
            headers={
                "Authorization": f"Bearer {token['token']}",
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/call",
                "Mcp-Name": TOOL,
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": TOOL,
                    "arguments": {"query": query},
                    "_meta": {
                        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                        "io.modelcontextprotocol/clientCapabilities": {},
                    },
                },
            },
        )
        assert response.status_code == 200
        return response.json()["result"]

    visible = await search("MCP isolation")
    assert visible["structuredContent"] == {
        "partners": [{"id": own_id, "name": owned_name}]
    }
    assert foreign_name not in visible["content"][0]["text"]
    assert (await search(foreign_name))["structuredContent"] == {
        "partners": []
    }

    # The production tool both selects and filters on name. Restrict its
    # read permission for this test so the real ORM must reject that filter.
    name_field = env.models.partner.get_fields()["name"]
    with monkeypatch.context() as field_acl:
        field_acl.setattr(
            name_field, "_role_acl", {"read": ["mcp_name_reader"]}
        )
        hidden = await search(owned_name)
        assert hidden["isError"] is True
        assert "structuredContent" not in hidden
        assert owned_name not in hidden["content"][0]["text"]

    # Same token and valid search immediately before and after role removal.
    assert (await search(owned_name))["structuredContent"] == visible[
        "structuredContent"
    ]
    set_access_session(SystemSession(user_id=2))
    await owner.update(env.models.user(role_ids={"unselected": [role_id]}))
    denied = await search(owned_name)
    assert denied["isError"] is True
    assert "structuredContent" not in denied
    assert denied["content"][0]["text"] == "Access denied"


async def test_mcp_cards_overdue_and_sku_respect_owner_scope(
    client,
    test_env,
    user_factory,
    lead_factory,
    sale_factory,
    monkeypatch,
    mcp_schema,
):
    from backend.base.crm.mcp.tokens import TokenIssue, issue_token

    env = test_env
    set_access_checker(SecurityAccessChecker(env))
    set_access_session(SystemSession(user_id=2))
    monkeypatch.setenv("FARA_MCP_ENABLED", "1")
    owner = await user_factory(name="MCP card owner")
    colleague = await user_factory(name="MCP card colleague")
    role = await env.models.role.create(
        env.models.role(name="MCP cards", code="mcp_cards")
    )
    await owner.update(env.models.user(role_ids={"selected": [role]}))
    for model_name in (
        "partner",
        "lead",
        "sale",
        "task",
        "task_stage",
        "product",
    ):
        model = await env.models.model.create(
            env.models.model(name=model_name)
        )
        await env.models.access_list.create(
            env.models.access_list(
                name=f"MCP read {model_name}",
                model_id=model,
                role_id=role,
                perm_read=True,
                active=True,
            )
        )
        if model_name in ("partner", "lead", "sale", "task"):
            await env.models.rule.create(
                env.models.rule(
                    name=f"MCP own {model_name}",
                    model_id=model,
                    role_id=role,
                    domain=[["user_id", "=", "{{user_id}}"]],
                    perm_read=True,
                    active=True,
                )
            )

    project = await env.models.project.create(
        env.models.project(name="MCP project")
    )
    open_stage = await env.models.task_stage.create(
        env.models.task_stage(name="Open")
    )
    closed_stage = await env.models.task_stage.create(
        env.models.task_stage(name="Closed", is_closed=True)
    )
    past = datetime.now(timezone.utc) - timedelta(days=2)
    future = past + timedelta(days=5)

    async def create_task(
        user_id, name, stage=open_stage, deadline=past, active=True
    ):
        return await env.models.task.create(
            env.models.task(
                name=name,
                project_id=project,
                stage_id=stage,
                user_id=user_id,
                date_deadline=deadline,
                active=active,
            )
        )

    pairs = {}
    for who, suffix in ((owner, "own"), (colleague, "foreign")):
        partner = await env.models.partner.create(
            env.models.partner(name=f"Card {suffix}", user_id=who.id)
        )
        lead = await lead_factory(name=f"Lead {suffix}", user_id=who.id)
        sale = await sale_factory(name=f"Sale {suffix}", user_id=who.id)
        task = await create_task(who.id, f"Task {suffix}")
        pairs[suffix] = {
            "partners": partner,
            "leads": lead.id,
            "sales": sale.id,
            "task": task,
        }

    await create_task(owner.id, "Closed overdue", stage=closed_stage)
    await create_task(owner.id, "Future", deadline=future)
    await create_task(owner.id, "Archived overdue", active=False)
    await create_task(owner.id, "Unset deadline", deadline=None)
    sku = "MCP-SKU-10"
    product = await env.models.product.create(
        env.models.product(name="Exact SKU", default_code=sku)
    )
    await env.models.product.create(
        env.models.product(name="Other SKU", default_code=sku + "1")
    )
    await env.models.product.create(
        env.models.product(name="Archived SKU", default_code=sku, active=False)
    )

    token = await issue_token(
        env,
        TokenIssue(
            label="MCP cards",
            user_id=owner.id,
            tools=[f"fara_{app}_get" for app in pairs["own"]]
            + ["fara_task_overdue", "fara_products_search_sku"],
        ),
        issuer_id=1,
    )

    async def call(tool, arguments):
        response = await client.post(
            "/mcp",
            headers={
                "Authorization": f"Bearer {token['token']}",
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/call",
                "Mcp-Name": tool,
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": tool,
                    "arguments": arguments,
                    "_meta": {
                        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                        "io.modelcontextprotocol/clientCapabilities": {},
                    },
                },
            },
        )
        assert response.status_code == 200
        return response.json()["result"]

    for app, own_id in pairs["own"].items():
        tool = f"fara_{app}_get"
        own = await call(tool, {"id": own_id})
        assert own["structuredContent"]["record"]["id"] == own_id
        foreign = await call(tool, {"id": pairs["foreign"][app]})
        missing = await call(tool, {"id": 999_999})
        assert foreign == missing
        assert foreign["structuredContent"] == {"record": None}
        assert json.loads(foreign["content"][0]["text"]) == {"record": None}

    overdue = await call("fara_task_overdue", {})
    assert [row["id"] for row in overdue["structuredContent"]["tasks"]] == [
        pairs["own"]["task"]
    ]
    products = await call("fara_products_search_sku", {"sku": sku})
    assert [
        row["id"] for row in products["structuredContent"]["products"]
    ] == [product]
