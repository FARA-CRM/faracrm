"""Messenger-authenticated Mini App order details and private media."""

from base64 import b64decode
from binascii import Error as Base64Error
from hashlib import sha1, sha256
import hmac
import json
import os
from time import time
from typing import Annotated, Literal
from urllib.parse import parse_qsl
from uuid import uuid4

from httpx import HTTPError

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, PositiveInt, StringConstraints, model_validator

from backend.base.crm.auth_token.app import AuthTokenApp

from ..bundles import scene_for, start_bundle
from ..chat_intake import ACTIVE, ORDER_FIELDS, available_stories, select_story
from ..creative import select_variant
from ..delivery import FILE_FIELDS, MAX_DELIVERY
from ..media import MAX_IMAGE, load_private_file, picture_info, receipt_info
from .migration import restore_route

router_public = APIRouter(
    prefix="/moroz-orders/mini-app", tags=["Moroz Mini App"],
    dependencies=[Depends(AuthTokenApp.use_anonymous_session)],
)

STATUS = {
    "story": "Выберите сюжет", "materials": "Ждём материалы", "payment": "Ждём оплату",
    "paid": "Оплата подтверждена", "production": "Готовим видео", "ready": "Видео готово",
    "delivered": "Доставлено", "superseded": "Заменён при переносе",
}
WRITE_ACTIONS = {"input", "materials_done", "proof", "choice"}


SUPPORT_TOPICS = {
    "support": "Вопрос в приёмную",
    "support_custom": "Свой сюжет",
    "support_night": "Ночной визит",
    "support_gift": "Подарок под ёлкой",
    "support_order": "Вопрос по заказу",
}


