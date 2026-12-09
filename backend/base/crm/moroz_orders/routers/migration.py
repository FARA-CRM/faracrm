"""Stage Core snapshots against pre-matched FARA sales, with no external sends."""

import json
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, PositiveInt, StringConstraints

from backend.base.crm.auth_token.app import AuthTokenApp
from backend.base.crm.users.models.users import SYSTEM_USER_ID
from .orders import with_sale

router_private = APIRouter(
    prefix="/moroz-orders/migration", tags=["Moroz migration"],
    dependencies=[Depends(AuthTokenApp.verify_access)],
)
Money = Annotated[Decimal, Field(ge=0, max_digits=16, decimal_places=2)]
ExternalKey = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
EvidenceId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}$")]
CoreId = Annotated[str, StringConstraints(pattern=r"^[A-F0-9]{10}$")]
OrderState = Literal["story", "materials", "payment", "paid", "production", "ready", "delivered"]
Delivery = Literal["idle", "sent", "uncertain"]
Blocker = Literal["provider_inflight", "legacy_creative_pending", "delivery_unconfirmed", "payment_unreconciled"]
PHOTO_TYPES = ("image/png", "image/jpeg")
RECEIPT_TYPES = (*PHOTO_TYPES, "application/pdf")


class Part(BaseModel, extra="forbid"):
    story_id: PositiveInt
    material_ids: list[PositiveInt] = Field(default_factory=list, max_length=5)
    materials_ready: bool = False
    result_id: PositiveInt | None = None


class MigrationOrder(BaseModel, extra="forbid"):
    source_id: CoreId
    sale_id: PositiveInt
    channel_id: PositiveInt
    external_chat_key: ExternalKey
    state: OrderState
    total: Money
    paid: Money = Decimal(0)
    payment_evidence: EvidenceId | None = None
    qr_sent: bool = False
    receipt_expected: bool = False
    receipt_id: PositiveInt | None = None
    final_id: PositiveInt | None = None
    circle_id: PositiveInt | None = None
    delivery: Delivery = "idle"
    circle_delivery: Delivery = "idle"
    bundle_id: PositiveInt | None = None
    parts: list[Part] = Field(default_factory=list, max_length=2)
    blockers: list[Blocker] = Field(default_factory=list, max_length=4)
    supersede_empty_draft: bool = False


class SalePart(BaseModel, extra="forbid"):
    story_id: PositiveInt
    price: Money


class PrepareSale(BaseModel, extra="forbid"):
    source_id: CoreId
    lead_id: PositiveInt
    channel_id: PositiveInt
    external_chat_key: ExternalKey
    total: Money
    parts: list[SalePart] = Field(default_factory=list, max_length=2)


TelegramUserKey = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{0,15}$")]
MaxUserKey = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{0,18}$")]


class SupportEntry(BaseModel, extra="forbid"):
    source_key: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    direction: Literal["incoming", "outgoing"]
    timestamp: Annotated[int, Field(ge=946684800, le=4102444800)]
    text: Annotated[str, StringConstraints(min_length=1, max_length=16000)]


class SupportHistory(BaseModel, extra="forbid"):
    lead_id: PositiveInt
    channel_id: PositiveInt
    external_chat_key: ExternalKey
    entries: list[SupportEntry] = Field(min_length=1, max_length=100)


class RestoreTelegramRoute(BaseModel, extra="forbid"):
    channel_id: PositiveInt
    external_chat_key: TelegramUserKey


class RestoreMaxRoute(BaseModel, extra="forbid"):
    channel_id: PositiveInt
    external_chat_key: Annotated[str, StringConstraints(pattern=r"^-?[1-9][0-9]{0,18}$")]
    external_user_key: MaxUserKey


ReleaseReference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class ReconcileArchivedPayment(BaseModel, extra="forbid"):
    source_id: CoreId
    amount: Annotated[Decimal, Field(gt=0, max_digits=16, decimal_places=2)]
    reference: EvidenceId


