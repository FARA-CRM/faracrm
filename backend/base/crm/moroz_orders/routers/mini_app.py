"""Messenger-authenticated Mini App order details and private media."""

from hashlib import sha256
import hmac
import json
import os
from time import time
from typing import Annotated, Literal
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, StringConstraints, model_validator

from backend.base.crm.auth_token.app import AuthTokenApp

from ..delivery import FILE_FIELDS, MAX_DELIVERY
from ..media import load_private_file, picture_info

router_public = APIRouter(
    prefix="/moroz-orders/mini-app", tags=["Moroz Mini App"],
    dependencies=[Depends(AuthTokenApp.use_anonymous_session)],
)

STATUS = {
    "story": "Выберите сюжет", "materials": "Ждём материалы", "payment": "Ждём оплату",
    "paid": "Оплата подтверждена", "production": "Готовим видео", "ready": "Видео готово",
    "delivered": "Доставлено",
}


class Launch(BaseModel, extra="forbid"):
    platform: Literal["telegram", "max"]
    init_data: Annotated[str, StringConstraints(min_length=1, max_length=16000)]
    action: Literal["list", "detail", "media"] = "list"
    id: Annotated[str, StringConstraints(pattern=r"^(?:[1-9][0-9]{0,18}|[A-F0-9]{10})$")] | None = None
    kind: Literal["video", "qr"] | None = None

    @model_validator(mode="after")
    def require_target(self):
        if self.action != "list" and self.id is None:
            raise ValueError("An order ID is required")
        if (self.action == "media") != (self.kind is not None):
            raise ValueError("A media request requires a kind")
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
    return str(account)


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


@router_public.post("")
async def mini_app_orders(request: Request, body: Launch):
    channel, key = platform_config(body.platform)
    try:
        user = launch_user(body.init_data, key)
    except (ValueError, TypeError, RecursionError):
        raise HTTPException(401, "MOROZ_MINI_APP_INVALID_LAUNCH") from None
    kind = "telegram" if body.platform == "telegram" else "max_bot"
    env = request.app.state.env
    async with env.apps.db.get_transaction() as db:
        rows = await db.execute("""
            SELECT o.sale_id, o.intake_key, o.state, o.migration_hold, o.receipt_id,
                   o.bundle_id, o.result_id, o.qr_attachment_id, o.qr_state, o.qr_amount,
                   sale.amount_total, sale.amount_paid, story.code AS story_code,
                   COALESCE(b.name, story.name, 'Новый заказ') AS story
            FROM moroz_channel AS ch
            JOIN chat_connector AS connector ON connector.id=ch.connector_id
            JOIN chat_external_account AS account ON account.connector_id=connector.id
            JOIN contact AS person ON person.id=account.contact_id
            JOIN sales AS sale ON sale.partner_id=person.partner_id
            JOIN moroz_order AS o ON o.sale_id=sale.id AND o.channel_id=ch.id
            LEFT JOIN moroz_story AS story ON story.id=o.story_id
            LEFT JOIN moroz_bundle AS b ON b.id=o.bundle_id
            WHERE ch.id=%s AND ch.active AND connector.type=%s AND connector.active
              AND account.active AND account.external_id=%s AND person.user_id IS NULL AND sale.active
              AND (%s <> 'telegram' OR o.external_chat_key=account.external_id)
              AND EXISTS (
                  SELECT 1 FROM chat_external_chat AS link
                  WHERE link.chat_id=o.chat_id AND link.connector_id=connector.id
                    AND link.external_id=o.external_chat_key
              )
              AND (SELECT count(*) FROM chat_external_chat AS link
                   WHERE link.chat_id=o.chat_id AND link.connector_id=connector.id)=1
              AND (SELECT count(*) FROM chat_member AS member
                   WHERE member.chat_id=o.chat_id AND member.is_active AND member.partner_id IS NOT NULL)=1
              AND EXISTS (SELECT 1 FROM chat_member AS member
                          WHERE member.chat_id=o.chat_id AND member.is_active AND member.partner_id=person.partner_id)
              AND NOT EXISTS (
                  SELECT 1 FROM chat_external_account AS other
                  JOIN contact AS other_person ON other_person.id=other.contact_id
                  WHERE other.connector_id=connector.id AND other.active AND other.id<>account.id
                    AND other_person.partner_id=person.partner_id
              )
              AND (%s::text IS NULL OR CASE WHEN left(o.intake_key, 12) = 'legacy:core:'
                    THEN substring(o.intake_key FROM 13) ELSE o.sale_id::text END = %s)
            ORDER BY o.update_datetime DESC NULLS LAST, o.id DESC
            LIMIT 50
        """, (channel, kind, user, kind, body.id if body.action != "list" else None, body.id))
    if body.action == "list":
        return JSONResponse({"orders": [order_summary(row) for row in rows]}, headers=NO_CACHE)
    if len(rows) != 1:
        raise HTTPException(404, "MOROZ_MINI_APP_ORDER_NOT_FOUND")
    row = rows[0]
    paid, ready, qr = available_media(row)
    if body.action == "media":
        return await order_media(env.models, row, body.kind, ready, qr)
    state = "photo" if row["state"] == "materials" else row["state"]
    summary = order_summary(row)
    return JSONResponse({"order": {
        **summary, "stage": state, "story_id": row["story_code"], "price": float(row["amount_total"] or 0),
        "bundle_id": summary["id"] if row["bundle_id"] else None,
        "paid": paid, "proof": bool(row["receipt_id"]), "qr": qr, "ready": ready, "hold": row["migration_hold"],
    }}, headers=NO_CACHE)
