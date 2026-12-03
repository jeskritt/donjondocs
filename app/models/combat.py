"""
AI Helper Docstring
Purpose: SQLAlchemy ORM row for the Combat Tracker & Encounter Builder (`combat_encounters`). Each encounter belongs to a single owner (GM) and stores its structured combat state (mode, round, active turn slot, initiative groups, combatants, conditions, HP/SRA2 wounds, notes) inside a Pydantic-validated JSON column (`state_data`).
Interactions:
- `app.schemas.combat`: Pydantic v2 validation for `state_data` and API/service payloads.
- `app.services.combat_service`: CRUD + strict owner/admin RBAC.
- `app.services.backup_service`: snapshots/restores all `combat_encounters` rows.
"""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin
from app.rule_systems import SheetStyle


def _uuid() -> str:
    return str(uuid.uuid4())


class CombatEncounterGroup(TimestampMixin, Base):
    """Named Adventure / Encounter Group folder owned by a user (GM)."""

    __tablename__ = "combat_encounter_groups"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    owner_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    def __repr__(self) -> str:
        return f"<CombatEncounterGroup {self.name!r} owner={self.owner_id}>"


class CombatEncounter(TimestampMixin, Base):
    """A saved combat encounter owned by a user (GM)."""

    __tablename__ = "combat_encounters"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    owner_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    group_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("combat_encounter_groups.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Stored as plain string (`SheetStyle.value`) so adding future rule systems
    # never requires altering a Postgres enum type.
    system_style: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default=SheetStyle.DND5E.value,
    )
    # Pydantic-validated `CombatEncounterState` JSON blob.
    state_data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    def __repr__(self) -> str:
        return f"<CombatEncounter {self.name!r} style={self.system_style!r} owner={self.owner_id}>"
