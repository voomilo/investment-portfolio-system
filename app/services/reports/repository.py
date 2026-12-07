from sqlalchemy import select

from app.common.repository import WriteRepository
from app.services.reports.models import InvestmentReport, OutboxEvent


class ReportsRepository(WriteRepository):
    event_model = OutboxEvent

    def __init__(self, session):
        self.session = session

    def list(self, portfolio_id, period=None):
        stmt = select(InvestmentReport).where(InvestmentReport.portfolio_id == portfolio_id)
        return list(
            self.session.scalars(
                stmt.order_by(InvestmentReport.generated_at.desc(), InvestmentReport.report_id)
            )
        )
