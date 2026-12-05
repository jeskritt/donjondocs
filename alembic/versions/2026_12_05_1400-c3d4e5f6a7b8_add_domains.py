"""add domains, domain_cards, and domain_shares tables

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-05 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3d4e5f6a7b8'
down_revision: Union[str, None] = 'b2c3d4e5f6a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'domains',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('owner_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('domain_type', sa.String(length=32), nullable=False, server_default='custom'),
        sa.Column('location', sa.String(length=160), nullable=False, server_default=''),
        sa.Column('owner_display', sa.String(length=160), nullable=False, server_default=''),
        sa.Column('summary_md', sa.Text(), nullable=False, server_default=''),
        sa.Column('header_stats', sa.JSON(), nullable=False),
        sa.Column('visibility', sa.String(length=24), nullable=False, server_default='private'),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('updated_by_id', sa.String(length=36), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['owner_id'],
            ['users.id'],
            name=op.f('fk_domains_owner_id_users'),
            ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['updated_by_id'],
            ['users.id'],
            name=op.f('fk_domains_updated_by_id_users'),
            ondelete='SET NULL',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_domains')),
    )
    with op.batch_alter_table('domains', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_domains_domain_type'), ['domain_type'], unique=False)
        batch_op.create_index(batch_op.f('ix_domains_name'), ['name'], unique=False)
        batch_op.create_index(batch_op.f('ix_domains_owner_id'), ['owner_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_domains_visibility'), ['visibility'], unique=False)

    op.create_table(
        'domain_cards',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('domain_id', sa.String(length=36), nullable=False),
        sa.Column('title', sa.String(length=140), nullable=False),
        sa.Column('category', sa.String(length=60), nullable=False, server_default=''),
        sa.Column('level', sa.String(length=40), nullable=False, server_default=''),
        sa.Column('cost', sa.String(length=80), nullable=False, server_default=''),
        sa.Column('upkeep', sa.String(length=80), nullable=False, server_default=''),
        sa.Column('quantity', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('status', sa.String(length=32), nullable=False, server_default='active'),
        sa.Column('body_md', sa.Text(), nullable=False, server_default=''),
        sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('updated_by_id', sa.String(length=36), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['domain_id'],
            ['domains.id'],
            name=op.f('fk_domain_cards_domain_id_domains'),
            ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['updated_by_id'],
            ['users.id'],
            name=op.f('fk_domain_cards_updated_by_id_users'),
            ondelete='SET NULL',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_domain_cards')),
    )
    with op.batch_alter_table('domain_cards', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_domain_cards_domain_id'), ['domain_id'], unique=False)

    op.create_table(
        'domain_shares',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('domain_id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('permission', sa.String(length=16), nullable=False, server_default='view'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['domain_id'],
            ['domains.id'],
            name=op.f('fk_domain_shares_domain_id_domains'),
            ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['user_id'],
            ['users.id'],
            name=op.f('fk_domain_shares_user_id_users'),
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_domain_shares')),
        sa.UniqueConstraint('domain_id', 'user_id', name=op.f('uq_domain_shares_domain_id')),
    )
    with op.batch_alter_table('domain_shares', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_domain_shares_domain_id'), ['domain_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_domain_shares_user_id'), ['user_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('domain_shares', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_domain_shares_user_id'))
        batch_op.drop_index(batch_op.f('ix_domain_shares_domain_id'))
    op.drop_table('domain_shares')

    with op.batch_alter_table('domain_cards', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_domain_cards_domain_id'))
    op.drop_table('domain_cards')

    with op.batch_alter_table('domains', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_domains_visibility'))
        batch_op.drop_index(batch_op.f('ix_domains_owner_id'))
        batch_op.drop_index(batch_op.f('ix_domains_name'))
        batch_op.drop_index(batch_op.f('ix_domains_domain_type'))
    op.drop_table('domains')
