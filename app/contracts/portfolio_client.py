from typing import Protocol
from uuid import UUID

from app.common.events import EventDTO
from app.common.schemas import AuthContext, Page, PageResult
from app.services.portfolio.schemas import (
    CreatePortfolioCommand,
    PortfolioAccess,
    PortfolioDTO,
    PortfolioSnapshot,
    PositionDTO,
    TradeCommand,
    TradeDTO,
    TradeFilter,
    TradeResultDTO,
    TradeSort,
    TradingSummary,
)


class PortfolioClient(Protocol):
    def validate_portfolio_access(self, portfolio_id: UUID, actor: AuthContext) -> PortfolioAccess: ...

    def get_portfolio(self, portfolio_id: UUID, actor: AuthContext) -> PortfolioDTO: ...

    def list_portfolios(self, actor: AuthContext) -> list[PortfolioDTO]: ...

    def get_positions(self, portfolio_id: UUID, actor: AuthContext) -> list[PositionDTO]: ...

    def list_trades(
        self,
        portfolio_id: UUID,
        actor: AuthContext,
        filter: TradeFilter | None = None,
        sort: TradeSort | None = None,
        page: Page | None = None,
    ) -> PageResult[TradeDTO]: ...

    def resolve_portfolio_currencies(self, portfolio_ids: list[UUID]) -> dict[UUID, str]: ...

    def create_portfolio(self, data: CreatePortfolioCommand, actor: AuthContext) -> PortfolioDTO: ...

    def trade(self, kind: str, data: TradeCommand, actor: AuthContext) -> TradeResultDTO: ...

    def get_trading_summary(self, portfolio_id: UUID, actor: AuthContext) -> TradingSummary: ...

    def get_snapshot(self, portfolio_id: UUID, actor: AuthContext) -> PortfolioSnapshot: ...

    def refresh_valuation(self, portfolio_id: UUID, actor: AuthContext) -> PortfolioSnapshot: ...

    def refresh_for_asset(self, asset_id: UUID) -> list[PortfolioSnapshot]: ...

    def outbox_events(self, aggregate_id: UUID) -> list[EventDTO]: ...
