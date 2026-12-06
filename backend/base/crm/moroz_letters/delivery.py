"""Relay a child's text letter or an explicit guardian reply through FARA."""

from fastapi import HTTPException

from backend.base.crm.users.models.users import SYSTEM_USER_ID
from .routers.families import PrivateTelegramChat, verified_chat

FAMILY_FIELDS = ["id", "state", "child_chat_id", "parent_chat_id", "child_connector_id", "parent_connector_id",
                 "child_external_key", "parent_external_key"]


async def family_for(ctx, db, reply_to):
    models = ctx.env.models
    key = str(ctx.adapter.chat_id)
    families = models.moroz_family_link.sudo()
    child = await families.search_one(
        filter=[("state", "=", "approved"), ("child_chat_id", "=", ctx.chat_id),
                ("child_connector_id", "=", ctx.connector.id), ("child_external_key", "=", key)],
        fields=FAMILY_FIELDS,
    )
    if child or reply_to is None:
        return child, "to_parent"
    rows = await db.execute("""
        SELECT delivery.family_id
        FROM moroz_letter_delivery AS delivery
        JOIN moroz_family_link AS family ON family.id=delivery.family_id
        JOIN chat_external_message AS sent ON sent.message_id=delivery.target_message_id
        WHERE delivery.state='sent' AND delivery.direction='to_parent' AND family.state='approved'
          AND family.parent_chat_id=%s AND family.parent_connector_id=%s AND family.parent_external_key=%s
          AND sent.connector_id=%s AND sent.external_chat_id=%s AND sent.external_id=%s
        LIMIT 2
    """, (ctx.chat_id, ctx.connector.id, key, ctx.connector.id, key, str(reply_to)))
    if len(rows) != 1:
        return None, "to_child"
    return await families.search_one(filter=[("id", "=", rows[0]["family_id"])], fields=FAMILY_FIELDS), "to_child"


def identity(family, side):
    return PrivateTelegramChat(connector_id=getattr(family, f"{side}_connector_id").id,
                               external_key=getattr(family, f"{side}_external_key"))


async def route_letter(ctx):
    if ctx.strategy.strategy_type != "telegram" or not ctx.author_partner_id:
        return
    raw = ctx.adapter.raw.get("message", {})
    sender, chat = raw.get("from", {}), raw.get("chat", {})
    text = raw.get("text", "").strip()
    if chat.get("type") != "private" or chat.get("id") != sender.get("id") or not text or text.startswith("/"):
        return
    reply_to = raw.get("reply_to_message", {}).get("message_id")
    models = ctx.env.models
    deliveries = models.moroz_letter_delivery.sudo()
    messages = models.chat_message.sudo()

    async with ctx.env.apps.db.get_transaction() as db:
        family, direction = await family_for(ctx, db, reply_to)
        if not family:
            return
        for chat_id in sorted((family.child_chat_id.id, family.parent_chat_id.id)):
            await db.execute("SELECT pg_advisory_xact_lock(%s, %s)", (84154, chat_id))
        if await deliveries.search_one(filter=[("source_message_id", "=", ctx.message.id)], fields=["id"]):
            return
        source_side, target_side = ("child", "parent") if direction == "to_parent" else ("parent", "child")
        try:
            source = await verified_chat(db, identity(family, source_side), active_only=True)
            target_identity = identity(family, target_side)
            target = await verified_chat(db, target_identity, active_only=True)
        except HTTPException:
            return
        if (source["chat_id"] != ctx.chat_id or source["partner_id"] != ctx.author_partner_id
                or target["chat_id"] != getattr(family, f"{target_side}_chat_id").id):
            return
        connector = await models.chat_connector.sudo().search_one(
            filter=[("id", "=", target_identity.connector_id), ("active", "=", True)],
        )
        if not connector:
            return
        prefix = ("Письмо ребёнка. Чтобы ответить, ответьте на это сообщение.\n\n"
                  if direction == "to_parent" else "Ответ от взрослого.\n\n")
        body = prefix + text if len((prefix + text).encode("utf-16-le")) // 2 <= 4096 else text
        outgoing = await messages.post_message(
            chat_id=target["chat_id"], connector_id=connector.id, author_user_id=SYSTEM_USER_ID, body=body,
        )
        delivery_id = await deliveries.create(payload=models.moroz_letter_delivery(
            family_id=family.id, source_message_id=ctx.message.id, target_message_id=outgoing.id,
            direction=direction, state="sending",
        ))
    state = "uncertain"
    try:
        external_id, _ = await connector.strategy.sudo().chat_send_message(
            connector, connector.outbox_account_id, body, chat_id=target_identity.external_key,
        )
        if external_id:
            async with ctx.env.apps.db.get_transaction():
                await models.chat_external_message.sudo().create_link(
                    external_id=external_id, external_chat_id=target_identity.external_key,
                    connector_id=connector.id, message_id=outgoing.id,
                )
                await models.moroz_letter_delivery(id=delivery_id).sudo().update(
                    models.moroz_letter_delivery(state="sent"), fields=["state"],
                )
            state = "sent"
    finally:
        if state != "sent":
            async with ctx.env.apps.db.get_transaction():
                await outgoing.sudo().update(models.chat_message(send_failed=True), fields=["send_failed"])
                await models.moroz_letter_delivery(id=delivery_id).sudo().update(
                    models.moroz_letter_delivery(state="uncertain"), fields=["state"],
                )
