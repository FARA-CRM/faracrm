from backend.base.system.core.app import App


class PaymentSalesApp(App):
    info = {
        "name": "Order Payments",
        "summary": "Payment links and payment status in sales orders",
        "author": "FARA CRM",
        "category": "Sales",
        "version": "1.0.0",
        "license": "FARA CRM License v1.0",
        "depends": ["payment", "sales"],
        "auto_install": False,
    }

    def __init__(self):
        super().__init__()
        from . import sale_ext  # noqa: F401
