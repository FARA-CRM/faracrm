import base64
import json
import logging
import os
from functools import partial

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from backend.base.crm.auth_token.app import AuthTokenApp
from backend.base.crm.mcp.registry import collect_tools
from backend.base.crm.mcp.tokens import (
    TOKEN_FIELDS,
    TokenIssue,
    allow_tool_call,
    authenticate,
    bind_user,
    db,
    issue_token,
    mark_used,
)
from backend.base.system.dotorm.dotorm.access import (
    AccessDenied,
    clear_access_session,
)

logger = logging.getLogger(__name__)
LEGACY_VERSIONS = ("2025-11-25", "2025-06-18")
MODERN_VERSION = "2026-07-28"
VERSIONS = (MODERN_VERSION, *LEGACY_VERSIONS)
META_PREFIX = "io.modelcontextprotocol/"
SERVER_INFO = {"name": "FARA CRM", "version": "1.0.0"}


def enabled():
    if os.getenv("FARA_MCP_ENABLED") != "1":
        raise HTTPException(404)


async def admin(session=Depends(AuthTokenApp.verify_access)):
    if not session.user_id.is_admin:
        raise HTTPException(403)
    return session.user_id.id


router_public = APIRouter(dependencies=[Depends(enabled)])
router_private = APIRouter(
    prefix="/mcp-admin", dependencies=[Depends(enabled)], tags=["MCP"]
)


@router_private.get("/tools")
async def list_available_tools(request: Request, issuer: int = Depends(admin)):
    return [
        tool.describe()
        for tool in collect_tools(request.app.state.env).values()
    ]


@router_private.post("/tokens", status_code=201)
async def create_token(
    body: TokenIssue,
    request: Request,
    response: Response,
    issuer: int = Depends(admin),
):
    env = request.app.state.env
    if set(body.tools) - collect_tools(env).keys():
        raise HTTPException(422, "Unknown or unavailable MCP tool")
    response.headers["Cache-Control"] = "no-store"
    token = await issue_token(env, body, issuer)
    logger.info(
        "MCP token issued: token_id=%s issuer_id=%s", token["id"], issuer
    )
    return token


@router_private.get("/tokens")
async def list_tokens(
    request: Request, after_id: int = 0, issuer: int = Depends(admin)
):
    return await db(request.app.state.env).execute(
        f"SELECT {TOKEN_FIELDS} FROM mcp_tokens WHERE id > %s ORDER BY id LIMIT 100",
        [after_id],
    )


@router_private.delete("/tokens/{token_id}", status_code=204)
async def revoke_token(
    token_id: int, request: Request, issuer: int = Depends(admin)
):
    rows = await db(request.app.state.env).execute(
        "UPDATE mcp_tokens SET revoked_at = coalesce(revoked_at, now()) WHERE id = %s RETURNING id",
        [token_id],
    )
    if not rows:
        raise HTTPException(404)
    logger.info(
        "MCP token revoked: token_id=%s issuer_id=%s", token_id, issuer
    )
    return Response(status_code=204)


def tool_error(message: str) -> dict:
    return {"isError": True, "content": [{"type": "text", "text": message}]}


def rpc(message_id, *, result=None, error=None, status=200, modern=False):
    body = {"jsonrpc": "2.0", "id": message_id}
    if error is None:
        if modern:
            result = {
                **result,
                "resultType": "complete",
                "_meta": {META_PREFIX + "serverInfo": SERVER_INFO},
            }
        body["result"] = result
    else:
        body["error"] = {"code": error[0], "message": error[1]}
        if len(error) == 3:
            body["error"]["data"] = error[2]
    return JSONResponse(
        body, status_code=status, headers={"Cache-Control": "no-store"}
    )


def validate_modern_request(request, method, params, meta, body_version):
    if not isinstance(body_version, str) or not isinstance(
        meta.get(META_PREFIX + "clientCapabilities"), dict
    ):
        return (-32602, "Missing or invalid MCP request metadata")
    if body_version != request.headers.get("mcp-protocol-version"):
        return (-32020, "MCP-Protocol-Version does not match request metadata")
    if body_version != MODERN_VERSION:
        return (
            -32022,
            "Unsupported protocol version",
            {"supported": list(VERSIONS), "requested": body_version},
        )
    if request.headers.get("mcp-method") != method:
        return (-32020, "Mcp-Method does not match request method")
    if method in ("tools/call", "resources/read", "prompts/get"):
        name = request.headers.get("mcp-name")
        if name and name.startswith("=?base64?") and name.endswith("?="):
            try:
                name = base64.b64decode(name[9:-2], validate=True).decode(
                    "utf-8"
                )
            except ValueError:
                return (-32020, "Invalid Mcp-Name encoding")
        field = "uri" if method == "resources/read" else "name"
        if name is None or name != params.get(field):
            return (-32020, "Mcp-Name does not match request params")
    return None


