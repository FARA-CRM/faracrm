from fastapi import Request
from pydantic import BaseModel, Field, SecretStr

from ...video_generation.router import ConfigurationState, configure_provider, make_router

router_private = make_router("kling")


class KlingCredentials(BaseModel):
    access_key: SecretStr = Field(min_length=1, max_length=2048)
    secret_key: SecretStr = Field(min_length=1, max_length=2048)


@router_private.put("/configuration", response_model=ConfigurationState)
async def configure(request: Request, body: KlingCredentials):
    return await configure_provider(request, "kling", {
        "access_key": body.access_key.get_secret_value(),
        "secret_key": body.secret_key.get_secret_value(),
    })
