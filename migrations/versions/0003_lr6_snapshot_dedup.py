"""Enforce idempotency of X snapshots under concurrent event delivery."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade(service):
    if service == "analytics":
        with op.batch_alter_table("portfolio_metric_snapshot") as batch:
            batch.create_unique_constraint(
                "uq_snapshot_portfolio_version", ["portfolio_id", "source_version"]
            )


def downgrade(service):
    if service == "analytics":
        with op.batch_alter_table("portfolio_metric_snapshot") as batch:
            batch.drop_constraint("uq_snapshot_portfolio_version", type_="unique")