class Launch(BaseModel, extra="forbid"):
    platform: Literal["telegram", "max"]
    init_data: Annotated[str, StringConstraints(min_length=1, max_length=16000)]
    action: Literal["catalog", "list", "detail", "media", "start", "input", "materials_done", "proof", "choice", "support", "support_list"] = "list"
    id: Annotated[str, StringConstraints(pattern=r"^(?:[1-9][0-9]{0,18}|[A-F0-9]{10})$")] | None = None
    kind: Literal["video", "qr", "frame", "voice"] | None = None
    item: PositiveInt | None = None
    story: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,31}$")] | None = None
    file: Annotated[str, StringConstraints(min_length=1, max_length=((MAX_IMAGE + 2) // 3) * 4)] | None = None

    topic: Literal["support", "support_custom", "support_night", "support_gift", "support_order"] | None = None
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3500)] | None = None
    request_id: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{16,64}$")] | None = None

    @model_validator(mode="after")
    def require_target(self):
        if (self.action not in ("catalog", "list", "start", "support", "support_list")) != (self.id is not None):
            raise ValueError("An order ID is required only for an existing order")
        if (self.action == "start") != (self.story is not None):
            raise ValueError("A new order requires a story")
        if (self.action in ("media", "choice")) != (self.kind is not None):
            raise ValueError("A media or choice request requires a kind")
        if (self.kind in ("frame", "voice")) != (self.item is not None):
            raise ValueError("A variant request requires an item")
        if self.action == "choice" and self.kind not in ("frame", "voice"):
            raise ValueError("Only a frame or voice may be selected")
        if (self.action in ("input", "proof")) != (self.file is not None):
            raise ValueError("A photo or receipt upload requires a file")
        fields = (self.topic, self.text, self.request_id)
        if (self.action == "support" and not all(fields)) or (self.action != "support" and any(fields)):
            raise ValueError("A support request requires a topic, text and request ID")
        return self


def launch_user(data, key):
    items = parse_qsl(data, keep_blank_values=True, strict_parsing=True, max_num_fields=40)
    fields = dict(items)
    if len(fields) != len(items):
        raise ValueError("Duplicate launch field")
    supplied = fields.pop("hash", "")
    canonical = "\n".join(f"{name}={value}" for name, value in sorted(fields.items()))
    expected = hmac.new(key, canonical.encode(), sha256).hexdigest()
    if not supplied.isascii() or not hmac.compare_digest(expected, supplied):
        raise ValueError("Invalid launch signature")
    if not -60 <= time() - int(fields.get("auth_date", "0")) <= 3600:
        raise ValueError("Stale launch")
    user = json.loads(fields.get("user", "{}"))
    account = user.get("id") if isinstance(user, dict) else None
    if type(account) is not int or not 1 <= account < 2**63:
        raise ValueError("Invalid launch user")
    chat = json.loads(fields["chat"]) if "chat" in fields else None
    dialog = chat.get("id") if isinstance(chat, dict) and chat.get("type") == "DIALOG" else None
    return str(account), dialog if type(dialog) is int and dialog and -2**63 <= dialog < 2**63 else None


def platform_config(platform):
    prefix = f"MOROZ_MINI_APP_{platform.upper()}"
    try:
        channel = int(os.environ.get(prefix + "_CHANNEL_ID", "0"))
        key = bytes.fromhex(os.environ.get(prefix + "_KEY_HEX", ""))
    except ValueError:
        channel, key = 0, b""
    if channel <= 0 or len(key) != 32:
        raise HTTPException(503, "MOROZ_MINI_APP_UNAVAILABLE")
    return channel, key


NO_CACHE = {"Cache-Control": "no-store"}


def order_summary(row):
    intake_key = row["intake_key"]
    order_id = intake_key.removeprefix("legacy:core:") if intake_key.startswith("legacy:core:") else str(row["sale_id"])
    status = STATUS.get(row["state"], "В работе")
    if row["migration_hold"]:
        status = "Заказ на сверке"
    elif row["state"] == "payment" and row["receipt_id"]:
        status = "Проверяем оплату"
    return {"id": order_id, "story": row["story"], "status": status, "action": "resume"}


def available_media(row):
    paid = row["amount_total"] > 0 and row["amount_paid"] == row["amount_total"]
    enabled = not row["migration_hold"]
    ready = enabled and paid and row["state"] in ("ready", "delivered") and bool(row["result_id"])
    qr = (enabled and row["state"] == "payment" and row["amount_total"] > 0 and not row["amount_paid"]
          and not row["receipt_id"] and row["qr_state"] == "sent" and row["qr_amount"] == row["amount_total"]
          and bool(row["qr_attachment_id"]))
    return paid, ready, qr


async def published_variants(models, row, paid, *, item=None, kind=None):
    if not paid or row["migration_hold"] or row["state"] != "production" or (row["bundle_id"] and not row["scene_id"]):
        return []
    domain = [
        ("order_id", "=", row["id"]), ("scene_id", "=", row["scene_id"]),
        ("state", "=", "ready"), ("publication", "=", "sent"), ("attachment_id", "!=", None),
    ]
    if item is not None:
        domain += [("id", "=", item), ("kind", "=", kind)]
    return await models.moroz_variant.sudo().search(
        filter=domain, fields=["id", "kind", "selected", "attachment_id"], limit=20,
    )


async def variant_media(models, row, paid, item, kind):
    variants = await published_variants(models, row, paid, item=item, kind=kind)
    if len(variants) == 1:
        data = await load_private_file(models, variants[0].attachment_id.id, "sales", row["sale_id"])
        if kind == "frame":
            image = picture_info(data)
            if image:
                return Response(data, media_type=image[1], headers=NO_CACHE)
        elif data and len(data) >= 4 and (data.startswith(b"ID3") or data[0] == 255 and data[1] & 224 == 224):
            return Response(data, media_type="audio/mpeg", headers=NO_CACHE)
    raise HTTPException(404, "MOROZ_MINI_APP_MEDIA_NOT_FOUND")


async def order_media(models, row, kind, ready, qr):
    if kind == "qr" and qr:
        data = await load_private_file(models, row["qr_attachment_id"], "sales", row["sale_id"])
        image = picture_info(data)
        if image:
            return Response(data, media_type=image[1], headers=NO_CACHE)
    if kind == "video" and ready:
        source = await models.attachment.sudo().search_one(
            filter=[("id", "=", row["result_id"]), ("res_model", "=", "sales"), ("res_id", "=", row["sale_id"]),
                    ("public", "=", False), ("mimetype", "=", "video/mp4")], fields=FILE_FIELDS,
        )
        if source and source.size and 0 < source.size <= MAX_DELIVERY:
            data = await source.sudo().read_content()
            if data and len(data) <= MAX_DELIVERY and data[4:8] == b"ftyp":
                return Response(data, media_type="video/mp4", headers=NO_CACHE)
    raise HTTPException(404, "MOROZ_MINI_APP_MEDIA_NOT_FOUND")


# An established private messenger route is the link between a signed user and a sale.
OWNED_ROUTE = """
    SELECT ch.id AS channel_id, ch.funnel_id, ch.catalog_key, connector.id AS connector_id,
           person.partner_id, link.chat_id, link.external_id
    FROM moroz_channel AS ch
    JOIN chat_connector AS connector ON connector.id=ch.connector_id
    JOIN chat_external_account AS account ON account.connector_id=connector.id
    JOIN contact AS person ON person.id=account.contact_id
    JOIN chat_member AS member ON member.partner_id=person.partner_id AND member.is_active
    JOIN chat_external_chat AS link ON link.chat_id=member.chat_id AND link.connector_id=connector.id
    WHERE ch.id=%s AND ch.active AND connector.type=%s AND connector.active
      AND account.active AND account.external_id=%s AND person.user_id IS NULL
      AND (connector.type <> 'telegram' OR link.external_id=account.external_id)
      AND (SELECT count(*) FROM chat_external_chat AS other_link
           WHERE other_link.chat_id=link.chat_id AND other_link.connector_id=connector.id)=1
      AND (SELECT count(*) FROM chat_member AS other_member
           WHERE other_member.chat_id=link.chat_id AND other_member.is_active AND other_member.partner_id IS NOT NULL)=1
      AND NOT EXISTS (
          SELECT 1 FROM chat_external_account AS other
          JOIN contact AS other_person ON other_person.id=other.contact_id
          WHERE other.connector_id=connector.id AND other.active AND other.id<>account.id
            AND other_person.partner_id=person.partner_id
      )
"""


async def owned_orders(db, channel, kind, user, order_key):
    return await db.execute(f"""
        WITH routes AS ({OWNED_ROUTE})
        SELECT o.id, o.chat_id, o.sale_id, o.intake_key, o.state, o.migration_hold, o.receipt_id, o.materials_ready,
               o.bundle_id, o.result_id, o.qr_attachment_id, o.qr_state, o.qr_amount,
               active_scene.id AS scene_id, active_scene.position AS scene_position, active_scene.materials_ready AS scene_ready,
               (SELECT count(*) FROM moroz_material AS material
                WHERE material.order_id=o.id AND material.scene_id IS NOT DISTINCT FROM active_scene.id) AS material_count,
               sale.amount_total, sale.amount_paid, story.code AS story_code,
               COALESCE(b.name, story.name, 'Новый заказ') AS story
        FROM routes
        JOIN sales AS sale ON sale.partner_id=routes.partner_id
        JOIN moroz_order AS o ON o.sale_id=sale.id AND o.channel_id=routes.channel_id AND o.chat_id=routes.chat_id
        LEFT JOIN moroz_story AS story ON story.id=o.story_id
        LEFT JOIN moroz_bundle AS b ON b.id=o.bundle_id
        LEFT JOIN moroz_scene AS active_scene ON active_scene.id=o.active_scene_id AND active_scene.order_id=o.id
        WHERE sale.active AND o.external_chat_key=routes.external_id
          AND (%s::text IS NULL OR CASE WHEN left(o.intake_key, 12) = 'legacy:core:'
                THEN substring(o.intake_key FROM 13) ELSE o.sale_id::text END = %s)
        ORDER BY o.update_datetime DESC NULLS LAST, o.id DESC
        LIMIT 50
    """, (channel, kind, user, order_key, order_key))


async def customer_catalog(models, channel, kind):
    record = await models.moroz_channel.sudo().search_one(
        filter=[("id", "=", channel), ("active", "=", True)], fields=["connector_id", "catalog_key"],
    )
    if not record or not await models.chat_connector.sudo().search_one(
        filter=[("id", "=", record.connector_id.id), ("type", "=", kind), ("active", "=", True)], fields=["id"],
    ):
        raise HTTPException(503, "MOROZ_MINI_APP_UNAVAILABLE")
    items = [{"code": story.code, "name": story.name, "description": story.description, "price": float(product.list_price)}
             async for story, product in available_stories(models, record.catalog_key)]
    bundles = await models.moroz_bundle.sudo().search(
        filter=[("active", "=", True), ("catalog_key", "=", record.catalog_key)],
        fields=["name", "first_price", "second_price"], limit=2,
    )
    if len(bundles) == 1:
        bundle = bundles[0]
        items.append({"code": "bundle", "name": bundle.name, "description": "Две сцены в одном фильме.",
                      "price": float(bundle.first_price + bundle.second_price)})
    return {"catalog": items}


async def support_history(db, route):
    rows = await db.execute("""
        WITH requests AS (
            SELECT message.id, message.body, message.create_datetime, entry.archived_outgoing
            FROM moroz_support_message AS entry
            JOIN chat_message AS message ON message.id=entry.message_id
            WHERE entry.partner_id=%s AND message.chat_id=%s AND message.connector_id=%s
              AND (message.author_partner_id=entry.partner_id OR entry.archived_outgoing) AND NOT message.is_deleted
        ), messages AS (
            SELECT id, body, create_datetime, CASE WHEN archived_outgoing THEN 'outgoing' ELSE 'incoming' END AS direction
            FROM requests
            UNION ALL
            SELECT reply.id, reply.body, reply.create_datetime, 'outgoing' AS direction
            FROM chat_message AS reply JOIN requests ON reply.parent_id=requests.id AND NOT requests.archived_outgoing
            WHERE reply.chat_id=%s AND reply.connector_id=%s AND reply.author_user_id IS NOT NULL
              AND reply.message_type='comment' AND NOT reply.is_deleted AND NOT reply.send_failed
              AND EXISTS(SELECT 1 FROM chat_external_message AS sent
                         WHERE sent.message_id=reply.id AND sent.connector_id=reply.connector_id)
        )
        SELECT * FROM messages ORDER BY create_datetime DESC, id DESC LIMIT 50
    """, (route["partner_id"], route["chat_id"], route["connector_id"], route["chat_id"], route["connector_id"]))
    return [{"direction": row["direction"], "text": row["body"]} for row in reversed(rows)]


async def post_support(env, route, body):
    models = env.models
    requests = models.moroz_support_message.sudo()
    key = sha256(f"{route['channel_id']}:{route['partner_id']}:{body.request_id}".encode()).hexdigest()
    if await requests.search_one(filter=[("request_key", "=", key)], fields=["id"]):
        return
    lead = await models.lead.sudo().search_one(
        filter=[("active", "=", True), ("partner_id", "=", route["partner_id"]),
                ("connector_id", "=", route["connector_id"])], fields=["id"], sort="id", order="DESC",
    )
    partner = await models.partner.sudo().search_one(filter=[("id", "=", route["partner_id"])], fields=["name"])
    await models.chat(id=route["chat_id"]).sudo().reactivate()
    message = await models.chat_message.sudo().post_message(
        chat_id=route["chat_id"], author_partner_id=route["partner_id"], connector_id=route["connector_id"],
        lead_id=lead.id if lead else None, body="\n\n".join((SUPPORT_TOPICS[body.topic], body.text)),
    )
    await requests.create(payload=models.moroz_support_message(
        request_key=key, partner_id=route["partner_id"], message_id=message.id,
    ))
    payload = message.serialize_for_ws(
        author={"id": route["partner_id"], "name": partner.name, "type": "partner"}, attachments=[],
        author_partner_id=route["partner_id"], partner_id=route["partner_id"], lead_id=lead.id if lead else None,
    )
    await env.apps.chat.chat_manager.send_to_chat(
        chat_id=route["chat_id"],
        message={"type": "new_message", "chat_id": route["chat_id"], "message": payload, "external": True},
    )


async def establish_private_route(env, db, channel, kind, user, dialog):
    route_query = f"{OWNED_ROUTE} LIMIT 2"
    routes = await db.execute(route_query, (channel, kind, user))
    if routes:
        return routes
    if kind == "telegram" and int(user) < 2**52:
        # The signed Telegram user ID is the address of their private bot chat.
        await restore_route(env, channel, kind, user, user, active_only=True)
    elif kind == "max_bot" and dialog is not None:
        models = env.models
        record = await models.moroz_channel.sudo().search_one(
            filter=[("id", "=", channel), ("active", "=", True)], fields=["connector_id"],
        )
        connector = await models.chat_connector.sudo().search_one(
            filter=[("id", "=", record.connector_id.id), ("type", "=", kind), ("active", "=", True)],
            fields=["id", "type", "access_token", "connector_url"],
        ) if record else None
        if not connector:
            raise HTTPException(503, "MOROZ_MINI_APP_UNAVAILABLE")
        try:
            matched = await connector.strategy.private_dialog_matches(connector, dialog, int(user))
        except (HTTPError, ValueError):
            raise HTTPException(503, "MOROZ_MINI_APP_MAX_DIALOG_UNAVAILABLE") from None
        if not matched:
            raise HTTPException(409, "MOROZ_MINI_APP_OPEN_BOT_CHAT")
        await restore_route(env, channel, kind, str(dialog), user, active_only=True)
    else:
        return []
    return await db.execute(route_query, (channel, kind, user))


async def customer_support(env, channel, kind, user, dialog, body):
    route_query = f"{OWNED_ROUTE} LIMIT 2"
    async with env.apps.db.get_transaction() as db:
        routes = (
            await establish_private_route(env, db, channel, kind, user, dialog) if body.action == "support"
            else await db.execute(route_query, (channel, kind, user))
        )
        if len(routes) != 1:
            if body.action == "support_list" and not routes:
                return {"messages": []}
            raise HTTPException(409, "MOROZ_MINI_APP_OPEN_BOT_CHAT")
        route = routes[0]
        if body.action == "support":
            await db.execute("SELECT pg_advisory_xact_lock(%s, %s)", (84152, route["chat_id"]))
            if await db.execute(route_query, (channel, kind, user)) != routes:
                raise HTTPException(409, "MOROZ_MINI_APP_CHAT_CHANGED")
            await post_support(env, route, body)
        return {"messages": await support_history(db, route)}


async def start_order(env, db, channel, kind, user, dialog, code):
    route_query = f"{OWNED_ROUTE} LIMIT 2"
    routes = await db.execute(route_query, (channel, kind, user))
    if not routes and (kind == "telegram" or dialog is not None):
        catalog = await customer_catalog(env.models, channel, kind)
        if code not in {entry["code"] for entry in catalog["catalog"]}:
            raise HTTPException(404, "MOROZ_MINI_APP_STORY_UNAVAILABLE")
        routes = await establish_private_route(env, db, channel, kind, user, dialog)
    if len(routes) != 1:
        raise HTTPException(409, "MOROZ_MINI_APP_OPEN_BOT_CHAT")
    route = routes[0]
    await db.execute("SELECT pg_advisory_xact_lock(%s, %s)", (84152, route["chat_id"]))
    if await db.execute(route_query, (channel, kind, user)) != routes:
        raise HTTPException(409, "MOROZ_MINI_APP_CHAT_CHANGED")

    models = env.models
    orders = models.moroz_order.sudo()
    order = await orders.search_one(
        filter=[("channel_id", "=", channel), ("chat_id", "=", route["chat_id"]), ("state", "in", list(ACTIVE))],
        fields=ORDER_FIELDS,
    )
    if order and (order.migration_hold or order.state != "story"):
        if code == "bundle" and not order.bundle_id:
            raise HTTPException(409, "MOROZ_MINI_APP_ACTIVE_ORDER")
        return order.sale_id.id

    bundle = None
    match = None
    if code == "bundle":
        packages = await models.moroz_bundle.sudo().search(
            filter=[("active", "=", True), ("catalog_key", "=", route["catalog_key"])],
            fields=["code"], limit=2,
        )
        if len(packages) == 1:
            bundle = packages[0]
    else:
        match = await anext(available_stories(models, route["catalog_key"], code=code), None)
    if not (bundle or match):
        raise HTTPException(404, "MOROZ_MINI_APP_STORY_UNAVAILABLE")

    if not order:
        lead = await models.lead.sudo().search_one(
            filter=[("active", "=", True), ("partner_id", "=", route["partner_id"]),
                    ("connector_id", "=", route["connector_id"])],
            fields=["id", "name", "partner_id", "user_id", "company_id", "notes"], sort="id", order="DESC",
        )
        if not lead:
            raise HTTPException(409, "MOROZ_MINI_APP_OPEN_BOT_CHAT")
        sale_id = await lead.sudo().create_sale(funnel_id=route["funnel_id"])
        order_id = await orders.create(payload=models.moroz_order(
            sale_id=sale_id, intake_key=f"mini:{uuid4().hex}", state="story", channel_id=channel,
            chat_id=route["chat_id"], external_chat_key=route["external_id"],
        ))
        order = models.moroz_order(id=order_id, sale_id=models.sale(id=sale_id))
    if bundle:
        await start_bundle(models, order, bundle.code, route["catalog_key"])
        selected = await orders.search_one(filter=[("id", "=", order.id)], fields=["bundle_id"])
        if not selected or not selected.bundle_id:
            raise HTTPException(409, "MOROZ_MINI_APP_STORY_UNAVAILABLE")
    elif not await select_story(models, order, *match):
        raise HTTPException(409, "MOROZ_MINI_APP_STORY_UNAVAILABLE")
    return order.sale_id.id


def attachment_content(body):
    if not body.file:
        return None, None
    try:
        data = b64decode(body.file, validate=True)
    except (ValueError, Base64Error):
        raise HTTPException(422, "MOROZ_MINI_APP_FILE_INVALID") from None
    media = (receipt_info if body.action == "proof" else picture_info)(data) if 0 < len(data) <= MAX_IMAGE else None
    if not media:
        raise HTTPException(422, "MOROZ_MINI_APP_FILE_INVALID")
    return data, media


async def write_order(env, row, body, data, media):
    action = body.action
    models = env.models
    orders = models.moroz_order.sudo()
    order = await orders.search_one(filter=[("id", "=", row["id"])], fields=[*ORDER_FIELDS, "qr_attachment_id"])
    if order.migration_hold:
        raise HTTPException(409, "MOROZ_MIGRATION_HOLD")
    if action == "choice":
        paid, _, _ = available_media(row)
        if not paid:
            raise HTTPException(409, "MOROZ_MINI_APP_PAYMENT_NOT_READY")
        await select_variant(models, order, body.kind, body.item)
        return
    if action == "proof":
        if order.receipt_id:
            existing = await models.attachment.sudo().search_one(
                filter=[("id", "=", order.receipt_id.id)], fields=["checksum"],
            )
            if existing and existing.checksum == sha1(data).hexdigest():
                return
            raise HTTPException(409, "MOROZ_MINI_APP_RECEIPT_EXISTS")
        if (order.state != "payment" or order.qr_state != "sent" or row["amount_paid"]
                or not row["amount_total"] or order.qr_amount != row["amount_total"]):
            raise HTTPException(409, "MOROZ_MINI_APP_PAYMENT_NOT_READY")
        ext, mime = media
        target = await models.attachment.sudo().create(payload=models.attachment(
            name=f"payment-receipt.{ext}", mimetype=mime, content=data,
            res_model="sales", res_id=row["sale_id"], public=False,
        ))
        await order.sudo().update(models.moroz_order(receipt_id=target, receipt_pending=False),
                                  fields=["receipt_id", "receipt_pending"])
        return

    scene = None
    if order.bundle_id and order.active_scene_id and order.state in ("materials", "production"):
        scene = await scene_for(env, order, order.active_scene_id.id, active=True)
    if not scene and (order.bundle_id or order.state != "materials"):
        raise HTTPException(409, "MOROZ_MINI_APP_MATERIALS_NOT_READY")
    materials = models.moroz_material.sudo()
    current = await materials.search(
        filter=[("order_id", "=", order.id), ("scene_id", "=", scene.id if scene else None)],
        fields=["attachment_id"], limit=5,
    )
    if action == "materials_done":
        if not current:
            raise HTTPException(409, "MOROZ_MINI_APP_MATERIAL_REQUIRED")
        if scene and not scene.materials_ready:
            await scene.sudo().update(models.moroz_scene(materials_ready=True), fields=["materials_ready"])
        if (not scene or scene.position == 1) and not order.materials_ready:
            await order.sudo().update(models.moroz_order(materials_ready=True), fields=["materials_ready"])
        return

    if current and await models.attachment.sudo().search_one(
        filter=[("id", "in", [item.attachment_id.id for item in current]), ("checksum", "=", sha1(data).hexdigest())],
        fields=["id"],
    ):
        return
    if (scene.materials_ready if scene else order.materials_ready) or len(current) >= 5:
        raise HTTPException(409, "MOROZ_MINI_APP_MATERIALS_CLOSED")
    ext, mime = media
    label = f"scene-{scene.position}-" if scene else ""
    target = await models.attachment.sudo().create(payload=models.attachment(
        name=f"{label}photo-{len(current)+1}.{ext}", mimetype=mime, content=data,
        res_model="sales", res_id=row["sale_id"], public=False,
    ))
    await materials.create(payload=models.moroz_material(
        order_id=order.id, scene_id=scene.id if scene else None, source_id=target, attachment_id=target,
    ))


@router_public.post("")
async def mini_app_orders(request: Request, body: Launch):
    channel, key = platform_config(body.platform)
    try:
        user, dialog = launch_user(body.init_data, key)
    except (ValueError, TypeError, RecursionError):
        raise HTTPException(401, "MOROZ_MINI_APP_INVALID_LAUNCH") from None
    kind = "telegram" if body.platform == "telegram" else "max_bot"
    env = request.app.state.env
    if body.action == "catalog":
        return JSONResponse(await customer_catalog(env.models, channel, kind), headers=NO_CACHE)
    if body.action in ("support", "support_list"):
        return JSONResponse(await customer_support(env, channel, kind, user, dialog, body), headers=NO_CACHE)
    data, media = attachment_content(body)
    order_key = body.id if body.action != "list" else None
    async with env.apps.db.get_transaction() as db:
        if body.action == "start":
            sale_id = await start_order(env, db, channel, kind, user, dialog, body.story)
            candidates = await owned_orders(db, channel, kind, user, None)
            rows = [row for row in candidates if row["sale_id"] == sale_id]
            if len(rows) != 1:
                raise HTTPException(409, "MOROZ_MINI_APP_CHAT_CHANGED")
        else:
            rows = await owned_orders(db, channel, kind, user, order_key)
        if body.action in WRITE_ACTIONS and len(rows) == 1:
            row = rows[0]
            await db.execute("SELECT pg_advisory_xact_lock(%s, %s)", (84152, row["chat_id"]))
            await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (row["sale_id"],))
            rows = await owned_orders(db, channel, kind, user, order_key)
            if len(rows) == 1 and rows[0]["id"] == row["id"] and rows[0]["chat_id"] == row["chat_id"]:
                await write_order(env, rows[0], body, data, media)
                rows = await owned_orders(db, channel, kind, user, order_key)
            else:
                rows = []
    if body.action == "list":
        return JSONResponse({"orders": [order_summary(row) for row in rows]}, headers=NO_CACHE)
    if len(rows) != 1:
        raise HTTPException(404, "MOROZ_MINI_APP_ORDER_NOT_FOUND")
    row = rows[0]
    paid, ready, qr = available_media(row)
    if body.action == "media":
        if body.kind in ("frame", "voice"):
            return await variant_media(env.models, row, paid, body.item, body.kind)
        return await order_media(env.models, row, body.kind, ready, qr)
    state = "photo" if row["state"] == "materials" else row["state"]
    summary = order_summary(row)
    accepts_materials = not row["migration_hold"] and (
        (row["scene_position"] is not None and not row["scene_ready"] and row["state"] in ("materials", "production"))
        or (not row["bundle_id"] and row["state"] == "materials" and not row["materials_ready"])
    )
    accepts_proof = (not row["migration_hold"] and row["state"] == "payment" and row["qr_state"] == "sent"
                     and not row["receipt_id"] and not row["amount_paid"] and row["qr_amount"] == row["amount_total"])
    variants = await published_variants(env.models, row, paid)
    return JSONResponse({"order": {
        **summary, "stage": state, "story_id": row["story_code"], "price": float(row["amount_total"] or 0),
        "bundle_id": summary["id"] if row["bundle_id"] else None,
        "paid": paid, "proof": bool(row["receipt_id"]), "qr": qr, "ready": ready, "hold": row["migration_hold"],
        "materials_ready": row["materials_ready"], "accepts_materials": accepts_materials,
        "accepts_proof": accepts_proof, "material_count": row["material_count"],
        "scene_position": row["scene_position"],
        "variants": [{"id": item.id, "kind": item.kind, "selected": bool(item.selected)} for item in variants],
    }}, headers=NO_CACHE)
