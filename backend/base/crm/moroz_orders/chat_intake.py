"""Native Telegram and MAX intake on persisted FARA messages."""

import logging
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from backend.base.crm.chat.models.chat_member import ChatMember
from backend.base.crm.users.models.users import SYSTEM_USER_ID
from .creative import choose_variant
from .bundles import BUNDLE_FIELDS, scenario_prompt, scene_for, start_bundle
from .media import load_private_file, picture_info, receipt_info
from .payment import payment_instructions

logger = logging.getLogger(__name__)

CODE = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
ACTIVE = ("story", "materials", "payment", "paid", "production", "ready")
ORDER_FIELDS = ["id", "sale_id", "state", "story_id", "materials_ready",
                "qr_state", "qr_amount", "receipt_id", "receipt_pending", "external_chat_key", "bundle_id", "active_scene_id", "migration_hold"]
STORY_FIELDS = ["id", "code", "name", "description", "product_id"]


@dataclass(frozen=True)
class TelegramStoryMenu:
    order_id: int
    stories: list
    bundles: list


@dataclass(frozen=True)
class ExampleReply:
    story_id: int


async def story_examples(models, story_id):
    return await models.moroz_story_example.sudo().search(
        filter=[("story_id", "=", story_id), ("active", "=", True)],
        fields=["id", "name", "public_url", "attachment_id"], limit=5, sort="id", order="ASC",
    )


async def send_examples(ctx, user, reply):
    models = ctx.env.models
    examples = await story_examples(models, reply.story_id)
    sent = False
    for example in examples:
        if not example.attachment_id:
            if public_link(example.public_url):
                await models.chat_message.sudo().send(
                    chat_id=ctx.chat_id, author=user, body=f"{example.name}: {example.public_url}",
                    files=[], connector_id=ctx.connector.id, lead_id=ctx.lead_id,
                )
                sent = True
            continue
        data = await load_private_file(models, example.attachment_id.id, "moroz_story_example", example.id)
        media = picture_info(data)
        if not media and data and data[4:8] == b"ftyp":
            media = ("mp4", "video/mp4")
        if not media:
            continue
        ext, mime = media
        async with ctx.env.apps.db.get_transaction():
            message = await models.chat_message.sudo().post_message(
                chat_id=ctx.chat_id, author_user_id=user.id, body=example.name,
                connector_id=ctx.connector.id, lead_id=ctx.lead_id,
            )
            copy = models.attachment(
                name=f"example-{example.id}.{ext}", mimetype=mime, content=data,
                res_model="chat_message", res_id=message.id, public=False,
            )
            copy.id = await models.attachment.sudo().create(payload=copy)
        if not await message.sudo()._send_external(ctx.connector.id, user.id, [copy]):
            await message.sudo().update(models.chat_message(send_failed=True), fields=["send_failed"])
        sent = True
    if not sent:
        await models.chat_message.sudo().send(
            chat_id=ctx.chat_id, author=user, body="Для этого сюжета пока нет примеров.",
            files=[], connector_id=ctx.connector.id, lead_id=ctx.lead_id,
        )


def is_direct(ctx):
    if ctx.strategy.strategy_type == "telegram":
        return ctx.adapter.raw.get("message", {}).get("chat", {}).get("type") == "private"
    if ctx.strategy.strategy_type == "max_bot":
        return ctx.adapter.raw.get("message", {}).get("recipient", {}).get("chat_type") == "dialog"
    return False


async def available_stories(models, catalog_key, code=None):
    domain = [("active", "=", True), ("catalog_key", "=", catalog_key)]
    if code is not None:
        domain.append(("code", "=", code))
    stories = await models.moroz_story.sudo().search(
        filter=domain, fields=STORY_FIELDS, limit=30, sort="id", order="ASC",
    )
    for story in stories:
        if not CODE.fullmatch(story.code):
            continue
        product = await models.product.sudo().search_one(
            filter=[("id", "=", story.product_id.id), ("active", "=", True), ("type", "=", "service")],
            fields=["id", "uom_id", "list_price", "company_id"],
        )
        if product and product.uom_id and product.list_price > 0:
            yield story, product


