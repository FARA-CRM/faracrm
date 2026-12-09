from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from backend.base.crm.chat.strategies import strategy


class IncomingExtensionTest(IsolatedAsyncioTestCase):
    async def test_only_installed_extensions_receive_committed_live_messages(self):
        for notify, duplicate, expected in [(True, False, 1), (False, False, 0), (True, True, 0)]:
            with self.subTest(notify=notify, duplicate=duplicate):
                events = []

                @asynccontextmanager
                async def transaction():
                    yield
                    events.append("commit")

                async def on_message(context):
                    events.append(context.message)

                async def failing_handler(context):
                    raise RuntimeError("integration failure")

                failing = AsyncMock(side_effect=failing_handler)
                handler = AsyncMock(side_effect=on_message)
                disabled = AsyncMock()
                extensions = {
                    "failing": SimpleNamespace(after_chat_incoming=failing),
                    "active": SimpleNamespace(after_chat_incoming=handler),
                    "disabled": SimpleNamespace(after_chat_incoming=disabled),
                }
                env = SimpleNamespace(
                    apps=SimpleNamespace(
                        db=SimpleNamespace(get_transaction=transaction),
                        get_names=lambda: extensions,
                        get=extensions.__getitem__,
                    ),
                    is_installed=lambda code: code != "disabled",
                )
                transport = SimpleNamespace(
                    strategy_type="test",
                    create_message_adapter=Mock(return_value=SimpleNamespace(
                        should_skip=False, is_from_external=True, message_id="1",
                    )),
                    _is_duplicate_message=AsyncMock(return_value=duplicate),
                )
                context = SimpleNamespace(message="message")
                pipeline = SimpleNamespace(ctx=context, run=AsyncMock())
                with (
                    patch.object(strategy, "IncomingMessagePipeline", return_value=pipeline),
                    patch.object(strategy.logger, "exception") as logged,
                ):
                    result = await strategy.ChatStrategyBase.handle_webhook(
                        transport, object(), {}, env, notify=notify,
                    )

                self.assertEqual(result, {"ok": True})
                self.assertEqual(handler.await_count, expected)
                self.assertEqual(failing.await_count, expected)
                self.assertEqual(logged.call_count, expected)
                disabled.assert_not_awaited()
                if expected:
                    self.assertEqual(events, ["commit", "message"])