class RefreshPayment(BaseModel, extra="forbid"):
    source_id: CoreId
    amount: Annotated[Decimal, Field(gt=0, max_digits=16, decimal_places=2)]
    receipt_id: PositiveInt


class RequestRelease(BaseModel, extra="forbid"):
    cutover_reference: ReleaseReference
    stopped_provider_reference: ReleaseReference | None = None


def reject(code):
    raise HTTPException(409, code)


async def verify_route(request, body):
    env = request.app.state.env
    models = env.models
    sale = await with_sale(env, body.sale_id)
    if not sale.lead_id:
        reject("MOROZ_MIGRATION_SALE_HAS_NO_LEAD")
    lead, channel, chat_id = await resolve_route(models, sale.lead_id.id, body.channel_id, body.external_chat_key)
    if lead.partner_id.id != sale.partner_id.id:
        reject("MOROZ_MIGRATION_CUSTOMER_MISMATCH")
    return sale, chat_id


async def resolve_route(models, lead_id, channel_id, external_chat_key):
    channel = await models.moroz_channel.sudo().search_one(
        filter=[("id", "=", channel_id)], fields=["id", "connector_id", "funnel_id"],
    )
    if not channel:
        reject("MOROZ_MIGRATION_CHANNEL_UNKNOWN")
    connector = await models.chat_connector.sudo().search_one(
        filter=[("id", "=", channel.connector_id.id)], fields=["id", "type"],
    )
    if not connector or connector.type not in ("telegram", "max_bot"):
        reject("MOROZ_MIGRATION_CONNECTOR_UNKNOWN")
    lead = await models.lead.sudo().search_one(
        filter=[("id", "=", lead_id), ("active", "=", True), ("connector_id", "=", connector.id)],
        fields=["id", "partner_id", "user_id", "company_id", "name", "notes"],
    )
    link = await models.chat_external_chat.sudo().search(
        filter=[("connector_id", "=", connector.id), ("external_id", "=", external_chat_key)],
        fields=["chat_id"], limit=2,
    )
    if not lead or not lead.partner_id or len(link) != 1:
        reject("MOROZ_MIGRATION_CHAT_NOT_MATCHED")
    chat_id = link[0].chat_id.id
    outgoing = await models.chat_external_chat.sudo().search(
        filter=[("connector_id", "=", connector.id), ("chat_id", "=", chat_id)], fields=["id"], limit=2,
    )
    members = await models.chat_member.sudo().search(
        filter=[("chat_id", "=", chat_id), ("partner_id", "!=", None), ("is_active", "=", True)],
        fields=["partner_id"], limit=2,
    )
    if len(outgoing) != 1 or len(members) != 1 or members[0].partner_id.id != lead.partner_id.id:
        reject("MOROZ_MIGRATION_CUSTOMER_MISMATCH")
    return lead, channel, chat_id


async def private_attachment(models, sale_id, file_id, types):
    if file_id is None:
        return
    found = await models.attachment.search_one(filter=[
        ("id", "=", file_id), ("res_model", "=", "sales"), ("res_id", "=", sale_id),
        ("public", "=", False), ("folder", "=", False), ("mimetype", "in", list(types)),
    ], fields=["id", "size"])
    if not found or not found.size:
        reject("MOROZ_MIGRATION_FILE_NOT_MATCHED")


