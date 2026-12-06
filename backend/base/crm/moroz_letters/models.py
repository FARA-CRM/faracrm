"""Verified FARA chat pairs kept for the child mail migration."""

from backend.base.crm.users.audit_mixin import AuditMixin
from backend.base.system.core.enviroment import env
from backend.base.system.dotorm.dotorm.fields import Char, Integer, Many2one, Selection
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
        options=[("staged", "На сверке"), ("approved", "Подтверждена")],
        required=True, default="staged",
    )
