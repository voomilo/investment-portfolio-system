from datetime import timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from app.common.database import utcnow
from app.common.errors import ForbiddenError, UnauthenticatedError
from app.services.accounts.models import User, UserSession
from scripts.seed import FOREIGN_PORTFOLIO_ID, PORTFOLIO_ID, ident


def test_funds_summary(runtime):
    with runtime.clients() as clients:
        actor = clients.accounts.validate_session(runtime.demo_tokens["investor-token"])
        summary = clients.funds.get_funds_summary(PORTFOLIO_ID, actor)
        assert summary.deposits == Decimal(1700)
        assert summary.withdrawals == Decimal(200)
        assert summary.net_flow == Decimal(1500)


@pytest.mark.parametrize(
    "field,value", [("expires_at", utcnow() - timedelta(seconds=1)), ("revoked_at", utcnow())]
)
def test_expired_revoked_session(runtime, field, value):
    with Session(runtime.engines["accounts"]) as session:
        row = session.get(
            UserSession, UUID(runtime.tokens.verify(runtime.demo_tokens["investor-token"])["jti"])
        )
        previous = getattr(row, field)
        setattr(row, field, value)
        session.commit()
        try:
            with runtime.clients() as clients, pytest.raises(UnauthenticatedError):
                clients.accounts.validate_session(runtime.demo_tokens["investor-token"])
        finally:
            setattr(row, field, previous)
            session.commit()


def test_blocked_user(runtime):
    with Session(runtime.engines["accounts"]) as session:
        user = session.get(User, ident("investor"))
        user.status = "BLOCKED"
        session.commit()
        try:
            with runtime.clients() as clients, pytest.raises(UnauthenticatedError):
                clients.accounts.validate_session(runtime.demo_tokens["investor-token"])
        finally:
            user.status = "ACTIVE"
            session.commit()


def test_service_ownership_not_only_gateway(runtime):
    with runtime.clients() as clients:
        actor = clients.accounts.validate_session(runtime.demo_tokens["investor-token"])
        for method in (
            clients.portfolio.get_positions,
            clients.funds.list_operations,
            clients.reports.list_reports,
            clients.analytics.get_portfolio_analytics,
        ):
            with pytest.raises(ForbiddenError):
                method(FOREIGN_PORTFOLIO_ID, actor)


def test_seed_financial_consistency(runtime):
    with runtime.clients() as clients:
        actor = clients.accounts.validate_session(runtime.demo_tokens["admin-token"])
        for portfolio in clients.portfolio.list_portfolios(actor):
            positions = clients.portfolio.get_positions(portfolio.portfolio_id, actor)
            trades = clients.portfolio.list_trades(portfolio.portfolio_id, actor).items
            for position in positions:
                assert position.quantity == sum(
                    t.quantity if t.trade_type == "BUY" else -t.quantity
                    for t in trades
                    if t.asset_id == position.asset_id
                )
            value = sum(p.quantity * p.last_price for p in positions)
            funds = clients.funds.get_funds_summary(portfolio.portfolio_id, actor)
            purchases = sum(t.quantity * t.deal_price for t in trades if t.trade_type == "BUY")
            sales = sum(t.quantity * t.deal_price for t in trades if t.trade_type == "SELL")
            assert portfolio.current_value == value
            assert abs(portfolio.current_return - (value + sales - purchases) / funds.net_flow) < Decimal(
                "0.00000001"
            )
            analytics = clients.analytics.get_portfolio_analytics(portfolio.portfolio_id, actor)
            assert analytics.current_value == value
            assert analytics.net_funds_flow == funds.net_flow
            assert analytics.trade_volume == sum(t.quantity * t.deal_price for t in trades)


def test_migration_repeatable(runtime):
    from scripts.migrate import migrate

    migrate(runtime)
    with runtime.clients() as clients:
        assert clients.accounts.validate_session(runtime.demo_tokens["investor-token"]).user_id == ident(
            "investor"
        )


def test_seed_repeatable(runtime):
    from scripts.seed import seed

    seed(runtime)
    seed(runtime)
    with runtime.clients() as clients:
        actor = clients.accounts.validate_session(runtime.demo_tokens["investor-token"])
        assert len(clients.portfolio.list_portfolios(actor)) == 2
