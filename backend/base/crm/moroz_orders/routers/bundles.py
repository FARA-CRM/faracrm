"""Read package scenes and assemble the final private film."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import PositiveInt

from backend.base.crm.auth_token.app import AuthTokenApp
from ..app import OPERATOR
from ..bundles import SCENE_FIELDS
from ..delivery import FILE_FIELDS, MAX_DELIVERY
from ..film import AssemblyError, assemble_scene_video
from .generations import order_for
from .orders import require, with_sale

router_private = APIRouter(
    prefix="/moroz-orders/by-sale", tags=["Moroz package"],
    dependencies=[Depends(AuthTokenApp.verify_access)],
)


async def scenes_for(models, order):
    return await models.moroz_scene.sudo().search(
        filter=[("order_id", "=", order.id)], fields=SCENE_FIELDS,
        limit=3, sort="position", order="ASC",
    )


@router_private.get("/{sale_id}/scenes")
async def scenes(request: Request, sale_id: PositiveInt):
    require(request, OPERATOR)
    env = request.app.state.env
    await with_sale(env, sale_id)
    order = await order_for(env, sale_id)
    data = []
    for scene in await scenes_for(env.models, order):
        materials = await env.models.moroz_material.sudo().search(
            filter=[("order_id", "=", order.id), ("scene_id", "=", scene.id)],
            fields=["attachment_id"], limit=5,
        )
        data.append({
            "id": scene.id, "position": scene.position, "story_id": scene.story_id.id,
            "story": scene.story_id.name,
            "active": bool(order.active_scene_id and order.active_scene_id.id == scene.id),
            "materials_ready": scene.materials_ready,
            "material_ids": [item.attachment_id.id for item in materials if item.attachment_id],
            "result_id": scene.result_id.id if scene.result_id else None,
        })
    return {"data": data}


@router_private.post("/{sale_id}/assemble")
async def assemble(request: Request, sale_id: PositiveInt):
    require(request, OPERATOR)
    env = request.app.state.env
    models = env.models
    await with_sale(env, sale_id)
    async with env.apps.db.get_transaction() as db:
        await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (sale_id,))
        sale = await with_sale(env, sale_id)
        order = await order_for(env, sale_id)
        if order.migration_hold:
            raise HTTPException(409, "MOROZ_MIGRATION_HOLD")
        if not order.bundle_id:
            raise HTTPException(422, "MOROZ_ORDER_HAS_NO_SCENES")
        if order.state in ("ready", "delivered") and order.result_id:
            return {"id": order.id, "state": order.state, "result_id": order.result_id.id}
        if order.state != "production" or not sale.amount_total or sale.amount_paid != sale.amount_total:
            raise HTTPException(409, "MOROZ_PRODUCTION_NOT_READY")
        parts = await scenes_for(models, order)
        if [part.position for part in parts] != [1, 2] or any(not part.result_id for part in parts):
            raise HTTPException(409, "MOROZ_BUNDLE_SCENES_INCOMPLETE")
        clips = []
        for part in parts:
            source = await models.attachment.search_one(filter=[
                ("id", "=", part.result_id.id), ("res_model", "=", "sales"), ("res_id", "=", sale_id),
                ("public", "=", False), ("mimetype", "=", "video/mp4"),
            ], fields=FILE_FIELDS)
            data = await source.read_content() if source and source.size and 0 < source.size <= MAX_DELIVERY else None
            if not data or len(data) > MAX_DELIVERY or data[4:8] != b"ftyp":
                raise HTTPException(422, "MOROZ_BUNDLE_SCENE_FILE_INVALID")
            clips.append(data)
        try:
            film = await assemble_scene_video(*clips)
        except AssemblyError:
            raise HTTPException(422, "MOROZ_BUNDLE_ASSEMBLY_FAILED") from None
        attachment = await models.attachment.sudo().create(payload=models.attachment(
            name="bundle-film.mp4", mimetype="video/mp4", content=film,
            res_model="sales", res_id=sale_id, public=False,
        ))
        await order.sudo().update(models.moroz_order(state="ready", result_id=attachment),
                                  fields=["state", "result_id"])
        return {"id": order.id, "state": "ready", "result_id": attachment}
