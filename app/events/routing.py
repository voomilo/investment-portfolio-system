"""Subscriber business handlers. Every cross-service call uses the gRPC interfaces."""

from typing import Literal
from uuid import UUID

from pydantic import model_validator

from app.application.commands import Commands
from app.common.events import EventDTO
from app.common.schemas import DTO, AuthContext
from app.events.contracts import PAYLOADS

PUBLISHERS = {
    "accounts": {"UserAuthenticated"},
    "catalog": {"AssetCreated", "AssetPriceChanged"},
    "portfolio": {
        "PortfolioCreated",
        "TradeRegistered",
        "PositionChanged",
        "PortfolioValueChanged",
        "PortfolioReturnChanged",
    },
    "funds": {"FundsDeposited", "FundsWithdrawn"},
    "reports": {"InvestmentReportGenerated", "ReportGenerated"},
}
BACKGROUND = AuthContext(user_id=UUID(int=0), role="ADMIN", status="ACTIVE")


class Envelope(DTO):
    version: Literal[1] = 1
    source: str
    event: EventDTO

    @model_validator(mode="after")
    def publisher(self):
        if self.event.event_type not in PUBLISHERS.get(self.source, set()):
            raise ValueError("Invalid event publisher/type")
        PAYLOADS[self.event.event_type].model_validate(self.event.payload)
        return self


class EventRouter:
    def __init__(self, clients):
        self.clients = clients

    def handle(self, subscriber, envelope):
        event = envelope.event
        kind = event.event_type
        data = event.payload
        c = self.clients
        if subscriber == "portfolio":
            if kind == "AssetPriceChanged":
                c.portfolio.refresh_for_asset(UUID(data["asset_id"]))
            elif kind in ("FundsDeposited", "FundsWithdrawn"):
                c.portfolio.refresh_valuation(UUID(data["portfolio_id"]), BACKGROUND)
        elif subscriber == "analytics":
            if kind == "UserAuthenticated":
                c.analytics.record_activity(event)
            elif kind in ("AssetCreated", "AssetPriceChanged"):
                commands = Commands(c)
                commands._sync_asset(c.catalog.get_asset(UUID(data["asset_id"])))
            elif kind in (
                "PortfolioCreated",
                "TradeRegistered",
                "PositionChanged",
                "PortfolioValueChanged",
                "PortfolioReturnChanged",
                "FundsDeposited",
                "FundsWithdrawn",
            ):
                Commands(c).sync_portfolio(UUID(data["portfolio_id"]), BACKGROUND)
        elif subscriber == "notifications":
            if kind in (
                "PortfolioValueChanged",
                "PortfolioReturnChanged",
                "InvestmentReportGenerated",
                "ReportGenerated",
            ):
                if kind == "ReportGenerated":
                    event = event.model_copy(update={"event_type": "InvestmentReportGenerated"})
                c.notifications.receive(event)
        else:
            raise ValueError("Unknown subscriber")