async def choices(ctx, catalog_key, order_id):
    models = ctx.env.models
    stories = [entry async for entry in available_stories(models, catalog_key)]
    lines = [f"/story {story.code} — {story.name}" for story, _ in stories]
    bundles = await models.moroz_bundle.sudo().search(
        filter=[("active", "=", True), ("catalog_key", "=", catalog_key)], fields=BUNDLE_FIELDS, limit=10,
    )
    bundles = [bundle for bundle in bundles if CODE.fullmatch(bundle.code)]
    if (stories or bundles) and ctx.strategy.strategy_type == "telegram":
        return TelegramStoryMenu(order_id, stories, bundles)
    lines.extend(f"/bundle {bundle.code} — {bundle.name}" for bundle in bundles)
    return "Выберите сюжет командой:\n" + "\n".join(lines) if lines else "Доступных сюжетов пока нет."


async def select_story(models, order, story, product):
    sale = await models.sale.sudo().search_one(
        filter=[("id", "=", order.sale_id.id)], fields=["id", "company_id"],
    )
    if product.company_id and (not sale.company_id or sale.company_id.id != product.company_id.id):
        return False
    line = models.sale_line
    await line.sudo().create(payload=line(
        sale_id=sale.id, product_id=product.id, product_uom_id=product.uom_id.id,
        product_uom_qty=1, price_unit=product.list_price,
    ))
    await order.sudo().update(models.moroz_order(state="materials", story_id=story.id), fields=["state", "story_id"])
    return True


