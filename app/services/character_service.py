"""
AI Helper Docstring
Purpose: All write/read operations on `CharacterRecord` with owner-based RBAC. Owns character creation (with seeding), updates to the JSON `character_data` blob, listing, deletion, the rest mechanics entry point, and the export/import dispatch (including the per-character ally and note addons).
Interactions:
- `app.models.character.CharacterRecord`: target ORM row (1:1 per character).
- `app.models.character_addons.{CharacterAlly, CharacterNote}`: addon rows packed into the export envelope and recreated on import.
- `app.services.character_seeding`: initial `character_data` for a fresh character.
- `app.services.character_mechanics.apply_rest`: pure helper used by `rest_character`.
- `app.services.character_io`: `EXPORT_VERSION`, `migrate_character_data`, filename helper.
- `app.api.character_routes` and `app.ui.pages.character_sheet`: only callers; ServiceErrors are raised here and translated by routes/pages.
- Enforces `STANDARD_CHARACTER_LIMIT` for non-premium/admin users via row-locked count.
"""

"""Character service logic with RBAC constraints."""

from datetime import datetime, timezone
from typing import Any, Sequence
import uuid

from sqlalchemy import select, func, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cards import CharacterCard
from app.models.character import CharacterRecord
from app.models.character_addons import CharacterAlly, CharacterNote
from app.models.user import User
from app.rule_systems import SystemFamily, system_family_for
from app.schemas.ally import AllyCreate
from app.schemas.cards import CharacterCardCreate
from app.schemas.char_sheet_global import SheetStyle
from app.schemas.char_sheet_specific import Character, CharacterClassEntry
from app.schemas.note import NoteCreate
from app.schemas.registry import parse_character
from app.services._errors import CharacterServiceError
from app.services.character_io import (
    EXPORT_VERSION,
    export_filename_for,
    migrate_character_data,
)
from app.services.character_mechanics import apply_rest
from app.services.character_seeding import (
    build_blank_anarchy_character_data,
    build_blank_character_data,
    build_blank_daggerheart_character_data,
    build_blank_draw_steel_character_data,
    classes_require_vigor,
    normalize_attr_alias,
    prof_bonus_for,
    seed_classes_from_db,
    seed_profs_from_primary,
    seed_saves_from_primary,
)
from app.user_context import UserContext
from app.user_roles import UserRole


STANDARD_CHARACTER_LIMIT = 25


async def _assert_within_character_limit(
    session: AsyncSession, owner: UserContext
) -> None:
    """Enforce the Standard-tier character limit without a TOCTOU race.

    Locks the owner's user row (`SELECT ... FOR UPDATE`) before counting so
    concurrent create/import requests from the same owner serialize on that
    row, even under Postgres. SQLite's file-level write lock makes the lock
    a no-op there, but also makes the race impossible in practice.
    """
    if owner.role != UserRole.STANDARD:
        return
    await session.execute(
        select(User.id).where(User.id == owner.id).with_for_update()
    )
    count = (
        await session.execute(
            select(func.count())
            .select_from(CharacterRecord)
            .where(CharacterRecord.owner_id == owner.id)
        )
    ).scalar_one()
    if count >= STANDARD_CHARACTER_LIMIT:
        raise CharacterServiceError(
            f"Standard users are limited to {STANDARD_CHARACTER_LIMIT} "
            "characters. Please upgrade to Premium.",
            status_code=403,
        )


async def list_user_characters(session: AsyncSession, user_id: str) -> Sequence[CharacterRecord]:
    """Return all characters owned by a specific user."""
    stmt = (
        select(CharacterRecord)
        .where(CharacterRecord.owner_id == user_id)
        .order_by(CharacterRecord.updated_at.desc())
    )
    result = await session.execute(stmt)
    return result.scalars().all()


async def get_character(session: AsyncSession, character_id: str, current_user: UserContext) -> CharacterRecord:
    """Get a single character by ID, ensuring ownership or admin access."""
    stmt = select(CharacterRecord).where(CharacterRecord.id == character_id)
    result = await session.execute(stmt)
    char = result.scalars().first()

    if not char:
        raise CharacterServiceError("Character not found.", status_code=404)

    if char.owner_id != current_user.id and current_user.role != UserRole.ADMIN:
        raise CharacterServiceError("Access denied.", status_code=403)

    return char


