import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from backend.base.crm.chat_telegram.strategies.strategy import TelegramStrategy
from backend.base.crm.chat_telegram.transport import parse_proxy_url


class TelegramProxyTest(unittest.IsolatedAsyncioTestCase):
    def test_validate_custom_proxy_url(self):
        self.assertIsNone(parse_proxy_url("  "))
        self.assertEqual(
            parse_proxy_url("http://user:pass@proxy.test:3128").host,
            "proxy.test",
        )
        self.assertEqual(
            parse_proxy_url("socks5h://proxy.test:1080").scheme, "socks5h"
        )
        for value in (
            "proxy.test:3128",
            "ftp://proxy.test",
            "http://proxy.test/path",
            "http://proxy.test/?a=b",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_proxy_url(value)

    async def test_get_me_and_download_use_connector_proxy_and_remote_endpoint(
        self,
    ):
        connector = SimpleNamespace(
            access_token="123:test",
            connector_url="https://relay.test/",
            telegram_proxy_url="http://proxy.test:3128",
        )
        with patch("httpx.AsyncClient") as factory:
            client = factory.return_value.__aenter__.return_value
            client.post = AsyncMock(
                return_value=httpx.Response(
                    200,
                    json={"ok": True, "result": {"is_bot": True, "id": 123}},
                )
            )
            client.get = AsyncMock(
                side_effect=[
                    httpx.Response(
                        200,
                        json={
                            "ok": True,
                            "result": {"file_path": "voice/test.ogg"},
                        },
                    ),
                    httpx.Response(
                        200,
                        content=b"OggS",
                        headers={"Content-Type": "audio/ogg"},
                    ),
                ]
            )
            strategy = TelegramStrategy()
            self.assertTrue((await strategy.test_connection(connector))["ok"])
            self.assertEqual(
                await strategy.file_download(connector, "test-file"),
                (b"OggS", "audio/ogg"),
            )

        self.assertEqual(factory.call_count, 3)
        for call in factory.call_args_list:
            self.assertEqual(
                call.kwargs["proxy"], httpx.URL(connector.telegram_proxy_url)
            )
        self.assertEqual(
            client.post.call_args.args[0],
            "https://relay.test/bot123:test/getMe",
        )
        self.assertEqual(
            client.get.call_args.args[0],
            "https://relay.test/file/bot123:test/voice/test.ogg",
        )

    async def test_invalid_proxy_does_not_fall_back_to_direct(self):
        connector = SimpleNamespace(
            telegram_proxy_url="http://proxy.test/path"
        )
        with patch("httpx.AsyncClient") as factory:
            result = await TelegramStrategy().test_connection(connector)
        self.assertFalse(result["ok"])
        factory.assert_not_called()
