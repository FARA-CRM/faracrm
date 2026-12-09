"""Records shared by video integrations."""

from datetime import datetime

from backend.base.crm.security.polymorphic_parent import PolymorphicParentMixin
from backend.base.crm.users.audit_mixin import AuditMixin
from backend.base.system.dotorm.dotorm.fields import Char, Datetime, Integer, JSONField, Selection, Text
from backend.base.system.dotorm.dotorm.model import DotModel


class VideoProviderSettings(AuditMixin, DotModel):
    """Base fields for one provider's singleton settings record."""

    id: int = Integer(primary_key=True)
    encrypted_credentials: str = Text(private=True)


class VideoGeneration(AuditMixin, PolymorphicParentMixin):
    __table__ = "video_generation"

    id: int = Integer(primary_key=True)
    request_id: str = Char(max_length=36, unique=True, required=True)
    provider: str = Char(max_length=20, required=True)
    model: str = Char(max_length=100, required=True)
    prompt: str = Text(required=True)
    options: dict | None = JSONField()
    generation_type: str = Selection(
        options=[("video", "Video"), ("image", "Image")], default="video",
        index=True, required=True,
    )
    status: str = Selection(
        options=[
            ("submitting", "Submitting"), ("running", "Running"), ("done", "Done"),
            ("failed", "Failed"), ("unknown", "Needs review"),
        ],
        index=True, required=True,
    )
    external_id: str | None = Char(max_length=200)
    error: str | None = Char(max_length=120)
    next_poll: datetime | None = Datetime()
    attempts: int = Integer(default=0)

    @classmethod
    async def cron_sync(cls):
        from .service import sync_generations

        await sync_generations()
