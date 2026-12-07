"""Replace only demo contents in all seven configured databases. Schema stays intact."""

from datetime import date, datetime
from decimal import Decimal as D
from hashlib import pbkdf2_hmac
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy.orm import Session

from app.bootstrap import Runtime
from app.common.database import utcnow
from app.common.finance import calculate_valuation, position_value, same_currency
from app.services.accounts import models as a
from app.services.analytics import models as x
from app.services.catalog import models as c
from app.services.funds import models as f
from app.services.notifications import models as n
from app.services.portfolio import models as p
from app.services.reports import models as r


def ident(name: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"lab3-investment/{name}")


PORTFOLIO_ID = ident("portfolio-main")
SECOND_PORTFOLIO_ID = ident("portfolio-second")
FOREIGN_PORTFOLIO_ID = ident("portfolio-foreign")
ASSET_ID = ident("asset-stock")
VALUED_AT = datetime(2026, 10, 10, 12)


def seed(runtime=None):
    owned = runtime is None
    runtime = runtime or Runtime()
    maintenance = None
    if hasattr(runtime.session_store, "client"):
        maintenance = runtime.session_store.client.lock(
            runtime.settings.redis_session_prefix + "maintenance", timeout=300, blocking_timeout=0
        )
        if not maintenance.acquire():
            raise RuntimeError("Другое начальное заполнение уже выполняется")
    try:
        # Destructive reset is intentional for this explicit demo seed command.
        for name, engine in runtime.engines.items():
            with engine.begin() as connection:
                for table in reversed(runtime.metadata[name].sorted_tables):
                    connection.execute(table.delete())

        with Session(runtime.engines["accounts"]) as session, session.begin():
            for number, code in enumerate(("INVESTOR", "BROKER", "ADMIN"), 1):
                session.add(a.Role(role_id=number, code=code, name=code))
            session.flush()
            for login, role in (("investor", 1), ("broker", 2), ("admin", 3), ("other-investor", 1)):
                user = a.User(
                    user_id=ident(login),
                    role_id=role,
                    name={
                        "investor": "Анна Инвестор",
                        "broker": "Борис Брокер",
                        "admin": "Администратор",
                        "other-investor": "Другой инвестор",
                    }[login],
                    contact=f"{login}@demo.local",
                    status="ACTIVE",
                    created_at=utcnow(),
                    password_hash="pbkdf2_sha256$100000$demo$"
                    + pbkdf2_hmac("sha256", b"demo-password", b"demo", 100000).hex(),
                )
                session.add(user)
                session.flush()
                if role == 1:
                    session.add(
                        a.InvestorProfile(investor_id=ident(f"profile-{login}"), user_id=user.user_id)
                    )
                if role == 2:
                    session.add(
                        a.BrokerProfile(
                            broker_id=ident("profile-broker"), user_id=user.user_id, status="ACTIVE"
                        )
                    )

        # Resolve both identity namespaces through A, never from a client-supplied investor_id.
        # Real signed JWTs and active sessions, never fixed bearer-token aliases.
        from app.services.accounts.schemas import LoginCommand

        runtime.demo_tokens = {}
        with runtime.clients() as clients:
            for login in ("investor", "broker", "admin", "other-investor"):
                auth = clients.accounts.login(
                    LoginCommand(contact=f"{login}@demo.local", password="demo-password")
                )
                runtime.demo_tokens[f"{login}-token"] = auth.session_token
            actors = {
                login: clients.accounts.validate_session(runtime.demo_tokens[f"{login}-token"])
                for login in ("investor", "other-investor")
            }
        if any(actor.investor_id is None for actor in actors.values()):
            raise ValueError("Для начальных портфелей нужен профиль инвестора в A")

        assets = [
            c.Asset(
                asset_id=ASSET_ID,
                category_id=ident("category-stocks"),
                ticker="DEMO",
                name="Демо Акции",
                current_price=D(120),
                currency="USD",
                status="ACTIVE",
                price_version=2,
                updated_at=VALUED_AT,
            ),
            c.Asset(
                asset_id=ident("asset-bond"),
                category_id=ident("category-bonds"),
                ticker="BOND",
                name="Демо Облигации",
                current_price=D(100),
                currency="USD",
                status="ACTIVE",
                price_version=1,
                updated_at=VALUED_AT,
            ),
            c.Asset(
                asset_id=ident("asset-growth"),
                category_id=ident("category-stocks"),
                ticker="GROW",
                name="Рост",
                current_price=D(55),
                currency="USD",
                status="ACTIVE",
                price_version=2,
                updated_at=VALUED_AT,
            ),
            c.Asset(
                asset_id=ident("asset-suspended"),
                category_id=ident("category-stocks"),
                ticker="PAUSE",
                name="Приостановленный инструмент",
                current_price=D(10),
                currency="USD",
                status="INACTIVE",
                price_version=1,
                updated_at=VALUED_AT,
            ),
        ]
        assets.append(
            c.Asset(
                asset_id=ident("asset-eur"),
                category_id=ident("category-stocks"),
                ticker="EURO",
                name="Инструмент в евро",
                current_price=D(50),
                currency="EUR",
                status="ACTIVE",
                price_version=1,
                updated_at=VALUED_AT,
            )
        )
        with Session(runtime.engines["catalog"], expire_on_commit=False) as session, session.begin():
            session.add_all(
                [
                    c.AssetCategory(category_id=ident("category-stocks"), name="Акции", is_active=True),
                    c.AssetCategory(category_id=ident("category-bonds"), name="Облигации", is_active=True),
                ]
            )
            session.flush()
            session.add_all(assets)

        portfolios = [
            p.Portfolio(
                portfolio_id=PORTFOLIO_ID,
                investor_id=actors["investor"].investor_id,
                owner_user_id=actors["investor"].user_id,
                name="Основной",
                base_currency="USD",
                status="ACTIVE",
                current_value=D(1700),
                current_return=D("0.13333333"),
                valuation_version=2,
                updated_at=VALUED_AT,
            ),
            p.Portfolio(
                portfolio_id=SECOND_PORTFOLIO_ID,
                investor_id=actors["investor"].investor_id,
                owner_user_id=actors["investor"].user_id,
                name="Рост",
                base_currency="USD",
                status="ACTIVE",
                current_value=D(220),
                current_return=D("0.08"),
                valuation_version=2,
                updated_at=VALUED_AT,
            ),
            p.Portfolio(
                portfolio_id=FOREIGN_PORTFOLIO_ID,
                investor_id=actors["other-investor"].investor_id,
                owner_user_id=actors["other-investor"].user_id,
                name="Чужой",
                base_currency="USD",
                status="ACTIVE",
                current_value=D(120),
                current_return=D("0.2"),
                valuation_version=2,
                updated_at=VALUED_AT,
            ),
        ]
        portfolios_by_id = {p.portfolio_id: p for p in portfolios}
        assets_by_id = {a.asset_id: a for a in assets}
        positions = []
        trades = []
        # Main: BUY 12 stocks, SELL 2 stocks, BUY 5 bonds. Net invested = 1500.
        specs = [
            (PORTFOLIO_ID, ASSET_ID, 10, 100, 120),
            (PORTFOLIO_ID, ident("asset-bond"), 5, 100, 100),
            (SECOND_PORTFOLIO_ID, ident("asset-growth"), 4, 50, 55),
            (FOREIGN_PORTFOLIO_ID, ASSET_ID, 1, 100, 120),
        ]
        for index, (pid, aid, quantity, avg, last) in enumerate(specs):
            same_currency(assets_by_id[aid].currency, portfolios_by_id[pid].base_currency)
            positions.append(
                p.PortfolioPosition(
                    position_id=ident(f"position-{index}"),
                    portfolio_id=pid,
                    asset_id=aid,
                    quantity=D(quantity),
                    avg_price=D(avg),
                    last_price=D(last),
                    last_price_version=1 if aid == ident("asset-bond") else 2,
                    updated_at=VALUED_AT,
                )
            )
            trades.append(
                p.Trade(
                    deal_id=ident(f"buy-{index}"),
                    portfolio_id=pid,
                    asset_id=aid,
                    trade_type="BUY",
                    quantity=D(12 if index == 0 else quantity),
                    deal_price=D(avg),
                    currency="USD",
                    broker_id=ident("profile-broker"),
                    status="COMPLETED",
                    operation_id=ident(f"trade-op-{index}"),
                    occurred_at=datetime(2026, 10, 2, 12),
                )
            )
        trades.append(
            p.Trade(
                deal_id=ident("sell-main"),
                portfolio_id=PORTFOLIO_ID,
                asset_id=ASSET_ID,
                trade_type="SELL",
                quantity=D(2),
                deal_price=D(100),
                currency="USD",
                broker_id=ident("profile-broker"),
                status="COMPLETED",
                operation_id=ident("sell-op"),
                occurred_at=datetime(2026, 10, 5, 12),
            )
        )
        with Session(runtime.engines["portfolio"], expire_on_commit=False) as session, session.begin():
            session.add_all(portfolios)
            session.flush()
            session.add_all(positions + trades)

        operations = []
        for index, (pid, kind, amount, login, day) in enumerate(
            [
                (PORTFOLIO_ID, "DEPOSIT", 1700, "investor", 1),
                (PORTFOLIO_ID, "WITHDRAW", 200, "investor", 6),
                (SECOND_PORTFOLIO_ID, "DEPOSIT", 250, "investor", 1),
                (FOREIGN_PORTFOLIO_ID, "DEPOSIT", 100, "other-investor", 1),
            ]
        ):
            same_currency("USD", portfolios_by_id[pid].base_currency)
            operations.append(
                f.FundsOperation(
                    operation_id=ident(f"funds-{index}"),
                    portfolio_id=pid,
                    actor_user_id=ident(login),
                    operation_type=kind,
                    amount=D(amount),
                    currency="USD",
                    status="COMPLETED",
                    idempotency_key=f"demo-{index}",
                    occurred_at=datetime(2026, 10, day, 10),
                )
            )
        with Session(runtime.engines["funds"], expire_on_commit=False) as session, session.begin():
            session.add_all(operations)

        valuations = {}
        for portfolio in portfolios:
            pid = portfolio.portfolio_id
            valuations[pid] = calculate_valuation(
                sum(
                    (
                        position_value(pos.quantity, pos.last_price)
                        for pos in positions
                        if pos.portfolio_id == pid
                    ),
                    D(0),
                ),
                sum(
                    (
                        position_value(t.quantity, t.deal_price)
                        for t in trades
                        if t.portfolio_id == pid and t.trade_type == "BUY"
                    ),
                    D(0),
                ),
                sum(
                    (
                        position_value(t.quantity, t.deal_price)
                        for t in trades
                        if t.portfolio_id == pid and t.trade_type == "SELL"
                    ),
                    D(0),
                ),
                sum(
                    (
                        op.amount
                        for op in operations
                        if op.portfolio_id == pid and op.operation_type == "DEPOSIT"
                    ),
                    D(0),
                ),
                sum(
                    (
                        op.amount
                        for op in operations
                        if op.portfolio_id == pid and op.operation_type == "WITHDRAW"
                    ),
                    D(0),
                ),
            )
            if (
                valuations[pid].current_value != portfolio.current_value
                or valuations[pid].return_rate != portfolio.current_return
            ):
                raise ValueError("Несогласованные начальные финансовые показатели")

        with Session(runtime.engines["reports"]) as session, session.begin():
            session.add(
                r.InvestmentReport(
                    report_id=ident("report-main"),
                    portfolio_id=PORTFOLIO_ID,
                    requested_by=ident("investor"),
                    period_start=date(2026, 10, 1),
                    period_end=date(2026, 10, 10),
                    generated_at=VALUED_AT,
                    status="READY",
                    snapshot_json={
                        "currentValue": "1700.00",
                        "returnRate": "0.13333333",
                        "tradeVolume": "1900.00",
                        "netFundsFlow": "1500.00",
                        "currency": "USD",
                        "investmentBase": "1500.00",
                        "cashBalance": "0.00",
                        "netAssetValue": "1700.00",
                        "financialResult": "200.00",
                    },
                )
            )

        # Seed the future outbox envelopes and materialised N rows, without Kafka or consumers.
        notices = [
            (PORTFOLIO_ID, "ReportGenerated", "REPORT_READY", "Отчёт готов", "REPORT", ident("report-main")),
            (
                PORTFOLIO_ID,
                "PortfolioValueChanged",
                "PORTFOLIO_VALUE_CHANGED",
                "Стоимость портфеля обновлена",
                "PORTFOLIO",
                PORTFOLIO_ID,
            ),
            (
                FOREIGN_PORTFOLIO_ID,
                "PortfolioReturnChanged",
                "PORTFOLIO_RETURN_CHANGED",
                "Доходность портфеля обновлена",
                "PORTFOLIO",
                FOREIGN_PORTFOLIO_ID,
            ),
        ]
        with Session(runtime.engines["notifications"]) as session, session.begin():
            for index, (pid, event_type, kind, text, object_type, object_id) in enumerate(notices):
                owner = portfolios_by_id[pid].owner_user_id
                event_id = ident(f"notification-event-{index}")
                session.add(
                    n.Notification(
                        notification_id=ident(f"notification-{index}"),
                        user_id=owner,
                        source_event_id=event_id,
                        type=kind,
                        text=text,
                        object_type=object_type,
                        object_id=object_id,
                        status="READ" if index == 1 else "UNREAD",
                        created_at=VALUED_AT,
                        read_at=VALUED_AT if index == 1 else None,
                    )
                )
                source = "reports" if event_type == "ReportGenerated" else "portfolio"
                model = r.OutboxEvent if source == "reports" else p.OutboxEvent
                payload = {
                    "portfolio_id": str(pid),
                    "owner_user_id": str(owner),
                    "currency": portfolios_by_id[pid].base_currency,
                }
                if source == "reports":
                    payload["report_id"] = str(object_id)
                else:
                    payload.update(
                        {
                            "new_value": str(valuations[pid].current_value),
                            "new_return": str(valuations[pid].return_rate),
                        }
                    )
                with Session(runtime.engines[source]) as publisher, publisher.begin():
                    publisher.add(
                        model(
                            event_id=event_id,
                            aggregate_id=object_id,
                            aggregate_version=2,
                            event_type=event_type,
                            payload=payload,
                            created_at=VALUED_AT,
                        )
                    )

        with Session(runtime.engines["analytics"]) as session, session.begin():
            for asset in assets:
                session.add(
                    x.AssetDimension(
                        asset_id=asset.asset_id,
                        category_id=asset.category_id,
                        currency=asset.currency,
                        current_price=asset.current_price,
                        price_version=asset.price_version,
                        status=asset.status,
                        updated_at=VALUED_AT,
                    )
                )
            for position in positions:
                session.add(
                    x.PositionProjection(
                        portfolio_id=position.portfolio_id,
                        asset_id=position.asset_id,
                        quantity=position.quantity,
                        avg_price=position.avg_price,
                        source_version=portfolios_by_id[position.portfolio_id].valuation_version,
                        updated_at=VALUED_AT,
                    )
                )
            for trade in trades:
                session.add(
                    x.TradeFact(
                        event_id=ident(f"event-{trade.deal_id}"),
                        deal_id=trade.deal_id,
                        portfolio_id=trade.portfolio_id,
                        asset_id=trade.asset_id,
                        trade_type=trade.trade_type,
                        amount=position_value(trade.quantity, trade.deal_price),
                        occurred_at=trade.occurred_at,
                    )
                )
            for op in operations:
                session.add(
                    x.FundsFact(
                        event_id=ident(f"event-{op.operation_id}"),
                        operation_id=op.operation_id,
                        portfolio_id=op.portfolio_id,
                        operation_type=op.operation_type,
                        amount=op.amount,
                        currency=op.currency,
                        occurred_at=op.occurred_at,
                    )
                )
            for portfolio in portfolios:
                session.add(
                    x.PortfolioMetricSnapshot(
                        snapshot_id=ident(f"snapshot-{portfolio.portfolio_id}"),
                        portfolio_id=portfolio.portfolio_id,
                        base_currency=portfolio.base_currency,
                        current_value=portfolio.current_value,
                        return_rate=portfolio.current_return,
                        source_version=portfolio.valuation_version,
                        recorded_at=VALUED_AT,
                    )
                )
            for login, role in [("investor", "INVESTOR"), ("broker", "BROKER"), ("admin", "ADMIN")]:
                session.add(
                    x.UserActivityFact(
                        event_id=ident(f"activity-{login}"),
                        user_id=ident(login),
                        role=role,
                        occurred_at=VALUED_AT,
                    )
                )

        print(
            "Seed completed. Login: <investor|broker|admin|other-investor>@demo.local; password: demo-password"
        )
        print(f"portfolioId: {PORTFOLIO_ID}; assetId: {ASSET_ID}")
    finally:
        if maintenance:
            maintenance.release()
        if owned:
            runtime.dispose()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--renew-sessions", action="store_true", help="Removed in LR5: obtain a new JWT through login"
    )
    args = parser.parse_args()
    if args.renew_sessions:
        parser.error("JWT не продлевается: выполните login повторно. Данные не изменены.")
    seed()
