"""add combat_encounter_groups table and group_id/sort_order on combat_encounters

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-03 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b2c3d4e5f6a7'
down_revision: Union[str, None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'combat_encounter_groups',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('owner_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['owner_id'],
            ['users.id'],
            name=op.f('fk_combat_encounter_groups_owner_id_users'),
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_combat_encounter_groups')),
    )
    with op.batch_alter_table('combat_encounter_groups', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_combat_encounter_groups_name'), ['name'], unique=False)
        batch_op.create_index(batch_op.f('ix_combat_encounter_groups_owner_id'), ['owner_id'], unique=False)

    with op.batch_alter_table('combat_encounters', schema=None) as batch_op:
        batch_op.add_column(sa.Column('group_id', sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'))
        batch_op.create_index(batch_op.f('ix_combat_encounters_group_id'), ['group_id'], unique=False)
        batch_op.create_foreign_key(
            op.f('fk_combat_encounters_group_id_combat_encounter_groups'),
            'combat_encounter_groups',
            ['group_id'],
            ['id'],
            ondelete='SET NULL',
        )


def downgrade() -> None:
    with op.batch_alter_table('combat_encounters', schema=None) as batch_op:
        batch_op.drop_constraint(
            op.f('fk_combat_encounters_group_id_combat_encounter_groups'),
            type_='foreignkey',
        )
        batch_op.drop_index(batch_op.f('ix_combat_encounters_group_id'))
        batch_op.drop_column('sort_order')
        batch_op.drop_column('group_id')

    with op.batch_alter_table('combat_encounter_groups', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_combat_encounter_groups_owner_id'))
        batch_op.drop_index(batch_op.f('ix_combat_encounter_groups_name'))

    op.drop_table('combat_encounter_groups')
