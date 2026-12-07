from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from scripts.rebuild_projections import rebuild
from scripts.seed import ASSET_ID, FOREIGN_PORTFOLIO_ID, PORTFOLIO_ID


def count(runtime, service, model):
    with Session(runtime.engines[service]) as session:
        return session.scalar(select(func.count()).select_from(model))


def test_complete_investment_lifecycle(api, write_runtime):
    registered = api.register()
    token = registered["sessionToken"]
    assert registered["user"]["investorId"]
    login = api.mutate(
        "login",
        "LoginInput",
        {"contact": "NEW@example.test", "password": "strong-password"},
        "sessionToken user {id}",
        token=None,
    )
    assert login["user"]["id"] == registered["user"]["id"] and login["sessionToken"] != token
    pid = api.portfolio(token)
    api.funds(pid, token=token)
    bought = api.trade(pid, qty="5", token=token)
    assert bought["position"]["quantity"] == "5"
    api.mutate(
        "updateAssetPrice",
        "UpdateAssetPriceInput",
        {"assetId": str(ASSET_ID), "newPrice": "150"},
        "currentPrice priceVersion",
        token="broker-token",
    )
    sold = api.trade(pid, qty="2", kind="sellAsset", token=token)
    assert Decimal(sold["portfolio"]["currentValue"]) == 450
    api.funds(pid, amount="200", kind="WITHDRAW", token=token)
    metrics = api.query(
        'query($p:ID!){portfolioAnalytics(portfolioId:$p,period:{from:"2026-01-01",to:"2099-01-01"}) {currentValue investmentBase cashBalance netAssetValue financialResult returnRate tradeVolume netFundsFlow allocation {assetId currentValue weight}}}',
        token,
        {"p": pid},
    )
    assert "errors" not in metrics, metrics
    m = metrics["data"]["portfolioAnalytics"]
    assert {
        k: Decimal(m[k])
        for k in (
            "currentValue",
            "investmentBase",
            "cashBalance",
            "netAssetValue",
            "financialResult",
            "returnRate",
            "tradeVolume",
            "netFundsFlow",
        )
    } == {
        "currentValue": Decimal(450),
        "investmentBase": Decimal(800),
        "cashBalance": Decimal(500),
        "netAssetValue": Decimal(950),
        "financialResult": Decimal(150),
        "returnRate": Decimal(".1875"),
        "tradeVolume": Decimal(900),
        "netFundsFlow": Decimal(800),
    }
    report = api.mutate(
        "generateInvestmentReport",
        "GenerateReportInput",
        {"portfolioId": pid, "period": {"from": "2026-01-01", "to": "2099-01-01"}},
        "id status snapshot",
        token,
    )
    assert report["status"] == "READY" and Decimal(report["snapshot"]["analytics"]["financial_result"]) == 150
    notices = api.query("{notifications {id type objectId status}}", token)["data"]["notifications"]
    notice = next(n for n in notices if n["objectId"] == report["id"])
    document = "mutation($id:ID!){markNotificationRead(notificationId:$id){id status readAt}}"
    first = api.query(document, token, {"id": notice["id"]})
    assert first["data"]["markNotificationRead"]["status"] == "READ"
    assert first == api.query(document, token, {"id": notice["id"]})
    assert all(
        n["objectId"] != report["id"]
        for n in api.query("{notifications {objectId}}")["data"]["notifications"]
    )
    from app.services.analytics.models import UserActivityFact

    assert count(write_runtime, "analytics", UserActivityFact) >= 2


def test_catalog_and_categories(api):
    cat = api.mutate(
        "manageAssetCategory",
        "AssetCategoryInput",
        {"name": "Lab4 category", "description": "Example"},
        "id name isActive",
        token="admin-token",
    )
    data = {
        "categoryId": cat["id"],
        "ticker": "NEW4",
        "name": "New asset",
        "currentPrice": "12.34",
        "currency": "USD",
    }
    asset = api.mutate(
        "addAsset", "AddAssetInput", data, "id currentPrice priceVersion category {id}", token="broker-token"
    )
    assert asset["priceVersion"] == 1 and asset["category"]["id"] == cat["id"]
    result = api.query(
        "{assets(sort:{field:CURRENT_PRICE,direction:ASC},pagination:{limit:100}) {nodes {currentPrice} totalCount}}"
    )
    prices = [Decimal(a["currentPrice"]) for a in result["data"]["assets"]["nodes"]]
    assert prices == sorted(prices)
    api.mutate(
        "manageAssetCategory",
        "AssetCategoryInput",
        {"id": cat["id"], "name": "Renamed", "isActive": False},
        "id isActive",
        token="admin-token",
    )
    api.mutate("addAsset", "AddAssetInput", data, "id", token="broker-token", code="INVALID_INPUT")
    pid = api.portfolio()
    api.funds(pid)
    api.trade(pid, aid=asset["id"], code="INVALID_INPUT")


