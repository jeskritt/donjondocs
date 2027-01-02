"""
AI Helper Docstring
Purpose: Build the initial `character_data` blob for a freshly created character — class entries, saves/skills proficiencies derived from primary ability, prof bonus, and a default Character schema instance. Per-`SheetStyle` quirks live here (Shadowdark drops prof bonus, etc.).
Interactions:
- `app.models.char_sheet.GlobalClass`: hydrates `CharacterClassEntry` rows from the global lookup table (filtered by style, with custom `owner_id` rows visible to the owner).
- `app.schemas.char_sheet_specific.Character` / `CharacterClassEntry`: the schema this module emits.
- `app.services.character_service.create_character`: primary caller.
"""

"""Character seeding: per-rule-system defaults for fresh characters.

Public surface:
- `seed_classes_from_db` — hydrate `CharacterClassEntry` rows from `GlobalClass`
- `prof_bonus_for` — 5e proficiency-bonus table (Shadowdark → 0)
- `seed_saves_from_primary` / `seed_profs_from_primary` — multiclass rules
- `build_blank_character_data` — assemble the initial `character_data` blob
"""

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.char_sheet import GlobalClass
from app.rule_systems import SheetStyle, system_spec_for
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
    return dict(system_spec_for(style).default_currency)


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
        "speed": system_spec_for(style).default_speed,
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


def modifier_from_kit_card(kit_card) -> dict:
    """Convert a Draw Steel `GlobalCard(card_type='kit')` row into a `DrawSteelModifier` dict."""
    import uuid
    meta = dict(kit_card.meta or {})
    return {
        "id": str(uuid.uuid4()),
        "name": kit_card.title,
        "modifier_kind": "Kit",
        "weapon_implement": str(meta.get("equipment_text") or ""),
        "armor": str(meta.get("kit_type") or ""),
        "stamina_bonus": 0,
        "stamina_per_echelon": int(meta.get("stamina_bonus") or 0),
        "recoveries_bonus": 0,
        "recovery_value_bonus": 0,
        "speed_bonus": int(meta.get("speed_bonus") or 0),
        "stability_bonus": int(meta.get("stability_bonus") or 0),
        "disengage_bonus": int(meta.get("disengage_bonus") or 0),
        "melee_damage_bonus": str(meta.get("melee_damage_bonus") or ""),
        "ranged_damage_bonus": str(meta.get("ranged_damage_bonus") or ""),
        "melee_distance_bonus": int(meta.get("melee_distance_bonus") or 0),
        "ranged_distance_bonus": int(meta.get("ranged_distance_bonus") or 0),
        "ranged_ally_distance_bonus": int(meta.get("ranged_ally_distance_bonus") or 0),
        "area_bonus": int(meta.get("area_bonus") or 0),
        "card_note": "",
        "card_note_scope": "none",
        "benefits_md": kit_card.body_md or "",
        "active": True,
    }