async def verify_snapshot(models, body, sale):
    if sale.amount_total != body.total or sale.amount_paid not in (0, body.paid):
        reject("MOROZ_MIGRATION_AMOUNT_MISMATCH")
    paid_states = {"paid", "production", "ready", "delivered"}
    if "payment_unreconciled" in body.blockers:
        if body.state != "delivered" or body.total <= 0 or body.paid or body.payment_evidence:
            reject("MOROZ_MIGRATION_PAYMENT_MISMATCH")
    elif body.state in paid_states:
        if body.total <= 0 or body.paid != body.total:
            reject("MOROZ_MIGRATION_PAYMENT_MISMATCH")
    elif body.paid or body.payment_evidence:
        reject("MOROZ_MIGRATION_PAYMENT_MISMATCH")
    if body.state == "story" and (body.total or body.parts or body.bundle_id):
        reject("MOROZ_MIGRATION_UNSELECTED_STORY")
    if body.delivery == "sent" and body.state != "delivered":
        reject("MOROZ_MIGRATION_DELIVERY_MISMATCH")
    if body.state == "delivered" and body.delivery != "sent":
        reject("MOROZ_MIGRATION_DELIVERY_MISMATCH")
    if body.circle_delivery == "sent" and body.delivery != "sent":
        reject("MOROZ_MIGRATION_DELIVERY_MISMATCH")
    if len(body.parts) != (2 if body.bundle_id else 0 if body.state == "story" else 1):
        reject("MOROZ_MIGRATION_SCENE_MISMATCH")
    if body.bundle_id:
        package = await models.moroz_bundle.sudo().search_one(
            filter=[("id", "=", body.bundle_id)], fields=["first_story_id", "second_story_id"],
        )
        if not package or [part.story_id for part in body.parts] != [package.first_story_id.id, package.second_story_id.id]:
            reject("MOROZ_MIGRATION_SCENE_MISMATCH")

    product_ids = []
    assets = [(body.receipt_id, RECEIPT_TYPES), (body.final_id, ("video/mp4",)), (body.circle_id, ("video/mp4",))]
    blockers = set(body.blockers)
    if body.state in ("ready", "delivered") and not body.final_id:
        blockers.add("final_missing")
    if body.circle_delivery == "sent" and not body.circle_id:
        blockers.add("circle_missing")
    if body.receipt_expected and not body.receipt_id:
        blockers.add("receipt_missing")
    if "uncertain" in (body.delivery, body.circle_delivery):
        blockers.add("delivery_unconfirmed")
    for position, part in enumerate(body.parts, 1):
        story = await models.moroz_story.sudo().search_one(
            filter=[("id", "=", part.story_id)], fields=["product_id"],
        )
        if not story:
            reject("MOROZ_MIGRATION_STORY_UNKNOWN")
        product_ids.append(story.product_id.id)
        assets.extend((material, PHOTO_TYPES) for material in part.material_ids)
        if part.materials_ready and not part.material_ids:
            blockers.add(f"scene_{position}_materials_missing")
        if body.bundle_id:
            assets.append((part.result_id, ("video/mp4",)))
            if body.state in ("ready", "delivered") and not part.result_id:
                blockers.add(f"scene_{position}_result_missing")
        elif part.result_id:
            reject("MOROZ_MIGRATION_USE_FINAL_FILE")
    lines = await models.sale_line.search(
        filter=[("sale_id", "=", sale.id)], fields=["product_id", "product_uom_qty"], limit=3,
    )
    if any(line.product_uom_qty != 1 for line in lines) or sorted(product_ids) != sorted(
        line.product_id.id for line in lines
    ):
        reject("MOROZ_MIGRATION_LINES_MISMATCH")
    ids = [file for file, _ in assets if file]
    if len(set(ids)) != len(ids):
        reject("MOROZ_MIGRATION_DUPLICATE_ATTACHMENT")
    for file, types in assets:
        await private_attachment(models, sale.id, file, types)
    return sorted(blockers)


def response(body, blockers, *, order=None):
    return {"source_id": body.source_id, "sale_id": body.sale_id, "state": order.state if order else body.state,
            "order_id": order.id if order else None, "hold": bool(order.migration_hold) if order else True,
            "blockers": blockers}


