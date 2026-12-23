from decimal import Decimal
from typing import TYPE_CHECKING

from backend.base.crm.sales.models.sale import Sale
from backend.base.system.core.enviroment import env
from backend.base.system.core.extensions import extend

if TYPE_CHECKING:
    from backend.base.crm.payment.models.payment import Payment

    _Base = Sale
else:
    _Base = object


@extend(Sale)
class SalePaymentMixin(_Base):
    async def on_payment_paid(self, payment: "Payment") -> None:
        # The payment webhook or manual confirmation keeps this transaction
        # open. Lock the order so concurrent credits increment the same balance.
        async with env.apps.db.get_transaction() as session:
            await session.execute(
                "SELECT id FROM sales WHERE id = %s FOR UPDATE",
                (self.id,),
                cursor="void",
            )
            sale = await env.models.sale.get(
                self.id, fields=["id", "amount_paid"]
            )
            total = Decimal(str(sale.amount_paid or 0)) + Decimal(
                str(payment.amount)
            )
            await sale.update(
                env.models.sale(amount_paid=total), session=session
            )
