"""Send an operator-selected payment QR to the original order conversation."""

import logging

from fastapi import HTTPException

from backend.base.crm.chat.models.chat_member import ChatMember, ChatPermissions
from .media import load_private_file, picture_info

log = logging.getLogger(__name__)


def payment_instructions(amount, *, receipt_button=False):
    instructions = ("После оплаты нажмите «Отправить подтверждение» и приложите чек."
                    if receipt_button else "После оплаты отправьте /receipt и приложите чек.")
    return f"К оплате {amount:.2f} ₽ по QR. {instructions}"


async def order_connector(models, order):
    channel = await models.moroz_channel.sudo().search_one(
        filter=[("id", "=", order.channel_id.id), ("active", "=", True)], fields=["connector_id"],
    )
    connector = await models.chat_connector.sudo().search_one(
        filter=[("id", "=", channel.connector_id.id if channel else 0), ("active", "=", True)],
    )
    if not connector or connector.type not in ("telegram", "max_bot"):
        raise HTTPException(409, "MOROZ_PAYMENT_CONNECTOR_UNAVAILABLE")
    links = await models.chat_external_chat.sudo().search(
        filter=[("chat_id", "=", order.chat_id.id), ("connector_id", "=", connector.id)],
        fields=["external_id"], limit=2,
    )
    if len(links) != 1 or links[0].external_id != order.external_chat_key:
        raise HTTPException(409, "MOROZ_PAYMENT_CHAT_CHANGED")
    return connector


async def send_qr(env, user, sale_id, attachment_id):
    models = env.models
    orders = models.moroz_order
    async with env.apps.db.get_transaction() as db:
        await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (sale_id,))
        sale = await models.sale.search_one(
            filter=[("id", "=", sale_id)], fields=["id", "lead_id", "amount_total", "amount_paid"],
        )
        order = await orders.sudo().search_one(
            filter=[("sale_id", "=", sale_id)],
            fields=["id", "state", "channel_id", "chat_id", "external_chat_key", "materials_ready",
                    "qr_state", "qr_attachment_id", "qr_amount", "migration_hold"],
        )
        if not sale or not order or not order.channel_id or not order.chat_id or not order.external_chat_key:
            raise HTTPException(404, "MOROZ_PAYMENT_CHAT_NOT_FOUND")
        if not user.is_admin:
            member = await ChatMember.check_membership(order.chat_id.id, user.id)
            ChatMember.check_permissions(member, ChatPermissions(can_write=True))
        if order.migration_hold:
            raise HTTPException(409, "MOROZ_MIGRATION_HOLD")
        if order.qr_state == "sent":
            if not order.qr_attachment_id or order.qr_attachment_id.id != attachment_id or order.qr_amount != sale.amount_total:
                raise HTTPException(409, "MOROZ_QR_ALREADY_SENT")
            return
        if order.qr_state in ("sending", "uncertain"):
            raise HTTPException(409, "MOROZ_QR_REQUIRES_REVIEW")
        if order.state not in ("materials", "payment") or not order.materials_ready or sale.amount_total <= 0 or sale.amount_paid:
            raise HTTPException(409, "MOROZ_PAYMENT_NOT_READY")

        connector = await order_connector(models, order)
        data = await load_private_file(models, attachment_id, "sales", sale_id, privileged=False)
        image = picture_info(data)
        if not image:
            raise HTTPException(422, "MOROZ_QR_IMAGE_REQUIRED")
        extension, mime = image
        chat_id = order.chat_id.id
        lead_id = sale.lead_id.id if sale.lead_id else None
        external_chat = order.external_chat_key
        amount = sale.amount_total
        telegram = connector.type == "telegram"
        instructions = payment_instructions(amount, receipt_button=telegram)
        message = await models.chat_message.sudo().post_message(
            chat_id=chat_id, author_user_id=user.id, body=instructions,
            connector_id=connector.id, lead_id=lead_id,
        )
        attachment = models.attachment(
            name=f"payment-qr.{extension}", mimetype=mime, content=data,
            res_model="chat_message", res_id=message.id, public=False,
        )
        attachment.id = await models.attachment.sudo().create(payload=attachment)
        await order.sudo().update(orders(
            state="payment", qr_state="sending", qr_attachment_id=attachment_id, qr_amount=amount,
            update_user_id=user.id,
        ), fields=["state", "qr_state", "qr_attachment_id", "qr_amount", "update_user_id"])

    media_options = {}
    if telegram:
        media_options = {
            "caption": instructions,
            "reply_markup": {"inline_keyboard": [[{
                "text": "Отправить подтверждение",
                "callback_data": f"moroz:receipt:{order.id}",
            }]]},
        }
    try:
        external_id, _ = await connector.strategy.sudo().chat_send_message_binary(
            connector, connector.outbox_account_id, external_chat, attachment, **media_options,
        )
        if not external_id:
            raise RuntimeError("Missing external identifier")
        async with env.apps.db.get_transaction():
            await models.chat_external_message.sudo().create_link(
                external_id=str(external_id), connector_id=connector.id, message_id=message.id,
                external_chat_id=external_chat,
            )
            await order.sudo().update(orders(qr_state="sent"), fields=["qr_state"])
    except Exception:
        log.warning("Moroz payment QR delivery could not be confirmed for order %s", order.id)
        await order.sudo().update(orders(qr_state="uncertain"), fields=["qr_state"])
        await message.sudo().update(models.chat_message(send_failed=True), fields=["send_failed"])
        raise HTTPException(502, "MOROZ_QR_REQUIRES_REVIEW") from None

    if telegram:
        return
    try:
        await connector.strategy.sudo().chat_send_message(
            connector, connector.outbox_account_id, instructions, chat_id=external_chat,
        )
    except Exception:
        # The QR has already been accepted. The customer can get instructions via /video.
        log.warning("Moroz payment instructions could not be delivered for order %s", order.id)
