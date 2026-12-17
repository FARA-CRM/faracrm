import os

from fastapi import APIRouter, Depends, Request

from backend.base.crm.auth_token.app import AuthTokenApp
from ..router import (
    CatalogResponse, CreatorRequest, GenerationReceipt, PrivateInputRoute,
    create_generation, require_operator,
)
from ..service import connectors, settings_record

router_private = APIRouter(
    prefix="/neurocreator", tags=["Neurocreator"],
    dependencies=[Depends(AuthTokenApp.verify_access)],
    route_class=PrivateInputRoute,
)


@router_private.get("/catalog", response_model=CatalogResponse)
async def catalog(request: Request):
    require_operator(request)
    env = request.app.state.env
    available = []
    for code, connector in connectors().values():
        if env.is_installed(code):
            available.append({
                "id": connector.id,
                "label": connector.label,
                "settings_path": f"/{connector.settings_model}",
                "configured": bool(await settings_record(connector.id)),
                "models": connector.adapter.models,
            })
    return {"rehearsal": os.getenv("FARA_VIDEO_REHEARSAL") == "1", "connectors": available}


@router_private.post("/generations", response_model=GenerationReceipt, status_code=202)
async def create(request: Request, body: CreatorRequest):
    return await create_generation(request, body, body.provider, body.model, body.options)
