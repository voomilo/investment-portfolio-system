from datetime import date, datetime
from uuid import UUID

from app.common.schemas import DTO


class ReportDTO(DTO):
    report_id: UUID
    portfolio_id: UUID
    period_start: date
    period_end: date
    generated_at: datetime
    status: str
    snapshot_json: dict
