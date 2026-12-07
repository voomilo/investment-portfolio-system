import time
from decimal import Decimal
from uuid import uuid4

import grpc
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.errors import ConflictError, NotFoundError, ServiceUnavailableError
from app.common.observability import execution_context
from app.services.portfolio.models import Portfolio, PortfolioPosition, Trade
from app.services.portfolio.schemas import CreatePortfolioCommand, TradeCommand
from app.transport.clients import can_retry
from scripts.seed import ASSET_ID


class Transient(grpc.RpcError):
    def code(self):
        return grpc.StatusCode.UNAVAILABLE

    def details(self):
        return ""


def test_read_retries_transient_error_then_succeeds(write_runtime, monkeypatch):
    with write_runtime.clients() as clients:
        client = clients.catalog
        original = client.stub.GetAsset
        calls = []

        def unstable(request, **kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                raise Transient()
            return original(request, **kwargs)

        monkeypatch.setattr(client.stub, "GetAsset", unstable)
        assert client.get_asset(ASSET_ID).asset_id == ASSET_ID
        assert len(calls) == 2
        assert calls[1]["timeout"] <= calls[0]["timeout"]
        assert (
            dict(calls[1]["metadata"])["x-correlation-id"] == dict(calls[0]["metadata"])["x-correlation-id"]
        )


def test_lost_trade_reply_retries_same_key_without_second_trade(api, write_runtime, monkeypatch):
    pid = api.portfolio()
    api.funds(pid)
    with write_runtime.clients() as clients:
        actor = clients.accounts.validate_session(write_runtime.demo_tokens["investor-token"])
        client = clients.portfolio
        original = client.stub.Trade
        calls = []

        def lost_reply(request, **kwargs):
            result = original(request, **kwargs)
            calls.append(1)
            if len(calls) == 1:
                raise Transient()
            return result

        monkeypatch.setattr(client.stub, "Trade", lost_reply)
        data = TradeCommand(portfolio_id=pid, asset_id=ASSET_ID, quantity="2", operation_id=uuid4())
        result = client.trade("BUY", data, actor)
        assert len(calls) == 2 and result.position.quantity == 2
        with Session(write_runtime.engines["portfolio"]) as session:
            assert (
                session.scalar(
                    select(func.count()).select_from(Trade).where(Trade.portfolio_id == data.portfolio_id)
                )
                == 1
            )
            assert (
                session.scalar(
                    select(PortfolioPosition.quantity).where(
                        PortfolioPosition.portfolio_id == data.portfolio_id
                    )
                )
                == 2
            )
        with pytest.raises(ConflictError):
            client.trade("BUY", data.model_copy(update={"quantity": Decimal(3)}), actor)
        assert len(calls) == 2  # A domain conflict did not reach the wrapper's successful reply branch.


def test_unkeyed_create_is_not_retried_after_lost_reply(write_runtime, monkeypatch):
    with write_runtime.clients() as clients:
        actor = clients.accounts.validate_session(write_runtime.demo_tokens["investor-token"])
        client = clients.portfolio
        original = client.stub.CreatePortfolio
        calls = []

        def lost(request, **kwargs):
            original(request, **kwargs)
            calls.append(1)
            raise Transient()

        monkeypatch.setattr(client.stub, "CreatePortfolio", lost)
        with Session(write_runtime.engines["portfolio"]) as session:
            before = session.scalar(select(func.count()).select_from(Portfolio))
        with pytest.raises(ServiceUnavailableError):
            client.create_portfolio(CreatePortfolioCommand(name="Only one", base_currency="USD"), actor)
        assert len(calls) == 1
        with Session(write_runtime.engines["portfolio"]) as session:
            assert session.scalar(select(func.count()).select_from(Portfolio)) == before + 1


def test_domain_not_found_is_not_retried(write_runtime, monkeypatch):
    with write_runtime.clients() as clients:
        original = clients.catalog.stub.GetAsset
        calls = []

        def count(request, **kwargs):
            calls.append(1)
            return original(request, **kwargs)

        monkeypatch.setattr(clients.catalog.stub, "GetAsset", count)
        with pytest.raises(NotFoundError):
            clients.catalog.get_asset(uuid4())
        assert len(calls) == 1


def test_total_budget_includes_retry_delays(write_runtime, monkeypatch):
    with write_runtime.clients() as clients:
        client = clients.catalog
        client.timeout = 0.05
        client.settings = client.settings.model_copy(
            update={"retry_initial_seconds": 0.1, "retry_max_seconds": 0.1}
        )
        calls = []

        def unavailable(*args, **kwargs):
            calls.append(1)
            raise Transient()

        monkeypatch.setattr(client.stub, "GetAsset", unavailable)
        start = time.monotonic()
        with pytest.raises(ServiceUnavailableError):
            client.get_asset(ASSET_ID)
        assert time.monotonic() - start < 0.2 and len(calls) == 1


def test_real_attempt_timeout_can_recover_on_next_read(write_runtime, monkeypatch):
    from app.services.catalog.service import CatalogService

    original = CatalogService.get_asset
    calls = []

    def delayed(self, asset_id):
        calls.append(1)
        if len(calls) == 1:
            time.sleep(0.12)
        return original(self, asset_id)

    monkeypatch.setattr(CatalogService, "get_asset", delayed)
    with write_runtime.clients() as clients:
        clients.catalog.settings = clients.catalog.settings.model_copy(
            update={"grpc_attempt_timeout_seconds": 0.04, "retry_initial_seconds": 0}
        )
        assert clients.catalog.get_asset(ASSET_ID).asset_id == ASSET_ID
        assert len(calls) == 2
    time.sleep(0.13)  # Allow the cancelled read-only handler to exit before disposing its engine.


def test_child_rpc_respects_inherited_deadline(write_runtime, monkeypatch):
    with write_runtime.clients() as clients:
        calls = []
        original = clients.catalog.stub.GetAsset

        def record(request, **kwargs):
            calls.append(kwargs["timeout"])
            return original(request, **kwargs)

        monkeypatch.setattr(clients.catalog.stub, "GetAsset", record)
        with execution_context(uuid4().hex, time.monotonic() + 0.2):
            clients.catalog.get_asset(ASSET_ID)
        assert 0 < calls[0] <= 0.201


def test_retry_policy_explicitly_excludes_unkeyed_writes():
    for method in (
        "register",
        "login",
        "create_portfolio",
        "generate_report",
        "add_asset",
        "update_price",
        "set_user_status",
    ):
        assert not can_retry("accounts", method)
    assert can_retry("portfolio", "trade")
    assert can_retry("funds", "register_operation")


def test_lost_funds_reply_retries_without_double_withdrawal(api, write_runtime, monkeypatch):
    from uuid import UUID

    from app.services.funds.models import FundsOperation, OutboxEvent
    from app.services.funds.schemas import FundsCommand

    pid = api.portfolio()
    api.funds(pid, amount="100")
    with write_runtime.clients() as clients:
        actor = clients.accounts.validate_session(write_runtime.demo_tokens["investor-token"])
        original = clients.funds.stub.RegisterOperation
        replies = []

        def lost_response(request, **kwargs):
            result = original(request, **kwargs)
            replies.append(1)
            if len(replies) == 1:
                raise Transient()
            return result

        monkeypatch.setattr(clients.funds.stub, "RegisterOperation", lost_response)
        command = FundsCommand(
            portfolio_id=pid, type="WITHDRAW", amount="40", currency="USD", idempotency_key=str(uuid4())
        )
        result = clients.funds.register_operation(command, actor)
        assert result.status == "COMPLETED" and len(replies) == 2
        assert clients.funds.get_funds_summary(UUID(pid), actor).net_flow == 60
    with Session(write_runtime.engines["funds"]) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(FundsOperation)
                .where(FundsOperation.portfolio_id == UUID(pid), FundsOperation.operation_type == "WITHDRAW")
            )
            == 1
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(OutboxEvent.event_type == "FundsWithdrawn")
            )
            == 1
        )
