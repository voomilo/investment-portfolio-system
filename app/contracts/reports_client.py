from typing import Protocol
from uuid import UUID

from app.common.events import EventDTO
from app.common.schemas import AuthContext, Period
from app.services.reports.schemas import ReportDTO


class ReportsClient(Protocol):
    def list_reports(self, portfolio_id: UUID, actor: AuthContext) -> list[ReportDTO]: ...

    def generate_report(self, portfolio_id: UUID, period: Period, actor: AuthContext) -> ReportDTO: ...

    def outbox_events(self, aggregate_id: UUID) -> list[EventDTO]: ...
