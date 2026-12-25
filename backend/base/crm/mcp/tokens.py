import hashlib
import secrets
from typing import TYPE_CHECKING
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from backend.base.system.dotorm.dotorm.access import (
    new_access_memo,
    set_access_session,
)
from backend.base.system.core.exceptions.environment import FaraException

if TYPE_CHECKING:
    from backend.base.system.core.enviroment import Environment


class TokenIssue(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    label: str = Field(min_length=1, max_length=100)
    user_id: int = Field(gt=0)
    tools: list[str] = Field(min_length=1, max_length=100)
    ttl_days: int | None = Field(default=None, ge=1, le=365)


TOKEN_FIELDS = "id, label, user_id, issued_by, tools, created_at, expires_at, revoked_at, last_used_at"


def db(env: "Environment"):
    return env.models.session._get_db_session()


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


async def issue_token(env: "Environment", body: TokenIssue, issuer_id: int):
    secret = "fara_mcp_" + secrets.token_urlsafe(32)
    rows = await db(env).execute(
        f"""
        INSERT INTO mcp_tokens (label, secret_hash, user_id, issued_by, tools, expires_at)
        SELECT %s, %s, id, %s, %s, now() + make_interval(days => %s)
        FROM users WHERE id = %s AND active IS TRUE AND is_admin IS FALSE
        RETURNING {TOKEN_FIELDS}
        """,
        [
            body.label,
            digest(secret),
            issuer_id,
            sorted(set(body.tools)),
            body.ttl_days,
            body.user_id,
        ],
    )
    if not rows:
        raise FaraException(
            {
                "detail": "Select an active non-admin CRM user",
                "status_code": 422,
            }
        )
    return {**rows[0], "token": secret}


async def authenticate(env: "Environment", authorization: str):
    scheme, _, secret = authorization.partition(" ")
    if (
        scheme.lower() == "bearer"
        and secret.startswith("fara_mcp_")
        and len(secret) == 52
    ):
        rows = await db(env).execute(
            """
            SELECT t.id, t.user_id, t.tools
            FROM mcp_tokens t JOIN users u ON u.id = t.user_id
            WHERE t.secret_hash = %s AND t.revoked_at IS NULL AND (t.expires_at IS NULL OR t.expires_at > now())
              AND u.active IS TRUE AND u.is_admin IS FALSE
            """,
            [digest(secret)],
        )
        if rows:
            return rows[0]
    raise HTTPException(
        401, "Invalid MCP token", headers={"WWW-Authenticate": "Bearer"}
    )


async def bind_user(env: "Environment", user_id: int):
    session = env.models.session(
        user_id=env.models.user(id=user_id, is_admin=False)
    )
    session._set_role_codes(
        session, await env.models.user.get_all_role_codes(user_id)
    )
    session._set_team_ids(
        session, await env.models.user.get_all_team_ids(user_id)
    )
    set_access_session(session)
    new_access_memo()


async def mark_used(env: "Environment", token_id: int):
    await db(env).execute(
        """
        UPDATE mcp_tokens SET last_used_at = now()
        WHERE id = %s AND (last_used_at IS NULL OR last_used_at < now() - interval '1 minute')
        """,
        [token_id],
        cursor="void",
    )


async def allow_tool_call(env: "Environment", token_id: int) -> bool:
    rows = await db(env).execute(
        """
        UPDATE mcp_tokens
        SET call_count = CASE WHEN call_window = date_trunc('minute', now())
                              THEN call_count + 1 ELSE 1 END,
            call_window = date_trunc('minute', now())
        WHERE id = %s AND revoked_at IS NULL AND (expires_at IS NULL OR expires_at > now())
          AND (call_window IS DISTINCT FROM date_trunc('minute', now())
               OR call_count < 60)
        RETURNING id
        """,
        [token_id],
    )
    return bool(rows)


MCP_SCHEMA_SQL = """
SELECT pg_advisory_xact_lock(hashtext('fara_mcp_schema_init'));

CREATE TABLE IF NOT EXISTS mcp_tokens (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    label text NOT NULL,
    secret_hash text NOT NULL UNIQUE,
    user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    issued_by bigint REFERENCES users(id) ON DELETE SET NULL,
    tools text[] NOT NULL CHECK (cardinality(tools) > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz,
    revoked_at timestamptz,
    last_used_at timestamptz
);

CREATE INDEX IF NOT EXISTS mcp_tokens_user_id_idx ON mcp_tokens (user_id);

ALTER TABLE mcp_tokens
    ALTER COLUMN expires_at DROP NOT NULL,
    ADD COLUMN IF NOT EXISTS call_window timestamptz,
    ADD COLUMN IF NOT EXISTS call_count integer NOT NULL DEFAULT 0;
"""


async def ensure_mcp_schema(env: "Environment") -> None:
    if not env.settings.mcp.enabled:
        return
    await db(env).execute(MCP_SCHEMA_SQL, cursor="void")
