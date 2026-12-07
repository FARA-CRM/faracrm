"""One editable catalog preview in each supported messenger."""

import logging
import re

from backend.base.crm.users.models.users import SYSTEM_USER_ID

from .chat_intake import available_stories, public_link, story_examples
from .telegram_menu import select_preview

logger = logging.getLogger(__name__)
PREFIX = "moroz-gallery:"
ORDER_BUTTON = PREFIX + "order"
ORDER_TEXT = "Хочу заказать видеопоздравление."


async def catalog_pages(models, key):
    pages, text_only = [], []
    async for story, _ in available_stories(models, key):
        examples = await story_examples(models, story.id)
        if any(example.attachment_id for example in examples):
            pages.append((story, examples))
        else:
            links = [example.public_url for example in examples if public_link(example.public_url)]
            text_only.append("\n".join([story.name, story.description, *links]))
    return pages, text_only


async def render_page(models, pages, position):
    story, examples = pages[position]
    preview = await select_preview(models, examples)
    if not preview:
        return None
    data, extension, mime = preview
    text = (f"{position + 1} из {len(pages)} · {story.name}\n\n"
            f"{story.description[:820]}\n\nНажмите «Хочу заказать», если вам подходит этот сюжет.")
    return text[:1024], models.attachment(
        name=f"example-{story.code}.{extension}", mimetype=mime, content=data,
    )


def buttons(position, total, platform):
    row = []
    for page, title in ((position - 1, "‹ Назад"), (position + 1, "Дальше ›")):
        if not 0 <= page < total:
            continue
        payload = f"{PREFIX}{page}"
        if platform == "telegram":
            row.append({"text": title, "callback_data": payload})
        else:
            row.append({"type": "callback", "text": title, "payload": payload})
    order = {"text": "Хочу заказать", "callback_data": ORDER_BUTTON} if platform == "telegram" else {
        "type": "callback", "text": "Хочу заказать", "payload": ORDER_BUTTON,
    }
    return ([row] if row else []) + [[order]]


async def send_catalog_gallery(ctx, channel):
    models = ctx.env.models
    user = await models.user.sudo().get(SYSTEM_USER_ID, fields=["id", "name"])
    pages, text_only = await catalog_pages(models, channel.catalog_key)
    first = await render_page(models, pages, 0) if pages else None
    if not first:
        text = "\n\n".join(text_only)[:3700] or "Превью пока недоступны."
        await models.chat_message.sudo().send(
            chat_id=ctx.chat_id, author=user, body=f"{text}\n\nЧтобы заказать, напишите в этот чат.",
            files=[], connector_id=ctx.connector.id,
        )
        return

    caption, attachment = first
    message = await models.chat_message.sudo().post_message(
        chat_id=ctx.chat_id, author_user_id=user.id, body="Галерея примеров видеопоздравлений",
        connector_id=ctx.connector.id,
    )
    strategy = ctx.strategy.sudo()
    chat_key = str(ctx.adapter.chat_id)
    keyboard = buttons(0, len(pages), ctx.connector.type)
    try:
        if ctx.connector.type == "telegram":
            message_key, _ = await strategy.chat_send_message_binary(
                ctx.connector, None, chat_key, attachment, caption=caption, reply_markup={"inline_keyboard": keyboard},
            )
        else:
            message_key = await strategy.catalog_preview(ctx.connector, chat_key, attachment, caption, keyboard)
        if not message_key:
            raise ValueError("The messenger did not acknowledge the gallery")
        async with ctx.env.apps.db.get_transaction():
            await models.chat_external_message.sudo().create_link(
                external_id=str(message_key), connector_id=ctx.connector.id, external_chat_id=chat_key,
                message_id=message.id,
            )
            await models.moroz_catalog_gallery.sudo().create(
                payload=models.moroz_catalog_gallery(message_id=message.id),
            )
    except Exception as error:
        logger.warning("Cannot send catalog gallery %s (%s)", message.id, type(error).__name__)
        await message.sudo().update(models.chat_message(send_failed=True), fields=["send_failed"])


def callback_details(platform, payload):
    if platform == "telegram":
        cb = payload.get("callback_query") or {}
        msg = cb.get("message") or {}
        chat = msg.get("chat") or {}
        user = cb.get("from") or {}
        return cb.get("data"), cb.get("id"), msg.get("message_id"), chat.get("id"), user.get("id"), (
            chat.get("type") == "private" and chat.get("id") == user.get("id")
        )
    if platform == "max_bot" and payload.get("update_type") == "message_callback":
        cb = payload.get("callback") or {}
        msg = payload.get("message") or {}
        chat = msg.get("recipient") or {}
        user = cb.get("user") or {}
        return cb.get("payload"), cb.get("callback_id"), (msg.get("body") or {}).get("mid"), chat.get("chat_id"), (
            user.get("user_id")
        ), chat.get("chat_type") == "dialog"
    return None, None, None, None, None, False


