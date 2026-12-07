"""Manual customer intake and opt-in Telegram notifications."""

import logging

from backend.base.crm.users.models.users import SYSTEM_USER_ID

from .chat_intake import available_stories, public_link, story_examples, subscribe_operator
from .media import load_private_file
from .telegram_menu import select_preview

logger = logging.getLogger(__name__)


async def send_catalog(ctx, channel):
    models = ctx.env.models
    user = await models.user.sudo().get(SYSTEM_USER_ID, fields=["id", "name"])
    stories = [story async for story, _ in available_stories(models, channel.catalog_key)]
    heading = ("Вот примеры видеопоздравлений. Если захотите заказать, напишите прямо в этот чат."
               if stories else "Примеры пока недоступны. Напишите в этот чат, и мы поможем.")
    await models.chat_message.sudo().send(
        chat_id=ctx.chat_id, author=user, body=heading, files=[], connector_id=ctx.connector.id,
    )
    for story in stories:
        examples = await story_examples(models, story.id)
        body = f"{story.name}\n\n{story.description}"
        preview = await select_preview(models, examples)
        if not preview:
            links = [example.public_url for example in examples if public_link(example.public_url)]
            await models.chat_message.sudo().send(
                chat_id=ctx.chat_id, author=user, body="\n\n".join([body, *links]), files=[],
                connector_id=ctx.connector.id,
            )
            continue
        data, ext, mime = preview
        async with ctx.env.apps.db.get_transaction():
            message = await models.chat_message.sudo().post_message(
                chat_id=ctx.chat_id, author_user_id=user.id, body=body[:1024],
                connector_id=ctx.connector.id,
            )
            attachment = models.attachment(
                name=f"example-{story.code}.{ext}", mimetype=mime, content=data,
                res_model="chat_message", res_id=message.id, public=False,
            )
            attachment.id = await models.attachment.sudo().create(payload=attachment)
        if not await message.sudo()._send_external(ctx.connector.id, user.id, [attachment]):
            await message.sudo().update(models.chat_message(send_failed=True), fields=["send_failed"])


async def notify_moderators(ctx):
    models = ctx.env.models
    async with ctx.env.apps.db.get_transaction() as db:
        recipients = await db.execute("""
            SELECT DISTINCT m.id, a.connector_id, a.external_id, m.new_chats_only
            FROM moroz_moderator m
            JOIN chat_external_account a ON a.id=m.account_id AND a.active
            JOIN chat_connector c ON c.id=a.connector_id AND c.active AND c.type='telegram'
            JOIN contact p ON p.id=a.contact_id AND p.partner_id IS NOT NULL
            JOIN chat_external_chat ec ON ec.connector_id=c.id AND ec.external_id=a.external_id
            JOIN chat_member cm ON cm.chat_id=ec.chat_id AND cm.partner_id=p.partner_id AND cm.is_active
            WHERE m.active AND a.external_id ~ '^[1-9][0-9]{0,15}$' AND ec.chat_id<>%s
            ORDER BY m.id
        """, (ctx.chat_id,))
        if not recipients:
            return
        previous = await db.execute("""
            SELECT 1 FROM chat_message
            WHERE chat_id=%s AND author_partner_id IS NOT NULL AND id<%s LIMIT 1
        """, (ctx.chat_id, ctx.message.id))

    platform = "Telegram" if ctx.connector.type == "telegram" else "MAX"
    sender = (ctx.adapter.author_name or "Клиент")[:160]
    header = f"{'Сообщение' if previous else 'Новый чат'} · {platform}\n{sender}\nЧат FARA №{ctx.chat_id}"
    text = (ctx.adapter.text or "").strip()[:2500]
    attachments = ctx.attachments_payload[:3]
    files = []
    for item in attachments:
        data = await load_private_file(models, item["id"], "chat_message", ctx.message.id)
        if data:
            files.append(models.attachment(
                name=item.get("name") or "attachment", mimetype=item.get("mimetype") or "application/octet-stream",
                content=data,
            ))
    skipped = len(ctx.attachments_payload) - len(files)
    note = f"\nВложений для просмотра в FARA: {skipped}." if skipped else ""
    body = f"{header}\n\n{text}{note}".strip()
    delivery = models.moroz_moderator_delivery.sudo()
    for recipient in recipients:
        if recipient["new_chats_only"] and previous:
            continue
        connector = await models.chat_connector.sudo().search_one(
            filter=[("id", "=", recipient["connector_id"]), ("type", "=", "telegram"), ("active", "=", True)],
        )
        if not connector:
            continue
        key = f"{ctx.message.id}:{recipient['id']}"
        async with ctx.env.apps.db.get_transaction() as db:
            await db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"moroz-moderator:{key}",))
            if await delivery.search_one(filter=[("delivery_key", "=", key)], fields=["id"]):
                continue
            delivery_id = await delivery.create(payload=models.moroz_moderator_delivery(
                delivery_key=key, moderator_id=recipient["id"], message_id=ctx.message.id,
            ))
        state = "sent"
        try:
            strategy = connector.strategy.sudo()
            target = recipient["external_id"]
            for file in files:
                external, _ = await strategy.chat_send_message_binary(
                    connector, connector.outbox_account_id, target, file,
                )
                if not external:
                    raise ValueError("Missing Telegram attachment acknowledgement")
            external, _ = await strategy.chat_send_message(
                connector, connector.outbox_account_id, body, chat_id=target,
            )
            if not external:
                raise ValueError("Missing Telegram acknowledgement")
        except Exception as error:
            logger.warning("Moderator delivery %s could not be confirmed (%s)", delivery_id, type(error).__name__)
            state = "uncertain"
        await models.moroz_moderator_delivery(id=delivery_id).sudo().update(
            models.moroz_moderator_delivery(state=state), fields=["state"],
        )


async def manual_incoming(ctx, channel):
    if channel.manual_operator_id:
        await subscribe_operator(ctx, channel.manual_operator_id.id)
    text = (ctx.adapter.text or "").strip().split()
    if text and text[0].lower().split("@", 1)[0] in ("/start", "/video", "/examples"):
        await send_catalog(ctx, channel)
    await notify_moderators(ctx)
