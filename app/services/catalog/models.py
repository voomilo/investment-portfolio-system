from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CHAR, BigInteger, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.common.database import OutboxMixin, utcnow
from app.services.catalog.db import Base


class AssetCategory(Base):
    __tablename__ = "asset_category"
    category_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(default=True)


class Asset(Base):
    __tablename__ = "asset"
    asset_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    category_id: Mapped[UUID] = mapped_column(ForeignKey("asset_category.category_id"))
    ticker: Mapped[str | None] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))
    current_price: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    currency: Mapped[str] = mapped_column(CHAR(3))
    status: Mapped[str] = mapped_column(String(24))
    price_version: Mapped[int] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class OutboxEvent(OutboxMixin, Base):
    __tablename__ = "outbox_event"