async def order_request(ctx, channel, text, db):
    models = ctx.env.models
    orders = models.moroz_order
    order = await orders.sudo().search_one(
        filter=[("channel_id", "=", channel.id), ("chat_id", "=", ctx.chat_id), ("state", "in", list(ACTIVE))],
        fields=ORDER_FIELDS,
    )
    callback_order = ctx.adapter.raw.get("moroz_callback_order")
    if callback_order is not None and (not order or callback_order != order.id):
        return "Это меню уже устарело. Откройте актуальную заявку командой /video."
    if order and order.migration_hold:
        return "Заявка на проверке переноса. Продолжить поможет оператор."
    if text == "/video":
        if not order:
            lead = await models.lead.sudo().search_one(
                filter=[("id", "=", ctx.lead_id), ("active", "=", True),
                        ("partner_id", "=", ctx.author_partner_id), ("connector_id", "=", ctx.connector.id)],
                fields=["id", "partner_id", "user_id", "company_id", "name", "notes"],
            )
            if not lead:
                return "Не удалось открыть заявку. Напишите в приёмную."
            sale_id = await lead.create_sale(funnel_id=channel.funnel_id.id if channel.funnel_id else None)
            order_id = await orders.sudo().create(payload=orders(
                sale_id=sale_id, intake_key=f"chat:{ctx.connector.id}:{ctx.message.id}",
                state="story", channel_id=channel.id, chat_id=ctx.chat_id,
                external_chat_key=str(ctx.adapter.chat_id),
            ))
            return await choices(ctx, channel.catalog_key, order_id)
        if not order.external_chat_key:
            sale = await models.sale.sudo().search_one(
                filter=[("id", "=", order.sale_id.id), ("partner_id", "=", ctx.author_partner_id)],
                fields=["id"],
            )
            if not sale:
                return None
            await order.sudo().update(
                orders(external_chat_key=str(ctx.adapter.chat_id)), fields=["external_chat_key"],
            )
        if order.state == "story":
            return await choices(ctx, channel.catalog_key, order.id)
        if order.state == "payment" and order.qr_state == "sent":
            return "Чек уже принят, оператор его проверит." if order.receipt_id else payment_instructions(order.qr_amount)
        if order.bundle_id and order.active_scene_id and order.state in ("materials", "production"):
            scene = await scene_for(ctx.env, order, order.active_scene_id.id)
            if not scene.materials_ready:
                story = await models.moroz_story.sudo().search_one(filter=[("id", "=", scene.story_id.id)], fields=["name"])
                return scenario_prompt(scene, story.name)
        if order.state == "materials" and not order.materials_ready:
            return "Заявка открыта. Пришлите фото. Когда всё загрузите, отправьте /done."
        return "Заявка уже принята. Мы сообщим, когда будет следующий шаг."

    if not order:
        return "Для новой заявки отправьте /video." if text.startswith("/story") or text == "/done" else None
    if order.external_chat_key and order.external_chat_key != str(ctx.adapter.chat_id):
        return None
    if text == "/examples":
        story = order.story_id
        if order.bundle_id and order.active_scene_id:
            scene = await scene_for(ctx.env, order, order.active_scene_id.id)
            story = scene.story_id
        return ExampleReply(story.id) if story else "Сначала выберите сюжет."
    if text.startswith(("/frame ", "/voice ")):
        command, _, value = text.partition(" ")
        return await choose_variant(ctx, order, command[1:], value.strip(), db)
    if text == "/receipt" or (order.state == "payment" and ctx.attachments_payload):
        if order.state != "payment":
            return "Чек можно загрузить после получения QR."
        await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (order.sale_id.id,))
        order = await orders.sudo().search_one(filter=[("id", "=", order.id)], fields=ORDER_FIELDS)
        if order.state != "payment" or order.qr_state != "sent":
            return "Чек можно загрузить после получения QR."
        if text == "/receipt":
            if order.receipt_id:
                return "Чек уже принят. Если нужно его заменить, напишите оператору."
            await order.sudo().update(orders(receipt_pending=True), fields=["receipt_pending"])
            if not ctx.attachments_payload:
                return "Приложите чек JPG, PNG или PDF до 8 МБ."
        elif order.receipt_id or not order.receipt_pending:
            return "Чек уже принят, оператор его проверит." if order.receipt_id else "Для загрузки чека отправьте /receipt."
        for entry in ctx.attachments_payload:
            data = await load_private_file(models, entry["id"], "chat_message", ctx.message.id)
            file = receipt_info(data)
            if not file:
                continue
            ext, mime = file
            target = await models.attachment.sudo().create(payload=models.attachment(
                name=f"payment-receipt.{ext}", mimetype=mime, content=data,
                res_model="sales", res_id=order.sale_id.id, public=False,
            ))
            await order.sudo().update(
                orders(receipt_id=target, receipt_pending=False), fields=["receipt_id", "receipt_pending"],
            )
            return "Чек принят. Оператор проверит оплату."
        return "Не удалось принять чек. Приложите JPG, PNG или PDF до 8 МБ."

    if text.startswith("/bundle "):
        if order.state != "story":
            return "Сюжет уже выбран. Для изменения напишите в приёмную."
        parts = text.split()
        if len(parts) != 2 or not CODE.fullmatch(parts[1]):
            return await choices(ctx, channel.catalog_key, order.id)
        return await start_bundle(models, order, parts[1], channel.catalog_key)

    if text.startswith("/story"):
        if order.state != "story":
            return "Сюжет уже выбран. Для изменения напишите в приёмную."
        parts = text.split()
        if len(parts) != 2 or not CODE.fullmatch(parts[1]):
            return await choices(ctx, channel.catalog_key, order.id)
        match = await anext(available_stories(models, channel.catalog_key, code=parts[1]), None)
        if not match:
            return await choices(ctx, channel.catalog_key, order.id)
        story, product = match
        if not await select_story(models, order, story, product):
            return "Сюжет сейчас недоступен. Выберите другой."
        examples = await story_examples(models, story.id)
        links = [f"{item.name}: {item.public_url}" for item in examples if public_link(item.public_url)]
        if any(item.attachment_id for item in examples):
            links.append("Фото и видео для примера: /examples.")
        return "\n".join([
            story.name, story.description[:700], *links,
            "Пришлите фото JPG или PNG до 8 МБ. Когда всё загрузите, отправьте /done.",
        ])[:3900]

    scene = None
    if order.bundle_id and order.active_scene_id and order.state in ("materials", "production"):
        scene = await scene_for(ctx.env, order, order.active_scene_id.id)
    if not (scene and not scene.materials_ready) and (order.state != "materials" or order.materials_ready):
        return "Материалы уже переданы оператору." if text == "/done" else None
    if text == "/done":
        if not await models.moroz_material.sudo().search_one(
            filter=[("order_id", "=", order.id), ("scene_id", "=", scene.id if scene else None)], fields=["id"],
        ):
            return "Сначала пришлите хотя бы одно фото JPG или PNG."
        if scene:
            await scene.sudo().update(models.moroz_scene(materials_ready=True), fields=["materials_ready"])
            if scene.position == 2:
                return "Материалы второй сцены приняты. Повторно платить не нужно."
        await order.sudo().update(orders(materials_ready=True), fields=["materials_ready"])
        return "Материалы приняты. Оператор проверит их и сообщит, как оплатить заказ."
    if ctx.attachments_payload:
        count = await store_photos(ctx, order, scene)
        return f"Принято фото: {count}. Можно прислать ещё или отправить /done." if count else (
            "Фото не добавлено. Проверьте формат JPG/PNG, размер до 8 МБ и лимит 5 фото."
        )
    return None


def public_link(value):
    try:
        url = urlsplit(value)
        return url.scheme == "https" and bool(url.hostname) and not url.username and not url.password
    except ValueError:
        return False


