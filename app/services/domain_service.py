"""
AI Helper Docstring
Purpose: Async DB service for the Domains Tracker (`domains`, `domain_card_groups`, `domain_cards`, `domain_shares`). Enforces 4-tier RBAC (`owner` / `edit` / `view` / `none`), collapsible/custom card group CRUD, row-level card CRUD & cross-group moves, atomic Optimistic Concurrency Control (`version` checks raising `DomainConflictError` on HTTP 409), conflict-safe header stat `+/-` counters, private copying, collaborator invite management, and JSON export/import.
Interactions:
- `app.models.domain.{DomainSheet, DomainCardGroup, DomainCard, DomainShare}`: ORM targets.
- `app.schemas.domain`: Pydantic validation and response DTOs.
- `app.services.domain_templates`: starter header stats, starter card groups & starter cards on create.
- `app.services.domain_io`: portable v2 JSON export/import envelopes.
- `app.api.domain_routes` & `app.ui.pages.domains`: sole callers.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable, Literal

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.domain import DomainCard, DomainCardGroup, DomainShare, DomainSheet
from app.models.user import User
from app.schemas.domain import (
    DomainCardCreate,
    DomainCardGroupCreate,
    DomainCardGroupOut,
    DomainCardGroupUpdate,
    DomainCardOut,
    DomainCardUpdate,
    DomainCreate,
    DomainDetailOut,
    DomainEffectiveAccess,
    DomainShareOut,
    DomainShareUpsert,
    DomainStatPill,
    DomainSummaryOut,
    DomainUpdate,
    DomainVisibility,
)
from app.services._errors import (  # noqa: F401 (re-exported for UI callers)
    DomainConflictError,
    DomainServiceError,
)
from app.services.domain_io import build_domain_export, parse_domain_import
from app.services.domain_templates import (
    build_starter_cards,
    build_starter_groups,
    build_starter_stats,
    get_domain_template,
)
from app.user_context import UserContext
from app.user_roles import UserRole


AccessLevel = Literal["owner", "edit", "view", "none"]


def resolve_domain_access(
    domain: DomainSheet,
    share_permission: str | None,
    user: UserContext,
) -> AccessLevel:
    """Resolve effective permission for `user` on `domain`."""
    if domain.owner_id == user.id or user.role == UserRole.ADMIN:
        return "owner"
    if share_permission == "edit":
        return "edit"
    if share_permission == "view" or domain.visibility == "public_view":
        return "view"
    return "none"


async def _username_map(session: AsyncSession, user_ids: Iterable[str | None]) -> dict[str, str]:
    ids = {uid for uid in user_ids if uid}
    if not ids:
        return {}
    stmt = select(User.id, User.username).where(User.id.in_(ids))
    return {uid: uname for uid, uname in (await session.execute(stmt)).all()}


async def _get_share_permission(
    session: AsyncSession, domain_id: str, user_id: str
) -> str | None:
    stmt = select(DomainShare.permission).where(
        DomainShare.domain_id == domain_id,
        DomainShare.user_id == user_id,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def _load_domain_with_access(
    session: AsyncSession,
    domain_id: str,
    user: UserContext,
    *,
    required: Literal["view", "edit", "owner"] = "view",
) -> tuple[DomainSheet, DomainEffectiveAccess]:
    """Fetch a Domain and verify the caller holds at least `required` access."""
    domain = await session.get(DomainSheet, domain_id)
    if domain is None:
        raise DomainServiceError("Domain not found.", status_code=404)

    share_perm = None
    if domain.owner_id != user.id and user.role != UserRole.ADMIN:
        share_perm = await _get_share_permission(session, domain_id, user.id)

    access = resolve_domain_access(domain, share_perm, user)
    if access == "none":
        raise DomainServiceError("You don't have access to this domain.", status_code=403)
    if required == "edit" and access not in ("owner", "edit"):
        raise DomainServiceError("You don't have permission to edit this domain.", status_code=403)
    if required == "owner" and access != "owner":
        raise DomainServiceError("Only the owner can perform this action.", status_code=403)
    return domain, access


async def _validate_group_id(
    session: AsyncSession, domain_id: str, group_id: str | None
) -> str | None:
    if group_id is None or not str(group_id).strip():
        return None
    grp = await session.get(DomainCardGroup, group_id)
    if grp is None or grp.domain_id != domain_id:
        raise DomainServiceError("Card group not found in this domain.", status_code=404)
    return grp.id


def _serialize_group(group: DomainCardGroup) -> DomainCardGroupOut:
    return DomainCardGroupOut(
        id=group.id,
        domain_id=group.domain_id,
        name=group.name,
        icon=group.icon,
        sort_order=group.sort_order,
    )


def _serialize_card(card: DomainCard, umap: dict[str, str]) -> DomainCardOut:
    return DomainCardOut(
        id=card.id,
        domain_id=card.domain_id,
        group_id=card.group_id,
        title=card.title,
        category=card.category,
        level=card.level,
        cost=card.cost,
        upkeep=card.upkeep,
        quantity=card.quantity,
        status=card.status,  # type: ignore[arg-type]
        body_md=card.body_md,
        sort_order=card.sort_order,
        version=card.version,
        updated_by_id=card.updated_by_id,
        updated_by_username=umap.get(card.updated_by_id) if card.updated_by_id else None,
        created_at=card.created_at,
        updated_at=card.updated_at,
    )


def _serialize_header_for_conflict(domain: DomainSheet, umap: dict[str, str]) -> dict:
    return {
        "id": domain.id,
        "name": domain.name,
        "domain_type": domain.domain_type,
        "location": domain.location,
        "owner_display": domain.owner_display,
        "summary_md": domain.summary_md,
        "header_stats": [
            DomainStatPill.model_validate(s).model_dump()
            for s in (domain.header_stats or [])
        ],
        "version": domain.version,
        "updated_by_username": umap.get(domain.updated_by_id) if domain.updated_by_id else None,
        "updated_at": domain.updated_at.isoformat() if domain.updated_at else None,
    }


async def _build_detail(
    session: AsyncSession,
    domain: DomainSheet,
    access: DomainEffectiveAccess,
) -> DomainDetailOut:
    groups_stmt = (
        select(DomainCardGroup)
        .where(DomainCardGroup.domain_id == domain.id)
        .order_by(DomainCardGroup.sort_order.asc(), DomainCardGroup.created_at.asc())
    )
    groups = list((await session.execute(groups_stmt)).scalars().all())

    cards_stmt = (
        select(DomainCard)
        .where(DomainCard.domain_id == domain.id)
        .order_by(DomainCard.sort_order.asc(), DomainCard.created_at.asc())
    )
    cards = list((await session.execute(cards_stmt)).scalars().all())

    shares: list[DomainShare] = []
    if access == "owner":
        shares_stmt = (
            select(DomainShare)
            .where(DomainShare.domain_id == domain.id)
            .order_by(DomainShare.created_at.asc())
        )
        shares = list((await session.execute(shares_stmt)).scalars().all())

    user_ids: set[str | None] = {domain.owner_id, domain.updated_by_id}
    for c in cards:
        user_ids.add(c.updated_by_id)
    for s in shares:
        user_ids.add(s.user_id)
    umap = await _username_map(session, user_ids)

    parsed_stats = [
        DomainStatPill.model_validate(item) for item in (domain.header_stats or [])
    ]
    return DomainDetailOut(
        id=domain.id,
        owner_id=domain.owner_id,
        owner_username=umap.get(domain.owner_id, ""),
        name=domain.name,
        domain_type=domain.domain_type,  # type: ignore[arg-type]
        location=domain.location,
        owner_display=domain.owner_display,
        summary_md=domain.summary_md,
        header_stats=parsed_stats,
        visibility=domain.visibility,  # type: ignore[arg-type]
        version=domain.version,
        my_permission=access,
        updated_by_id=domain.updated_by_id,
        updated_by_username=umap.get(domain.updated_by_id) if domain.updated_by_id else None,
        created_at=domain.created_at,
        updated_at=domain.updated_at,
        groups=[_serialize_group(g) for g in groups],
        cards=[_serialize_card(c, umap) for c in cards],
        shares=[
            DomainShareOut(
                id=s.id,
                domain_id=s.domain_id,
                user_id=s.user_id,
                username=umap.get(s.user_id, ""),
                permission=s.permission,  # type: ignore[arg-type]
            )
            for s in shares
        ],
    )


# ---------------------------------------------------------------------------
# Domain CRUD
# ---------------------------------------------------------------------------

async def list_domains_visible_to(
    session: AsyncSession, user: UserContext
) -> list[DomainSummaryOut]:
    """Return every Domain visible to `user` (owned + invited + public_view)."""
    my_shares_stmt = select(DomainShare.domain_id, DomainShare.permission).where(
        DomainShare.user_id == user.id
    )
    my_share_map: dict[str, str] = {
        did: perm for did, perm in (await session.execute(my_shares_stmt)).all()
    }

    conditions = [
        DomainSheet.owner_id == user.id,
        DomainSheet.visibility == "public_view",
    ]
    if my_share_map:
        conditions.append(DomainSheet.id.in_(list(my_share_map.keys())))

    stmt = (
        select(DomainSheet)
        .where(or_(*conditions))
        .order_by(DomainSheet.updated_at.desc(), DomainSheet.name.asc())
    )
    rows = list((await session.execute(stmt)).scalars().all())
    if not rows:
        return []

    domain_ids = [r.id for r in rows]

    card_counts_stmt = (
        select(DomainCard.domain_id, func.count(DomainCard.id))
        .where(DomainCard.domain_id.in_(domain_ids))
        .group_by(DomainCard.domain_id)
    )
    card_counts = {did: int(cnt) for did, cnt in (await session.execute(card_counts_stmt)).all()}

    share_counts_stmt = (
        select(DomainShare.domain_id, func.count(DomainShare.id))
        .where(DomainShare.domain_id.in_(domain_ids))
        .group_by(DomainShare.domain_id)
    )
    share_counts = {did: int(cnt) for did, cnt in (await session.execute(share_counts_stmt)).all()}

    umap = await _username_map(
        session,
        {r.owner_id for r in rows} | {r.updated_by_id for r in rows},
    )

    out: list[DomainSummaryOut] = []
    for r in rows:
        access = resolve_domain_access(r, my_share_map.get(r.id), user)
        if access == "none":
            continue
        out.append(
            DomainSummaryOut(
                id=r.id,
                owner_id=r.owner_id,
                owner_username=umap.get(r.owner_id, ""),
                name=r.name,
                domain_type=r.domain_type,  # type: ignore[arg-type]
                location=r.location,
                owner_display=r.owner_display,
                visibility=r.visibility,  # type: ignore[arg-type]
                version=r.version,
                card_count=card_counts.get(r.id, 0),
                share_count=share_counts.get(r.id, 0) if access == "owner" else 0,
                my_permission=access,
                updated_by_username=umap.get(r.updated_by_id) if r.updated_by_id else None,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
        )
    return out


async def get_domain_detail(
    session: AsyncSession, domain_id: str, user: UserContext
) -> DomainDetailOut:
    """Fetch a single Domain with ordered card groups, ordered cards, and (for owners/admins) shares."""
    domain, access = await _load_domain_with_access(session, domain_id, user, required="view")
    return await _build_detail(session, domain, access)


async def create_domain(
    session: AsyncSession,
    user: UserContext,
    payload: DomainCreate,
    *,
    initial_groups: list[DomainCardGroupCreate] | None = None,
    initial_cards: list[tuple[DomainCardCreate, str | None]] | None = None,
) -> DomainDetailOut:
    """Create a new Domain owned by `user`, optionally seeding starter stats, groups & cards."""
    tpl = get_domain_template(payload.domain_type)

    if payload.header_stats is not None:
        stats = [s.model_dump() for s in payload.header_stats]
    elif payload.seed_template:
        stats = [s.model_dump() for s in build_starter_stats(payload.domain_type)]
    else:
        stats = []

    summary_md = payload.summary_md
    if not summary_md and payload.seed_template:
        summary_md = tpl.summary_md

    domain = DomainSheet(
        owner_id=user.id,
        name=payload.name,
        domain_type=payload.domain_type,
        location=payload.location,
        owner_display=payload.owner_display,
        summary_md=summary_md,
        header_stats=stats,
        visibility=payload.visibility,
        version=1,
        updated_by_id=user.id,
    )
    session.add(domain)
    await session.flush()

    groups_to_seed = (
        initial_groups
        if initial_groups is not None
        else (build_starter_groups(payload.domain_type) if payload.seed_template else [])
    )
    group_id_by_name: dict[str, str] = {}
    for gidx, g in enumerate(groups_to_seed):
        grp_row = DomainCardGroup(
            domain_id=domain.id,
            name=g.name,
            icon=g.icon,
            sort_order=gidx,
        )
        session.add(grp_row)
        await session.flush()
        group_id_by_name[g.name] = grp_row.id

    cards_to_seed = (
        initial_cards
        if initial_cards is not None
        else (build_starter_cards(payload.domain_type) if payload.seed_template else [])
    )
    for idx, (c, gname) in enumerate(cards_to_seed):
        resolved_gid = group_id_by_name.get(gname) if gname else None
        session.add(
            DomainCard(
                domain_id=domain.id,
                group_id=resolved_gid,
                title=c.title,
                category=c.category,
                level=c.level,
                cost=c.cost,
                upkeep=c.upkeep,
                quantity=c.quantity,
                status=c.status,
                body_md=c.body_md,
                sort_order=idx,
                version=1,
                updated_by_id=user.id,
            )
        )

    await session.commit()
    await session.refresh(domain)
    return await _build_detail(session, domain, "owner")


async def update_domain_header(
    session: AsyncSession,
    domain_id: str,
    payload: DomainUpdate,
    user: UserContext,
) -> DomainDetailOut:
    """Update a Domain's header/stats with atomic Optimistic Concurrency Control."""
    domain, access = await _load_domain_with_access(session, domain_id, user, required="edit")

    diff = payload.model_dump(exclude_unset=True, exclude={"expected_version"})
    if "header_stats" in diff and diff["header_stats"] is not None:
        diff["header_stats"] = [
            DomainStatPill.model_validate(s).model_dump() for s in diff["header_stats"]
        ]

    now = datetime.now(timezone.utc)
    stmt = (
        update(DomainSheet)
        .where(
            DomainSheet.id == domain_id,
            DomainSheet.version == payload.expected_version,
        )
        .values(
            **diff,
            version=DomainSheet.version + 1,
            updated_by_id=user.id,
            updated_at=now,
        )
    )
    res = await session.execute(stmt)
    if res.rowcount == 0:
        await session.rollback()
        fresh = await session.get(DomainSheet, domain_id)
        if fresh is None:
            raise DomainServiceError("Domain not found.", status_code=404)
        umap = await _username_map(session, [fresh.updated_by_id])
        editor = umap.get(fresh.updated_by_id) or "another user"
        raise DomainConflictError(
            f"This domain header was updated by {editor} while you were editing.",
            latest=_serialize_header_for_conflict(fresh, umap),
        )

    await session.commit()
    await session.refresh(domain)
    return await _build_detail(session, domain, access)


