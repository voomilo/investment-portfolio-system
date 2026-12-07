import ast
from pathlib import Path

import pytest

from app.bootstrap import SERVICES, Runtime
from app.common.config import Settings


def imports(file):
    return [
        node.module or ""
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom)
    ]


def test_service_boundaries():
    for name in SERVICES:
        for file in Path(f"app/services/{name}").glob("*.py"):
            for module in imports(file):
                if module.startswith("app.services."):
                    assert module.split(".")[2] == name, (file, module)
    for folder in ("app/gateway", "app/application"):
        for file in Path(folder).rglob("*.py"):
            assert not any(
                m.endswith((".repository", ".models", ".db")) or m.startswith("sqlalchemy")
                for m in imports(file)
            ), file


def test_real_grpc_catalog(runtime):
    with runtime.clients() as clients:
        assert clients.catalog.ping() == "catalog"
        assert clients.catalog.get_assets([]) == []


def test_shared_database_rejected():
    with pytest.raises(ValueError, match="семь"):
        Runtime(
            Settings(
                _env_file=None,
                jwt_secret="test-only-signing-key-with-at-least-32-characters",
                **{f"db_{letter}_url": "sqlite:///shared.db" for letter in SERVICES.values()},
            )
        )


def test_no_cross_database_foreign_keys(runtime):
    expected = {
        "accounts": {
            "role",
            "app_user",
            "investor_profile",
            "broker_profile",
            "user_session",
            "outbox_event",
        },
        "catalog": {"asset_category", "asset", "outbox_event"},
        "portfolio": {"portfolio", "portfolio_position", "trade", "outbox_event"},
        "funds": {"funds_operation", "outbox_event"},
        "reports": {"investment_report", "outbox_event"},
        "notifications": {"notification"},
        "analytics": {
            "user_activity_fact",
            "asset_dimension",
            "position_projection",
            "trade_fact",
            "funds_fact",
            "portfolio_metric_snapshot",
        },
    }
    from sqlalchemy import inspect

    for name, metadata in runtime.metadata.items():
        assert set(metadata.tables) == expected[name]
        assert set(inspect(runtime.engines[name]).get_table_names()) == expected[name] | {"alembic_version"}
        for table in metadata.tables.values():
            for fk in table.foreign_keys:
                assert fk.column.table.metadata is metadata
