from sqlalchemy import select

from app.common.repository import WriteRepository
from app.common.schemas import period_conditions
from app.services.funds.models import FundsOperation, OutboxEvent


class FundsRepository(WriteRepository):
    event_model = OutboxEvent

    def __init__(self, session):
        self.session = session

    def list(self, portfolio_id, period=None):
        stmt = select(FundsOperation).where(FundsOperation.portfolio_id == portfolio_id)

        stmt = stmt.where(*period_conditions(FundsOperation.occurred_at, period))
        return list(
            self.session.scalars(
                stmt.order_by(FundsOperation.occurred_at.desc(), FundsOperation.operation_id)
            )
        )

    def by_key(self, key):
        return self.session.scalar(select(FundsOperation).where(FundsOperation.idempotency_key == key))