async def adjust_domain_stat(
    session: AsyncSession,
    domain_id: str,
    stat_id: str,
    delta: int,
    user: UserContext,
) -> DomainDetailOut:
    """Atomically increment/decrement one counter stat pill with retry on concurrent edits."""
    domain, access = await _load_domain_with_access(session, domain_id, user, required="edit")

    for _attempt in range(3):
        stats_raw = list(domain.header_stats or [])
        found_idx: int | None = None
        for idx, raw_pill in enumerate(stats_raw):
            if str(raw_pill.get("id", "")) == stat_id:
                found_idx = idx
                break
        if found_idx is None:
            raise DomainServiceError("Stat pill not found.", status_code=404)

        pill = DomainStatPill.model_validate(stats_raw[found_idx])
        if pill.kind != "counter":
            raise DomainServiceError("Only counter stats can be adjusted with +/-.", status_code=400)

        pill.value = int(pill.value) + delta
        new_stats = [
            (pill.model_dump() if i == found_idx else DomainStatPill.model_validate(s).model_dump())
            for i, s in enumerate(stats_raw)
        ]

        now = datetime.now(timezone.utc)
        stmt = (
            update(DomainSheet)
            .where(
                DomainSheet.id == domain_id,
                DomainSheet.version == domain.version,
            )
            .values(
                header_stats=new_stats,
                version=DomainSheet.version + 1,
                updated_by_id=user.id,
                updated_at=now,
            )
        )
        res = await session.execute(stmt)
        if res.rowcount == 1:
            await session.commit()
            await session.refresh(domain)
            return await _build_detail(session, domain, access)

        await session.rollback()
        fresh = await session.get(DomainSheet, domain_id)
        if fresh is None:
            raise DomainServiceError("Domain not found.", status_code=404)
        domain = fresh

    umap = await _username_map(session, [domain.updated_by_id])
    raise DomainConflictError(
        "Could not apply stat adjustment due to simultaneous edits — please retry.",
        latest=_serialize_header_for_conflict(domain, umap),
    )


