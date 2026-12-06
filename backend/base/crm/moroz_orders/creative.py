"""Approve a published creative take from the original client chat."""

from fastapi import HTTPException


async def creative_order(env, sale_id):
    order = await env.models.moroz_order.sudo().search_one(
        filter=[("sale_id", "=", sale_id)],
        fields=["id", "state", "story_id", "sale_id", "chat_id", "channel_id", "external_chat_key", "bundle_id", "active_scene_id", "migration_hold"],
    )
    if not order:
        raise HTTPException(404, "MOROZ_ORDER_NOT_FOUND")
    return order


async def choose_variant(ctx, order, kind, value, db):
    if order.state != "production" or not order.external_chat_key:
        return "Выбор варианта появится после подтверждения оплаты."
    if not value.isascii() or not value.isdecimal() or len(value) > 9:
        return f"Укажите номер варианта: /{kind} НОМЕР."
    await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (order.sale_id.id,))
    current = await creative_order(ctx.env, order.sale_id.id)
    if current.state != "production" or current.migration_hold:
        return "Работа по заявке уже завершена."
    if current.bundle_id and not current.active_scene_id:
        return "Выбор для всех сцен уже завершён."
    scene_id = current.active_scene_id.id if current.active_scene_id else None
    variants = ctx.env.models.moroz_variant
    item = await variants.sudo().search_one(
        filter=[("id", "=", int(value)), ("order_id", "=", order.id), ("scene_id", "=", scene_id), ("kind", "=", kind),
                ("state", "=", "ready"), ("publication", "=", "sent")],
        fields=["id", "selected"],
    )
    if not item:
        return "Вариант не найден в этой заявке."
    selected = await variants.sudo().search_one(
        filter=[("order_id", "=", order.id), ("scene_id", "=", scene_id), ("kind", "=", kind), ("selected", "=", True)],
        fields=["id"],
    )
    if selected and selected.id != item.id:
        return "Вариант уже подтверждён. Для изменения напишите оператору."
    if not item.selected:
        await item.sudo().update(variants(selected=True), fields=["selected"])
    return "Кадр подтверждён." if kind == "frame" else "Озвучка подтверждена."
