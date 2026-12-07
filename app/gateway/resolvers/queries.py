import inspect
import logging
import time
from dataclasses import asdict
from enum import Enum
from functools import wraps
from uuid import UUID

import strawberry
from graphql import GraphQLError
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from strawberry.types import Info

from app.common.errors import DomainError, DomainValidationError, NotFoundError
from app.common.observability import trace_id
from app.common.schemas import Page, Period
from app.gateway import inputs
from app.gateway import types as gql
from app.gateway.authorization import authorize
from app.gateway.resolvers import mapping
from app.services.accounts.schemas import UserFilter
from app.services.catalog.schemas import AssetFilter, AssetSort
from app.services.portfolio.schemas import TradeFilter, TradeSort

logger = logging.getLogger(__name__)


def boundary(fn):
    @wraps(fn)
    async def wrapped(*args, **kwargs):
        try:

            def execute():
                info = kwargs.get("info") or next(arg for arg in args if isinstance(arg, Info))
                # Serialize local GraphQL orchestration; P/F also use a shared Redis coordinator.
                with info.context.lock:
                    started = time.monotonic()
                    logger.info("graphql.start", extra={"operation": fn.__name__})
                    try:
                        authorize(fn.__name__, info.context)
                        return fn(*args, **kwargs)
                    finally:
                        logger.info(
                            "graphql.end",
                            extra={
                                "operation": fn.__name__,
                                "duration_ms": round((time.monotonic() - started) * 1000, 2),
                            },
                        )

            return await run_in_threadpool(execute)
        except DomainError as error:
            raise GraphQLError(
                str(error), extensions={"code": error.code, "correlationId": trace_id.get()}
            ) from None
        except ValidationError:
            raise GraphQLError(
                "Недопустимые параметры запроса", extensions={"code": "INVALID_INPUT"}
            ) from None
        except Exception:
            logger.exception("GraphQL operation failed")
            raise GraphQLError("Внутренняя ошибка сервиса", extensions={"code": "INTERNAL_ERROR"}) from None

    # Strawberry needs the original signature with fully resolved annotations.
    wrapped.__signature__ = inspect.signature(fn)
    return wrapped


def convert(model, value):
    data = (
        {
            k: (v.value if isinstance(v, Enum) else v)
            for k, v in asdict(value).items()
            if v is not strawberry.UNSET
        }
        if value
        else {}
    )
    return model(**data)


def convert_period(value):
    return Period(start=value.from_, end=value.to) if value else None