async def migrate(request, body, apply):
    request.state.session.check_system_admin()
    env = request.app.state.env
    models = env.models
    key = f"legacy:core:{body.source_id}"
    fingerprint_exclude = {"supersede_empty_draft"}
    if body.payment_evidence is None:
        fingerprint_exclude.add("payment_evidence")
    snapshot = body.model_dump_json(exclude=fingerprint_exclude)
    digest = sha256(snapshot.encode()).hexdigest()
    reference = (f"legacy-evidence:{body.payment_evidence}" if body.payment_evidence
                 else f"legacy-core:{body.source_id}" if body.paid else None)
    _, scoped_chat = await verify_route(request, body)
    async with env.apps.db.get_transaction() as db:
        await db.execute("SELECT pg_advisory_xact_lock(%s, %s)", (84152, scoped_chat))
        if apply:
            await db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (key,))
            if body.payment_evidence:
                await db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (reference,))
            await db.execute("SELECT pg_advisory_xact_lock(%s, %s)", (84152, scoped_chat))
            await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (body.sale_id,))
        sale, chat_id = await verify_route(request, body)
        if scoped_chat != chat_id:
            reject("MOROZ_MIGRATION_CHAT_CHANGED")
        orders = models.moroz_order
        existing = await orders.sudo().search_one(
            filter=[("sale_id", "=", sale.id)], fields=["id", "intake_key", "state", "migration_fingerprint",
                                                     "migration_blockers", "migration_hold"],
        )
        if existing:
            if existing.intake_key != key or existing.migration_fingerprint != digest:
                reject("MOROZ_MIGRATION_EXISTING_ORDER_CONFLICT")
            return response(body, json.loads(existing.migration_blockers or "[]"), order=existing)
        duplicate = await orders.sudo().search_one(filter=[("intake_key", "=", key)], fields=["id"])
        if duplicate:
            reject("MOROZ_MIGRATION_EXISTING_ORDER_CONFLICT")
        if body.payment_evidence and await orders.sudo().search_one(
            filter=[("payment_reference", "=", reference)], fields=["id"],
        ):
            reject("MOROZ_MIGRATION_PAYMENT_ALREADY_USED")
        draft_id = None
        if body.state != "delivered":
            other = await orders.sudo().search_one(filter=[
                ("channel_id", "=", body.channel_id), ("chat_id", "=", chat_id),
                ("state", "not in", ["delivered", "superseded"]),
            ], fields=["id"])
            if other:
                if not body.supersede_empty_draft:
                    reject("MOROZ_MIGRATION_CHAT_HAS_OPEN_ORDER")
                drafts = await db.execute("""
                    SELECT o.id FROM moroz_order o JOIN sales s ON s.id = o.sale_id
                    WHERE o.id = %s AND o.state = 'story' AND NOT o.migration_hold
                      AND o.intake_key LIKE 'chat:%%' AND o.story_id IS NULL AND o.bundle_id IS NULL
                      AND o.receipt_id IS NULL AND o.result_id IS NULL AND o.circle_id IS NULL
                      AND o.qr_state = 'idle' AND NOT o.materials_ready
                      AND s.amount_total = 0 AND s.amount_paid = 0
                      AND NOT EXISTS (SELECT 1 FROM sale_line WHERE sale_id = s.id)
                      AND NOT EXISTS (SELECT 1 FROM attachments WHERE res_model = 'sales' AND res_id = s.id)
                      AND NOT EXISTS (SELECT 1 FROM moroz_material WHERE order_id = o.id)
                      AND NOT EXISTS (SELECT 1 FROM moroz_variant WHERE order_id = o.id)
                    FOR UPDATE OF o, s
                """, (other.id,))
                if len(drafts) != 1:
                    reject("MOROZ_MIGRATION_CHAT_HAS_OPEN_ORDER")
                draft_id = other.id
        blockers = await verify_snapshot(models, body, sale)
        if not apply:
            return response(body, blockers)
        missing = [blocker for blocker in blockers if blocker.endswith("_missing")]
        if missing:
            raise HTTPException(409, detail={"code": "MOROZ_MIGRATION_ASSETS_REQUIRED", "missing": missing})
        if draft_id is not None:
            await orders(id=draft_id).sudo().update(orders(state="superseded"), fields=["state"])
        if sale.amount_paid != body.paid:
            await sale.update(models.sale(amount_paid=body.paid), fields=["amount_paid"])
        order_id = await orders.sudo().create(payload=orders(
            sale_id=sale.id, intake_key=key, state=body.state, channel_id=body.channel_id, chat_id=chat_id,
            external_chat_key=body.external_chat_key, bundle_id=body.bundle_id,
            story_id=body.parts[0].story_id if body.parts and not body.bundle_id else None,
            materials_ready=bool(body.parts and body.parts[0].materials_ready),
            qr_state="sent" if body.qr_sent else "idle", qr_amount=body.total if body.qr_sent else None,
            receipt_id=body.receipt_id, payment_reference=reference,
            result_id=body.final_id, delivery_state=body.delivery, circle_id=body.circle_id,
            circle_state=body.circle_delivery, migration_hold=True, migration_fingerprint=digest,
            migration_blockers=json.dumps(blockers), create_user_id=request.state.session.user_id.id,
        ))
        pending_scene = None
        for position, part in enumerate(body.parts, 1):
            scene_id = None
            if body.bundle_id:
                scene_id = await models.moroz_scene.sudo().create(payload=models.moroz_scene(
                    order_id=order_id, story_id=part.story_id, position=position,
                    materials_ready=part.materials_ready, result_id=part.result_id,
                ))
                if pending_scene is None and not part.result_id:
                    pending_scene = scene_id
            for file_id in part.material_ids:
                await models.moroz_material.sudo().create(payload=models.moroz_material(
                    order_id=order_id, scene_id=scene_id, source_id=file_id, attachment_id=file_id,
                ))
        if pending_scene:
            await orders(id=order_id).sudo().update(orders(active_scene_id=pending_scene), fields=["active_scene_id"])
        record = await orders.sudo().search_one(
            filter=[("id", "=", order_id)], fields=["id", "state", "migration_hold"],
        )
        return response(body, blockers, order=record)


