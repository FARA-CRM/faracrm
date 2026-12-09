"""Forward private MAX polling events to FARA using the last committed marker."""

from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import time
from urllib.request import Request, urlopen


def normalize(event, bot_id):
    kind = event.get("update_type")
    if kind == "message_created":
        message = event.get("message") or {}
        sender = message.get("sender") or {}
        recipient = message.get("recipient") or {}
        if (recipient.get("chat_type") == "dialog" and recipient.get("chat_id")
                and sender.get("user_id") and sender["user_id"] != bot_id and not sender.get("is_bot")
                and (message.get("body") or {}).get("mid")):
            return event
    if kind == "message_callback":
        callback = event.get("callback") or {}
        sender = callback.get("user") or {}
        recipient = (event.get("message") or {}).get("recipient") or {}
        payload = callback.get("payload")
        if (isinstance(payload, str) and payload.startswith("moroz-gallery:") and callback.get("callback_id")
                and recipient.get("chat_type") == "dialog" and recipient.get("chat_id")
                and sender.get("user_id") and sender["user_id"] != bot_id and not sender.get("is_bot")):
            return event
    if kind != "bot_started":
        return None
    sender = event.get("user") or {}
    chat = event.get("chat_id")
    stamp = event.get("timestamp")
    if not chat or not stamp or not sender.get("user_id") or sender["user_id"] == bot_id or sender.get("is_bot"):
        return None
    digest = sha256(f"{chat}:{sender['user_id']}:{stamp}".encode()).hexdigest()
    return {
        "update_type": "message_created",
        "timestamp": stamp,
        "message": {
            "sender": sender,
            "recipient": {"chat_id": chat, "chat_type": "dialog", "user_id": sender["user_id"]},
            "timestamp": stamp,
            "body": {"mid": "moroz-start:" + digest, "text": "/start"},
        },
    }


def deliver(url, event):
    req = Request(url, data=json.dumps(event).encode(), headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=25) as response:
        if not json.load(response).get("ok"):
            raise ValueError("FARA did not accept the event")


def run(client, bot_id, url, queue, initial_marker):
    with closing(sqlite3.connect(queue)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS cursor (id INTEGER PRIMARY KEY, marker INTEGER NOT NULL)")
            if initial_marker is not None:
                db.execute("INSERT OR IGNORE INTO cursor VALUES (1, ?)", (initial_marker,))
        forwarded = 0
        while True:
            try:
                row = db.execute("SELECT marker FROM cursor WHERE id=1").fetchone()
                params = {"limit": 50, "timeout": 12, "types": "bot_started,message_created,message_callback"}
                if row:
                    params["marker"] = row[0]
                batch = client.request("GET", "/updates", params=params, timeout=22)
                if type(batch.get("marker")) is not int or not isinstance(batch.get("updates"), list):
                    raise ValueError("MAX returned an invalid polling batch")
                delivered = 0
                for event in batch["updates"]:
                    update = normalize(event, bot_id)
                    if update:
                        deliver(url, update)
                        delivered += 1
                with db:
                    db.execute("INSERT INTO cursor VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET marker=excluded.marker",
                               (batch["marker"],))
                forwarded += delivered
                if delivered or not Path("/state/ready").is_file():
                    Path("/state/ready").touch()
                    print(f"MAX polling ready; forwarded={forwarded}", flush=True)
            except Exception as error:
                if getattr(error, "code", None) in (401, 403, 409):
                    Path("/state/ready").unlink(missing_ok=True)
                    print(f"MAX relay stopped: HTTP {error.code}", flush=True)
                    raise SystemExit(1) from None
                Path("/state/ready").unlink(missing_ok=True)
                print(f"MAX relay retry: {type(error).__name__}", flush=True)
                time.sleep(3)


if __name__ == "__main__":
    from backend.maxchat.client import MaxClient

    config = json.loads(Path("/state/config.json").read_text())
    Path("/state/ready").unlink(missing_ok=True)
    client = MaxClient(config["token"], config.get("certificate") or None)
    if client.request("GET", "/subscriptions").get("subscriptions"):
        raise SystemExit("MAX already has a webhook subscription")
    identity = client.request("GET", "/me")
    if identity["user_id"] != config["bot_id"]:
        raise SystemExit("Unexpected MAX bot identity")
    run(client, identity["user_id"], config["webhook"], "/state/cursor.sqlite3", config.get("marker"))
