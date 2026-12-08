"""Telegram long polling with a durable queue and private-chat delivery into FARA."""

import argparse
from contextlib import closing
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
from pathlib import Path
import sqlite3
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = "https://api.telegram.org"
SENDS = {"sendMessage", "sendPhoto", "sendVideo", "sendVideoNote", "sendVoice", "sendDocument", "editMessageMedia"}
READS = {"getMe", "getFile", "getMyDescription", "getWebhookInfo", "getUserProfilePhotos"}
LIMIT = 64 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


opener = build_opener(NoRedirect())


def upstream(url, *, data=None, headers=None, timeout=30):
    try:
        reply = opener.open(Request(url, data=data, headers=headers or {}), timeout=timeout)
    except HTTPError as exc:
        reply = exc
    with reply:
        body = reply.read(LIMIT + 1)
        if len(body) > LIMIT:
            raise ValueError("Upstream body is too large")
        return reply.status, reply.headers.get("Content-Type", "application/json"), body


def chat_id(body, content_type):
    if content_type.startswith("multipart/form-data"):
        message = BytesParser(policy=policy.default).parsebytes(
            b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + body,
        )
        values = [part.get_content() for part in message.iter_parts()
                  if part.get_param("name", header="content-disposition") == "chat_id"]
        return values[0].strip() if len(values) == 1 and isinstance(values[0], str) else None
    if content_type.startswith("application/json"):
        return str(json.loads(body).get("chat_id"))
    values = parse_qs(body.decode()).get("chat_id", [])
    return values[0] if len(values) == 1 else None


def private_message_chat(update):
    callback = update.get("callback_query", {})
    message = update.get("message") or callback.get("message", {})
    chat = message.get("chat", {})
    if callback and callback.get("from", {}).get("id") != chat.get("id"):
        return None
    return str(chat["id"]) if chat.get("type") == "private" and "id" in chat else None


