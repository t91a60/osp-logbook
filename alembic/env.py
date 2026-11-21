from __future__ import annotations

from logging.config import fileConfig

from sqlalchemy import create_engine, make_url, pool

from alembic import context

config = context.config

if config.config_file_name is not None:
    # Alembic logging config must not silence the application logger after startup.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = None


def run_migrations_offline() -> None:
    url = config.get_main_option('sqlalchemy.url')
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={'paramstyle': 'named'},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = make_url(config.get_main_option("sqlalchemy.url") or "")
    if url.drivername in ("postgres", "postgresql"):
        url = url.set(drivername="postgresql+psycopg2")
    connectable = create_engine(
        url,
        poolclass=pool.NullPool,
        connect_args={"sslmode": url.query.get("sslmode", "require"), "connect_timeout": 10},
    )

    with connectable.begin() as connection:
        # Serialize concurrent Gunicorn/replica startup before Alembic reads its version.
        connection.exec_driver_sql("SELECT pg_advisory_xact_lock(6283098804138614201)")
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
