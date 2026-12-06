import json
import logging
import os

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from backend.base.crm.auth_token.app import AuthTokenApp
from backend.base.crm.mcp.registry import collect_tools
from backend.base.crm.mcp.tokens import (
    TOKEN_FIELDS,
    TokenIssue,
    authenticate,
    bind_user,
    db,
    issue_token,
    mark_used,
)
from backend.base.system.dotorm.dotorm.access import AccessDenied, clear_access_session

logger = logging.getLogger(__name__)
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")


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
    return [tool.describe() for tool in collect_tools(request.app.state.env).values()]


@router_private.post("/tokens", status_code=201)
async def create_token(
    body: TokenIssue, request: Request, response: Response, issuer: int = Depends(admin)
):
    env = request.app.state.env
    if set(body.tools) - collect_tools(env).keys():
        raise HTTPException(422, "Unknown or unavailable MCP tool")
    response.headers["Cache-Control"] = "no-store"
    token = await issue_token(env, body, issuer)
    logger.info("MCP token issued: token_id=%s issuer_id=%s", token["id"], issuer)
    return token


@router_private.get("/tokens")
async def list_tokens(request: Request, after_id: int = 0, issuer: int = Depends(admin)):
    return await db(request.app.state.env).execute(
        f"SELECT {TOKEN_FIELDS} FROM mcp_tokens WHERE id > %s ORDER BY id LIMIT 100",
        [after_id],
    )


@router_private.delete("/tokens/{token_id}", status_code=204)
async def revoke_token(token_id: int, request: Request, issuer: int = Depends(admin)):
    rows = await db(request.app.state.env).execute(
        "UPDATE mcp_tokens SET revoked_at = coalesce(revoked_at, now()) WHERE id = %s RETURNING id",
        [token_id],
    )
    if not rows:
        raise HTTPException(404)
    logger.info("MCP token revoked: token_id=%s issuer_id=%s", token_id, issuer)
    return Response(status_code=204)


def rpc(message_id, *, result=None, error=None, status=200):
    body = {"jsonrpc": "2.0", "id": message_id}
    if error is None:
        body["result"] = result
    else:
        body["error"] = {"code": error[0], "message": error[1]}
    return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})


@router_public.api_route("/mcp", methods=["GET", "DELETE"], include_in_schema=False)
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
    if version is not None and version not in VERSIONS:
        raise HTTPException(400, "Unsupported MCP protocol version")
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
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
    if "id" not in message:
        return Response(status_code=202)
    message_id = message["id"]
    method = message["method"]
    params = message.get("params", {})
    if not isinstance(params, dict):
        return rpc(message_id, error=(-32602, "Invalid params"))

    await mark_used(env, token["id"])
    if method == "initialize":
        requested = params.get("protocolVersion")
        return rpc(message_id, result={
            "protocolVersion": requested if requested in VERSIONS else VERSIONS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "FARA CRM", "version": "1.0.0"},
        })
    if method == "ping":
        return rpc(message_id, result={})

    tools = {name: tool for name, tool in collect_tools(env).items() if name in token["tools"]}
    if method == "tools/list":
        return rpc(message_id, result={"tools": [tool.describe() for tool in tools.values()]})
    if method != "tools/call":
        return rpc(message_id, error=(-32601, "Method not found"))
    name = params.get("name")
    tool = tools.get(name) if isinstance(name, str) else None
    if tool is None:
        return rpc(message_id, error=(-32602, "Tool unavailable"))
    try:
        args = tool.schema.model_validate(params.get("arguments", {}))
    except ValidationError:
        return rpc(message_id, error=(-32602, "Invalid tool arguments"))

    outcome = "error"
    try:
        await bind_user(env, token["user_id"])
        data = await tool.handler(env, args)
        result = {
            "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
            "structuredContent": data,
        }
        outcome = "ok"
    except AccessDenied:
        result = {"isError": True, "content": [{"type": "text", "text": "Access denied"}]}
        outcome = "denied"
    except Exception:
        result = {"isError": True, "content": [{"type": "text", "text": "CRM tool failed"}]}
    finally:
        clear_access_session()
        logger.info(
            "MCP tool call: token_id=%s user_id=%s tool=%s outcome=%s",
            token["id"], token["user_id"], name, outcome,
        )
    return rpc(message_id, result=result)
