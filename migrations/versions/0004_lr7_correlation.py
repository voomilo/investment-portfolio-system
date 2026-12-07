"""Persist request correlation across asynchronous outbox delivery, preserving legacy rows."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade(service):
    if service in ("accounts", "catalog", "portfolio", "funds", "reports"):
        with op.batch_alter_table("outbox_event") as batch:
            batch.add_column(sa.Column("correlation_id", sa.String(32), nullable=False, server_default=""))


def downgrade(service):
    if service in ("accounts", "catalog", "portfolio", "funds", "reports"):
        with op.batch_alter_table("outbox_event") as batch:
            batch.drop_column("correlation_id")
