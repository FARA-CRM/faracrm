"""Scenario frame and voice variants for a paid order."""

import logging
import re
import subprocess
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, PositiveInt, StringConstraints

from backend.base.crm.auth_token.app import AuthTokenApp
from backend.base.crm.chat.models.chat_member import ChatMember, ChatPermissions
from backend.base.crm.video_generation.provider import ProviderError
from backend.base.crm.video_generation.router import PrivateInputRoute, require_operator
from ..app import OPERATOR
from ..creative import creative_order
from ..bundles import scene_for
from ..media import picture_info
from ..payment import order_connector
from ..voice import MAX_AUDIO, synthesize, voice_key
from .orders import require, with_sale

log = logging.getLogger(__name__)
router_private = APIRouter(
    prefix="/moroz-orders/by-sale", tags=["Moroz creative variants"],
    dependencies=[Depends(AuthTokenApp.verify_access)], route_class=PrivateInputRoute,
)
FIELDS = ["id", "kind", "state", "publication", "selected", "attachment_id", "scene_id"]
FILE_FIELDS = [
    "id", "size", "storage_id", "storage_file_id", "storage_file_url", "storage_parent_id",
    "name", "mimetype", "res_model", "res_id",
]


class VoiceTake(BaseModel):
    request_id: UUID
    scene_id: PositiveInt | None = None
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)] | None = None


def view(item):
    return {"id": item.id, "kind": item.kind, "state": item.state, "publication": item.publication,
            "selected": bool(item.selected), "attachment_id": item.attachment_id.id if item.attachment_id else None,
            "scene_id": item.scene_id.id if item.scene_id else None}


async def paid_order(env, sale_id, db):
    await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (sale_id,))
    sale = await with_sale(env, sale_id)
    order = await creative_order(env, sale_id)
    if order.migration_hold or order.state != "production" or not sale.amount_total or sale.amount_paid != sale.amount_total:
        raise HTTPException(409, "MOROZ_PRODUCTION_NOT_READY")
    return sale, order


async def asset(env, sale_id, name, mime, content):
    model = env.models.attachment
    return await model.sudo().create(payload=model(
        name=name, mimetype=mime, content=content, public=False, res_model="sales", res_id=sale_id,
    ))


@router_private.get("/{sale_id}/variants")
async def variants(request: Request, sale_id: PositiveInt):
    require(request, OPERATOR)
    env = request.app.state.env
    await with_sale(env, sale_id)
    order = await creative_order(env, sale_id)
    rows = await env.models.moroz_variant.sudo().search(
        filter=[("order_id", "=", order.id)], fields=FIELDS, limit=30, sort="id", order="ASC",
    )
    return {"data": [view(row) for row in rows]}


@router_private.post("/{sale_id}/frames/{generation_id}")
async def stage_frame(request: Request, sale_id: PositiveInt, generation_id: PositiveInt):
    require(request, OPERATOR)
    env = request.app.state.env
    models = env.models
    await with_sale(env, sale_id)
    async with env.apps.db.get_transaction() as db:
        _, order = await paid_order(env, sale_id, db)
        generation = await models.video_generation.sudo().search_one(filter=[
            ("id", "=", generation_id), ("moroz_order_id", "=", order.id),
            ("generation_type", "=", "image"), ("status", "=", "done"),
        ], fields=["id", "moroz_scene_id"])
        if not generation:
            raise HTTPException(404, "MOROZ_FRAME_RESULT_NOT_FOUND")
        scene = await scene_for(env, order, generation.moroz_scene_id.id if generation.moroz_scene_id else None, active=True)
        key = f"image:{generation_id}"
        existing = await models.moroz_variant.sudo().search_one(filter=[("key", "=", key)], fields=FIELDS)
        if existing:
            return view(existing)
        source = await models.attachment.sudo().search_one(filter=[
            ("res_model", "=", "video_generation"), ("res_id", "=", generation_id), ("public", "=", False),
            ("mimetype", "in", ["image/png", "image/jpeg"]),
        ], fields=FILE_FIELDS)
        data = await source.sudo().read_content() if source and source.size and 0 < source.size <= MAX_AUDIO else None
        image = picture_info(data)
        if not image:
            raise HTTPException(422, "MOROZ_FRAME_INVALID")
        ext, mime = image
        attachment = await asset(env, sale_id, f"frame-{generation_id}.{ext}", mime, data)
        model = models.moroz_variant
        item = await model.sudo().create(payload=model(
            order_id=order.id, scene_id=scene.id if scene else None, key=key, kind="frame", state="ready", attachment_id=attachment,
        ))
        return view(await model.sudo().search_one(filter=[("id", "=", item)], fields=FIELDS))


