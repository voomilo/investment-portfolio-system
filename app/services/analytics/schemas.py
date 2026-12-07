from datetime import datetime
from decimal import Decimal
from uuid import UUID

from app.common.schemas import DTO


class AllocationDTO(DTO):
    asset_id: UUID
    category_id: UUID
    currency: str
    quantity: Decimal
    current_price: Decimal
    current_value: Decimal
    weight: Decimal


class AnalyticsDTO(DTO):
    current_value: Decimal
    return_rate: Decimal | None
    trade_volume: Decimal
    net_funds_flow: Decimal
    investment_base: Decimal
    cash_balance: Decimal
    net_asset_value: Decimal
    financial_result: Decimal
    allocation: list[AllocationDTO]
    updated_at: datetime


class AssetProjection(DTO):
    asset_id: UUID
    category_id: UUID
    currency: str
    status: str
    current_price: Decimal
    price_version: int
    updated_at: datetime


class ProjectedPosition(DTO):
    asset_id: UUID
    quantity: Decimal
    avg_price: Decimal
    updated_at: datetime


class ProjectedTrade(DTO):
    deal_id: UUID
    asset_id: UUID
    trade_type: str
    amount: Decimal
    occurred_at: datetime


class ProjectedFunds(DTO):
    operation_id: UUID
    operation_type: str
    amount: Decimal
    currency: str
    occurred_at: datetime


class PortfolioProjection(DTO):
    portfolio_id: UUID
    base_currency: str
    current_value: Decimal
    return_rate: Decimal | None
    source_version: int
    recorded_at: datetime
    positions: list[ProjectedPosition]
    trades: list[ProjectedTrade]
    funds: list[ProjectedFunds]
