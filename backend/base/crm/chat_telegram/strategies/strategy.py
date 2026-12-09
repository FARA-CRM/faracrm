# Copyright 2025 FARA CRM
# Chat module - Telegram strategy

import base64
import json
import logging
import re
from typing import TYPE_CHECKING, Any, Tuple

import httpx

from ...attachments.models.attachments import Attachment
from backend.base.crm.chat.recordings import encode_recording
from backend.base.crm.chat.strategies.strategy import ChatStrategyBase
from .adapter import TelegramMessageAdapter
from ..transport import parse_proxy_url

if TYPE_CHECKING:
    from backend.project_setup import ChatConnector
    from backend.base.crm.chat.models.chat_external_account import (
        ChatExternalAccount,
    )

logger = logging.getLogger(__name__)


class TelegramStrategy(ChatStrategyBase):
    """
    Стратегия для интеграции с Telegram Bot API.

    Поддерживает:
    - Приём сообщений через webhook
    - Отправку текстовых сообщений
    - Отправку изображений
    - Скачивание файлов

    Требует настройки:
    - access_token: токен бота (без "bot" префикса)
    - connector_url: https://api.telegram.org
    - webhook_url: URL для приёма обновлений
    """

    strategy_type = "telegram"
    BASE_API_URL = "https://api.telegram.org"
    TIMEOUT = 30.0

    def message_chat_scope(self, adapter: TelegramMessageAdapter) -> str | None:
        return str(adapter.chat_id) if adapter.chat_id else None

    def _client(self, connector: "ChatConnector") -> httpx.AsyncClient:
        proxy = parse_proxy_url(getattr(connector, "telegram_proxy_url", None))
        return httpx.AsyncClient(timeout=self.TIMEOUT, proxy=proxy)

    async def test_connection(self, connector: "ChatConnector") -> dict:
        try:
            async with self._client(connector) as client:
                account = await self._profile_request(
                    client, connector, "getMe"
                )
            if (
                not isinstance(account, dict)
                or account.get("is_bot") is not True
            ):
                raise ValueError("Unexpected Telegram account")
        except (httpx.HTTPError, ValueError, ImportError):
            return {"ok": False, "message": "Telegram API connection failed"}
        return {
            "ok": True,
            "message": "Telegram API connected",
            "details": {
                "username": account.get("username"),
                "id": account.get("id"),
            },
        }

    def _get_api_url(self, connector: "ChatConnector", method: str) -> str:
        """Формирует URL для API запроса."""
        token = f"bot{connector.access_token}"
        base_url = (connector.connector_url or self.BASE_API_URL).rstrip("/")
        return f"{base_url}/{token}/{method}"

    async def _profile_request(self, client, connector, method, **kwargs):
        response = await client.post(
            self._get_api_url(connector, method), **kwargs
        )
        result = response.json()
        if (
            not response.is_success
            or not isinstance(result, dict)
            or not result.get("ok")
            or "result" not in result
        ):
            raise ValueError("Telegram rejected the profile request")
        return result["result"]

    async def get_bot_profile(self, connector):
        async with self._client(connector) as client:
            info = await self._profile_request(client, connector, "getMe")
            if info.get("is_bot") is not True or not isinstance(
                info.get("id"), int
            ):
                raise ValueError("Invalid bot identity")
            description = await self._profile_request(
                client, connector, "getMyDescription"
            )
            avatar = await self._get_bot_avatar(client, connector, info["id"])
            return {
                **info,
                "description": description.get("description"),
                "avatar_url": avatar,
            }

    async def _get_bot_avatar(self, client, connector, account_id: int):
        """Return a thumbnail without exposing a URL containing the bot token."""
        try:
            profile = await self._profile_request(
                client,
                connector,
                "getUserProfilePhotos",
                json={"user_id": account_id, "limit": 1},
            )
            if not profile.get("photos") or not profile["photos"][0]:
                return None
            thumb = profile["photos"][0][0]
            file = await self._profile_request(
                client,
                connector,
                "getFile",
                json={"file_id": thumb["file_id"]},
            )
            if not file.get("file_path") or file.get("file_size", 0) > 262_144:
                return None
            response = await client.get(
                self._get_file_url(connector, file["file_path"])
            )
            if not response.is_success or not response.content.startswith(
                b"\xff\xd8\xff"
            ):
                return None
            if len(response.content) > 262_144:
                return None
            return "data:image/jpeg;base64," + base64.b64encode(
                response.content
            ).decode("ascii")
        except (
            httpx.HTTPError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
        ):
            return None

    async def update_bot_description(self, connector, description: str):
        async with self._client(connector) as client:
            await self._profile_request(
                client,
                connector,
                "setMyDescription",
                json={"description": description},
            )

    async def update_bot_avatar(self, connector, content: bytes):
        async with self._client(connector) as client:
            await self._profile_request(
                client,
                connector,
                "setMyProfilePhoto",
                data={
                    "photo": json.dumps(
                        {"type": "static", "photo": "attach://avatar"}
                    )
                },
                files={"avatar": ("avatar.jpg", content, "image/jpeg")},
            )

    def _get_file_url(self, connector: "ChatConnector", file_path: str) -> str:
        """Формирует URL для скачивания файла."""
        token = f"bot{connector.access_token}"
        base_url = (connector.connector_url or self.BASE_API_URL).rstrip("/")
        return f"{base_url}/file/{token}/{file_path}"

    async def get_or_generate_token(
        self, connector: "ChatConnector"
    ) -> str | None:
        """
        Для Telegram токен не требует обновления.
        Просто возвращаем существующий access_token.
        """
        return connector.access_token

    async def set_webhook(self, connector: "ChatConnector") -> bool:
        """
        Установить webhook URL для получения обновлений.

        Telegram API: setWebhook
        https://core.telegram.org/bots/api#setwebhook
        """
        url = self._get_api_url(connector, "setWebhook")

        payload = {
            "url": connector.webhook_url,
            "allowed_updates": json.dumps(["message", "callback_query"]),
            "drop_pending_updates": False,
        }

        async with self._client(connector) as client:
            response = await client.post(url, data=payload)
            result = response.json()

            if not result.get("ok"):
                error_msg = result.get(
                    "description", "Unknown error setting webhook"
                )
                logger.error("Telegram setWebhook error: %s", error_msg)
                raise ValueError(f"Telegram API error: {error_msg}")

            logger.info(
                "Telegram webhook set successfully for connector %s",
                connector.id,
            )
            return True

    async def unset_webhook(self, connector: "ChatConnector") -> Any:
        """
        Удалить webhook.

        Telegram API: deleteWebhook
        https://core.telegram.org/bots/api#deletewebhook
        """
        url = self._get_api_url(connector, "deleteWebhook")

        payload = {"drop_pending_updates": False}

        async with self._client(connector) as client:
            response = await client.post(url, data=payload)
            result = response.json()

            if not result.get("ok"):
                error_msg = result.get(
                    "description", "Unknown error deleting webhook"
                )
                logger.error("Telegram deleteWebhook error: %s", error_msg)
                raise ValueError(f"Telegram API error: {error_msg}")

            logger.info(
                "Telegram webhook deleted for connector %s", connector.id
            )
            return result

    async def get_webhook_info(self, connector: "ChatConnector") -> dict:
        """
        Получить информацию о текущем webhook.

        Telegram API: getWebhookInfo
        https://core.telegram.org/bots/api#getwebhookinfo
        """
        url = self._get_api_url(connector, "getWebhookInfo")

        async with self._client(connector) as client:
            response = await client.get(url)
            result = response.json()

            if not result.get("ok"):
                error_msg = result.get(
                    "description", "Unknown error getting webhook info"
                )
                raise ValueError(f"Telegram API error: {error_msg}")

            return result.get("result", {})

    async def chat_send_message(
        self,
        connector: "ChatConnector",
        user_from: "ChatExternalAccount",
        body: str,
        chat_id: str | None = None,
        recipients_ids: list | None = None,
        thread_message_id: str | None = None,
        attachments: list | None = None,
        *,
        reply_markup: dict | None = None,
    ) -> Tuple[str, str]:
        """
        Отправить текстовое сообщение в Telegram.

        Telegram API: sendMessage
        https://core.telegram.org/bots/api#sendmessage

        Args:
            connector: Коннектор Telegram
            user_from: Аккаунт отправителя (не используется для Telegram)
            body: Текст сообщения (1-4096 символов)
            chat_id: ID чата Telegram
            recipients_ids: Не используется

        Returns:
            Tuple[message_id, chat_id]
        """
        if not chat_id:
            raise ValueError("Cannot send Telegram message without chat_id")

        url = self._get_api_url(connector, "sendMessage")

        # Удаляем HTML теги из текста
        clean_text = re.sub(r"<[^>]+>", "", body)

        payload = {
            "chat_id": str(chat_id),
            "text": clean_text,
        }
        if reply_markup:
            payload["reply_markup"] = json.dumps(reply_markup)

        async with self._client(connector) as client:
            response = await client.post(url, data=payload)
            result = response.json()

            if not result.get("ok"):
                error_msg = result.get(
                    "description", "Unknown error sending message"
                )
                logger.error("Telegram sendMessage error: %s", error_msg)
                raise ValueError(f"Telegram API error: {error_msg}")

            message_data = result.get("result", {})
            message_id = str(message_data.get("message_id", ""))

            logger.info(
                "Telegram message sent: %s to chat %s", message_id, chat_id
            )

            return message_id, str(chat_id)

    async def chat_send_message_binary(
        self,
        connector: "ChatConnector",
        user_from: "ChatExternalAccount",
        chat_id: str,
        attachment: "Attachment",
        recipients_ids: list | None = None,
        *,
        caption: str | None = None,
        reply_markup: dict | None = None,
    ) -> Tuple[str, str]:
        """
        Отправить вложение, голосовое или видеосообщение в Telegram.
        """
        if not chat_id:
            raise ValueError("Cannot send Telegram file without chat_id")

        # Определяем метод в зависимости от типа файла
        mimetype = attachment.mimetype or ""

        if attachment.is_video_note:
            method, file_field = "sendVideoNote", "video_note"
        elif attachment.is_voice:
            method, file_field = "sendVoice", "voice"
        elif mimetype.startswith("image/"):
            method = "sendPhoto"
            file_field = "photo"
        elif mimetype.startswith("video/"):
            # sendVideo — с плеером; sendDocument пришёл бы файлом
            method = "sendVideo"
            file_field = "video"
        else:
            method = "sendDocument"
            file_field = "document"

        url = self._get_api_url(connector, method)

        # Получаем содержимое файла
        file_content = attachment.content
        file_name = attachment.name

        if not isinstance(file_content, bytes):
            file_content = await attachment.read_content()
        if not file_content:
            raise ValueError("Attachment has no content")

        if method == "sendVideoNote":
            file_content = await encode_recording(file_content, video=True)
            file_name, mimetype = "video-note.mp4", "video/mp4"
        elif method == "sendVoice" and mimetype != "audio/ogg":
            file_content = await encode_recording(file_content, video=False)
            file_name, mimetype = "voice.ogg", "audio/ogg"

        # Формируем multipart data
        files = {
            file_field: (file_name, file_content, mimetype),
        }
        data = {"chat_id": str(chat_id)}
        if caption:
            data["caption"] = caption
        if reply_markup:
            data["reply_markup"] = json.dumps(reply_markup)

        async with self._client(connector) as client:
            response = await client.post(url, data=data, files=files)
            result = response.json()

            if not result.get("ok"):
                error_msg = result.get(
                    "description", "Unknown error sending file"
                )
                logger.error("Telegram %s error: %s", method, error_msg)
                raise ValueError(f"Telegram API error: {error_msg}")

            message_data = result.get("result", {})
            message_id = str(message_data.get("message_id", ""))

            logger.info(
                "Telegram file sent: %s to chat %s", message_id, chat_id
            )

            return message_id, str(chat_id)

    async def edit_catalog_preview(self, connector, chat_key, message_key, attachment, caption, keyboard):
        media_type = "video" if attachment.mimetype == "video/mp4" else "photo"
        form = {
            "chat_id": chat_key, "message_id": message_key,
            "media": json.dumps({"type": media_type, "media": "attach://preview", "caption": caption}),
            "reply_markup": json.dumps({"inline_keyboard": keyboard}),
        }
        files = {"preview": (attachment.name, attachment.content, attachment.mimetype)}
        async with httpx.AsyncClient(timeout=self.TIMEOUT) as client:
            response = await client.post(self._get_api_url(connector, "editMessageMedia"), data=form, files=files)
        response.raise_for_status()
        if not response.json().get("ok"):
            raise ValueError("Telegram did not acknowledge the preview update")

    async def chat_send_video_note(
        self, connector, chat_id: str, attachment: "Attachment", *, length: int | None = 640,
    ) -> str:
        """Send an already prepared square MP4 as a Telegram video note."""
        if not chat_id or not attachment.content:
            raise ValueError("Video note requires a chat and file")
        fields = {"chat_id": str(chat_id)}
        if length is not None:
            fields["length"] = str(length)
        async with httpx.AsyncClient(timeout=self.TIMEOUT) as client:
            response = await client.post(
                self._get_api_url(connector, "sendVideoNote"),
                data=fields,
                files={"video_note": (attachment.name, attachment.content, "video/mp4")},
            )
            response.raise_for_status()
            body = response.json()
        message_id = (body.get("result") or {}).get("message_id")
        if not body.get("ok") or not isinstance(message_id, int):
            raise ValueError("Telegram did not confirm the video note")
        return str(message_id)

    async def get_file_path(
        self, connector: "ChatConnector", file_id: str
    ) -> str:
        """
        Получить путь к файлу по его ID.

        Telegram требует сначала получить путь к файлу,
        прежде чем его можно будет скачать.

        Telegram API: getFile
        https://core.telegram.org/bots/api#getfile
        """
        url = self._get_api_url(connector, "getFile")

        params = {"file_id": file_id}

        async with self._client(connector) as client:
            response = await client.get(url, params=params)
            result = response.json()

            if not result.get("ok"):
                error_msg = result.get(
                    "description", "Unknown error getting file"
                )
                raise ValueError(f"Telegram API error: {error_msg}")

            return result.get("result", {}).get("file_path", "")

    async def file_download(
        self, connector: "ChatConnector", file_info: dict | str
    ) -> tuple[bytes, str]:
        """
        Скачать файл из Telegram.

        Args:
            connector: Коннектор
            file_info: Словарь с file_id или строка file_id

        Returns:
            Содержимое файла в байтах
        """
        # Определяем file_id
        if isinstance(file_info, dict):
            file_id = file_info.get("file_id", "")
        else:
            file_id = file_info

        # Получаем путь к файлу
        file_path = await self.get_file_path(connector, file_id)

        if not file_path:
            raise ValueError(f"Could not get file path for {file_id}")

        # Скачиваем файл
        download_url = self._get_file_url(connector, file_path)

        async with self._client(connector) as client:
            response = await client.get(download_url)

            if response.status_code != 200:
                raise ValueError(
                    f"Failed to download file: HTTP {response.status_code}"
                )
            # Получаем MIME-тип и очищаем его от возможных параметров вроде charset=utf-8
            content_type = response.headers.get("content-type", "")
            mime_type = (
                content_type.split(";")[0].strip()
                if content_type
                else "unknown"
            )

            return response.content, mime_type

    def create_message_adapter(
        self, connector: "ChatConnector", raw_message: dict
    ) -> TelegramMessageAdapter:
        """Создать адаптер для сообщения Telegram."""
        callback = raw_message.get("callback_query", {})
        data = callback.get("data", "")
        match = re.fullmatch(r"moroz:(story|bundle):([1-9][0-9]{0,18}):([a-z0-9][a-z0-9-]{0,31})", data)
        receipt = re.fullmatch(r"moroz:receipt:([1-9][0-9]{0,18})", data)
        if match or receipt:
            source = callback.get("message", {})
            chat = source.get("chat", {})
            author = callback.get("from", {})
            if (chat.get("type") == "private" and chat.get("id") == author.get("id")
                    and not author.get("is_bot") and callback.get("id") and source.get("date")):
                if receipt:
                    order_id, text = receipt[1], "/receipt"
                else:
                    action, order_id, code = match.groups()
                    text = f"/{action} {code}"
                raw_message = {
                    "moroz_callback_order": int(order_id),
                    "message": {
                        "message_id": f"callback:{callback['id']}",
                        "from": author, "chat": chat, "date": source["date"],
                        "text": text,
                    },
                }
        return TelegramMessageAdapter(connector, raw_message)
