"""Telegram cards for a single FARA order."""

from decimal import Decimal
import logging

from .media import load_private_file, picture_info

logger = logging.getLogger(__name__)


def price_text(price):
    return f"{Decimal(str(price)).quantize(Decimal('0.01')):f}".rstrip("0").rstrip(".").replace(".", ",") + " ₽"


async def send_card(ctx, user_id, body, buttons, preview=None):
    models = ctx.env.models
    markup = {"inline_keyboard": [[button] for button in buttons]}
    async with ctx.env.apps.db.get_transaction():
        message = await models.chat_message.sudo().post_message(
            chat_id=ctx.chat_id, author_user_id=user_id, body=body,
            connector_id=ctx.connector.id, lead_id=ctx.lead_id,
        )
        attachment = None
        if preview:
            data, ext, mime = preview
            attachment = models.attachment(
                name=f"story-preview.{ext}", mimetype=mime, content=data,
                res_model="chat_message", res_id=message.id, public=False,
            )
            attachment.id = await models.attachment.sudo().create(payload=attachment)
    chat_id = str(ctx.adapter.chat_id)
    try:
        if attachment:
            external_id, _ = await ctx.strategy.chat_send_message_binary(
                ctx.connector, None, chat_id, attachment, caption=body, reply_markup=markup,
            )
        else:
            external_id, _ = await ctx.strategy.chat_send_message(
                ctx.connector, None, body, chat_id=chat_id, reply_markup=markup,
            )
        if not external_id:
            raise ValueError("Missing Telegram message ID")
        await models.chat_external_message.sudo().create_link(
            external_id=external_id, connector_id=ctx.connector.id,
            message_id=message.id, external_chat_id=chat_id,
        )
    except Exception as error:
        logger.warning("Telegram story card failed for message %s (%s)", message.id, type(error).__name__)
        await message.sudo().update(models.chat_message(send_failed=True), fields=["send_failed"])


async def select_preview(models, examples):
    photo = None
    for example in examples:
        if not example.attachment_id:
            continue
        data = await load_private_file(models, example.attachment_id.id, "moroz_story_example", example.id)
        if data and data[4:8] == b"ftyp":
            return data, "mp4", "video/mp4"
        picture = picture_info(data)
        if picture and photo is None:
            photo = (data, *picture)
    return photo


async def send_story_menu(ctx, user, menu, story_examples):
    bundle_buttons = [
        {"text": f"Оба сюжета · {price_text(bundle.first_price + bundle.second_price)}",
         "callback_data": f"moroz:bundle:{menu.order_id}:{bundle.code}"}
        for bundle in menu.bundles
    ]
    await send_card(ctx, user.id, "Выберите сюжет для видеопоздравления.", bundle_buttons)
    for story, product in menu.stories:
        body = f"{story.name} · {price_text(product.list_price)}\n\n{story.description}"
        button = {"text": "Выбрать этот сюжет", "callback_data": f"moroz:story:{menu.order_id}:{story.code}"}
        preview = await select_preview(ctx.env.models, await story_examples(ctx.env.models, story.id))
        await send_card(ctx, user.id, body[:1024] if preview else body[:4096], [button], preview)