async def delete_domain(
    session: AsyncSession, domain_id: str, user: UserContext
) -> None:
    """Delete a Domain and all of its groups/cards/shares (owner/admin only)."""
    domain, _ = await _load_domain_with_access(session, domain_id, user, required="owner")
    await session.delete(domain)
    await session.commit()


async def copy_domain(
    session: AsyncSession, source_id: str, user: UserContext
) -> DomainDetailOut:
    """Fork any visible Domain (preserving card groups & cards) into a private copy owned by `user`."""
    source, _ = await _load_domain_with_access(session, source_id, user, required="view")

    groups_stmt = (
        select(DomainCardGroup)
        .where(DomainCardGroup.domain_id == source.id)
        .order_by(DomainCardGroup.sort_order.asc(), DomainCardGroup.created_at.asc())
    )
    source_groups = list((await session.execute(groups_stmt)).scalars().all())
    group_name_by_id = {g.id: g.name for g in source_groups}

    cards_stmt = (
        select(DomainCard)
        .where(DomainCard.domain_id == source.id)
        .order_by(DomainCard.sort_order.asc(), DomainCard.created_at.asc())
    )
    source_cards = list((await session.execute(cards_stmt)).scalars().all())

    fresh_stats = [
        DomainStatPill(
            label=s.get("label", ""),
            value=s.get("value", ""),
            kind=s.get("kind", "text"),
            unit=s.get("unit", ""),
        )
        for s in (source.header_stats or [])
        if isinstance(s, dict)
    ]
    create_payload = DomainCreate(
        name=f"{source.name} (Copy)"[:120],
        domain_type=source.domain_type,  # type: ignore[arg-type]
        location=source.location,
        owner_display=source.owner_display,
        summary_md=source.summary_md,
        header_stats=fresh_stats,
        visibility="private",  # always reset on copy
        seed_template=False,
    )
    group_payloads = [
        DomainCardGroupCreate(name=g.name, icon=g.icon) for g in source_groups
    ]
    card_payloads = [
        (
            DomainCardCreate(
                title=c.title,
                category=c.category,
                level=c.level,
                cost=c.cost,
                upkeep=c.upkeep,
                quantity=c.quantity,
                status=c.status,  # type: ignore[arg-type]
                body_md=c.body_md,
            ),
            group_name_by_id.get(c.group_id) if c.group_id else None,
        )
        for c in source_cards
    ]
    return await create_domain(
        session,
        user,
        create_payload,
        initial_groups=group_payloads,
        initial_cards=card_payloads,
    )


