"""Question-run history table.

Revision ID: 0002
Revises: 0001
"""
from alembic import op
from thoth.canonical.models import QuestionRun

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    QuestionRun.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    QuestionRun.__table__.drop(op.get_bind(), checkfirst=True)
