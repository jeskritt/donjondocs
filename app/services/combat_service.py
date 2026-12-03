"""
AI Helper Docstring
Purpose: Async DB service for the Combat Tracker & Encounter Builder (`combat_encounter_groups` & `combat_encounters`). Enforces strict owner/admin RBAC on every read/write, validates `state_data` through `CombatEncounterState`, supports drag-and-drop grouping/reordering, Copy Keeps Only duplication, and single-encounter + Adventure Pack JSON export/import.
Interactions:
- `app.models.combat.{CombatEncounter, CombatEncounterGroup}`: ORM targets.
- `app.schemas.combat`: Pydantic validation for create/update payloads.
- `app.services.combat_engine`: `copy_keeps_state` for Copy Keeps Only duplication.
- `app.services.combat_io`: versioned export/import envelope builders & parser.
- `app.api.combat_routes` & `app.ui.pages.combat`: sole callers.
"""

from __future__ import annotations

from datetime import datetime, timezone
import uuid
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.combat import CombatEncounter, CombatEncounterGroup
from app.rule_systems import SheetStyle
from app.schemas.combat import (
    CombatEncounterState,
    EncounterCreate,
    EncounterGroupCreate,
    EncounterGroupUpdate,
    EncounterUpdate,
)
from app.services._errors import CombatServiceError  # noqa: F401 (re-exported for UI callers)
from app.services.combat_conditions import resolve_style
from app.services.combat_engine import copy_keeps_state
from app.services.combat_io import (
    build_adventure_pack_export,
    build_encounter_export,
    parse_combat_import,
)
from app.user_context import UserContext
from app.user_roles import UserRole


def _can_access(owner_id: str, current_user: UserContext) -> bool:
    return owner_id == current_user.id or current_user.role == UserRole.ADMIN


# ---------------------------------------------------------------------------
# Adventure / Encounter Groups
# ---------------------------------------------------------------------------

