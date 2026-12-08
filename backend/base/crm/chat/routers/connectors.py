# Copyright 2025 FARA CRM
# Chat module - connectors router (специфичные endpoints)
#
# CRUD операции (create, read, update, delete) обрабатываются автоматически
# через dotorm_crud_auto. Этот роутер содержит только специфичную логику:
# - webhook управление (set/unset/info)
# - типы коннекторов
#
# Ручки настройки (все, кроме /connectors/my) — для администратора настроек
# (Session.check_system_admin): то же правило, что ACL chat_connector
# (ChatApp.ROLE_ACL).
#
# Webhook callback endpoint находится в webhook.py

from typing import TYPE_CHECKING, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
import httpx
from pydantic import AwareDatetime, BaseModel, Field

from backend.base.crm.auth_token.app import AuthTokenApp

if TYPE_CHECKING:
    from backend.base.system.core.enviroment import Environment
    from backend.base.crm.security.models.sessions import Session


router_private = APIRouter(
    tags=["Chat Connectors"],
    dependencies=[Depends(AuthTokenApp.verify_access)],
)


# ============================================================================
# Webhook управление
# ============================================================================


@router_private.post("/connectors/{connector_id}/webhook/set")
async def set_connector_webhook(req: Request, connector_id: int):
    """
    Установить webhook для коннектора.

    Отправляет запрос к внешнему API (например, Telegram)
    для регистрации webhook URL.
    """
    auth_session: "Session" = req.state.session
    auth_session.check_system_admin()
    env: "Environment" = req.app.state.env

    connector = await env.models.chat_connector.get(connector_id)

    if connector.type == "telegram" and connector.telegram_receive_mode == "external_polling":
        raise HTTPException(409, "TELEGRAM_EXTERNAL_POLLING_CONFIGURED")

    # api_url берётся из SystemSettings (core.api_url) внутри set_webhook.
    # Ранее здесь использовался str(req.base_url) — ненадёжно за nginx:
    # он зависит от X-Forwarded-Host/Proto и может не совпадать с тем,
    # что зарегистрировано в Telegram.
    success = await connector.set_webhook()

    return {
        "success": success,
        "webhook_state": connector.webhook_state,
        "webhook_url": connector.webhook_url,
        "webhook_hash": connector.webhook_hash,
    }


@router_private.post("/connectors/{connector_id}/webhook/unset")
async def unset_connector_webhook(req: Request, connector_id: int):
    """
    Удалить webhook коннектора.

    Отправляет запрос к внешнему API для удаления webhook.
    """
    auth_session: "Session" = req.state.session
    auth_session.check_system_admin()
    env: "Environment" = req.app.state.env

    connector = await env.models.chat_connector.get(connector_id)

    success = await connector.unset_webhook()

    return {"success": success, "webhook_state": connector.webhook_state}


@router_private.post("/connectors/{connector_id}/webhook/delete-by-url")
async def delete_connector_webhook_by_url(req: Request, connector_id: int):
    """
    Удалить подписку/webhook по ПРОИЗВОЛЬНОМУ URL (не только текущему
    connector.webhook_url) — для чистки старых подписок.

    Тело: {"url": "<webhook_url>"}. Поддерживается провайдерами со списком
    подписок (MAX). Для остальных стратегия бросит NotImplementedError.
    """
    auth_session: "Session" = req.state.session
    auth_session.check_system_admin()
    env: "Environment" = req.app.state.env

    payload = await req.json()
    webhook_url = (payload or {}).get("url")
    if not webhook_url:
        return {"data": {"ok": False, "error": "url required"}}

    connector = await env.models.chat_connector.get(connector_id)
    try:
        result = await connector.strategy.delete_webhook_by_url(
            connector, webhook_url
        )
    except NotImplementedError as e:
        return {"data": {"ok": False, "error": str(e)}}
    return {"data": {"ok": True, "result": result}}


@router_private.get("/connectors/{connector_id}/webhook/info")
async def get_connector_webhook_info(req: Request, connector_id: int):
    """
    Получить информацию о webhook от внешнего API.

    Возвращает текущее состояние webhook по данным провайдера.
    """
    auth_session: "Session" = req.state.session
    auth_session.check_system_admin()
    env: "Environment" = req.app.state.env

    connector = await env.models.chat_connector.get(connector_id)

    info = await connector.strategy.get_webhook_info(connector)

    return {"data": info}


@router_private.post("/connectors/{connector_id}/test")
async def test_connector_connection(req: Request, connector_id: int):
    """
    Проверить соединение коннектора по текущим настройкам.

    Для Email — логин по SMTP/IMAP: пользователь сразу видит, верны
    ли сервер и пароль. Для типов без поддержки проверки возвращает
    ok=false с пояснением (см. ChatStrategyBase.test_connection).
    """
    auth_session: "Session" = req.state.session
    auth_session.check_system_admin()
    env: "Environment" = req.app.state.env

    connector = await env.models.chat_connector.get(connector_id)

    result = await connector.strategy.test_connection(connector)
    return {"data": result}


