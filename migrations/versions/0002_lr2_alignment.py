"""Align P/X read models with revised LR1/LR2; preserve existing business rows."""

import sqlalchemy as sa
from alembic import context, op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade(service):
    clients = context.config.attributes["clients"]
    bind = op.get_bind()
    if service == "catalog":
        assets = sa.table("asset", sa.column("status", sa.String(24)))
        bind.execute(assets.update().where(assets.c.status == "SUSPENDED").values(status="INACTIVE"))
    elif service == "portfolio":
        op.add_column("portfolio", sa.Column("owner_user_id", sa.Uuid(), nullable=True))
        portfolios = sa.table(
            "portfolio",
            sa.column("portfolio_id", sa.Uuid()),
            sa.column("investor_id", sa.Uuid()),
            sa.column("owner_user_id", sa.Uuid()),
        )
        rows = list(bind.execute(sa.select(portfolios.c.portfolio_id, portfolios.c.investor_id)))
        owners = clients.accounts.resolve_investor_users([r.investor_id for r in rows])
        for row in rows:
            if row.investor_id not in owners:
                raise ValueError(f"Профиль инвестора {row.investor_id} не найден в A; миграция остановлена")
            bind.execute(
                portfolios.update()
                .where(portfolios.c.portfolio_id == row.portfolio_id)
                .values(owner_user_id=owners[row.investor_id])
            )
        with op.batch_alter_table("portfolio") as batch:
            batch.alter_column("owner_user_id", existing_type=sa.Uuid(), nullable=False)
        op.create_index("ix_portfolio_owner_user_id", "portfolio", ["owner_user_id"])
    elif service == "analytics":
        op.add_column("asset_dimension", sa.Column("current_price", sa.Numeric(20, 8), nullable=True))
        op.add_column("asset_dimension", sa.Column("price_version", sa.BigInteger(), nullable=True))
        op.add_column(
            "position_projection",
            sa.Column("source_version", sa.BigInteger(), nullable=False, server_default="0"),
        )
        op.add_column("portfolio_metric_snapshot", sa.Column("base_currency", sa.CHAR(3), nullable=True))
        dimensions = sa.table(
            "asset_dimension",
            sa.column("asset_id", sa.Uuid()),
            sa.column("current_price", sa.Numeric(20, 8)),
            sa.column("price_version", sa.BigInteger()),
            sa.column("status", sa.String(24)),
        )
        ids = list(bind.scalars(sa.select(dimensions.c.asset_id)))
        assets = {a.asset_id: a for a in clients.catalog.get_assets(ids)}
        if set(ids) != set(assets):
            raise ValueError("Невозможно восстановить цены X: отсутствуют активы в C")
        for aid, asset in assets.items():
            bind.execute(
                dimensions.update()
                .where(dimensions.c.asset_id == aid)
                .values(
                    current_price=asset.current_price, price_version=asset.price_version, status=asset.status
                )
            )
        snapshots = sa.table(
            "portfolio_metric_snapshot",
            sa.column("portfolio_id", sa.Uuid()),
            sa.column("base_currency", sa.CHAR(3)),
        )
        pids = list(bind.scalars(sa.select(snapshots.c.portfolio_id).distinct()))
        currencies = clients.portfolio.resolve_portfolio_currencies(pids)
        if set(pids) != set(currencies):
            raise ValueError("Невозможно восстановить валюты X: отсутствуют портфели в P")
        for pid, currency in currencies.items():
            bind.execute(
                snapshots.update().where(snapshots.c.portfolio_id == pid).values(base_currency=currency)
            )
        with op.batch_alter_table("asset_dimension") as batch:
            batch.alter_column("current_price", existing_type=sa.Numeric(20, 8), nullable=False)
            batch.alter_column("price_version", existing_type=sa.BigInteger(), nullable=False)
        with op.batch_alter_table("position_projection") as batch:
            batch.alter_column("source_version", existing_type=sa.BigInteger(), server_default=None)
        with op.batch_alter_table("portfolio_metric_snapshot") as batch:
            batch.alter_column("base_currency", existing_type=sa.CHAR(3), nullable=False)


def downgrade(service):
    if service == "portfolio":
        op.drop_index("ix_portfolio_owner_user_id", table_name="portfolio")
        with op.batch_alter_table("portfolio") as batch:
            batch.drop_column("owner_user_id")
    elif service == "analytics":
        for table, fields in [
            ("asset_dimension", ["current_price", "price_version"]),
            ("position_projection", ["source_version"]),
            ("portfolio_metric_snapshot", ["base_currency"]),
        ]:
            with op.batch_alter_table(table) as batch:
                for field in fields:
                    batch.drop_column(field)
