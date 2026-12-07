from datetime import date, datetime, time
from typing import Generic, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.common.enums import Role


class DTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class AuthContext(DTO):
    user_id: UUID
    role: Role
    status: str
    investor_id: UUID | None = None
    broker_id: UUID | None = None


class Page(DTO):
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class Period(DTO):
    start: date | None = None
    end: date | None = None

    @model_validator(mode="after")
    def ordered(self):
        if self.start and self.end and self.start > self.end:
            raise ValueError("Начало периода позже окончания")
        return self

    def contains(self, value: datetime) -> bool:
        return (self.start is None or value.date() >= self.start) and (
            self.end is None or value.date() <= self.end
        )


def period_conditions(column, period):
    conditions = []
    if period and period.start:
        conditions.append(column >= datetime.combine(period.start, time.min))
    if period and period.end:
        conditions.append(column <= datetime.combine(period.end, time.max))
    return conditions


T = TypeVar("T")


class PageResult(DTO, Generic[T]):
    items: list[T]
    total_count: int
    page: Page

    @property
    def has_next_page(self) -> bool:
        return self.page.offset + len(self.items) < self.total_count
