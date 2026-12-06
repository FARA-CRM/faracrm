"""Temporary, restricted Telegram long polling into the local FARA webhook."""

from contextlib import closing
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = "https://api.telegram.org"
SENDS = {"sendMessage", "sendPhoto", "sendVideo", "sendVideoNote", "sendDocument"}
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


class TelegramRelay:
    def __init__(self, config, queue):
        self.token = config["token"]
        self.relay_key = config["relay_key"]
        self.webhook = config["webhook"]
        self.admins = {str(value) for value in config["admins"]}
        self.queue = queue
        self.health = "starting"
        with closing(sqlite3.connect(queue)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS updates (id INTEGER PRIMARY KEY, payload TEXT NOT NULL, state TEXT NOT NULL)")

    def poll(self):
        while True:
            try:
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
                    chat = update.get("message", {}).get("chat", {})
                    state = "pending" if chat.get("type") == "private" and str(chat.get("id")) in self.admins else "held"
                    db.execute("INSERT OR IGNORE INTO updates VALUES (?, ?, ?)",
                               (update["update_id"], json.dumps(update), state))
            self.health = "polling"
            for update_id, payload in list(db.execute("SELECT id,payload FROM updates WHERE state='pending' ORDER BY id")):
                code, _, body = upstream(self.webhook, data=payload.encode(),
                                         headers={"Content-Type": "application/json"})
                if code != 200 or not json.loads(body).get("ok"):
                    continue
                with db:
                    db.execute("UPDATE updates SET state='forwarded' WHERE id=?", (update_id,))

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
                if chat_id(body, content_type) not in self.admins:
                    return 403, "application/json", b'{"ok":false,"description":"Chat is outside the local test scope"}'
                headers["Content-Type"] = content_type
            elif method != "GET" or operation not in {"getMe", "getFile"}:
                return 403, "application/json", b'{"ok":false,"description":"Unsupported operation"}'
            url = f"{API}/bot{self.token}/{operation}"
            if target.query:
                url += "?" + target.query
        else:
            return 404, "application/json", b'{"ok":false}'
        return upstream(url, data=body, headers=headers)


if __name__ == "__main__":
    relay = TelegramRelay(json.loads(Path("/state/config.json").read_text(encoding="utf-8")), "/state/updates.sqlite3")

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
