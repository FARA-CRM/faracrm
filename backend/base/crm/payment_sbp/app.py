from backend.base.system.core.app import App


class PaymentSbpApp(App):
    info = {
        "name": "Payment SBP QR",
        "summary": "Static SBP QR codes with manual confirmation",
        "author": "FARA CRM",
        "category": "Sales",
        "version": "1.0.0",
        "license": "FARA CRM License v1.0",
        "depends": ["payment_sales"],
        "auto_install": False,
    }

    # def __init__(self):
    #     super().__init__()
    #     from . import payment_ext  # noqa: F401