# ---------------------------------------------------------------------------
# Card Group CRUD
# ---------------------------------------------------------------------------

async def _next_group_sort_order(session: AsyncSession, domain_id: str) -> int:
    stmt = select(func.max(DomainCardGroup.sort_order)).where(
        DomainCardGroup.domain_id == domain_id
    )
    cur_max = (await session.execute(stmt)).scalar()
    return 0 if cur_max is None else int(cur_max) + 1


async def create_domain_group(
    session: AsyncSession,
    domain_id: str,
    payload: DomainCardGroupCreate,
    user: UserContext,
) -> DomainCardGroupOut:
    """Create a collapsible card group inside a Domain (owner/admin/edit)."""
    await _load_domain_with_access(session, domain_id, user, required="edit")
    next_order = await _next_group_sort_order(session, domain_id)
    grp = DomainCardGroup(
        domain_id=domain_id,
        name=payload.name,
        icon=payload.icon,
        sort_order=next_order,
    )
    session.add(grp)
    await session.commit()
    await session.refresh(grp)
    return _serialize_group(grp)


async def update_domain_group(
    session: AsyncSession,
    domain_id: str,
    group_id: str,
    payload: DomainCardGroupUpdate,
    user: UserContext,
) -> DomainCardGroupOut:
    """Rename or change the icon of a card group (owner/admin/edit)."""
    await _load_domain_with_access(session, domain_id, user, required="edit")
    grp = await session.get(DomainCardGroup, group_id)
    if grp is None or grp.domain_id != domain_id:
        raise DomainServiceError("Card group not found.", status_code=404)
    diff = payload.model_dump(exclude_unset=True)
    for k, v in diff.items():
        if v is not None:
            setattr(grp, k, v)
    await session.commit()
    await session.refresh(grp)
    return _serialize_group(grp)


