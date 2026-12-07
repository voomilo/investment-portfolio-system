"""Service DTO -> GraphQL DTO conversion. No repositories or SQLAlchemy here."""

from datetime import timezone

from app.common.finance import position_value
from app.gateway import types as gql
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


def instant(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def identity(value):
    return strawberry_id(value) if value is not None else None


def strawberry_id(value):
    return str(value)


def user(dto):
    return gql.User(
        id=identity(dto.user_id),
        name=dto.name,
        role=Role(dto.role),
        status=UserStatus(dto.status),
        investor_id=identity(dto.investor_id),
        broker_id=identity(dto.broker_id),
    )


def asset(dto):
    return gql.Asset(
        id=identity(dto.asset_id),
        category=gql.AssetCategory(
            id=identity(dto.category.category_id),
            name=dto.category.name,
            description=dto.category.description,
            is_active=dto.category.is_active,
        ),
        ticker=dto.ticker,
        name=dto.name,
        current_price=dto.current_price,
        currency=dto.currency,
        status=AssetStatus(dto.status),
        price_version=dto.price_version,
        updated_at=instant(dto.updated_at),
    )


def portfolio(dto):
    return gql.Portfolio(
        id=identity(dto.portfolio_id),
        name=dto.name,
        base_currency=dto.base_currency,
        status=PortfolioStatus(dto.status),
        current_value=dto.current_value,
        current_return=dto.current_return,
        updated_at=instant(dto.updated_at),
    )


def position(dto, asset_dto):
    return gql.PortfolioPosition(
        id=identity(dto.position_id),
        asset=asset(asset_dto),
        quantity=dto.quantity,
        average_price=dto.avg_price,
        current_price=dto.last_price,
        current_value=position_value(dto.quantity, dto.last_price),
    )


def trade(dto, asset_dto):
    return gql.Trade(
        id=identity(dto.deal_id),
        asset=asset(asset_dto),
        type=TradeType(dto.trade_type),
        quantity=dto.quantity,
        deal_price=dto.deal_price,
        amount=position_value(dto.quantity, dto.deal_price),
        status=TradeStatus(dto.status),
        occurred_at=instant(dto.occurred_at),
    )


def page_info(result):
    return gql.PageInfo(
        limit=result.page.limit, offset=result.page.offset, has_next_page=result.has_next_page
    )


def report(dto):
    return gql.InvestmentReport(
        id=identity(dto.report_id),
        portfolio_id=identity(dto.portfolio_id),
        period=gql.ReportPeriod(from_=dto.period_start, to=dto.period_end),
        generated_at=instant(dto.generated_at),
        status=ReportStatus(dto.status),
        snapshot=dto.snapshot_json,
    )


def analytics(dto):
    return gql.PortfolioAnalytics(
        **dto.model_dump(exclude={"allocation", "updated_at"}),
        allocation=[
            gql.AllocationItem(
                **{**a.model_dump(), "asset_id": identity(a.asset_id), "category_id": identity(a.category_id)}
            )
            for a in dto.allocation
        ],
        updated_at=instant(dto.updated_at),
    )


def notification(dto):
    return gql.Notification(
        id=identity(dto.notification_id),
        type=dto.type,
        text=dto.text,
        status=NotificationStatus(dto.status),
        object_type=dto.object_type,
        object_id=identity(dto.object_id),
        created_at=instant(dto.created_at),
        read_at=instant(dto.read_at) if dto.read_at else None,
    )


def operation(dto):
    return gql.FundsOperation(
        id=identity(dto.operation_id),
        type=FundsOperationType(dto.operation_type),
        amount=dto.amount,
        currency=dto.currency,
        status=FundsOperationStatus(dto.status),
        occurred_at=instant(dto.occurred_at),
    )
