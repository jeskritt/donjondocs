"""
AI Helper Docstring
Purpose: Thin FastAPI REST surface for the Domains Tracker (`/api/domains`). Delegates all DB writes, 4-tier RBAC, Optimistic Concurrency Control (`409 Conflict` via `DomainConflictError`), and export/import to `app.services.domain_service`.
Interactions:
- `app.services.domain_service`: CRUD, OCC updates, stat pill counter adjustments, collaborator shares, copy, export/import.
- `app.services.domain_io`: `MAX_IMPORT_BYTES`, `export_domain_filename`.
- `app.api.deps`: `get_db`, `get_current_user`, `read_json_upload`.
- `main.py`: mounts this router at `/api/domains`.
"""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, read_json_upload
from app.models.user import User
from app.schemas.domain import (
    DomainCardCreate,
    DomainCardGroupCreate,
    DomainCardGroupOut,
    DomainCardGroupReorder,
    DomainCardGroupUpdate,
    DomainCardMove,
    DomainCardOut,
    DomainCardReorder,
    DomainCardUpdate,
    DomainCreate,
    DomainDetailOut,
    DomainShareOut,
    DomainShareUpsert,
    DomainStatAdjust,
    DomainSummaryOut,
    DomainUpdate,
    DomainVisibilityUpdate,
)
from app.services.domain_io import MAX_IMPORT_BYTES, export_domain_filename
from app.services.domain_service import (
    adjust_domain_stat,
    copy_domain,
    create_domain,
    create_domain_card,
    create_domain_group,
    delete_domain,
    delete_domain_card,
    delete_domain_group,
    export_domain,
    get_domain_detail,
    import_domain,
    list_domain_shares,
    list_domains_visible_to,
    move_domain_card,
    remove_domain_share,
    reorder_domain_cards,
    reorder_domain_groups,
    set_domain_visibility,
    update_domain_card,
    update_domain_group,
    update_domain_header,
    upsert_domain_share,
)
from app.user_context import UserContext


router = APIRouter()


@router.get("", response_model=list[DomainSummaryOut])
async def list_domains_endpoint(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    q: str | None = Query(default=None, description="Substring match on name/location/owner."),
    domain_type: str | None = Query(default=None, alias="type", description="Filter by domain_type."),
):
    """List every Domain visible to the caller (owned + invited + public_view)."""
    rows = await list_domains_visible_to(db, UserContext.from_user(current_user))
    if q:
        needle = q.strip().lower()
        rows = [
            r
            for r in rows
            if needle in r.name.lower()
            or needle in r.location.lower()
            or needle in r.owner_display.lower()
        ]
    if domain_type:
        dt = domain_type.strip().lower()
        rows = [r for r in rows if r.domain_type.lower() == dt]
    return rows