@router_private.post("/{sale_id}/voice-takes")
async def voice_take(request: Request, sale_id: PositiveInt, body: VoiceTake):
    require(request, OPERATOR)
    require_operator(request)
    env = request.app.state.env
    models = env.models
    model = models.moroz_variant
    await with_sale(env, sale_id)
    key = voice_key()
    if not key:
        raise HTTPException(409, "MOROZ_VOICE_NOT_CONFIGURED")
    async with env.apps.db.get_transaction() as db:
        _, order = await paid_order(env, sale_id, db)
        scene = await scene_for(env, order, body.scene_id, active=True)
        if scene and not scene.materials_ready:
            raise HTTPException(409, "MOROZ_SCENE_NOT_READY")
        story_id = scene.story_id if scene else order.story_id
        story = await models.moroz_story.sudo().search_one(
            filter=[("id", "=", story_id.id)], fields=["narration", "voice_reference", "voice_model"],
        ) if story_id else None
        text = (body.text or (story.narration if story else "") or "").strip()
        if not story or not text or len(text) > 1000 or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", story.voice_model or "") or not story.voice_reference:
            raise HTTPException(422, "MOROZ_VOICE_SCENARIO_INCOMPLETE")
        request_key = f"voice:{order.id}:{scene.id if scene else 0}:{body.request_id}"
        prior = await model.sudo().search_one(filter=[("key", "=", request_key)], fields=[*FIELDS, "text"])
        if prior:
            if prior.text != text:
                raise HTTPException(409, "MOROZ_VOICE_REQUEST_CONFLICT")
            return view(prior)
        variants = await model.sudo().search(
            filter=[("order_id", "=", order.id), ("scene_id", "=", scene.id if scene else None), ("kind", "=", "voice")], fields=["id", "selected"], limit=2,
        )
        if len(variants) >= 2 or any(item.selected for item in variants):
            raise HTTPException(409, "MOROZ_VOICE_LIMIT")
        take = await model.sudo().create(payload=model(
            order_id=order.id, scene_id=scene.id if scene else None, key=request_key, kind="voice", text=text,
            create_user_id=request.state.session.user_id.id,
        ))

    try:
        data = await synthesize(text, model=story.voice_model, reference=story.voice_reference, key=key)
    except (ProviderError, httpx.HTTPError, OSError, ValueError, subprocess.SubprocessError):
        await model(id=take).sudo().update(model(state="uncertain"), fields=["state"])
        raise HTTPException(502, "MOROZ_VOICE_REQUIRES_REVIEW") from None
    async with env.apps.db.get_transaction():
        attachment = await asset(env, sale_id, f"voice-take-{take}.mp3", "audio/mpeg", data)
        await model(id=take).sudo().update(model(state="ready", attachment_id=attachment),
                                             fields=["state", "attachment_id"])
    return view(await model.sudo().search_one(filter=[("id", "=", take)], fields=FIELDS))


@router_private.post("/{sale_id}/variants/{variant_id}/publish")
async def publish(request: Request, sale_id: PositiveInt, variant_id: PositiveInt):
    require(request, OPERATOR)
    env = request.app.state.env
    models = env.models
    actor = request.state.session.user_id
    await with_sale(env, sale_id)
    async with env.apps.db.get_transaction() as db:
        sale, order = await paid_order(env, sale_id, db)
        if not order.chat_id or not order.channel_id or not order.external_chat_key:
            raise HTTPException(404, "MOROZ_VARIANT_CHAT_NOT_FOUND")
        if not actor.is_admin:
            member = await ChatMember.check_membership(order.chat_id.id, actor.id)
            ChatMember.check_permissions(member, ChatPermissions(can_write=True))
        items = models.moroz_variant
        item = await items.sudo().search_one(
            filter=[("id", "=", variant_id), ("order_id", "=", order.id), ("state", "=", "ready")], fields=FIELDS,
        )
        if not item or not item.attachment_id:
            raise HTTPException(404, "MOROZ_VARIANT_NOT_FOUND")
        if item.publication == "sent":
            return view(item)
        await scene_for(env, order, item.scene_id.id if item.scene_id else None, active=True)
        if item.publication != "idle":
            raise HTTPException(409, "MOROZ_VARIANT_SEND_REQUIRES_REVIEW")
        connector = await order_connector(models, order)
        source = await models.attachment.search_one(filter=[
            ("id", "=", item.attachment_id.id), ("public", "=", False),
            ("res_model", "=", "sales"), ("res_id", "=", sale_id),
        ], fields=FILE_FIELDS)
        data = await source.read_content() if source and source.size and 0 < source.size <= MAX_AUDIO else None
        if not data:
            raise HTTPException(404, "MOROZ_VARIANT_FILE_NOT_FOUND")
        caption = (f"Кадр №{item.id}. Подтвердите: /frame {item.id}" if item.kind == "frame"
                   else f"Озвучка №{item.id}. Подтвердите: /voice {item.id}")
        message = await models.chat_message.sudo().post_message(
            chat_id=order.chat_id.id, author_user_id=actor.id, body=caption,
            connector_id=connector.id, lead_id=sale.lead_id.id if sale.lead_id else None,
        )
        attach = models.attachment(
            name=source.name, mimetype=source.mimetype, content=data,
            res_model="chat_message", res_id=message.id, public=False,
        )
        await models.attachment.sudo().create(payload=attach)
        await item.sudo().update(items(publication="sending"), fields=["publication"])

    try:
        strategy = connector.strategy.sudo()
        external_id, _ = await strategy.chat_send_message_binary(
            connector, connector.outbox_account_id, order.external_chat_key, attach,
        )
        if not external_id:
            raise RuntimeError("Missing external identifier")
        await strategy.chat_send_message(connector, connector.outbox_account_id, caption, chat_id=order.external_chat_key)
        async with env.apps.db.get_transaction():
            await models.chat_external_message.sudo().create_link(
                external_id=str(external_id), connector_id=connector.id, message_id=message.id,
                external_chat_id=order.external_chat_key,
            )
            await item.sudo().update(items(publication="sent"), fields=["publication"])
    except Exception:
        log.warning("Moroz creative variant delivery could not be confirmed for variant %s", item.id)
        await item.sudo().update(items(publication="uncertain"), fields=["publication"])
        await message.sudo().update(models.chat_message(send_failed=True), fields=["send_failed"])
        raise HTTPException(502, "MOROZ_VARIANT_SEND_REQUIRES_REVIEW") from None
    return view(await items.sudo().search_one(filter=[("id", "=", item.id)], fields=FIELDS))
