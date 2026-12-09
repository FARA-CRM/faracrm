"""Deliver an accepted, private result via the original order conversation."""

import logging

from fastapi import HTTPException

from backend.base.crm.chat.models.chat_member import ChatMember, ChatPermissions
from .circle import CircleError, prepare_square
from .payment import order_connector

log = logging.getLogger(__name__)
MAX_DELIVERY = 50 * 1024 * 1024
FILE_FIELDS = [
    "id", "size", "storage_id", "storage_file_id", "storage_file_url", "storage_parent_id",
    "name", "mimetype", "res_model", "res_id",
]


async def send_result(env, user, sale_id, *, circle=False):
    models = env.models
    orders = models.moroz_order
    delivery_field = 'circle_state' if circle else 'delivery_state'
    async with env.apps.db.get_transaction() as db:
        await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (sale_id,))
        sale = await models.sale.search_one(
            filter=[("id", "=", sale_id)], fields=["id", "lead_id", "amount_total", "amount_paid"],
        )
        order = await orders.sudo().search_one(
            filter=[("sale_id", "=", sale_id)],
            fields=["id", "state", "result_id", "channel_id", "chat_id", "external_chat_key", "delivery_state", "circle_state", "story_id", "migration_hold"],
        )
        if not sale or not order or not order.channel_id or not order.chat_id or not order.external_chat_key:
            raise HTTPException(404, "MOROZ_DELIVERY_CHAT_NOT_FOUND")
        if not user.is_admin:
            member = await ChatMember.check_membership(order.chat_id.id, user.id)
            ChatMember.check_permissions(member, ChatPermissions(can_write=True))
        if order.migration_hold:
            raise HTTPException(409, "MOROZ_MIGRATION_HOLD")
        state = getattr(order, delivery_field)
        if order.state == "delivered" and state == "sent":
            return
        if state in ("sending", "uncertain"):
            raise HTTPException(409, "MOROZ_DELIVERY_REQUIRES_REVIEW")
        expected = "delivered" if circle else "ready"
        if order.state != expected or not sale.amount_total or sale.amount_paid != sale.amount_total or not order.result_id:
            raise HTTPException(409, "MOROZ_DELIVERY_NOT_READY")
        connector = await order_connector(models, order)
        source = await models.attachment.search_one(filter=[
            ("id", "=", order.result_id.id), ("res_model", "=", "sales"), ("res_id", "=", sale_id),
            ("public", "=", False), ("mimetype", "=", "video/mp4"),
        ], fields=FILE_FIELDS)
        if not source or not source.size or not 0 < source.size <= MAX_DELIVERY:
            raise HTTPException(422, "MOROZ_DELIVERY_FILE_UNAVAILABLE")
        data = await source.read_content()
        if not data or len(data) > MAX_DELIVERY or data[4:8] != b"ftyp":
            raise HTTPException(422, "MOROZ_DELIVERY_FILE_UNAVAILABLE")
        if circle:
            story = await models.moroz_story.sudo().search_one(
                filter=[("id", "=", order.story_id.id)], fields=["circle_include_floor"],
            ) if order.story_id else None
            try:
                data = await prepare_square(data, include_floor=bool(story and story.circle_include_floor))
            except CircleError:
                raise HTTPException(422, "MOROZ_CIRCLE_PREPARATION_FAILED") from None
            circle_id = await models.attachment.sudo().create(payload=models.attachment(
                name="video-square.mp4", mimetype="video/mp4", content=data,
                res_model="sales", res_id=sale_id, public=False,
            ))
        else:
            circle_id = None
        message = await models.chat_message.sudo().post_message(
            chat_id=order.chat_id.id, author_user_id=user.id, body=("Ваш видеокружок готов." if connector.type == "telegram" else "Квадратная версия видео.")
            if circle else "Ваше видео готово.",
            connector_id=connector.id, lead_id=sale.lead_id.id if sale.lead_id else None,
        )
        attachment = models.attachment(
            name="video-square.mp4" if circle else "video.mp4", mimetype="video/mp4", content=data,
            res_model="chat_message", res_id=message.id, public=False,
        )
        attachment.id = await models.attachment.sudo().create(payload=attachment)
        changes = {delivery_field: "sending"}
        if circle_id:
            changes["circle_id"] = circle_id
        await order.sudo().update(orders(**changes), fields=list(changes))

    try:
        strategy = connector.strategy.sudo()
        if circle and connector.type == "telegram":
            external_id = await strategy.chat_send_video_note(connector, order.external_chat_key, attachment)
        else:
            external_id, _ = await strategy.chat_send_message_binary(
                connector, connector.outbox_account_id, order.external_chat_key, attachment,
            )
        if not external_id:
            raise RuntimeError("Missing external identifier")
        async with env.apps.db.get_transaction():
            await models.chat_external_message.sudo().create_link(
                external_id=str(external_id), connector_id=connector.id, message_id=message.id,
                external_chat_id=order.external_chat_key,
            )
            changes = {
                delivery_field: "sent", "update_user_id": user.id,
                ("circle_reference" if circle else "delivery_reference"): f"{connector.id}:{external_id}",
            }
            if not circle:
                changes["state"] = "delivered"
            await order.sudo().update(orders(**changes), fields=list(changes))
    except Exception:
        log.warning("Moroz video delivery could not be confirmed for order %s", order.id)
        await order.sudo().update(orders(**{delivery_field: "uncertain"}), fields=[delivery_field])
        await message.sudo().update(models.chat_message(send_failed=True), fields=["send_failed"])
        raise HTTPException(502, "MOROZ_DELIVERY_REQUIRES_REVIEW") from None
