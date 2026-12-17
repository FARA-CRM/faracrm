from backend.base.crm.security.acl_post_init_mixin import ACL
from backend.base.crm.security.utils import init_module_roles
from backend.base.system.core.app import App

HISTORY_ROLE = "video_generation_viewer"
OPERATOR_ROLE = "video_generation_operator"


class VideoGenerationApp(App):
    info = {
        "name": "Нейрокреатор",
        "summary": "Video creation, provider connections and private generation history",
        "ui_menu": True,
        "ui_menu_name": "video_generation",
        "category": "Media",
        "version": "1.0.0.0",
        "author": "FARA ERP",
        "license": "FARA CRM License v1.0",
        "depends": ["attachments", "cron"],
        "post_init": True,
        "auto_install": False,
    }

    ROLE_ACL = {
        "system_admin": {"video_generation": ACL.READ_ONLY},
        HISTORY_ROLE: {"video_generation": ACL.READ_ONLY},
        OPERATOR_ROLE: {"video_generation": ACL.READ_ONLY},
    }

    async def post_init(self, app):
        env = app.state.env
        await init_module_roles(env, "video_generation", [
            (HISTORY_ROLE, "Видео: история своих генераций"),
            (OPERATOR_ROLE, "Видео: запуск генераций"),
        ])
        await super().post_init(app)
        model = await env.models.model.search_one(filter=[("name", "=", "video_generation")])
        role = await env.models.role.search_one(filter=[("code", "=", HISTORY_ROLE)])
        rule_name = "Video generation: own jobs"
        if not await env.models.rule.search_one(filter=[("name", "=", rule_name)]):
            await env.models.rule.create(payload=env.models.rule(
                name=rule_name, active=True, model_id=model, role_id=role,
                domain=[["create_user_id", "=", "{{user_id}}"]], perm_read=True,
                perm_create=False, perm_update=False, perm_delete=False,
            ))
        await env.models.cron_job.create_or_update(
            env=env, name="Video generation: poll providers",
            model_name="video_generation", method_name="cron_sync",
            interval_number=1, interval_type="minutes",
        )