def test_idempotency_and_rollback(api, write_runtime):
    from app.services.funds.models import FundsOperation
    from app.services.portfolio.models import OutboxEvent, Trade

    pid = api.portfolio()
    before = count(write_runtime, "portfolio", OutboxEvent)
    api.trade(pid, code="INVALID_INPUT")
    assert count(write_runtime, "portfolio", OutboxEvent) == before
    key = str(uuid4())
    deposit = api.funds(pid, key=key)
    assert api.funds(pid, key=key) == deposit
    api.funds(pid, amount="999", key=key, code="CONFLICT")
    trade_key = uuid4()
    buy = api.trade(pid, key=trade_key)
    event_count = count(write_runtime, "portfolio", OutboxEvent)
    repeat = api.trade(pid, key=trade_key)
    assert repeat["trade"]["id"] == buy["trade"]["id"]
    assert count(write_runtime, "portfolio", OutboxEvent) == event_count
    api.trade(pid, qty="3", key=trade_key, code="CONFLICT")
    before_trade = count(write_runtime, "portfolio", Trade)
    api.trade(pid, qty="3", kind="sellAsset", code="INVALID_INPUT")
    assert count(write_runtime, "portfolio", Trade) == before_trade
    before_funds = count(write_runtime, "funds", FundsOperation)
    api.funds(pid, amount="1000", kind="WITHDRAW", code="INVALID_INPUT")
    assert count(write_runtime, "funds", FundsOperation) == before_funds
    # A failed SQL uniqueness constraint also rolls back cleanly for subsequent calls.
    api.register()
    api.register(contact="NEW@EXAMPLE.TEST", code="CONFLICT")
    assert api.portfolio()


@pytest.mark.parametrize("quantity", ["0", "-1", "0.000000001", "10000000000000000"])
def test_invalid_trade_quantity(api, quantity):
    api.trade(PORTFOLIO_ID, qty=quantity, code="INVALID_INPUT")


@pytest.mark.parametrize("amount", ["0", "-1", "0.001", "1000000000000000000"])
def test_invalid_funds_amount(api, amount):
    api.funds(PORTFOLIO_ID, amount=amount, code="INVALID_INPUT")


def test_currency_owner_and_role_checks(api):
    api.trade(FOREIGN_PORTFOLIO_ID, code="FORBIDDEN")
    api.funds(FOREIGN_PORTFOLIO_ID, code="FORBIDDEN")
    foreign = api.query("{assets {nodes {id currency}}}")["data"]["assets"]["nodes"]
    eur = next(a for a in foreign if a["currency"] == "EUR")
    api.trade(PORTFOLIO_ID, aid=eur["id"], code="INVALID_INPUT")
    api.mutate(
        "registerFundsOperation",
        "FundsOperationInput",
        {
            "portfolioId": str(PORTFOLIO_ID),
            "amount": "1",
            "currency": "EUR",
            "type": "DEPOSIT",
            "idempotencyKey": str(uuid4()),
        },
        "id",
        code="INVALID_INPUT",
    )
    api.trade(PORTFOLIO_ID, token="broker-token", code="FORBIDDEN")
    api.funds(PORTFOLIO_ID, token="admin-token", code="FORBIDDEN")
    api.mutate(
        "updateAssetPrice",
        "UpdateAssetPriceInput",
        {"assetId": str(ASSET_ID), "newPrice": "10"},
        "id",
        code="FORBIDDEN",
    )
    api.mutate("manageAssetCategory", "AssetCategoryInput", {"name": "Forbidden"}, "id", code="FORBIDDEN")
    api.mutate(
        "createPortfolio",
        "CreatePortfolioInput",
        {"name": "No", "baseCurrency": "USD"},
        "id",
        token=None,
        code="UNAUTHENTICATED",
    )
    notices = api.query("{notifications {id}}")["data"]["notifications"]
    result = api.query(
        "mutation($id:ID!){markNotificationRead(notificationId:$id){id}}",
        "other-investor-token",
        {"id": notices[0]["id"]},
    )
    assert result["errors"][0]["extensions"]["code"] == "FORBIDDEN"


