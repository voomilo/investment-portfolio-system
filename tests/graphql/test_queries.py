from decimal import Decimal
from uuid import uuid4

import pytest

from scripts.seed import ASSET_ID, FOREIGN_PORTFOLIO_ID, PORTFOLIO_ID, SECOND_PORTFOLIO_ID, ident

PERIOD = '{from: "2026-10-01", to: "2026-10-10"}'


def data(result):
    assert "errors" not in result, result
    return result["data"]


def code(result, expected):
    assert result["errors"][0]["extensions"]["code"] == expected, result


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_graphiql(client):
    response = client.get("/graphql", headers={"accept": "text/html"})
    assert response.status_code == 200 and "graphiql" in response.text.lower()


def test_me_profiles(query):
    me = data(query("{me {id name role status investorId brokerId}}"))["me"]
    assert me["role"] == "INVESTOR" and me["status"] == "ACTIVE"
    assert me["investorId"] == str(ident("profile-investor"))
    assert me["investorId"] != me["id"] and me["brokerId"] is None
    broker = data(query("{me {brokerId investorId}}", "broker-token"))["me"]
    assert broker["brokerId"] == str(ident("profile-broker")) and broker["investorId"] is None


@pytest.mark.parametrize("token", [None, "wrong", ""])
def test_unauthenticated(query, token):
    code(query("{me {id}}", token), "UNAUTHENTICATED")


def test_assets_connection_sort_pagination(query):
    result = data(
        query(
            "{assets(filter:{status:ACTIVE},sort:{field:CURRENT_PRICE,direction:DESC},pagination:{limit:2,offset:1}) {nodes {id currentPrice category {name}} totalCount pageInfo {limit offset hasNextPage}}}"
        )
    )["assets"]
    assert [Decimal(a["currentPrice"]) for a in result["nodes"]] == [100, 55]
    assert result["totalCount"] == 4
    assert result["pageInfo"] == {"limit": 2, "offset": 1, "hasNextPage": True}


def test_asset_category_filter(query):
    result = data(
        query(
            f'{{assets(filter:{{categoryId:"{ident("category-bonds")}"}}) {{nodes {{ticker}} totalCount}}}}'
        )
    )["assets"]
    assert result == {"nodes": [{"ticker": "BOND"}], "totalCount": 1}


def test_empty_page_preserves_total(query):
    result = data(query("{assets(pagination:{offset:100}) {nodes {id} totalCount pageInfo {hasNextPage}}}"))[
        "assets"
    ]
    assert result["nodes"] == [] and result["totalCount"] == 5
    assert result["pageInfo"]["hasNextPage"] is False


def test_asset_by_id(query):
    result = data(
        query(
            "query($id:ID!){asset(id:$id){id ticker currentPrice priceVersion updatedAt currency status}}",
            variables={"id": str(ASSET_ID)},
        )
    )["asset"]
    assert result["ticker"] == "DEMO" and Decimal(result["currentPrice"]) == 120
    assert result["updatedAt"].endswith("+00:00")


@pytest.mark.parametrize("field,selection", [("asset", "id"), ("portfolio", "portfolio {id}")])
def test_nullable_object_missing_as_in_lr2(query, field, selection):
    assert data(query(f'{{{field}(id:"{uuid4()}") {{{selection}}}}}'))[field] is None


def test_my_portfolios(query):
    rows = data(query("{myPortfolios {id name currentValue currentReturn}}"))["myPortfolios"]
    assert {p["id"] for p in rows} == {str(PORTFOLIO_ID), str(SECOND_PORTFOLIO_ID)}
    second = next(p for p in rows if p["id"] == str(SECOND_PORTFOLIO_ID))
    assert Decimal(second["currentReturn"]) == Decimal("0.08")


def test_foreign_portfolio_forbidden(query):
    code(query(f'{{portfolio(id:"{FOREIGN_PORTFOLIO_ID}") {{portfolio {{id}}}}}}'), "FORBIDDEN")