async def create_character(
    session: AsyncSession,
    name: str,
    style: SheetStyle,
    current_user: UserContext,
    classes: list[CharacterClassEntry] | None = None,
    ancestry: str = "Human",
    culture: str | None = None,
    background: str = "Peasant",
    vigor_enabled: bool = False,
    weapon_mastery_enabled: bool = False,
    *,
    metatype: str = "Human",
    keywords: list[str] | None = None,
    hero_class: str = "Censor",
    subclass: str = "",
    career: str = "",
    level: int = 1,
    kit_name: str | None = None,
    second_kit_name: str | None = None,
    community: str = "Wanderborne",
    transformation: str = "",
    pronouns: str = "",
    mixed_ancestry: str = "",
) -> CharacterRecord:
    """Create a new character for a user, enforcing limits.

    Dispatches by `SystemFamily`:
    - 5e family: requires at least one `CharacterClassEntry`, seeds hit dice,
      saves, and weapon/armor proficiencies from `GlobalClass`.
    - Shadowrun: Anarchy 2.0: seeds attributes, metatype starting Edge, the 14
      Anarchy skills, and an Unarmed attack entry (no classes required).
    - Draw Steel: seeds class Stamina/Recoveries/Heroic Resource, ancestry
      Size/Speed, optional Kit modifier, and pinned starter Ability cards.
    """
    family = system_family_for(style)
    starter_cards: list[dict] = []
    if family == SystemFamily.DND5E:
        if not classes:
            raise CharacterServiceError("At least one class is required.")
        await _assert_within_character_limit(session, current_user)
        seeded_classes = await seed_classes_from_db(session, style, current_user.id, classes)
        blank_data = await build_blank_character_data(
            session, name, style, current_user, seeded_classes,
            ancestry, culture, background,
            vigor_enabled=vigor_enabled,
            weapon_mastery_enabled=weapon_mastery_enabled,
        )
    elif family == SystemFamily.DRAW_STEEL:
        await _assert_within_character_limit(session, current_user)
        blank_data, starter_cards = await build_blank_draw_steel_character_data(
            session,
            name,
            current_user,
            hero_class=hero_class,
            subclass=subclass,
            ancestry=ancestry,
            career=career,
            level=level,
            kit_name=kit_name,
            second_kit_name=second_kit_name,
        )
    elif family == SystemFamily.DAGGERHEART:
        await _assert_within_character_limit(session, current_user)
        dh_class = hero_class if hero_class and hero_class != "Censor" else "Bard"
        blank_data, starter_cards = await build_blank_daggerheart_character_data(
            session,
            name,
            current_user,
            hero_class=dh_class,
            subclass=subclass,
            ancestry=ancestry,
            mixed_ancestry=mixed_ancestry,
            community=community,
            transformation=transformation,
            pronouns=pronouns,
            level=level,
        )
    else:
        await _assert_within_character_limit(session, current_user)
        blank_data = await build_blank_anarchy_character_data(
            session, name, current_user, metatype=metatype, keywords=keywords,
        )

    new_char = CharacterRecord(
        id=str(uuid.uuid4()),
        name=name,
        style=style,
        owner_id=current_user.id,
        character_data=blank_data,
    )

    session.add(new_char)
    if starter_cards:
        await session.flush()
        for card_dict in starter_cards:
            session.add(CharacterCard(character_id=new_char.id, **card_dict))
    await session.commit()
    await session.refresh(new_char)

    return new_char


async def delete_character(session: AsyncSession, character_id: str, current_user: UserContext) -> None:
    """Delete a character, ensuring ownership or admin access."""
    char = await get_character(session, character_id, current_user)
    await session.delete(char)
    await session.commit()


async def rest_character(
    session: AsyncSession,
    character_id: str,
    kind: str,
    options: dict | None,
    current_user: UserContext,
) -> CharacterRecord:
    """Authorize and apply a rest/reset. Persists the updated character_data blob."""
    char = await get_character(session, character_id, current_user)
    new_data = apply_rest(char.character_data, kind, options, style=char.style)
    char.character_data = new_data
    if kind == "respite" and system_family_for(char.style) == SystemFamily.DRAW_STEEL:
        # Refill non-consumable card uses tracked on the hero's deck.
        card_rows = (
            await session.execute(
                select(CharacterCard).where(
                    CharacterCard.character_id == character_id,
                    CharacterCard.uses_max.is_not(None),
                )
            )
        ).scalars().all()
        for crow in card_rows:
            if crow.card_type == "treasure" and crow.subtype.lower() == "consumable":
                continue
            crow.uses_current = crow.uses_max
    await session.commit()
    await session.refresh(char)
    return char


