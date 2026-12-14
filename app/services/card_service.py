"""
AI Helper Docstring
Purpose: Service layer owning all DB reads/writes and RBAC for the modular Card System (`GlobalCard` official + user/DM shared library, and `CharacterCard` per-character decks). Enforces ownership/public-visibility rules, optional per-zone card caps (for future Daggerheart Loadout), catalog copy-on-add, drag-and-drop reorder, uses tracking, and JSON card-pack export/import.
Interactions:
- `app.models.cards.{GlobalCard, CharacterCard}`: target ORM models.
- `app.schemas.cards`: validation & response shapes.
- `app.schemas.card_systems`: declarative per-system zone caps & default zones.
- `app.services.character_service.get_character`: enforces parent character ownership/admin RBAC.
- `app.api.card_routes`, `app.api.character_routes`, `app.ui.components.cards.*`, `app.ui.pages.cards_library`: callers.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cards import CharacterCard, GlobalCard
from app.models.user import User
from app.schemas.card_systems import card_system_for
from app.schemas.cards import (
    CardPackEnvelope,
    CharacterCardCreate,
    CharacterCardUpdate,
    GlobalCardCreate,
    GlobalCardUpdate,
)
from app.services._errors import CardServiceError
from app.services.character_service import get_character
from app.user_context import UserContext
from app.user_roles import UserRole


MAX_IMPORT_PACK_CARDS = 500


# ---------------------------------------------------------------------------
# Global Card Library (`global_cards`)
# ---------------------------------------------------------------------------


async def list_global_cards(
    session: AsyncSession,
    current_user: UserContext,
    *,
    source: str | None = None,
    card_type: str | None = None,
    category: str | None = None,
    subtype: str | None = None,
    search: str | None = None,
    scope: str = "all",
    limit: int = 500,
) -> Sequence[GlobalCard]:
    """List visible catalog cards (`official` + `mine` + `public` DM/3rd-party cards)."""
    stmt = select(GlobalCard)

    if source:
        stmt = stmt.where(GlobalCard.source == source)
    if card_type:
        stmt = stmt.where(GlobalCard.card_type == card_type)
    if category:
        stmt = stmt.where(GlobalCard.category == category)
    if subtype:
        stmt = stmt.where(GlobalCard.subtype == subtype)

    if scope == "official":
        stmt = stmt.where(GlobalCard.owner_id.is_(None))
    elif scope == "mine":
        stmt = stmt.where(GlobalCard.owner_id == current_user.id)
    elif scope == "community":
        stmt = stmt.where(
            GlobalCard.owner_id.is_not(None),
            GlobalCard.is_public.is_(True),
        )
    else:
        # "all": official seeded + caller's own + other users' public DM/3rd-party cards
        stmt = stmt.where(
            or_(
                GlobalCard.owner_id.is_(None),
                GlobalCard.owner_id == current_user.id,
                GlobalCard.is_public.is_(True),
            )
        )

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                GlobalCard.title.ilike(pattern),
                GlobalCard.category.ilike(pattern),
                GlobalCard.subtype.ilike(pattern),
                GlobalCard.cost.ilike(pattern),
                GlobalCard.body_md.ilike(pattern),
                GlobalCard.reference.ilike(pattern),
            )
        )

    stmt = stmt.order_by(
        GlobalCard.card_type.asc(),
        GlobalCard.category.asc(),
        GlobalCard.level.asc().nullsfirst(),
        GlobalCard.title.asc(),
    ).limit(max(1, min(limit, 2500)))

    return (await session.execute(stmt)).scalars().all()


async def list_global_card_categories(
    session: AsyncSession,
    current_user: UserContext,
    *,
    source: str | None = None,
    card_type: str | None = None,
) -> list[str]:
    """Return sorted distinct `category` labels visible to `current_user`."""
    stmt = (
        select(GlobalCard.category)
        .distinct()
        .where(
            or_(
                GlobalCard.owner_id.is_(None),
                GlobalCard.owner_id == current_user.id,
                GlobalCard.is_public.is_(True),
            )
        )
    )
    if source:
        stmt = stmt.where(GlobalCard.source == source)
    if card_type:
        stmt = stmt.where(GlobalCard.card_type == card_type)
    stmt = stmt.order_by(GlobalCard.category.asc())
    rows = (await session.execute(stmt)).scalars().all()
    return [r for r in rows if r]


async def get_global_card(
    session: AsyncSession,
    card_id: str,
    current_user: UserContext,
) -> GlobalCard:
    """Fetch one catalog card if visible to `current_user`."""
    card = await session.get(GlobalCard, card_id)
    if card is None:
        raise CardServiceError("Card not found.", status_code=404)
    if (
        card.owner_id is not None
        and card.owner_id != current_user.id
        and not card.is_public
        and current_user.role != UserRole.ADMIN
    ):
        raise CardServiceError("Access denied.", status_code=403)
    return card


def _assert_can_edit_global_card(card: GlobalCard, current_user: UserContext) -> None:
    """Official (`owner_id IS NULL`) cards are read-only; custom cards require owner or admin."""
    if card.owner_id is None:
        raise CardServiceError(
            "Official rulebook cards are read-only. Duplicate this card to create an editable custom copy.",
            status_code=403,
        )
    if card.owner_id != current_user.id and current_user.role != UserRole.ADMIN:
        raise CardServiceError("You do not have permission to edit this card.", status_code=403)


async def create_global_card(
    session: AsyncSession,
    current_user: UserContext,
    payload: GlobalCardCreate,
) -> GlobalCard:
    """Create a user/DM-owned custom or 3rd-party card in `global_cards`."""
    card = GlobalCard(
        id=str(uuid.uuid4()),
        source=payload.source,
        card_type=payload.card_type,
        subtype=payload.subtype,
        category=payload.category,
        title=payload.title,
        level=payload.level,
        cost=payload.cost,
        tags=list(payload.tags),
        meta=dict(payload.meta),
        body_md=payload.body_md,
        reference=payload.reference or "Homebrew",
        owner_id=current_user.id,
        is_public=payload.is_public,
    )
    session.add(card)
    await session.commit()
    await session.refresh(card)
    return card


async def update_global_card(
    session: AsyncSession,
    card_id: str,
    payload: GlobalCardUpdate,
    current_user: UserContext,
) -> GlobalCard:
    """Update a user/DM-owned card in `global_cards`."""
    card = await get_global_card(session, card_id, current_user)
    _assert_can_edit_global_card(card, current_user)

    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        if v is None and k not in {"level"}:
            continue
        setattr(card, k, v)
    await session.commit()
    await session.refresh(card)
    return card


async def delete_global_card(
    session: AsyncSession,
    card_id: str,
    current_user: UserContext,
) -> None:
    """Delete a user/DM-owned card from `global_cards` (character copies remain intact)."""
    card = await get_global_card(session, card_id, current_user)
    _assert_can_edit_global_card(card, current_user)
    await session.delete(card)
    await session.commit()


async def duplicate_global_card(
    session: AsyncSession,
    card_id: str,
    current_user: UserContext,
    *,
    is_public: bool = False,
) -> GlobalCard:
    """Clone any visible card (official or public) into a private editable copy owned by caller."""
    src = await get_global_card(session, card_id, current_user)
    copy_title = f"{src.title} (Custom)"
    if len(copy_title) > 140:
        copy_title = copy_title[:140]
    clone = GlobalCard(
        id=str(uuid.uuid4()),
        source=src.source,
        card_type=src.card_type,
        subtype=src.subtype,
        category=src.category,
        title=copy_title,
        level=src.level,
        cost=src.cost,
        tags=list(src.tags or []),
        meta=dict(src.meta or {}),
        body_md=src.body_md,
        reference=src.reference or "Homebrew",
        owner_id=current_user.id,
        is_public=is_public,
    )
    session.add(clone)
    await session.commit()
    await session.refresh(clone)
    return clone


async def get_card_owner_username_map(
    session: AsyncSession,
    cards: Sequence[GlobalCard],
) -> dict[str, str]:
    """Batch-resolve `owner_id -> username` for display on shared DM/3rd-party cards."""
    owner_ids = {c.owner_id for c in cards if c.owner_id}
    if not owner_ids:
        return {}
    rows = (
        await session.execute(select(User.id, User.username).where(User.id.in_(owner_ids)))
    ).all()
    return {uid: uname for uid, uname in rows}


async def export_custom_card_pack(
    session: AsyncSession,
    current_user: UserContext,
    *,
    source: str | None = None,
) -> dict:
    """Export the caller's custom `global_cards` as a shareable JSON pack."""
    rows = await list_global_cards(
        session,
        current_user,
        source=source,
        scope="mine",
        limit=MAX_IMPORT_PACK_CARDS,
    )
    return {
        "version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "source": source or "",
        "cards": [
            {
                "source": c.source,
                "card_type": c.card_type,
                "subtype": c.subtype,
                "category": c.category,
                "title": c.title,
                "level": c.level,
                "cost": c.cost,
                "tags": list(c.tags or []),
                "meta": dict(c.meta or {}),
                "body_md": c.body_md,
                "reference": c.reference,
                "is_public": bool(c.is_public),
            }
            for c in rows
        ],
    }