async def list_encounter_groups(
    session: AsyncSession,
    current_user: UserContext,
) -> list[CombatEncounterGroup]:
    """List all Adventure / Encounter Groups owned by `current_user`, ordered by sort_order."""
    stmt = (
        select(CombatEncounterGroup)
        .where(CombatEncounterGroup.owner_id == current_user.id)
        .order_by(CombatEncounterGroup.sort_order.asc(), CombatEncounterGroup.name.asc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_encounter_group(
    session: AsyncSession,
    group_id: str,
    current_user: UserContext,
) -> CombatEncounterGroup:
    """Fetch one Encounter Group by ID; raises 404/403 if missing or unauthorized."""
    row = await session.get(CombatEncounterGroup, group_id)
    if row is None:
        raise CombatServiceError("Adventure group not found.", status_code=404)
    if not _can_access(row.owner_id, current_user):
        raise CombatServiceError("You do not have permission to access this adventure group.", status_code=403)
    return row


async def _next_group_sort_order(session: AsyncSession, owner_id: str) -> int:
    stmt = select(func.max(CombatEncounterGroup.sort_order)).where(CombatEncounterGroup.owner_id == owner_id)
    cur_max = (await session.execute(stmt)).scalar()
    return 0 if cur_max is None else int(cur_max) + 1


async def _next_encounter_sort_order(
    session: AsyncSession,
    owner_id: str,
    group_id: str | None,
) -> int:
    stmt = select(func.max(CombatEncounter.sort_order)).where(CombatEncounter.owner_id == owner_id)
    if group_id is None:
        stmt = stmt.where(CombatEncounter.group_id.is_(None))
    else:
        stmt = stmt.where(CombatEncounter.group_id == group_id)
    cur_max = (await session.execute(stmt)).scalar()
    return 0 if cur_max is None else int(cur_max) + 1


async def create_encounter_group(
    session: AsyncSession,
    current_user: UserContext,
    payload: EncounterGroupCreate,
) -> CombatEncounterGroup:
    """Create a new Adventure / Encounter Group owned by `current_user`."""
    clean_name = payload.name.strip()
    if not clean_name:
        raise CombatServiceError("Adventure group name cannot be empty.", status_code=400)
    order = (
        payload.sort_order
        if payload.sort_order is not None
        else await _next_group_sort_order(session, current_user.id)
    )
    row = CombatEncounterGroup(
        id=str(uuid.uuid4()),
        owner_id=current_user.id,
        name=clean_name[:120],
        sort_order=order,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def update_encounter_group(
    session: AsyncSession,
    group_id: str,
    current_user: UserContext,
    payload: EncounterGroupUpdate,
) -> CombatEncounterGroup:
    """Rename or reorder an Encounter Group."""
    row = await get_encounter_group(session, group_id, current_user)
    if payload.name is not None:
        clean_name = payload.name.strip()
        if not clean_name:
            raise CombatServiceError("Adventure group name cannot be empty.", status_code=400)
        row.name = clean_name[:120]
    if payload.sort_order is not None:
        row.sort_order = payload.sort_order
    await session.commit()
    await session.refresh(row)
    return row


async def delete_encounter_group(
    session: AsyncSession,
    group_id: str,
    current_user: UserContext,
    *,
    delete_encounters: bool = False,
) -> None:
    """Delete an Adventure Group. By default ungroups its encounters; optionally deletes them too."""
    group = await get_encounter_group(session, group_id, current_user)
    stmt = select(CombatEncounter).where(CombatEncounter.group_id == group.id)
    members = list((await session.execute(stmt)).scalars().all())
    if delete_encounters:
        for enc in members:
            await session.delete(enc)
    else:
        for enc in members:
            enc.group_id = None
    await session.delete(group)
    await session.commit()


async def reorder_encounter_groups(
    session: AsyncSession,
    current_user: UserContext,
    ordered_group_ids: list[str],
) -> list[CombatEncounterGroup]:
    """Persist a new display order for the user's Adventure Groups."""
    groups = await list_encounter_groups(session, current_user)
    by_id = {g.id: g for g in groups}
    seen: set[str] = set()
    final_order: list[CombatEncounterGroup] = []
    for gid in ordered_group_ids:
        if gid in by_id and gid not in seen:
            seen.add(gid)
            final_order.append(by_id[gid])
    for g in groups:
        if g.id not in seen:
            final_order.append(g)
    for idx, g in enumerate(final_order):
        g.sort_order = idx
    await session.commit()
    return final_order


# ---------------------------------------------------------------------------
# Combat Encounters
# ---------------------------------------------------------------------------

async def list_encounters(
    session: AsyncSession,
    current_user: UserContext,
) -> list[CombatEncounter]:
    """List all encounters owned by `current_user`, ordered by sort_order then recency."""
    stmt = (
        select(CombatEncounter)
        .where(CombatEncounter.owner_id == current_user.id)
        .order_by(
            CombatEncounter.sort_order.asc(),
            CombatEncounter.updated_at.desc(),
            CombatEncounter.name.asc(),
        )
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
    if not _can_access(row.owner_id, current_user):
        raise CombatServiceError("You do not have permission to access this encounter.", status_code=403)
    return row


async def _validate_group_ownership(
    session: AsyncSession,
    group_id: str | None,
    current_user: UserContext,
    *,
    expected_owner_id: str | None = None,
) -> str | None:
    if group_id is None:
        return None
    grp = await get_encounter_group(session, group_id, current_user)
    if expected_owner_id and grp.owner_id != expected_owner_id:
        raise CombatServiceError("Adventure group belongs to a different owner.", status_code=403)
    return grp.id


async def create_encounter(
    session: AsyncSession,
    current_user: UserContext,
    payload: EncounterCreate,
) -> CombatEncounter:
    """Create and persist a new encounter owned by `current_user`."""
    style = resolve_style(payload.system_style)
    validated_state = CombatEncounterState.model_validate(payload.state_data)
    valid_gid = await _validate_group_ownership(
        session,
        payload.group_id,
        current_user,
        expected_owner_id=current_user.id,
    )
    order = (
        payload.sort_order
        if payload.sort_order is not None
        else await _next_encounter_sort_order(session, current_user.id, valid_gid)
    )
    row = CombatEncounter(
        id=str(uuid.uuid4()),
        owner_id=current_user.id,
        group_id=valid_gid,
        name=payload.name.strip()[:120] or "New Encounter",
        sort_order=order,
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
    """Update encounter metadata (including optional `group_id` / `sort_order`) and/or `state_data`."""
    row = await get_encounter(session, encounter_id, current_user)
    if payload.name is not None:
        clean_name = payload.name.strip()
        if not clean_name:
            raise CombatServiceError("Encounter name cannot be empty.", status_code=400)
        row.name = clean_name[:120]
    if payload.system_style is not None:
        row.system_style = resolve_style(payload.system_style).value
    if "group_id" in payload.model_fields_set:
        row.group_id = await _validate_group_ownership(
            session,
            payload.group_id,
            current_user,
            expected_owner_id=row.owner_id,
        )
    if payload.sort_order is not None:
        row.sort_order = payload.sort_order
    if payload.state_data is not None:
        validated_state = CombatEncounterState.model_validate(payload.state_data)
        row.state_data = validated_state.model_dump(mode="json")

    await session.commit()
    await session.refresh(row)
    return row


async def save_encounter_state_fast(
    session: AsyncSession,
    encounter_id: str,
    current_user: UserContext,
    state_data: CombatEncounterState,
) -> None:
    """Single-query fast-path `UPDATE` for `state_data` (avoids SELECT + refresh round-trips)."""
    validated = CombatEncounterState.model_validate(state_data)
    payload = validated.model_dump(mode="json")

    stmt = update(CombatEncounter).where(CombatEncounter.id == encounter_id)
    if current_user.role != UserRole.ADMIN:
        stmt = stmt.where(CombatEncounter.owner_id == current_user.id)
    stmt = stmt.values(state_data=payload, updated_at=datetime.now(timezone.utc))

    res = await session.execute(stmt)
    if (res.rowcount or 0) == 0:
        # Rare failure path: distinguish 404 vs 403 accurately.
        existing = await session.get(CombatEncounter, encounter_id)
        if existing is None:
            raise CombatServiceError("Encounter not found.", status_code=404)
        raise CombatServiceError("You do not have permission to access this encounter.", status_code=403)
    await session.commit()


async def move_and_reorder_encounters(
    session: AsyncSession,
    current_user: UserContext,
    encounter_id: str,
    target_group_id: str | None,
    ordered_ids: list[str] | None = None,
) -> CombatEncounter:
    """Move `encounter_id` to `target_group_id` (or `None` for Ungrouped) and normalize `sort_order`."""
    row = await get_encounter(session, encounter_id, current_user)
    valid_gid = await _validate_group_ownership(
        session,
        target_group_id,
        current_user,
        expected_owner_id=row.owner_id,
    )
    row.group_id = valid_gid
    await session.flush()

    stmt = select(CombatEncounter).where(CombatEncounter.owner_id == row.owner_id)
    if valid_gid is None:
        stmt = stmt.where(CombatEncounter.group_id.is_(None))
    else:
        stmt = stmt.where(CombatEncounter.group_id == valid_gid)
    stmt = stmt.order_by(CombatEncounter.sort_order.asc(), CombatEncounter.updated_at.desc())
    siblings = list((await session.execute(stmt)).scalars().all())
    by_id = {e.id: e for e in siblings}

    ordered_rows: list[CombatEncounter] = []
    seen: set[str] = set()
    for eid in (ordered_ids or []):
        if eid in by_id and eid not in seen:
            seen.add(eid)
            ordered_rows.append(by_id[eid])
    for e in siblings:
        if e.id not in seen:
            ordered_rows.append(e)
    for idx, e in enumerate(ordered_rows):
        e.sort_order = idx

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
    target_group_id: str | None = ...,  # type: ignore[assignment]
) -> CombatEncounter:
    """Duplicate an encounter (either full clone or `keeps_only` party-only clone).

    Defaults to placing the duplicate in the same Adventure Group as the source.
    """
    src = await get_encounter(session, encounter_id, current_user)
    src_state = CombatEncounterState.model_validate(src.state_data or {})

    if target_group_id is ...:
        # Preserve source group only if it belongs to current_user.
        dest_gid = src.group_id if src.owner_id == current_user.id else None
    else:
        dest_gid = await _validate_group_ownership(
            session,
            target_group_id,
            current_user,
            expected_owner_id=current_user.id,
        )

    if keeps_only:
        next_state = copy_keeps_state(src_state)
        default_name = f"{src.name} (Party)"
    else:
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
    order = await _next_encounter_sort_order(session, current_user.id, dest_gid)
    row = CombatEncounter(
        id=str(uuid.uuid4()),
        owner_id=current_user.id,
        group_id=dest_gid,
        name=final_name,
        sort_order=order,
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


# ---------------------------------------------------------------------------
# Export & Import (Single Encounter + Adventure Pack)
# ---------------------------------------------------------------------------

async def export_encounter(
    session: AsyncSession,
    encounter_id: str,
    current_user: UserContext,
) -> dict:
    """Export one encounter as a portable versioned JSON dict."""
    row = await get_encounter(session, encounter_id, current_user)
    return build_encounter_export(row)


async def export_adventure_pack(
    session: AsyncSession,
    group_id: str,
    current_user: UserContext,
) -> dict:
    """Export an Adventure Group and all its encounters (in order) as a portable JSON Adventure Pack."""
    group = await get_encounter_group(session, group_id, current_user)
    stmt = (
        select(CombatEncounter)
        .where(CombatEncounter.group_id == group.id)
        .order_by(
            CombatEncounter.sort_order.asc(),
            CombatEncounter.updated_at.desc(),
            CombatEncounter.name.asc(),
        )
    )
    encounters = list((await session.execute(stmt)).scalars().all())
    return build_adventure_pack_export(group.name, encounters)


async def import_combat_payload(
    session: AsyncSession,
    current_user: UserContext,
    envelope: Any,
    *,
    target_group_id: str | None = None,
) -> tuple[CombatEncounterGroup | None, list[CombatEncounter]]:
    """Import either a single encounter or an Adventure Pack JSON envelope.

    - Single encounter: created inside `target_group_id` (or Ungrouped if None).
    - Adventure Pack: creates a fresh `CombatEncounterGroup` with `group_name` and
      creates all bundled encounters inside it in exact exported order.
    """
    kind, group_name, entries = parse_combat_import(envelope)
    created_group: CombatEncounterGroup | None = None

    if kind == "adventure_pack":
        g_order = await _next_group_sort_order(session, current_user.id)
        created_group = CombatEncounterGroup(
            id=str(uuid.uuid4()),
            owner_id=current_user.id,
            name=group_name or "Imported Adventure",
            sort_order=g_order,
        )
        session.add(created_group)
        await session.flush()
        dest_gid: str | None = created_group.id
        start_order = 0
    else:
        dest_gid = await _validate_group_ownership(
            session,
            target_group_id,
            current_user,
            expected_owner_id=current_user.id,
        )
        start_order = await _next_encounter_sort_order(session, current_user.id, dest_gid)

    created_rows: list[CombatEncounter] = []
    for idx, (name, style, state) in enumerate(entries):
        row = CombatEncounter(
            id=str(uuid.uuid4()),
            owner_id=current_user.id,
            group_id=dest_gid,
            name=name,
            sort_order=start_order + idx,
            system_style=style,
            state_data=state.model_dump(mode="json"),
        )
        session.add(row)
        created_rows.append(row)

    await session.commit()
    if created_group is not None:
        await session.refresh(created_group)
    for row in created_rows:
        await session.refresh(row)
    return created_group, created_rows
