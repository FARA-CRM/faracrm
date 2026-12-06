"""Native two-scene packages sold together."""

from fastapi import HTTPException

SCENE_FIELDS = ["id", "position", "story_id", "order_id", "materials_ready", "result_id"]
BUNDLE_FIELDS = ["name", "code", "first_story_id", "second_story_id", "first_price", "second_price"]


async def scene_for(env, order, scene_id, *, active=False):
    if not order.bundle_id:
        if scene_id is not None:
            raise HTTPException(422, "MOROZ_ORDER_HAS_NO_SCENES")
        return None
    if not scene_id:
        raise HTTPException(422, "MOROZ_SCENE_REQUIRED")
    scene = await env.models.moroz_scene.sudo().search_one(
        filter=[("order_id", "=", order.id), ("id", "=", scene_id)], fields=SCENE_FIELDS,
    )
    if not scene:
        raise HTTPException(404, "MOROZ_SCENE_NOT_FOUND")
    if active and (not order.active_scene_id or order.active_scene_id.id != scene.id):
        raise HTTPException(409, "MOROZ_SCENE_NOT_ACTIVE")
    return scene


def scenario_prompt(scene, story_name):
    return f"Сцена {scene.position} из 2: {story_name}. Пришлите фото JPG или PNG, затем /done."


async def start_bundle(ctx, order, code, catalog_key):
    models = ctx.env.models
    bundle = await models.moroz_bundle.sudo().search_one(
        filter=[("code", "=", code), ("active", "=", True), ("catalog_key", "=", catalog_key)], fields=BUNDLE_FIELDS,
    )
    if (not bundle or bundle.first_story_id.id == bundle.second_story_id.id
            or bundle.first_price <= 0 or bundle.second_price <= 0):
        return "Этот комплект сейчас недоступен."
    sale = await models.sale.sudo().search_one(
        filter=[("id", "=", order.sale_id.id)], fields=["id", "company_id"],
    )
    catalog = []
    for story_id, price in ((bundle.first_story_id.id, bundle.first_price),
                            (bundle.second_story_id.id, bundle.second_price)):
        story = await models.moroz_story.sudo().search_one(
            filter=[("id", "=", story_id), ("active", "=", True), ("catalog_key", "=", catalog_key)], fields=["id", "name", "product_id"],
        )
        product = await models.product.sudo().search_one(
            filter=[("id", "=", story.product_id.id), ("active", "=", True), ("type", "=", "service")],
            fields=["id", "uom_id", "company_id"],
        ) if story else None
        if not product or not product.uom_id or (
            product.company_id and (not sale.company_id or product.company_id.id != sale.company_id.id)
        ):
            return "Одна из сцен комплекта сейчас недоступна."
        catalog.append((story, product, price))

    scene_ids = []
    for position, (story, product, price) in enumerate(catalog, 1):
        await models.sale_line.sudo().create(payload=models.sale_line(
            sale_id=sale.id, product_id=product.id, product_uom_id=product.uom_id.id,
            sequence=position * 10, product_uom_qty=1, price_unit=price,
        ))
        scene_ids.append(await models.moroz_scene.sudo().create(payload=models.moroz_scene(
            order_id=order.id, position=position, story_id=story.id,
        )))
    await order.sudo().update(models.moroz_order(
        bundle_id=bundle.id, active_scene_id=scene_ids[0], state="materials",
    ), fields=["bundle_id", "active_scene_id", "state"])
    return f"{bundle.name} · {bundle.first_price + bundle.second_price:.2f} ₽ за обе сцены.\n" + scenario_prompt(
        models.moroz_scene(position=1), catalog[0][0].name,
    )
