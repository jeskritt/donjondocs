"""add DAGGERHEART sheetstyle enum value

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-14 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "f6a7b8c9d0e1"
down_revision: Union[str, None] = "e5f6a7b8c9d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE sheetstyle ADD VALUE IF NOT EXISTS 'DAGGERHEART'")


def downgrade() -> None:
    # PostgreSQL does not support dropping an enum value safely in-place;
    # SQLite stores styles as plain VARCHAR, so downgrade is a no-op.
    pass
