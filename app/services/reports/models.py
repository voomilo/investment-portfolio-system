from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.common.database import OutboxMixin
from app.services.reports.db import Base


class InvestmentReport(Base):
    __tablename__ = "investment_report"
    __table_args__ = (CheckConstraint("period_start <= period_end"),)
    report_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    portfolio_id: Mapped[UUID] = mapped_column(index=True)
    requested_by: Mapped[UUID] = mapped_column()
    period_start: Mapped[date] = mapped_column()
    period_end: Mapped[date] = mapped_column()
    generated_at: Mapped[datetime] = mapped_column()
    status: Mapped[str] = mapped_column(String(24))
    snapshot_json: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))


class OutboxEvent(OutboxMixin, Base):
    __tablename__ = "outbox_event"