async def move_page(env, connector, channel, gallery, position, callback_id, message_key, chat_key):
    if gallery.position == position:
        return
    models = env.models
    pages, _ = await catalog_pages(models, channel.catalog_key)
    if position >= len(pages):
        return
    page = await render_page(models, pages, position)
    if not page:
        return
    caption, attachment = page
    strategy = connector.strategy.sudo()
    keyboard = buttons(position, len(pages), connector.type)
    try:
        if connector.type == "telegram":
            await strategy.edit_catalog_preview(connector, str(chat_key), str(message_key), attachment, caption, keyboard)
        else:
            await strategy.catalog_preview(connector, str(chat_key), attachment, caption, keyboard, callback_id=str(callback_id))
    except Exception as error:
        logger.warning("Cannot update catalog gallery %s (%s)", gallery.id, type(error).__name__)
        raise ValueError("Gallery update could not be confirmed") from None
    await gallery.sudo().update(models.moroz_catalog_gallery(position=position), fields=["position"])


async def record_order_intent(env, connector, channel, gallery, chat_id, partner_id):
    models = env.models
    pages, _ = await catalog_pages(models, channel.catalog_key)
    text = ORDER_TEXT
    if gallery.position < len(pages):
        story, _ = pages[gallery.position]
        text += f"\nСюжет: {story.name} ({story.code})"
    message = await models.chat_message.sudo().post_message(
        chat_id=chat_id, author_partner_id=partner_id, body=text, connector_id=connector.id,
    )
    await gallery.sudo().update(models.moroz_catalog_gallery(order_message_id=message.id), fields=["order_message_id"])
    return message


async def announce_order_intent(env, connector, record, message):
    from .manual import notify_moderators

    models = env.models
    chat_id, partner_id = record["chat_id"], record["partner_id"]
    partner = await models.partner.sudo().get(partner_id, fields=["id", "name"])
    try:
        await env.apps.chat.chat_manager.send_to_chat(
            chat_id=chat_id,
            message={"type": "new_message", "chat_id": chat_id, "external": True,
                     "message": message.serialize_for_ws(
                         author={"type": "partner", "id": partner_id, "name": partner.name},
                         attachments=[], author_partner_id=partner_id, partner_id=partner_id,
                     )},
        )
    except Exception as error:
        logger.warning("Could not announce catalog request %s (%s)", message.id, type(error).__name__)
    user = await models.user.sudo().get(SYSTEM_USER_ID, fields=["id", "name"])
    await models.chat_message.sudo().send(
        chat_id=chat_id, author=user, body="Заявка на заказ записана. Оператор ответит в этом чате.",
        files=[], connector_id=connector.id,
    )
    await notify_moderators(env, connector, chat_id, message.id, partner.name, message.body)


async def handle_callback(env, connector, payload):
    value, callback_id, message_key, chat_key, actor, private = callback_details(connector.type, payload)
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return False
    wants_order = value == ORDER_BUTTON
    match = re.fullmatch(r"moroz-gallery:([0-9]{1,2})", value)
    if not (wants_order or match) or not all((private, callback_id, message_key, chat_key, actor)):
        return True
    models = env.models
    channel = await models.moroz_channel.sudo().search_one(
        filter=[("connector_id", "=", connector.id), ("active", "=", True), ("manual_intake", "=", True)],
        fields=["catalog_key"],
    )
    if not channel:
        return True
    async with env.apps.db.get_transaction() as db:
        records = await db.execute("""
            SELECT DISTINCT g.id, m.chat_id, p.partner_id
            FROM moroz_catalog_gallery g
            JOIN chat_message m ON m.id=g.message_id AND NOT m.is_deleted
            JOIN chat_external_message e ON e.message_id=m.id
            JOIN chat_external_account a ON a.connector_id=e.connector_id AND a.external_id=%s AND a.active
            JOIN contact p ON p.id=a.contact_id
            JOIN chat_member member ON member.chat_id=m.chat_id
                AND member.partner_id=p.partner_id AND member.is_active
            WHERE e.connector_id=%s AND e.external_chat_id=%s AND e.external_id=%s
        """, (str(actor), connector.id, str(chat_key), str(message_key)))
        if len(records) != 1:
            return True
        record = records[0]
        gallery_id = record["id"]
        await db.execute("SELECT id FROM moroz_catalog_gallery WHERE id=%s FOR UPDATE", (gallery_id,))
        gallery = await models.moroz_catalog_gallery.sudo().get(gallery_id, fields=["position", "order_message_id"])
        if not wants_order:
            await move_page(env, connector, channel, gallery, int(match[1]), callback_id, message_key, chat_key)
            return True
        intent = None
        if not gallery.order_message_id:
            intent = await record_order_intent(env, connector, channel, gallery, record["chat_id"], record["partner_id"])
    if connector.type == "max_bot":
        try:
            await connector.strategy.sudo().acknowledge_catalog_order(connector, str(callback_id))
        except Exception as error:
            logger.warning("Could not acknowledge MAX catalog request (%s)", type(error).__name__)
    if intent:
        await announce_order_intent(env, connector, record, intent)
    return True