@router_private.post("/connectors/{connector_id}/sync-numbers")
async def sync_connector_numbers(req: Request, connector_id: int):
    """
    Синхронизировать номера / операторские линии из АТС.
    """
    auth_session: "Session" = req.state.session
    auth_session.check_system_admin()
    env: "Environment" = req.app.state.env

    connector = await env.models.chat_connector.get(connector_id)

    result = await connector.strategy.sync_numbers(connector, env)
    return {"data": result}


@router_private.post("/connectors/{connector_id}/fetch-history")
async def fetch_connector_history(
    req: Request,
    connector_id: int,
    start: AwareDatetime = Body(...),
    end: AwareDatetime = Body(...),
    mode: Literal["normal", "no_notify", "silent"] = Body("silent"),
):
    """
    Прочитать историю звонков у провайдера за период [start, end] и записать в
    реестр звонков. start/end — timezone-aware даты (валидируются Pydantic; из
    фронта уходят как ISO-строки с зоной).

    mode — как обрабатывать исторические звонки (по умолчанию silent):
    normal (как живой звонок: попап + лид) / no_notify (без попапа) /
    silent (без попапа и без лида — только запись звонка).

    Телефонные стратегии тянут историю у провайдера и прогоняют каждую запись
    через тот же пайплайн, что и webhook. Для типов без поддержки — ok=false
    (см. базовый ChatStrategyBase.import_history).
    """
    auth_session: "Session" = req.state.session
    auth_session.check_system_admin()
    env: "Environment" = req.app.state.env

    # Импорт гоняет записи через тот же пайплайн, что и webhook, поэтому и
    # коннектор грузим как webhook-роутер: с ВЛОЖЕННЫМ contact_type_id. Через
    # .get() many2one приходит голым id, и резолв клиента падает на
    # contact_type.id — внутренние звонки при этом пишутся, а клиентские нет.
    connector = await env.models.chat_connector.search_one(
        filter=[("id", "=", connector_id)],
        fields_nested={
            "contact_type_id": {"fields": ["id", "name", "is_phone_format"]}
        },
    )
    if not connector:
        raise HTTPException(status_code=404, detail="CONNECTOR_NOT_FOUND")

    result = await connector.strategy.import_history(
        connector, start, end, env, mode=mode
    )
    return {"data": result}


@router_private.get("/connectors/{connector_id}/account/self")
async def get_connector_self_account(req: Request, connector_id: int):
    """
    Получить информацию об аккаунте от внешнего сервиса.

    Используется в форме настройки коннектора, чтобы вытащить
    `external_account_id` из API провайдера (например, Avito возвращает
    {id, name, email, phone, profile_url}).
    """
    auth_session: "Session" = req.state.session
    auth_session.check_system_admin()
    env: "Environment" = req.app.state.env

    connector = await env.models.chat_connector.get(connector_id)

    info = await connector.strategy.get_self_account_id(connector)
    return {"data": info}


# ============================================================================
# Мои коннекторы (для sidebar)
# ============================================================================


@router_private.get("/connectors/my")
async def get_my_connectors(req: Request):
    """
    Активные коннекторы, где текущий пользователь — руководитель.

    Возвращает уникальные типы коннекторов для построения
    динамического меню в ChatSidebar.
    """
    env: "Environment" = req.app.state.env
    auth_session: "Session" = req.state.session
    user_id = auth_session.user_id.id

    session = env.apps.db.get_session()
    query = """
        SELECT DISTINCT cc.type, cc.name
        FROM chat_connector cc
        JOIN chat_connector_manager_many2many m
            ON m.connector_id = cc.id
        WHERE cc.active = true
            AND m.user_id = %s
        ORDER BY cc.type
    """
    result = await session.execute(query, [user_id])

    return {
        "data": [{"type": row["type"], "name": row["name"]} for row in result]
    }


BOT_CONNECTOR_TYPES = ("telegram", "max_bot", "max_business")
BOT_FIELDS = [
    "id",
    "name",
    "type",
    "active",
    "webhook_state",
    "telegram_receive_mode",
    "external_account_id",
]


async def _bot_connector(req: Request, connector_id: int):
    req.state.session.check_system_admin()
    model = req.app.state.env.models.chat_connector
    connector = await model.search_one(
        filter=[
            ("id", "=", connector_id),
            ("type", "in", BOT_CONNECTOR_TYPES),
        ],
    )
    if not connector:
        raise HTTPException(404, "Bot connector not found")
    return connector


@router_private.get("/chat-bots")
async def list_chat_bots(req: Request):
    req.state.session.check_system_admin()
    connectors = await req.app.state.env.models.chat_connector.search(
        filter=[("type", "in", BOT_CONNECTOR_TYPES)],
        fields=BOT_FIELDS,
        sort="name",
        order="asc",
    )
    return {"data": connectors}