async def build_blank_draw_steel_character_data(
    session: AsyncSession,
    name: str,
    owner: UserContext,
    *,
    hero_class: str = "Censor",
    subclass: str = "",
    ancestry: str = "Human",
    career: str = "",
    level: int = 1,
    kit_name: str | None = None,
    second_kit_name: str | None = None,
) -> tuple[dict, list[dict]]:
    """Construct the initial `character_data` dict and starter `CharacterCard` payloads
    for a fresh Draw Steel hero.

    Auto-seeds class Stamina (`starting + (level - 1) * per_level`), max Recoveries,
    Heroic Resource name, default characteristics, ancestry Size & Speed, optional Kit
    modifier, and pinned starter cards (Melee/Ranged Free Strikes + chosen Kit's
    Signature Ability when present in `global_cards`).
    """
    from app.builders.draw_steel import echelon_for_level
    from app.models.cards import GlobalCard
    from app.schemas.draw_steel import DRAW_STEEL_ANCESTRY_DEFAULTS, DRAW_STEEL_CLASS_DEFAULTS

    lvl = max(1, min(10, int(level or 1)))
    cls_key = (hero_class or "Censor").strip()
    cls_defaults = DRAW_STEEL_CLASS_DEFAULTS.get(cls_key, DRAW_STEEL_CLASS_DEFAULTS["Censor"])
    anc_key = (ancestry or "Human").strip()
    anc_defaults = DRAW_STEEL_ANCESTRY_DEFAULTS.get(anc_key, {"size": "1M", "speed": 5, "stability": 0})

    start_stam = int(cls_defaults["starting_stamina"])
    per_lvl = int(cls_defaults["stamina_per_level"])
    base_stamina_max = start_stam + (lvl - 1) * per_lvl
    recoveries_max = int(cls_defaults["recoveries"])
    scores = dict(cls_defaults["default_scores"])

    modifiers: list[dict] = []
    kit_sig_titles: list[str] = []
    requested_kits: list[str] = []
    for kname in (kit_name, second_kit_name):
        cleaned = (kname or "").strip()
        if cleaned and cleaned not in requested_kits:
            requested_kits.append(cleaned)

    for kname in requested_kits:
        kit_row = (
            await session.execute(
                select(GlobalCard)
                .where(
                    GlobalCard.source == SheetStyle.DRAW_STEEL.value,
                    GlobalCard.card_type == "kit",
                    GlobalCard.title == kname,
                )
                .where(or_(GlobalCard.owner_id.is_(None), GlobalCard.owner_id == owner.id, GlobalCard.is_public.is_(True)))
                .limit(1)
            )
        ).scalars().first()
        if kit_row is not None:
            modifiers.append(modifier_from_kit_card(kit_row))
            sig = str((kit_row.meta or {}).get("signature_ability_title") or "").strip()
            if sig and sig not in kit_sig_titles:
                kit_sig_titles.append(sig)

    ech = echelon_for_level(lvl)
    kit_stam_bonus = max((int(m.get("stamina_per_echelon") or 0) for m in modifiers), default=0) * ech
    starting_current_stamina = base_stamina_max + kit_stam_bonus

    char_data = {
        "name": name,
        "style": SheetStyle.DRAW_STEEL.value,
        "owner_id": owner.id,
        "ancestry": anc_key,
        "size": str(anc_defaults["size"]),
        "hero_class": cls_key,
        "subclass": (subclass or "").strip(),
        "level": lvl,
        "xp": 0,
        "victories": 0,
        "wealth": 1,
        "renown": 0,
        "hero_tokens": 0,
        "might": int(scores.get("might", 0)),
        "agility": int(scores.get("agility", 0)),
        "reason": int(scores.get("reason", 0)),
        "intuition": int(scores.get("intuition", 0)),
        "presence": int(scores.get("presence", 0)),
        "potency_characteristic": str(cls_defaults.get("potency_attr", "")),
        "stamina_current": starting_current_stamina,
        "stamina_max": base_stamina_max,
        "stamina_temp": 0,
        "recoveries_current": recoveries_max,
        "recoveries_max": recoveries_max,
        "recovery_value_override": None,
        "heroic_resource_name": str(cls_defaults["heroic_resource"]),
        "heroic_resource_current": 0,
        "surges": 0,
        "base_speed": int(anc_defaults["speed"]),
        "base_stability": int(anc_defaults["stability"]),
        "base_disengage": 1,
        "immunities": [],
        "weaknesses": [],
        "conditions": [],
        "modifiers": modifiers,
        "skills": [],
        "skill_notes": {},
        "culture_environment": "",
        "culture_organization": "",
        "culture_upbringing": "",
        "languages": ["Caelian"],
        "career": (career or "").strip(),
        "career_benefit": "",
        "career_inciting_incident": "",
        "complication_name": "",
        "complication_benefit": "",
        "complication_drawback": "",
        "projects": [],
        "gear_notes_md": "",
        "biography_md": "",
    }

    # Build starter pinned cards (Melee Free Strike, Ranged Free Strike, and chosen Kit Signature Abilities).
    starter_cards: list[dict] = []
    wanted_titles = ["Melee Free Strike", "Ranged Free Strike"] + kit_sig_titles

    found_rows = (
        await session.execute(
            select(GlobalCard)
            .where(
                GlobalCard.source == SheetStyle.DRAW_STEEL.value,
                GlobalCard.card_type == "ability",
                GlobalCard.title.in_(wanted_titles),
            )
            .where(or_(GlobalCard.owner_id.is_(None), GlobalCard.owner_id == owner.id, GlobalCard.is_public.is_(True)))
        )
    ).scalars().all()
    by_title = {r.title: r for r in found_rows}

    for idx, title in enumerate(wanted_titles):
        row = by_title.get(title)
        if row is not None:
            starter_cards.append(
                {
                    "source_card_id": row.id,
                    "card_type": row.card_type,
                    "subtype": row.subtype,
                    "category": row.category,
                    "title": row.title,
                    "level": row.level,
                    "cost": row.cost,
                    "tags": list(row.tags or []),
                    "meta": dict(row.meta or {}),
                    "body_md": row.body_md,
                    "zone": "pinned",
                    "is_custom": False,
                    "sort_order": idx,
                }
            )
        elif title == "Melee Free Strike":
            starter_cards.append(
                {
                    "card_type": "ability",
                    "subtype": "Main Action",
                    "category": "Common",
                    "title": "Melee Free Strike",
                    "level": 1,
                    "cost": "Free Strike",
                    "tags": ["Charge", "Melee", "Strike", "Weapon"],
                    "meta": {
                        "ability_kind": "Free Strike",
                        "action_type": "Main Action",
                        "distance": "Melee 1",
                        "target": "One creature or object",
                        "power_roll": "Power Roll + Might or Agility",
                        "tier1": "2 + M or A damage",
                        "tier2": "5 + M or A damage",
                        "tier3": "7 + M or A damage",
                    },
                    "body_md": "",
                    "zone": "pinned",
                    "is_custom": False,
                    "sort_order": idx,
                }
            )
        elif title == "Ranged Free Strike":
            starter_cards.append(
                {
                    "card_type": "ability",
                    "subtype": "Main Action",
                    "category": "Common",
                    "title": "Ranged Free Strike",
                    "level": 1,
                    "cost": "Free Strike",
                    "tags": ["Ranged", "Strike", "Weapon"],
                    "meta": {
                        "ability_kind": "Free Strike",
                        "action_type": "Main Action",
                        "distance": "Ranged 5",
                        "target": "One creature or object",
                        "power_roll": "Power Roll + Might or Agility",
                        "tier1": "2 + M or A damage",
                        "tier2": "4 + M or A damage",
                        "tier3": "6 + M or A damage",
                    },
                    "body_md": "",
                    "zone": "pinned",
                    "is_custom": False,
                    "sort_order": idx,
                }
            )

    return char_data, starter_cards


