from decimal import Decimal, localcontext

from app.common.errors import DomainValidationError, NotFoundError
from app.common.finance import calculate_valuation, position_value, same_currency
from app.contracts.portfolio_client import PortfolioClient
from app.services.analytics.schemas import AllocationDTO, AnalyticsDTO


class AnalyticsService:
    def __init__(self, repository, portfolio: PortfolioClient):
        self.repository = repository
        self.portfolio = portfolio

    def get_portfolio_analytics(self, portfolio_id, actor, period=None):
        access = self.portfolio.validate_portfolio_access(portfolio_id, actor)
        snapshot = self.repository.snapshot(portfolio_id)
        if not snapshot:
            raise NotFoundError("Для портфеля нет аналитического снимка")
        same_currency(snapshot.base_currency, access.base_currency)
        positions = self.repository.positions(portfolio_id)
        assets = self.repository.assets([p.asset_id for p in positions])
        values = []
        for p in positions:
            asset = assets.get(p.asset_id)
            if asset is None:
                raise DomainValidationError("В X отсутствует проекция актива для позиции")
            same_currency(asset.currency, snapshot.base_currency)
            values.append((p, asset, position_value(p.quantity, asset.current_price)))
        total = sum((value for _, _, value in values), Decimal(0))
        allocation = []
        if total:
            with localcontext() as ctx:
                ctx.prec = 64
                allocation = [
                    AllocationDTO(
                        asset_id=p.asset_id,
                        category_id=a.category_id,
                        currency=a.currency,
                        quantity=p.quantity,
                        current_price=a.current_price,
                        current_value=v,
                        weight=v / total,
                    )
                    for p, a, v in values
                    if p.quantity > 0
                ]
        # Financial base always covers all known executed facts, not just selected period.
        trades = self.repository.trade_facts(portfolio_id, None)
        funds = self.repository.funds_facts(portfolio_id, None)
        for fact in funds:
            same_currency(fact.currency, snapshot.base_currency)
        valuation = calculate_valuation(
            total,
            sum((t.amount for t in trades if t.trade_type == "BUY"), Decimal(0)),
            sum((t.amount for t in trades if t.trade_type == "SELL"), Decimal(0)),
            sum((f.amount for f in funds if f.operation_type == "DEPOSIT"), Decimal(0)),
            sum((f.amount for f in funds if f.operation_type == "WITHDRAW"), Decimal(0)),
        )
        period_trades = [t for t in trades if period is None or period.contains(t.occurred_at)]
        period_funds = [f for f in funds if period is None or period.contains(f.occurred_at)]
        updated = max(
            [snapshot.recorded_at]
            + [a.updated_at for a in assets.values()]
            + [p.updated_at for p in positions]
            + [t.occurred_at for t in trades]
            + [f.occurred_at for f in funds]
        )
        return AnalyticsDTO(
            **valuation.model_dump(),
            trade_volume=sum((t.amount for t in period_trades), Decimal(0)),
            net_funds_flow=sum(
                (f.amount if f.operation_type == "DEPOSIT" else -f.amount for f in period_funds), Decimal(0)
            ),
            allocation=allocation,
            updated_at=updated,
        )

    def sync_asset(self, data):
        self.repository.sync_asset(data)

    def sync_portfolio(self, data):
        self.repository.sync_portfolio(data)

    def record_activity(self, event):
        if event.event_type == "UserAuthenticated":
            self.repository.record_activity(event)
