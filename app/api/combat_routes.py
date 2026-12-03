"""
AI Helper Docstring
Purpose: REST API router for Combat Tracker encounters (`/api/combat`). Thin wrappers around `combat_service` guarded by `Depends(get_current_user)` on every route.
Interactions:
- `app.services.combat_service`: CRUD, duplicate (full / keeps-only), RBAC.
- `app.schemas.combat`: Pydantic request/response contracts.
- `main.py`: mounts this router at `/api/combat`.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.models.combat import CombatEncounter
from app.schemas.combat import (
    CombatEncounterState,
    EncounterCreate,
    EncounterResponse,
    EncounterUpdate,
)
from app.services.combat_service import (
    create_encounter,
    delete_encounter,
    duplicate_encounter,
    get_encounter,
    list_encounters,
    update_encounter,
)
from app.user_context import UserContext

router = APIRouter()


def _to_response(row: CombatEncounter) -> EncounterResponse:
    return EncounterResponse(
        id=row.id,
        owner_id=row.owner_id,
        name=row.name,
        system_style=row.system_style,
        state_data=CombatEncounterState.model_validate(row.state_data or {}),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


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
