"""HTTP stand-ins for Telegram and MAX on the isolated 8951 network."""

import itertools
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO

from PIL import Image

sequence = itertools.count(10000)
image = BytesIO()
Image.new("RGB", (320, 320), "#d8edf8").save(image, format="PNG")


class Provider(BaseHTTPRequestHandler):
    def answer(self, data, mime="application/json"):
        body = json.dumps(data).encode() if mime == "application/json" else data
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/chats/"):
            dialog = int(self.path.rsplit("/", 1)[-1])
            return self.answer({"chat_id": dialog, "type": "dialog", "status": "active",
                                "dialog_with_user": {"user_id": dialog - 1000000000, "is_bot": False}})
        if self.path.startswith("/file/") or self.path.startswith("/material.png"):
            return self.answer(image.getvalue(), "image/png")
        if "getFile" in self.path:
            return self.answer({"ok": True, "result": {"file_path": "material.png"}})
        if "getMe" in self.path:
            return self.answer({"ok": True, "result": {"id": 90001, "is_bot": True, "username": "moroz_fixture"}})
        self.answer({"user_id": 90002, "name": "Moroz fixture"})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        counter = next(sequence)
        if "getFile" in self.path:
            return self.answer({"ok": True, "result": {"file_path": "material.png"}})
        if self.path.startswith("/uploads?"):
            kind = self.path.split("type=", 1)[-1]
            return self.answer({"url": f"http://moroz-native-provider-fixture:8760/upload-target/{kind}"})
        if self.path.startswith("/upload-target/") and not self.path.endswith("/image"):
            return self.answer({"token": f"fixture-file-{counter}"})
        if self.path == "/upload-target/image":
            return self.answer({"photos": {"fixture": {"token": f"fixture-photo-{counter}"}}})
        if "sendMessage" in self.path or "sendPhoto" in self.path or "sendVideo" in self.path or "sendDocument" in self.path:
            return self.answer({"ok": True, "result": {"message_id": counter}})
        self.answer({"message": {"body": {"mid": f"fixture-out-{counter}"}}})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8760), Provider).serve_forever()
