"""Apply the immutable versioned Alembic revision to each service database."""

from alembic import command
from alembic.config import Config

from app.bootstrap import Runtime


def migrate(runtime=None, revision="head"):
    owned = runtime is None
    runtime = runtime or Runtime()
    try:
        for name, engine in runtime.engines.items():
            config = Config()
            config.set_main_option("script_location", "migrations")
            config.attributes["engine"] = engine
            config.attributes["service"] = name
            with runtime.clients() as clients:
                config.attributes["clients"] = clients
                command.upgrade(config, revision)
            print(f"DB {name}: {revision}")
    finally:
        if owned:
            runtime.dispose()


if __name__ == "__main__":
    migrate()