@router_private.post("/restore-telegram-route")
async def restore_telegram_route(request: Request, body: RestoreTelegramRoute):
    request.state.session.check_system_admin()
    return await restore_route(request.app.state.env, body.channel_id, "telegram",
                               body.external_chat_key, body.external_chat_key)


@router_private.post("/restore-max-route")
async def restore_max_route(request: Request, body: RestoreMaxRoute):
    request.state.session.check_system_admin()
    return await restore_route(request.app.state.env, body.channel_id, "max_bot",
                               body.external_chat_key, body.external_user_key)


async def restore_route(env, channel_id, kind, key, user_key, *, active_only=False):
    models = env.models
    channel = await models.moroz_channel.sudo().search_one(
        filter=[("id", "=", channel_id)], fields=["connector_id", "active"],
    )
    if not channel or (active_only and not channel.active):
        reject("MOROZ_MIGRATION_CHANNEL_UNKNOWN")
    connector = await models.chat_connector.sudo().search_one(
        filter=[("id", "=", channel.connector_id.id), ("type", "=", kind)],
        fields=["id", "type", "name", "active", "external_account_id", "contact_type_id", "lead_generation",
                "lead_distribution", "lead_type", "lead_stage_id", "lead_set_date_deadline", "team_id"],
    )
    if (not connector or (active_only and not connector.active) or not connector.lead_generation
            or not connector.contact_type_id or user_key == str(connector.external_account_id)):
        reject("MOROZ_MIGRATION_CONNECTOR_UNKNOWN")

    async with env.apps.db.get_transaction() as db:
        await db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                         (f"moroz:route:{connector.id}:{key}",))
        _, contact, _ = await models.chat_external_account.sudo().find_or_create_for_webhook(
            connector=connector, external_id=user_key, contact_value=user_key,
        )
        if not contact or not contact.partner_id or contact.user_id:
            reject("MOROZ_MIGRATION_CUSTOMER_MISMATCH")
        partner = contact.partner_id
        existing = await models.chat_external_chat.sudo().find_by_id_or_address(key=key, connector_id=connector.id)
        if not existing:
            chat = await models.chat.sudo().get_or_create_partner_chat(partner.id, connector=connector)
            outgoing = await models.chat_external_chat.sudo().search_one(
                filter=[("connector_id", "=", connector.id), ("chat_id", "=", chat.id)], fields=["id"],
            )
            if outgoing:
                reject("MOROZ_MIGRATION_CUSTOMER_MISMATCH")
            await models.chat_external_chat.sudo().create_link(
                external_id=key, connector_id=connector.id, chat_id=chat.id,
            )
        lead = await models.lead.sudo().create_or_get_for_chat(connector=connector, partner=partner)
        if not lead:
            reject("MOROZ_MIGRATION_CHAT_NOT_MATCHED")
        _, _, chat_id = await resolve_route(models, lead.id, channel_id, key)
        return {"lead_id": lead.id, "chat_id": chat_id}


