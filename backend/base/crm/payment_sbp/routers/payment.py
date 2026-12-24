import re
from typing import TYPE_CHECKING
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from backend.base.crm.auth_token.app import AuthTokenApp
from backend.base.system.core.exceptions.environment import FaraException

if TYPE_CHECKING:
    from backend.base.system.core.enviroment import Environment

router_public = APIRouter(
    tags=["SBP Payments"],
    dependencies=[Depends(AuthTokenApp.use_anonymous_session)],
)


@router_public.get("/payments/sbp/{token}", response_class=HTMLResponse)
async def show_qr(req: Request, token: str):
    env: "Environment" = req.app.state.env

    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise FaraException(
            {"detail": "Payment not found", "status_code": 404}
        )

    payment = await env.models.payment.sudo().search_one(
        filter=[("external_id", "=", token), ("provider", "=", "sbp")],
        fields=["id", "state", "amount", "sbp_qr"],
    )
    if not payment:
        raise FaraException(
            {"detail": "Payment not found", "status_code": 404}
        )

    if payment.state == "new":
        details = (
            f"<p>Сумма заказа: {payment.amount:.2f} ₽</p>"
            f'<img alt="QR-код оплаты" width="300" src="data:image/png;base64,{payment.sbp_qr}">'
            "<p>Если банк не подставил сумму, введите указанную сумму вручную.</p>"
        )
    else:
        details = (
            "<p>Оплата подтверждена</p>"
            if payment.state == "paid"
            else "<p>Платёж закрыт</p>"
        )
    return HTMLResponse(
        '<!doctype html><html lang="ru"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Оплата по СБП</title><main><h1>Оплата по СБП</h1>{details}</main></html>",
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; img-src data:; frame-ancestors 'none'",
            "Referrer-Policy": "no-referrer",
        },
    )