_IMMUTABLE_UPDATE_KEYS: frozenset[str] = frozenset({"owner_id", "style", "prof_bonus"})
MAX_IMPORT_ALLIES = 500
MAX_IMPORT_NOTES = 500
MAX_IMPORT_CARDS = 500


async def update_character(session: AsyncSession, character_id: str, update_data: dict, current_user: UserContext) -> CharacterRecord:
    """Update a character's internal data representation.

    For 5e-family sheets, when `classes` is part of the update:
      - prof_bonus, level, and character_class are re-derived from the classes list
      - saves and weapon/armor proficiencies are re-seeded ONLY when the primary
        class name (`classes[0].name`) actually changes — ticking Hit Dice +/-,
        leveling up, or adding a secondary multiclass preserves custom saving-throw
        bonuses/proficiencies and extra weapon/armor proficiencies.
    Immutable keys (`owner_id`, `style`, `prof_bonus`) are ignored, and the merged
    payload is validated via `parse_character` before committing.
    """
    char = await get_character(session, character_id, current_user)

    old_data = dict(char.character_data)
    old_classes = old_data.get("classes") or []
    old_primary = (
        str(old_classes[0].get("name", "")).strip().lower()
        if old_classes and isinstance(old_classes[0], dict)
        else ""
    )

    safe_updates = {k: v for k, v in update_data.items() if k not in _IMMUTABLE_UPDATE_KEYS}
    if "name" in safe_updates:
        raw_name = safe_updates["name"]
        if not isinstance(raw_name, str) or not (1 <= len(raw_name.strip()) <= 100):
            raise CharacterServiceError("Character name must be between 1 and 100 characters.", status_code=400)
        safe_updates["name"] = raw_name.strip()

    # Merge existing data with validated updates
    current_data = dict(old_data)
    current_data.update(safe_updates)

    if "classes" in safe_updates and system_family_for(char.style) == SystemFamily.DND5E:
        style = SheetStyle(char.style)
        raw_entries = [CharacterClassEntry(**c) for c in current_data.get("classes", [])]
        # Always re-seed from GlobalClass so hit_dice / save / prof grants stay
        # populated even when the caller passed bare name+level dicts from a form.
        class_entries = await seed_classes_from_db(session, style, char.owner_id, raw_entries)
        total_level = sum(c.level for c in class_entries)

        current_data["classes"] = [c.model_dump() for c in class_entries]
        current_data["level"] = total_level
        current_data["prof_bonus"] = prof_bonus_for(total_level, style)
        current_data["character_class"] = (
            class_entries[0].name if len(class_entries) == 1
            else " / ".join(f"{c.name} {c.level}" for c in class_entries)
        ) if class_entries else ""

        new_primary = class_entries[0].name.strip().lower() if class_entries else ""
        if new_primary != old_primary:
            # Primary class actually changed -> re-seed saves + weapon/armor profs,
            # while preserving existing per-save misc bonuses and non-class profs.
            existing_misc = {
                s.get("attribute"): int(s.get("misc") or 0)
                for s in (old_data.get("saving_throws") or [])
                if isinstance(s, dict) and s.get("attribute")
            }
            reseeded_saves = seed_saves_from_primary(
                class_entries,
                include_vigor=bool(current_data.get("vigor_enabled", False)),
                style=style,
            )
            for sv in reseeded_saves:
                sv["misc"] = existing_misc.get(sv.get("attribute"), 0)
            current_data["saving_throws"] = reseeded_saves

            new_profs = seed_profs_from_primary(class_entries)
            existing_profs = dict(current_data.get("proficiency", {}))
            existing_profs["weapon"] = new_profs["weapon"]
            existing_profs["armor"] = new_profs["armor"]
            for key in ("language", "instrument", "tool", "game"):
                existing_profs.setdefault(key, [])
            current_data["proficiency"] = existing_profs

    # Ensure identity fields match the authoritative DB columns, then validate
    # the full character schema before persisting so bad payloads never corrupt DB rows.
    current_data["owner_id"] = str(char.owner_id)
    current_data["style"] = char.style.value
    try:
        parsed = parse_character(char.style, current_data)
    except Exception as exc:
        raise CharacterServiceError(f"Invalid character update: {exc}", status_code=400) from exc

    char.character_data = parsed.model_dump(mode="json")
    if "name" in safe_updates:
        char.name = safe_updates["name"]

    await session.commit()
    await session.refresh(char)
    return char


