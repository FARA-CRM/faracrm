"""Relay a child's letter or an explicit guardian reply through FARA."""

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


async def letter_media(ctx, kind):
    if len(ctx.attachments_payload) != 1:
        return None
    source = await ctx.env.models.attachment.sudo().search_one(
        filter=[("id", "=", ctx.attachments_payload[0]["id"]), ("res_model", "=", "chat_message"),
                ("res_id", "=", ctx.message.id), ("public", "=", False)],
        fields=["size", "name", "mimetype", "storage_id", "storage_file_id", "storage_file_url", "storage_parent_id",
                "res_model", "res_id"],
    )
    if not source or not source.size or not 0 < source.size <= 20 * 1024 * 1024:
        return None
    data = await source.sudo().read_content()
    if not data or len(data) > 20 * 1024 * 1024:
        return None
    if kind == "video_note":
        return ("letter-video-note.mp4", "video/mp4", data) if data[4:8] == b"ftyp" else None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "letter-photo.png", "image/png", data
    if data.startswith(b"\xff\xd8\xff"):
        return "letter-photo.jpg", "image/jpeg", data
    return None


async def route_letter(ctx):
    if ctx.strategy.strategy_type != "telegram" or not ctx.author_partner_id:
        return
    raw = ctx.adapter.raw.get("message", {})
    sender, chat = raw.get("from", {}), raw.get("chat", {})
    text = (raw.get("text") or raw.get("caption") or "").strip()
    kind = "video_note" if raw.get("video_note") else "photo" if raw.get("photo") else None
    if (chat.get("type") != "private" or chat.get("id") != sender.get("id")
            or text.startswith("/") or not (text or kind) or (ctx.attachments_payload and not kind)):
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
        family = await models.moroz_family_link.sudo().search_one(
            filter=[("id", "=", family.id), ("state", "=", "approved")], fields=FAMILY_FIELDS,
        )
        if not family:
            return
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
        media = await letter_media(ctx, kind) if kind else None
        if kind and not media:
            return
        prefix = ("Письмо ребёнка. Чтобы ответить, ответьте на это сообщение.\n\n"
                  if direction == "to_parent" else "Ответ от взрослого.\n\n")
        limit = 1024 if kind == "photo" else 4096
        body = prefix + text if len((prefix + text).encode("utf-16-le")) // 2 <= limit else text
        outgoing = await messages.post_message(
            chat_id=target["chat_id"], connector_id=connector.id, author_user_id=SYSTEM_USER_ID, body=body,
        )
        attachment = None
        if media:
            name, mime, content = media
            attachment = models.attachment(
                name=name, mimetype=mime, content=content, public=False,
                res_model="chat_message", res_id=outgoing.id,
            )
            attachment.id = await models.attachment.sudo().create(payload=attachment)
        delivery_id = await deliveries.create(payload=models.moroz_letter_delivery(
            family_id=family.id, source_message_id=ctx.message.id, target_message_id=outgoing.id,
            direction=direction, state="sending",
        ))
    state = "uncertain"
    try:
        strategy = connector.strategy.sudo()
        if kind == "video_note":
            external_id = await strategy.chat_send_video_note(connector, target_identity.external_key, attachment, length=None)
        elif kind == "photo":
            external_id, _ = await strategy.chat_send_message_binary(
                connector, connector.outbox_account_id, target_identity.external_key, attachment, caption=body,
            )
        else:
            external_id, _ = await strategy.chat_send_message(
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