def test_aggregated_portfolio_details(query):
    details = data(
        query(
            f'{{portfolio(id:"{PORTFOLIO_ID}") {{portfolio {{id currentValue currentReturn}} positions {{quantity averagePrice currentPrice currentValue asset {{ticker category {{name}}}}}} analytics {{currentValue returnRate tradeVolume netFundsFlow investmentBase cashBalance netAssetValue financialResult allocation {{currentValue weight}}}} reports {{id period {{from to}} snapshot}}}}}}'
        )
    )["portfolio"]
    assert Decimal(details["portfolio"]["currentValue"]) == 1700
    assert sum(Decimal(p["currentValue"]) for p in details["positions"]) == 1700
    a = details["analytics"]
    assert a["currentValue"] == details["portfolio"]["currentValue"]
    assert Decimal(a["tradeVolume"]) == 1900 and Decimal(a["netFundsFlow"]) == 1500
    assert Decimal(a["investmentBase"]) == 1500 and Decimal(a["cashBalance"]) == 0
    assert Decimal(a["netAssetValue"]) == 1700 and Decimal(a["financialResult"]) == 200
    assert abs(sum(Decimal(p["weight"]) for p in a["allocation"]) - 1) < Decimal("1e-20")
    assert details["reports"][0]["snapshot"]["currentValue"] == "1700.00"


def test_trades_filter_sort_page(query):
    result = data(
        query(
            f'{{trades(portfolioId:"{PORTFOLIO_ID}",filter:{{type:BUY,assetId:"{ASSET_ID}",dateFrom:"2026-10-01",dateTo:"2026-10-03"}},sort:{{field:AMOUNT,direction:DESC}},pagination:{{limit:1}}) {{nodes {{id type amount asset {{ticker}}}} totalCount pageInfo {{hasNextPage}}}}}}'
        )
    )["trades"]
    assert len(result["nodes"]) == 1 and result["totalCount"] == 1
    assert result["nodes"][0]["type"] == "BUY" and Decimal(result["nodes"][0]["amount"]) == 1200
    assert result["pageInfo"]["hasNextPage"] is False


def test_trade_sell(query):
    rows = data(
        query(f'{{trades(portfolioId:"{PORTFOLIO_ID}",filter:{{type:SELL}}) {{nodes {{type quantity}}}}}}')
    )["trades"]["nodes"]
    assert len(rows) == 1 and Decimal(rows[0]["quantity"]) == 2


def test_funds(query):
    rows = data(query(f'{{fundsOperations(portfolioId:"{PORTFOLIO_ID}") {{type amount currency}}}}'))[
        "fundsOperations"
    ]
    assert {row["type"] for row in rows} == {"DEPOSIT", "WITHDRAW"}


def test_funds_inclusive_period(query):
    rows = data(
        query(
            f'{{fundsOperations(portfolioId:"{PORTFOLIO_ID}",period:{{from:"2026-10-06",to:"2026-10-06"}}) {{type amount}}}}'
        )
    )["fundsOperations"]
    assert rows == [{"type": "WITHDRAW", "amount": "200.00"}]


def test_analytics_period_does_not_change_investment_base(query):
    result = data(
        query(
            f'{{portfolioAnalytics(portfolioId:"{PORTFOLIO_ID}",period:{{from:"2026-10-04",to:"2026-10-10"}}) {{currentValue returnRate tradeVolume netFundsFlow investmentBase}}}}'
        )
    )["portfolioAnalytics"]
    assert Decimal(result["tradeVolume"]) == 200 and Decimal(result["netFundsFlow"]) == -200
    assert Decimal(result["investmentBase"]) == 1500 and Decimal(result["returnRate"]) == Decimal(
        "0.13333333"
    )


def test_analytics_empty_flow_period_keeps_current_metrics(query):
    result = data(
        query(
            f'{{portfolioAnalytics(portfolioId:"{PORTFOLIO_ID}",period:{{from:"2026-09-01",to:"2026-09-30"}}) {{currentValue tradeVolume netFundsFlow investmentBase}}}}'
        )
    )["portfolioAnalytics"]
    assert Decimal(result["currentValue"]) == 1700 and Decimal(result["investmentBase"]) == 1500
    assert Decimal(result["tradeVolume"]) == Decimal(result["netFundsFlow"]) == 0


def test_reports(query):
    assert (
        len(
            data(query(f'{{investmentReports(portfolioId:"{PORTFOLIO_ID}") {{id status generatedAt}}}}'))[
                "investmentReports"
            ]
        )
        == 1
    )


def test_notifications(query):
    all_rows = data(query("{notifications {id text status objectId readAt}}"))["notifications"]
    unread = data(query("{notifications(unreadOnly:true) {id status}}"))["notifications"]
    assert len(all_rows) == 2 and len(unread) == 1 and unread[0]["status"] == "UNREAD"


def test_users_investor_forbidden(query):
    code(query("{users {id}}"), "FORBIDDEN")


def test_admin_users(query):
    rows = data(query("{users(filter:{role:INVESTOR,status:ACTIVE}) {role id investorId}}", "admin-token"))[
        "users"
    ]
    assert len(rows) == 2 and all(r["role"] == "INVESTOR" and r["investorId"] for r in rows)


