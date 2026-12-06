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
