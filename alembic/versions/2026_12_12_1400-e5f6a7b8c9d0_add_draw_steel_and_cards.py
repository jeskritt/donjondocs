"""add DRAW_STEEL sheetstyle enum value and modular global_cards / character_cards tables

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-12 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE sheetstyle ADD VALUE IF NOT EXISTS 'DRAW_STEEL'")

    op.create_table(
        "global_cards",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("source", sa.String(length=80), nullable=False),
        sa.Column("card_type", sa.String(length=40), nullable=False),
        sa.Column("subtype", sa.String(length=60), nullable=False, server_default=""),
        sa.Column("category", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("title", sa.String(length=140), nullable=False),
        sa.Column("level", sa.Integer(), nullable=True),
        sa.Column("cost", sa.String(length=60), nullable=False, server_default=""),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("meta", sa.JSON(), nullable=False),
        sa.Column("body_md", sa.Text(), nullable=False, server_default=""),
        sa.Column("reference", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("owner_id", sa.String(length=36), nullable=True),
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_global_cards_owner_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_global_cards")),
    )
    with op.batch_alter_table("global_cards", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_global_cards_source"), ["source"], unique=False)
        batch_op.create_index(batch_op.f("ix_global_cards_card_type"), ["card_type"], unique=False)
        batch_op.create_index(batch_op.f("ix_global_cards_category"), ["category"], unique=False)
        batch_op.create_index(batch_op.f("ix_global_cards_title"), ["title"], unique=False)
        batch_op.create_index(batch_op.f("ix_global_cards_owner_id"), ["owner_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_global_cards_is_public"), ["is_public"], unique=False)
        batch_op.create_index("ix_global_cards_source_type", ["source", "card_type"], unique=False)
        batch_op.create_index(
            "ix_global_cards_source_category", ["source", "category"], unique=False
        )

    op.create_table(
        "character_cards",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("character_id", sa.String(length=36), nullable=False),
        sa.Column("source_card_id", sa.String(length=36), nullable=True),
        sa.Column("card_type", sa.String(length=40), nullable=False),
        sa.Column("subtype", sa.String(length=60), nullable=False, server_default=""),
        sa.Column("category", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("title", sa.String(length=140), nullable=False),
        sa.Column("level", sa.Integer(), nullable=True),
        sa.Column("cost", sa.String(length=60), nullable=False, server_default=""),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("meta", sa.JSON(), nullable=False),
        sa.Column("body_md", sa.Text(), nullable=False, server_default=""),
        sa.Column("zone", sa.String(length=32), nullable=False, server_default="deck"),
        sa.Column("uses_current", sa.Integer(), nullable=True),
        sa.Column("uses_max", sa.Integer(), nullable=True),
        sa.Column("is_custom", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["character_id"],
            ["characters.id"],
            name=op.f("fk_character_cards_character_id_characters"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_character_cards")),
    )
    with op.batch_alter_table("character_cards", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_character_cards_character_id"), ["character_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_character_cards_card_type"), ["card_type"], unique=False
        )
        batch_op.create_index(
            "ix_character_cards_char_zone", ["character_id", "zone"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("character_cards", schema=None) as batch_op:
        batch_op.drop_index("ix_character_cards_char_zone")
        batch_op.drop_index(batch_op.f("ix_character_cards_card_type"))
        batch_op.drop_index(batch_op.f("ix_character_cards_character_id"))
    op.drop_table("character_cards")

    with op.batch_alter_table("global_cards", schema=None) as batch_op:
        batch_op.drop_index("ix_global_cards_source_category")
        batch_op.drop_index("ix_global_cards_source_type")
        batch_op.drop_index(batch_op.f("ix_global_cards_is_public"))
        batch_op.drop_index(batch_op.f("ix_global_cards_owner_id"))
        batch_op.drop_index(batch_op.f("ix_global_cards_title"))
        batch_op.drop_index(batch_op.f("ix_global_cards_category"))
        batch_op.drop_index(batch_op.f("ix_global_cards_card_type"))
        batch_op.drop_index(batch_op.f("ix_global_cards_source"))
    op.drop_table("global_cards")
