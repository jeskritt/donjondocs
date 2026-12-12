"""
AI Helper Docstring
Purpose: Thin FastAPI REST routers for the modular Card System — `global_cards_router` (`/api/cards`) for browsing official & shared DM/3rd-party card catalogs plus custom card pack import/export, and `character_cards_router` (`/api/character-cards`) for single-row PATCH/DELETE on a character's cards.
Interactions:
- `app.services.card_service`: owns all DB writes & RBAC.
- `app.api.character_routes`: hosts per-character collection endpoints (`/api/characters/{id}/cards`).
- `main.py`: mounts both routers.
"""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, read_json_upload
from app.models.user import User
from app.schemas.cards import (
    CharacterCardOut,
    CharacterCardUpdate,
    GlobalCardCreate,
    GlobalCardOut,
    GlobalCardUpdate,
)
from app.services.card_service import (
    create_global_card,
    delete_character_card,
    delete_global_card,
    duplicate_global_card,
    export_custom_card_pack,
    get_global_card,
    import_custom_card_pack,
    list_global_cards,
    update_character_card,
    update_global_card,
)
from app.services.character_io import MAX_IMPORT_BYTES
from app.user_context import UserContext


global_cards_router = APIRouter()
character_cards_router = APIRouter()


@global_cards_router.get("/", response_model=list[GlobalCardOut])
async def list_global_cards_endpoint(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    source: str | None = Query(default=None),
    card_type: str | None = Query(default=None),
    category: str | None = Query(default=None),
    subtype: str | None = Query(default=None),
    search: str | None = Query(default=None),
    scope: str = Query(default="all"),
):
    rows = await list_global_cards(
        db,
        UserContext.from_user(current_user),
        source=source,
        card_type=card_type,
        category=category,
        subtype=subtype,
        search=search,
        scope=scope,
    )
    return [GlobalCardOut.model_validate(r) for r in rows]


@global_cards_router.post("/", response_model=GlobalCardOut, status_code=201)
async def create_global_card_endpoint(
    payload: GlobalCardCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    row = await create_global_card(db, UserContext.from_user(current_user), payload)
    return GlobalCardOut.model_validate(row)


@global_cards_router.get("/export")
async def export_card_pack_endpoint(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    source: str | None = Query(default=None),
):
    data = await export_custom_card_pack(db, UserContext.from_user(current_user), source=source)
    return Response(
        content=json.dumps(data, indent=2, default=str),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="donjondocs-cards.json"'},
    )


@global_cards_router.post("/import", response_model=list[GlobalCardOut], status_code=201)
async def import_card_pack_endpoint(
    file: UploadFile,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    raw = await read_json_upload(file, MAX_IMPORT_BYTES)
    try:
        envelope = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Invalid JSON file.")
    rows = await import_custom_card_pack(db, envelope, UserContext.from_user(current_user))
    return [GlobalCardOut.model_validate(r) for r in rows]


@global_cards_router.get("/{card_id}", response_model=GlobalCardOut)
async def get_global_card_endpoint(
    card_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    row = await get_global_card(db, card_id, UserContext.from_user(current_user))
    return GlobalCardOut.model_validate(row)


@global_cards_router.patch("/{card_id}", response_model=GlobalCardOut)
async def update_global_card_endpoint(
    card_id: str,
    payload: GlobalCardUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    row = await update_global_card(db, card_id, payload, UserContext.from_user(current_user))
    return GlobalCardOut.model_validate(row)


@global_cards_router.delete("/{card_id}", status_code=204)
async def delete_global_card_endpoint(
    card_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    await delete_global_card(db, card_id, UserContext.from_user(current_user))


@global_cards_router.post("/{card_id}/duplicate", response_model=GlobalCardOut, status_code=201)
async def duplicate_global_card_endpoint(
    card_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    row = await duplicate_global_card(db, card_id, UserContext.from_user(current_user))
    return GlobalCardOut.model_validate(row)


# ---------------------------------------------------------------------------
# Per-row character card edit/delete (`/api/character-cards/{card_id}`)
# ---------------------------------------------------------------------------


@character_cards_router.patch("/{card_id}", response_model=CharacterCardOut)
async def update_character_card_endpoint(
    card_id: str,
    payload: CharacterCardUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    row = await update_character_card(db, card_id, payload, UserContext.from_user(current_user))
    return CharacterCardOut.model_validate(row)


@character_cards_router.delete("/{card_id}", status_code=204)
async def delete_character_card_endpoint(
    card_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    await delete_character_card(db, card_id, UserContext.from_user(current_user))
