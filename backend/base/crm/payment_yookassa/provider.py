from decimal import Decimal
from typing import TYPE_CHECKING
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from backend.base.crm.payment.strategies.provider import PaymentProviderBase
from backend.base.system.core.enviroment import env
from backend.base.system.core.exceptions.environment import FaraException

if TYPE_CHECKING:
    from backend.base.crm.payment.models.payment import Payment

BASE_URL = "https://yookassa.ru/v3/"
STATUS_MAP = {"succeeded": "paid", "canceled": "failed"}


def payment_error(code: str, status: int) -> FaraException:
    return FaraException({"content": code, "status_code": status})


class YooKassaProvider(PaymentProviderBase):
    provider_type = "yookassa"

    @staticmethod
    async def get_credentials() -> tuple[str, str] | None:
        shop_id = await env.models.system_settings.get_value(
            "payment.yookassa.shop_id"
        )
        secret_key = await env.models.system_settings.get_value(
            "payment.yookassa.secret_key"
        )
        if not shop_id or not secret_key:
            return None
        return str(shop_id), str(secret_key)

    @classmethod
    async def configured(cls) -> bool:
        return bool(await cls.get_credentials())

    async def request(self, method: str, path: str, **kwargs) -> dict:
        auth = await self.get_credentials()
        if not auth:
            raise payment_error("PAYMENT_YOOKASSA_NOT_CONFIGURED", 409)

        try:
            async with httpx.AsyncClient(
                base_url=BASE_URL, auth=auth, timeout=15
            ) as client:
                response = await client.request(method, path, **kwargs)
                response.raise_for_status()
                result = response.json()
        except (httpx.HTTPError, ValueError):
            raise payment_error(
                "PAYMENT_YOOKASSA_REQUEST_FAILED", 502
            ) from None
        if not isinstance(result, dict):
            raise payment_error("PAYMENT_YOOKASSA_REQUEST_FAILED", 502)
        return result

    async def create_payment(
        self, payment: "Payment", return_url: str
    ) -> tuple[str, str]:
        origin = (await env.models.system_settings.get_api_url()).rstrip("/")
        target = urlsplit(origin)
        if (
            target.scheme != "https"
            or not target.netloc
            or not return_url.startswith("/")
            or return_url.startswith("//")
        ):
            raise payment_error("PAYMENT_YOOKASSA_RETURN_URL_INVALID", 409)
        result = await self.request(
            "POST",
            "/payments",
            headers={"Idempotence-Key": payment.request_key},
            json={
                "amount": {
                    "value": f"{Decimal(str(payment.amount)):.2f}",
                    "currency": payment.currency,
                },
                "capture": True,
                "description": (payment.description or "")[:128],
                "confirmation": {
                    "type": "redirect",
                    "return_url": f"{origin}{return_url}",
                },
                "metadata": {
                    "fara_payment": payment.request_key,
                    "order_id": str(payment.res_id),
                },
            },
        )
        self.check_payment(result, payment)
        confirmation = result.get("confirmation") or {}
        link = confirmation.get("confirmation_url")
        if not isinstance(link, str) or urlsplit(link).scheme != "https":
            raise payment_error("PAYMENT_YOOKASSA_CONFIRMATION_MISSING", 502)
        return self.parse_id(result.get("id")), link

    @staticmethod
    def parse_id(value: str | None) -> str:
        try:
            return str(UUID(value))
        except (TypeError, ValueError, AttributeError):
            raise payment_error("PAYMENT_YOOKASSA_INVALID_ID", 400) from None

    @staticmethod
    def check_payment(result: dict, payment: "Payment") -> None:
        amount = result.get("amount") or {}
        metadata = result.get("metadata") or {}
        if (
            metadata.get("fara_payment") != payment.request_key
            or metadata.get("order_id") != str(payment.res_id)
            or amount.get("currency") != payment.currency
            or amount.get("value") != f"{Decimal(str(payment.amount)):.2f}"
        ):
            raise payment_error("PAYMENT_YOOKASSA_MISMATCH", 409)

    async def handle_notification(
        self, payload: dict
    ) -> tuple[str, str | None]:
        if not isinstance(payload, dict) or not isinstance(
            payload.get("object"), dict
        ):
            raise payment_error("PAYMENT_YOOKASSA_INVALID_NOTIFICATION", 400)
        external_id = self.parse_id(payload["object"].get("id"))
        if payload.get("event") not in {
            "payment.succeeded",
            "payment.canceled",
        }:
            return external_id, None
        result = await self.request("GET", f"/payments/{external_id}")
        if result.get("id") != external_id:
            raise payment_error("PAYMENT_YOOKASSA_MISMATCH", 409)
        key = (result.get("metadata") or {}).get("fara_payment")
        if not key:
            return external_id, None
        payment = await env.models.payment.search_one(
            filter=[
                ("provider", "=", self.provider_type),
                ("request_key", "=", key),
            ],
        )
        if not payment:
            return external_id, None
        self.check_payment(result, payment)
        if not payment.external_id:
            # YooKassa retries the webhook once the creation request saves its ID.
            raise payment_error("PAYMENT_YOOKASSA_PENDING_LINK", 503)
        if payment.external_id != external_id:
            raise payment_error("PAYMENT_YOOKASSA_MISMATCH", 409)
        state = STATUS_MAP.get(result.get("status"))
        if state == "paid" and result.get("paid") is not True:
            raise payment_error("PAYMENT_YOOKASSA_MISMATCH", 409)
        return external_id, state
