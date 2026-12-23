from backend.base.system.core.app import App


class PaymentYooKassaApp(App):
    info = {
        "name": "Payment YooKassa",
        "summary": "Payment links and verified YooKassa webhooks",
        "author": "FARA CRM",
        "category": "Sales",
        "version": "1.0.0",
        "license": "FARA CRM License v1.0",
        "depends": ["payment_sales"],
        "auto_install": False,
    }

    def __init__(self):
        super().__init__()
        from backend.base.crm.payment.strategies import register_provider
        from .provider import YooKassaProvider

        register_provider(YooKassaProvider)
