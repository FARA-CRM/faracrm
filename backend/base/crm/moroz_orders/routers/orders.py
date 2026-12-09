"""Order commands run on FARA records and never dispatch a payment or a message."""

import json
from decimal import Decimal
from typing import Annotated, Literal

from asyncpg import UniqueViolationError
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, PositiveInt, StringConstraints

from backend.base.crm.auth_token.app import AuthTokenApp
from ..app import CASHIER, OPERATOR
from ..payment import send_qr
from ..delivery import send_result


router_private = APIRouter(
    prefix="/moroz-orders",
    tags=["Moroz orders"],
    dependencies=[Depends(AuthTokenApp.verify_access)],
)
FIELDS = ["id", "sale_id", "state", "payment_reference", "result_id", "delivery_reference", "channel_id", "materials_ready",
          "qr_state", "qr_amount", "receipt_id", "delivery_state", "circle_id", "circle_state", "bundle_id", "migration_hold", "migration_blockers"]
Reference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


IntakeKey = Annotated[str, StringConstraints(
    min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9:_.-]*$",
)]


class LeadIntake(BaseModel):
    intake_key: IntakeKey
    lead_id: PositiveInt


class Intake(BaseModel):
    intake_key: IntakeKey
    sale_id: PositiveInt


class PaymentQr(BaseModel):
    attachment_id: PositiveInt


class MarkPayment(BaseModel):
    type: Literal["confirm_payment"]
    amount: Annotated[Decimal, Field(gt=0, max_digits=16, decimal_places=2)]
    reference: Reference


class AcceptResult(BaseModel):
    type: Literal["accept_result"]
    attachment_id: PositiveInt


class ConfirmDelivery(BaseModel):
    type: Literal["confirm_delivery"]
    reference: Reference


class Advance(BaseModel):
    type: Literal["request_payment", "start_production"]


Command = Annotated[MarkPayment | AcceptResult | ConfirmDelivery | Advance, Field(discriminator="type")]


def require(request, *allowed):
    user = request.state.session.user_id
    if not user.is_admin and not any(role.code in allowed for role in user.role_ids or []):
        raise HTTPException(403, "MOROZ_ORDER_ROLE_REQUIRED")


def receipt(order):
    return {"id": order.id, "sale_id": order.sale_id.id, "state": order.state,
            "result_id": order.result_id.id if order.result_id else None,
            "materials_ready": order.materials_ready, "from_messenger": bool(order.channel_id),
            "qr_state": order.qr_state or "idle", "delivery_state": order.delivery_state or "idle",
            "receipt_id": order.receipt_id.id if order.receipt_id else None,
            "circle_id": order.circle_id.id if order.circle_id else None,
            "circle_state": order.circle_state or "idle", "is_bundle": bool(order.bundle_id),
            "migration_hold": bool(order.migration_hold),
            "migration_blockers": json.loads(order.migration_blockers or "[]") if order.migration_hold else []}


async def with_sale(env, sale_id):
    sale = await env.models.sale.search_one(
        filter=[("id", "=", sale_id)], fields=["id", "partner_id", "lead_id", "amount_total", "amount_paid"],
    )
    if not sale or not sale.partner_id:
        raise HTTPException(404, "MOROZ_SALE_NOT_FOUND")
    return sale


@router_private.post("")
async def intake(request: Request, body: Intake):
    require(request, OPERATOR)
    env = request.app.state.env
    await with_sale(env, body.sale_id)
    orders = env.models.moroz_order
    try:
        async with env.apps.db.get_transaction() as db:
            await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (body.sale_id,))
            await with_sale(env, body.sale_id)
            found = await orders.sudo().search_one(
                filter=[("intake_key", "=", body.intake_key)], fields=FIELDS,
            )
            if found:
                if found.sale_id.id != body.sale_id:
                    raise HTTPException(409, "MOROZ_INTAKE_CONFLICT")
                return receipt(found)
            order_id = await orders.sudo().create(payload=orders(
                sale_id=body.sale_id, intake_key=body.intake_key,
                create_user_id=request.state.session.user_id.id,
            ))
    except UniqueViolationError:
        raise HTTPException(409, "MOROZ_INTAKE_CONFLICT") from None
    return {"id": order_id, "sale_id": body.sale_id, "state": "materials", "result_id": None}


@router_private.post("/from-lead")
async def intake_from_lead(request: Request, body: LeadIntake):
    require(request, OPERATOR)
    env = request.app.state.env
    lead = await env.models.lead.search_one(
        filter=[("id", "=", body.lead_id), ("active", "=", True)],
        fields=["id", "partner_id", "user_id", "company_id"],
    )
    if not lead or not lead.partner_id:
        raise HTTPException(404, "MOROZ_LEAD_NOT_FOUND")
    orders = env.models.moroz_order
    try:
        async with env.apps.db.get_transaction() as db:
            await db.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                ("moroz_order:" + body.intake_key,),
            )
            found = await orders.sudo().search_one(
                filter=[("intake_key", "=", body.intake_key)], fields=FIELDS,
            )
            if found:
                sale = await with_sale(env, found.sale_id.id)
                if not sale.lead_id or sale.lead_id.id != lead.id:
                    raise HTTPException(409, "MOROZ_INTAKE_CONFLICT")
                return receipt(found)
            sale = env.models.sale
            sale_id = await sale.create(payload=sale(
                partner_id=lead.partner_id.id,
                user_id=lead.user_id.id if lead.user_id else request.state.session.user_id.id,
                company_id=lead.company_id.id if lead.company_id else None,
                lead_id=lead.id,
            ))
            await with_sale(env, sale_id)
            order_id = await orders.sudo().create(payload=orders(
                sale_id=sale_id, intake_key=body.intake_key,
                create_user_id=request.state.session.user_id.id,
            ))
    except UniqueViolationError:
        raise HTTPException(409, "MOROZ_INTAKE_CONFLICT") from None
    return {"id": order_id, "sale_id": sale_id, "state": "materials", "result_id": None}


