from uuid import NAMESPACE_URL, uuid4, uuid5

from sqlalchemy import select

from app.common.repository import WriteRepository
from app.common.schemas import period_conditions
from app.services.analytics.models import (
    AssetDimension,
    FundsFact,
    PortfolioMetricSnapshot,
    PositionProjection,
    TradeFact,
    UserActivityFact,
)


class AnalyticsRepository(WriteRepository):
    def __init__(self, session):
        self.session = session

    def snapshot(self, portfolio_id, period=None):
        stmt = select(PortfolioMetricSnapshot).where(PortfolioMetricSnapshot.portfolio_id == portfolio_id)
        # Period filters flows and turnover; valuation is the latest current snapshot.
        return self.session.scalar(
            stmt.order_by(
                PortfolioMetricSnapshot.source_version.desc(), PortfolioMetricSnapshot.recorded_at.desc()
            ).limit(1)
        )

    def positions(self, portfolio_id):
        return list(
            self.session.scalars(
                select(PositionProjection)
                .where(PositionProjection.portfolio_id == portfolio_id)
                .order_by(PositionProjection.asset_id)
            )
        )

    def trade_facts(self, portfolio_id, period):
        return list(
            self.session.scalars(
                select(TradeFact).where(
                    TradeFact.portfolio_id == portfolio_id, *period_conditions(TradeFact.occurred_at, period)
                )
            )
        )

    def funds_facts(self, portfolio_id, period):
        return list(
            self.session.scalars(
                select(FundsFact).where(
                    FundsFact.portfolio_id == portfolio_id, *period_conditions(FundsFact.occurred_at, period)
                )
            )
        )

    def assets(self, asset_ids):
        return {
            a.asset_id: a
            for a in self.session.scalars(
                select(AssetDimension).where(AssetDimension.asset_id.in_(asset_ids))
            )
        }

    def sync_asset(self, data):
        with self.atomic():
            row = self.session.get(AssetDimension, data.asset_id)
            if row is None:
                self.add(AssetDimension(**data.model_dump()))
            elif row.price_version <= data.price_version:
                for key, value in data.model_dump().items():
                    setattr(row, key, value)

    def sync_portfolio(self, data):
        with self.atomic():
            latest = self.snapshot(data.portfolio_id)
            if latest and latest.source_version > data.source_version:
                return
            for item in data.positions:
                row = self.session.get(PositionProjection, (data.portfolio_id, item.asset_id))
                values = dict(
                    portfolio_id=data.portfolio_id, source_version=data.source_version, **item.model_dump()
                )
                if row is None:
                    self.add(PositionProjection(**values))
                else:
                    for key, value in values.items():
                        setattr(row, key, value)
            for items, model, key, prefix in (
                (data.trades, TradeFact, "deal_id", "trade"),
                (data.funds, FundsFact, "operation_id", "funds"),
            ):
                for item in items:
                    if (
                        self.session.scalar(select(model).where(getattr(model, key) == getattr(item, key)))
                        is None
                    ):
                        self.add(
                            model(
                                event_id=uuid5(NAMESPACE_URL, f"lab4/{prefix}/{getattr(item, key)}"),
                                portfolio_id=data.portfolio_id,
                                **item.model_dump(),
                            )
                        )
            if latest is None or latest.source_version < data.source_version:
                values = data.model_dump(exclude={"positions", "trades", "funds"})
                self.add(PortfolioMetricSnapshot(snapshot_id=uuid4(), **values))

    def record_activity(self, event):
        with self.atomic():
            if not self.session.get(UserActivityFact, event.event_id):
                from uuid import UUID

                self.add(
                    UserActivityFact(
                        event_id=event.event_id,
                        user_id=UUID(event.payload["user_id"]),
                        role=event.payload["role"],
                        occurred_at=event.created_at,
                    )
                )
