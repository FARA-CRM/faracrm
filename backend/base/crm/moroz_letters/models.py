"""Verified FARA chat pairs kept for the child mail migration."""

from datetime import datetime

from backend.base.crm.users.audit_mixin import AuditMixin
from backend.base.system.core.enviroment import env
from backend.base.system.dotorm.dotorm.fields import Char, Datetime, Integer, Many2one, Selection
from backend.base.system.dotorm.dotorm.model import DotModel


class MorozFamilyLink(AuditMixin, DotModel):
    __table__ = "moroz_family_link"

    id: int = Integer(primary_key=True)
    child_chat_id: "Chat" = Many2one(lambda: env.models.chat, required=True, unique=True, ondelete="restrict")
    parent_chat_id: "Chat" = Many2one(lambda: env.models.chat, required=True, index=True, ondelete="restrict")
    child_connector_id: "ChatConnector" = Many2one(lambda: env.models.chat_connector, required=True, ondelete="restrict")
    parent_connector_id: "ChatConnector" = Many2one(lambda: env.models.chat_connector, required=True, ondelete="restrict")
    child_external_key: str = Char(max_length=16, required=True)
    parent_external_key: str = Char(max_length=16, required=True)
    approval_reference: str = Char(max_length=128, required=True, private=True, copy=False)
    state: str = Selection(
        options=[("staged", "На сверке"), ("approved", "Подтверждена"), ("revoked", "Отозвана")],
        required=True, default="staged",
    )

class MorozLetterDelivery(AuditMixin, DotModel):
    __table__ = "moroz_letter_delivery"

    id: int = Integer(primary_key=True)
    family_id: MorozFamilyLink = Many2one(lambda: env.models.moroz_family_link, required=True, ondelete="restrict")
    source_message_id: "ChatMessage" = Many2one(lambda: env.models.chat_message, required=True, unique=True, ondelete="restrict")
    target_message_id: "ChatMessage" = Many2one(lambda: env.models.chat_message, required=True, unique=True, ondelete="restrict")
    direction: str = Selection(
        options=[("to_parent", "Родителю"), ("to_child", "Ребёнку")], required=True,
    )
    state: str = Selection(
        options=[("sending", "Отправляется"), ("sent", "Отправлено"), ("uncertain", "Требует проверки")],
        required=True, default="sending",
    )


class MorozFamilyInvite(AuditMixin, DotModel):
    __table__ = "moroz_family_invite"

    id: int = Integer(primary_key=True)
    child_connector_id: "ChatConnector" = Many2one(lambda: env.models.chat_connector, required=True, ondelete="cascade")
    parent_connector_id: "ChatConnector" = Many2one(lambda: env.models.chat_connector, required=True, ondelete="cascade")
    child_external_key: str = Char(max_length=16, required=True)
    parent_external_key: str = Char(max_length=16, required=True)
    parent_chat_id: "Chat" = Many2one(lambda: env.models.chat, required=True, ondelete="cascade")
    digest: str = Char(max_length=64, required=True, unique=True, private=True, copy=False)
    expires_at: datetime = Datetime(required=True)
    consumed_at: datetime | None = Datetime()

class MorozLetterArchive(AuditMixin, DotModel):
    __table__ = "moroz_letter_archive"

    id: int = Integer(primary_key=True)
    family_id: MorozFamilyLink = Many2one(lambda: env.models.moroz_family_link, required=True, ondelete="restrict")
    message_id: "ChatMessage" = Many2one(lambda: env.models.chat_message, required=True, unique=True, ondelete="restrict")
    source_key: str = Char(max_length=64, required=True, unique=True, private=True, copy=False)
    fingerprint: str = Char(max_length=64, required=True, private=True, copy=False)
