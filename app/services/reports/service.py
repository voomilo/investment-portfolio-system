from app.common.database import utcnow
from app.common.errors import DomainValidationError, PreconditionError
from app.common.finance import calculate_valuation
from app.contracts.analytics_client import AnalyticsClient
from app.contracts.funds_client import FundsClient
from app.contracts.portfolio_client import PortfolioClient
from app.services.reports.models import InvestmentReport
from app.services.reports.schemas import ReportDTO


class ReportsService:
    def __init__(
        self,
        repository,
        portfolio: PortfolioClient,
        funds: FundsClient | None = None,
        analytics: AnalyticsClient | None = None,
    ):
        self.repository = repository
        self.portfolio = portfolio
        self.funds = funds
        self.analytics = analytics

    def list_reports(self, portfolio_id, actor):
        self.portfolio.validate_portfolio_access(portfolio_id, actor)
        return [ReportDTO.model_validate(row) for row in self.repository.list(portfolio_id)]

    def generate_report(self, portfolio_id, period, actor):
        if not period or period.start is None or period.end is None:
            raise DomainValidationError("Требуются обе даты периода")
        portfolio = self.portfolio.get_portfolio(portfolio_id, actor)
        funds = self.funds.get_funds_summary(portfolio_id, actor, period)
        analytics = self.analytics.get_portfolio_analytics(portfolio_id, actor, period)
        full_funds = self.funds.get_funds_summary(portfolio_id, actor)
        trades = self.portfolio.get_trading_summary(portfolio_id, actor)
        expected = calculate_valuation(
            portfolio.current_value,
            trades.purchases,
            trades.sales,
            full_funds.deposits,
            full_funds.withdrawals,
        )
        if any(getattr(analytics, key) != value for key, value in expected.model_dump().items()):
            raise PreconditionError("Аналитическая проекция устарела; повторите синхронизацию")
        snapshot = {
            "portfolio": portfolio.model_dump(mode="json"),
            "funds": funds.model_dump(mode="json"),
            "analytics": analytics.model_dump(mode="json"),
            "period": period.model_dump(mode="json"),
        }
        with self.repository.atomic():
            row = self.repository.add(
                InvestmentReport(
                    portfolio_id=portfolio_id,
                    requested_by=actor.user_id,
                    period_start=period.start,
                    period_end=period.end,
                    generated_at=utcnow(),
                    status="READY",
                    snapshot_json=snapshot,
                )
            )
            self.repository.emit(
                "InvestmentReportGenerated",
                row.report_id,
                1,
                {
                    "report_id": row.report_id,
                    "portfolio_id": portfolio_id,
                    "owner_user_id": portfolio.owner_user_id,
                },
            )
            result = ReportDTO.model_validate(row)
        return result

    def outbox_events(self, aggregate_id):
        return self.repository.outbox_events(aggregate_id)