def test_user_status_and_revoked_sessions(api):
    reg = api.register()
    uid = reg["user"]["id"]
    token = reg["sessionToken"]
    api.mutate(
        "setUserStatus",
        "SetUserStatusInput",
        {"userId": uid, "status": "BLOCKED"},
        "status",
        code="FORBIDDEN",
    )
    api.mutate(
        "setUserStatus",
        "SetUserStatusInput",
        {"userId": uid, "status": "BLOCKED"},
        "status",
        token="admin-token",
    )
    assert api.query("{me {id}}", token)["errors"][0]["extensions"]["code"] == "UNAUTHENTICATED"
    api.mutate(
        "login",
        "LoginInput",
        {"contact": "new@example.test", "password": "strong-password"},
        "sessionToken",
        token=None,
        code="UNAUTHENTICATED",
    )
    api.mutate(
        "setUserStatus",
        "SetUserStatusInput",
        {"userId": uid, "status": "ACTIVE"},
        "status",
        token="admin-token",
    )
    assert api.query("{me {id}}", token)["errors"][0]["extensions"]["code"] == "UNAUTHENTICATED"
    login = api.mutate(
        "login",
        "LoginInput",
        {"contact": "new@example.test", "password": "strong-password"},
        "sessionToken",
        token=None,
    )
    assert "errors" not in api.query("{me {id}}", login["sessionToken"])
    broker = api.register("broker4@example.test", role="BROKER")
    assert broker["user"]["brokerId"] and broker["user"]["investorId"] is None
    api.mutate(
        "createPortfolio",
        "CreatePortfolioInput",
        {"name": "No", "baseCurrency": "USD"},
        "id",
        token=broker["sessionToken"],
        code="FORBIDDEN",
    )
    api.mutate(
        "login",
        "LoginInput",
        {"contact": "new@example.test", "password": "wrong"},
        "sessionToken",
        token=None,
        code="UNAUTHENTICATED",
    )


def test_concurrent_requests_do_not_overdraw(api):
    pid = api.portfolio()
    api.funds(pid, amount="120")

    def buy(_):
        return api.query(
            "mutation($i:TradeInput!){buyAsset(input:$i){trade{id}}}",
            variables={
                "i": {
                    "portfolioId": pid,
                    "assetId": str(ASSET_ID),
                    "quantity": "1",
                    "operationId": str(uuid4()),
                }
            },
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(buy, range(2)))
    assert sum("errors" not in result for result in results) == 1, results
    assert (
        next(result for result in results if "errors" in result)["errors"][0]["extensions"]["code"]
        == "INVALID_INPUT"
    )


def test_projection_failure_and_repair(api, write_runtime, monkeypatch):
    from app.services.analytics.models import FundsFact, TradeFact
    from app.services.notifications.models import Notification
    from app.transport.clients import GrpcAnalyticsClient

    original = GrpcAnalyticsClient.sync_portfolio
    pid = api.portfolio()
    with monkeypatch.context() as patch:
        patch.setattr(
            GrpcAnalyticsClient,
            "sync_portfolio",
            lambda *_: (_ for _ in ()).throw(RuntimeError("projection unavailable")),
        )
        assert api.funds(pid)["status"] == "COMPLETED"
        assert api.trade(pid)["trade"]["type"] == "BUY"
    assert GrpcAnalyticsClient.sync_portfolio is original
    rebuild(write_runtime, write_runtime.demo_tokens["admin-token"])
    counts = (
        count(write_runtime, "analytics", TradeFact),
        count(write_runtime, "analytics", FundsFact),
        count(write_runtime, "notifications", Notification),
    )
    rebuild(write_runtime, write_runtime.demo_tokens["admin-token"])
    assert counts == (
        count(write_runtime, "analytics", TradeFact),
        count(write_runtime, "analytics", FundsFact),
        count(write_runtime, "notifications", Notification),
    )
    result = api.query(
        "query($p:ID!){portfolio(id:$p){portfolio{currentValue} analytics{currentValue cashBalance}}}",
        variables={"p": pid},
    )
    assert "errors" not in result, result
    assert (
        result["data"]["portfolio"]["portfolio"]["currentValue"]
        == result["data"]["portfolio"]["analytics"]["currentValue"]
    )


def test_report_period_and_missing_entities(api):
    api.mutate(
        "generateInvestmentReport",
        "GenerateReportInput",
        {"portfolioId": str(PORTFOLIO_ID), "period": {"from": "2026-11-01", "to": "2026-01-01"}},
        "id",
        code="INVALID_INPUT",
    )
    api.mutate(
        "updateAssetPrice",
        "UpdateAssetPriceInput",
        {"assetId": str(uuid4()), "newPrice": "10"},
        "id",
        token="broker-token",
        code="NOT_FOUND",
    )
    api.trade(uuid4(), code="NOT_FOUND")
    api.mutate(
        "createPortfolio",
        "CreatePortfolioInput",
        {"name": "   ", "baseCurrency": "USD"},
        "id",
        code="INVALID_INPUT",
    )
    api.mutate(
        "updateAssetPrice",
        "UpdateAssetPriceInput",
        {"assetId": str(ASSET_ID), "newPrice": "0"},
        "id",
        token="broker-token",
        code="INVALID_INPUT",
    )


