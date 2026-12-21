from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from backend.base.crm.chat.routers import messages


class ChatCallPaginationTest(IsolatedAsyncioTestCase):
    async def test_call_window_uses_oldest_message_timestamp_only_for_full_pages(
        self,
    ):
        newest = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
        oldest = datetime(2026, 12, 9, 11, tzinfo=timezone.utc)
        rows = [
            SimpleNamespace(
                id=message_id,
                create_datetime=timestamp,
                author_user_id=None,
                serialize_for_chat=Mock(return_value={"id": message_id}),
            )
            for message_id, timestamp in [(8, newest), (7, oldest)]
        ]

        for result, boundary in [(rows, oldest), (rows[:1], None), ([], None)]:
            with self.subTest(message_count=len(result)):
                env = SimpleNamespace(
                    models=SimpleNamespace(
                        chat_message=SimpleNamespace(
                            get_chat_messages=AsyncMock(return_value=result),
                        ),
                        attachment=SimpleNamespace(
                            search=AsyncMock(return_value=[])
                        ),
                        chat_message_reaction=SimpleNamespace(
                            grouped=AsyncMock(return_value={}),
                        ),
                        call=SimpleNamespace(
                            list_for_chat=AsyncMock(return_value=[{"id": -1}]),
                        ),
                    )
                )
                req = SimpleNamespace(
                    app=SimpleNamespace(state=SimpleNamespace(env=env)),
                    state=SimpleNamespace(
                        session=SimpleNamespace(
                            user_id=SimpleNamespace(id=1, is_admin=False),
                        )
                    ),
                )
                member = SimpleNamespace(
                    id=1, is_admin=False, last_read_message_id=0
                )
                with patch.object(
                    messages.ChatMember,
                    "get_membership",
                    AsyncMock(return_value=member),
                ):
                    response = await messages.get_messages(
                        req,
                        4,
                        limit=2,
                        before_id=9,
                        include_deleted=0,
                        connector_id=None,
                    )

                env.models.call.list_for_chat.assert_awaited_once_with(
                    env,
                    4,
                    time_from=boundary,
                    limit=2,
                )
                self.assertEqual(
                    response["data"],
                    [{"id": row.id} for row in result] + [{"id": -1}],
                )

    async def test_calls_are_excluded_when_filtering_by_connector(self):
        env = SimpleNamespace(
            models=SimpleNamespace(
                chat_message=SimpleNamespace(
                    get_chat_messages=AsyncMock(return_value=[]),
                ),
                attachment=SimpleNamespace(search=AsyncMock(return_value=[])),
                chat_message_reaction=SimpleNamespace(
                    grouped=AsyncMock(return_value={}),
                ),
                call=SimpleNamespace(
                    list_for_chat=AsyncMock(return_value=[{"id": -1}]),
                ),
            )
        )
        req = SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace(env=env)),
            state=SimpleNamespace(
                session=SimpleNamespace(
                    user_id=SimpleNamespace(id=1, is_admin=False),
                )
            ),
        )
        member = SimpleNamespace(id=1, is_admin=False, last_read_message_id=0)
        with patch.object(
            messages.ChatMember,
            "get_membership",
            AsyncMock(return_value=member),
        ):
            response = await messages.get_messages(
                req,
                4,
                limit=2,
                before_id=9,
                include_deleted=0,
                connector_id=5,
            )

        env.models.call.list_for_chat.assert_not_awaited()
        self.assertEqual(response["data"], [])
