"""Add personal accounts without assigning legacy projects to a registrant."""

from alembic import op
from backend.accounts import Account, LoginSession, Ownership, Window

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None
tables = (Account, LoginSession, Ownership, Window)


def upgrade():
    for model in tables:
        model.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    for model in reversed(tables):
        model.__table__.drop(op.get_bind(), checkfirst=True)
