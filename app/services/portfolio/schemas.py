from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import model_validator

from app.common.commands import Command, CurrencyCode, Name, Quantity
from app.common.schemas import DTO, Period


class PortfolioDTO(DTO):
    portfolio_id: UUID
    investor_id: UUID
    owner_user_id: UUID
    name: str
    base_currency: str
    status: str
    current_value: Decimal
    current_return: Decimal | None
    valuation_version: int
    updated_at: datetime


class PositionDTO(DTO):
    position_id: UUID
    portfolio_id: UUID
    asset_id: UUID
    quantity: Decimal
    avg_price: Decimal
    last_price: Decimal
    last_price_version: int
    updated_at: datetime


class TradeDTO(DTO):
    deal_id: UUID
    portfolio_id: UUID
    asset_id: UUID
    trade_type: str
    quantity: Decimal
    deal_price: Decimal
    currency: str
    broker_id: UUID | None
    status: str
    occurred_at: datetime


class TradeFilter(DTO):
    type: Literal["BUY", "SELL"] | None = None
    asset_id: UUID | None = None
    date_from: date | None = None
    date_to: date | None = None

    @model_validator(mode="after")
    def ordered(self):
        Period(start=self.date_from, end=self.date_to)
        return self


class TradeSort(DTO):
    field: Literal["OCCURRED_AT", "QUANTITY", "DEAL_PRICE", "AMOUNT"] = "OCCURRED_AT"
    direction: Literal["ASC", "DESC"] = "DESC"


class PortfolioAccess(DTO):
    allowed: bool = True
    investor_id: UUID
    owner_user_id: UUID
    base_currency: str
    portfolio_status: str


class CreatePortfolioCommand(Command):
    name: Name
    base_currency: CurrencyCode


class TradeCommand(Command):
    portfolio_id: UUID
    asset_id: UUID
    quantity: Quantity
    operation_id: UUID


class TradeResultDTO(DTO):
    trade: TradeDTO
    position: PositionDTO
    portfolio: PortfolioDTO


class TradingSummary(DTO):
    purchases: Decimal
    sales: Decimal


class PortfolioSnapshot(DTO):
    portfolio: PortfolioDTO
    positions: list[PositionDTO]
    trades: list[TradeDTO]
