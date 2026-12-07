from sqlalchemy import func, select

from app.common.repository import WriteRepository
from app.common.schemas import Period, period_conditions
from app.services.portfolio.models import OutboxEvent, Portfolio, PortfolioPosition, Trade


class PortfolioRepository(WriteRepository):
    event_model = OutboxEvent

    def __init__(self, session):
        self.session = session

    def get(self, portfolio_id):
        return self.session.get(Portfolio, portfolio_id)

    def list(self, investor_id=None, owner_user_id=None):
        stmt = select(Portfolio)
        if investor_id is not None:
            stmt = stmt.where(Portfolio.investor_id == investor_id)
        if owner_user_id is not None:
            stmt = stmt.where(Portfolio.owner_user_id == owner_user_id)
        return list(self.session.scalars(stmt.order_by(Portfolio.name, Portfolio.portfolio_id)))

    def positions(self, portfolio_id):
        return list(
            self.session.scalars(
                select(PortfolioPosition)
                .where(PortfolioPosition.portfolio_id == portfolio_id)
                .order_by(PortfolioPosition.asset_id)
            )
        )

    def trades(self, portfolio_id, filter, sort, page, broker_id=None):
        stmt = select(Trade).where(Trade.portfolio_id == portfolio_id)
        if broker_id:
            stmt = stmt.where(Trade.broker_id == broker_id)
        if filter.type:
            stmt = stmt.where(Trade.trade_type == filter.type)
        if filter.asset_id:
            stmt = stmt.where(Trade.asset_id == filter.asset_id)
        stmt = stmt.where(
            *period_conditions(Trade.occurred_at, Period(start=filter.date_from, end=filter.date_to))
        )
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery()))
        column = {
            "OCCURRED_AT": Trade.occurred_at,
            "QUANTITY": Trade.quantity,
            "DEAL_PRICE": Trade.deal_price,
            "AMOUNT": Trade.quantity * Trade.deal_price,
        }[sort.field]
        stmt = stmt.order_by(column.desc() if sort.direction == "DESC" else column.asc(), Trade.deal_id)
        return list(self.session.scalars(stmt.limit(page.limit).offset(page.offset))), total

    def completed_trades(self, portfolio_id):
        # No pagination: valuation must include the entire executed history.
        return list(
            self.session.scalars(
                select(Trade).where(Trade.portfolio_id == portfolio_id, Trade.status == "COMPLETED")
            )
        )

    def portfolio_currencies(self, portfolio_ids):
        return dict(
            self.session.execute(
                select(Portfolio.portfolio_id, Portfolio.base_currency).where(
                    Portfolio.portfolio_id.in_(portfolio_ids)
                )
            ).all()
        )

    def lock_portfolio(self, pid):
        return self.session.scalar(
            select(Portfolio)
            .where(Portfolio.portfolio_id == pid)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    def position(self, pid, aid):
        return self.session.scalar(
            select(PortfolioPosition)
            .where(PortfolioPosition.portfolio_id == pid, PortfolioPosition.asset_id == aid)
            .with_for_update()
        )

    def by_operation(self, operation_id):
        return self.session.scalar(select(Trade).where(Trade.operation_id == operation_id))

    def affected(self, asset_id):
        return list(
            self.session.scalars(
                select(Portfolio)
                .join(PortfolioPosition)
                .where(PortfolioPosition.asset_id == asset_id)
                .order_by(Portfolio.portfolio_id)
            )
        )