@router_private.get("/chat-bots/{connector_id}/activity")
async def get_chat_bot_activity(req: Request, connector_id: int):
    connector = await _bot_connector(req, connector_id)
    env = req.app.state.env
    async with env.apps.db.get_transaction() as session:
        metrics = await session.execute(
            """
            SELECT count(*) FILTER (WHERE author_partner_id IS NOT NULL) AS incoming,
                   count(*) FILTER (WHERE author_user_id IS NOT NULL) AS outgoing,
                   count(*) FILTER (WHERE send_failed IS TRUE) AS failed,
                   max(create_datetime) AS last_message_at
            FROM chat_message
            WHERE connector_id = %s AND is_deleted IS NOT TRUE
            """,
            (connector.id,),
        )
        dialogs = await session.execute(
            """
            SELECT count(DISTINCT chat_id) AS dialogs
            FROM chat_external_chat WHERE connector_id = %s
            """,
            (connector.id,),
        )
        errors = await session.execute(
            """
            SELECT m.id, m.chat_id, c.name AS chat_name, m.create_datetime
            FROM chat_message m JOIN chat c ON c.id = m.chat_id
            WHERE m.connector_id = %s AND m.send_failed IS TRUE
              AND m.is_deleted IS NOT TRUE
            ORDER BY m.id DESC LIMIT 20
            """,
            (connector.id,),
        )
    return {"data": {**dict(metrics[0]), **dict(dialogs[0]), "errors": errors}}


@router_private.get("/chat-bots/{connector_id}/contacts")
async def get_chat_bot_contacts(
    req: Request, connector_id: int, offset: int = Query(0, ge=0)
):
    connector = await _bot_connector(req, connector_id)
    env = req.app.state.env
    async with env.apps.db.get_transaction() as session:
        contacts = await session.execute(
            """
            SELECT p.id, p.name, max(c.id) AS chat_id
            FROM chat_external_chat ec
            JOIN chat c ON c.id = ec.chat_id AND c.active
            JOIN chat_member m ON m.chat_id = c.id AND m.is_active
            JOIN partners p ON p.id = m.partner_id
            WHERE ec.connector_id = %s
            GROUP BY p.id, p.name
            ORDER BY p.name, p.id
            LIMIT 26 OFFSET %s
            """,
            (connector.id, offset),
        )
    return {"data": contacts[:25], "has_next": len(contacts) > 25}


@router_private.post("/chat-bots/{connector_id}/profile/check")
async def check_chat_bot_profile(req: Request, connector_id: int):
    connector = await _bot_connector(req, connector_id)
    if not connector.active:
        return {"data": {"status": "disabled"}}
    try:
        if connector.type == "telegram":
            profile = await connector.strategy.get_bot_profile(connector)
        else:
            profile = await connector.strategy.get_self_account_id(connector)
            if (
                not isinstance(profile.get("user_id"), int)
                or profile.get("is_bot") is not True
            ):
                raise ValueError("Invalid bot identity")
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        return {"data": {"status": "unavailable"}}
    return {
        "data": {
            "status": "connected",
            "account_id": str(profile.get("id") or profile["user_id"]),
            "name": profile.get("first_name"),
            "username": profile.get("username"),
            "description": profile.get("description"),
            "avatar_url": profile.get("avatar_url"),
        }
    }


class BotDescription(BaseModel):
    description: str = Field(max_length=512)


@router_private.put("/chat-bots/{connector_id}/profile/description")
async def set_chat_bot_description(
    req: Request, connector_id: int, data: BotDescription
):
    connector = await _bot_connector(req, connector_id)
    if connector.type != "telegram" or not connector.active:
        raise HTTPException(409, "Profile editing is unavailable")
    try:
        await connector.strategy.update_bot_description(
            connector, data.description
        )
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            502, "Provider rejected the bot profile update"
        ) from None
    return {"data": {"description": data.description}}


@router_private.put("/chat-bots/{connector_id}/profile/avatar")
async def set_chat_bot_avatar(req: Request, connector_id: int):
    connector = await _bot_connector(req, connector_id)
    if connector.type != "telegram" or not connector.active:
        raise HTTPException(409, "Profile editing is unavailable")
    if req.headers.get("content-type") != "image/jpeg":
        raise HTTPException(415, "Choose a JPG image")
    content = bytearray()
    async for chunk in req.stream():
        if len(content) + len(chunk) > 5 * 1024 * 1024:
            raise HTTPException(413, "Image exceeds 5 MiB")
        content.extend(chunk)
    if not content.startswith(b"\xff\xd8\xff"):
        raise HTTPException(415, "Choose a JPG image")
    try:
        await connector.strategy.update_bot_avatar(connector, bytes(content))
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            502, "Provider rejected the bot profile update"
        ) from None
    return {"data": {"updated": True}}