async def build_blank_daggerheart_character_data(
    session: AsyncSession,
    name: str,
    owner: UserContext,
    *,
    hero_class: str = "Bard",
    subclass: str = "",
    ancestry: str = "Human",
    mixed_ancestry: str = "",
    community: str = "Wanderborne",
    transformation: str = "",
    pronouns: str = "",
    level: int = 1,
) -> tuple[dict, list[dict]]:
    """Construct the initial `character_data` dict and starter `CharacterCard` payloads
    for a fresh Daggerheart (Core + Hope & Fear) character.

    Auto-seeds starting Evasion, starting HP, Domains, Class Hope Feature, Class Feature,
    Subclass Spellcast Trait, recommended starting Traits (+2, +1, +1, 0, 0, -1), two `+2`
    Experience slots, 1 Handful of gold, and starter permanent cards (Ancestry, Community,
    Subclass, and optional Transformation) in `zone='active'` so all 5 Loadout slots stay
    open for Domain Cards.
    """
    from app.models.cards import GlobalCard
    from app.schemas.daggerheart import (
    DAGGERHEART_BACKGROUND_TEMPLATE,
    DAGGERHEART_BIOGRAPHY_TEMPLATE,
    DAGGERHEART_CLASS_DEFAULTS,
    DAGGERHEART_CONNECTIONS_TEMPLATE,
)

    lvl = max(1, min(10, int(level or 1)))
    cls_key = (hero_class or "Bard").strip()
    cls_info = DAGGERHEART_CLASS_DEFAULTS.get(cls_key, DAGGERHEART_CLASS_DEFAULTS["Bard"])

    subclasses = tuple(cls_info.get("subclasses") or ())
    resolved_sub = (subclass or "").strip() or (subclasses[0] if subclasses else "")
    spellcast_map = dict(cls_info.get("spellcast_by_subclass") or {})
    spellcast_trait = str(spellcast_map.get(resolved_sub, ""))

    rec_traits = dict(cls_info.get("recommended_traits") or {})
    domains = list(cls_info.get("domains") or ["Grace", "Codex"])

    # Tier-appropriate starting Proficiency (1 at L1, 2 at L2-4, 3 at L5-7, 4 at L8-10)
    if lvl >= 8:
        start_prof = 4
    elif lvl >= 5:
        start_prof = 3
    elif lvl >= 2:
        start_prof = 2
    else:
        start_prof = 1

    res_name = str(cls_info.get("class_resource_name") or "")
    res_start = int(cls_info.get("class_resource_start") or 0)
    res_max = int(cls_info.get("class_resource_max") or 0)
    res_die_label = str(cls_info.get("class_resource_die_label") or "")
    res_die = str(cls_info.get("class_resource_die") or "")
    if cls_key == "Bard" and lvl >= 5:
        res_die = "d8"
    elif cls_key == "Guardian" and lvl >= 5:
        res_die = "d6"
    elif cls_key == "Warlock" and lvl >= 5:
        res_die = "d8"
    elif cls_key == "Brawler" and resolved_sub.lower() == "martial artist":
        res_name = "Focus"
        res_max = 6
    elif cls_key == "Warrior" and resolved_sub.lower() == "call of the slayer":
        res_name = "Slayer Dice"
        res_max = 6
        res_die = "d6"
    elif cls_key == "Witch" and resolved_sub.lower() == "moon":
        res_name = "Lunar Phase"
        res_max = 6
        res_die = "d6"

    # Enable companion sheet automatically for Beastbound Rangers
    is_beastbound = cls_key.lower() == "ranger" and resolved_sub.lower() == "beastbound"

    char_data = {
        "name": name,
        "style": SheetStyle.DAGGERHEART.value,
        "owner_id": owner.id,
        "pronouns": (pronouns or "").strip(),
        "ancestry": (ancestry or "Human").strip(),
        "mixed_ancestry": (mixed_ancestry or "").strip(),
        "community": (community or "Wanderborne").strip(),
        "transformation": (transformation or "").strip(),
        "hero_class": cls_key,
        "subclass": resolved_sub,
        "domains": domains,
        "spellcast_trait": spellcast_trait,
        "level": lvl,
        "multiclass_class": "",
        "multiclass_subclass": "",
        "multiclass_domain": "",
        "agility": int(rec_traits.get("agility", 0)),
        "strength": int(rec_traits.get("strength", 0)),
        "finesse": int(rec_traits.get("finesse", 0)),
        "instinct": int(rec_traits.get("instinct", 0)),
        "presence": int(rec_traits.get("presence", 0)),
        "knowledge": int(rec_traits.get("knowledge", 0)),
        "marked_traits": [],
        "evasion_base": int(cls_info.get("starting_evasion", 10)),
        "evasion_bonus": 0,
        "hp_marked": 0,
        "hp_max": int(cls_info.get("starting_hp", 6)),
        "stress_marked": 0,
        "stress_max": 6,
        "armor_slots_marked": 0,
        "armor_score_bonus": 0,
        "major_threshold_bonus": 0,
        "severe_threshold_bonus": 0,
        "hope_current": 2,
        "scars": 0,
        "proficiency": start_prof,
        "hope_feature_name": str(cls_info.get("hope_feature_name") or ""),
        "hope_feature_md": str(cls_info.get("hope_feature_md") or ""),
        "class_feature_md": str(cls_info.get("class_feature_md") or ""),
        "class_resource_name": res_name,
        "class_resource_current": res_start,
        "class_resource_max": res_max,
        "class_resource_die_label": res_die_label,
        "class_resource_die": res_die,
        "active_beastform": "",
        "active_stance": "",
        "known_stances": [],
        "patron_name": "",
        "patron_sphere": "",
        "primary_weapon": None,
        "secondary_weapon": None,
        "inventory_weapons": [],
        "active_armor": None,
        "gold": {"coins": 0, "handfuls": 1, "bags": 0, "chests": 0, "use_coins": False},
        "inventory": [
            {
                "id": "starter-supplies",
                "name": "Torch, 50 ft Rope & Basic Supplies",
                "kind": "Item",
                "quantity": 1,
                "description": "Standard starting adventuring gear.",
                "is_custom": False,
            }
        ],
        "experiences": [
            {"id": "exp-1", "name": "Experience 1", "modifier": 2},
            {"id": "exp-2", "name": "Experience 2", "modifier": 2},
        ],
        "conditions": [],
        "companion": {
            "enabled": is_beastbound,
            "name": "",
            "species": "",
            "evasion": 10,
            "stress_marked": 0,
            "stress_max": 3,
            "attack_name": "",
            "attack_range": "Melee",
            "damage_die": "d6",
            "experiences": (
                [
                    {"id": "comp-exp-1", "name": "Experience 1", "modifier": 2},
                    {"id": "comp-exp-2", "name": "Experience 2", "modifier": 2},
                ]
                if is_beastbound
                else []
            ),
            "training": {
                "intelligent": 0,
                "light_in_the_dark": False,
                "creature_comfort": False,
                "armored": False,
                "vicious": 0,
                "resilient": 0,
                "bonded": False,
                "aware": 0,
                "intelligent_choices": [],
                "vicious_choices": [],
            },
        },
        "short_rests_since_long": 0,
        "background_md": DAGGERHEART_BACKGROUND_TEMPLATE,
        "connections_md": DAGGERHEART_CONNECTIONS_TEMPLATE,
        "biography_md": DAGGERHEART_BIOGRAPHY_TEMPLATE,
    }

    # Auto-seed permanent Identity & Feature cards (Ancestry, Community, Subclass, optional Transformation)
    wanted_specs: list[tuple[str, str]] = [
        ("subclass", resolved_sub),
        ("ancestry", char_data["ancestry"]),
        ("community", char_data["community"]),
    ]
    if char_data["mixed_ancestry"]:
        wanted_specs.append(("ancestry", char_data["mixed_ancestry"]))
    if char_data["transformation"]:
        wanted_specs.append(("transformation", char_data["transformation"]))

    wanted_titles = [t for _, t in wanted_specs if t]
    starter_cards: list[dict] = []
    if wanted_titles:
        rows = (
            await session.execute(
                select(GlobalCard)
                .where(
                    GlobalCard.source == SheetStyle.DAGGERHEART.value,
                    GlobalCard.title.in_(wanted_titles),
                )
                .where(
                    or_(
                        GlobalCard.owner_id.is_(None),
                        GlobalCard.owner_id == owner.id,
                        GlobalCard.is_public.is_(True),
                    )
                )
            )
        ).scalars().all()
        by_key = {(r.card_type, r.title.lower()): r for r in rows}
        for idx, (ctype, title) in enumerate(wanted_specs):
            row = by_key.get((ctype, title.lower()))
            if row is not None:
                starter_cards.append(
                    {
                        "source_card_id": row.id,
                        "card_type": row.card_type,
                        "subtype": row.subtype,
                        "category": row.category,
                        "title": row.title,
                        "level": row.level,
                        "cost": row.cost,
                        "tags": list(row.tags or []),
                        "meta": dict(row.meta or {}),
                        "body_md": row.body_md,
                        "zone": "active",
                        "is_custom": False,
                        "sort_order": idx,
                    }
                )

    return char_data, starter_cards


def normalize_attr_alias(attr: str | None) -> str:
    """Normalize an attribute name or alias (e.g. ``'Vigor'`` -> ``'VIG'``)."""
    return _ATTR_ALIAS.get((attr or "").strip().lower(), (attr or "").strip().upper())