@router_public.api_route(
    "/mcp", methods=["GET", "DELETE"], include_in_schema=False
)
async def unsupported_transport_method(request: Request):
    if "origin" in request.headers:
        raise HTTPException(403)
    return Response(status_code=405, headers={"Allow": "POST"})


@router_public.post("/mcp")
async def handle_mcp(request: Request):
    if "origin" in request.headers:
        raise HTTPException(403)
    env = request.app.state.env
    token = await authenticate(env, request.headers.get("authorization", ""))
    version = request.headers.get("mcp-protocol-version")

    if (
        request.headers.get("content-type", "")
        .split(";", 1)[0]
        .strip()
        .lower()
        != "application/json"
    ):
        raise HTTPException(415)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 65536:
            raise HTTPException(413)
        body.extend(chunk)
    try:
        message = json.loads(body)
    except (ValueError, RecursionError):
        return rpc(None, error=(-32700, "Parse error"), status=400)
    if (
        not isinstance(message, dict)
        or message.get("jsonrpc") != "2.0"
        or not isinstance(message.get("method"), str)
        or ("id" in message and type(message["id"]) not in (str, int))
    ):
        return rpc(None, error=(-32600, "Invalid Request"), status=400)

    message_id = message.get("id")
    method = message["method"]
    params = message.get("params", {})
    if not isinstance(params, dict):
        return rpc(message_id, error=(-32602, "Invalid params"))

    meta = params.get("_meta")
    meta = meta if isinstance(meta, dict) else {}
    body_version = meta.get(META_PREFIX + "protocolVersion")
    modern = (
        method == "server/discover"
        or META_PREFIX + "protocolVersion" in meta
        or (version is not None and version not in LEGACY_VERSIONS)
    )
    reply = partial(rpc, message_id, modern=modern)
    if modern:
        if message_id is None:
            raise HTTPException(400, "Modern MCP over HTTP requires a request")
        error = validate_modern_request(
            request, method, params, meta, body_version
        )
        if error is not None:
            return reply(error=error, status=400)
        if method == "server/discover":
            return reply(
                result={
                    "supportedVersions": [MODERN_VERSION],
                    "capabilities": {"tools": {}},
                    "ttlMs": 0,
                    "cacheScope": "private",
                }
            )
        if method == "initialize":
            return reply(error=(-32601, "Method not found"))
    else:
        if message_id is None:
            return Response(status_code=202)
        if method != "initialize" and version is None:
            raise HTTPException(400, "MCP-Protocol-Version is required")

    await mark_used(env, token["id"])
    if method == "initialize":
        requested = params.get("protocolVersion")
        info = params.get("clientInfo")
        if (
            not isinstance(requested, str)
            or not isinstance(params.get("capabilities"), dict)
            or not isinstance(info, dict)
            or not all(
                isinstance(info.get(key), str) for key in ("name", "version")
            )
        ):
            return reply(error=(-32602, "Invalid initialize params"))
        return reply(
            result={
                "protocolVersion": (
                    requested
                    if requested in LEGACY_VERSIONS
                    else LEGACY_VERSIONS[0]
                ),
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        )
    if method == "ping":
        return reply(result={})

    tools = {
        name: tool
        for name, tool in collect_tools(env).items()
        if name in token["tools"]
    }
    if method == "tools/list":
        result = {"tools": [tool.describe() for tool in tools.values()]}
        if modern:
            result.update(ttlMs=0, cacheScope="private")
        return reply(result=result)
    if method != "tools/call":
        return reply(error=(-32601, "Method not found"))
    name = params.get("name")
    tool = tools.get(name) if isinstance(name, str) else None
    if tool is None:
        return reply(error=(-32602, "Tool unavailable"))
    arguments = params.get("arguments", {})
    if not isinstance(arguments, dict):
        return reply(error=(-32602, "Arguments must be an object"))

    try:
        args = tool.input_model.model_validate(arguments)
    except ValidationError as exc:
        fields = sorted(
            {
                str(error["loc"][0])
                for error in exc.errors(include_input=False)
                if error["loc"]
                and error["loc"][0] in tool.input_model.model_fields
            }
        )
        details = f": {', '.join(fields)}" if fields else ""
        return reply(result=tool_error("Invalid tool arguments" + details))

    if not await allow_tool_call(env, token["id"]):
        return reply(
            result=tool_error(
                "Tool call limit reached or token no longer active"
            ),
        )

    outcome = "error"
    try:
        await bind_user(env, token["user_id"])
        output = await tool.handler(env, args)
        data = tool.output_model.model_validate(output).model_dump(mode="json")
        result = {
            "content": [
                {"type": "text", "text": json.dumps(data, ensure_ascii=False)}
            ],
            "structuredContent": data,
        }
        outcome = "ok"
    except AccessDenied:
        result = tool_error("Access denied")
        outcome = "denied"
    except Exception:
        result = tool_error("CRM tool failed")
    finally:
        clear_access_session()
        logger.info(
            "MCP tool call: token_id=%s user_id=%s tool=%s outcome=%s",
            token["id"],
            token["user_id"],
            name,
            outcome,
        )
    return reply(result=result)
