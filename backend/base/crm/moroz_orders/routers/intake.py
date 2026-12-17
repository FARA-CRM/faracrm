"""Enable or disable lead generation and native orders for one customer channel."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, PositiveInt

from backend.base.crm.auth_token.app import AuthTokenApp

router_private = APIRouter(prefix="/moroz-orders", tags=["Moroz intake"],
                           dependencies=[Depends(AuthTokenApp.verify_access)])


class IntakeMode(BaseModel, extra="forbid"):
    manual: bool
    operator_id: PositiveInt | None = None


@router_private.put("/channels/{channel_id}/intake-mode")
async def set_intake_mode(request: Request, channel_id: PositiveInt, body: IntakeMode):
    request.state.session.check_system_admin()
    env = request.app.state.env
    models = env.models
    async with env.apps.db.get_transaction() as db:
        await db.execute("SELECT id FROM moroz_channel WHERE id=%s FOR UPDATE", (channel_id,))
        channel = await models.moroz_channel.sudo().search_one(
            filter=[("id", "=", channel_id), ("active", "=", True)], fields=["connector_id"],
        )
        if not channel:
            raise HTTPException(404, "MOROZ_CHANNEL_NOT_FOUND")
        if body.operator_id is not None and not await models.user.sudo().search_one(
            filter=[("id", "=", body.operator_id), ("active", "=", True)], fields=["id"],
        ):
            raise HTTPException(422, "MOROZ_OPERATOR_NOT_FOUND")
        await models.chat_connector(id=channel.connector_id.id).sudo().update(
            models.chat_connector(lead_generation=not body.manual), fields=["lead_generation"],
        )
        await models.moroz_channel(id=channel_id).sudo().update(
            models.moroz_channel(manual_intake=body.manual, manual_operator_id=body.operator_id),
            fields=["manual_intake", "manual_operator_id"],
        )
    return {"channel_id": channel_id, "manual": body.manual, "operator_id": body.operator_id}
