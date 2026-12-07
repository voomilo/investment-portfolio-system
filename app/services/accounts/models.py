from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.common.database import OutboxMixin, utcnow
from app.services.accounts.db import Base


class Role(Base):
    __tablename__ = "role"
    role_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(64))


class User(Base):
    __tablename__ = "app_user"
    user_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    role_id: Mapped[int] = mapped_column(ForeignKey("role.role_id"))
    name: Mapped[str] = mapped_column(String(120))
    contact: Mapped[str] = mapped_column(String(160), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class InvestorProfile(Base):
    __tablename__ = "investor_profile"
    investor_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("app_user.user_id"), unique=True)


class BrokerProfile(Base):
    __tablename__ = "broker_profile"
    broker_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("app_user.user_id"), unique=True)
    status: Mapped[str] = mapped_column(String(24))


class UserSession(Base):
    __tablename__ = "user_session"
    session_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("app_user.user_id"))
    token_hash: Mapped[str] = mapped_column(String(255), unique=True)
    expires_at: Mapped[datetime] = mapped_column()
    revoked_at: Mapped[datetime | None] = mapped_column()


class OutboxEvent(OutboxMixin, Base):
    __tablename__ = "outbox_event"
