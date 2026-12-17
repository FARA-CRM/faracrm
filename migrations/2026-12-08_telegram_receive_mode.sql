ALTER TABLE chat_connector
    ADD COLUMN IF NOT EXISTS telegram_receive_mode varchar DEFAULT 'webhook';