async def import_custom_card_pack(
    session: AsyncSession,
    raw_envelope: dict,
    current_user: UserContext,
    *,
    default_public: bool | None = None,
) -> list[GlobalCard]:
    """Import a JSON `CardPackEnvelope` into the caller's `global_cards` library."""
    try:
        pack = CardPackEnvelope.model_validate(raw_envelope)
    except Exception as exc:
        raise CardServiceError(f"Invalid card pack format: {exc}", status_code=400)

    if len(pack.cards) > MAX_IMPORT_PACK_CARDS:
        raise CardServiceError(
            f"Card pack exceeds maximum of {MAX_IMPORT_PACK_CARDS} cards.",
            status_code=400,
        )

    created: list[GlobalCard] = []
    for item in pack.cards:
        card = GlobalCard(
            id=str(uuid.uuid4()),
            source=item.source,
            card_type=item.card_type,
            subtype=item.subtype,
            category=item.category,
            title=item.title,
            level=item.level,
            cost=item.cost,
            tags=list(item.tags),
            meta=dict(item.meta),
            body_md=item.body_md,
            reference=item.reference or "Imported",
            owner_id=current_user.id,
            is_public=item.is_public if default_public is None else default_public,
        )
        session.add(card)
        created.append(card)
    await session.commit()
    for c in created:
        await session.refresh(c)
    return created


