"""Baseline schema: create all canonical + layer2 tables from metadata.

Revision ID: 0001
Revises:
"""
import thoth.canonical.models  # noqa: F401
import thoth.layer2.causal.models  # noqa: F401
import thoth.layer2.graph.models  # noqa: F401
import thoth.layer2.ontology.models  # noqa: F401
from alembic import op
from thoth.canonical.models import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(op.get_bind())
