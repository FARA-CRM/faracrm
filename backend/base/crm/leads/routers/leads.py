# Copyright 2025 FARA CRM
# Leads module — leads router

from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, Request

from backend.base.crm.auth_token.app import AuthTokenApp
from backend.base.crm.leads.lead_merge import (
    LeadMergeRequest,
    preview_lead_merge,
)
from backend.base.system.core.exceptions.environment import FaraException

if TYPE_CHECKING:
    from backend.base.crm.security.models.sessions import Session
    from backend.base.system.core.enviroment import Environment

router_private = APIRouter(
    tags=["Leads"],
    dependencies=[Depends(AuthTokenApp.verify_access)],
)


@router_private.post("/leads/{lead_id}/merge/preview")
async def preview_lead_merge_endpoint(
    req: Request, lead_id: int, body: LeadMergeRequest
):
    auth_session: "Session" = req.state.session
    env: "Environment" = req.app.state.env

    auth_session.check_system_admin()
    lead = await env.models.lead.get(lead_id)
    return await preview_lead_merge(lead.id, body.duplicate_lead_ids)


@router_private.post("/leads/{lead_id}/merge")
async def merge_leads_endpoint(
    req: Request, lead_id: int, body: LeadMergeRequest
):
    auth_session: "Session" = req.state.session
    env: "Environment" = req.app.state.env

    auth_session.check_system_admin()
    actor = auth_session.user_id.id
    lead = await env.models.lead.get(lead_id)
    return await lead.merge_duplicates(body.duplicate_lead_ids, actor)


@router_private.post("/leads/{lead_id}/create_sale")
async def create_sale_from_lead(
    req: Request, lead_id: int, funnel_id: int | None = None
):
    env: "Environment" = req.app.state.env
    lead = await env.models.lead.sudo().search_one(
        filter=[("id", "=", lead_id), ("active", "in", [True, False])]
    )
    if not lead:
        raise FaraException({"detail": "Lead not found", "status_code": 404})

    if lead.merged_into_id:
        lead = await env.models.lead.search_one(
            filter=[("id", "=", lead.merged_into_id.id)]
        )
        if not lead:
            raise FaraException(
                {"detail": "Primary lead not found", "status_code": 404}
            )

    sale_id = await lead.create_sale(funnel_id=funnel_id)
    return {"sale_id": sale_id}
