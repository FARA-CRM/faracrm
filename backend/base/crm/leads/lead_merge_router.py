"""HTTP entry points for the Lead merge action."""

from fastapi import Request

from backend.base.crm.leads.lead_merge import (
    LeadMergeRequest,
    LeadMergeSelection,
    preview_lead_merge,
    require_admin,
)


async def preview(request: Request, lead_id: int, body: LeadMergeSelection):
    require_admin(request)
    env = request.app.state.env
    lead = await env.models.lead.get(lead_id)
    return await preview_lead_merge(env.apps.db, lead.id, body.duplicate_lead_ids)


async def merge(request: Request, lead_id: int, body: LeadMergeRequest):
    actor = require_admin(request)
    lead = await request.app.state.env.models.lead.get(lead_id)
    return await lead.merge_duplicates(body.duplicate_lead_ids, actor, revision=body.revision)
