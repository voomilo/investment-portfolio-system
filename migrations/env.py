from alembic import context

config = context.config
with config.attributes["engine"].connect() as connection:
    sqlite = connection.dialect.name == "sqlite"
    if sqlite:
        # Alembic batch ALTER rebuilds tables referenced by local foreign keys.
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()
    try:
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations(service=config.attributes["service"])
    finally:
        if sqlite:
            connection.commit()
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            connection.commit()
