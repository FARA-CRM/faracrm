ALTER TABLE chat_connector
    ADD COLUMN IF NOT EXISTS telegram_proxy_url varchar(500);

ALTER TABLE IF EXISTS payment
    ADD COLUMN IF NOT EXISTS request_key varchar(64);
