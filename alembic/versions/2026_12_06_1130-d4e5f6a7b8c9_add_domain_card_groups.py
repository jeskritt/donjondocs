"""add domain_card_groups table and group_id on domain_cards

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-06 11:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd4e5f6a7b8c9'
down_revision: Union[str, None] = 'c3d4e5f6a7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'domain_card_groups',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('domain_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('icon', sa.String(length=40), nullable=False, server_default='folder'),
        sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['domain_id'],
            ['domains.id'],
            name=op.f('fk_domain_card_groups_domain_id_domains'),
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_domain_card_groups')),
    )
    with op.batch_alter_table('domain_card_groups', schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f('ix_domain_card_groups_domain_id'), ['domain_id'], unique=False
        )

    with op.batch_alter_table('domain_cards', schema=None) as batch_op:
        batch_op.add_column(sa.Column('group_id', sa.String(length=36), nullable=True))
        batch_op.create_index(batch_op.f('ix_domain_cards_group_id'), ['group_id'], unique=False)
        batch_op.create_foreign_key(
            op.f('fk_domain_cards_group_id_domain_card_groups'),
            'domain_card_groups',
            ['group_id'],
            ['id'],
            ondelete='SET NULL',
        )


def downgrade() -> None:
    with op.batch_alter_table('domain_cards', schema=None) as batch_op:
        batch_op.drop_constraint(
            op.f('fk_domain_cards_group_id_domain_card_groups'),
            type_='foreignkey',
        )
        batch_op.drop_index(batch_op.f('ix_domain_cards_group_id'))
        batch_op.drop_column('group_id')

    with op.batch_alter_table('domain_card_groups', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_domain_card_groups_domain_id'))
    op.drop_table('domain_card_groups')