async def delete_domain_group(
    session: AsyncSession,
    domain_id: str,
    group_id: str,
    user: UserContext,
) -> None:
    """Delete a card group, moving any member cards cleanly to Ungrouped (`group_id = None`)."""
    await _load_domain_with_access(session, domain_id, user, required="edit")
    grp = await session.get(DomainCardGroup, group_id)
    if grp is None or grp.domain_id != domain_id:
        raise DomainServiceError("Card group not found.", status_code=404)
    # Explicitly clear group_id so SQLite without PRAGMA foreign_keys behaves identically to Postgres.
    await session.execute(
        update(DomainCard)
        .where(DomainCard.domain_id == domain_id, DomainCard.group_id == group_id)
        .values(group_id=None)
    )
    await session.delete(grp)
    await session.commit()


async def reorder_domain_groups(
    session: AsyncSession,
    domain_id: str,
    group_ids: list[str],
    user: UserContext,
) -> list[DomainCardGroupOut]:
    """Persist display ordering for a Domain's card groups (owner/admin/edit)."""
    await _load_domain_with_access(session, domain_id, user, required="edit")
    stmt = (
        select(DomainCardGroup)
        .where(DomainCardGroup.domain_id == domain_id)
        .order_by(DomainCardGroup.sort_order.asc(), DomainCardGroup.created_at.asc())
    )
    existing = list((await session.execute(stmt)).scalars().all())
    by_id = {g.id: g for g in existing}

    ordered_ids: list[str] = []
    seen: set[str] = set()
    for gid in group_ids:
        if gid in by_id and gid not in seen:
            ordered_ids.append(gid)
            seen.add(gid)
    for g in existing:
        if g.id not in seen:
            ordered_ids.append(g.id)

    for idx, gid in enumerate(ordered_ids):
        if by_id[gid].sort_order != idx:
            by_id[gid].sort_order = idx

    await session.commit()
    return [_serialize_group(by_id[gid]) for gid in ordered_ids]


