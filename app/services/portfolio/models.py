from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CHAR, BigInteger, CheckConstraint, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.common.database import OutboxMixin, utcnow
from app.services.portfolio.db import Base


class Portfolio(Base):
    __tablename__ = "portfolio"
    portfolio_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    investor_id: Mapped[UUID] = mapped_column(index=True)
    owner_user_id: Mapped[UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(120))
    base_currency: Mapped[str] = mapped_column(CHAR(3))
    status: Mapped[str] = mapped_column(String(24))
    current_value: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    current_return: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    valuation_version: Mapped[int] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class PortfolioPosition(Base):
    __tablename__ = "portfolio_position"
    __table_args__ = (UniqueConstraint("portfolio_id", "asset_id"), CheckConstraint("quantity >= 0"))
    position_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    portfolio_id: Mapped[UUID] = mapped_column(ForeignKey("portfolio.portfolio_id"))
    asset_id: Mapped[UUID] = mapped_column()
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    avg_price: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    last_price: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    last_price_version: Mapped[int] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class Trade(Base):
    __tablename__ = "trade"
    __table_args__ = (CheckConstraint("quantity > 0"), CheckConstraint("trade_type IN ('BUY', 'SELL')"))
    deal_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    portfolio_id: Mapped[UUID] = mapped_column(ForeignKey("portfolio.portfolio_id"))
    asset_id: Mapped[UUID] = mapped_column()
    trade_type: Mapped[str] = mapped_column(String(8))
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    deal_price: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    currency: Mapped[str] = mapped_column(CHAR(3))
    broker_id: Mapped[UUID | None] = mapped_column()
    status: Mapped[str] = mapped_column(String(24))
    operation_id: Mapped[UUID] = mapped_column(unique=True)
    occurred_at: Mapped[datetime] = mapped_column()


class OutboxEvent(OutboxMixin, Base):
    __tablename__ = "outbox_event"
