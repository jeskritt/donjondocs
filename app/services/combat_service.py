"""
AI Helper Docstring
Purpose: Async DB service for the Combat Tracker & Encounter Builder (`combat_encounters`). Enforces strict owner/admin RBAC on every read/write and validates `state_data` through `CombatEncounterState` before persisting.
Interactions:
- `app.models.combat.CombatEncounter`: ORM target.
- `app.schemas.combat`: Pydantic validation for create/update payloads.
- `app.services.combat_engine`: `copy_keeps_state` for Copy Keeps Only duplication.
- `app.api.combat_routes` & `app.ui.pages.combat`: sole callers.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.combat import CombatEncounter
from app.rule_systems import SheetStyle
from app.schemas.combat import (
    CombatEncounterState,
    EncounterCreate,
    EncounterUpdate,
)
from app.services._errors import CombatServiceError  # noqa: F401 (re-exported for UI callers)
from app.services.combat_conditions import resolve_style
from app.services.combat_engine import copy_keeps_state
from app.user_context import UserContext
from app.user_roles import UserRole


def _can_access(row: CombatEncounter, current_user: UserContext) -> bool:
    return row.owner_id == current_user.id or current_user.role == UserRole.ADMIN


async def list_encounters(
    session: AsyncSession,
    current_user: UserContext,
) -> list[CombatEncounter]:
    """List all encounters owned by `current_user`, most recently updated first."""
    stmt = (
        select(CombatEncounter)
        .where(CombatEncounter.owner_id == current_user.id)
        .order_by(CombatEncounter.updated_at.desc(), CombatEncounter.name.asc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_encounter(
    session: AsyncSession,
    encounter_id: str,
    current_user: UserContext,
) -> CombatEncounter:
    """Fetch one encounter by ID; raises 404/403 if missing or unauthorized."""
    row = await session.get(CombatEncounter, encounter_id)
    if row is None:
        raise CombatServiceError("Encounter not found.", status_code=404)
    if not _can_access(row, current_user):
        raise CombatServiceError("You do not have permission to access this encounter.", status_code=403)
    return row


async def create_encounter(
    session: AsyncSession,
    current_user: UserContext,
    payload: EncounterCreate,
) -> CombatEncounter:
    """Create and persist a new encounter owned by `current_user`."""
    style = resolve_style(payload.system_style)
    validated_state = CombatEncounterState.model_validate(payload.state_data)
    row = CombatEncounter(
        id=str(uuid.uuid4()),
        owner_id=current_user.id,
        name=payload.name.strip() or "New Encounter",
        system_style=style.value,
        state_data=validated_state.model_dump(mode="json"),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def update_encounter(
    session: AsyncSession,
    encounter_id: str,
    current_user: UserContext,
    payload: EncounterUpdate,
) -> CombatEncounter:
    """Update encounter metadata and/or validated `state_data`."""
    row = await get_encounter(session, encounter_id, current_user)
    if payload.name is not None:
        clean_name = payload.name.strip()
        if not clean_name:
            raise CombatServiceError("Encounter name cannot be empty.", status_code=400)
        row.name = clean_name
    if payload.system_style is not None:
        row.system_style = resolve_style(payload.system_style).value
    if payload.state_data is not None:
        validated_state = CombatEncounterState.model_validate(payload.state_data)
        row.state_data = validated_state.model_dump(mode="json")

    await session.commit()
    await session.refresh(row)
    return row


async def duplicate_encounter(
    session: AsyncSession,
    encounter_id: str,
    current_user: UserContext,
    *,
    keeps_only: bool = False,
    new_name: str | None = None,
) -> CombatEncounter:
    """Duplicate an encounter (either full clone or `keeps_only` party-only clone)."""
    src = await get_encounter(session, encounter_id, current_user)
    src_state = CombatEncounterState.model_validate(src.state_data or {})

    if keeps_only:
        next_state = copy_keeps_state(src_state)
        default_name = f"{src.name} (Party)"
    else:
        # Clone with fresh combatant/group UUIDs so edits never alias.
        gid_map: dict[str, str] = {}
        new_groups = []
        for g in src_state.init_groups:
            ng = g.model_copy(update={"id": str(uuid.uuid4())})
            gid_map[g.id] = ng.id
            new_groups.append(ng)
        new_combatants = []
        for c in src_state.combatants:
            nc = c.model_copy(
                deep=True,
                update={
                    "id": str(uuid.uuid4()),
                    "group_id": gid_map.get(c.group_id) if c.group_id else None,
                },
            )
            new_combatants.append(nc)
        next_state = src_state.model_copy(
            update={
                "mode": "setup",
                "round": 1,
                "active_slot_id": None,
                "init_groups": new_groups,
                "combatants": new_combatants,
            }
        )
        default_name = f"{src.name} (Copy)"

    final_name = (new_name or default_name).strip()[:120] or default_name[:120]
    row = CombatEncounter(
        id=str(uuid.uuid4()),
        owner_id=current_user.id,
        name=final_name,
        system_style=src.system_style,
        state_data=next_state.model_dump(mode="json"),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def delete_encounter(
    session: AsyncSession,
    encounter_id: str,
    current_user: UserContext,
) -> None:
    """Permanently delete an encounter (owner or admin only)."""
    row = await get_encounter(session, encounter_id, current_user)
    await session.delete(row)
    await session.commit()


async def ensure_default_encounter(
    session: AsyncSession,
    current_user: UserContext,
) -> CombatEncounter:
    """Return the user's latest encounter, creating a starter `'Active Combat'` if none exist."""
    existing = await list_encounters(session, current_user)
    if existing:
        return existing[0]
    return await create_encounter(
        session,
        current_user,
        EncounterCreate(name="Active Combat", system_style=SheetStyle.DND5E.value),
    )