@router_private.get("/by-sale/{sale_id}")
async def by_sale(request: Request, sale_id: PositiveInt):
    require(request, OPERATOR, CASHIER)
    env = request.app.state.env
    await with_sale(env, sale_id)
    order = await env.models.moroz_order.sudo().search_one(
        filter=[("sale_id", "=", sale_id)], fields=FIELDS,
    )
    if not order:
        raise HTTPException(404, "MOROZ_ORDER_NOT_FOUND")
    return receipt(order)


@router_private.post("/by-sale/{sale_id}/payment-qr")
async def payment_qr(request: Request, sale_id: PositiveInt, body: PaymentQr):
    require(request, OPERATOR)
    await with_sale(request.app.state.env, sale_id)
    await send_qr(request.app.state.env, request.state.session.user_id, sale_id, body.attachment_id)
    return await by_sale(request, sale_id)


@router_private.post("/by-sale/{sale_id}/deliver")
async def deliver(request: Request, sale_id: PositiveInt):
    require(request, OPERATOR)
    await with_sale(request.app.state.env, sale_id)
    await send_result(request.app.state.env, request.state.session.user_id, sale_id)
    return await by_sale(request, sale_id)


@router_private.post("/by-sale/{sale_id}/deliver-circle")
async def deliver_circle(request: Request, sale_id: PositiveInt):
    require(request, OPERATOR)
    await with_sale(request.app.state.env, sale_id)
    await send_result(request.app.state.env, request.state.session.user_id, sale_id, circle=True)
    return await by_sale(request, sale_id)


TRANSITIONS = {
    "request_payment": ("materials", "payment"),
    "confirm_payment": ("payment", "paid"),
    "start_production": ("paid", "production"),
    "accept_result": ("production", "ready"),
    "confirm_delivery": ("ready", "delivered"),
}


@router_private.post("/by-sale/{sale_id}/commands")
async def command(request: Request, sale_id: PositiveInt, body: Command):
    require(request, CASHIER if isinstance(body, MarkPayment) else OPERATOR)
    env = request.app.state.env
    await with_sale(env, sale_id)
    orders = env.models.moroz_order
    try:
        async with env.apps.db.get_transaction() as db:
            await db.execute("SELECT id FROM sales WHERE id=%s FOR UPDATE", (sale_id,))
            sale = await with_sale(env, sale_id)
            order = await orders.sudo().search_one(
                filter=[("sale_id", "=", sale_id)], fields=FIELDS,
            )
            if not order:
                raise HTTPException(404, "MOROZ_ORDER_NOT_FOUND")
            if order.migration_hold:
                raise HTTPException(409, "MOROZ_MIGRATION_HOLD")
            expected, target = TRANSITIONS[body.type]
            if order.state == target:
                if isinstance(body, MarkPayment) and (
                    order.payment_reference != body.reference or sale.amount_paid != body.amount
                ):
                    raise HTTPException(409, "MOROZ_PAYMENT_CONFLICT")
                if isinstance(body, AcceptResult) and order.result_id.id != body.attachment_id:
                    raise HTTPException(409, "MOROZ_RESULT_CONFLICT")
                if isinstance(body, ConfirmDelivery) and order.delivery_reference != body.reference:
                    raise HTTPException(409, "MOROZ_DELIVERY_CONFLICT")
                return receipt(order)
            if order.state != expected:
                raise HTTPException(409, "MOROZ_INVALID_ORDER_STATE")
            changes = {"state": target, "update_user_id": request.state.session.user_id.id}
            if body.type == "request_payment":
                if order.channel_id and not order.materials_ready:
                    raise HTTPException(409, "MOROZ_MATERIALS_NOT_READY")
                if sale.amount_total <= 0:
                    raise HTTPException(409, "MOROZ_SALE_HAS_NO_AMOUNT")
            if isinstance(body, MarkPayment):
                if order.channel_id and (
                    order.qr_state != "sent" or not order.receipt_id or order.qr_amount != body.amount
                ):
                    raise HTTPException(409, "MOROZ_RECEIPT_REQUIRED")
                if body.amount != sale.amount_total or sale.amount_paid not in (0, body.amount):
                    raise HTTPException(409, "MOROZ_PAYMENT_AMOUNT_MISMATCH")
                await sale.update(env.models.sale(amount_paid=body.amount), fields=["amount_paid"])
                changes["payment_reference"] = body.reference
            if isinstance(body, AcceptResult):
                if order.bundle_id:
                    raise HTTPException(409, "MOROZ_BUNDLE_REQUIRES_ASSEMBLY")
                result = await env.models.attachment.search_one(filter=[
                    ("id", "=", body.attachment_id), ("res_model", "=", "sales"),
                    ("res_id", "=", sale_id), ("public", "=", False), ("mimetype", "=", "video/mp4"),
                ], fields=["id"])
                if not result:
                    raise HTTPException(404, "MOROZ_PRIVATE_RESULT_NOT_FOUND")
                changes["result_id"] = result.id
            if isinstance(body, ConfirmDelivery):
                if order.channel_id:
                    raise HTTPException(409, "MOROZ_USE_MESSENGER_DELIVERY")
                changes["delivery_reference"] = body.reference
            await order.sudo().update(orders(**changes), fields=list(changes))
            order = await orders.sudo().search_one(filter=[("id", "=", order.id)], fields=FIELDS)
            return receipt(order)
    except UniqueViolationError:
        raise HTTPException(409, "MOROZ_REFERENCE_ALREADY_USED") from None