# ---------------------------------------------------------------------------
# Card CRUD (row-level isolation + per-card OCC)
# ---------------------------------------------------------------------------

async def _next_card_sort_order(
    session: AsyncSession, domain_id: str, group_id: str | None = None
) -> int:
    stmt = select(func.max(DomainCard.sort_order)).where(DomainCard.domain_id == domain_id)
    if group_id is None:
        stmt = stmt.where(DomainCard.group_id.is_(None))
    else:
        stmt = stmt.where(DomainCard.group_id == group_id)
    cur_max = (await session.execute(stmt)).scalar()
    return 0 if cur_max is None else int(cur_max) + 1


async def create_domain_card(
    session: AsyncSession,
    domain_id: str,
    payload: DomainCardCreate,
    user: UserContext,
) -> DomainCardOut:
    """Append a new card to a Domain (optionally inside a card group)."""
    await _load_domain_with_access(session, domain_id, user, required="edit")
    valid_gid = await _validate_group_id(session, domain_id, payload.group_id)
    next_order = await _next_card_sort_order(session, domain_id, valid_gid)

    card = DomainCard(
        domain_id=domain_id,
        group_id=valid_gid,
        title=payload.title,
        category=payload.category,
        level=payload.level,
        cost=payload.cost,
        upkeep=payload.upkeep,
        quantity=payload.quantity,
        status=payload.status,
        body_md=payload.body_md,
        sort_order=next_order,
        version=1,
        updated_by_id=user.id,
    )
    session.add(card)
    await session.commit()
    await session.refresh(card)
    umap = await _username_map(session, [card.updated_by_id])
    return _serialize_card(card, umap)


async def update_domain_card(
    session: AsyncSession,
    domain_id: str,
    card_id: str,
    payload: DomainCardUpdate,
    user: UserContext,
) -> DomainCardOut:
    """Update a single card with per-card atomic Optimistic Concurrency Control."""
    await _load_domain_with_access(session, domain_id, user, required="edit")

    card = await session.get(DomainCard, card_id)
    if card is None or card.domain_id != domain_id:
        raise DomainServiceError("Card not found.", status_code=404)

    diff = payload.model_dump(exclude_unset=True, exclude={"expected_version"})
    if "group_id" in diff:
        diff["group_id"] = await _validate_group_id(session, domain_id, diff["group_id"])

    now = datetime.now(timezone.utc)
    stmt = (
        update(DomainCard)
        .where(
            DomainCard.id == card_id,
            DomainCard.domain_id == domain_id,
            DomainCard.version == payload.expected_version,
        )
        .values(
            **diff,
            version=DomainCard.version + 1,
            updated_by_id=user.id,
            updated_at=now,
        )
    )
    res = await session.execute(stmt)
    if res.rowcount == 0:
        await session.rollback()
        fresh = await session.get(DomainCard, card_id)
        if fresh is None or fresh.domain_id != domain_id:
            raise DomainServiceError("Card was deleted by another user.", status_code=404)
        umap = await _username_map(session, [fresh.updated_by_id])
        editor = umap.get(fresh.updated_by_id) or "another user"
        raise DomainConflictError(
            f"'{fresh.title}' was updated by {editor} while you were editing.",
            latest=_serialize_card(fresh, umap).model_dump(mode="json"),
        )

    await session.commit()
    await session.refresh(card)
    umap = await _username_map(session, [card.updated_by_id])
    return _serialize_card(card, umap)