def merge_character_updates_local(
    current_data: dict[str, Any],
    style: SheetStyle,
    owner_id: str,
    update_data: dict[str, Any],
) -> tuple[Any, str | None]:
    """Pure in-memory merge + Pydantic validation for optimistic UI updates (non-class edits).

    Returns `(parsed_character_schema, validated_name_or_none)`.
    """
    safe_updates = {k: v for k, v in update_data.items() if k not in _IMMUTABLE_UPDATE_KEYS}
    new_name: str | None = None
    if "name" in safe_updates:
        raw_name = safe_updates["name"]
        if not isinstance(raw_name, str) or not (1 <= len(raw_name.strip()) <= 100):
            raise CharacterServiceError("Character name must be between 1 and 100 characters.", status_code=400)
        new_name = raw_name.strip()
        safe_updates["name"] = new_name

    merged = dict(current_data)
    merged.update(safe_updates)
    merged["owner_id"] = str(owner_id)
    merged["style"] = style.value
    try:
        parsed = parse_character(style, merged)
    except Exception as exc:
        raise CharacterServiceError(f"Invalid character update: {exc}", status_code=400) from exc
    return parsed, new_name


async def save_character_data_fast(
    session: AsyncSession,
    character_id: str,
    current_user: UserContext,
    *,
    style: SheetStyle,
    character_data: dict[str, Any],
    name: str | None = None,
) -> None:
    """Single-query fast-path `UPDATE` for `character_data` (avoids SELECT + refresh round-trips)."""
    try:
        parsed = parse_character(style, character_data)
    except Exception as exc:
        raise CharacterServiceError(f"Invalid character update: {exc}", status_code=400) from exc

    values: dict[str, Any] = {
        "character_data": parsed.model_dump(mode="json"),
        "updated_at": datetime.now(timezone.utc),
    }
    if name is not None:
        clean_name = name.strip()
        if not (1 <= len(clean_name) <= 100):
            raise CharacterServiceError("Character name must be between 1 and 100 characters.", status_code=400)
        values["name"] = clean_name

    stmt = update(CharacterRecord).where(CharacterRecord.id == character_id)
    if current_user.role != UserRole.ADMIN:
        stmt = stmt.where(CharacterRecord.owner_id == current_user.id)
    stmt = stmt.values(**values)

    res = await session.execute(stmt)
    if (res.rowcount or 0) == 0:
        existing = await session.get(CharacterRecord, character_id)
        if existing is None:
            raise CharacterServiceError("Character not found.", status_code=404)
        raise CharacterServiceError("You do not have permission to edit this character.", status_code=403)
    await session.commit()


