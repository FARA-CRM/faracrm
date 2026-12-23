from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router_public = APIRouter(tags=["Order Payments"])


@router_public.get("/payments/return", response_class=HTMLResponse)
async def payment_return():
    return HTMLResponse(
        '<!doctype html><html lang="ru"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>Оплата заказа</title><main><h1>Оплата заказа</h1>"
        "<p>Если платёж прошёл, его статус обновится после подтверждения банка.</p>"
        "<p>Вы можете закрыть эту страницу.</p></main></html>",
        headers={"Cache-Control": "no-store"},
    )
