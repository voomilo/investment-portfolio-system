from datetime import datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import inspect, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.common.errors import DomainValidationError, ForbiddenError, NotFoundError
from app.common.schemas import Page
from app.services.accounts.models import InvestorProfile
from app.services.analytics.models import AssetDimension, FundsFact
from app.services.catalog.models import Asset
from app.services.funds.models import FundsOperation
from app.services.notifications.models import Notification
from app.services.portfolio.models import OutboxEvent as PortfolioEvent
from app.services.portfolio.models import Portfolio, PortfolioPosition
from app.services.reports.models import OutboxEvent as ReportEvent
from scripts.seed import ASSET_ID, PORTFOLIO_ID, SECOND_PORTFOLIO_ID, ident


def test_explicit_position_unique_constraint(runtime):
    unique = inspect(runtime.engines["portfolio"]).get_unique_constraints("portfolio_position")
    assert any(set(c["column_names"]) == {"portfolio_id", "asset_id"} for c in unique)
    with Session(runtime.engines["portfolio"]) as session:
        position = session.scalar(
            select(PortfolioPosition).where(
                PortfolioPosition.portfolio_id == PORTFOLIO_ID, PortfolioPosition.asset_id == ASSET_ID
            )
        )
        session.add(
            PortfolioPosition(
                position_id=uuid4(),
                portfolio_id=position.portfolio_id,
                asset_id=position.asset_id,
                quantity=0,
                avg_price=0,
                last_price=0,
                last_price_version=0,
                updated_at=datetime(2026, 10, 10),
            )
        )
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()


def test_owner_snapshot_matches_accounts_profile(runtime):
    with Session(runtime.engines["accounts"]) as session:
        owners = {p.investor_id: p.user_id for p in session.scalars(select(InvestorProfile))}
    with Session(runtime.engines["portfolio"]) as session:
        for portfolio in session.scalars(select(Portfolio)):
            assert portfolio.owner_user_id == owners[portfolio.investor_id]


def test_missing_profile_cannot_access_portfolio(runtime):
    with runtime.clients() as clients:
        actor = clients.accounts.validate_session(runtime.demo_tokens["investor-token"]).model_copy(
            update={"investor_id": None}
        )
        assert clients.portfolio.list_portfolios(actor) == []
        with pytest.raises(ForbiddenError):
            clients.portfolio.get_portfolio(PORTFOLIO_ID, actor)


def test_wrong_user_cannot_reuse_another_investor_profile(runtime):
    with runtime.clients() as clients:
        actor = clients.accounts.validate_session(runtime.demo_tokens["other-investor-token"])
        actor = actor.model_copy(update={"investor_id": ident("profile-investor")})
        with pytest.raises(ForbiddenError):
            clients.portfolio.get_portfolio(PORTFOLIO_ID, actor)


def test_cash_and_net_contributions_are_not_position_cost(runtime):
    with runtime.clients() as clients:
        actor = clients.accounts.validate_session(runtime.demo_tokens["investor-token"])
        result = clients.analytics.get_portfolio_analytics(SECOND_PORTFOLIO_ID, actor)
        assert result.current_value == 220 and result.investment_base == 250
        assert result.cash_balance == 50 and result.net_asset_value == 270
        assert result.financial_result == 20 and result.return_rate == Decimal("0.08")
        assert (
            clients.portfolio.get_portfolio(SECOND_PORTFOLIO_ID, actor).current_return == result.return_rate
        )


def test_x_reads_its_own_prices_without_calling_catalog(runtime, monkeypatch):
    from app.transport.clients import GrpcCatalogClient

    def unavailable(*args, **kwargs):
        raise AssertionError("X must use DB-X prices")

    monkeypatch.setattr(GrpcCatalogClient, "get_assets", unavailable)
    with runtime.clients() as clients:
        actor = clients.accounts.validate_session(runtime.demo_tokens["investor-token"])
        result = clients.analytics.get_portfolio_analytics(PORTFOLIO_ID, actor)
        assert result.current_value == 1700
        assert sum(a.current_value for a in result.allocation) == 1700
        stock = next(a for a in result.allocation if a.asset_id == ASSET_ID)
        assert stock.current_price == 120 and stock.quantity == 10