async def update_character_identity(
    session: AsyncSession,
    character_id: str,
    form: dict[str, Any],
    current_user: UserContext,
) -> CharacterRecord:
    """Apply a 5e-family Edit Character identity form in a single service call.

    Handles class seeding, forced Vigor on Vigor-caster classes, Vigor save/skill
    backfilling when Vigor toggles on/off, and delegates final validation/commit
    to ``update_character``.
    """
    from app.services.global_items_service import list_skills

    char = await get_character(session, character_id, current_user)
    style = SheetStyle(char.style)
    old_data = dict(char.character_data)

    entries = [CharacterClassEntry(**c) for c in (form.get("classes") or [])]
    if not entries:
        raise CharacterServiceError("At least one class is required.", status_code=400)

    seeded = await seed_classes_from_db(session, style, char.owner_id, entries)
    vigor_enabled = bool(form.get("vigor_enabled", False)) or classes_require_vigor(seeded)

    # Preserve existing saves unless primary class changed or Vigor toggled on/off.
    old_saves = [dict(s) for s in (old_data.get("saving_throws") or []) if isinstance(s, dict)]
    old_vigor = bool(old_data.get("vigor_enabled", False))
    saves_update: list[dict] | None = None
    if vigor_enabled != old_vigor:
        existing_by_attr = {s.get("attribute"): s for s in old_saves if s.get("attribute")}
        rebuilt = seed_saves_from_primary(seeded, include_vigor=vigor_enabled, style=style)
        for sv in rebuilt:
            prev = existing_by_attr.get(sv.get("attribute"))
            if prev is not None:
                sv["proficiency"] = prev.get("proficiency", sv["proficiency"])
                sv["misc"] = int(prev.get("misc") or 0)
        saves_update = rebuilt

    updates: dict[str, Any] = {
        "name": form["name"],
        "race": {
            "ancestry": form.get("ancestry", ""),
            "culture": form.get("culture"),
            "lineage": (old_data.get("race") or {}).get("lineage"),
        },
        "background": form.get("background", ""),
        "classes": [c.model_dump() for c in seeded],
        "vigor_enabled": vigor_enabled,
        "weapon_mastery_enabled": bool(form.get("weapon_mastery_enabled", False)),
    }
    if saves_update is not None:
        updates["saving_throws"] = saves_update

    if vigor_enabled:
        vig_skill_rows = [
            s for s in await list_skills(session, style, owner_id=char.owner_id)
            if normalize_attr_alias(s.attribute) == "VIG"
        ]
        existing_skills = list(old_data.get("skills") or [])
        existing_names = {sk.get("name") for sk in existing_skills if isinstance(sk, dict)}
        additions = [
            {
                "name": s.name,
                "attribute": "VIG",
                "proficiency": 0,
                "misc": 0,
                "example_uses": s.example_uses,
            }
            for s in vig_skill_rows
            if s.name not in existing_names
        ]
        if additions:
            updates["skills"] = existing_skills + additions

    return await update_character(session, character_id, updates, current_user)


async def export_character(
    session: AsyncSession,
    character_id: str,
    current_user: UserContext,
) -> dict:
    """Export a character as a versioned JSON-serializable dict.

    Allies and notes are packed at envelope level (sibling keys to
    `character_data`) — they live in their own tables. Each entry
    carries only the fields the importer needs to recreate it; `id`
    and `character_id` are intentionally omitted because the importer
    assigns fresh UUIDs and a new parent.
    """
    rec = await get_character(session, character_id, current_user)
    allies_rows = (
        await session.execute(
            select(CharacterAlly)
            .where(CharacterAlly.character_id == character_id)
            .order_by(CharacterAlly.created_at.asc())
        )
    ).scalars().all()
    notes_rows = (
        await session.execute(
            select(CharacterNote)
            .where(CharacterNote.character_id == character_id)
            .order_by(CharacterNote.created_at.desc())
        )
    ).scalars().all()
    cards_rows = (
        await session.execute(
            select(CharacterCard)
            .where(CharacterCard.character_id == character_id)
            .order_by(CharacterCard.sort_order.asc(), CharacterCard.created_at.asc())
        )
    ).scalars().all()
    return {
        "version": EXPORT_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "name": rec.name,
        "style": rec.style.value,
        "character_data": rec.character_data,
        "allies": [
            {"name": a.name, "ally_type": a.ally_type, "body_md": a.body_md}
            for a in allies_rows
        ],
        "notes": [
            {"title": n.title, "body_md": n.body_md} for n in notes_rows
        ],
        "cards": [
            {
                "card_type": c.card_type,
                "subtype": c.subtype,
                "category": c.category,
                "title": c.title,
                "level": c.level,
                "cost": c.cost,
                "tags": list(c.tags or []),
                "meta": dict(c.meta or {}),
                "body_md": c.body_md,
                "zone": c.zone,
                "uses_current": c.uses_current,
                "uses_max": c.uses_max,
                "is_custom": bool(c.is_custom),
                "sort_order": c.sort_order,
            }
            for c in cards_rows
        ],
    }


