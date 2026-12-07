"""Fulfilment data that belongs to a native sale."""

from backend.base.crm.users.audit_mixin import AuditMixin
from backend.base.system.core.enviroment import env
from backend.base.system.dotorm.dotorm.fields import Boolean, Char, Decimal, Integer, Many2one, Selection, Text
from backend.base.system.dotorm.dotorm.model import DotModel


class MorozOrder(AuditMixin, DotModel):
    __table__ = "moroz_order"

    id: int = Integer(primary_key=True)
    sale_id: "Sale" = Many2one(
        lambda: env.models.sale, required=True, unique=True, ondelete="restrict",
    )
    intake_key: str = Char(max_length=100, required=True, unique=True, copy=False)
    migration_hold: bool = Boolean(default=False, copy=False)
    migration_fingerprint: str | None = Char(max_length=64, private=True, copy=False)
    migration_blockers: str | None = Text(private=True)
    migration_stopped_provider_ref: str | None = Char(max_length=128, private=True, copy=False)
    migration_release_ref: str | None = Char(max_length=128, private=True, copy=False)
    state: str = Selection(
        options=[
            ("story", "Выбор сюжета"), ("materials", "Ждём материалы"), ("payment", "Ждём оплату"),
            ("paid", "Оплачено"), ("production", "В производстве"),
            ("ready", "Готово"), ("delivered", "Доставлено"),
            ("superseded", "Заменён при переносе"),
        ],
        required=True, default="materials", index=True,
    )
    bundle_id: "MorozBundle | None" = Many2one(lambda: env.models.moroz_bundle, ondelete="restrict")
    active_scene_id: "MorozScene | None" = Many2one(lambda: env.models.moroz_scene, ondelete="set null")
    story_id: "MorozStory | None" = Many2one(lambda: env.models.moroz_story, ondelete="restrict")
    channel_id: "MorozChannel | None" = Many2one(lambda: env.models.moroz_channel, ondelete="restrict")
    chat_id: "Chat | None" = Many2one(lambda: env.models.chat, index=True, ondelete="restrict")
    external_chat_key: str | None = Char(max_length=255, copy=False)
    materials_ready: bool = Boolean(default=False)
    qr_state: str = Selection(
        options=[("idle", "Не отправлен"), ("sending", "Отправляется"),
                 ("sent", "Отправлен"), ("uncertain", "Требует проверки")],
        default="idle", copy=False,
    )
    qr_attachment_id: "Attachment | None" = Many2one(lambda: env.models.attachment, ondelete="restrict", copy=False)
    qr_amount: float | None = Decimal(16, 2, copy=False)
    receipt_pending: bool = Boolean(default=False, copy=False)
    receipt_id: "Attachment | None" = Many2one(lambda: env.models.attachment, ondelete="restrict", copy=False)
    payment_reference: str | None = Char(max_length=128, unique=True, copy=False)
    result_id: "Attachment | None" = Many2one(
        lambda: env.models.attachment, ondelete="restrict", copy=False,
    )
    delivery_state: str = Selection(
        options=[("idle", "Не отправлено"), ("sending", "Отправляется"),
                 ("sent", "Отправлено"), ("uncertain", "Требует проверки")],
        default="idle", copy=False,
    )
    circle_id: "Attachment | None" = Many2one(
        lambda: env.models.attachment, ondelete="restrict", copy=False,
    )
    circle_state: str = Selection(
        options=[("idle", "Не отправлено"), ("sending", "Отправляется"),
                 ("sent", "Отправлено"), ("uncertain", "Требует проверки")],
        default="idle", copy=False,
    )
    circle_reference: str | None = Char(max_length=128, unique=True, copy=False)
    delivery_reference: str | None = Char(max_length=128, unique=True, copy=False)


class MorozStory(AuditMixin, DotModel):
    __table__ = "moroz_story"

    catalog_key: str | None = Char(max_length=32, index=True)

    id: int = Integer(primary_key=True)
    code: str = Char(max_length=32, required=True, unique=True)
    name: str = Char(max_length=100, required=True)
    description: str = Text(required=True)
    require_creative_choice: bool = Boolean(default=False)
    narration: str | None = Text()
    voice_reference: str | None = Char(max_length=100)
    voice_model: str | None = Char(max_length=32, default="s3-pro")
    circle_include_floor: bool = Boolean(default=False)
    active: bool = Boolean(default=True)
    product_id: "Product" = Many2one(lambda: env.models.product, required=True, ondelete="restrict")


class MorozStoryExample(AuditMixin, DotModel):
    __table__ = "moroz_story_example"

    id: int = Integer(primary_key=True)
    story_id: "MorozStory" = Many2one(lambda: env.models.moroz_story, required=True, index=True, ondelete="cascade")
    name: str = Char(max_length=100, required=True)
    public_url: str | None = Char(max_length=500)
    attachment_id: "Attachment | None" = Many2one(lambda: env.models.attachment, ondelete="set null")
    active: bool = Boolean(default=True)


class MorozChannel(AuditMixin, DotModel):
    __table__ = "moroz_channel"

    start_video: bool = Boolean(default=False)
    manual_intake: bool = Boolean(default=False)
    manual_operator_id: "User | None" = Many2one(lambda: env.models.user, ondelete="set null")
    catalog_key: str | None = Char(max_length=32, index=True)

    id: int = Integer(primary_key=True)
    name: str = Char(max_length=100, required=True)
    connector_id: "ChatConnector" = Many2one(
        lambda: env.models.chat_connector, required=True, unique=True, ondelete="cascade",
    )
    funnel_id: "SaleFunnel | None" = Many2one(lambda: env.models.sale_funnel, ondelete="restrict")
    active: bool = Boolean(default=False)


