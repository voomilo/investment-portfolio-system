from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CHAR, BigInteger, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.services.analytics.db import Base


class UserActivityFact(Base):
    __tablename__ = "user_activity_fact"
    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column()
    role: Mapped[str] = mapped_column(String(32))
    occurred_at: Mapped[datetime] = mapped_column()


class AssetDimension(Base):
    __tablename__ = "asset_dimension"
    asset_id: Mapped[UUID] = mapped_column(primary_key=True)
    category_id: Mapped[UUID] = mapped_column()
    currency: Mapped[str] = mapped_column(CHAR(3))
    status: Mapped[str] = mapped_column(String(24))
    current_price: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    price_version: Mapped[int] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = mapped_column()


class PositionProjection(Base):
    __tablename__ = "position_projection"
    portfolio_id: Mapped[UUID] = mapped_column(primary_key=True)
    asset_id: Mapped[UUID] = mapped_column(primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    avg_price: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    source_version: Mapped[int] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = mapped_column()


class TradeFact(Base):
    __tablename__ = "trade_fact"
    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    deal_id: Mapped[UUID] = mapped_column(unique=True)
    portfolio_id: Mapped[UUID] = mapped_column()
    asset_id: Mapped[UUID] = mapped_column()
    trade_type: Mapped[str] = mapped_column(String(8))
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    occurred_at: Mapped[datetime] = mapped_column()


class FundsFact(Base):
    __tablename__ = "funds_fact"
    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    operation_id: Mapped[UUID] = mapped_column(unique=True)
    portfolio_id: Mapped[UUID] = mapped_column()
    operation_type: Mapped[str] = mapped_column(String(16))
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    currency: Mapped[str] = mapped_column(CHAR(3))
    occurred_at: Mapped[datetime] = mapped_column()


class PortfolioMetricSnapshot(Base):
    __tablename__ = "portfolio_metric_snapshot"
    __table_args__ = (
        UniqueConstraint("portfolio_id", "source_version", name="uq_snapshot_portfolio_version"),
    )
    snapshot_id: Mapped[UUID] = mapped_column(primary_key=True)
    portfolio_id: Mapped[UUID] = mapped_column(index=True)
    base_currency: Mapped[str] = mapped_column(CHAR(3))
    current_value: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    return_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    source_version: Mapped[int] = mapped_column(BigInteger)
    recorded_at: Mapped[datetime] = mapped_column()
