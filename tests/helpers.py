from uuid import uuid4

from scripts.seed import ASSET_ID


class API:
    def __init__(self, client):
        self.client = client

    def query(self, text, token="investor-token", variables=None):
        token = self.client.app.state.runtime.demo_tokens.get(token, token)
        response = self.client.post(
            "/graphql",
            json={"query": text, "variables": variables},
            headers={"Authorization": f"Bearer {token}"} if token else {},
        )
        if "mutation" in text and hasattr(self.client.app.state.runtime, "test_events"):
            self.client.app.state.runtime.test_events.drain()
        assert response.status_code == 200, response.text
        return response.json()

    def mutate(self, name, input_type, data, fields, token="investor-token", code=None):
        result = self.query(
            f"mutation($input:{input_type}!) {{{name}(input:$input) {{{fields}}}}}", token, {"input": data}
        )
        if code:
            assert result["errors"][0]["extensions"]["code"] == code, result
            return result
        assert "errors" not in result, result
        return result["data"][name]

    def portfolio(self, token="investor-token"):
        return self.mutate(
            "createPortfolio",
            "CreatePortfolioInput",
            {"name": "Lab 4", "baseCurrency": "USD"},
            "id currentValue currentReturn",
            token,
        )["id"]

    def funds(self, pid, amount="1000", kind="DEPOSIT", key=None, **kwargs):
        return self.mutate(
            "registerFundsOperation",
            "FundsOperationInput",
            {
                "portfolioId": str(pid),
                "amount": amount,
                "type": kind,
                "currency": "USD",
                "idempotencyKey": key or str(uuid4()),
            },
            "id amount status",
            **kwargs,
        )

    def trade(self, pid, qty="2", kind="buyAsset", aid=ASSET_ID, key=None, **kwargs):
        return self.mutate(
            kind,
            "TradeInput",
            {
                "portfolioId": str(pid),
                "assetId": str(aid),
                "quantity": qty,
                "operationId": str(key or uuid4()),
            },
            "trade {id amount type} position {id quantity averagePrice currentPrice} portfolio {id currentValue currentReturn}",
            **kwargs,
        )

    def register(self, contact="new@example.test", role="INVESTOR", **kwargs):
        return self.mutate(
            "register",
            "RegisterInput",
            {"name": "New user", "contact": contact, "password": "strong-password", "role": role},
            "sessionToken user {id role investorId brokerId}",
            token=None,
            **kwargs,
        )
