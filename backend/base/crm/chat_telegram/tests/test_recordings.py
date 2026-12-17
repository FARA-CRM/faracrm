import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from backend.base.crm.chat_telegram.strategies.strategy import TelegramStrategy


class TestTelegramRecording(unittest.IsolatedAsyncioTestCase):
    async def test_voice_uses_send_voice(self):
        strategy = TelegramStrategy()
        connector = SimpleNamespace(access_token="test", connector_url=None)
        content = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440",
                "-t",
                "1",
                "-c:a",
                "libopus",
                "-f",
                "webm",
                "pipe:1",
            ]
        )
        attachment = SimpleNamespace(
            name="recording.webm",
            mimetype="audio/webm",
            content=content,
            is_voice=True,
            is_video_note=False,
        )
        with patch("httpx.AsyncClient") as factory:
            post = factory.return_value.__aenter__.return_value.post = (
                AsyncMock(
                    return_value=httpx.Response(
                        200, json={"ok": True, "result": {"message_id": 42}}
                    )
                )
            )
            result = await strategy.chat_send_message_binary(
                connector, None, "123", attachment
            )

        self.assertEqual(result, ("42", "123"))
        self.assertTrue(post.call_args.args[0].endswith("/sendVoice"))
        name, content, mimetype = post.call_args.kwargs["files"]["voice"]
        self.assertEqual((name, mimetype), ("voice.ogg", "audio/ogg"))
        self.assertTrue(content.startswith(b"OggS"))

    async def test_video_note_crops_webm_and_uses_send_video_note(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "camera.webm"
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "testsrc2=size=480x270:rate=15",
                    "-t",
                    "1",
                    "-c:v",
                    "libvpx",
                    str(source),
                ],
                check=True,
            )
            attachment = SimpleNamespace(
                name=source.name,
                mimetype="video/webm",
                content=source.read_bytes(),
                is_voice=False,
                is_video_note=True,
            )
            with patch("httpx.AsyncClient") as factory:
                post = factory.return_value.__aenter__.return_value.post = (
                    AsyncMock(
                        return_value=httpx.Response(
                            200,
                            json={"ok": True, "result": {"message_id": 42}},
                        )
                    )
                )
                await TelegramStrategy().chat_send_message_binary(
                    SimpleNamespace(access_token="test", connector_url=None),
                    None,
                    "123",
                    attachment,
                )

            self.assertTrue(post.call_args.args[0].endswith("/sendVideoNote"))
            name, content, mimetype = post.call_args.kwargs["files"][
                "video_note"
            ]
            self.assertEqual((name, mimetype), ("video-note.mp4", "video/mp4"))
            output = source.with_suffix(".mp4")
            output.write_bytes(content)
            probe = subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=codec_name,width,height",
                    "-of",
                    "json",
                    str(output),
                ]
            )
            self.assertEqual(
                json.loads(probe)["streams"],
                [{"codec_name": "h264", "width": 384, "height": 384}],
            )

    async def test_failed_attachment_is_not_marked_sent(self):
        strategy = TelegramStrategy()
        messages = SimpleNamespace(create_link=AsyncMock())
        env = SimpleNamespace(
            models=SimpleNamespace(
                chat_external_chat=SimpleNamespace(
                    search_one=AsyncMock(
                        return_value=SimpleNamespace(external_id="123"),
                    )
                ),
                chat_external_message=messages,
            )
        )
        connector = SimpleNamespace(
            type="telegram", id=1, outbox_account_id=None
        )
        with patch.object(
            TelegramStrategy,
            "chat_send_message_binary",
            new_callable=AsyncMock,
            side_effect=ValueError("provider rejected"),
        ), self.assertLogs(level="ERROR"):
            result = await strategy.send_outgoing_message(
                env,
                chat_id=3,
                connector_id=connector,
                user_id=4,
                body="",
                message_id=5,
                attachments=[SimpleNamespace(id=6)],
            )
        self.assertFalse(result)
        messages.create_link.assert_not_awaited()
