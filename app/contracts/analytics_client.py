from typing import Protocol
from uuid import UUID

from app.common.events import EventDTO
from app.common.schemas import AuthContext, Period
from app.services.analytics.schemas import AnalyticsDTO, AssetProjection, PortfolioProjection


class AnalyticsClient(Protocol):
    def get_portfolio_analytics(
        self, portfolio_id: UUID, actor: AuthContext, period: Period | None = None
    ) -> AnalyticsDTO: ...

    def sync_asset(self, data: AssetProjection) -> None: ...

    def sync_portfolio(self, data: PortfolioProjection) -> None: ...

    def record_activity(self, event: EventDTO) -> None: ...