@pytest.mark.parametrize(
    "service,model,where",
    [
        ("catalog", Asset, Asset.asset_id == ASSET_ID),
        ("funds", FundsOperation, FundsOperation.portfolio_id == PORTFOLIO_ID),
        ("analytics", AssetDimension, AssetDimension.asset_id == ASSET_ID),
        ("analytics", FundsFact, FundsFact.portfolio_id == PORTFOLIO_ID),
    ],
)
def test_mixed_currency_is_rejected(runtime, service, model, where):
    engine = runtime.engines[service]
    with engine.begin() as connection:
        connection.execute(update(model).where(where).values(currency="EUR"))
    try:
        with runtime.clients() as clients:
            actor = clients.accounts.validate_session(runtime.demo_tokens["investor-token"])
            method = {
                "catalog": clients.portfolio.get_portfolio,
                "funds": clients.funds.list_operations,
                "analytics": clients.analytics.get_portfolio_analytics,
            }[service]
            with pytest.raises(DomainValidationError, match="Валюта"):
                method(PORTFOLIO_ID, actor)
    finally:
        with engine.begin() as connection:
            connection.execute(update(model).where(where).values(currency="USD"))


def test_access_check_does_not_call_funds_summary(runtime, monkeypatch):
    from app.transport.clients import GrpcFundsClient

    def fail(*args, **kwargs):
        raise AssertionError("recursive P/F call")

    monkeypatch.setattr(GrpcFundsClient, "get_funds_summary", fail)
    with runtime.clients() as clients:
        actor = clients.accounts.validate_session(runtime.demo_tokens["investor-token"])
        access = clients.portfolio.validate_portfolio_access(PORTFOLIO_ID, actor)
        assert access.allowed and access.owner_user_id == actor.user_id and access.base_currency == "USD"
        assert clients.funds.list_operations(PORTFOLIO_ID, actor)


def test_notification_recipient_is_taken_from_source_event(runtime):
    events = {}
    for service, model in [("portfolio", PortfolioEvent), ("reports", ReportEvent)]:
        with Session(runtime.engines[service]) as session:
            events.update({e.event_id: e.payload for e in session.scalars(select(model))})
    with Session(runtime.engines["notifications"]) as session:
        for notification in session.scalars(select(Notification)):
            payload = events[notification.source_event_id]
            assert str(notification.user_id) == payload["owner_user_id"]
            assert payload["portfolio_id"]


def test_not_found_at_service_boundary(runtime):
    with runtime.clients() as clients:
        actor = clients.accounts.validate_session(runtime.demo_tokens["investor-token"])
        with pytest.raises(NotFoundError):
            clients.portfolio.get_portfolio(uuid4(), actor)
        with pytest.raises(NotFoundError):
            clients.catalog.get_asset(uuid4())


def test_totals_before_pagination_for_trades(runtime):
    with runtime.clients() as clients:
        actor = clients.accounts.validate_session(runtime.demo_tokens["investor-token"])
        page = clients.portfolio.list_trades(PORTFOLIO_ID, actor, page=Page(limit=1, offset=1))
        assert page.total_count == 3 and len(page.items) == 1 and page.has_next_page


def test_migration_matches_model_metadata(runtime):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    for name, engine in runtime.engines.items():
        with engine.connect() as connection:
            assert compare_metadata(MigrationContext.configure(connection), runtime.metadata[name]) == [], (
                name
            )
            if connection.dialect.name == "sqlite":
                assert connection.scalar(text("PRAGMA foreign_keys")) == 1


def test_valuation_uses_full_history_beyond_one_page(runtime):
    from sqlalchemy import delete

    from app.services.portfolio.models import Trade

    ids = []
    with Session(runtime.engines["portfolio"]) as session, session.begin():
        for i in range(122):
            operation_id = uuid4()
            ids.append(operation_id)
            session.add(
                Trade(
                    deal_id=uuid4(),
                    portfolio_id=PORTFOLIO_ID,
                    asset_id=ASSET_ID,
                    trade_type="BUY" if i < 121 else "SELL",
                    quantity=1 if i < 121 else 121,
                    deal_price=100,
                    currency="USD",
                    status="COMPLETED",
                    operation_id=operation_id,
                    occurred_at=datetime(2026, 10, 9),
                )
            )
    try:
        with runtime.clients() as clients:
            actor = clients.accounts.validate_session(runtime.demo_tokens["investor-token"])
            page = clients.portfolio.list_trades(PORTFOLIO_ID, actor, page=Page(limit=100))
            assert len(page.items) == 100 and page.total_count == 125 and page.has_next_page
            result = clients.portfolio.get_portfolio(PORTFOLIO_ID, actor)
            assert result.current_value == 1700 and result.current_return == Decimal("0.13333333")
    finally:
        with runtime.engines["portfolio"].begin() as connection:
            connection.execute(delete(Trade).where(Trade.operation_id.in_(ids)))
