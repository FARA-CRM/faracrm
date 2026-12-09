import pytest

from backend.base.crm.video_generation.provider import ProviderError
from backend.base.crm.video_kling.provider import Kling
from backend.base.crm.video_minimax.provider import MiniMax


@pytest.mark.unit
def test_model_validates_only_its_declared_choices_and_defaults():
    catalog = {model.id: model for model in MiniMax.models}
    assert catalog["MiniMax-H3"].options("text", {"resolution": "2K"})["resolution"] == "2K"
    with pytest.raises(ProviderError):
        catalog["MiniMax-H3-Highspeed"].options("text", {"resolution": "2K"})
    with pytest.raises(ProviderError):
        catalog["MiniMax-H3"].options("image", {"ratio": "16:9"})
    with pytest.raises(ProviderError):
        Kling.models[0].options("text", {"duration": "5"})
    with pytest.raises(ProviderError):
        Kling.models[0].options("text", {"callback_url": "https://example.test"})
    assert Kling.models[0].options("text", {"duration": 8})["duration"] == 8