async def delete_domain_card(
    session: AsyncSession,
    domain_id: str,
    card_id: str,
    user: UserContext,
) -> None:
    """Delete a single card (owner/admin/edit)."""
    await _load_domain_with_access(session, domain_id, user, required="edit")
    card = await session.get(DomainCard, card_id)
    if card is None or card.domain_id != domain_id:
        raise DomainServiceError("Card not found.", status_code=404)
    await session.delete(card)
    await session.commit()


async def reorder_domain_cards(
    session: AsyncSession,
    domain_id: str,
    card_ids: list[str],
    user: UserContext,
) -> list[DomainCardOut]:
    """Persist drag-and-drop card ordering without bumping card content versions."""
    await _load_domain_with_access(session, domain_id, user, required="edit")
    stmt = (
        select(DomainCard)
        .where(DomainCard.domain_id == domain_id)
        .order_by(DomainCard.sort_order.asc(), DomainCard.created_at.asc())
    )
    existing = list((await session.execute(stmt)).scalars().all())
    by_id = {c.id: c for c in existing}

    ordered_ids: list[str] = []
    seen: set[str] = set()
    for cid in card_ids:
        if cid in by_id and cid not in seen:
            ordered_ids.append(cid)
            seen.add(cid)
    for c in existing:
        if c.id not in seen:
            ordered_ids.append(c.id)

    for idx, cid in enumerate(ordered_ids):
        if by_id[cid].sort_order != idx:
            by_id[cid].sort_order = idx

    await session.commit()
    ordered = [by_id[cid] for cid in ordered_ids]
    umap = await _username_map(session, [c.updated_by_id for c in ordered])
    return [_serialize_card(c, umap) for c in ordered]


async def move_domain_card(
    session: AsyncSession,
    domain_id: str,
    card_id: str,
    target_group_id: str | None,
    target_card_ids: list[str],
    user: UserContext,
) -> list[DomainCardOut]:
    """Move a card into `target_group_id` (or None) and persist target group sort_order.

    Does not bump card content `version`, so dragging cards between groups never
    triggers text-edit conflicts for another collaborator.
    """
    await _load_domain_with_access(session, domain_id, user, required="edit")
    valid_gid = await _validate_group_id(session, domain_id, target_group_id)

    card = await session.get(DomainCard, card_id)
    if card is None or card.domain_id != domain_id:
        raise DomainServiceError("Card not found.", status_code=404)
    card.group_id = valid_gid

    # Load all cards currently in the target group (plus the moved card).
    if valid_gid is None:
        grp_stmt = (
            select(DomainCard)
            .where(DomainCard.domain_id == domain_id, DomainCard.group_id.is_(None))
            .order_by(DomainCard.sort_order.asc(), DomainCard.created_at.asc())
        )
    else:
        grp_stmt = (
            select(DomainCard)
            .where(DomainCard.domain_id == domain_id, DomainCard.group_id == valid_gid)
            .order_by(DomainCard.sort_order.asc(), DomainCard.created_at.asc())
        )
    members = list((await session.execute(grp_stmt)).scalars().all())
    by_id = {c.id: c for c in members}
    by_id[card.id] = card

    ordered_ids: list[str] = []
    seen: set[str] = set()
    for cid in target_card_ids:
        if cid in by_id and cid not in seen:
            ordered_ids.append(cid)
            seen.add(cid)
    for c in members:
        if c.id not in seen:
            ordered_ids.append(c.id)
            seen.add(c.id)
    if card.id not in seen:
        ordered_ids.append(card.id)

    for idx, cid in enumerate(ordered_ids):
        by_id[cid].sort_order = idx

    await session.commit()
    ordered = [by_id[cid] for cid in ordered_ids]
    umap = await _username_map(session, [c.updated_by_id for c in ordered])
    return [_serialize_card(c, umap) for c in ordered]


# ---------------------------------------------------------------------------
# Sharing & Visibility (owner/admin only)
# ---------------------------------------------------------------------------