@router.post("", response_model=DomainDetailOut, status_code=201)
async def create_domain_endpoint(
    payload: DomainCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await create_domain(db, UserContext.from_user(current_user), payload)


@router.post("/import", response_model=DomainDetailOut, status_code=201)
async def import_domain_endpoint(
    file: UploadFile,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    raw_bytes = await read_json_upload(file, max_bytes=MAX_IMPORT_BYTES)
    try:
        raw = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        from app.services.domain_service import DomainServiceError

        raise DomainServiceError("Invalid JSON file.", status_code=400) from exc
    return await import_domain(db, raw, UserContext.from_user(current_user))


@router.get("/{domain_id}", response_model=DomainDetailOut)
async def get_domain_endpoint(
    domain_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await get_domain_detail(db, domain_id, UserContext.from_user(current_user))


@router.patch("/{domain_id}", response_model=DomainDetailOut)
async def update_domain_endpoint(
    domain_id: str,
    payload: DomainUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await update_domain_header(db, domain_id, payload, UserContext.from_user(current_user))


@router.patch("/{domain_id}/visibility", response_model=DomainDetailOut)
async def set_visibility_endpoint(
    domain_id: str,
    payload: DomainVisibilityUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await set_domain_visibility(
        db, domain_id, payload.visibility, UserContext.from_user(current_user)
    )


@router.post("/{domain_id}/stats/{stat_id}/adjust", response_model=DomainDetailOut)
async def adjust_stat_endpoint(
    domain_id: str,
    stat_id: str,
    payload: DomainStatAdjust,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await adjust_domain_stat(
        db, domain_id, stat_id, payload.delta, UserContext.from_user(current_user)
    )


@router.delete("/{domain_id}", status_code=204)
async def delete_domain_endpoint(
    domain_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    await delete_domain(db, domain_id, UserContext.from_user(current_user))
    return Response(status_code=204)


@router.post("/{domain_id}/copy", response_model=DomainDetailOut, status_code=201)
async def copy_domain_endpoint(
    domain_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await copy_domain(db, domain_id, UserContext.from_user(current_user))


@router.get("/{domain_id}/export")
async def export_domain_endpoint(
    domain_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    envelope = await export_domain(db, domain_id, UserContext.from_user(current_user))
    filename = export_domain_filename(envelope["domain"]["name"])
    return Response(
        content=json.dumps(envelope, indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Card Groups
# ---------------------------------------------------------------------------

@router.post("/{domain_id}/groups", response_model=DomainCardGroupOut, status_code=201)
async def create_group_endpoint(
    domain_id: str,
    payload: DomainCardGroupCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await create_domain_group(db, domain_id, payload, UserContext.from_user(current_user))


@router.put("/{domain_id}/groups/reorder", response_model=list[DomainCardGroupOut])
async def reorder_groups_endpoint(
    domain_id: str,
    payload: DomainCardGroupReorder,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await reorder_domain_groups(
        db, domain_id, payload.group_ids, UserContext.from_user(current_user)
    )


@router.patch("/{domain_id}/groups/{group_id}", response_model=DomainCardGroupOut)
async def update_group_endpoint(
    domain_id: str,
    group_id: str,
    payload: DomainCardGroupUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await update_domain_group(
        db, domain_id, group_id, payload, UserContext.from_user(current_user)
    )


@router.delete("/{domain_id}/groups/{group_id}", status_code=204)
async def delete_group_endpoint(
    domain_id: str,
    group_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    await delete_domain_group(db, domain_id, group_id, UserContext.from_user(current_user))
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Cards
# ---------------------------------------------------------------------------

@router.post("/{domain_id}/cards", response_model=DomainCardOut, status_code=201)
async def create_card_endpoint(
    domain_id: str,
    payload: DomainCardCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await create_domain_card(db, domain_id, payload, UserContext.from_user(current_user))


@router.put("/{domain_id}/cards/reorder", response_model=list[DomainCardOut])
async def reorder_cards_endpoint(
    domain_id: str,
    payload: DomainCardReorder,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await reorder_domain_cards(
        db, domain_id, payload.card_ids, UserContext.from_user(current_user)
    )


@router.put("/{domain_id}/cards/move", response_model=list[DomainCardOut])
async def move_card_endpoint(
    domain_id: str,
    payload: DomainCardMove,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await move_domain_card(
        db,
        domain_id,
        payload.card_id,
        payload.target_group_id,
        payload.target_card_ids,
        UserContext.from_user(current_user),
    )


@router.patch("/{domain_id}/cards/{card_id}", response_model=DomainCardOut)
async def update_card_endpoint(
    domain_id: str,
    card_id: str,
    payload: DomainCardUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await update_domain_card(
        db, domain_id, card_id, payload, UserContext.from_user(current_user)
    )


@router.delete("/{domain_id}/cards/{card_id}", status_code=204)
async def delete_card_endpoint(
    domain_id: str,
    card_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    await delete_domain_card(db, domain_id, card_id, UserContext.from_user(current_user))
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Collaborator Shares (owner/admin only)
# ---------------------------------------------------------------------------

@router.get("/{domain_id}/shares", response_model=list[DomainShareOut])
async def list_shares_endpoint(
    domain_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await list_domain_shares(db, domain_id, UserContext.from_user(current_user))


@router.put("/{domain_id}/shares", response_model=DomainShareOut)
async def upsert_share_endpoint(
    domain_id: str,
    payload: DomainShareUpsert,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await upsert_domain_share(db, domain_id, payload, UserContext.from_user(current_user))


@router.delete("/{domain_id}/shares/{target_user_id}", status_code=204)
async def remove_share_endpoint(
    domain_id: str,
    target_user_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    await remove_domain_share(db, domain_id, target_user_id, UserContext.from_user(current_user))
    return Response(status_code=204)