# ---------------------------------------------------------------------------
# Per-Character Card Deck (`character_cards`)
# ---------------------------------------------------------------------------


async def _enforce_zone_cap(
    session: AsyncSession,
    character_id: str,
    style,
    target_zone: str,
    *,
    exclude_card_id: str | None = None,
) -> None:
    """Enforce `CardZoneSpec.max_cards` when a system caps a zone (e.g. Daggerheart Loadout=5)."""
    cfg = card_system_for(style)
    if cfg is None:
        return
    zspec = cfg.zone_spec(target_zone)
    if zspec is None or zspec.max_cards is None:
        return
    stmt = (
        select(func.count())
        .select_from(CharacterCard)
        .where(
            CharacterCard.character_id == character_id,
            CharacterCard.zone == target_zone,
        )
    )
    if exclude_card_id is not None:
        stmt = stmt.where(CharacterCard.id != exclude_card_id)
    count = (await session.execute(stmt)).scalar_one()
    if count >= zspec.max_cards:
        raise CardServiceError(
            f"{zspec.label} is full (maximum {zspec.max_cards} cards). Move a card out first.",
            status_code=400,
        )


async def _next_sort_order(session: AsyncSession, character_id: str) -> int:
    max_order = (
        await session.execute(
            select(func.coalesce(func.max(CharacterCard.sort_order), -1)).where(
                CharacterCard.character_id == character_id
            )
        )
    ).scalar_one()
    return int(max_order) + 1


