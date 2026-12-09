"""HTTP stand-ins for Telegram and MAX on the isolated 8951 network."""

import itertools
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from functools import lru_cache
from subprocess import check_output

from PIL import Image

sequence = itertools.count(10000)
image = BytesIO()
Image.new("RGB", (320, 320), "#d8edf8").save(image, format="PNG")


@lru_cache(maxsize=1)
def square_video():
    return check_output([
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=white:s=128x128:d=1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "frag_keyframe+empty_moov",
        "-f", "mp4", "pipe:1",
    ])


class Provider(BaseHTTPRequestHandler):
    def answer(self, data, mime="application/json"):
        body = json.dumps(data).encode() if mime == "application/json" else data
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/file/") and self.path.endswith("/letter-note.mp4"):
            return self.answer(square_video(), "video/mp4")
        if "getFile" in self.path and "file_id=letter-note" in self.path:
            return self.answer({"ok": True, "result": {"file_path": "letter-note.mp4"}})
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
        request = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path.endswith("/sendVideo") and b"letter-video-note.mp4" in request:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"ok":false}')
            return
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
        if self.path.endswith("/editMessageMedia"):
            if not all(token in request for token in (b"attach://preview", b"message_id", b"moroz-gallery:")):
                self.send_error(400)
                return
            return self.answer({"ok": True, "result": {"message_id": counter}})
        if self.path.startswith("/answers?callback_id="):
            payload = json.loads(request)
            if payload.get("notification"):
                return self.answer({"success": True})
            message = payload["message"]
            if [x["type"] for x in message["attachments"]] != ["video", "inline_keyboard"]:
                self.send_error(400)
                return
            return self.answer({"success": True})
        if "sendMessage" in self.path or "sendPhoto" in self.path or "sendVideo" in self.path or "sendDocument" in self.path:
            return self.answer({"ok": True, "result": {"message_id": counter}})
        self.answer({"message": {"body": {"mid": f"fixture-out-{counter}"}}})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8760), Provider).serve_forever()
