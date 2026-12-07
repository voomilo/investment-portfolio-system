"""Public enum values follow the revised LR2 SDL."""

from enum import StrEnum

import strawberry

from app.common.enums import Role

strawberry.enum(Role)


@strawberry.enum
class RegistrationRole(StrEnum):
    INVESTOR = "INVESTOR"
    BROKER = "BROKER"


@strawberry.enum
class UserStatus(StrEnum):
    ACTIVE = "ACTIVE"
    BLOCKED = "BLOCKED"


@strawberry.enum
class AssetStatus(StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


@strawberry.enum
class PortfolioStatus(StrEnum):
    ACTIVE = "ACTIVE"
    CLOSED = "CLOSED"


@strawberry.enum
class TradeType(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


@strawberry.enum
class TradeStatus(StrEnum):
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"


@strawberry.enum
class FundsOperationType(StrEnum):
    DEPOSIT = "DEPOSIT"
    WITHDRAW = "WITHDRAW"


@strawberry.enum
class FundsOperationStatus(StrEnum):
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"


@strawberry.enum
class ReportStatus(StrEnum):
    READY = "READY"
    FAILED = "FAILED"


@strawberry.enum
class NotificationStatus(StrEnum):
    UNREAD = "UNREAD"
    READ = "READ"


@strawberry.enum
class SortDirection(StrEnum):
    ASC = "ASC"
    DESC = "DESC"


@strawberry.enum
class AssetSortField(StrEnum):
    NAME = "NAME"
    TICKER = "TICKER"
    CURRENT_PRICE = "CURRENT_PRICE"
    UPDATED_AT = "UPDATED_AT"


@strawberry.enum
class TradeSortField(StrEnum):
    OCCURRED_AT = "OCCURRED_AT"
    QUANTITY = "QUANTITY"
    DEAL_PRICE = "DEAL_PRICE"
    AMOUNT = "AMOUNT"
