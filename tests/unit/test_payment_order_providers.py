import base64
import json
import unittest
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from PIL import Image

from backend.base.crm.payment_sbp.qr import normalize_qr
from backend.base.crm.payment_yookassa import provider as module
from backend.base.system.core.exceptions.environment import FaraException

EXTERNAL_ID = "00000000-0000-4000-8000-000000000001"
PAYMENT = SimpleNamespace(
    request_key="test-key",
    res_id=41,
    amount=Decimal("1250.50"),
    description="Order 41",
    currency="RUB",
    external_id=EXTERNAL_ID,
)
VERIFIED = {
    "id": EXTERNAL_ID,
    "status": "succeeded",
    "paid": True,
    "amount": {"value": "1250.50", "currency": "RUB"},
    "metadata": {"fara_payment": "test-key", "order_id": "41"},
}


class YooKassaTests(unittest.IsolatedAsyncioTestCase):
    async def test_link_has_idempotence_and_order_metadata(self):
        requests = []
        client = httpx.AsyncClient

        def respond(request):
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    **VERIFIED,
                    "status": "pending",
                    "paid": False,
                    "confirmation": {
                        "confirmation_url": "https://pay.example/fixture"
                    },
                },
            )

        settings_map = {
            "payment.yookassa.shop_id": "shop",
            "payment.yookassa.secret_key": "fixture",
        }
        settings = SimpleNamespace(
            get_api_url=AsyncMock(return_value="https://crm.example"),
            get_value=AsyncMock(
                side_effect=lambda key, default=None: settings_map.get(
                    key, default
                )
            ),
        )
        environment = SimpleNamespace(
            models=SimpleNamespace(system_settings=settings)
        )
        with (
            patch.object(module, "env", environment),
            patch.object(
                module.httpx,
                "AsyncClient",
                side_effect=lambda **args: client(
                    **args, transport=httpx.MockTransport(respond)
                ),
            ),
        ):
            link = await module.YooKassaProvider().create_payment(
                PAYMENT, "/receipt"
            )

        self.assertEqual(link, (EXTERNAL_ID, "https://pay.example/fixture"))
        self.assertEqual(requests[0].url.path, "/v3/payments")
        self.assertEqual(
            requests[0].headers["Idempotence-Key"], PAYMENT.request_key
        )
        payload = json.loads(requests[0].content)
        self.assertEqual(payload["metadata"], VERIFIED["metadata"])
        self.assertEqual(payload["amount"], VERIFIED["amount"])

    async def test_webhook_uses_authoritative_amount_and_status(self):
        provider = module.YooKassaProvider()
        event = {
            "event": "payment.succeeded",
            "object": {"id": EXTERNAL_ID, "status": "succeeded"},
        }
        model = SimpleNamespace(search_one=AsyncMock(return_value=PAYMENT))
        environment = SimpleNamespace(models=SimpleNamespace(payment=model))
        with patch.object(module, "env", environment):
            with patch.object(
                provider,
                "request",
                AsyncMock(return_value={**VERIFIED, "status": "pending"}),
            ):
                self.assertEqual(
                    await provider.handle_notification(event),
                    (EXTERNAL_ID, None),
                )
            with patch.object(
                provider, "request", AsyncMock(return_value=VERIFIED)
            ):
                self.assertEqual(
                    await provider.handle_notification(event),
                    (EXTERNAL_ID, "paid"),
                )
            with patch.object(
                provider,
                "request",
                AsyncMock(
                    return_value={
                        **VERIFIED,
                        "amount": {"value": "1.00", "currency": "RUB"},
                    }
                ),
            ):
                with self.assertRaises(FaraException):
                    await provider.handle_notification(event)


class SbpQrTests(unittest.TestCase):
    def test_only_decodable_images_can_be_shared(self):
        output = BytesIO()
        Image.new("RGB", (20, 20)).save(output, "JPEG")
        encoded = base64.b64encode(output.getvalue()).decode()
        normalized = normalize_qr(encoded)
        self.assertTrue(base64.b64decode(normalized).startswith(b"\x89PNG"))
        with self.assertRaises(ValueError):
            normalize_qr(base64.b64encode(b"<svg/>").decode())