def parse_id(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise DomainValidationError("Идентификатор должен быть UUID") from None


@strawberry.type
class Query:
    @strawberry.field
    @boundary
    def me(self, info: Info) -> gql.User:
        ctx = info.context
        return mapping.user(ctx.clients.accounts.get_me(ctx.actor))

    @strawberry.field
    @boundary
    def assets(
        self,
        info: Info,
        filter: inputs.AssetFilterInput | None = strawberry.UNSET,
        sort: inputs.AssetSortInput | None = strawberry.UNSET,
        pagination: inputs.PageInput | None = strawberry.UNSET,
    ) -> gql.AssetConnection:
        ctx = info.context
        _ = ctx.actor
        result = ctx.clients.catalog.list_assets(
            convert(AssetFilter, filter), convert(AssetSort, sort), convert(Page, pagination)
        )
        return gql.AssetConnection(
            nodes=[mapping.asset(a) for a in result.items],
            total_count=result.total_count,
            page_info=mapping.page_info(result),
        )

    @strawberry.field
    @boundary
    def asset(self, info: Info, id: strawberry.ID) -> gql.Asset | None:
        ctx = info.context
        _ = ctx.actor
        try:
            result = ctx.clients.catalog.get_asset(parse_id(id))
        except NotFoundError:
            return None
        return mapping.asset(result)

    @strawberry.field
    @boundary
    def my_portfolios(self, info: Info) -> list[gql.Portfolio]:
        ctx = info.context
        return [mapping.portfolio(p) for p in ctx.clients.portfolio.list_portfolios(ctx.actor)]

    @strawberry.field
    @boundary
    def portfolio(self, info: Info, id: strawberry.ID) -> gql.PortfolioDetails | None:
        ctx = info.context
        actor = ctx.actor
        pid = parse_id(id)
        try:
            result = ctx.clients.portfolio.get_portfolio(pid, actor)
        except NotFoundError:
            return None
        positions = ctx.clients.portfolio.get_positions(pid, actor)
        assets = {a.asset_id: a for a in ctx.clients.catalog.get_assets([p.asset_id for p in positions])}
        return gql.PortfolioDetails(
            portfolio=mapping.portfolio(result),
            positions=[mapping.position(p, assets[p.asset_id]) for p in positions],
            analytics=mapping.analytics(ctx.clients.analytics.get_portfolio_analytics(pid, actor)),
            reports=[mapping.report(r) for r in ctx.clients.reports.list_reports(pid, actor)],
        )

    @strawberry.field
    @boundary
    def trades(
        self,
        info: Info,
        portfolio_id: strawberry.ID,
        filter: inputs.TradeFilterInput | None = strawberry.UNSET,
        sort: inputs.TradeSortInput | None = strawberry.UNSET,
        pagination: inputs.PageInput | None = strawberry.UNSET,
    ) -> gql.TradeConnection:
        ctx = info.context
        actor = ctx.actor
        result = ctx.clients.portfolio.list_trades(
            parse_id(portfolio_id),
            actor,
            convert(TradeFilter, filter),
            convert(TradeSort, sort),
            convert(Page, pagination),
        )
        assets = {a.asset_id: a for a in ctx.clients.catalog.get_assets([t.asset_id for t in result.items])}
        return gql.TradeConnection(
            nodes=[mapping.trade(t, assets[t.asset_id]) for t in result.items],
            total_count=result.total_count,
            page_info=mapping.page_info(result),
        )

    @strawberry.field
    @boundary
    def funds_operations(
        self, info: Info, portfolio_id: strawberry.ID, period: inputs.PeriodInput | None = strawberry.UNSET
    ) -> list[gql.FundsOperation]:
        ctx = info.context
        actor = ctx.actor
        return [
            mapping.operation(o)
            for o in ctx.clients.funds.list_operations(parse_id(portfolio_id), actor, convert_period(period))
        ]

    @strawberry.field
    @boundary
    def portfolio_analytics(
        self, info: Info, portfolio_id: strawberry.ID, period: inputs.PeriodInput
    ) -> gql.PortfolioAnalytics:
        ctx = info.context
        actor = ctx.actor
        return mapping.analytics(
            ctx.clients.analytics.get_portfolio_analytics(
                parse_id(portfolio_id), actor, convert_period(period)
            )
        )

    @strawberry.field
    @boundary
    def investment_reports(self, info: Info, portfolio_id: strawberry.ID) -> list[gql.InvestmentReport]:
        ctx = info.context
        actor = ctx.actor
        return [mapping.report(r) for r in ctx.clients.reports.list_reports(parse_id(portfolio_id), actor)]

    @strawberry.field
    @boundary
    def notifications(self, info: Info, unread_only: bool | None = False) -> list[gql.Notification]:
        ctx = info.context
        return [
            mapping.notification(n)
            for n in ctx.clients.notifications.list_notifications(ctx.actor, bool(unread_only))
        ]

    @strawberry.field
    @boundary
    def users(self, info: Info, filter: inputs.UserFilterInput | None = strawberry.UNSET) -> list[gql.User]:
        ctx = info.context
        return [
            mapping.user(u) for u in ctx.clients.accounts.list_users(ctx.actor, convert(UserFilter, filter))
        ]

    @strawberry.field
    @boundary
    def asset_categories(self, info: Info) -> list[gql.AssetCategory]:
        ctx = info.context
        _ = ctx.actor
        return [
            gql.AssetCategory(
                id=str(row.category_id), name=row.name, description=row.description, is_active=row.is_active
            )
            for row in ctx.clients.catalog.list_categories()
        ]