@router_private.post("/support-history")
async def archive_support_history(request: Request, body: SupportHistory):
    request.state.session.check_system_admin()
    env = request.app.state.env
    models = env.models
    async with env.apps.db.get_transaction() as db:
        lead, channel, chat_id = await resolve_route(models, body.lead_id, body.channel_id, body.external_chat_key)
        await db.execute("SELECT pg_advisory_xact_lock(%s, %s)", (84152, chat_id))
        lead, channel, confirmed = await resolve_route(models, body.lead_id, body.channel_id, body.external_chat_key)
        if confirmed != chat_id:
            reject("MOROZ_MIGRATION_CHAT_CHANGED")
        connector = await models.chat_connector.sudo().search_one(
            filter=[("id", "=", channel.connector_id.id)], fields=["id", "type"],
        )

        imported = 0
        latest = None
        support = models.moroz_support_message.sudo()
        messages = models.chat_message.sudo()
        for item in sorted(body.entries, key=lambda row: row.timestamp):
            key = sha256(f"legacy-support:{item.source_key}".encode()).hexdigest()
            timestamp = datetime.fromtimestamp(item.timestamp, timezone.utc)
            outgoing = item.direction == "outgoing"
            existing = await support.search_one(
                filter=[("request_key", "=", key)], fields=["partner_id", "message_id", "archived_outgoing"],
            )
            if existing:
                message = await messages.search_one(
                    filter=[("id", "=", existing.message_id.id), ("chat_id", "=", chat_id),
                            ("connector_id", "=", connector.id)], fields=["body", "create_datetime"],
                )
                if (not message or existing.partner_id.id != lead.partner_id.id or existing.archived_outgoing != outgoing
                        or message.body != item.text or message.create_datetime != timestamp):
                    reject("MOROZ_MIGRATION_SUPPORT_CONFLICT")
                continue
            message_id = await messages.create(payload=models.chat_message(
                chat_id=chat_id, connector_id=connector.id, connector_type=connector.type, lead_id=lead.id,
                message_type="comment", body=item.text, author_user_id=SYSTEM_USER_ID if outgoing else None,
                author_partner_id=None if outgoing else lead.partner_id.id,
                create_datetime=timestamp, update_datetime=timestamp,
            ))
            await support.create(payload=models.moroz_support_message(
                request_key=key, partner_id=lead.partner_id.id, message_id=message_id, archived_outgoing=outgoing,
            ))
            latest = timestamp
            imported += 1
        if latest:
            await db.execute("UPDATE chat SET last_message_date=greatest(last_message_date,%s) WHERE id=%s",
                             (latest, chat_id))
        return {"chat_id": chat_id, "imported": imported}


