from __future__ import annotations

from datetime import date
from decimal import Decimal

import strawberry

from app.gateway.enums import (
    AssetSortField,
    AssetStatus,
    FundsOperationType,
    RegistrationRole,
    Role,
    SortDirection,
    TradeSortField,
    TradeType,
    UserStatus,
)
from app.gateway.scalars import Currency


@strawberry.input
class RegisterInput:
    name: str
    contact: str
    password: str
    role: RegistrationRole


@strawberry.input
class LoginInput:
    contact: str
    password: str


@strawberry.input
class CreatePortfolioInput:
    name: str
    base_currency: Currency


@strawberry.input
class AddAssetInput:
    category_id: strawberry.ID
    ticker: str | None = strawberry.UNSET
    name: str
    current_price: Decimal
    currency: Currency
    status: AssetStatus = AssetStatus.ACTIVE


@strawberry.input
class UpdateAssetPriceInput:
    asset_id: strawberry.ID
    new_price: Decimal


@strawberry.input
class AssetCategoryInput:
    id: strawberry.ID | None = strawberry.UNSET
    name: str
    description: str | None = strawberry.UNSET
    is_active: bool = True


@strawberry.input
class SetUserStatusInput:
    user_id: strawberry.ID
    status: UserStatus


@strawberry.input
class AssetFilterInput:
    category_id: strawberry.ID | None = strawberry.UNSET
    status: AssetStatus | None = strawberry.UNSET


@strawberry.input
class AssetSortInput:
    field: AssetSortField = AssetSortField.NAME
    direction: SortDirection = SortDirection.ASC


@strawberry.input
class TradeFilterInput:
    type: TradeType | None = strawberry.UNSET
    date_from: date | None = strawberry.UNSET
    date_to: date | None = strawberry.UNSET
    asset_id: strawberry.ID | None = strawberry.UNSET


@strawberry.input
class TradeSortInput:
    field: TradeSortField = TradeSortField.OCCURRED_AT
    direction: SortDirection = SortDirection.DESC


@strawberry.input
class TradeInput:
    portfolio_id: strawberry.ID
    asset_id: strawberry.ID
    quantity: Decimal
    operation_id: strawberry.ID


@strawberry.input
class FundsOperationInput:
    portfolio_id: strawberry.ID
    type: FundsOperationType
    amount: Decimal
    currency: Currency
    idempotency_key: str


@strawberry.input
class PeriodInput:
    from_: date = strawberry.field(name="from")
    to: date


@strawberry.input
class PageInput:
    limit: int = 20
    offset: int = 0


@strawberry.input
class GenerateReportInput:
    portfolio_id: strawberry.ID
    period: PeriodInput


@strawberry.input
class UserFilterInput:
    role: Role | None = strawberry.UNSET
    status: UserStatus | None = strawberry.UNSET
