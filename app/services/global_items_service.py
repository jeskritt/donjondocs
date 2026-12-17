"""
AI Helper Docstring
Purpose: Lookup + custom-creation surface across the `Global*` reference tables (weapons, armor, items, classes, skills, attributes, destinies). Applies the seeded-vs-custom scoping rule: `owner_id IS NULL` rows are visible to all, plus the caller's own `owner_id` rows.
Interactions:
- `app.models.char_sheet`: every `Global*` ORM class.
- `app.schemas.char_sheet_global`: `Custom*Input` shapes for user-defined entries.
- `app.ui.pages.character_sheet` and `app.ui.pages.sheet_creator`: dropdowns and "Add custom..." dialogs.
- `app.cli.ingest`: populates the `owner_id IS NULL` baseline at startup if any table is empty.
"""

import uuid
from typing import Sequence

from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.char_sheet import (
    GlobalAbility,
    GlobalCombatManeuver,
    GlobalWeapon, GlobalArmor, GlobalItem,
    GlobalClass, GlobalSkill, GlobalAttribute,
    GlobalDestiny, GlobalSpell,
)
from app.schemas.char_sheet_global import SheetStyle, CustomWeaponInput, CustomArmorInput, CustomItemInput


def _normalize_style_values(style: SheetStyle | Sequence[SheetStyle]) -> list[str]:
    if isinstance(style, SheetStyle):
        return [style.value]
    seen: list[str] = []
    for s in style:
        val = s.value if isinstance(s, SheetStyle) else str(s)
        if val and val not in seen:
            seen.append(val)
    return seen


async def _list_global(
    session: AsyncSession,
    model_cls,
    style: SheetStyle | Sequence[SheetStyle],
    owner_id: str | None = None,
    *,
    references: Sequence[str] | None = None,
) -> Sequence:
    source_vals = _normalize_style_values(style)
    if not source_vals:
        return []
    source_cond = (
        model_cls.source == source_vals[0]
        if len(source_vals) == 1
        else model_cls.source.in_(source_vals)
    )
    stmt = select(model_cls).where(source_cond).where(
        or_(
            model_cls.owner_id.is_(None),
            model_cls.owner_id == owner_id,
        )
    )
    if references is not None:
        ref_list = [r for r in references if r is not None]
        if ref_list:
            stmt = stmt.where(model_cls.reference.in_(ref_list))
    stmt = stmt.order_by(model_cls.name, model_cls.reference, model_cls.source)
    result = await session.execute(stmt)
    return result.scalars().all()


