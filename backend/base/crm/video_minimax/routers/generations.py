from fastapi import Request
from pydantic import BaseModel, Field, SecretStr

from ...video_generation.router import ConfigurationState, configure_provider, make_router

router_private = make_router("minimax")


class MiniMaxCredentials(BaseModel):
    api_key: SecretStr = Field(min_length=1, max_length=2048)


@router_private.put("/configuration", response_model=ConfigurationState)
async def configure(request: Request, body: MiniMaxCredentials):
    return await configure_provider(request, "minimax", {"api_key": body.api_key.get_secret_value()})
