from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import strawberry
from strawberry.scalars import JSON

from app.gateway.enums import (
    AssetStatus,
    FundsOperationStatus,
    FundsOperationType,
    NotificationStatus,
    PortfolioStatus,
    ReportStatus,
    Role,
    TradeStatus,
    TradeType,
    UserStatus,
)
from app.gateway.scalars import Currency, Long


@strawberry.type
class User:
    id: strawberry.ID
    name: str
    role: Role
    status: UserStatus
    investor_id: strawberry.ID | None
    broker_id: strawberry.ID | None


@strawberry.type
class AuthPayload:
    session_token: str
    user: User


@strawberry.type
class AssetCategory:
    id: strawberry.ID
    name: str
    description: str | None
    is_active: bool


@strawberry.type
class Asset:
    id: strawberry.ID
    category: AssetCategory
    ticker: str | None
    name: str
    current_price: Decimal
    currency: Currency
    status: AssetStatus
    price_version: Long
    updated_at: datetime


@strawberry.type
class Portfolio:
    id: strawberry.ID
    name: str
    base_currency: Currency
    status: PortfolioStatus
    current_value: Decimal
    current_return: Decimal | None
    updated_at: datetime


@strawberry.type
class PortfolioPosition:
    id: strawberry.ID
    asset: Asset
    quantity: Decimal
    average_price: Decimal
    current_price: Decimal
    current_value: Decimal


@strawberry.type
class Trade:
    id: strawberry.ID
    asset: Asset
    type: TradeType
    quantity: Decimal
    deal_price: Decimal
    amount: Decimal
    status: TradeStatus
    occurred_at: datetime


@strawberry.type
class TradeResult:
    trade: Trade
    position: PortfolioPosition
    portfolio: Portfolio


@strawberry.type
class FundsOperation:
    id: strawberry.ID
    type: FundsOperationType
    amount: Decimal
    currency: Currency
    status: FundsOperationStatus
    occurred_at: datetime


@strawberry.type
class AllocationItem:
    asset_id: strawberry.ID
    category_id: strawberry.ID
    currency: Currency
    quantity: Decimal
    current_price: Decimal
    current_value: Decimal
    weight: Decimal


@strawberry.type
class PortfolioAnalytics:
    current_value: Decimal
    return_rate: Decimal | None
    trade_volume: Decimal
    net_funds_flow: Decimal
    investment_base: Decimal
    cash_balance: Decimal
    net_asset_value: Decimal
    financial_result: Decimal
    allocation: list[AllocationItem]
    updated_at: datetime


@strawberry.type
class ReportPeriod:
    from_: date = strawberry.field(name="from")
    to: date


@strawberry.type
class InvestmentReport:
    id: strawberry.ID
    portfolio_id: strawberry.ID
    period: ReportPeriod
    generated_at: datetime
    status: ReportStatus
    snapshot: JSON


@strawberry.type
class Notification:
    id: strawberry.ID
    type: str
    text: str
    status: NotificationStatus
    object_type: str | None
    object_id: strawberry.ID | None
    created_at: datetime
    read_at: datetime | None


@strawberry.type
class PortfolioDetails:
    portfolio: Portfolio
    positions: list[PortfolioPosition]
    analytics: PortfolioAnalytics
    reports: list[InvestmentReport]


@strawberry.type
class PageInfo:
    limit: int
    offset: int
    has_next_page: bool


@strawberry.type
class AssetConnection:
    nodes: list[Asset]
    total_count: int
    page_info: PageInfo


@strawberry.type
class TradeConnection:
    nodes: list[Trade]
    total_count: int
    page_info: PageInfo