async def list_character_cards(
    session: AsyncSession,
    character_id: str,
    current_user: UserContext,
    *,
    zone: str | None = None,
) -> Sequence[CharacterCard]:
    """List cards belonging to `character_id` (enforcing character ownership/admin)."""
    await get_character(session, character_id, current_user)
    stmt = select(CharacterCard).where(CharacterCard.character_id == character_id)
    if zone:
        stmt = stmt.where(CharacterCard.zone == zone)
    stmt = stmt.order_by(CharacterCard.sort_order.asc(), CharacterCard.created_at.asc())
    return (await session.execute(stmt)).scalars().all()


async def add_card_from_catalog(
    session: AsyncSession,
    character_id: str,
    global_card_id: str,
    current_user: UserContext,
    *,
    zone: str | None = None,
) -> CharacterCard:
    """Copy a visible `GlobalCard` into a character's deck."""
    char = await get_character(session, character_id, current_user)
    gcard = await get_global_card(session, global_card_id, current_user)

    cfg = card_system_for(char.style)
    tspec = cfg.type_spec(gcard.card_type) if cfg else None
    resolved_zone = zone or (tspec.default_zone if tspec else "deck")
    try:
        await _enforce_zone_cap(session, character_id, char.style, resolved_zone)
    except CardServiceError:
        # When caller didn't explicitly force a capped zone (e.g. Daggerheart Loadout=5),
        # automatically overflow new Domain Cards into the Vault rather than failing.
        if zone is None and cfg and cfg.zone_spec("vault") is not None:
            resolved_zone = "vault"
        else:
            raise

    uses_max = 1 if (gcard.card_type == "treasure" and gcard.subtype.lower() == "consumable") else None
    row = CharacterCard(
        id=str(uuid.uuid4()),
        character_id=character_id,
        source_card_id=gcard.id,
        card_type=gcard.card_type,
        subtype=gcard.subtype,
        category=gcard.category,
        title=gcard.title,
        level=gcard.level,
        cost=gcard.cost,
        tags=list(gcard.tags or []),
        meta=dict(gcard.meta or {}),
        body_md=gcard.body_md,
        zone=resolved_zone,
        uses_current=uses_max,
        uses_max=uses_max,
        is_custom=False,
        sort_order=await _next_sort_order(session, character_id),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def create_character_card(
    session: AsyncSession,
    character_id: str,
    payload: CharacterCardCreate,
    current_user: UserContext,
    *,
    save_to_library: bool = False,
    library_is_public: bool = False,
    library_reference: str = "Homebrew",
) -> CharacterCard:
    """Create a custom card on a character, optionally saving a copy to `global_cards`."""
    char = await get_character(session, character_id, current_user)
    await _enforce_zone_cap(session, character_id, char.style, payload.zone)

    source_card_id = payload.source_card_id
    if save_to_library:
        gcard = GlobalCard(
            id=str(uuid.uuid4()),
            source=char.style.value,
            card_type=payload.card_type,
            subtype=payload.subtype,
            category=payload.category,
            title=payload.title,
            level=payload.level,
            cost=payload.cost,
            tags=list(payload.tags),
            meta=dict(payload.meta),
            body_md=payload.body_md,
            reference=library_reference or "Homebrew",
            owner_id=current_user.id,
            is_public=library_is_public,
        )
        session.add(gcard)
        await session.flush()
        source_card_id = gcard.id

    row = CharacterCard(
        id=str(uuid.uuid4()),
        character_id=character_id,
        source_card_id=source_card_id,
        card_type=payload.card_type,
        subtype=payload.subtype,
        category=payload.category,
        title=payload.title,
        level=payload.level,
        cost=payload.cost,
        tags=list(payload.tags),
        meta=dict(payload.meta),
        body_md=payload.body_md,
        zone=payload.zone,
        uses_current=payload.uses_current,
        uses_max=payload.uses_max,
        is_custom=payload.is_custom,
        sort_order=await _next_sort_order(session, character_id),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def _get_owned_character_card(
    session: AsyncSession,
    card_id: str,
    current_user: UserContext,
) -> tuple[CharacterCard, object]:
    card = await session.get(CharacterCard, card_id)
    if card is None:
        raise CardServiceError("Character card not found.", status_code=404)
    char = await get_character(session, card.character_id, current_user)
    return card, char


async def update_character_card(
    session: AsyncSession,
    card_id: str,
    payload: CharacterCardUpdate,
    current_user: UserContext,
) -> CharacterCard:
    """Update fields (including zone, uses, or text) on one `CharacterCard`."""
    card, char = await _get_owned_character_card(session, card_id, current_user)
    updates = payload.model_dump(exclude_unset=True)

    new_zone = updates.get("zone")
    if new_zone and new_zone != card.zone:
        await _enforce_zone_cap(
            session,
            card.character_id,
            char.style,
            new_zone,
            exclude_card_id=card.id,
        )

    for k, v in updates.items():
        if v is None and k not in {"level", "uses_current", "uses_max"}:
            continue
        setattr(card, k, v)
    await session.commit()
    await session.refresh(card)
    return card


async def swap_character_card_zones(
    session: AsyncSession,
    card_a_id: str,
    card_b_id: str,
    current_user: UserContext,
) -> tuple[CharacterCard, CharacterCard]:
    """Atomically swap the `zone` of two cards on the same character (e.g. Daggerheart Vault <-> Loadout)."""
    card_a, _char_a = await _get_owned_character_card(session, card_a_id, current_user)
    card_b, _char_b = await _get_owned_character_card(session, card_b_id, current_user)
    if card_a.character_id != card_b.character_id:
        raise CardServiceError("Cannot swap cards from different characters.", status_code=400)
    card_a.zone, card_b.zone = card_b.zone, card_a.zone
    await session.commit()
    await session.refresh(card_a)
    await session.refresh(card_b)
    return card_a, card_b


async def delete_character_card(
    session: AsyncSession,
    card_id: str,
    current_user: UserContext,
) -> None:
    """Remove a card from a character's deck."""
    card, _char = await _get_owned_character_card(session, card_id, current_user)
    await session.delete(card)
    await session.commit()


async def reorder_character_cards(
    session: AsyncSession,
    character_id: str,
    ordered_ids: list[str],
    current_user: UserContext,
) -> list[CharacterCard]:
    """Update `sort_order` for a character's cards following `ordered_ids`."""
    await get_character(session, character_id, current_user)
    rows = list(
        (
            await session.execute(
                select(CharacterCard)
                .where(CharacterCard.character_id == character_id)
                .order_by(CharacterCard.sort_order.asc())
            )
        )
        .scalars()
        .all()
    )
    by_id = {r.id: r for r in rows}
    seen: set[str] = set()
    ordered_rows: list[CharacterCard] = []
    for cid in ordered_ids:
        if cid in by_id and cid not in seen:
            ordered_rows.append(by_id[cid])
            seen.add(cid)
    for r in rows:
        if r.id not in seen:
            ordered_rows.append(r)
    for idx, r in enumerate(ordered_rows):
        r.sort_order = idx
    await session.commit()
    return ordered_rows


async def reset_respite_card_uses(
    session: AsyncSession,
    character_id: str,
    current_user: UserContext,
) -> int:
    """Restore `uses_current = uses_max` on non-consumable cards with tracked uses on Respite."""
    await get_character(session, character_id, current_user)
    rows = (
        await session.execute(
            select(CharacterCard).where(
                CharacterCard.character_id == character_id,
                CharacterCard.uses_max.is_not(None),
            )
        )
    ).scalars().all()
    refilled = 0
    for row in rows:
        # Consumables do not auto-refill on respite; per-respite abilities/features/trinkets do.
        if row.card_type == "treasure" and row.subtype.lower() == "consumable":
            continue
        if row.uses_current != row.uses_max:
            row.uses_current = row.uses_max
            refilled += 1
    if refilled:
        await session.commit()
    return refilled
