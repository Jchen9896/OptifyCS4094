from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import get_settings
from app.core.db import Base

# Import models so Base.metadata includes their tables for autogenerate and upgrades.
from app.models import brokerage_credential as _brokerage_credential  # noqa: F401
from app.models import chat as _chat  # noqa: F401
from app.models import community as _community  # noqa: F401
from app.models import community_embedding as _community_embedding  # noqa: F401
from app.models import knowledge_chunk as _knowledge_chunk  # noqa: F401
from app.models import optimization_run as _optimization_run  # noqa: F401
from app.models import portfolio as _portfolio  # noqa: F401
from app.models import portfolio_position as _portfolio_position  # noqa: F401
from app.models import portfolio_risk_profile as _portfolio_risk_profile  # noqa: F401
from app.models import price_history as _price_history  # noqa: F401
from app.models import stock as _stock  # noqa: F401
from app.models import trade_submission as _trade_submission  # noqa: F401
from app.models import user as _user  # noqa: F401

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", get_settings().database_url)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
