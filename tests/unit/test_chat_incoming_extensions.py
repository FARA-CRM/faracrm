from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from backend.base.crm.chat.strategies import strategy


class IncomingExtensionTest(IsolatedAsyncioTestCase):
    async def test_only_installed_extensions_receive_committed_messages(self):
        # При duplicate=False хуки вызываются всегда (независимо от notify);
        # при duplicate=True — пропускаются.
        for notify, duplicate, expected in [
            (True, False, 1),
            (False, False, 1),
            (True, True, 0),
        ]:
            with self.subTest(notify=notify, duplicate=duplicate):
                events = []

                @asynccontextmanager
                async def transaction():
                    yield
                    events.append("commit")

                async def on_before(context):
                    events.append("before")

                async def on_after(context):
                    events.append(context.message)

                async def failing_handler(context):
                    raise RuntimeError("integration failure")

                failing = AsyncMock(side_effect=failing_handler)
                before_handler = AsyncMock(side_effect=on_before)
                after_handler = AsyncMock(side_effect=on_after)
                disabled = AsyncMock()
                extensions = {
                    "failing": SimpleNamespace(
                        chat_message_incoming_after=failing
                    ),
                    "active": SimpleNamespace(
                        chat_message_incoming_before=before_handler,
                        chat_message_incoming_after=after_handler,
                    ),
                    "disabled": SimpleNamespace(
                        chat_message_incoming_before=disabled,
                        chat_message_incoming_after=disabled,
                    ),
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
                    create_message_adapter=Mock(
                        return_value=SimpleNamespace(
                            should_skip=False,
                            is_from_external=True,
                            message_id="1",
                        )
                    ),
                    _is_duplicate_message=AsyncMock(return_value=duplicate),
                )
                # Привязываем внутренний хелпер стратегии к фейковому transport
                transport._call_app_hooks = (
                    strategy.ChatStrategyBase._call_app_hooks.__get__(
                        transport
                    )
                )

                context = SimpleNamespace(message="message")
                pipeline = SimpleNamespace(ctx=context, run=AsyncMock())
                with (
                    patch.object(
                        strategy,
                        "IncomingMessagePipeline",
                        return_value=pipeline,
                    ),
                    patch.object(strategy.logger, "exception") as logged,
                ):
                    result = await strategy.ChatStrategyBase.handle_webhook(
                        transport,
                        object(),
                        {},
                        env,
                        notify=notify,
                    )

                self.assertEqual(result, {"ok": True})
                self.assertEqual(before_handler.await_count, expected)
                self.assertEqual(after_handler.await_count, expected)
                self.assertEqual(failing.await_count, expected)
                self.assertEqual(logged.call_count, expected)
                disabled.assert_not_awaited()
                if expected:
                    self.assertEqual(events, ["before", "commit", "message"])
