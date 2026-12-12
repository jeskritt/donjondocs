"""
AI Helper Docstring
Purpose: REST API router for Combat Tracker encounters & Adventure Groups (`/api/combat`). Thin wrappers around `combat_service` guarded by `Depends(get_current_user)` on every route.
Interactions:
- `app.services.combat_service`: group/encounter CRUD, drag-reorder, duplicate (full / keeps-only), export/import, RBAC.
- `app.schemas.combat`: Pydantic request/response contracts.
- `main.py`: mounts this router at `/api/combat`.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.models.combat import CombatEncounter, CombatEncounterGroup
from app.schemas.combat import (
    CombatEncounterState,
    DifficultyCalculatorId,
    EncounterCreate,
    EncounterGroupCreate,
    EncounterGroupResponse,
    EncounterGroupUpdate,
    EncounterReorderRequest,
    EncounterResponse,
    EncounterUpdate,
)
from app.services.combat_difficulty import evaluate_encounter_difficulty
from app.services.combat_service import (
    create_encounter,
    create_encounter_group,
    delete_encounter,
    delete_encounter_group,
    duplicate_encounter,
    export_adventure_pack,
    export_encounter,
    get_encounter,
    import_combat_payload,
    list_encounter_groups,
    list_encounters,
    move_and_reorder_encounters,
    reorder_encounter_groups,
    update_encounter,
    update_encounter_group,
)
from app.user_context import UserContext

router = APIRouter()


def _to_group_response(row: CombatEncounterGroup) -> EncounterGroupResponse:
    return EncounterGroupResponse(
        id=row.id,
        owner_id=row.owner_id,
        name=row.name,
        sort_order=row.sort_order,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_response(row: CombatEncounter) -> EncounterResponse:
    return EncounterResponse(
        id=row.id,
        owner_id=row.owner_id,
        group_id=row.group_id,
        name=row.name,
        sort_order=row.sort_order,
        system_style=row.system_style,
        state_data=CombatEncounterState.model_validate(row.state_data or {}),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


# ---------------------------------------------------------------------------
# Adventure / Encounter Groups
# ---------------------------------------------------------------------------

@router.get("/groups", response_model=list[EncounterGroupResponse])
async def api_list_encounter_groups(
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    rows = await list_encounter_groups(db, current_user)
    return [_to_group_response(r) for r in rows]


@router.post("/groups", response_model=EncounterGroupResponse, status_code=201)
async def api_create_encounter_group(
    payload: EncounterGroupCreate,
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    row = await create_encounter_group(db, current_user, payload)
    return _to_group_response(row)


@router.put("/groups/reorder", response_model=list[EncounterGroupResponse])
async def api_reorder_encounter_groups(
    ordered_ids: list[str] = Body(..., embed=True),
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    rows = await reorder_encounter_groups(db, current_user, ordered_ids)
    return [_to_group_response(r) for r in rows]


@router.put("/groups/{group_id}", response_model=EncounterGroupResponse)
async def api_update_encounter_group(
    group_id: str,
    payload: EncounterGroupUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    row = await update_encounter_group(db, group_id, current_user, payload)
    return _to_group_response(row)


@router.get("/groups/{group_id}/export")
async def api_export_adventure_pack(
    group_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    return await export_adventure_pack(db, group_id, current_user)


@router.delete("/groups/{group_id}", status_code=204)
async def api_delete_encounter_group(
    group_id: str,
    delete_encounters: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    await delete_encounter_group(db, group_id, current_user, delete_encounters=delete_encounters)


# ---------------------------------------------------------------------------
# Import & Reorder (defined before `/{encounter_id}` so path matching is clean)
# ---------------------------------------------------------------------------

@router.post("/import", status_code=201)
async def api_import_combat(
    envelope: dict[str, Any] = Body(...),
    target_group_id: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    grp, rows = await import_combat_payload(db, current_user, envelope, target_group_id=target_group_id)
    return {
        "group": _to_group_response(grp).model_dump(mode="json") if grp else None,
        "encounters": [_to_response(r).model_dump(mode="json") for r in rows],
    }


@router.put("/reorder", response_model=EncounterResponse)
async def api_reorder_encounters(
    payload: EncounterReorderRequest,
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    row = await move_and_reorder_encounters(
        db,
        current_user,
        payload.encounter_id,
        payload.target_group_id,
        payload.ordered_ids,
    )
    return _to_response(row)


# ---------------------------------------------------------------------------
# Encounters CRUD & Export
# ---------------------------------------------------------------------------

@router.get("/", response_model=list[EncounterResponse])
async def api_list_encounters(
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    rows = await list_encounters(db, current_user)
    return [_to_response(r) for r in rows]


@router.post("/", response_model=EncounterResponse, status_code=201)
async def api_create_encounter(
    payload: EncounterCreate,
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    row = await create_encounter(db, current_user, payload)
    return _to_response(row)


@router.get("/{encounter_id}", response_model=EncounterResponse)
async def api_get_encounter(
    encounter_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    row = await get_encounter(db, encounter_id, current_user)
    return _to_response(row)


@router.get("/{encounter_id}/difficulty")
async def api_get_encounter_difficulty(
    encounter_id: str,
    calculator: DifficultyCalculatorId | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    """Evaluate combat difficulty for a saved encounter (with optional calculator override)."""
    row = await get_encounter(db, encounter_id, current_user)
    state = CombatEncounterState.model_validate(row.state_data or {})
    assessment = evaluate_encounter_difficulty(
        state,
        row.system_style,
        calculator_override=calculator,
    )
    return assessment.to_dict()


@router.get("/{encounter_id}/export")
async def api_export_encounter(
    encounter_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    return await export_encounter(db, encounter_id, current_user)


@router.put("/{encounter_id}", response_model=EncounterResponse)
async def api_update_encounter(
    encounter_id: str,
    payload: EncounterUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    row = await update_encounter(db, encounter_id, current_user, payload)
    return _to_response(row)


@router.post("/{encounter_id}/duplicate", response_model=EncounterResponse, status_code=201)
async def api_duplicate_encounter(
    encounter_id: str,
    keeps_only: bool = Query(default=False),
    name: str | None = Query(default=None, max_length=120),
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    row = await duplicate_encounter(
        db,
        encounter_id,
        current_user,
        keeps_only=keeps_only,
        new_name=name,
    )
    return _to_response(row)


@router.delete("/{encounter_id}", status_code=204)
async def api_delete_encounter(
    encounter_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: UserContext = Depends(get_current_user),
):
    await delete_encounter(db, encounter_id, current_user)