async def list_source_books(
    session: AsyncSession,
    model_cls,
    style: SheetStyle | Sequence[SheetStyle],
    owner_id: str | None = None,
) -> list[str]:
    """Return sorted distinct non-empty source book (`reference`) names for the given systems."""
    source_vals = _normalize_style_values(style)
    if not source_vals:
        return []
    source_cond = (
        model_cls.source == source_vals[0]
        if len(source_vals) == 1
        else model_cls.source.in_(source_vals)
    )
    stmt = (
        select(model_cls.reference)
        .distinct()
        .where(source_cond)
        .where(
            or_(
                model_cls.owner_id.is_(None),
                model_cls.owner_id == owner_id,
            )
        )
        .order_by(model_cls.reference)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [r for r in rows if (r or "").strip()]


async def list_weapons(
    session: AsyncSession,
    style: SheetStyle | Sequence[SheetStyle],
    owner_id: str | None = None,
    *,
    references: Sequence[str] | None = None,
) -> Sequence[GlobalWeapon]:
    return await _list_global(session, GlobalWeapon, style, owner_id, references=references)


async def list_armor(
    session: AsyncSession,
    style: SheetStyle | Sequence[SheetStyle],
    owner_id: str | None = None,
    *,
    references: Sequence[str] | None = None,
) -> Sequence[GlobalArmor]:
    return await _list_global(session, GlobalArmor, style, owner_id, references=references)


async def list_items(
    session: AsyncSession,
    style: SheetStyle | Sequence[SheetStyle],
    owner_id: str | None = None,
    *,
    references: Sequence[str] | None = None,
) -> Sequence[GlobalItem]:
    return await _list_global(session, GlobalItem, style, owner_id, references=references)


async def list_classes(
    session: AsyncSession,
    style: SheetStyle | Sequence[SheetStyle],
    owner_id: str | None = None,
    *,
    references: Sequence[str] | None = None,
) -> Sequence[GlobalClass]:
    return await _list_global(session, GlobalClass, style, owner_id, references=references)


async def list_skills(
    session: AsyncSession,
    style: SheetStyle | Sequence[SheetStyle],
    owner_id: str | None = None,
    *,
    references: Sequence[str] | None = None,
) -> Sequence[GlobalSkill]:
    return await _list_global(session, GlobalSkill, style, owner_id, references=references)


async def list_attributes(
    session: AsyncSession,
    style: SheetStyle | Sequence[SheetStyle],
    owner_id: str | None = None,
    *,
    references: Sequence[str] | None = None,
) -> Sequence[GlobalAttribute]:
    return await _list_global(session, GlobalAttribute, style, owner_id, references=references)


async def list_destinies(
    session: AsyncSession,
    style: SheetStyle | Sequence[SheetStyle],
    owner_id: str | None = None,
    *,
    references: Sequence[str] | None = None,
) -> Sequence[GlobalDestiny]:
    return await _list_global(session, GlobalDestiny, style, owner_id, references=references)


async def list_spells(
    session: AsyncSession,
    style: SheetStyle | Sequence[SheetStyle],
    owner_id: str | None = None,
    *,
    references: Sequence[str] | None = None,
) -> Sequence[GlobalSpell]:
    return await _list_global(session, GlobalSpell, style, owner_id, references=references)


async def list_abilities(
    session: AsyncSession,
    style: SheetStyle | Sequence[SheetStyle],
    owner_id: str | None = None,
    *,
    references: Sequence[str] | None = None,
) -> Sequence[GlobalAbility]:
    return await _list_global(session, GlobalAbility, style, owner_id, references=references)


async def list_combat_maneuvers(
    session: AsyncSession,
    style: SheetStyle | Sequence[SheetStyle],
    owner_id: str | None = None,
    *,
    references: Sequence[str] | None = None,
) -> Sequence[GlobalCombatManeuver]:
    return await _list_global(session, GlobalCombatManeuver, style, owner_id, references=references)


async def add_custom_weapon(
    session: AsyncSession,
    owner_id: str,
    style: SheetStyle,
    data: CustomWeaponInput,
) -> GlobalWeapon:
    w = GlobalWeapon(
        id=str(uuid.uuid4()),
        name=data.name,
        type=data.weapon_type,
        damage=data.damage,
        damage_type=data.damage_type,
        range=data.weapon_range,
        weight=data.weight,
        value=data.value,
        notes=data.notes,
        source=style.value,
        owner_id=owner_id,
    )
    session.add(w)
    await session.commit()
    await session.refresh(w)
    return w


async def add_custom_armor(
    session: AsyncSession,
    owner_id: str,
    style: SheetStyle,
    data: CustomArmorInput,
) -> GlobalArmor:
    a = GlobalArmor(
        id=str(uuid.uuid4()),
        name=data.name,
        type=data.armor_type,
        armor_class=data.armor_class,
        strength_requirement=data.strength_requirement,
        disadvantage_on_stealth=data.disadvantage_on_stealth or None,
        weight=data.weight,
        value=data.value,
        notes=data.notes,
        source=style.value,
        owner_id=owner_id,
    )
    session.add(a)
    await session.commit()
    await session.refresh(a)
    return a


async def add_custom_item(
    session: AsyncSession,
    owner_id: str,
    style: SheetStyle,
    data: CustomItemInput,
) -> GlobalItem:
    i = GlobalItem(
        id=str(uuid.uuid4()),
        name=data.name,
        type=data.item_type,
        weight=data.weight,
        value=data.value,
        effects=data.effects,
        source=style.value,
        owner_id=owner_id,
    )
    session.add(i)
    await session.commit()
    await session.refresh(i)
    return i


async def add_custom_class(
    session: AsyncSession,
    owner_id: str,
    style: SheetStyle,
    name: str,
    hit_dice: str = "",
    primary_ability: str = "",
    saving_throws: str = "",
    proficiencies: str = "",
    description: str = "",
) -> GlobalClass:
    c = GlobalClass(
        id=str(uuid.uuid4()),
        name=name,
        hit_dice=hit_dice,
        primary_ability=primary_ability,
        saving_throws=saving_throws,
        proficiencies=proficiencies,
        description=description,
        source=style.value,
        owner_id=owner_id,
    )
    session.add(c)
    await session.commit()
    await session.refresh(c)
    return c


# ---------------------------------------------------------------------------
# Pure spell-catalog filtering & picker formatting helpers
# ---------------------------------------------------------------------------


def normalize_spell_level(raw_level: object) -> str:
    """Normalize a catalog spell's level value ('0'/'Cantrip' -> '0', '3' -> '3')."""
    s = str(raw_level if raw_level is not None else "").strip()
    if not s:
        return ""
    if s.lower().startswith("cantrip"):
        return "0"
    return s


def spell_level_display_label(norm_level: str) -> str:
    """Return a human-friendly label for a normalized spell level key."""
    if norm_level == "0":
        return "Cantrip"
    if norm_level.isdigit():
        return f"Level {norm_level}"
    return norm_level


def _parse_class_tokens(raw_classes: object) -> list[str]:
    text = str(raw_classes or "").strip()
    if not text:
        return []
    tokens: list[str] = []
    for part in text.replace(";", ",").split(","):
        tok = part.strip()
        if tok:
            tokens.append(tok.title())
    return tokens


def extract_spell_levels(rows: Sequence) -> dict[str, str]:
    """Build `{key: label}` options for the Spell Picker's Level filter."""
    found = {normalize_spell_level(getattr(r, "level", None)) for r in rows}
    found.discard("")

    def _sort_key(k: str) -> tuple[int, int, str]:
        if k.isdigit():
            return (0, int(k), k)
        return (1, 0, k.lower())

    opts: dict[str, str] = {"__all__": "All Levels"}
    for lv in sorted(found, key=_sort_key):
        opts[lv] = spell_level_display_label(lv)
    return opts


def extract_spell_classes(rows: Sequence) -> dict[str, str]:
    """Build `{key: label}` options for the Spell Picker's Class filter."""
    found: set[str] = set()
    for r in rows:
        for tok in _parse_class_tokens(getattr(r, "classes", None)):
            found.add(tok)
    opts: dict[str, str] = {"__all__": "All Classes"}
    for cls in sorted(found):
        opts[cls] = cls
    return opts


def extract_spell_schools(rows: Sequence) -> dict[str, str]:
    """Build `{key: label}` options for the Spell Picker's School filter."""
    found = {
        (getattr(r, "school", None) or "").strip()
        for r in rows
        if (getattr(r, "school", None) or "").strip()
    }
    opts: dict[str, str] = {"__all__": "All Schools"}
    for sch in sorted(found, key=str.lower):
        opts[sch] = sch
    return opts


def filter_spell_catalog_rows(
    rows: Sequence,
    *,
    book: str = "__all__",
    level: str = "__all__",
    spell_class: str = "__all__",
    school: str = "__all__",
    rarity: str = "standard",
) -> list:
    """Filter `GlobalSpell` catalog rows for the Add Spell picker.

    `rarity`:
      - `"standard"` (default): exclude rare spells (`rare=True`)
      - `"all"`: include both standard and rare spells
      - `"rare"`: include only rare spells (`rare=True`)
    """
    out: list = []
    want_cls = (spell_class or "__all__").strip()
    want_sch = (school or "__all__").strip().lower()
    for r in rows:
        is_rare = bool(getattr(r, "rare", False))
        if rarity == "standard" and is_rare:
            continue
        if rarity == "rare" and not is_rare:
            continue
        if book != "__all__" and (getattr(r, "reference", None) or "").strip() != book:
            continue
        if level != "__all__" and normalize_spell_level(getattr(r, "level", None)) != level:
            continue
        if want_cls != "__all__":
            row_classes = _parse_class_tokens(getattr(r, "classes", None))
            if want_cls not in row_classes:
                continue
        if want_sch != "__all__" and (getattr(r, "school", None) or "").strip().lower() != want_sch:
            continue
        out.append(r)
    return out


def format_spell_picker_label(
    row,
    *,
    show_ref: bool = False,
    name_is_ambiguous: bool = False,
    multi_sys: bool = False,
    style_short_label: str = "",
) -> str:
    """Format one spell option label for the Add Spell library select."""
    norm_lv = normalize_spell_level(getattr(row, "level", None))
    lvl_tag = "Cantrip" if norm_lv == "0" else (f"Lvl {norm_lv}" if norm_lv.isdigit() else norm_lv)
    school_tag = (getattr(row, "school", None) or "").strip()
    ref_tag = (getattr(row, "reference", None) or "").strip()
    parts: list[str] = []
    if bool(getattr(row, "rare", False)):
        parts.append("Rare")
    if lvl_tag:
        parts.append(lvl_tag)
    if school_tag:
        parts.append(school_tag)
    if (show_ref or name_is_ambiguous) and ref_tag:
        parts.append(ref_tag)
    elif multi_sys and style_short_label:
        parts.append(style_short_label)
    meta = " · ".join(parts)
    return f"{row.name} ({meta})" if meta else row.name