@router_private.post("/prepare-sale")
async def prepare_sale(request: Request, body: PrepareSale):
    request.state.session.check_system_admin()
    env = request.app.state.env
    models = env.models
    origin = f"moroz:fara-native:order:{body.source_id}"
    if sum(part.price for part in body.parts) != body.total:
        reject("MOROZ_MIGRATION_AMOUNT_MISMATCH")
    async with env.apps.db.get_transaction() as db:
        await db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                         (f"legacy:core:{body.source_id}",))
        lead, channel, _ = await resolve_route(models, body.lead_id, body.channel_id, body.external_chat_key)
        products = []
        for part in body.parts:
            story = await models.moroz_story.sudo().search_one(
                filter=[("id", "=", part.story_id)], fields=["product_id"],
            )
            product = await models.product.search_one(
                filter=[("id", "=", story.product_id.id)], fields=["uom_id"],
            ) if story else None
            if not product or not product.uom_id:
                reject("MOROZ_MIGRATION_STORY_UNKNOWN")
            products.append((product, part.price))

        matches = await models.sale.search(
            filter=[("origin", "=like", f"moroz:%:order:{body.source_id}")],
            fields=["id", "lead_id", "partner_id", "amount_total"], limit=2,
        )
        if matches:
            sale = matches[0]
            if (len(matches) != 1 or not sale.lead_id or not sale.partner_id
                    or sale.lead_id.id != lead.id or sale.partner_id.id != lead.partner_id.id):
                reject("MOROZ_MIGRATION_EXISTING_SALE_CONFLICT")
        else:
            sale_id = await lead.create_sale(funnel_id=channel.funnel_id.id if channel.funnel_id else None)
            await models.sale(id=sale_id).update(models.sale(origin=origin), fields=["origin"])
            for product, price in products:
                await models.sale_line.create(payload=models.sale_line(
                    sale_id=sale_id, product_id=product.id, product_uom_id=product.uom_id.id,
                    product_uom_qty=1, price_unit=price,
                ))
            sale = await with_sale(env, sale_id)
        lines = await models.sale_line.search(
            filter=[("sale_id", "=", sale.id)], fields=["product_id", "product_uom_qty", "price_unit"], limit=3,
        )
        if sale.amount_total != body.total or any(line.product_uom_qty != 1 for line in lines) or sorted(
            (line.product_id.id, line.price_unit) for line in lines
        ) != sorted((product.id, price) for product, price in products):
            reject("MOROZ_MIGRATION_LINES_MISMATCH")
        return {"sale_id": sale.id}


@router_private.post("/preview")
async def preview(request: Request, body: MigrationOrder):
    return await migrate(request, body, False)


@router_private.post("/stage")
async def stage(request: Request, body: MigrationOrder):
    return await migrate(request, body, True)


@router_private.post("/by-sale/{sale_id}/reconcile-archived-payment")
async def reconcile_archived_payment(request: Request, sale_id: PositiveInt, body: ReconcileArchivedPayment):
    request.state.session.check_system_admin()
    env = request.app.state.env
    models = env.models
    reference = f"legacy-evidence:{body.reference}"
    async with env.apps.db.get_transaction() as db:
        await db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (reference,))
        await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (sale_id,))
        sale = await with_sale(env, sale_id)
        orders = models.moroz_order
        order = await orders.sudo().search_one(
            filter=[("sale_id", "=", sale.id), ("intake_key", "=", f"legacy:core:{body.source_id}")],
            fields=["id", "state", "migration_fingerprint", "migration_hold", "migration_blockers", "payment_reference"],
        )
        if not order or not order.migration_fingerprint:
            raise HTTPException(404, "MOROZ_MIGRATION_ORDER_NOT_FOUND")
        if order.state != "delivered" or sale.amount_total != body.amount:
            reject("MOROZ_MIGRATION_PAYMENT_MISMATCH")
        blockers = json.loads(order.migration_blockers or "[]")
        if "payment_unreconciled" not in blockers:
            if order.payment_reference == reference and sale.amount_paid == body.amount:
                return {"sale_id": sale.id, "reconciled": True}
            reject("MOROZ_MIGRATION_PAYMENT_CONFLICT")
        if not order.migration_hold or order.payment_reference or sale.amount_paid:
            reject("MOROZ_MIGRATION_PAYMENT_CONFLICT")
        if await orders.sudo().search_one(filter=[("payment_reference", "=", reference)], fields=["id"]):
            reject("MOROZ_MIGRATION_PAYMENT_ALREADY_USED")
        await sale.update(models.sale(amount_paid=body.amount), fields=["amount_paid"])
        blockers.remove("payment_unreconciled")
        await order.sudo().update(orders(
            payment_reference=reference, migration_blockers=json.dumps(blockers),
            update_user_id=request.state.session.user_id.id,
        ), fields=["payment_reference", "migration_blockers", "update_user_id"])
        return {"sale_id": sale.id, "reconciled": True}


