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
    try:
        await select_variant(ctx.env.models, current, kind, int(value))
    except HTTPException as error:
        return {
            "MOROZ_VARIANT_ORDER_CLOSED": "Работа по заявке уже завершена.",
            "MOROZ_VARIANT_SCENE_CLOSED": "Выбор для всех сцен уже завершён.",
            "MOROZ_VARIANT_NOT_FOUND": "Вариант не найден в этой заявке.",
            "MOROZ_VARIANT_ALREADY_SELECTED": "Вариант уже подтверждён. Для изменения напишите оператору.",
        }[error.detail]
    return "Кадр подтверждён." if kind == "frame" else "Озвучка подтверждена."


async def select_variant(models, order, kind, variant_id):
    """Select a take while the caller holds the sale lock."""
    if order.state != "production" or order.migration_hold:
        raise HTTPException(409, "MOROZ_VARIANT_ORDER_CLOSED")
    if order.bundle_id and not order.active_scene_id:
        raise HTTPException(409, "MOROZ_VARIANT_SCENE_CLOSED")
    scene_id = order.active_scene_id.id if order.active_scene_id else None
    variants = models.moroz_variant.sudo()
    scope = [("order_id", "=", order.id), ("scene_id", "=", scene_id), ("kind", "=", kind)]
    item = await variants.search_one(
        filter=[*scope, ("id", "=", variant_id), ("state", "=", "ready"), ("publication", "=", "sent")],
        fields=["id", "selected"],
    )
    if not item:
        raise HTTPException(404, "MOROZ_VARIANT_NOT_FOUND")
    selected = await variants.search_one(filter=[*scope, ("selected", "=", True)], fields=["id"])
    if selected and selected.id != item.id:
        raise HTTPException(409, "MOROZ_VARIANT_ALREADY_SELECTED")
    if not item.selected:
        await item.sudo().update(models.moroz_variant(selected=True), fields=["selected"])
