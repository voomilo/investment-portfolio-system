from datetime import datetime
from decimal import Decimal as D
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.common.finance import calculate_valuation, position_value
from app.services.analytics.service import AnalyticsService


@pytest.mark.parametrize(
    "values,expected",
    [
        ((1700, 1700, 200, 1700, 200), (1500, 0, 1700, 200, "0.13333333")),
        ((220, 200, 0, 250, 0), (250, 50, 270, 20, "0.08000000")),
        ((120, 100, 0, 150, 20), (130, 30, 150, 20, "0.15384615")),
        ((0, 0, 0, 100, 0), (100, 100, 100, 0, "0.00000000")),
        ((0, 0, 0, 0, 0), (0, 0, 0, 0, None)),
        ((0, 100, 110, 100, 110), (-10, 0, 0, 10, None)),
    ],
)
def test_funding_based_return(values, expected):
    result = calculate_valuation(*(D(x) for x in values))
    base, cash, nav, profit, rate = expected
    assert result.investment_base == base and result.cash_balance == cash
    assert result.net_asset_value == nav and result.financial_result == profit
    assert result.return_rate == (D(rate) if rate is not None else None)


def test_half_up_money_and_no_float_roundoff():
    assert position_value(D("0.1"), D("0.05")) == D("0.01")
    assert position_value(D("100000000.00000001"), D("100000000.00000001")) == D("10000000000000002.00")


def test_empty_allocation_and_undefined_return():
    repository = Mock()
    repository.snapshot.return_value = SimpleNamespace(
        base_currency="USD", recorded_at=datetime(2026, 10, 10)
    )
    repository.positions.return_value = []
    repository.assets.return_value = {}
    repository.trade_facts.return_value = []
    repository.funds_facts.return_value = []
    portfolio = Mock()
    portfolio.validate_portfolio_access.return_value = SimpleNamespace(base_currency="USD")
    result = AnalyticsService(repository, portfolio).get_portfolio_analytics("p", "actor")
    assert result.allocation == [] and result.return_rate is None
    assert result.current_value == result.cash_balance == result.financial_result == 0
