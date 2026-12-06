"""Deliver an accepted, private result via the original order conversation."""

import logging

from fastapi import HTTPException

from backend.base.crm.chat.models.chat_member import ChatMember, ChatPermissions
from .payment import order_connector

log = logging.getLogger(__name__)
MAX_DELIVERY = 50 * 1024 * 1024
FILE_FIELDS = [
    "id", "size", "storage_id", "storage_file_id", "storage_file_url", "storage_parent_id",
    "name", "mimetype", "res_model", "res_id",
]


async def send_result(env, user, sale_id):
    models = env.models
    orders = models.moroz_order
    async with env.apps.db.get_transaction() as db:
        await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (sale_id,))
        sale = await models.sale.search_one(
            filter=[("id", "=", sale_id)], fields=["id", "lead_id", "amount_total", "amount_paid"],
        )
        order = await orders.sudo().search_one(
            filter=[("sale_id", "=", sale_id)],
            fields=["id", "state", "result_id", "channel_id", "chat_id", "external_chat_key", "delivery_state"],
        )
        if not sale or not order or not order.channel_id or not order.chat_id or not order.external_chat_key:
            raise HTTPException(404, "MOROZ_DELIVERY_CHAT_NOT_FOUND")
        if not user.is_admin:
            member = await ChatMember.check_membership(order.chat_id.id, user.id)
            ChatMember.check_permissions(member, ChatPermissions(can_write=True))
        if order.state == "delivered" and order.delivery_state == "sent":
            return
        if order.delivery_state in ("sending", "uncertain"):
            raise HTTPException(409, "MOROZ_DELIVERY_REQUIRES_REVIEW")
        if order.state != "ready" or not sale.amount_total or sale.amount_paid != sale.amount_total or not order.result_id:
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
        message = await models.chat_message.sudo().post_message(
            chat_id=order.chat_id.id, author_user_id=user.id, body="Ваше видео готово.",
            connector_id=connector.id, lead_id=sale.lead_id.id if sale.lead_id else None,
        )
        attachment = models.attachment(
            name="video.mp4", mimetype="video/mp4", content=data,
            res_model="chat_message", res_id=message.id, public=False,
        )
        attachment.id = await models.attachment.sudo().create(payload=attachment)
        await order.sudo().update(orders(delivery_state="sending"), fields=["delivery_state"])

    try:
        external_id, _ = await connector.strategy.sudo().chat_send_message_binary(
            connector, connector.outbox_account_id, order.external_chat_key, attachment,
        )
        if not external_id:
            raise RuntimeError("Missing external identifier")
        async with env.apps.db.get_transaction():
            await models.chat_external_message.sudo().create_link(
                external_id=str(external_id), connector_id=connector.id, message_id=message.id,
                external_chat_id=order.external_chat_key,
            )
            await order.sudo().update(orders(
                state="delivered", delivery_state="sent", delivery_reference=f"{connector.id}:{external_id}",
                update_user_id=user.id,
            ), fields=["state", "delivery_state", "delivery_reference", "update_user_id"])
    except Exception:
        log.warning("Moroz video delivery could not be confirmed for order %s", order.id)
        await order.sudo().update(orders(delivery_state="uncertain"), fields=["delivery_state"])
        await message.sudo().update(models.chat_message(send_failed=True), fields=["send_failed"])
        raise HTTPException(502, "MOROZ_DELIVERY_REQUIRES_REVIEW") from None
