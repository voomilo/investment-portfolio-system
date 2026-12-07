from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import MetaData, Table, select
from sqlalchemy.orm import Session

from app.bootstrap import SERVICES, Runtime
from app.common.config import Settings
from app.common.enums import Role
from app.common.schemas import AuthContext
from app.services.accounts import models as a
from app.services.analytics.models import AssetDimension, PortfolioMetricSnapshot, PositionProjection
from app.services.catalog import models as c
from app.services.portfolio.models import Portfolio, PortfolioPosition
from scripts.migrate import migrate
from tests.fakes import MemorySessionStore


def test_upgrade_populated_0001_preserves_data_and_backfills_through_clients(tmp_path):
    runtime = Runtime(
        Settings(
            _env_file=None,
            jwt_secret="test-only-signing-key-with-at-least-32-characters",
            **{
                f"db_{letter}_url": f"sqlite:///{(tmp_path / (letter + '.db')).as_posix()}"
                for letter in SERVICES.values()
            },
        ),
        session_store=MemorySessionStore(),
    )
    uid, iid, pid, aid, cid = uuid4(), uuid4(), uuid4(), uuid4(), uuid4()
    now = datetime(2026, 10, 10)
    try:
        runtime.start_test_servers()
        migrate(runtime, revision="0001")
        with Session(runtime.engines["accounts"]) as session, session.begin():
            session.add(a.Role(role_id=1, code="INVESTOR", name="Investor"))
            session.flush()
            session.add(
                a.User(
                    user_id=uid,
                    role_id=1,
                    name="Existing user",
                    contact="existing@example.test",
                    password_hash="hash",
                    status="ACTIVE",
                    created_at=now,
                )
            )
            session.flush()
            session.add(a.InvestorProfile(investor_id=iid, user_id=uid))
        with Session(runtime.engines["catalog"]) as session, session.begin():
            session.add(c.AssetCategory(category_id=cid, name="Existing category", is_active=True))
            session.flush()
            session.add(
                c.Asset(
                    asset_id=aid,
                    category_id=cid,
                    ticker="OLD",
                    name="Old instrument",
                    current_price=12,
                    currency="EUR",
                    status="SUSPENDED",
                    price_version=9,
                    updated_at=now,
                )
            )

        def insert(service, table, values):
            engine = runtime.engines[service]
            original = Table(table, MetaData(), autoload_with=engine)
            # UUID columns in legacy SQLite are reflected as CHAR(32).
            values = {
                k: (v.hex if hasattr(v, "hex") and not isinstance(v, (str, bytes)) else v)
                for k, v in values.items()
            }
            with engine.begin() as connection:
                connection.execute(original.insert().values(**values))

        insert(
            "portfolio",
            "portfolio",
            dict(
                portfolio_id=pid,
                investor_id=iid,
                name="Existing portfolio",
                base_currency="EUR",
                status="ACTIVE",
                current_value=12,
                current_return=Decimal("0.2"),
                valuation_version=4,
                updated_at=now,
            ),
        )
        insert(
            "portfolio",
            "portfolio_position",
            dict(
                position_id=uuid4(),
                portfolio_id=pid,
                asset_id=aid,
                quantity=1,
                avg_price=10,
                last_price=12,
                last_price_version=9,
                updated_at=now,
            ),
        )
        insert(
            "analytics",
            "asset_dimension",
            dict(asset_id=aid, category_id=cid, currency="EUR", status="SUSPENDED", updated_at=now),
        )
        insert(
            "analytics",
            "position_projection",
            dict(portfolio_id=pid, asset_id=aid, quantity=1, avg_price=10, updated_at=now),
        )
        insert(
            "analytics",
            "portfolio_metric_snapshot",
            dict(
                snapshot_id=uuid4(),
                portfolio_id=pid,
                current_value=12,
                return_rate=Decimal("0.2"),
                source_version=4,
                recorded_at=now,
            ),
        )
        migrate(runtime)
        migrate(runtime)
        with Session(runtime.engines["portfolio"]) as session:
            portfolio = session.get(Portfolio, pid)
            assert portfolio.owner_user_id == uid and portfolio.investor_id == iid
            assert portfolio.name == "Existing portfolio" and portfolio.valuation_version == 4
            assert session.scalar(select(PortfolioPosition)).quantity == 1
        with Session(runtime.engines["analytics"]) as session:
            asset = session.get(AssetDimension, aid)
            assert asset.current_price == 12 and asset.price_version == 9 and asset.status == "INACTIVE"
            assert session.scalar(select(PositionProjection)).source_version == 0
            assert session.scalar(select(PortfolioMetricSnapshot)).base_currency == "EUR"
        # Ordinary access still validates both user and investor IDs after backfill.
        with runtime.clients() as clients:
            actor = AuthContext(user_id=uid, role=Role.INVESTOR, status="ACTIVE", investor_id=iid)
            assert clients.portfolio.validate_portfolio_access(pid, actor).owner_user_id == uid
    finally:
        runtime.dispose()
