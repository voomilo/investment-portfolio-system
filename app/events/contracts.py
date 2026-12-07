"""Minimum typed payloads for the v1 Kafka contract; Decimal stays an exact string on the wire."""

from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class UserAuthenticated(BaseModel):
    user_id: UUID
    role: Literal["INVESTOR", "BROKER", "ADMIN"]


class AssetCreated(BaseModel):
    asset_id: UUID
    category_id: UUID
    current_price: Decimal = Field(ge=0, allow_inf_nan=False)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    status: Literal["ACTIVE", "INACTIVE"]
    price_version: int = Field(ge=1)


class AssetPriceChanged(BaseModel):
    asset_id: UUID
    old_price: Decimal = Field(ge=0, allow_inf_nan=False)
    new_price: Decimal = Field(gt=0, allow_inf_nan=False)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    price_version: int = Field(ge=1)


class PortfolioCreated(BaseModel):
    portfolio_id: UUID
    owner_user_id: UUID
    investor_id: UUID
    base_currency: str = Field(pattern=r"^[A-Z]{3}$")


class TradeRegistered(BaseModel):
    deal_id: UUID
    portfolio_id: UUID
    asset_id: UUID
    trade_type: Literal["BUY", "SELL"]
    quantity: Decimal = Field(gt=0, allow_inf_nan=False)
    price: Decimal = Field(gt=0, allow_inf_nan=False)
    amount: Decimal = Field(gt=0, allow_inf_nan=False)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class PositionChanged(BaseModel):
    portfolio_id: UUID
    asset_id: UUID
    quantity: Decimal = Field(ge=0, allow_inf_nan=False)
    avg_price: Decimal = Field(ge=0, allow_inf_nan=False)


class ValuationChanged(BaseModel):
    portfolio_id: UUID
    owner_user_id: UUID
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    old_value: Decimal | None = None
    new_value: Decimal = Field(ge=0, allow_inf_nan=False)
    old_return: Decimal | None = None
    new_return: Decimal | None


class FundsChanged(BaseModel):
    portfolio_id: UUID
    operation_id: UUID
    amount: Decimal = Field(gt=0, allow_inf_nan=False)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class ReportGenerated(BaseModel):
    portfolio_id: UUID
    report_id: UUID
    owner_user_id: UUID


PAYLOADS = {
    "UserAuthenticated": UserAuthenticated,
    "AssetCreated": AssetCreated,
    "AssetPriceChanged": AssetPriceChanged,
    "PortfolioCreated": PortfolioCreated,
    "TradeRegistered": TradeRegistered,
    "PositionChanged": PositionChanged,
    "PortfolioValueChanged": ValuationChanged,
    "PortfolioReturnChanged": ValuationChanged,
    "FundsDeposited": FundsChanged,
    "FundsWithdrawn": FundsChanged,
    "InvestmentReportGenerated": ReportGenerated,
    "ReportGenerated": ReportGenerated,
}
