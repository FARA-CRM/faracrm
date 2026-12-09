"""Link agent runs and selected results to a paid FARA order."""

from base64 import b64encode
from hashlib import sha256

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import PositiveInt

from backend.base.crm.auth_token.app import AuthTokenApp
from backend.base.crm.video_generation.router import (
    CreatorRequest, GenerationReceipt, PrivateInputRoute, create_generation,
)
from ..app import OPERATOR
from ..creative import creative_order
from ..bundles import SCENE_FIELDS, scene_for
from ..media import load_private_file, picture_info
from .orders import require, with_sale

router_private = APIRouter(
    prefix="/moroz-orders/by-sale", tags=["Moroz generation"],
    dependencies=[Depends(AuthTokenApp.verify_access)], route_class=PrivateInputRoute,
)
MAX_RESULT = 64 * 1024 * 1024


class OrderGeneration(CreatorRequest):
    material_id: PositiveInt | None = None
    scene_id: PositiveInt | None = None


async def order_for(env, sale_id):
    order = await env.models.moroz_order.sudo().search_one(
        filter=[("sale_id", "=", sale_id)], fields=["id", "state", "result_id", "bundle_id", "active_scene_id", "migration_hold"],
    )
    if not order:
        raise HTTPException(404, "MOROZ_ORDER_NOT_FOUND")
    return order


@router_private.get("/{sale_id}/generations")
async def generations(request: Request, sale_id: PositiveInt):
    require(request, OPERATOR)
    env = request.app.state.env
    await with_sale(env, sale_id)
    order = await order_for(env, sale_id)
    rows = await env.models.video_generation.sudo().search(
        filter=[("moroz_order_id", "=", order.id)],
        fields=["id", "provider", "model", "generation_type", "status", "error", "moroz_scene_id"],
        sort="id", order="DESC", limit=50,
    )
    return {"data": [
        {"id": row.id, "provider": row.provider, "model": row.model,
         "generation_type": row.generation_type, "status": row.status, "error": row.error,
         "scene_id": row.moroz_scene_id.id if row.moroz_scene_id else None}
        for row in rows
    ]}


@router_private.post("/{sale_id}/generations", response_model=GenerationReceipt, status_code=202)
async def submit(request: Request, sale_id: PositiveInt, body: OrderGeneration):
    require(request, OPERATOR)
    env = request.app.state.env
    await with_sale(env, sale_id)
    order = await order_for(env, sale_id)
    if order.migration_hold:
        raise HTTPException(409, "MOROZ_MIGRATION_HOLD")
    scene = await scene_for(env, order, body.scene_id)
    reference_audio = None
    if body.generation_type == "video":
        creative = await creative_order(env, sale_id)
        story_id = scene.story_id if scene else creative.story_id
        story = await env.models.moroz_story.sudo().search_one(
            filter=[("id", "=", story_id.id)], fields=["require_creative_choice"],
        ) if story_id else None
        if story and story.require_creative_choice:
            if body.material_id or body.frame_base64:
                raise HTTPException(422, "MOROZ_APPROVED_INPUT_ONLY")
            chosen = await env.models.moroz_variant.sudo().search(filter=[
                ("order_id", "=", order.id), ("scene_id", "=", scene.id if scene else None),
                ("selected", "=", True), ("state", "=", "ready"),
            ], fields=["kind", "attachment_id"], limit=3)
            files = {item.kind: item.attachment_id.id for item in chosen if item.attachment_id}
            if len(chosen) != 2 or files.keys() != {"frame", "voice"}:
                raise HTTPException(409, "MOROZ_CREATIVE_CHOICE_REQUIRED")
            frame = await load_private_file(env.models, files["frame"], "sales", sale_id, privileged=False)
            reference_audio = await load_private_file(env.models, files["voice"], "sales", sale_id, privileged=False)
            if not picture_info(frame) or not reference_audio:
                raise HTTPException(409, "MOROZ_APPROVED_INPUT_MISSING")
            body = body.model_copy(update={"frame_base64": b64encode(frame).decode("ascii")})
    if body.material_id is not None:
        if body.frame_base64 is not None:
            raise HTTPException(422, "MOROZ_ONE_GENERATION_INPUT_REQUIRED")
        material = await env.models.moroz_material.sudo().search_one(filter=[
            ("order_id", "=", order.id), ("scene_id", "=", scene.id if scene else None),
            ("attachment_id", "=", body.material_id),
        ], fields=["id"])
        data = await load_private_file(env.models, body.material_id, "sales", sale_id, privileged=False) if material else None
        if not picture_info(data):
            raise HTTPException(404, "MOROZ_INPUT_NOT_FOUND")
        body = body.model_copy(update={"frame_base64": b64encode(data).decode("ascii")})

    async def lock_order(db):
        await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (sale_id,))
        sale = await with_sale(env, sale_id)
        current = await order_for(env, sale_id)
        if current.id != order.id or current.migration_hold or current.state != "production" or not sale.amount_total or sale.amount_paid != sale.amount_total:
            raise HTTPException(409, "MOROZ_PRODUCTION_NOT_READY")

        if scene:
            current_scene = await scene_for(env, current, scene.id, active=True)
            if not current_scene.materials_ready or current_scene.result_id:
                raise HTTPException(409, "MOROZ_SCENE_NOT_READY")

    return await create_generation(
        request, body, body.provider, body.model, body.options,
        job_context={
            "moroz_order_id": order.id,
            **({"moroz_scene_id": scene.id} if scene else {}),
            "moroz_input_fingerprint": sha256((body.frame_base64 or "").encode("utf-8") + b"\x00" + (reference_audio or b"")).hexdigest(),
        }, before_submit=lock_order, reference_audio=reference_audio,
    )


