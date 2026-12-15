"""promote Global*.reference to NOT NULL source-book key with composite uniqueness

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-15 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a7b8c9d0e1f2"
down_revision: Union[str, None] = "f6a7b8c9d0e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (table_name, old_uq_name, new_uq_name, index_name_or_none)
_GLOBAL_TABLES: tuple[tuple[str, str, str, str | None], ...] = (
    ("global_ability", "uq_global_ability_name_source_owner", "uq_global_ability_name_source_ref_owner", "ix_global_ability_source_ref"),
    ("global_class", "uq_global_class_name_source_owner", "uq_global_class_name_source_ref_owner", None),
    ("global_attribute", "uq_global_attribute_name_source_owner", "uq_global_attribute_name_source_ref_owner", None),
    ("global_skill", "uq_global_skill_name_source_owner", "uq_global_skill_name_source_ref_owner", None),
    ("global_item", "uq_global_item_name_source_owner", "uq_global_item_name_source_ref_owner", "ix_global_item_source_ref"),
    ("global_weapon", "uq_global_weapon_name_source_owner", "uq_global_weapon_name_source_ref_owner", "ix_global_weapon_source_ref"),
    ("global_armor", "uq_global_armor_name_source_owner", "uq_global_armor_name_source_ref_owner", "ix_global_armor_source_ref"),
    ("global_combat_maneuver", "uq_global_combat_maneuver_name_source_owner", "uq_global_combat_maneuver_name_source_ref_owner", "ix_global_combat_maneuver_source_ref"),
    ("global_spell", "uq_global_spell_name_source_owner", "uq_global_spell_name_source_ref_owner", "ix_global_spell_source_ref"),
    ("global_destiny", "uq_global_destiny_name_source_owner", "uq_global_destiny_name_source_ref_owner", None),
)


def upgrade() -> None:
    for table_name, old_uq, new_uq, idx_name in _GLOBAL_TABLES:
        op.execute(sa.text(f"UPDATE {table_name} SET reference = '' WHERE reference IS NULL"))
        with op.batch_alter_table(table_name, schema=None) as batch_op:
            batch_op.alter_column(
                "reference",
                existing_type=sa.String(),
                nullable=False,
                server_default="",
            )
            batch_op.drop_constraint(old_uq, type_="unique")
            batch_op.create_unique_constraint(new_uq, ["name", "source", "reference", "owner_id"])
            if idx_name is not None:
                batch_op.create_index(idx_name, ["source", "reference"], unique=False)


def downgrade() -> None:
    for table_name, old_uq, new_uq, idx_name in reversed(_GLOBAL_TABLES):
        with op.batch_alter_table(table_name, schema=None) as batch_op:
            if idx_name is not None:
                batch_op.drop_index(idx_name)
            batch_op.drop_constraint(new_uq, type_="unique")
            batch_op.create_unique_constraint(old_uq, ["name", "source", "owner_id"])
            batch_op.alter_column(
                "reference",
                existing_type=sa.String(),
                nullable=True,
                server_default=None,
            )
