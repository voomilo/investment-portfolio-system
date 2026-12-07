from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.common.commands import Command, CurrencyCode, InitialPrice, Price
from app.common.schemas import DTO


class CategoryDTO(DTO):
    category_id: UUID
    name: str
    description: str | None
    is_active: bool


class AssetDTO(DTO):
    asset_id: UUID
    category: CategoryDTO
    ticker: str | None
    name: str
    current_price: Decimal
    currency: str
    status: str
    price_version: int
    updated_at: datetime


class AssetFilter(DTO):
    category_id: UUID | None = None
    status: Literal["ACTIVE", "INACTIVE"] | None = None


class AssetSort(DTO):
    field: Literal["NAME", "TICKER", "CURRENT_PRICE", "UPDATED_AT"] = "NAME"
    direction: Literal["ASC", "DESC"] = "ASC"


class AddAssetCommand(Command):
    category_id: UUID
    ticker: str | None = Field(default=None, max_length=32)
    name: str = Field(min_length=1, max_length=160)
    current_price: InitialPrice
    currency: CurrencyCode
    status: Literal["ACTIVE", "INACTIVE"] = "ACTIVE"


class UpdatePriceCommand(Command):
    asset_id: UUID
    new_price: Price


class CategoryCommand(Command):
    id: UUID | None = None
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None
    is_active: bool = True