@router_private.post("/{sale_id}/generations/{generation_id}/accept")
async def accept(request: Request, sale_id: PositiveInt, generation_id: PositiveInt):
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
        generation = await models.video_generation.sudo().search_one(filter=[
            ("id", "=", generation_id), ("moroz_order_id", "=", order.id),
            ("generation_type", "=", "video"), ("status", "=", "done"),
        ], fields=["id", "moroz_scene_id"])
        if not generation:
            raise HTTPException(404, "MOROZ_GENERATION_RESULT_NOT_FOUND")
        scene = await scene_for(env, order, generation.moroz_scene_id.id if generation.moroz_scene_id else None)
        filename = f"generation-{generation_id}.mp4"
        selected = scene.result_id if scene else order.result_id
        if selected or order.state in ("ready", "delivered"):
            previous = await models.attachment.search_one(filter=[
                ("id", "=", selected.id if selected else 0),
                ("res_model", "=", "sales"), ("res_id", "=", sale_id), ("name", "=", filename),
            ], fields=["id"])
            if previous:
                result = {"id": order.id, "state": order.state, "result_id": previous.id}
                if scene:
                    result["scene_id"] = scene.id
                return result
            raise HTTPException(409, "MOROZ_RESULT_CONFLICT")
        if order.state != "production" or not sale.amount_total or sale.amount_paid != sale.amount_total:
            raise HTTPException(409, "MOROZ_PRODUCTION_NOT_READY")
        if scene:
            await scene_for(env, order, scene.id, active=True)
        sources = await models.attachment.sudo().search(filter=[
            ("res_model", "=", "video_generation"), ("res_id", "=", generation.id),
            ("name", "=", "generation.mp4"), ("public", "=", False), ("mimetype", "=", "video/mp4"),
        ], fields=["id", "size", "storage_id", "storage_file_id", "storage_file_url", "storage_parent_id",
                   "name", "mimetype", "res_model", "res_id"], limit=2)
        if len(sources) != 1 or not sources[0].size or not 0 < sources[0].size <= MAX_RESULT:
            raise HTTPException(404, "MOROZ_GENERATION_FILE_NOT_FOUND")
        data = await sources[0].sudo().read_content()
        if not data or len(data) > MAX_RESULT or data[4:8] != b"ftyp":
            raise HTTPException(409, "MOROZ_GENERATION_FILE_INVALID")
        attachment_id = await models.attachment.sudo().create(payload=models.attachment(
            name=filename, mimetype="video/mp4", content=data,
            res_model="sales", res_id=sale_id, public=False,
        ))
        if scene:
            await scene.sudo().update(models.moroz_scene(result_id=attachment_id), fields=["result_id"])
            pending = await models.moroz_scene.sudo().search_one(
                filter=[("order_id", "=", order.id), ("result_id", "=", None)], fields=SCENE_FIELDS,
                sort="position", order="ASC",
            )
            await order.sudo().update(
                models.moroz_order(active_scene_id=pending.id if pending else None), fields=["active_scene_id"],
            )
            return {"id": order.id, "state": "production", "result_id": attachment_id, "scene_id": scene.id}
        await order.sudo().update(models.moroz_order(state="ready", result_id=attachment_id),
                                  fields=["state", "result_id"])
        return {"id": order.id, "state": "ready", "result_id": attachment_id}