async def import_character(
    session: AsyncSession,
    name: str,
    style: SheetStyle,
    character_data: dict,
    current_user: UserContext,
    version: int = EXPORT_VERSION,
    allies: list[dict[str, Any]] | None = None,
    notes: list[dict[str, Any]] | None = None,
    cards: list[dict[str, Any]] | None = None,
) -> CharacterRecord:
    """Import a character from an exported JSON envelope.

    Validates data against the Character schema, overrides owner_id,
    generates a fresh ID, and enforces character count limits. When the
    envelope version is older than EXPORT_VERSION, character_data is run
    through the migration chain before validation.

    `allies` and `notes` are accepted as opt-in lists at envelope level
    (added in EXPORT_VERSION 6). Each entry is validated against
    `AllyCreate` / `NoteCreate` before insert; an invalid entry rolls back
    the whole import. Older exports without these keys import cleanly with
    no addon rows.
    """
    await _assert_within_character_limit(session, current_user)

    if isinstance(version, bool) or not isinstance(version, int):
        raise CharacterServiceError("Envelope 'version' must be an integer.", status_code=400)
    if not isinstance(name, str) or not (1 <= len(name.strip()) <= 100):
        raise CharacterServiceError("Character name must be between 1 and 100 characters.", status_code=400)
    name = name.strip()

    allies_in = allies or []
    notes_in = notes or []
    cards_in = cards or []
    if not isinstance(allies_in, list) or len(allies_in) > MAX_IMPORT_ALLIES:
        raise CharacterServiceError(f"Import exceeds maximum of {MAX_IMPORT_ALLIES} allies.", status_code=400)
    if not isinstance(notes_in, list) or len(notes_in) > MAX_IMPORT_NOTES:
        raise CharacterServiceError(f"Import exceeds maximum of {MAX_IMPORT_NOTES} notes.", status_code=400)
    if not isinstance(cards_in, list) or len(cards_in) > MAX_IMPORT_CARDS:
        raise CharacterServiceError(f"Import exceeds maximum of {MAX_IMPORT_CARDS} cards.", status_code=400)

    character_data = migrate_character_data(character_data, version, style=style)

    character_data["owner_id"] = str(current_user.id)
    character_data["style"] = style.value
    character_data["name"] = name

    # Persist the validated & normalized model dump so auto-generated UUIDs
    # (InventoryItem.id, AnarchyWeapon.id, etc.), synced classes/levels, and
    # stripped unknown extra keys are stored cleanly in the DB.
    parsed = parse_character(style, character_data)
    cleaned_data = parsed.model_dump(mode="json")

    # Validate addon payloads up front so we don't half-create the character.
    ally_payloads = [AllyCreate(**a) for a in allies_in]
    note_payloads = [NoteCreate(**n) for n in notes_in]
    card_payloads = [CharacterCardCreate(**c) for c in cards_in]

    # Pre-assign fresh ally UUIDs so any soft `ally_id` links on Shadow Amps
    # or Inventory items can be relinked by name on import (or cleared if the
    # referenced ally isn't present in the imported envelope).
    ally_rows_to_add: list[tuple[str, AllyCreate]] = [
        (str(uuid.uuid4()), payload) for payload in ally_payloads
    ]
    ally_id_by_name = {
        payload.name.strip().lower(): aid for aid, payload in ally_rows_to_add
    }
    for list_key in ("shadow_amps", "inventory"):
        entries = cleaned_data.get(list_key)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if isinstance(entry, dict) and entry.get("ally_id"):
                match_name = str(entry.get("name") or "").strip().lower()
                entry["ally_id"] = ally_id_by_name.get(match_name)

    new_char = CharacterRecord(
        id=str(uuid.uuid4()),
        name=name,
        style=style,
        owner_id=current_user.id,
        character_data=cleaned_data,
    )
    session.add(new_char)
    await session.flush()

    for aid, payload in ally_rows_to_add:
        session.add(CharacterAlly(
            id=aid,
            character_id=new_char.id,
            name=payload.name,
            ally_type=payload.ally_type,
            body_md=payload.body_md,
        ))
    for payload in note_payloads:
        session.add(CharacterNote(
            character_id=new_char.id,
            title=payload.title,
            body_md=payload.body_md,
        ))
    for idx, payload in enumerate(card_payloads):
        session.add(CharacterCard(
            character_id=new_char.id,
            source_card_id=None,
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
            sort_order=payload.sort_order if payload.sort_order else idx,
        ))

    await session.commit()
    await session.refresh(new_char)
    return new_char


async def set_character_phb_style(
    session: AsyncSession,
    character_id: str,
    enabled: bool,
    current_user: UserContext,
) -> CharacterRecord:
    """Persist the per-character PHB parchment styling preference."""
    char = await get_character(session, character_id, current_user)
    char.phb_style = bool(enabled)
    await session.commit()
    await session.refresh(char)
    return char
