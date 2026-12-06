from backend.base.crm.security.acl_post_init_mixin import ACL
from backend.base.system.core.app import App
from ..video_generation.app import OPERATOR_ROLE
from ..video_generation.models import VideoProviderSettings
from ..video_generation.provider import VideoConnector
from .provider import Kling


class KlingSettings(VideoProviderSettings):
    __table__ = "video_kling_settings"


class VideoKlingApp(App):
    video_connector = VideoConnector("kling", "Kling", "video_kling_settings", Kling)
    info = {
        "name": "Kling",
        "summary": "Kling video generation",
        "category": "Media",
        "version": "1.0.0.0",
        "author": "FARA ERP",
        "license": "FARA CRM License v1.0",
        "depends": ["video_generation"],
        "post_init": True,
        "auto_install": False,
    }
    ROLE_ACL = {
        "system_admin": {"video_kling_settings": ACL.READ_ONLY},
        OPERATOR_ROLE: {"video_kling_settings": ACL.READ_ONLY},
    }
