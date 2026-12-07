"""Native FARA video order workflow."""

from backend.base.crm.security.acl_post_init_mixin import ACL
from backend.base.crm.security.utils import init_module_roles
from backend.base.system.core.app import App
from . import generation_ext  # noqa: F401

OPERATOR = "moroz_order_operator"
CASHIER = "moroz_order_cashier"


class MorozOrdersApp(App):
    info = {
        "name": "Почта Деда Мороза · заказы",
        "summary": "Video order workflow on native FARA sales",
        "author": "FARA ERP",
        "category": "Media",
        "version": "1.0.0.0",
        "license": "FARA CRM License v1.0",
        "depends": ["sales", "leads", "attachments", "auth", "chat", "video_generation"],
        "post_init": True,
        "auto_install": False,
    }

    ROLE_ACL = {
        "system_admin": {
            "moroz_bundle": ACL.FULL, "moroz_story": ACL.FULL, "moroz_story_example": ACL.FULL, "moroz_channel": ACL.FULL,
            "moroz_moderator": ACL.FULL, "moroz_moderator_delivery": ACL.READ_ONLY,
        },
    }

    async def handle_chat_callback(self, env, connector, payload):
        from .catalog_gallery import handle_callback

        return await handle_callback(env, connector, payload)

    async def after_chat_incoming(self, context):
        from .chat_intake import handle_incoming, is_direct, subscribe_assigned_operator
        from .manual import manual_incoming

        if not context.author_partner_id or not is_direct(context):
            return
        channel = await context.env.models.moroz_channel.sudo().search_one(
            filter=[("connector_id", "=", context.connector.id), ("active", "=", True)],
            fields=["id", "catalog_key", "funnel_id", "start_video", "manual_intake", "manual_operator_id"],
        )
        if not channel:
            return
        if channel.manual_intake:
            await manual_incoming(context, channel)
            return
        await subscribe_assigned_operator(context)
        await handle_incoming(context, channel)

    async def post_init(self, app):
        async with app.state.env.apps.db.get_transaction() as db:
            await db.execute("ALTER TABLE moroz_story_example ALTER COLUMN public_url DROP NOT NULL")
        await init_module_roles(app.state.env, "moroz_orders", [
            (OPERATOR, "Дед Мороз: ведение видеозаказов"),
            (CASHIER, "Дед Мороз: подтверждение оплаты"),
        ])
        await super().post_init(app)
