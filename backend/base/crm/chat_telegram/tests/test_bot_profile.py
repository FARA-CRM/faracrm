import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from backend.base.crm.chat_telegram.strategies.strategy import TelegramStrategy


class TestTelegramBotProfile(unittest.IsolatedAsyncioTestCase):
    async def test_updates_profile_using_bot_api(self):
        strategy = TelegramStrategy()
        connector = SimpleNamespace(
            access_token="test-token", connector_url=None
        )
        with patch("httpx.AsyncClient") as factory:
            post = AsyncMock(
                return_value=httpx.Response(
                    200, json={"ok": True, "result": True}
                )
            )
            factory.return_value.__aenter__.return_value.post = post

            await strategy.update_bot_description(connector, "New description")
            self.assertTrue(
                post.call_args.args[0].endswith("/setMyDescription")
            )
            self.assertEqual(
                post.call_args.kwargs["json"],
                {"description": "New description"},
            )

            await strategy.update_bot_avatar(connector, b"\xff\xd8\xff")
            self.assertTrue(
                post.call_args.args[0].endswith("/setMyProfilePhoto")
            )
            self.assertEqual(
                json.loads(post.call_args.kwargs["data"]["photo"]),
                {"type": "static", "photo": "attach://avatar"},
            )
            self.assertEqual(
                post.call_args.kwargs["files"]["avatar"][2], "image/jpeg"
            )

    async def test_profile_thumbnail_has_no_bot_token(self):
        strategy = TelegramStrategy()
        connector = SimpleNamespace(
            access_token="test-token", connector_url=None
        )
        with patch("httpx.AsyncClient") as factory:
            client = factory.return_value.__aenter__.return_value
            client.post = AsyncMock(
                side_effect=[
                    httpx.Response(200, json={"ok": True, "result": result})
                    for result in [
                        {"id": 123, "is_bot": True, "first_name": "Test"},
                        {"description": "Test description"},
                        {"photos": [[{"file_id": "avatar"}]]},
                        {"file_path": "photos/avatar.jpg", "file_size": 5},
                    ]
                ]
            )
            client.get = AsyncMock(
                return_value=httpx.Response(200, content=b"\xff\xd8\xff")
            )
            profile = await strategy.get_bot_profile(connector)

        self.assertEqual(profile["description"], "Test description")
        self.assertTrue(
            profile["avatar_url"].startswith("data:image/jpeg;base64,")
        )
        self.assertNotIn(connector.access_token, profile["avatar_url"])