class TelegramRelay:
    def __init__(self, config, queue):
        self.token = config["token"]
        self.relay_key = config["relay_key"]
        self.webhook = config["webhook"]
        self.admins = {str(value) for value in config["admins"]}
        self.all_private_chats = config.get("all_private_chats") is True
        self.queue = queue
        self.health = "starting"
        with closing(sqlite3.connect(queue)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS updates (id INTEGER PRIMARY KEY, payload TEXT NOT NULL, state TEXT NOT NULL)")

    def allows(self, recipient):
        return recipient in self.admins or (
            self.all_private_chats and recipient is not None
            and re.fullmatch(r"[1-9][0-9]{0,15}", recipient) is not None
        )

    def poll(self):
        while True:
            try:
                if Path("/state/outbound-only").exists():
                    with closing(sqlite3.connect(self.queue)) as db:
                        self.forward_pending(db)
                    self.health = "outbound_only"
                    time.sleep(2)
                    continue
                self.poll_once()
                if self.health in {"telegram_401", "telegram_403", "telegram_409"}:
                    return
            except (OSError, ValueError, KeyError) as exc:
                self.health = type(exc).__name__
                time.sleep(3)

    def poll_once(self):
        with closing(sqlite3.connect(self.queue)) as db:
            offset, = db.execute("SELECT coalesce(max(id)+1,0) FROM updates").fetchone()
            status, _, data = upstream(f"{API}/bot{self.token}/getUpdates", data=json.dumps({
                "offset": offset, "timeout": 12, "allowed_updates": ["message", "callback_query"],
            }).encode(), headers={"Content-Type": "application/json"})
            if status != 200:
                self.health = f"telegram_{status}"
                time.sleep(5)
                return
            with db:
                for update in json.loads(data)["result"]:
                    state = "pending" if self.allows(private_message_chat(update)) else "held"
                    db.execute("INSERT OR IGNORE INTO updates VALUES (?, ?, ?)",
                               (update["update_id"], json.dumps(update), state))
            self.health = "polling"
            self.forward_pending(db)

    def forward_pending(self, db):
        paused_chats = set()
        rows = list(db.execute("SELECT id,payload,state FROM updates WHERE state IN ('held','pending') ORDER BY id"))
        for update_id, payload, state in rows:
            recipient = private_message_chat(json.loads(payload))
            if state == "held":
                if self.all_private_chats and self.allows(recipient):
                    with db:
                        db.execute("UPDATE updates SET state='pending' WHERE id=? AND state='held'", (update_id,))
                else:
                    if self.allows(recipient):
                        paused_chats.add(recipient)
                    continue
            if not self.allows(recipient):
                with db:
                    db.execute("UPDATE updates SET state='held' WHERE id=? AND state='pending'", (update_id,))
                continue
            if recipient in paused_chats:
                continue
            try:
                code, _, body = upstream(self.webhook, data=payload.encode(),
                                         headers={"Content-Type": "application/json"})
                accepted = code == 200 and json.loads(body).get("ok")
            except (OSError, ValueError):
                accepted = False
            if not accepted:
                paused_chats.add(recipient)
                continue
            callback = json.loads(payload).get("callback_query", {})
            if callback.get("id"):
                try:
                    upstream(f"{API}/bot{self.token}/answerCallbackQuery",
                             data=json.dumps({"callback_query_id": callback["id"]}).encode(),
                             headers={"Content-Type": "application/json"}, timeout=5)
                except (OSError, ValueError):
                    pass
            with db:
                db.execute("UPDATE updates SET state='forwarded' WHERE id=? AND state='pending'", (update_id,))

    def requeue(self, recipient):
        if not self.allows(recipient):
            raise ValueError("This chat is outside the configured relay scope")
        with closing(sqlite3.connect(self.queue)) as db, db:
            rows = db.execute("SELECT id,payload FROM updates WHERE state='held' ORDER BY id")
            ids = [(update_id,) for update_id, payload in rows
                   if private_message_chat(json.loads(payload)) == recipient]
            db.executemany("UPDATE updates SET state='pending' WHERE id=? AND state='held'", ids)
        return len(ids)

    def handle(self, request, method):
        if request.path == "/health":
            with closing(sqlite3.connect(self.queue)) as db:
                counts = dict(db.execute("SELECT state,count(*) FROM updates GROUP BY state"))
            return 200, "application/json", json.dumps({"state": self.health, "queue": counts}).encode()
        target = urlsplit(request.path)
        prefix = f"/bot{self.relay_key}/"
        file_prefix = f"/file/bot{self.relay_key}/"
        body, headers = None, {}
        if method == "GET" and target.path.startswith(file_prefix):
            file_path = target.path.removeprefix(file_prefix)
            if not file_path or any(segment in ("", ".", "..") or "%" in segment for segment in file_path.split("/")):
                raise ValueError("Invalid file path")
            url = f"{API}/file/bot{self.token}/{file_path}"
        elif target.path.startswith(prefix):
            operation = target.path.removeprefix(prefix)
            if method == "POST" and operation in SENDS:
                size = int(request.headers.get("Content-Length", "0"))
                if not 0 < size <= LIMIT:
                    raise ValueError("Invalid request size")
                body = request.rfile.read(size)
                content_type = request.headers.get("Content-Type", "")
                if not self.allows(chat_id(body, content_type)):
                    return 403, "application/json", b'{"ok":false,"description":"Chat is outside the configured relay scope"}'
                headers["Content-Type"] = content_type
            elif operation in READS:
                if method == "POST":
                    size = int(request.headers.get("Content-Length", "0"))
                    if not 0 <= size <= 4096:
                        raise ValueError("Invalid request size")
                    body = request.rfile.read(size)
                    headers["Content-Type"] = request.headers.get(
                        "Content-Type", "application/x-www-form-urlencoded"
                    )
            else:
                return 403, "application/json", b'{"ok":false,"description":"Unsupported operation"}'
            url = f"{API}/bot{self.token}/{operation}"
            if target.query:
                url += "?" + target.query
        else:
            return 404, "application/json", b'{"ok":false}'
        return upstream(url, data=body, headers=headers)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requeue-chat", help="Requeue held messages for one approved private chat")
    args = parser.parse_args()
    relay = TelegramRelay(json.loads(Path("/state/config.json").read_text(encoding="utf-8")), "/state/updates.sqlite3")
    if args.requeue_chat:
        try:
            print(json.dumps({"requeued": relay.requeue(args.requeue_chat)}))
        except ValueError as exc:
            parser.error(str(exc))
        raise SystemExit(0)

    class Handler(BaseHTTPRequestHandler):
        def serve(self, method):
            try:
                status, content_type, body = relay.handle(self, method)
            except (OSError, ValueError):
                status, content_type, body = 502, "application/json", b'{"ok":false,"description":"Relay request failed"}'
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.serve("GET")

        def do_POST(self):
            self.serve("POST")

        def log_message(self, *_):
            pass

    threading.Thread(target=relay.poll, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8761), Handler).serve_forever()
