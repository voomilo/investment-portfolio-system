from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CHAR, CheckConstraint, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.common.database import OutboxMixin
from app.services.funds.db import Base


class FundsOperation(Base):
    __tablename__ = "funds_operation"
    __table_args__ = (
        CheckConstraint("amount > 0"),
        CheckConstraint("operation_type IN ('DEPOSIT', 'WITHDRAW')"),
    )
    operation_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    portfolio_id: Mapped[UUID] = mapped_column(index=True)
    actor_user_id: Mapped[UUID] = mapped_column()
    operation_type: Mapped[str] = mapped_column(String(16))
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    currency: Mapped[str] = mapped_column(CHAR(3))
    status: Mapped[str] = mapped_column(String(24))
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True)
    occurred_at: Mapped[datetime] = mapped_column()


class OutboxEvent(OutboxMixin, Base):
    __tablename__ = "outbox_event"
