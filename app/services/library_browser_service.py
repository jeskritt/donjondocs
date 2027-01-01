"""
AI Helper Docstring
Purpose: Read-only catalog & bestiary query, classification, formatting, and filtering service powering the `/creatures` System Bestiary & Templates/Malice tabs, the `/creatures/library/{row_kind}/{row_id}` pop-out viewer, and the unified `/library` System Library across all 11 rule systems (plus `All 5e Systems` cross-system mode).
Interactions:
- `app.services.global_items_service`: reads `Global*` reference tables and reuses spell filter helpers.
- `app.services.stat_block_library`: reuses `list_ally_presets`, `list_monster_templates`, `list_draw_steel_malice_sets`, `extract_ability_stat_block`, `extract_item_stat_block`, `_cr_to_float`.
- `app.services.card_service`: counts `GlobalCard` rows for card-driven systems (`Draw Steel`, `Daggerheart`).
- `app.ui.pages.creatures` & `app.ui.pages.system_library`: UI consumers.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Literal, Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cards import GlobalCard
from app.models.char_sheet import (
    GlobalAbility,
    GlobalArmor,
    GlobalAttribute,
    GlobalClass,
    GlobalCombatManeuver,
    GlobalDestiny,
    GlobalItem,
    GlobalSkill,
    GlobalSpell,
    GlobalWeapon,
)
from app.rule_systems import (
    FIVE_E_CATALOG_STYLES,
    SheetStyle,
    short_label_for_style,
)
from app.schemas.char_sheet_global import CREATURE_SIZES, CREATURE_TYPES
from app.services.global_items_service import (
    filter_spell_catalog_rows,
    list_abilities,
    list_armor,
    list_attributes,
    list_classes,
    list_combat_maneuvers,
    list_destinies,
    list_items,
    list_skills,
    list_spells,
    list_weapons,
    normalize_spell_level,
)
from app.services.stat_block_library import (
    StatBlockPreset,
    _cr_to_float,
    extract_ability_stat_block,
    extract_item_stat_block,
    list_ally_presets,
)
from app.user_context import UserContext

# ---------------------------------------------------------------------------
# System Registry, URL Slugs & Labels
# ---------------------------------------------------------------------------

ALL_5E_KEY = "__all_5e__"

SYSTEM_SLUG_TO_KEY: dict[str, str] = {
    "all-5e": ALL_5E_KEY,
    "dnd2024": SheetStyle.DND5E_2024.value,
    "dnd5e": SheetStyle.DND5E.value,
    "a5e": SheetStyle.A5E.value,
    "um5": SheetStyle.UM5.value,
    "voidrunner": SheetStyle.VOIDRUNNER.value,
    "genefunk": SheetStyle.GENEFUNK.value,
    "carbon": SheetStyle.CARBON.value,
    "shadowdark": SheetStyle.SHADOWDARK.value,
    "sra2": SheetStyle.SHADOWRUN_ANARCHY_2.value,
    "draw_steel": SheetStyle.DRAW_STEEL.value,
    "draw-steel": SheetStyle.DRAW_STEEL.value,
    "daggerheart": SheetStyle.DAGGERHEART.value,
}

SYSTEM_KEY_TO_SLUG: dict[str, str] = {
    ALL_5E_KEY: "all-5e",
    SheetStyle.DND5E_2024.value: "dnd2024",
    SheetStyle.DND5E.value: "dnd5e",
    SheetStyle.A5E.value: "a5e",
    SheetStyle.UM5.value: "um5",
    SheetStyle.VOIDRUNNER.value: "voidrunner",
    SheetStyle.GENEFUNK.value: "genefunk",
    SheetStyle.CARBON.value: "carbon",
    SheetStyle.SHADOWDARK.value: "shadowdark",
    SheetStyle.SHADOWRUN_ANARCHY_2.value: "sra2",
    SheetStyle.DRAW_STEEL.value: "draw_steel",
    SheetStyle.DAGGERHEART.value: "daggerheart",
}

LIBRARY_SYSTEM_OPTIONS: dict[str, str] = {
    ALL_5E_KEY: "All 5e Systems (Combined)",
    SheetStyle.A5E.value: "Level Up: Advanced 5e",
    SheetStyle.DND5E_2024.value: "Dungeons & Dragons 5e (2024)",
    SheetStyle.DND5E.value: "Dungeons & Dragons 5e (2014)",
    SheetStyle.UM5.value: "Ultramodern5",
    SheetStyle.VOIDRUNNER.value: "Voidrunner",
    SheetStyle.GENEFUNK.value: "GeneFunk 2090",
    SheetStyle.CARBON.value: "Carbon 2185",
    SheetStyle.SHADOWDARK.value: "Shadowdark RPG",
    SheetStyle.SHADOWRUN_ANARCHY_2.value: "Shadowrun: Anarchy 2.0",
    SheetStyle.DRAW_STEEL.value: "Draw Steel",
    SheetStyle.DAGGERHEART.value: "Daggerheart",
}

BESTIARY_SYSTEM_OPTIONS: dict[str, str] = {
    ALL_5E_KEY: "All 5e Systems (Combined)",
    SheetStyle.DND5E.value: "Dungeons & Dragons 5e (2014 / Kobold Press)",
    SheetStyle.DND5E_2024.value: "Dungeons & Dragons 5e (2024 / SRD 5.2)",
    SheetStyle.A5E.value: "Level Up: Advanced 5e",
    SheetStyle.UM5.value: "Ultramodern5",
    SheetStyle.VOIDRUNNER.value: "Voidrunner",
    SheetStyle.GENEFUNK.value: "GeneFunk 2090",
    SheetStyle.CARBON.value: "Carbon 2185",
    SheetStyle.DRAW_STEEL.value: "Draw Steel",
    SheetStyle.DAGGERHEART.value: "Daggerheart (Core + Hope & Fear)",
    SheetStyle.SHADOWRUN_ANARCHY_2.value: "Shadowrun: Anarchy 2.0",
}

ItemBucket = Literal["vehicle", "magic", "cybernetic", "item"]


def resolve_system_key(raw: str | None, *, default: str = SheetStyle.A5E.value) -> str:
    """Resolve a URL slug, SheetStyle value, or `ALL_5E_KEY` to a canonical system key."""
    s = (raw or "").strip()
    if not s:
        return default
    if s in LIBRARY_SYSTEM_OPTIONS:
        return s
    low = s.lower()
    if low in SYSTEM_SLUG_TO_KEY:
        return SYSTEM_SLUG_TO_KEY[low]
    for key in LIBRARY_SYSTEM_OPTIONS:
        if key.lower() == low:
            return key
    return default


def resolve_styles_for_key(system_key: str) -> list[SheetStyle]:
    """Expand a system key (`ALL_5E_KEY` or `SheetStyle.value`) into `SheetStyle` list."""
    if system_key == ALL_5E_KEY:
        return list(FIVE_E_CATALOG_STYLES)
    try:
        return [SheetStyle(system_key)]
    except ValueError:
        return [SheetStyle.A5E]


def is_five_e_key(system_key: str) -> bool:
    if system_key == ALL_5E_KEY:
        return True
    try:
        return SheetStyle(system_key) in FIVE_E_CATALOG_STYLES
    except ValueError:
        return False


def system_spell_tab_label(system_key: str) -> str:
    if system_key == SheetStyle.UM5.value:
        return "Powers & Spells"
    if system_key == SheetStyle.VOIDRUNNER.value:
        return "Psionics & Spells"
    if system_key == SheetStyle.GENEFUNK.value:
        return "Hacks & Programs"
    if system_key == SheetStyle.CARBON.value:
        return "Exploits"
    return "Spells"


def system_vehicle_tab_label(system_key: str) -> str:
    if system_key == SheetStyle.VOIDRUNNER.value:
        return "Starships & Vehicles"
    if system_key in {SheetStyle.UM5.value, SheetStyle.GENEFUNK.value, SheetStyle.SHADOWRUN_ANARCHY_2.value}:
        return "Vehicles & Drones"
    if system_key == SheetStyle.CARBON.value:
        return "Vehicles"
    if system_key in {SheetStyle.A5E.value, SheetStyle.DND5E.value, SheetStyle.DND5E_2024.value}:
        return "Vehicles & Mounts"
    return "Vehicles & Drones"


def system_cybernetic_tab_label(system_key: str) -> str:
    if system_key == SheetStyle.CARBON.value:
        return "Augmentations"
    if system_key == SheetStyle.GENEFUNK.value:
        return "Cyber & Bioware"
    return "Cybernetics"


def system_reference_tab_label(system_key: str, *, has_destinies: bool, has_classes: bool) -> str:
    if has_classes and has_destinies:
        return "Classes & Destinies"
    if has_classes:
        return "Classes & Skills"
    return "Skills & Rules"


# ---------------------------------------------------------------------------
# Item Bucket Classification & Rarity Extraction
# ---------------------------------------------------------------------------

_VEHICLE_TYPE_KEYWORDS = (
    "vehicle",
    "starship",
    "mech",
    "drone",
    "mount",
    "siege weapon",
    "robot",
    "vessel",
)

_CYBER_TYPE_KEYWORDS = (
    "cybernetic",
    "cyberware",
    "bioware",
    "daemon upgrade",
    "augmentation",
)

_RARITY_MD_RE = re.compile(
    r"\*\*Rarity:\*\*\s*([A-Za-z ]+?)(?:\s*[·•\n|]|$)",
    re.IGNORECASE,
)
_RARITY_PAREN_RE = re.compile(
    r"\(\s*(Common|Uncommon|Very Rare|Rare|Legendary|Artifact)\s*\)",
    re.IGNORECASE,
)
_KNOWN_RARITIES = ("Common", "Uncommon", "Rare", "Very Rare", "Legendary", "Artifact")


def _parse_json_dict(raw: str | None) -> dict | None:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s.startswith("{"):
        return None
    try:
        parsed = json.loads(s)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def classify_item_bucket(row: GlobalItem) -> ItemBucket:
    """Deterministically partition a `GlobalItem` into its System Library tab bucket."""
    tl = (row.type or "").strip().lower()
    eff_dict = _parse_json_dict(row.effects)
    ally_type = str((eff_dict or {}).get("ally_type") or "").strip().lower()

    if ally_type in {"vehicle", "drone", "mount"} or any(k in tl for k in _VEHICLE_TYPE_KEYWORDS):
        return "vehicle"
    if any(k in tl for k in _CYBER_TYPE_KEYWORDS):
        return "cybernetic"
    if "magic" in tl or "artifact" in tl or bool(getattr(row, "is_attunable", False)):
        return "magic"
    return "item"


def extract_item_rarity(row: GlobalItem) -> str:
    """Best-effort rarity extraction ('Common' .. 'Artifact') from item type or description."""
    desc = row.description or ""
    m = _RARITY_MD_RE.search(desc)
    if m:
        cand = m.group(1).strip()
        for r in _KNOWN_RARITIES:
            if cand.lower().startswith(r.lower()):
                return r
        return cand
    t = row.type or ""
    m2 = _RARITY_PAREN_RE.search(t)
    if m2:
        val = m2.group(1).strip().lower()
        for r in _KNOWN_RARITIES:
            if r.lower() == val:
                return r
    if "artifact" in t.lower():
        return "Artifact"
    return ""


# ---------------------------------------------------------------------------
# Dynamic Per-System Library Tabs Discovery
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LibraryTabSpec:
    """One visible tab in the `/library` System Library."""

    key: str
    label: str
    icon: str
    count: int


async def get_system_library_tabs(
    session: AsyncSession,
    system_key: str,
    user: UserContext,
) -> list[LibraryTabSpec]:
    """Inspect seeded + user-owned counts for `system_key` and return populated tabs in display order."""
    styles = resolve_styles_for_key(system_key)
    source_vals = [s.value for s in styles]
    owner_id = user.id

    async def _count_table(model_cls) -> int:
        stmt = (
            select(func.count())
            .select_from(model_cls)
            .where(model_cls.source.in_(source_vals))
            .where(or_(model_cls.owner_id.is_(None), model_cls.owner_id == owner_id))
        )
        return int((await session.execute(stmt)).scalar_one() or 0)

    # Cards count (official + own + public)
    card_stmt = (
        select(func.count())
        .select_from(GlobalCard)
        .where(GlobalCard.source.in_(source_vals))
        .where(
            or_(
                GlobalCard.owner_id.is_(None),
                GlobalCard.owner_id == owner_id,
                GlobalCard.is_public.is_(True),
            )
        )
    )
    cards_cnt = int((await session.execute(card_stmt)).scalar_one() or 0)

    spells_cnt = await _count_table(GlobalSpell)
    maneuvers_cnt = await _count_table(GlobalCombatManeuver)
    weapons_cnt = await _count_table(GlobalWeapon)
    armor_cnt = await _count_table(GlobalArmor)
    classes_cnt = await _count_table(GlobalClass)
    destinies_cnt = await _count_table(GlobalDestiny)
    skills_cnt = await _count_table(GlobalSkill)

    # Partition GlobalItem rows across vehicle / magic / cybernetic / item
    item_rows = await list_items(session, styles, owner_id=owner_id)
    bucket_counts: dict[str, int] = {"vehicle": 0, "magic": 0, "cybernetic": 0, "item": 0}
    vehicle_seen: set[tuple[str, str, str]] = set()
    for row in item_rows:
        b = classify_item_bucket(row)
        if b == "vehicle":
            k = ((row.name or "").strip().lower(), (row.source or "").strip().lower(), (row.reference or "").strip().lower())
            vehicle_seen.add(k)
        bucket_counts[b] += 1

    # Count ability-backed vehicles/drones/mounts (deduped against item-backed),
    # SRA2 shadow amps, and character options (ladders, archetypes, feats, backgrounds)
    ability_rows = await list_abilities(session, styles, owner_id=owner_id)
    shadow_amps_cnt = 0
    options_cnt = 0
    for row in ability_rows:
        info = extract_ability_stat_block(row)
        if info.get("amp_type"):
            shadow_amps_cnt += 1
        if extract_character_option(row) is not None:
            options_cnt += 1
        if info.get("ally_type") in {"Vehicle", "Drone", "Mount"}:
            k = ((row.name or "").strip().lower(), (row.source or "").strip().lower(), (row.reference or "").strip().lower())
            if k not in vehicle_seen:
                vehicle_seen.add(k)
                bucket_counts["vehicle"] += 1

    tabs: list[LibraryTabSpec] = []
    if cards_cnt > 0:
        tabs.append(LibraryTabSpec("cards", "Cards", "style", cards_cnt))
    if shadow_amps_cnt > 0:
        tabs.append(LibraryTabSpec("shadow_amps", "Shadow Amps", "memory", shadow_amps_cnt))
    if spells_cnt > 0:
        tabs.append(LibraryTabSpec("spells", system_spell_tab_label(system_key), "auto_fix_high", spells_cnt))
    if maneuvers_cnt > 0:
        tabs.append(LibraryTabSpec("maneuvers", "Combat Maneuvers", "sports_martial_arts", maneuvers_cnt))
    if weapons_cnt > 0:
        tabs.append(LibraryTabSpec("weapons", "Weapons", "gavel", weapons_cnt))
    if armor_cnt > 0:
        tabs.append(LibraryTabSpec("armor", "Armor", "shield", armor_cnt))
    if bucket_counts["magic"] > 0:
        tabs.append(LibraryTabSpec("magic_items", "Magic Items", "auto_awesome", bucket_counts["magic"]))
    if bucket_counts["cybernetic"] > 0:
        tabs.append(
            LibraryTabSpec(
                "cybernetics",
                system_cybernetic_tab_label(system_key),
                "biotech",
                bucket_counts["cybernetic"],
            )
        )
    if bucket_counts["item"] > 0:
        tabs.append(LibraryTabSpec("items", "Items & Gear", "backpack", bucket_counts["item"]))
    if bucket_counts["vehicle"] > 0:
        tabs.append(
            LibraryTabSpec(
                "vehicles",
                system_vehicle_tab_label(system_key),
                "directions_car" if system_key != SheetStyle.VOIDRUNNER.value else "rocket_launch",
                bucket_counts["vehicle"],
            )
        )
    if options_cnt > 0:
        tabs.append(LibraryTabSpec("options", "Options & Feats", "military_tech", options_cnt))
    ref_total = classes_cnt + destinies_cnt + skills_cnt
    if ref_total > 0:
        tabs.append(
            LibraryTabSpec(
                "reference",
                system_reference_tab_label(
                    system_key,
                    has_destinies=destinies_cnt > 0,
                    has_classes=classes_cnt > 0,
                ),
                "school",
                ref_total,
            )
        )
    return tabs


# ---------------------------------------------------------------------------
# System Bestiary (Creatures / Adversaries / Environments / Vehicles / etc.)
# ---------------------------------------------------------------------------

_SIZE_SET = {s.lower(): s for s in CREATURE_SIZES}
_TYPE_SET = {t.lower(): t for t in CREATURE_TYPES}
_DESC_SIZE_TYPE_RE = re.compile(
    r"\b(Tiny|Small|Medium|Large|Huge|Gargantuan)\s+"
    r"(aberration|beast|celestial|construct|dragon|elemental|fey|fiend|giant|"
    r"humanoid|human|monstrosity|ooze|plant|undead|swarm|vehicle|mech|robot|drone|cyborg)\b",
    re.IGNORECASE,
)

CR_BUCKET_OPTIONS: dict[str, str] = {
    "__all__": "All CRs",
    "0_1": "CR 0 – 1",
    "2_4": "CR 2 – 4",
    "5_10": "CR 5 – 10",
    "11_16": "CR 11 – 16",
    "17_plus": "CR 17+",
}

MONSTER_ROLE_FILTER_OPTIONS: dict[str, str] = {
    "__all__": "All Roles",
    "standard": "Standard",
    "elite": "Elite",
    "horde": "Horde",
    "heroic": "Heroic",
    "legendary": "Legendary",
    "minion": "Minion",
}


@dataclass(frozen=True)
class SystemCreatureEntry:
    """Enriched, filter-ready view of one seeded System Bestiary stat block."""

    key: str
    row_kind: Literal["ability", "item"]
    row_id: str
    name: str
    ally_type: str
    source_system: str
    source_book: str
    body_md: str
    summary: str
    cr: str = ""
    cr_numeric: float | None = None
    size: str = ""
    creature_type: str = ""
    monster_role: str = "standard"
    legendary: bool = False
    # Draw Steel metadata
    ds_level: int | None = None
    ds_organization: str = ""
    ds_role: str = ""
    ds_ev: int | None = None
    ds_family: str = ""
    # Daggerheart metadata
    dh_tier: int | None = None
    dh_subtype: str = ""
    dh_difficulty: str = ""
    # Original preset for 1-click cloning
    preset: StatBlockPreset | None = None


def _parse_size_and_type(meta: dict | None, summary: str, ally_type: str) -> tuple[str, str]:
    size = ""
    ctype = ""
    if meta:
        raw_sz = str(meta.get("size") or "").strip()
        if raw_sz:
            size = _SIZE_SET.get(raw_sz.lower(), raw_sz.title())
        raw_ct = str(meta.get("creature_type") or "").strip()
        if raw_ct:
            ctype = _TYPE_SET.get(raw_ct.lower(), raw_ct.title())
    if (not size or not ctype) and summary:
        m = _DESC_SIZE_TYPE_RE.search(summary)
        if m:
            if not size:
                size = _SIZE_SET.get(m.group(1).lower(), m.group(1).title())
            if not ctype:
                raw_t = m.group(2).lower()
                if raw_t == "human":
                    raw_t = "humanoid"
                ctype = _TYPE_SET.get(raw_t, raw_t.title())
    if not ctype and ally_type in {"Vehicle", "Drone"}:
        ctype = ally_type
    return size, ctype


def _preset_to_creature_entry(
    preset: StatBlockPreset,
    summary_map: dict[str, str],
    legendary_map: dict[str, bool],
) -> SystemCreatureEntry:
    parts = preset.key.split(":", 2)
    row_kind: Literal["ability", "item"] = "item" if len(parts) == 3 and parts[1] == "item" else "ability"
    row_id = parts[2] if len(parts) == 3 else preset.key
    meta = preset.extra_meta or {}
    summary = summary_map.get(preset.key, "")

    cr_str = (preset.challenge_rating or "").strip()
    cr_num = _cr_to_float(cr_str) if cr_str else None
    size, ctype = _parse_size_and_type(meta, summary, preset.ally_type)

    raw_role = str(meta.get("monster_role") or "standard").strip().lower() or "standard"
    is_leg = bool(meta.get("legendary")) or legendary_map.get(preset.key, False)
    if raw_role == "standard" and "minion" in (preset.name or "").lower():
        raw_role = "minion"

    # Draw Steel fields
    ds_level: int | None = None
    ds_org = ""
    ds_role = ""
    ds_ev: int | None = None
    ds_family = ""
    if preset.source_system == SheetStyle.DRAW_STEEL.value and isinstance(meta, dict) and "organization" in meta:
        ds_level = int(meta.get("level") or 1)
        ds_org = str(meta.get("organization") or "").strip().lower()
        ds_role = str(meta.get("role") or "").strip()
        ds_ev = int(meta.get("ev") or 0)
        ds_family = str(meta.get("monster_family") or "").strip()

    # Daggerheart fields
    dh_tier: int | None = None
    dh_subtype = ""
    dh_diff = ""
    if preset.source_system == SheetStyle.DAGGERHEART.value and isinstance(meta, dict):
        if meta.get("tier") is not None:
            dh_tier = int(meta["tier"])
        if meta.get("kind") == "environment" or "env_type" in meta:
            dh_subtype = str(meta.get("env_type") or "Exploration").strip()
            dh_diff = str(meta.get("difficulty_label") or meta.get("difficulty") or "").strip()
        elif "adv_type" in meta:
            dh_subtype = str(meta.get("adv_type") or "Standard").strip().title()
            dh_diff = str(meta.get("difficulty") or "").strip()

    return SystemCreatureEntry(
        key=preset.key,
        row_kind=row_kind,
        row_id=row_id,
        name=preset.name,
        ally_type=preset.ally_type,
        source_system=preset.source_system,
        source_book=preset.source_book,
        body_md=preset.body_md,
        summary=summary,
        cr=cr_str,
        cr_numeric=cr_num,
        size=size,
        creature_type=ctype,
        monster_role=raw_role,
        legendary=is_leg,
        ds_level=ds_level,
        ds_organization=ds_org,
        ds_role=ds_role,
        ds_ev=ds_ev,
        ds_family=ds_family,
        dh_tier=dh_tier,
        dh_subtype=dh_subtype,
        dh_difficulty=dh_diff,
        preset=preset,
    )


async def list_system_creatures(
    session: AsyncSession,
    system_key: str,
    user: UserContext,
) -> list[SystemCreatureEntry]:
    """Load all seeded System Bestiary stat blocks for `system_key` (single system or `ALL_5E_KEY`)."""
    styles = resolve_styles_for_key(system_key)
    primary = styles[0]
    presets = await list_ally_presets(
        session,
        primary,
        user,
        include_styles=styles,
    )
    lib_presets = [p for p in presets if p.source_group == "Library"]

    # Fetch lightweight description + legendary flag map in 2 quick queries
    summary_map: dict[str, str] = {}
    legendary_map: dict[str, bool] = {}
    ability_rows = await list_abilities(session, styles, owner_id=user.id)
    for row in ability_rows:
        k = f"lib:ability:{row.id}"
        summary_map[k] = (row.description or "").strip()
        fdict = _parse_json_dict(row.features)
        if fdict and bool(fdict.get("legendary")):
            legendary_map[k] = True
    item_rows = await list_items(session, styles, owner_id=user.id)
    for row in item_rows:
        k = f"lib:item:{row.id}"
        summary_map[k] = (row.description or "").strip()

    entries = [_preset_to_creature_entry(p, summary_map, legendary_map) for p in lib_presets]
    entries.sort(key=lambda e: (e.name.lower(), e.source_book.lower(), e.source_system.lower()))
    return entries


async def get_system_creature_by_id(
    session: AsyncSession,
    row_kind: str,
    row_id: str,
    user: UserContext,
) -> SystemCreatureEntry | None:
    """Fetch one seeded System Bestiary stat block by `(row_kind, row_id)` for `/creatures/library/{kind}/{id}`."""
    if row_kind == "ability":
        stmt = (
            select(GlobalAbility)
            .where(GlobalAbility.id == row_id)
            .where(or_(GlobalAbility.owner_id.is_(None), GlobalAbility.owner_id == user.id))
        )
        row = (await session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return None
        info = extract_ability_stat_block(row)
        stat_md = (info.get("stat_block_md") or "").strip()
        ally_type = info.get("ally_type") or "Monster"
        if not stat_md:
            return None
        extra_meta = (
            info.get("ds_monster")
            or info.get("dh_adversary")
            or info.get("dh_environment")
            or info.get("a5e_monster")
            or info.get("um5_monster")
        )
        if info.get("dh_adversary"):
            extra_meta = {"kind": "adversary", **info["dh_adversary"]}
        elif info.get("dh_environment"):
            extra_meta = {"kind": "environment", **info["dh_environment"]}
        fdict = _parse_json_dict(row.features) or {}
        key = f"lib:ability:{row.id}"
        preset = StatBlockPreset(
            key=key,
            label=row.name,
            name=row.name,
            ally_type=str(ally_type),
            body_md=stat_md,
            source_group="Library",
            challenge_rating=str(info.get("cr") or ""),
            extra_meta=extra_meta,
            source_system=row.source or "",
            source_book=(row.reference or "").strip(),
        )
        return _preset_to_creature_entry(
            preset,
            {key: (row.description or "").strip()},
            {key: bool(fdict.get("legendary"))},
        )

    if row_kind == "item":
        stmt = (
            select(GlobalItem)
            .where(GlobalItem.id == row_id)
            .where(or_(GlobalItem.owner_id.is_(None), GlobalItem.owner_id == user.id))
        )
        row = (await session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return None
        info = extract_item_stat_block(row)
        stat_md = (info.get("stat_block_md") or "").strip()
        ally_type = info.get("ally_type") or "Vehicle"
        if not stat_md:
            return None
        key = f"lib:item:{row.id}"
        preset = StatBlockPreset(
            key=key,
            label=row.name,
            name=row.name,
            ally_type=str(ally_type),
            body_md=stat_md,
            source_group="Library",
            source_system=row.source or "",
            source_book=(row.reference or "").strip(),
        )
        return _preset_to_creature_entry(
            preset,
            {key: (row.description or "").strip()},
            {},
        )

    return None


def _matches_cr_bucket(cr_num: float | None, bucket: str) -> bool:
    if bucket == "__all__":
        return True
    if cr_num is None:
        return False
    if bucket == "0_1":
        return 0.0 <= cr_num <= 1.0
    if bucket == "2_4":
        return 2.0 <= cr_num <= 4.0
    if bucket == "5_10":
        return 5.0 <= cr_num <= 10.0
    if bucket == "11_16":
        return 11.0 <= cr_num <= 16.0
    if bucket == "17_plus":
        return cr_num >= 17.0
    return True


def filter_system_creatures(
    entries: Sequence[SystemCreatureEntry],
    *,
    search: str = "",
    source_system: str = "__all__",
    source_book: str = "__all__",
    ally_type: str = "__all__",
    cr_bucket: str = "__all__",
    creature_type: str = "__all__",
    size: str = "__all__",
    monster_role: str = "__all__",
    ds_level: str = "__all__",
    ds_org: str = "__all__",
    ds_family: str = "__all__",
    dh_tier: str = "__all__",
    dh_subtype: str = "__all__",
    search_body: bool = False,
) -> list[SystemCreatureEntry]:
    q = (search or "").strip().lower()
    out: list[SystemCreatureEntry] = []
    for e in entries:
        if source_system != "__all__" and e.source_system != source_system:
            continue
        if source_book != "__all__" and e.source_book != source_book:
            continue
        if ally_type != "__all__" and e.ally_type.lower() != ally_type.lower():
            continue
        if cr_bucket != "__all__" and not _matches_cr_bucket(e.cr_numeric, cr_bucket):
            continue
        if creature_type != "__all__" and e.creature_type.lower() != creature_type.lower():
            continue
        if size != "__all__" and e.size.lower() != size.lower():
            continue
        if monster_role != "__all__":
            if monster_role == "legendary":
                if not e.legendary:
                    continue
            elif monster_role == "minion":
                if not e.monster_role.startswith("minion"):
                    continue
            elif e.monster_role != monster_role:
                continue
        if ds_level != "__all__":
            if e.ds_level is None or str(e.ds_level) != str(ds_level):
                continue
        if ds_org != "__all__" and e.ds_organization != ds_org.lower():
            continue
        if ds_family != "__all__" and e.ds_family.lower() != ds_family.lower():
            continue
        if dh_tier != "__all__":
            if e.dh_tier is None or str(e.dh_tier) != str(dh_tier):
                continue
        if dh_subtype != "__all__" and e.dh_subtype.lower() != dh_subtype.lower():
            continue
        if q:
            hay = f"{e.name} {e.summary} {e.creature_type} {e.source_book} {e.ds_family} {e.dh_subtype}".lower()
            if q not in hay:
                if not (search_body and q in (e.body_md or "").lower()):
                    continue
        out.append(e)
    return out


def sort_system_creatures(
    entries: Sequence[SystemCreatureEntry],
    sort_by: str = "name",
) -> list[SystemCreatureEntry]:
    items = list(entries)
    if sort_by == "cr_asc":
        items.sort(key=lambda e: (e.cr_numeric is None, e.cr_numeric if e.cr_numeric is not None else 9999.0, e.name.lower()))
    elif sort_by == "cr_desc":
        items.sort(key=lambda e: (e.cr_numeric is None, -(e.cr_numeric if e.cr_numeric is not None else -1.0), e.name.lower()))
    elif sort_by == "level_asc":
        items.sort(key=lambda e: (e.ds_level is None, e.ds_level if e.ds_level is not None else 999, e.name.lower()))
    elif sort_by == "tier_asc":
        items.sort(key=lambda e: (e.dh_tier is None, e.dh_tier if e.dh_tier is not None else 999, e.name.lower()))
    else:
        items.sort(key=lambda e: (e.name.lower(), e.source_book.lower()))
    return items


# ---------------------------------------------------------------------------
# Vehicles, Starships, Drones & Mounts Unified Listing
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SystemVehicleEntry:
    """Deduplicated Vehicle / Starship / Drone / Mount / Siege Weapon entry for `/library`."""

    key: str
    row_kind: Literal["ability", "item"]
    row_id: str
    name: str
    category: str
    source_system: str
    source_book: str
    value: str
    weight: str
    summary: str
    description: str
    stat_block_md: str
    owner_id: str | None = None


async def list_system_vehicles(
    session: AsyncSession,
    system_key: str,
    user: UserContext,
) -> list[SystemVehicleEntry]:
    """Return deduplicated Vehicles, Starships, Drones, Robots, Siege Weapons & Mounts for `system_key`."""
    styles = resolve_styles_for_key(system_key)
    by_key: dict[tuple[str, str, str], SystemVehicleEntry] = {}

    # 1. GlobalItem vehicles first (carry cost/weight + often stat_block_md)
    item_rows = await list_items(session, styles, owner_id=user.id)
    for row in item_rows:
        if classify_item_bucket(row) != "vehicle":
            continue
        info = extract_item_stat_block(row)
        dedup_k = (
            (row.name or "").strip().lower(),
            (row.source or "").strip().lower(),
            (row.reference or "").strip().lower(),
        )
        cat = (row.type or info.get("ally_type") or "Vehicle").strip()
        by_key[dedup_k] = SystemVehicleEntry(
            key=f"lib:item:{row.id}",
            row_kind="item",
            row_id=row.id,
            name=row.name,
            category=cat,
            source_system=row.source or "",
            source_book=(row.reference or "").strip(),
            value=(row.value or "").strip(),
            weight=(row.weight or "").strip(),
            summary=(info.get("summary") or "").strip(),
            description=(row.description or "").strip(),
            stat_block_md=(info.get("stat_block_md") or "").strip(),
            owner_id=row.owner_id,
        )

    # 2. GlobalAbility vehicles/drones/mounts — merge stat_block_md onto matching item or add standalone
    ability_rows = await list_abilities(session, styles, owner_id=user.id)
    for row in ability_rows:
        info = extract_ability_stat_block(row)
        at = info.get("ally_type")
        if at not in {"Vehicle", "Drone", "Mount"}:
            continue
        stat_md = (info.get("stat_block_md") or "").strip()
        dedup_k = (
            (row.name or "").strip().lower(),
            (row.source or "").strip().lower(),
            (row.reference or "").strip().lower(),
        )
        existing = by_key.get(dedup_k)
        if existing is not None:
            # Prefer the ability's rich stat block if the item lacked one or only had a synthesized stub
            if stat_md and (not existing.stat_block_md or "Notes & Modifications" in existing.stat_block_md):
                by_key[dedup_k] = SystemVehicleEntry(
                    key=f"lib:ability:{row.id}",
                    row_kind="ability",
                    row_id=row.id,
                    name=existing.name,
                    category=existing.category,
                    source_system=existing.source_system,
                    source_book=existing.source_book,
                    value=existing.value,
                    weight=existing.weight,
                    summary=existing.summary or (row.description or "").strip(),
                    description=existing.description or (row.description or "").strip(),
                    stat_block_md=stat_md,
                    owner_id=existing.owner_id,
                )
        else:
            by_key[dedup_k] = SystemVehicleEntry(
                key=f"lib:ability:{row.id}",
                row_kind="ability",
                row_id=row.id,
                name=row.name,
                category=str(at),
                source_system=row.source or "",
                source_book=(row.reference or "").strip(),
                value="",
                weight="",
                summary=(row.description or "").strip(),
                description=(row.description or "").strip(),
                stat_block_md=stat_md,
                owner_id=row.owner_id,
            )

    entries = list(by_key.values())
    entries.sort(key=lambda e: (e.name.lower(), e.source_book.lower()))
    return entries


# ---------------------------------------------------------------------------
# Non-Creature Catalog Filter & JSON-Safe Formatting Helpers
# ---------------------------------------------------------------------------


def filter_spells_for_browser(
    rows: Sequence[GlobalSpell],
    *,
    search: str = "",
    source_system: str = "__all__",
    book: str = "__all__",
    level: str = "__all__",
    spell_class: str = "__all__",
    school: str = "__all__",
    rarity: str = "all",
    concentration_only: bool = False,
    ritual_only: bool = False,
) -> list[GlobalSpell]:
    base = filter_spell_catalog_rows(
        rows,
        book=book,
        level=level,
        spell_class=spell_class,
        school=school,
        rarity=rarity,
    )
    q = (search or "").strip().lower()
    out: list[GlobalSpell] = []
    for r in base:
        if source_system != "__all__" and (r.source or "") != source_system:
            continue
        if concentration_only and not bool(r.concentration):
            continue
        if ritual_only and not bool(r.ritual):
            continue
        if q:
            hay = f"{r.name} {r.school or ''} {r.classes or ''} {r.description or ''} {r.reference or ''}".lower()
            if q not in hay:
                continue
        out.append(r)
    out.sort(
        key=lambda r: (
            int(normalize_spell_level(r.level)) if normalize_spell_level(r.level).isdigit() else 99,
            (r.name or "").lower(),
            (r.reference or "").lower(),
        )
    )
    return out


def filter_maneuvers(
    rows: Sequence[GlobalCombatManeuver],
    *,
    search: str = "",
    source_system: str = "__all__",
    source_book: str = "__all__",
    tradition: str = "__all__",
    tier: str = "__all__",
    activation: str = "__all__",
) -> list[GlobalCombatManeuver]:
    q = (search or "").strip().lower()
    out: list[GlobalCombatManeuver] = []
    for r in rows:
        if source_system != "__all__" and (r.source or "") != source_system:
            continue
        if source_book != "__all__" and (r.reference or "").strip() != source_book:
            continue
        if tradition != "__all__" and (r.tradition or "").strip().lower() != tradition.lower():
            continue
        if tier != "__all__" and str(r.tier or "").strip() != str(tier):
            continue
        if activation != "__all__" and (r.activation or "").strip().lower() != activation.lower():
            continue
        if q:
            hay = f"{r.name} {r.tradition or ''} {r.description or ''} {r.reference or ''}".lower()
            if q not in hay:
                continue
        out.append(r)
    out.sort(
        key=lambda r: (
            int(str(r.tier)) if str(r.tier or "").isdigit() else 99,
            (r.tradition or "").lower(),
            (r.name or "").lower(),
        )
    )
    return out


def filter_weapons(
    rows: Sequence[GlobalWeapon],
    *,
    search: str = "",
    source_system: str = "__all__",
    source_book: str = "__all__",
    weapon_type: str = "__all__",
    damage_type: str = "__all__",
) -> list[GlobalWeapon]:
    q = (search or "").strip().lower()
    out: list[GlobalWeapon] = []
    for r in rows:
        if source_system != "__all__" and (r.source or "") != source_system:
            continue
        if source_book != "__all__" and (r.reference or "").strip() != source_book:
            continue
        if weapon_type != "__all__" and (r.type or "").strip().lower() != weapon_type.lower():
            continue
        if damage_type != "__all__" and (r.damage_type or "").strip().lower() != damage_type.lower():
            continue
        if q:
            hay = f"{r.name} {r.type or ''} {r.damage or ''} {r.damage_type or ''} {r.notes or ''} {r.description or ''} {r.reference or ''}".lower()
            if q not in hay:
                continue
        out.append(r)
    return out


def filter_armor(
    rows: Sequence[GlobalArmor],
    *,
    search: str = "",
    source_system: str = "__all__",
    source_book: str = "__all__",
    armor_type: str = "__all__",
    shield_only: bool = False,
) -> list[GlobalArmor]:
    q = (search or "").strip().lower()
    out: list[GlobalArmor] = []
    for r in rows:
        if source_system != "__all__" and (r.source or "") != source_system:
            continue
        if source_book != "__all__" and (r.reference or "").strip() != source_book:
            continue
        if armor_type != "__all__" and (r.type or "").strip().lower() != armor_type.lower():
            continue
        if shield_only and not bool(r.is_shield):
            continue
        if q:
            hay = f"{r.name} {r.type or ''} {r.armor_class or ''} {r.notes or ''} {r.description or ''} {r.reference or ''}".lower()
            if q not in hay:
                continue
        out.append(r)
    return out


def filter_items_bucket(
    rows: Sequence[GlobalItem],
    bucket: ItemBucket,
    *,
    search: str = "",
    source_system: str = "__all__",
    source_book: str = "__all__",
    item_type: str = "__all__",
    rarity: str = "__all__",
    attunable_only: bool = False,
    consumable_only: bool = False,
    container_only: bool = False,
) -> list[GlobalItem]:
    q = (search or "").strip().lower()
    out: list[GlobalItem] = []
    for r in rows:
        if classify_item_bucket(r) != bucket:
            continue
        if source_system != "__all__" and (r.source or "") != source_system:
            continue
        if source_book != "__all__" and (r.reference or "").strip() != source_book:
            continue
        if item_type != "__all__" and (r.type or "").strip().lower() != item_type.lower():
            continue
        if rarity != "__all__" and extract_item_rarity(r).lower() != rarity.lower():
            continue
        if attunable_only and not bool(r.is_attunable):
            continue
        if consumable_only and not bool(r.is_consumable):
            continue
        if container_only and not bool(r.is_container):
            continue
        if q:
            hay = f"{r.name} {r.type or ''} {r.description or ''} {r.reference or ''}".lower()
            if q not in hay:
                continue
        out.append(r)
    return out


def filter_vehicles(
    entries: Sequence[SystemVehicleEntry],
    *,
    search: str = "",
    source_system: str = "__all__",
    source_book: str = "__all__",
    category: str = "__all__",
    stat_block_only: bool = False,
) -> list[SystemVehicleEntry]:
    q = (search or "").strip().lower()
    out: list[SystemVehicleEntry] = []
    for e in entries:
        if source_system != "__all__" and e.source_system != source_system:
            continue
        if source_book != "__all__" and e.source_book != source_book:
            continue
        if category != "__all__" and e.category.lower() != category.lower():
            continue
        if stat_block_only and not e.stat_block_md:
            continue
        if q:
            hay = f"{e.name} {e.category} {e.summary} {e.description} {e.source_book}".lower()
            if q not in hay:
                continue
        out.append(e)
    return out


def extract_character_option(row: GlobalAbility) -> dict | None:
    """Return structured Character Option metadata from a `GlobalAbility` row, if present.

    Character options (Ladders, Archetypes, General/Teamwork Feats, Epic Boons,
    Backgrounds) carry `features.option_kind` without `stat_block_md`, so they
    stay strictly isolated from the Bestiary, Allies, Vehicles, and Shadow Amps.
    """
    meta = _parse_json_dict(row.features)
    if not meta:
        return None
    opt_kind = str(meta.get("option_kind") or "").strip().lower()
    if not opt_kind:
        return None
    return {
        "option_kind": opt_kind,
        "option_category": str(meta.get("option_category") or opt_kind.title()).strip(),
        "requirement": str(meta.get("requirement") or "").strip(),
        "body_md": str(meta.get("body_md") or row.description or "").strip(),
    }


def extract_req_class(requirement: str) -> str:
    """Extract the leading class name from a requirement string like 'Warlock (Level 5+)' or 'Barbarian'."""
    s = (requirement or "").strip()
    if not s:
        return ""
    if "(" in s:
        s = s.split("(", 1)[0].strip()
    return s


def _matches_any_class(requirement: str, class_set: set[str]) -> bool:
    """Return True if `requirement` matches any class in `class_set` (case-insensitive)."""
    if not class_set:
        return True
    req_low = (requirement or "").strip().lower()
    if not req_low:
        return True
    base = extract_req_class(req_low).lower()
    return base in class_set or any(
        req_low == c or req_low.startswith(f"{c} ") or req_low.startswith(f"{c}(")
        for c in class_set
    )


def filter_character_options(
    rows: Sequence[GlobalAbility],
    *,
    search: str = "",
    source_system: str = "__all__",
    source_book: str = "__all__",
    option_kind: str = "__all__",
    option_category: str = "__all__",
    req_class: str = "__all__",
) -> list[tuple[GlobalAbility, dict]]:
    """Filter `GlobalAbility` character option rows (Heritages, Cultures, Backgrounds, Ladders, Archetypes, Feats, Features)."""
    q = (search or "").strip().lower()
    rc = (req_class or "__all__").strip().lower()
    kind_order = {
        "heritage": 0,
        "culture": 1,
        "background": 2,
        "ladder": 3,
        "archetype": 4,
        "feat": 5,
        "feature": 6,
    }
    um5_only_scope = (
        source_system == SheetStyle.UM5.value
        or (source_system == "__all__" and bool(rows) and all((r.source or "") == SheetStyle.UM5.value for r in rows))
    )
    out: list[tuple[GlobalAbility, dict]] = []
    for r in rows:
        info = extract_character_option(r)
        if info is None:
            continue
        if source_system != "__all__" and (r.source or "") != source_system:
            continue
        if source_book != "__all__" and (r.reference or "").strip() != source_book:
            continue
        if option_kind != "__all__" and info["option_kind"] != option_kind.lower():
            continue
        if option_category != "__all__" and info["option_category"].lower() != option_category.lower():
            continue
        if rc != "__all__":
            r_req = (info.get("requirement") or "").strip()
            if rc == "__agnostic__":
                if r_req or info["option_kind"] != "archetype":
                    continue
            elif r_req:
                if not _matches_any_class(r_req, {rc}):
                    continue
            elif um5_only_scope and info["option_kind"] == "archetype" and (r.source or "") == SheetStyle.UM5.value:
                # Ultramodern5 archetypes are class-agnostic and valid for any UM5 class
                pass
            else:
                continue
        if q:
            hay = (
                f"{r.name} {info['option_category']} {info['requirement']} "
                f"{r.description or ''} {info['body_md']} {r.reference or ''}"
            ).lower()
            if q not in hay:
                continue
        out.append((r, info))
    out.sort(
        key=lambda pair: (
            kind_order.get(pair[1]["option_kind"], 9),
            pair[1]["option_category"].lower(),
            (pair[0].name or "").lower(),
        )
    )
    return out


def filter_options_for_character(
    rows: Sequence[GlobalAbility],
    *,
    classes: Sequence[str] = (),
    archetypes: Sequence[str] = (),
    ancestry: str = "",
    culture: str = "",
    background: str = "",
    search: str = "",
    option_kind: str = "__all__",
    match_character: bool = True,
) -> tuple[list[tuple[GlobalAbility, dict]], list[str]]:
    """Filter catalog options with smart character-aware defaults (toggleable via `match_character`).

    Returns `(matched_pairs, active_filter_chips)`:
    - When `match_character=True`:
      - `feature` (Class Features): restricted to the character's class(es); classless features remain visible.
      - `archetype` (Archetypes/Subclasses): restricted to the character's class(es) while preserving
        class-agnostic archetypes (e.g. Ultramodern5). If the character already has an archetype set
        that matches catalog entries, narrows to that archetype.
      - `heritage` / `culture` / `background`: if the character's set value matches catalog entry(s),
        narrows to it; falls back to showing all if custom/unmatched.
      - `feat` / `ladder`: always unfiltered so players can browse all feats & ladders freely.
    - When `match_character=False`: no character-identity filtering (full catalog access).
    """
    all_pairs = filter_character_options(rows, search=search, option_kind=option_kind)
    if not match_character:
        return all_pairs, []

    char_classes = {c.strip().lower() for c in classes if (c or "").strip()}
    char_archetypes = {a.strip().lower() for a in archetypes if (a or "").strip()}
    anc_low = (ancestry or "").strip().lower()
    cult_low = (culture or "").strip().lower()
    bg_low = (background or "").strip().lower()

    # Pre-scan full unfiltered `rows` to know whether the character's heritage/culture/background/archetype
    # actually exist in this system's catalog (avoid hiding everything for custom/homebrew names)
    full_pairs = filter_character_options(rows)

    def _clean_opt_name(r_name: str, kind: str) -> str:
        s = (r_name or "").strip()
        if kind == "background":
            s = re.sub(r"\s*\(Background\)\s*$", "", s, flags=re.I).strip()
        elif kind == "archetype":
            s = _TRAILING_PAREN_RE.sub("", s).strip()
        return s.lower()

    has_matching_heritage = bool(anc_low) and any(
        inf["option_kind"] == "heritage" and (r.name or "").strip().lower() == anc_low
        for r, inf in full_pairs
    )
    has_matching_culture = bool(cult_low) and any(
        inf["option_kind"] == "culture" and (r.name or "").strip().lower() == cult_low
        for r, inf in full_pairs
    )
    has_matching_bg = bool(bg_low) and any(
        inf["option_kind"] == "background" and _clean_opt_name(r.name, "background") == bg_low
        for r, inf in full_pairs
    )
    has_matching_arch = bool(char_archetypes) and any(
        inf["option_kind"] == "archetype"
        and _matches_any_class(inf.get("requirement") or "", char_classes)
        and _clean_opt_name(r.name, "archetype") in char_archetypes
        for r, inf in full_pairs
    )

    chips: list[str] = []
    if char_classes and option_kind in {"__all__", "feature", "archetype"}:
        chips.append("Class: " + ", ".join(c.strip() for c in classes if (c or "").strip()))
    if has_matching_arch and option_kind in {"__all__", "archetype"}:
        chips.append("Archetype: " + ", ".join(a.strip() for a in archetypes if (a or "").strip()))
    if has_matching_heritage and option_kind in {"__all__", "heritage"}:
        chips.append(f"Heritage: {ancestry.strip()}")
    if has_matching_culture and option_kind in {"__all__", "culture"}:
        chips.append(f"Culture: {culture.strip()}")
    if has_matching_bg and option_kind in {"__all__", "background"}:
        chips.append(f"Background: {background.strip()}")

    filtered: list[tuple[GlobalAbility, dict]] = []
    for r, inf in all_pairs:
        k = inf["option_kind"]
        req = inf.get("requirement") or ""
        if k == "feature":
            if char_classes and req and not _matches_any_class(req, char_classes):
                continue
        elif k == "archetype":
            if char_classes and req and not _matches_any_class(req, char_classes):
                continue
            if has_matching_arch and _clean_opt_name(r.name, "archetype") not in char_archetypes:
                continue
        elif k == "heritage" and has_matching_heritage:
            rn = (r.name or "").strip().lower()
            is_paragon = inf["option_category"].lower() == "paragon gift"
            if rn != anc_low and not (is_paragon and anc_low in (inf.get("body_md") or "").lower()):
                continue
        elif k == "culture" and has_matching_culture:
            if (r.name or "").strip().lower() != cult_low:
                continue
        elif k == "background" and has_matching_bg:
            if _clean_opt_name(r.name, "background") != bg_low:
                continue
        filtered.append((r, inf))

    return filtered, chips


def filter_shadow_amps(
    rows: Sequence[GlobalAbility],
    *,
    search: str = "",
    amp_type: str = "__all__",
    rating: str = "__all__",
) -> list[tuple[GlobalAbility, dict]]:
    q = (search or "").strip().lower()
    out: list[tuple[GlobalAbility, dict]] = []
    for r in rows:
        info = extract_ability_stat_block(r)
        at = info.get("amp_type")
        if not at:
            continue
        if amp_type != "__all__" and str(at).lower() != amp_type.lower():
            continue
        if rating != "__all__" and str(info.get("rating", "")) != str(rating):
            continue
        if q:
            eff_txt = " ".join(str(x) for x in (info.get("effects") or []))
            hay = f"{r.name} {at} {r.description or ''} {eff_txt}".lower()
            if q not in hay:
                continue
        out.append((r, info))
    out.sort(key=lambda pair: (str(pair[1].get("amp_type") or "").lower(), (pair[0].name or "").lower()))
    return out


def filter_templates(
    templates: Sequence[dict],
    *,
    search: str = "",
    source_system: str = "__all__",
    category: str = "__all__",
) -> list[dict]:
    q = (search or "").strip().lower()
    out: list[dict] = []
    for t in templates:
        if source_system != "__all__" and t.get("source_system") != source_system:
            continue
        if category != "__all__" and str(t.get("category") or "").lower() != category.lower():
            continue
        if q:
            hay = f"{t.get('name', '')} {t.get('category', '')} {t.get('reference', '')} {t.get('body_md', '')}".lower()
            if q not in hay:
                continue
        out.append(t)
    return out


def filter_malice_sets(
    malice_sets: Sequence[dict],
    *,
    search: str = "",
) -> list[dict]:
    q = (search or "").strip().lower()
    if not q:
        return list(malice_sets)
    out: list[dict] = []
    for m in malice_sets:
        feat_txt = " ".join(
            f"{f.get('name', '')} {f.get('text', '') or f.get('effect', '')}"
            for f in (m.get("features") or [])
            if isinstance(f, dict)
        )
        hay = f"{m.get('name', '')} {m.get('monster_family', '')} {feat_txt}".lower()
        if q in hay:
            out.append(m)
    return out


# ---------------------------------------------------------------------------
# JSON-Safe Detail Formatters (never expose raw JSON blobs in the UI)
# ---------------------------------------------------------------------------


def format_weapon_detail_md(row: GlobalWeapon) -> str:
    """Build clean Markdown details for an expanded `GlobalWeapon` row."""
    lines: list[str] = []
    eff = _parse_json_dict(row.effects)
    if eff:
        bits = []
        if eff.get("trait"):
            bits.append(f"**Trait:** {eff['trait']}")
        if eff.get("burden"):
            bits.append(f"**Burden:** {eff['burden']}")
        if eff.get("range"):
            bits.append(f"**Range:** {eff['range']}")
        if eff.get("tier") is not None:
            bits.append(f"**Tier:** {eff['tier']}")
        if bits:
            lines.append(" · ".join(bits))
        if eff.get("feature"):
            lines.append(f"**Feature:** {eff['feature']}")
    elif row.effects and row.effects.strip():
        lines.append(f"**Effects:** {row.effects.strip()}")

    if row.notes and row.notes.strip():
        lines.append(f"**Properties / Notes:** {row.notes.strip()}")
    if row.description and row.description.strip():
        desc = row.description.strip()
        if not eff or desc != str(eff.get("feature") or "").strip():
            lines.append(desc)
    return "\n\n".join(lines)


def format_armor_detail_md(row: GlobalArmor) -> str:
    """Build clean Markdown details for an expanded `GlobalArmor` row."""
    lines: list[str] = []
    eff = _parse_json_dict(row.effects)
    if eff:
        bits = []
        if eff.get("base_major") is not None and eff.get("base_severe") is not None:
            bits.append(f"**Thresholds:** {eff['base_major']} / {eff['base_severe']}")
        if eff.get("base_armor_score") is not None:
            bits.append(f"**Base Armor Score:** {eff['base_armor_score']}")
        if eff.get("tier") is not None:
            bits.append(f"**Tier:** {eff['tier']}")
        if bits:
            lines.append(" · ".join(bits))
        if eff.get("feature"):
            lines.append(f"**Feature:** {eff['feature']}")
    elif row.effects and row.effects.strip():
        lines.append(f"**Effects:** {row.effects.strip()}")

    meta_bits = []
    if row.strength_requirement and row.strength_requirement.strip().lower() not in {"", "none", "-", "—"}:
        meta_bits.append(f"**Strength Req:** {row.strength_requirement}")
    if row.disadvantage_on_stealth and row.disadvantage_on_stealth.strip().lower() not in {"", "none", "no", "false", "-", "—"}:
        meta_bits.append(f"**Stealth:** {row.disadvantage_on_stealth}")
    if meta_bits:
        lines.append(" · ".join(meta_bits))

    if row.notes and row.notes.strip():
        lines.append(f"**Properties / Notes:** {row.notes.strip()}")
    if row.description and row.description.strip():
        desc = row.description.strip()
        if not eff or desc != str(eff.get("feature") or "").strip():
            lines.append(desc)
    return "\n\n".join(lines)


def format_item_detail_md(row: GlobalItem) -> str:
    """Build clean Markdown details for an expanded `GlobalItem` row."""
    lines: list[str] = []
    info = extract_item_stat_block(row)
    summary = (info.get("summary") or "").strip()
    desc = (row.description or "").strip()
    if summary and summary != desc:
        lines.append(summary)
    if desc:
        lines.append(desc)
    return "\n\n".join(lines)


async def load_reference_bundle(
    session: AsyncSession,
    system_key: str,
    user: UserContext,
) -> dict[str, list]:
    """Load Classes, Destinies, Skills, and Attributes for `system_key`."""
    styles = resolve_styles_for_key(system_key)
    return {
        "classes": list(await list_classes(session, styles, owner_id=user.id)),
        "destinies": list(await list_destinies(session, styles, owner_id=user.id)),
        "skills": list(await list_skills(session, styles, owner_id=user.id)),
        "attributes": list(await list_attributes(session, styles, owner_id=user.id)),
    }


def system_badge_text(source_system: str) -> str:
    return short_label_for_style(source_system)


_TRAILING_PAREN_RE = re.compile(r"\s*\([^)]+\)\s*$")


async def load_character_editor_options(
    session: AsyncSession,
    style: SheetStyle,
    owner_id: str | None = None,
) -> dict:
    """Return catalog suggestion lists for the Character Create / Edit modal.

    Keys returned:
    - `heritages`: sorted unique Heritage / Species / Race / Origin / Genome names
      (excludes A5e/Voidrunner Paragon Gifts, which are level-10 abilities).
    - `cultures`: sorted unique Culture names.
    - `backgrounds`: sorted unique Background names (with disambiguating `(Background)` suffix stripped).
    - `archetypes_by_class`: mapping of lowercase class name -> sorted clean archetype/subclass names,
      plus `"__any__"` for class-agnostic archetypes (e.g. Ultramodern5 Martial Manual).
    """
    rows = await list_abilities(session, style, owner_id=owner_id)
    heritages: set[str] = set()
    cultures: set[str] = set()
    backgrounds: set[str] = set()
    arch_by_class: dict[str, set[str]] = {}

    for r in rows:
        info = extract_character_option(r)
        if info is None:
            continue
        kind = info["option_kind"]
        cat = info["option_category"]
        raw_name = (r.name or "").strip()
        if not raw_name:
            continue

        if kind == "heritage":
            if cat.lower() == "paragon gift":
                continue
            heritages.add(raw_name)
        elif kind == "culture":
            cultures.add(raw_name)
        elif kind == "background":
            clean_bg = re.sub(r"\s*\(Background\)\s*$", "", raw_name, flags=re.I).strip()
            backgrounds.add(clean_bg or raw_name)
        elif kind == "archetype":
            if cat.lower() == "prestige class":
                continue
            req = (info.get("requirement") or "").strip()
            clean_arch = _TRAILING_PAREN_RE.sub("", raw_name).strip() if req else raw_name
            if req:
                arch_by_class.setdefault(req.lower(), set()).add(clean_arch or raw_name)
            else:
                arch_by_class.setdefault("__any__", set()).add(clean_arch or raw_name)

    return {
        "heritages": sorted(heritages, key=str.lower),
        "cultures": sorted(cultures, key=str.lower),
        "backgrounds": sorted(backgrounds, key=str.lower),
        "archetypes_by_class": {k: sorted(v, key=str.lower) for k, v in arch_by_class.items()},
    }
