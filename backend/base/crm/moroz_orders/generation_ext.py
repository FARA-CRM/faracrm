"""Native relation contributed by the order module to video generation."""

from backend.base.crm.video_generation.models import VideoGeneration
from backend.base.system.core.enviroment import env
from backend.base.system.core.extensions import extend
from backend.base.system.dotorm.dotorm.fields import Char, Many2one


@extend(VideoGeneration)
class MorozGenerationMixin:
    moroz_order_id: "MorozOrder | None" = Many2one(
        lambda: env.models.moroz_order, index=True, ondelete="restrict", copy=False,
    )
    moroz_input_fingerprint: str | None = Char(max_length=64, private=True, copy=False)
    moroz_scene_id: "MorozScene | None" = Many2one(lambda: env.models.moroz_scene, index=True, ondelete="restrict", copy=False)