def test_admin_aggregate(query):
    assert len(data(query("{myPortfolios {id}}", "admin-token"))["myPortfolios"]) == 3


@pytest.mark.parametrize(
    "field",
    [
        'trades(portfolioId:"%s") {nodes {id}}',
        'fundsOperations(portfolioId:"%s") {id}',
        'investmentReports(portfolioId:"%s") {id}',
        'portfolioAnalytics(portfolioId:"%s",period:' + PERIOD + ") {currentValue}",
    ],
)
def test_related_data_forbidden(query, field):
    code(query("{" + field % FOREIGN_PORTFOLIO_ID + "}"), "FORBIDDEN")


@pytest.mark.parametrize(
    "field",
    [
        "assets(sort:{field:UNKNOWN}) {nodes {id}}",
        "assets(sort:{direction:SIDEWAYS}) {nodes {id}}",
        "assets(filter:{status:INVALID}) {nodes {id}}",
        "assets(pagination:{limit:0}) {nodes {id}}",
        "assets(pagination:{offset:-1}) {nodes {id}}",
        "assets(pagination:{limit:101}) {nodes {id}}",
        'asset(id:"bad-uuid") {id}',
        'trades(portfolioId:"%s",filter:{type:INVALID}) {nodes {id}}' % PORTFOLIO_ID,
        'trades(portfolioId:"%s",sort:{field:UNKNOWN}) {nodes {id}}' % PORTFOLIO_ID,
        'trades(portfolioId:"%s",filter:{dateFrom:"2026-10-10",dateTo:"2026-10-01"}) {nodes {id}}'
        % PORTFOLIO_ID,
        'fundsOperations(portfolioId:"%s",period:{from:"2026-10-10",to:"2026-10-01"}) {id}' % PORTFOLIO_ID,
        'portfolioAnalytics(portfolioId:"%s") {currentValue}' % PORTFOLIO_ID,
        'portfolioAnalytics(portfolioId:"%s",period:{to:"2026-09-01"}) {currentValue}' % PORTFOLIO_ID,
    ],
)
def test_invalid_input(query, field):
    code(query("{" + field + "}"), "INVALID_INPUT")


def test_broker_permissions(query):
    data(query("{assets {nodes {ticker}} me {role}}", "broker-token"))
    result = data(query(f'{{trades(portfolioId:"{PORTFOLIO_ID}") {{nodes {{id}}}}}}', "broker-token"))[
        "trades"
    ]
    assert len(result["nodes"]) == 3
    code(query(f'{{portfolio(id:"{PORTFOLIO_ID}") {{portfolio {{id}}}}}}', "broker-token"), "FORBIDDEN")
    code(query("{users {id}}", "broker-token"), "FORBIDDEN")


def test_internal_error_masked(query, monkeypatch):
    from app.transport.clients import GrpcCatalogClient

    def broken(*args, **kwargs):
        raise RuntimeError("secret SQL server connection string")

    monkeypatch.setattr(GrpcCatalogClient, "list_assets", broken)
    result = query("{assets {nodes {id}}}")
    code(result, "INTERNAL_ERROR")
    assert "secret" not in str(result)


def test_aggregation_uses_mock_contracts(query, monkeypatch):
    from app.transport.clients import (
        GrpcAccountsClient,
        GrpcAnalyticsClient,
        GrpcCatalogClient,
        GrpcFundsClient,
        GrpcPortfolioClient,
        GrpcReportsClient,
    )

    calls = []
    for cls, name in [
        (GrpcAccountsClient, "validate_session"),
        (GrpcPortfolioClient, "get_portfolio"),
        (GrpcPortfolioClient, "get_positions"),
        (GrpcCatalogClient, "get_assets"),
        (GrpcFundsClient, "get_funds_summary"),
        (GrpcAnalyticsClient, "get_portfolio_analytics"),
        (GrpcReportsClient, "list_reports"),
    ]:
        original = getattr(cls, name)

        def spy(self, *args, _original=original, _name=name, **kwargs):
            calls.append(_name)
            return _original(self, *args, **kwargs)

        monkeypatch.setattr(cls, name, spy)
    data(
        query(
            f'{{portfolio(id:"{PORTFOLIO_ID}") {{portfolio {{id}} positions {{asset {{ticker}}}} analytics {{currentValue}} reports {{id}}}}}}'
        )
    )
    assert len(calls) < 50  # P -> F -> P access terminates without recursive valuation.
    assert {
        "validate_session",
        "get_portfolio",
        "get_positions",
        "get_assets",
        "get_funds_summary",
        "get_portfolio_analytics",
        "list_reports",
    } <= set(calls)
