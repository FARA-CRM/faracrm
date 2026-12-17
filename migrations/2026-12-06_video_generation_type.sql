ALTER TABLE IF EXISTS video_generation ADD COLUMN IF NOT EXISTS generation_type varchar NOT NULL DEFAULT 'video';
