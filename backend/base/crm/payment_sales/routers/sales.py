import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Literal
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from backend.base.crm.auth_token.app import AuthTokenApp
from backend.base.crm.payment.strategies import get_provider
from backend.base.crm.payment_sbp.qr import normalize_qr

if TYPE_CHECKING:
    from backend.base.system.core.enviroment import Environment


router_private = APIRouter(
    tags=["Order Payments"], dependencies=[Depends(AuthTokenApp.verify_access)]
)

FIELDS = ["id", "amount", "provider", "state", "payment_url", "paid_at"]


class NewOrderPayment(BaseModel):
    provider: Literal["yookassa", "sbp"]
    qr_image: str | None = None


def sale_filter(sale_id: int) -> list:
    return [("res_model", "=", "sales"), ("res_id", "=", sale_id)]


async def get_sale(env, sale_id: int):
    sale = await env.models.sale.search_one(
        filter=[("id", "=", sale_id)],
        fields=["id", "name", "amount_total", "amount_paid"],
    )
    if not sale:
        raise HTTPException(404, "Order not found")
    return sale


async def lock_sale(session, sale_id: int) -> None:
    await session.execute(
        "SELECT pg_advisory_xact_lock(hashtext('order_payment'), %s)",
        (sale_id,),
        cursor="void",
    )


def as_decimal(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


@router_private.get("/sales/{sale_id}/payments")
async def order_payments(req: Request, sale_id: int):
    env: "Environment" = req.app.state.env

    sale = await get_sale(env, sale_id)
    payments = await env.models.payment.sudo().search(
        filter=sale_filter(sale_id),
        fields=FIELDS,
        sort="id",
        order="desc",
    )
    return {
        "data": {
            "amount_total": sale.amount_total,
            "can_manage": req.state.session.is_system_admin,
            "amount_paid": sale.amount_paid or 0,
            "providers": [
                name
                for name in ("yookassa", "sbp")
                if env.is_installed(f"payment_{name}")
            ],
            "payments": payments,
        }
    }


@router_private.post("/sales/{sale_id}/payments")
async def create_order_payment(
    req: Request, sale_id: int, data: NewOrderPayment
):
    env: "Environment" = req.app.state.env

    req.state.session.check_system_admin()
    model = env.models.payment

    if not env.is_installed(f"payment_{data.provider}"):
        raise HTTPException(409, "Payment module is not installed")

    provider = (
        get_provider("yookassa") if data.provider == "yookassa" else None
    )

    if provider and not provider.configured():
        raise HTTPException(409, "YooKassa credentials are missing")

    async with env.apps.db.get_transaction() as session:
        await lock_sale(session, sale_id)
        sale = await get_sale(env, sale_id)
        payments = await model.sudo().search(filter=sale_filter(sale_id))
        amount = as_decimal(sale.amount_total) - as_decimal(
            sale.amount_paid or 0
        )
        if amount <= 0:
            raise HTTPException(409, "There is no outstanding amount")
        payment = next(
            (item for item in payments if item.state == "new"), None
        )
        if payment:
            if (
                payment.provider != data.provider
                or as_decimal(payment.amount) != amount
            ):
                raise HTTPException(
                    409, "An outstanding payment already exists"
                )
            if payment.payment_url:
                return {
                    "data": {
                        "id": payment.id,
                        "payment_url": payment.payment_url,
                    }
                }
            if (
                payment.create_datetime
                and payment.create_datetime
                < datetime.now(timezone.utc) - timedelta(hours=23)
            ):
                raise HTTPException(
                    409, "An earlier attempt needs reconciliation"
                )
        else:
            values = {}
            if data.provider == "sbp":
                if not data.qr_image:
                    raise HTTPException(422, "Upload the bank-issued QR image")
                try:
                    values["sbp_qr"] = normalize_qr(data.qr_image)
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from None
                token = secrets.token_urlsafe(32)
                api_url = (
                    await env.models.system_settings.get_api_url()
                ).rstrip("/")
                values.update(
                    external_id=token,
                    payment_url=f"{api_url}/payments/sbp/{token}",
                )
            payment = model(
                amount=amount,
                currency="RUB",
                state="new",
                provider=data.provider,
                description=f"Заказ {sale.name or sale_id}"[:255],
                res_model="sales",
                res_id=sale_id,
                request_key=uuid4().hex,
                **values,
            )
            await model.sudo().create(payload=payment, session=session)

    if provider:
        external_id, link = await provider.create_payment(
            payment, "/payments/return"
        )
        await payment.sudo().update(
            model(external_id=external_id, payment_url=link)
        )
    return {"data": {"id": payment.id, "payment_url": payment.payment_url}}


@router_private.post("/sales/{sale_id}/payments/{payment_id}/confirm-sbp")
async def confirm_sbp(req: Request, sale_id: int, payment_id: int):
    env: "Environment" = req.app.state.env

    req.state.session.check_system_admin()

    if not env.is_installed("payment_sbp"):
        raise HTTPException(409, "SBP module is not installed")

    async with env.apps.db.get_transaction() as session:
        await lock_sale(session, sale_id)
        await get_sale(env, sale_id)
        payment = await env.models.payment.sudo().search_one(
            filter=[
                *sale_filter(sale_id),
                ("id", "=", payment_id),
                ("provider", "=", "sbp"),
            ],
        )
        if not payment:
            raise HTTPException(404, "Payment not found")
        if payment.state == "failed":
            raise HTTPException(409, "The payment was canceled")
        await payment.sudo().mark_paid()
    return {"data": {"id": payment_id, "state": "paid"}}
