from backend.base.crm.payment.models.payment import Payment
from backend.base.system.core.extensions import extend
from backend.base.system.dotorm.dotorm.fields import Text


@extend(Payment)
class SbpPaymentMixin:
    sbp_qr: str | None = Text(
        role_read="system_admin",
        description="Validated PNG of the static SBP QR",
    )