async def store_photos(ctx, order, scene=None):
    models = ctx.env.models
    materials = models.moroz_material
    current = await materials.sudo().search(filter=[("order_id", "=", order.id), ("scene_id", "=", scene.id if scene else None)], fields=["id"], limit=5)
    count = 0
    for entry in ctx.attachments_payload:
        if len(current) + count >= 5:
            break
        data = await load_private_file(models, entry["id"], "chat_message", ctx.message.id)
        image = picture_info(data)
        if not image:
            continue
        ext, mime = image
        target = await models.attachment.sudo().create(payload=models.attachment(
            name=(f"scene-{scene.position}-" if scene else "") + f"photo-{len(current) + count + 1}.{ext}", mimetype=mime, content=data,
            res_model="sales", res_id=order.sale_id.id, public=False,
        ))
        await materials.sudo().create(payload=materials(order_id=order.id, scene_id=scene.id if scene else None, source_id=entry["id"], attachment_id=target))
        count += 1
    return count


async def subscribe_assigned_operator(ctx):
    if ctx.strategy.strategy_type != "telegram" or not ctx.lead_id or not is_direct(ctx):
        return
    models = ctx.env.models
    channel = await models.moroz_channel.sudo().search_one(
        filter=[("connector_id", "=", ctx.connector.id), ("active", "=", True)], fields=["id"],
    )
    if not channel:
        return
    lead = await models.lead.sudo().search_one(
        filter=[("id", "=", ctx.lead_id), ("connector_id", "=", ctx.connector.id)],
        fields=["user_id"],
    )
    if not lead or not lead.user_id:
        return
    user_id = lead.user_id.id
    async with ctx.env.apps.db.get_transaction() as db:
        await db.execute("SELECT pg_advisory_xact_lock(%s, %s)", (84152, ctx.chat_id))
        if await ChatMember.get_membership(ctx.chat_id, user_id):
            return
        await models.chat(id=ctx.chat_id)._ensure_membership(ctx.chat_id, user_id)
    try:
        await ctx.env.apps.chat.chat_manager.notify_new_chat(user_id, ctx.chat_id)
    except Exception as error:
        logger.warning("Could not notify operator about chat %s (%s)", ctx.chat_id, type(error).__name__)


async def handle_incoming(ctx):
    text = (ctx.adapter.text or "").strip()
    if not ctx.author_partner_id or not ctx.lead_id or not is_direct(ctx):
        return
    start = ctx.strategy.strategy_type == "telegram" and text in ("/start", "/start video")
    if not start and text not in ("/video", "/done", "/receipt", "/examples") and not text.startswith(("/story", "/bundle ", "/frame ", "/voice ")) and not ctx.attachments_payload:
        return
    models = ctx.env.models
    channel = await models.moroz_channel.sudo().search_one(
        filter=[("connector_id", "=", ctx.connector.id), ("active", "=", True)],
        fields=["id", "funnel_id", "catalog_key", "start_video"],
    )
    if not channel or (start and not channel.start_video):
        return
    if start:
        text = "/video"
    external = await models.chat_external_chat.sudo().search(
        filter=[("chat_id", "=", ctx.chat_id), ("connector_id", "=", ctx.connector.id)],
        fields=["external_id"], limit=2,
    )
    if len(external) != 1 or str(external[0].external_id) != str(ctx.adapter.chat_id):
        return
    async with ctx.env.apps.db.get_transaction() as db:
        # Do not lock the chat row here: outbound payment messages update it
        # while holding the sale lock, which receipts also acquire.
        await db.execute("SELECT pg_advisory_xact_lock(%s, %s)", (84152, ctx.chat_id))
        seen = await models.moroz_incoming_event.sudo().search_one(
            filter=[("message_id", "=", ctx.message.id)], fields=["id"],
        )
        if seen:
            return
        await models.moroz_incoming_event.sudo().create(payload=models.moroz_incoming_event(message_id=ctx.message.id))
        reply = await order_request(ctx, channel, text, db)
    if not reply:
        return
    # FARA sends and stores the reply through the same connector as the input.
    user = await models.user.sudo().search_one(filter=[("id", "=", SYSTEM_USER_ID)], fields=["id", "name"])
    if isinstance(reply, TelegramStoryMenu):
        from .telegram_menu import send_story_menu

        await send_story_menu(ctx, user, reply, story_examples)
        return
    if isinstance(reply, ExampleReply):
        await send_examples(ctx, user, reply)
        return
    await models.chat_message.sudo().send(
        chat_id=ctx.chat_id, author=user, body=reply, files=[],
        connector_id=ctx.connector.id, lead_id=ctx.lead_id,
    )