@router_private.post("/by-sale/{sale_id}/refresh-payment")
async def refresh_payment(request: Request, sale_id: PositiveInt, body: RefreshPayment):
    request.state.session.check_system_admin()
    env = request.app.state.env
    models = env.models
    async with env.apps.db.get_transaction() as db:
        await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (sale_id,))
        sale = await with_sale(env, sale_id)
        orders = models.moroz_order
        order = await orders.sudo().search_one(
            filter=[("sale_id", "=", sale.id), ("intake_key", "=", f"legacy:core:{body.source_id}")],
            fields=["id", "state", "migration_fingerprint", "qr_state", "qr_amount", "qr_attachment_id", "receipt_id"],
        )
        if not order or not order.migration_fingerprint:
            raise HTTPException(404, "MOROZ_MIGRATION_ORDER_NOT_FOUND")
        if order.state != "payment" or sale.amount_paid or sale.amount_total != body.amount:
            reject("MOROZ_MIGRATION_PAYMENT_MISMATCH")
        if (order.qr_state not in ("idle", "sent") or order.qr_attachment_id
                or (order.qr_state == "sent" and order.qr_amount != body.amount)
                or (order.receipt_id and order.receipt_id.id != body.receipt_id)):
            reject("MOROZ_MIGRATION_PAYMENT_CONFLICT")
        await private_attachment(models, sale.id, body.receipt_id, RECEIPT_TYPES)
        if not order.receipt_id or order.qr_state != "sent":
            await order.sudo().update(orders(
                qr_state="sent", qr_amount=body.amount, receipt_id=body.receipt_id, receipt_pending=False,
                update_user_id=request.state.session.user_id.id,
            ), fields=["qr_state", "qr_amount", "receipt_id", "receipt_pending", "update_user_id"])
        return {"sale_id": sale.id, "receipt_id": body.receipt_id, "qr_state": "sent", "state": "payment"}


@router_private.post("/by-sale/{sale_id}/release")
async def release(request: Request, sale_id: PositiveInt, body: RequestRelease):
    request.state.session.check_system_admin()
    env = request.app.state.env
    async with env.apps.db.get_transaction() as db:
        await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (sale_id,))
        sale = await with_sale(env, sale_id)
        orders = env.models.moroz_order
        order = await orders.sudo().search_one(filter=[("sale_id", "=", sale.id)], fields=[
            "id", "state", "migration_hold", "migration_fingerprint", "migration_blockers",
            "migration_release_ref", "migration_stopped_provider_ref",
        ])
        if not order or not order.migration_fingerprint:
            raise HTTPException(404, "MOROZ_MIGRATION_ORDER_NOT_FOUND")
        if not order.migration_hold:
            if (order.migration_release_ref != body.cutover_reference
                    or order.migration_stopped_provider_ref != body.stopped_provider_reference):
                reject("MOROZ_MIGRATION_RELEASE_CONFLICT")
            return {"order_id": order.id, "sale_id": sale.id, "hold": False}

        blockers = json.loads(order.migration_blockers or "[]")
        stopped = body.stopped_provider_reference
        if blockers and not (blockers == ["provider_inflight"] and stopped and order.state == "production"):
            reject("MOROZ_MIGRATION_RECONCILIATION_REQUIRED")
        if stopped and not blockers:
            reject("MOROZ_MIGRATION_PROVIDER_RECONCILIATION_NOT_REQUIRED")
        await order.sudo().update(orders(
            migration_hold=False, migration_release_ref=body.cutover_reference,
            migration_stopped_provider_ref=stopped, migration_blockers="[]",
            update_user_id=request.state.session.user_id.id,
        ), fields=["migration_hold", "migration_release_ref", "migration_stopped_provider_ref",
                   "migration_blockers", "update_user_id"])
        return {"order_id": order.id, "sale_id": sale.id, "hold": False}
