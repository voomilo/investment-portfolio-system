"""Business commands through real gRPC transport interfaces, without database access.

Source services commit locally together with their outbox. Projection failures are
logged and repairable; they never pretend to roll back a committed source write.
"""

from app.common.enums import Role
from app.common.finance import position_value
from app.common.schemas import Page
from app.services.analytics.schemas import (
    AssetProjection,
    PortfolioProjection,
    ProjectedFunds,
    ProjectedPosition,
    ProjectedTrade,
)


class Commands:
    def __init__(self, clients):
        self.clients = clients

    def _sync_asset(self, asset):
        self.clients.analytics.sync_asset(
            AssetProjection(
                **asset.model_dump(exclude={"category", "ticker", "name"}),
                category_id=asset.category.category_id,
            )
        )

    def sync_portfolio(self, portfolio_id, actor):
        snapshot = self.clients.portfolio.get_snapshot(portfolio_id, actor)
        p = snapshot.portfolio
        for asset in self.clients.catalog.get_assets([item.asset_id for item in snapshot.positions]):
            self._sync_asset(asset)
        funds = self.clients.funds.list_operations(portfolio_id, actor)
        projection = PortfolioProjection(
            portfolio_id=portfolio_id,
            base_currency=p.base_currency,
            current_value=p.current_value,
            return_rate=p.current_return,
            source_version=p.valuation_version,
            recorded_at=p.updated_at,
            positions=[ProjectedPosition(**item.model_dump()) for item in snapshot.positions],
            trades=[
                ProjectedTrade(**item.model_dump(), amount=position_value(item.quantity, item.deal_price))
                for item in snapshot.trades
            ],
            funds=[ProjectedFunds(**item.model_dump()) for item in funds if item.status == "COMPLETED"],
        )
        self.clients.analytics.sync_portfolio(projection)

    def register(self, data):
        return self.clients.accounts.register(data)

    def login(self, data):
        return self.clients.accounts.login(data)

    def create_portfolio(self, data, actor):
        return self.clients.portfolio.create_portfolio(data, actor)

    def add_asset(self, data, actor):
        return self.clients.catalog.add_asset(data, actor)

    def update_price(self, data, actor):
        return self.clients.catalog.update_price(data, actor)

    def trade(self, kind, data, actor):
        return self.clients.portfolio.trade(kind, data, actor)

    def register_operation(self, data, actor):
        return self.clients.funds.register_operation(data, actor)

    def generate_report(self, portfolio_id, period, actor):
        return self.clients.reports.generate_report(portfolio_id, period, actor)

    def sync_activity(self, user_id):
        for event in self.clients.accounts.outbox_events(user_id):
            self.clients.analytics.record_activity(event)

    def deliver_report(self, report_id):
        # Explicit recovery compatibility for historical saved reports; normal delivery is Kafka.
        for event in self.clients.reports.outbox_events(report_id):
            self.clients.notifications.receive(event)

    def rebuild(self, actor):
        # Administrative repair or owner-scoped recovery. All methods still enforce access.
        users = (
            self.clients.accounts.list_users(actor)
            if actor.role == Role.ADMIN
            else [self.clients.accounts.get_me(actor)]
        )
        for user in users:
            self.sync_activity(user.user_id)
        page = Page(limit=100)
        while True:
            assets = self.clients.catalog.list_assets(page=page)
            for asset in assets.items:
                self._sync_asset(asset)
            if not assets.has_next_page:
                break
            page = Page(limit=page.limit, offset=page.offset + page.limit)
        portfolios = self.clients.portfolio.list_portfolios(actor)
        for p in portfolios:
            self.clients.portfolio.refresh_valuation(p.portfolio_id, actor)
            self.sync_portfolio(p.portfolio_id, actor)
            for report in self.clients.reports.list_reports(p.portfolio_id, actor):
                self.deliver_report(report.report_id)
        return len(portfolios)