def test_weighted_price_zero_position_and_queries(api):
    pid = api.portfolio()
    api.funds(pid, amount="2000")
    first = api.trade(pid, qty="2")
    api.mutate(
        "updateAssetPrice",
        "UpdateAssetPriceInput",
        {"assetId": str(ASSET_ID), "newPrice": "150"},
        "id",
        token="broker-token",
    )
    second = api.trade(pid, qty="1")
    assert Decimal(second["position"]["averagePrice"]) == 130
    assert second["position"]["id"] == first["position"]["id"]
    sold = api.trade(pid, qty="3", kind="sellAsset")
    assert Decimal(sold["position"]["quantity"]) == 0
    again = api.trade(pid, qty="1")
    assert (
        again["position"]["id"] == first["position"]["id"]
        and Decimal(again["position"]["averagePrice"]) == 150
    )
    result = api.query(
        "query($p:ID!){trades(portfolioId:$p,filter:{type:BUY},sort:{field:AMOUNT,direction:DESC},pagination:{limit:2}){nodes{amount type} totalCount pageInfo{hasNextPage}}}",
        variables={"p": pid},
    )
    assert "errors" not in result, result
    trades = result["data"]["trades"]
    assert trades["totalCount"] == 3 and trades["pageInfo"]["hasNextPage"]
    assert [Decimal(t["amount"]) for t in trades["nodes"]] == [Decimal(240), Decimal(150)]


def test_parallel_withdrawals_and_sales(api):
    pid = api.portfolio()
    api.funds(pid, amount="240")
    api.trade(pid, qty="1")

    def sell(_):
        return api.query(
            "mutation($i:TradeInput!){sellAsset(input:$i){trade{id}}}",
            variables={
                "i": {
                    "portfolioId": pid,
                    "assetId": str(ASSET_ID),
                    "quantity": "1",
                    "operationId": str(uuid4()),
                }
            },
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(sell, range(2)))
    assert sum("errors" not in r for r in results) == 1, results

    def withdraw(_):
        return api.query(
            "mutation($i:FundsOperationInput!){registerFundsOperation(input:$i){id}}",
            variables={
                "i": {
                    "portfolioId": pid,
                    "type": "WITHDRAW",
                    "amount": "240",
                    "currency": "USD",
                    "idempotencyKey": str(uuid4()),
                }
            },
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(withdraw, range(2)))
    assert sum("errors" not in r for r in results) == 1, results


def test_reports_are_immutable_and_notify_owner(api):
    report = api.mutate(
        "generateInvestmentReport",
        "GenerateReportInput",
        {"portfolioId": str(PORTFOLIO_ID), "period": {"from": "2026-01-01", "to": "2099-01-01"}},
        "id snapshot",
        token="admin-token",
    )
    api.mutate(
        "updateAssetPrice",
        "UpdateAssetPriceInput",
        {"assetId": str(ASSET_ID), "newPrice": "160"},
        "id",
        token="broker-token",
    )
    reports = api.query(
        "query($p:ID!){investmentReports(portfolioId:$p){id snapshot}}", variables={"p": str(PORTFOLIO_ID)}
    )
    assert next(r for r in reports["data"]["investmentReports"] if r["id"] == report["id"]) == report
    notifications = api.query("{notifications{objectId}}")["data"]["notifications"]
    assert report["id"] in [n["objectId"] for n in notifications]
    assert report["id"] not in [
        n["objectId"] for n in api.query("{notifications{objectId}}", "admin-token")["data"]["notifications"]
    ]


def test_price_and_projection_delivery_are_idempotent(api, write_runtime):
    from app.application.commands import Commands
    from app.services.analytics.models import PortfolioMetricSnapshot
    from app.services.catalog.models import OutboxEvent

    pid = api.portfolio()
    api.funds(pid)
    api.trade(pid)
    data = {"assetId": str(ASSET_ID), "newPrice": "160"}
    first = api.mutate(
        "updateAssetPrice",
        "UpdateAssetPriceInput",
        data,
        "id currentPrice priceVersion",
        token="broker-token",
    )
    before = count(write_runtime, "catalog", OutboxEvent)
    assert first == api.mutate(
        "updateAssetPrice",
        "UpdateAssetPriceInput",
        data,
        "id currentPrice priceVersion",
        token="broker-token",
    )
    assert before == count(write_runtime, "catalog", OutboxEvent)
    snapshots = count(write_runtime, "analytics", PortfolioMetricSnapshot)
    with write_runtime.command_lock, write_runtime.clients() as clients:
        commands = Commands(clients)
        actor = clients.accounts.validate_session(write_runtime.demo_tokens["investor-token"])
        commands.sync_portfolio(UUID(pid), actor)
        commands.sync_portfolio(UUID(pid), actor)
    assert count(write_runtime, "analytics", PortfolioMetricSnapshot) == snapshots
