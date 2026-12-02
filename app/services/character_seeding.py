"""
AI Helper Docstring
Purpose: Build the initial `character_data` blob for a freshly created character — class entries, saves/skills proficiencies derived from primary ability, prof bonus, and a default Character schema instance. Per-`SheetStyle` quirks live here (Shadowdark drops prof bonus, etc.).
Interactions:
- `app.models.char_sheet.GlobalClass`: hydrates `CharacterClassEntry` rows from the global lookup table (filtered by style, with custom `owner_id` rows visible to the owner).
- `app.schemas.char_sheet_specific.Character` / `CharacterClassEntry`: the schema this module emits.
- `app.services.character_service.create_character`: primary caller.
- `app.ui.pages.character_sheet`: also imports the `_seed_*` underscore aliases to re-seed after a class change; rename pending.
"""

"""Character seeding: per-rule-system defaults for fresh characters.

Public surface:
- `seed_classes_from_db` — hydrate `CharacterClassEntry` rows from `GlobalClass`
- `prof_bonus_for` — 5e proficiency-bonus table (Shadowdark → 0)
- `seed_saves_from_primary` / `seed_profs_from_primary` — multiclass rules
- `build_blank_character_data` — assemble the initial `character_data` blob

The leading-underscore aliases (`_seed_classes_from_db`, `_aggregate_saves`,
`_aggregate_proficiencies`) are kept for `app/ui/pages/character_sheet.py`
which still reaches into the seeding internals to reseed after a
class change. A future cleanup can rename those import sites.
"""

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.char_sheet import GlobalClass
from app.schemas.char_sheet_global import SheetStyle
from app.schemas.char_sheet_specific import CharacterClassEntry
from app.user_context import UserContext


_ATTR_ALIAS = {
    "strength": "STR", "str": "STR",
    "dexterity": "DEX", "dex": "DEX",
    "constitution": "CON", "con": "CON",
    "intelligence": "INT", "int": "INT",
    "wisdom": "WIS", "wis": "WIS",
    "charisma": "CHA", "cha": "CHA",
    "vigor": "VIG", "vig": "VIG",  # Ultramodern5 optional 7th attribute
    # Carbon 2185 attributes & named saving throws
    "technology": "TEC", "tec": "TEC",
    "people": "PEO", "peo": "PEO",
    "fortitude": "CON",
    "reflex": "DEX",
    "mind": "INT",
}


def _parse_saving_throws(raw: str | None) -> list[str]:
    """Parse a GlobalClass.saving_throws string into a list of attribute short codes.

    Accepts formats like "Strength, Constitution" or "STR, CON". "-" or blank means none.
    Unknown tokens are dropped rather than crashing ingest-driven data.
    """
    if not raw or raw.strip() in {"-", ""}:
        return []
    out: list[str] = []
    for tok in raw.split(","):
        key = tok.strip().lower()
        code = _ATTR_ALIAS.get(key)
        if code and code not in out:
            out.append(code)
    return out


def _parse_proficiencies(raw: str | None) -> dict[str, list[str]]:
    """Parse a GlobalClass.proficiencies CSV-ish string into {"weapon": [...], "armor": [...]}.

    Heuristic: tokens containing "armor" or "shield" go to armor, everything else to weapon.
    """
    result: dict[str, list[str]] = {"weapon": [], "armor": []}
    if not raw or raw.strip() in {"-", ""}:
        return result
    for tok in raw.split(","):
        name = tok.strip()
        if not name:
            continue
        low = name.lower()
        bucket = "armor" if ("armor" in low or "shield" in low or "helmet" in low) else "weapon"
        if name not in result[bucket]:
            result[bucket].append(name)
    return result


async def seed_classes_from_db(
    session: AsyncSession,
    style: SheetStyle,
    owner_id: str,
    entries: list[CharacterClassEntry],
) -> list[CharacterClassEntry]:
    """Look up each entry's class in GlobalClass and fill in hit_dice, saving_throw_grants,
    and proficiency_grants (unless the caller already supplied them)."""
    seeded: list[CharacterClassEntry] = []
    for entry in entries:
        stmt = select(GlobalClass).where(
            GlobalClass.name == entry.name,
            GlobalClass.source == style.value,
        ).where(
            or_(GlobalClass.owner_id.is_(None), GlobalClass.owner_id == owner_id)
        ).limit(1)
        row = (await session.execute(stmt)).scalars().first()

        data = entry.model_dump()
        if row is not None:
            if not data.get("hit_dice"):
                data["hit_dice"] = row.hit_dice
            if not data.get("saving_throw_grants"):
                data["saving_throw_grants"] = _parse_saving_throws(row.saving_throws)
            if not data.get("proficiency_grants"):
                data["proficiency_grants"] = _parse_proficiencies(row.proficiencies)
        # Always seed hit-dice current/max from level if not provided
        if data.get("hit_dice_current") is None:
            data["hit_dice_current"] = data["level"]
        if data.get("hit_dice_max") is None:
            data["hit_dice_max"] = data["level"]
        seeded.append(CharacterClassEntry(**data))
    return seeded


