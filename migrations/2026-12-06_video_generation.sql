-- Optional schema preflight for installs with DotORM schema sync disabled.
BEGIN;

CREATE TABLE IF NOT EXISTS video_generation (
    create_user_id integer CONSTRAINT fk_video_generation_create_user_id REFERENCES users(id) ON DELETE SET NULL,
    create_datetime timestamptz,
    update_user_id integer CONSTRAINT fk_video_generation_update_user_id REFERENCES users(id) ON DELETE SET NULL,
    update_datetime timestamptz,
    id serial PRIMARY KEY,
    request_id varchar(36) NOT NULL UNIQUE,
    provider varchar(20) NOT NULL,
    model varchar(100) NOT NULL,
    prompt text NOT NULL,
    status varchar(20) NOT NULL,
    external_id varchar(200),
    error varchar(120),
    next_poll timestamptz,
    attempts integer
);
CREATE INDEX IF NOT EXISTS idx_video_generation_create_user_id ON video_generation (create_user_id);
CREATE INDEX IF NOT EXISTS idx_video_generation_update_user_id ON video_generation (update_user_id);
CREATE INDEX IF NOT EXISTS idx_video_generation_status ON video_generation (status);

CREATE TABLE IF NOT EXISTS video_minimax_settings (
    create_user_id integer CONSTRAINT fk_video_minimax_settings_create_user_id REFERENCES users(id) ON DELETE SET NULL,
    create_datetime timestamptz,
    update_user_id integer CONSTRAINT fk_video_minimax_settings_update_user_id REFERENCES users(id) ON DELETE SET NULL,
    update_datetime timestamptz,
    id serial PRIMARY KEY,
    encrypted_credentials text
);
CREATE INDEX IF NOT EXISTS idx_video_minimax_settings_create_user_id ON video_minimax_settings (create_user_id);
CREATE INDEX IF NOT EXISTS idx_video_minimax_settings_update_user_id ON video_minimax_settings (update_user_id);

CREATE TABLE IF NOT EXISTS video_kling_settings (
    create_user_id integer CONSTRAINT fk_video_kling_settings_create_user_id REFERENCES users(id) ON DELETE SET NULL,
    create_datetime timestamptz,
    update_user_id integer CONSTRAINT fk_video_kling_settings_update_user_id REFERENCES users(id) ON DELETE SET NULL,
    update_datetime timestamptz,
    id serial PRIMARY KEY,
    encrypted_credentials text
);
CREATE INDEX IF NOT EXISTS idx_video_kling_settings_create_user_id ON video_kling_settings (create_user_id);
CREATE INDEX IF NOT EXISTS idx_video_kling_settings_update_user_id ON video_kling_settings (update_user_id);

COMMIT;
