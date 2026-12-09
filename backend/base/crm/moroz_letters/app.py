"""FARA registry for the children's Telegram service."""

from backend.base.system.core.app import App


class MorozLettersApp(App):
    info = {
        "name": "Почта Деда Мороза · письма",
        "summary": "Family links for children's Telegram correspondence",
        "author": "FARA ERP",
        "category": "Media",
        "version": "1.0.0.0",
        "license": "FARA CRM License v1.0",
        "depends": ["auth", "chat_telegram"],
        "auto_install": False,
    }

    async def after_chat_incoming(self, context):
        from .delivery import route_letter
        from .routers.invites import handle_invitation

        if not await handle_invitation(context):
            await route_letter(context)
