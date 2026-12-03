"""add combat_encounters table

Revision ID: a1b2c3d4e5f6
Revises: f5b0c3d8e921
Create Date: 2026-12-03 11:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = 'f5b0c3d8e921'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'combat_encounters',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('owner_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('system_style', sa.String(length=64), nullable=False),
        sa.Column('state_data', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['owner_id'],
            ['users.id'],
            name=op.f('fk_combat_encounters_owner_id_users'),
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_combat_encounters')),
    )
    with op.batch_alter_table('combat_encounters', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_combat_encounters_name'), ['name'], unique=False)
        batch_op.create_index(batch_op.f('ix_combat_encounters_owner_id'), ['owner_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('combat_encounters', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_combat_encounters_owner_id'))
        batch_op.drop_index(batch_op.f('ix_combat_encounters_name'))

    op.drop_table('combat_encounters')