async def set_domain_visibility(
    session: AsyncSession,
    domain_id: str,
    visibility: DomainVisibility,
    user: UserContext,
) -> DomainDetailOut:
    """Toggle `private` vs `public_view` (owner/admin only)."""
    domain, access = await _load_domain_with_access(session, domain_id, user, required="owner")
    domain.visibility = visibility
    await session.commit()
    await session.refresh(domain)
    return await _build_detail(session, domain, access)


async def list_domain_shares(
    session: AsyncSession, domain_id: str, user: UserContext
) -> list[DomainShareOut]:
    """List invited collaborators for a Domain (owner/admin only)."""
    await _load_domain_with_access(session, domain_id, user, required="owner")
    stmt = (
        select(DomainShare)
        .where(DomainShare.domain_id == domain_id)
        .order_by(DomainShare.created_at.asc())
    )
    rows = list((await session.execute(stmt)).scalars().all())
    umap = await _username_map(session, [r.user_id for r in rows])
    return [
        DomainShareOut(
            id=r.id,
            domain_id=r.domain_id,
            user_id=r.user_id,
            username=umap.get(r.user_id, ""),
            permission=r.permission,  # type: ignore[arg-type]
        )
        for r in rows
    ]


async def upsert_domain_share(
    session: AsyncSession,
    domain_id: str,
    payload: DomainShareUpsert,
    user: UserContext,
) -> DomainShareOut:
    """Invite a user by exact username (case-insensitive) or update their role."""
    domain, _ = await _load_domain_with_access(session, domain_id, user, required="owner")

    target_stmt = select(User).where(func.lower(User.username) == payload.username.lower())
    target = (await session.execute(target_stmt)).scalar_one_or_none()
    if target is None:
        raise DomainServiceError(
            f"No user found with username '{payload.username}'.", status_code=404
        )
    if not target.is_active:
        raise DomainServiceError("That user account is inactive.", status_code=400)
    if target.id == domain.owner_id:
        raise DomainServiceError("The domain owner already has full access.", status_code=400)

    existing_stmt = select(DomainShare).where(
        DomainShare.domain_id == domain_id,
        DomainShare.user_id == target.id,
    )
    share = (await session.execute(existing_stmt)).scalar_one_or_none()
    if share is None:
        share = DomainShare(
            domain_id=domain_id,
            user_id=target.id,
            permission=payload.permission,
        )
        session.add(share)
    else:
        share.permission = payload.permission

    await session.commit()
    await session.refresh(share)
    return DomainShareOut(
        id=share.id,
        domain_id=share.domain_id,
        user_id=share.user_id,
        username=target.username,
        permission=share.permission,  # type: ignore[arg-type]
    )


async def remove_domain_share(
    session: AsyncSession,
    domain_id: str,
    target_user_id: str,
    user: UserContext,
) -> None:
    """Revoke a collaborator's invite (owner/admin only)."""
    await _load_domain_with_access(session, domain_id, user, required="owner")
    stmt = delete(DomainShare).where(
        DomainShare.domain_id == domain_id,
        DomainShare.user_id == target_user_id,
    )
    res = await session.execute(stmt)
    if res.rowcount == 0:
        raise DomainServiceError("Collaborator invite not found.", status_code=404)
    await session.commit()


# ---------------------------------------------------------------------------
# Export / Import
# ---------------------------------------------------------------------------

async def export_domain(
    session: AsyncSession, domain_id: str, user: UserContext
) -> dict:
    """Build a portable v2 JSON export envelope (including card groups) for any visible Domain."""
    domain, _ = await _load_domain_with_access(session, domain_id, user, required="view")
    groups_stmt = (
        select(DomainCardGroup)
        .where(DomainCardGroup.domain_id == domain.id)
        .order_by(DomainCardGroup.sort_order.asc(), DomainCardGroup.created_at.asc())
    )
    groups = list((await session.execute(groups_stmt)).scalars().all())

    cards_stmt = (
        select(DomainCard)
        .where(DomainCard.domain_id == domain.id)
        .order_by(DomainCard.sort_order.asc(), DomainCard.created_at.asc())
    )
    cards = list((await session.execute(cards_stmt)).scalars().all())
    return build_domain_export(domain, cards, groups)


async def import_domain(
    session: AsyncSession, raw_envelope: dict, user: UserContext
) -> DomainDetailOut:
    """Validate and import a v1 or v2 Domain JSON envelope as a new private Domain owned by `user`."""
    domain_create, groups, cards = parse_domain_import(raw_envelope)
    return await create_domain(
        session, user, domain_create, initial_groups=groups, initial_cards=cards
    )