class MorozCatalogGallery(AuditMixin, DotModel):
    __table__ = "moroz_catalog_gallery"

    id: int = Integer(primary_key=True)
    message_id: "ChatMessage" = Many2one(
        lambda: env.models.chat_message, required=True, unique=True, ondelete="cascade",
    )
    position: int = Integer(default=0, required=True)
    order_message_id: "ChatMessage | None" = Many2one(
        lambda: env.models.chat_message, ondelete="set null",
    )


class MorozModerator(AuditMixin, DotModel):
    __table__ = "moroz_moderator"

    id: int = Integer(primary_key=True)
    name: str = Char(max_length=100, required=True)
    account_id: "ChatExternalAccount" = Many2one(
        lambda: env.models.chat_external_account, required=True, unique=True, ondelete="restrict",
    )
    active: bool = Boolean(default=True)
    new_chats_only: bool = Boolean(default=False)


class MorozModeratorDelivery(AuditMixin, DotModel):
    __table__ = "moroz_moderator_delivery"

    id: int = Integer(primary_key=True)
    delivery_key: str = Char(max_length=100, required=True, unique=True, copy=False)
    moderator_id: MorozModerator = Many2one(lambda: env.models.moroz_moderator, required=True, ondelete="restrict")
    message_id: "ChatMessage" = Many2one(lambda: env.models.chat_message, required=True, ondelete="cascade")
    state: str = Selection(
        options=[("sending", "Отправляется"), ("sent", "Отправлено"), ("uncertain", "Требует проверки")],
        required=True, default="sending",
    )


class MorozMaterial(AuditMixin, DotModel):
    __table__ = "moroz_material"

    id: int = Integer(primary_key=True)
    order_id: MorozOrder = Many2one(lambda: env.models.moroz_order, required=True, index=True, ondelete="cascade")
    scene_id: "MorozScene | None" = Many2one(lambda: env.models.moroz_scene, ondelete="cascade")
    source_id: "Attachment" = Many2one(lambda: env.models.attachment, required=True, unique=True, ondelete="cascade")
    attachment_id: "Attachment" = Many2one(lambda: env.models.attachment, required=True, ondelete="cascade")


class MorozSupportMessage(AuditMixin, DotModel):
    __table__ = "moroz_support_message"

    id: int = Integer(primary_key=True)
    request_key: str = Char(max_length=64, required=True, unique=True, copy=False)
    archived_outgoing: bool = Boolean(default=False, copy=False)
    partner_id: "Partner" = Many2one(lambda: env.models.partner, required=True, ondelete="cascade")
    message_id: "ChatMessage" = Many2one(lambda: env.models.chat_message, required=True, unique=True, ondelete="cascade")


class MorozIncomingEvent(DotModel):
    __table__ = "moroz_incoming_event"

    id: int = Integer(primary_key=True)
    message_id: "ChatMessage" = Many2one(lambda: env.models.chat_message, required=True, unique=True, ondelete="cascade")


class MorozVariant(AuditMixin, DotModel):
    __table__ = "moroz_variant"

    id: int = Integer(primary_key=True)
    order_id: MorozOrder = Many2one(lambda: env.models.moroz_order, required=True, index=True, ondelete="cascade")
    scene_id: "MorozScene | None" = Many2one(lambda: env.models.moroz_scene, ondelete="cascade")
    key: str = Char(max_length=100, required=True, unique=True, copy=False)
    kind: str = Selection(options=[("frame", "Кадр"), ("voice", "Озвучка")], required=True)
    state: str = Selection(
        options=[("submitting", "Готовится"), ("ready", "Готов"), ("uncertain", "Требует проверки")],
        required=True, default="submitting",
    )
    text: str | None = Text(private=True)
    attachment_id: "Attachment | None" = Many2one(lambda: env.models.attachment, ondelete="restrict")
    publication: str = Selection(
        options=[("idle", "Не отправлен"), ("sending", "Отправляется"),
                 ("sent", "Отправлен"), ("uncertain", "Требует проверки")],
        required=True, default="idle",
    )
    selected: bool = Boolean(default=False, copy=False)


class MorozBundle(AuditMixin, DotModel):
    __table__ = "moroz_bundle"

    catalog_key: str | None = Char(max_length=32, index=True)

    id: int = Integer(primary_key=True)
    name: str = Char(max_length=100, required=True)
    code: str = Char(max_length=32, required=True, unique=True)
    first_story_id: MorozStory = Many2one(lambda: env.models.moroz_story, required=True, ondelete="restrict")
    second_story_id: MorozStory = Many2one(lambda: env.models.moroz_story, required=True, ondelete="restrict")
    first_price: float = Decimal(16, 2, required=True)
    second_price: float = Decimal(16, 2, required=True)
    active: bool = Boolean(default=True)


class MorozScene(AuditMixin, DotModel):
    __table__ = "moroz_scene"

    id: int = Integer(primary_key=True)
    order_id: MorozOrder = Many2one(lambda: env.models.moroz_order, required=True, index=True, ondelete="cascade")
    story_id: MorozStory = Many2one(lambda: env.models.moroz_story, required=True, ondelete="restrict")
    position: int = Integer(required=True)
    materials_ready: bool = Boolean(default=False)
    result_id: "Attachment | None" = Many2one(lambda: env.models.attachment, ondelete="restrict")