def prof_bonus_for(total_level: int, style: SheetStyle) -> int:
    """Standard 5e table: L1-4=2, L5-8=3, L9-12=4, L13-16=5, L17-20=6.

    Shadowdark doesn't use proficiency bonus — always 0.
    Carbon 2185 (levels 1–10) uses L1-4=+2, L5-7=+3, L8-10=+4.
    """
    if style == SheetStyle.SHADOWDARK:
        return 0
    if style == SheetStyle.CARBON:
        lvl = max(1, total_level)
        if lvl <= 4:
            return 2
        if lvl <= 7:
            return 3
        return 4
    return 2 + max(0, (max(1, total_level) - 1) // 4)


def seed_saves_from_primary(classes: list[CharacterClassEntry],
                            include_vigor: bool = False,
                            style: SheetStyle | None = None) -> list[dict]:
    """5e multiclass rule: only the FIRST class grants save proficiencies.
    Returns a full save list with proficiency=2 on granted attrs.

    `include_vigor` appends a 7th VIG save (Ultramodern5 optional Vigor
    attribute). Callers pass the character's `vigor_enabled` here so the save
    list stays in sync every time it is rebuilt — otherwise the Vigor save
    would be silently dropped on the next identity/ability edit.
    Carbon 2185 uses only 3 saving throws: Fortitude (CON), Reflex (DEX), Mind (INT).
    """
    granted: set[str] = set(classes[0].saving_throw_grants) if classes else set()
    if style == SheetStyle.CARBON:
        attrs = ["CON", "DEX", "INT"]
    else:
        attrs = ["STR", "DEX", "CON", "INT", "WIS", "CHA"]
        if include_vigor:
            attrs.append("VIG")
    return [
        {"attribute": attr, "proficiency": 2 if attr in granted else 0, "misc": 0}
        for attr in attrs
    ]


def classes_require_vigor(classes: list[CharacterClassEntry]) -> bool:
    """True if any class grants a Vigor (VIG) save — e.g. the Ultramodern5 Magus.

    Such a class is a Vigor caster, so Vigor must be force-enabled on the
    character regardless of the create/edit toggle. Data-driven (reads the
    parsed save grants) rather than matching class names.
    """
    return any("VIG" in (c.saving_throw_grants or []) for c in classes)


def seed_profs_from_primary(classes: list[CharacterClassEntry]) -> dict[str, list[str]]:
    """5e multiclass rule: only the FIRST class grants weapon/armor proficiencies.
    Returns `{"weapon": [...], "armor": [...]}` (empty lists when no classes).
    """
    if not classes:
        return {"weapon": [], "armor": []}
    grants = classes[0].proficiency_grants or {}
    return {
        "weapon": list(grants.get("weapon", [])),
        "armor": list(grants.get("armor", [])),
    }


def default_money(style: SheetStyle) -> dict[str, int]:
    if style == SheetStyle.SHADOWDARK:
        return {"GP": 0}
    if style == SheetStyle.UM5:
        # Ultramodern5 uses a modern dollar economy, not fantasy coinage.
        return {"$": 0}
    if style == SheetStyle.VOIDRUNNER:
        # Voidrunner's galaxy runs on credits ('cr'), not fantasy coinage.
        return {"cr": 0}
    if style == SheetStyle.GENEFUNK:
        # GeneFunk 2090 uses Satoshi ('シ'), 1/100,000,000th of a bitcoin.
        return {"シ": 0}
    if style == SheetStyle.CARBON:
        # Carbon 2185 uses Wonlongs ('₩').
        return {"₩": 0}
    return {"CP": 0, "SP": 0, "EP": 0, "GP": 0, "PP": 0}


# Back-compat aliases — `app/ui/pages/character_sheet.py` still imports these
# names via a function-scope import to reseed after a class change. Renaming
# the call site is a separate cleanup; keep the aliases here so the public
# move from `character_service` to `character_seeding` doesn't break that page.
_seed_classes_from_db = seed_classes_from_db
_aggregate_saves = seed_saves_from_primary
_aggregate_proficiencies = seed_profs_from_primary


async def build_blank_character_data(
    session: AsyncSession,
    name: str,
    style: SheetStyle,
    owner: UserContext,
    seeded_classes: list[CharacterClassEntry],
    ancestry: str,
    culture: str | None,
    background: str,
    vigor_enabled: bool = False,
    weapon_mastery_enabled: bool = False,
) -> dict:
    """Construct the initial `character_data` blob for a fresh character.

    Pre-condition: `seeded_classes` must already have hit_dice / save grants
    / proficiency grants populated (call `seed_classes_from_db` first).

    `vigor_enabled` opts the character into the Ultramodern5 Vigor attribute:
    a VIG save and any Vigor-keyed skills are seeded only when it is True
    ("don't populate unless enabled"). A Vigor-caster class (e.g. the Magus)
    force-enables it regardless.
    """
    vigor_enabled = vigor_enabled or classes_require_vigor(seeded_classes)
    saving_throws = seed_saves_from_primary(seeded_classes, include_vigor=vigor_enabled, style=style)
    prof_aggregate = seed_profs_from_primary(seeded_classes)
    total_level = sum(c.level for c in seeded_classes)

    # Seed attribute score entries from the style's GlobalAttribute aliases.
    # The schema fixes the six score fields (str_score/dex_score/...), but we
    # pull the alias set from the DB to: (a) verify ingest has populated the
    # style's attributes, and (b) stay extensible if a future style registers a
    # seventh attribute. If the DB is unpopulated we fall back to the canonical
    # six so character creation never hard-fails.
    from app.services.global_items_service import list_attributes, list_skills
    attr_rows = await list_attributes(session, style, owner_id=owner.id)

    # Seed the full skill list for this style so the character starts with
    # every standard skill at proficiency=0. The "Add Skill" UI is reserved
    # for custom / DM-added entries. Shadowdark has no skill system.
    skills_seed: list[dict] = []
    if style != SheetStyle.SHADOWDARK:
        skill_rows = await list_skills(session, style, owner_id=owner.id)
        for s in skill_rows:
            attr = _ATTR_ALIAS.get((s.attribute or "").strip().lower(), (s.attribute or "STR").strip().upper())
            # Vigor-keyed skills only seed when the character opts into Vigor.
            if attr == "VIG" and not vigor_enabled:
                continue
            skills_seed.append({
                "name": s.name,
                "attribute": attr,
                "proficiency": 0,
                "misc": 0,
                "example_uses": s.example_uses,
            })
    _ALIAS_TO_FIELD = {
        "STR": "str_score", "DEX": "dex_score", "CON": "con_score",
        "INT": "int_score", "WIS": "wis_score", "CHA": "cha_score",
        "VIG": "vig_score",
        "TEC": "tec_score", "PEO": "peo_score",
    }
    aliases = [r.alias for r in attr_rows if r.alias in _ALIAS_TO_FIELD] or list(_ALIAS_TO_FIELD.keys())
    score_defaults = {
        _ALIAS_TO_FIELD[a]: {"base": 10, "racial": 0, "level": 0, "misc": 0}
        for a in aliases
    }
    # Starting HP: first class's hit die face at level 1 (no CON mod known yet).
    first_hit_die = seeded_classes[0].hit_dice or "d8"
    try:
        hp_default = int(first_hit_die.lstrip("dD"))
    except ValueError:
        hp_default = 10
    classes_json = [c.model_dump() for c in seeded_classes]

    return {
        "name": name,
        "style": style.value,
        "owner_id": owner.id,
        "race": {"ancestry": ancestry, "culture": culture, "lineage": None},
        "background": background,
        "destiny": {"name": "Survive"},
        "prof_bonus": prof_bonus_for(total_level, style),
        "ac": {"base": 10, "misc": 0},
        "initiative": {"base": 0, "misc": 0},
        "conditions": [],
        "inspiration": False if style == SheetStyle.SHADOWDARK else True,
        "speed": 9 if style == SheetStyle.GENEFUNK else 30,
        "size": "Medium",
        "proficiency": {
            "weapon": prof_aggregate["weapon"],
            "armor": prof_aggregate["armor"],
            "language": [],
            "instrument": [],
            "tool": [],
            "game": [],
        },
        "experience_points": 0,
        "classes": classes_json,
        "character_class": classes_json[0]["name"],
        "level": total_level,
        "hp_current": hp_default,
        "hp_max": hp_default,
        "hp_temp": 0,
        "exhaustion": 0,
        "strife": 0,
        "vigor_enabled": vigor_enabled,
        "weapon_mastery_enabled": weapon_mastery_enabled,
        **score_defaults,
        "saving_throws": saving_throws,
        "skills": skills_seed,
        "abilities": [],
        "actions": [],
        "inventory": [],
        "currency": default_money(style),
    }


# Canonical 14 skills in Shadowrun: Anarchy 2.0 (category, default attr, alt attrs).
SRA2_DEFAULT_SKILLS: list[dict[str, object]] = [
    {"name": "Athletics", "category": "General", "attribute": "STR", "alt_attributes": ["AGI"]},
    {"name": "Perception", "category": "General", "attribute": "LOG", "alt_attributes": []},
    {"name": "Piloting", "category": "General", "attribute": "AGI", "alt_attributes": []},
    {"name": "Stealth", "category": "General", "attribute": "AGI", "alt_attributes": ["LOG"]},
    {"name": "Survival", "category": "General", "attribute": "LOG", "alt_attributes": ["CHA", "WIL"]},
    {"name": "Close Combat", "category": "Fighting", "attribute": "AGI", "alt_attributes": ["WIL"]},
    {"name": "Ranged Weapons", "category": "Fighting", "attribute": "AGI", "alt_attributes": []},
    {"name": "Cracking", "category": "Technical", "attribute": "LOG", "alt_attributes": ["WIL"]},
    {"name": "Electronics", "category": "Technical", "attribute": "LOG", "alt_attributes": []},
    {"name": "Engineering", "category": "Technical", "attribute": "LOG", "alt_attributes": []},
    {"name": "Influence", "category": "Social", "attribute": "CHA", "alt_attributes": []},
    {"name": "Network", "category": "Social", "attribute": "CHA", "alt_attributes": []},
    {"name": "Conjuring", "category": "Magic", "attribute": "LOG", "alt_attributes": ["CHA"]},
    {"name": "Sorcery", "category": "Magic", "attribute": "WIL", "alt_attributes": []},
]


async def build_blank_anarchy_character_data(
    session: AsyncSession,
    name: str,
    owner: UserContext,
    metatype: str = "Human",
    keywords: list[str] | None = None,
) -> dict:
    """Construct the initial `character_data` blob for a Shadowrun: Anarchy 2.0 runner."""
    from app.schemas.shadowrun_anarchy import METATYPE_RULES, Metatype
    from app.services.global_items_service import list_skills

    try:
        meta_enum = Metatype(metatype)
    except ValueError:
        meta_enum = Metatype.HUMAN

    meta_info = METATYPE_RULES[meta_enum]
    edge_base = int(meta_info["edge_base"])

    # Normalize to exactly 5 keyword slots (defaulting slot 0 to the metatype if blank).
    kw_list = [str(k).strip() for k in (keywords or [])][:5]
    while len(kw_list) < 5:
        kw_list.append("")
    if not kw_list[0]:
        kw_list[0] = meta_enum.value

    # Pull example_uses from ingested GlobalSkill rows when present; fall back to
    # the canonical 14-skill list so creation never fails on an unseeded DB.
    skill_rows = await list_skills(session, SheetStyle.SHADOWRUN_ANARCHY_2, owner_id=owner.id)
    by_name = {s.name.strip().lower(): s for s in skill_rows}
    skills_seed: list[dict] = []
    for base in SRA2_DEFAULT_SKILLS:
        row = by_name.get(str(base["name"]).lower())
        skills_seed.append({
            "name": base["name"],
            "category": base["category"],
            "rating": 0,
            "attribute": base["attribute"],
            "alt_attributes": list(base["alt_attributes"]),
            "specializations": [],
            "example_uses": row.example_uses if row is not None else None,
        })

    return {
        "name": name,
        "style": SheetStyle.SHADOWRUN_ANARCHY_2.value,
        "owner_id": owner.id,
        "metatype": meta_enum.value,
        "strength": 2,
        "agility": 2,
        "willpower": 2,
        "logic": 2,
        "charisma": 2,
        "edge_current": edge_base,
        "edge_base": edge_base,
        "keywords": kw_list,
        "dispositions": ["", "", "", ""],
        "cues": ["", "", "", ""],
        "knowledge_skills": [],
        "skills": skills_seed,
        "shadow_amps": [],
        "weapons": [
            {
                "name": "Unarmed",
                "weapon_type": "Unarmed",
                "dv": "STR",
                "range_close": "OK",
                "range_short": "—",
                "range_medium": "—",
                "range_long": "—",
                "skill": "Close Combat",
                "specialization": "unarmed",
                "notes": "",
                "is_custom": False,
            }
        ],
        "spells": [],
        "armor": [],
        "equipment": [],
        "wounds": {
            "light": [False, False],
            "serious": [False],
            "incapacitated": False,
            "stim_patch_active": False,
        },
        "nuyen": 0,
        "bio": "",
    }


def vigor_class_names_from(class_rows) -> set[str]:
    """Return class names whose saving-throw grants include Vigor (``VIG``)."""
    return {c.name for c in class_rows if "VIG" in _parse_saving_throws(c.saving_throws)}


def normalize_attr_alias(attr: str | None) -> str:
    """Normalize an attribute name or alias (e.g. ``'Vigor'`` -> ``'VIG'``)."""
    return _ATTR_ALIAS.get((attr or "").strip().lower(), (attr or "").strip().upper())
