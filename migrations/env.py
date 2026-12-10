"""Alembic environment: metadata from Thoth canonical + layer2 models.
Run with: THOTH_DATABASE_URL=<url> alembic -c alembic.ini upgrade head"""
import os
import sys
from logging.config import fileConfig

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from alembic import context  # noqa: E402
from sqlalchemy import engine_from_config, pool  # noqa: E402

import thoth.canonical.models  # noqa: F401,E402
import thoth.layer2.causal.models  # noqa: F401,E402
import thoth.layer2.graph.models  # noqa: F401,E402
import thoth.layer2.ontology.models  # noqa: F401,E402
from thoth.canonical.models import Base  # noqa: E402

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

_url = os.environ.get("THOTH_DATABASE_URL", "sqlite:///./thoth.db")
if _url.startswith("postgresql://"):
    _url = _url.replace("postgresql://", "postgresql+psycopg://", 1)
config.set_main_option("sqlalchemy.url", _url)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(url=_url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
