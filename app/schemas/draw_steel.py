"""
AI Helper Docstring
Purpose: Pydantic v2 schema for Draw Steel character sheets (`DrawSteelCharacter`) and its flat, composable sub-models (conditions, Kit/Enchantment/Prayer/Augmentation/Ward modifiers, downtime projects), plus canonical rules constants for classes (9 core + Summoner + Beastheart), ancestries, conditions, and the 5 official skill groups.
Interactions:
- `app.schemas.registry.parse_character`: dispatches `SheetStyle.DRAW_STEEL` blobs here.
- `app.builders.draw_steel.DrawSteelBuilder`: consumes `DrawSteelCharacter` to compute Echelon, Potency, Surge damage, Winded/Dying thresholds, Recovery Value, and active Kit/Modifier totals.
- `app.services.character_seeding`: constructs initial blank `DrawSteelCharacter` dicts.
- `app.services.character_mechanics`: applies Draw Steel Respite, Start Combat, End Combat, and Catch Breath mutations.
"""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from app.rule_systems import SheetStyle


DRAW_STEEL_CHARACTERISTICS: tuple[tuple[str, str, str], ...] = (
    ("might", "Might", "M"),
    ("agility", "Agility", "A"),
    ("reason", "Reason", "R"),
    ("intuition", "Intuition", "I"),
    ("presence", "Presence", "P"),
)

DRAW_STEEL_CONDITIONS: tuple[str, ...] = (
    "Bleeding",
    "Dazed",
    "Frightened",
    "Grabbed",
    "Prone",
    "Restrained",
    "Slowed",
    "Taunted",
    "Weakened",
)

# Official Draw Steel v1.01 5 skill groups (Draw Steel: Heroes, Chapter 9: Tests).
DRAW_STEEL_SKILL_GROUPS: dict[str, tuple[str, ...]] = {
    "Crafting": (
        "Alchemy",
        "Architecture",
        "Blacksmithing",
        "Carpentry",
        "Cooking",
        "Fletching",
        "Forgery",
        "Jewelry",
        "Mechanics",
        "Tailoring",
    ),
    "Exploration": (
        "Climb",
        "Drive",
        "Endurance",
        "Gymnastics",
        "Heal",
        "Jump",
        "Lift",
        "Navigate",
        "Ride",
        "Swim",
    ),
    "Interpersonal": (
        "Brag",
        "Empathize",
        "Flirt",
        "Gamble",
        "Handle Animals",
        "Interrogate",
        "Intimidate",
        "Lead",
        "Lie",
        "Music",
        "Perform",
        "Persuade",
        "Read Person",
    ),
    "Intrigue": (
        "Alertness",
        "Conceal Object",
        "Disguise",
        "Eavesdrop",
        "Escape Artist",
        "Hide",
        "Pick Lock",
        "Pick Pocket",
        "Sabotage",
        "Search",
        "Sneak",
        "Track",
    ),
    "Lore": (
        "Criminal Underworld",
        "Culture",
        "History",
        "Magic",
        "Monsters",
        "Nature",
        "Psionics",
        "Religion",
        "Rumors",
        "Society",
        "Strategy",
        "Timescape",
    ),
}

# Baseline stats for all 11 Draw Steel classes (9 core Heroes + Summoner + Beastheart).
# Values verified against Draw Steel: Heroes v1.01b, Summoner v1.0b, and The Beastheart v1.0.
DRAW_STEEL_CLASS_DEFAULTS: dict[str, dict[str, object]] = {
    "Censor": {
        "starting_stamina": 21,
        "stamina_per_level": 9,
        "recoveries": 12,
        "heroic_resource": "Wrath",
        "potency_attr": "presence",
        "primary_attrs": ("might", "presence"),
        "default_scores": {"might": 2, "agility": 0, "reason": 0, "intuition": 1, "presence": 2},
    },
    "Conduit": {
        "starting_stamina": 18,
        "stamina_per_level": 6,
        "recoveries": 8,
        "heroic_resource": "Piety",
        "potency_attr": "intuition",
        "primary_attrs": ("intuition",),
        "default_scores": {"might": 0, "agility": 0, "reason": 1, "intuition": 2, "presence": 2},
    },
    "Elementalist": {
        "starting_stamina": 18,
        "stamina_per_level": 6,
        "recoveries": 8,
        "heroic_resource": "Essence",
        "potency_attr": "reason",
        "primary_attrs": ("reason",),
        "default_scores": {"might": 0, "agility": 1, "reason": 2, "intuition": 2, "presence": 0},
    },
    "Fury": {
        "starting_stamina": 21,
        "stamina_per_level": 9,
        "recoveries": 10,
        "heroic_resource": "Ferocity",
        "potency_attr": "might",
        "primary_attrs": ("might", "agility"),
        "default_scores": {"might": 2, "agility": 2, "reason": 0, "intuition": 1, "presence": 0},
    },
    "Null": {
        "starting_stamina": 21,
        "stamina_per_level": 9,
        "recoveries": 8,
        "heroic_resource": "Discipline",
        "potency_attr": "intuition",
        "primary_attrs": ("agility", "intuition"),
        "default_scores": {"might": 1, "agility": 2, "reason": 0, "intuition": 2, "presence": 0},
    },
    "Shadow": {
        "starting_stamina": 18,
        "stamina_per_level": 6,
        "recoveries": 8,
        "heroic_resource": "Insight",
        "potency_attr": "agility",
        "primary_attrs": ("agility",),
        "default_scores": {"might": 0, "agility": 2, "reason": 1, "intuition": 2, "presence": 0},
    },
    "Tactician": {
        "starting_stamina": 21,
        "stamina_per_level": 9,
        "recoveries": 10,
        "heroic_resource": "Focus",
        "potency_attr": "reason",
        "primary_attrs": ("might", "reason"),
        "default_scores": {"might": 2, "agility": 0, "reason": 2, "intuition": 1, "presence": 0},
    },
    "Talent": {
        "starting_stamina": 18,
        "stamina_per_level": 6,
        "recoveries": 8,
        "heroic_resource": "Clarity",
        "potency_attr": "reason",
        "primary_attrs": ("reason", "presence"),
        "default_scores": {"might": 0, "agility": 0, "reason": 2, "intuition": 1, "presence": 2},
    },
    "Troubadour": {
        "starting_stamina": 18,
        "stamina_per_level": 6,
        "recoveries": 8,
        "heroic_resource": "Drama",
        "potency_attr": "presence",
        "primary_attrs": ("agility", "presence"),
        "default_scores": {"might": 0, "agility": 2, "reason": 1, "intuition": 0, "presence": 2},
    },
    "Summoner": {
        "starting_stamina": 15,
        "stamina_per_level": 6,
        "recoveries": 8,
        "heroic_resource": "Essence",
        "potency_attr": "reason",
        "primary_attrs": ("reason",),
        "default_scores": {"might": 0, "agility": 1, "reason": 2, "intuition": 2, "presence": 0},
    },
    "Beastheart": {
        "starting_stamina": 21,
        "stamina_per_level": 12,
        "recoveries": 12,
        "heroic_resource": "Ferocity",
        "potency_attr": "might",
        "primary_attrs": ("might", "intuition"),
        "default_scores": {"might": 2, "agility": 1, "reason": 0, "intuition": 2, "presence": 0},
    },
}

# Baseline Size & Speed defaults for the 12 core Draw Steel ancestries.
DRAW_STEEL_ANCESTRY_DEFAULTS: dict[str, dict[str, object]] = {
    "Devil": {"size": "1M", "speed": 5, "stability": 0},
    "Dragon Knight": {"size": "1M", "speed": 5, "stability": 0},
    "Dwarf": {"size": "1M", "speed": 5, "stability": 1},
    "Hakaan": {"size": "1L", "speed": 5, "stability": 0},
    "High Elf": {"size": "1M", "speed": 5, "stability": 0},
    "Human": {"size": "1M", "speed": 5, "stability": 0},
    "Memonek": {"size": "1M", "speed": 7, "stability": 0},
    "Orc": {"size": "1M", "speed": 5, "stability": 0},
    "Polder": {"size": "1S", "speed": 5, "stability": 0},
    "Revenant": {"size": "1M", "speed": 5, "stability": 0},
    "Time Raider": {"size": "1M", "speed": 5, "stability": 0},
    "Wode Elf": {"size": "1M", "speed": 5, "stability": 0},
}


class DrawSteelCondition(BaseModel):
    """An active condition on a Draw Steel hero with its end trigger."""

    name: str
    duration: Literal["eot", "save_ends", "other"] = "save_ends"
    note: str = ""


class DrawSteelModifier(BaseModel):
    """An active Kit, Treasure, Enchantment, Prayer, Augmentation, Ward, or other combat modifier.

    Multiple entries are supported so Tacticians (Field Arsenal: 2 Kits) and heroes
    stacking a Kit + magic Treasures / Wards / Enchantments can track each source cleanly.
    """

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    modifier_kind: Literal[
        "Kit", "Treasure", "Enchantment", "Prayer", "Augmentation", "Ward", "Other"
    ] = "Kit"
    weapon_implement: str = ""
    armor: str = ""
    stamina_bonus: int = 0  # Flat Stamina bonus (e.g. Bloodbound Band +6)
    stamina_per_echelon: int = 0
    recoveries_bonus: int = 0
    recovery_value_bonus: int = 0
    speed_bonus: int = 0
    stability_bonus: int = 0
    disengage_bonus: int = 0
    melee_damage_bonus: str = ""  # e.g. "+2/+2/+2" or "+1"
    ranged_damage_bonus: str = ""  # e.g. "+1/+1/+1" or "+1"
    melee_distance_bonus: int = 0
    ranged_distance_bonus: int = 0
    ranged_ally_distance_bonus: int = 0
    area_bonus: int = 0
    card_note: str = ""  # Short reminder shown on matching ability cards
    card_note_scope: Literal[
        "none",
        "melee_weapon",
        "ranged_weapon",
        "ranged_ally",
        "weapon",
        "magic",
        "psionic",
        "area",
        "all_abilities",
    ] = "none"
    benefits_md: str = ""
    active: bool = True


class DrawSteelProject(BaseModel):
    """A Downtime Project tracked on Page 2 of the official Draw Steel sheet."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    characteristic: str = "Reason"
    points_current: int = Field(default=0, ge=0)
    points_goal: int = Field(default=45, ge=1)
    notes: str = ""


class DrawSteelCharacter(BaseModel):
    """Source-of-truth schema for a Draw Steel hero."""

    name: str = Field(..., min_length=1, max_length=100)
    style: SheetStyle = SheetStyle.DRAW_STEEL
    owner_id: str | None = None

    # Identity & progression
    ancestry: str = "Human"
    size: str = "1M"
    hero_class: str = "Censor"
    subclass: str = ""
    level: int = Field(default=1, ge=1, le=10)
    xp: int = Field(default=0, ge=0)
    victories: int = Field(default=0, ge=0)
    wealth: int = Field(default=1, ge=0)
    renown: int = Field(default=0, ge=0)
    hero_tokens: int = Field(default=0, ge=0)

    # Core Characteristics (-5 to +10; starting scores typically -1 to +2)
    might: int = Field(default=0, ge=-5, le=10)
    agility: int = Field(default=0, ge=-5, le=10)
    reason: int = Field(default=0, ge=-5, le=10)
    intuition: int = Field(default=0, ge=-5, le=10)
    presence: int = Field(default=0, ge=-5, le=10)
    # Optional override for which characteristic drives Potency (defaults to class rule or highest).
    potency_characteristic: str = ""

    # Vitality & Resources (note: stamina_current CAN be negative down to -winded while Dying!)
    stamina_current: int = 21
    stamina_max: int = Field(default=21, ge=1)
    stamina_temp: int = Field(default=0, ge=0)
    recoveries_current: int = Field(default=10, ge=0)
    recoveries_max: int = Field(default=10, ge=0)
    recovery_value_override: int | None = Field(default=None, ge=1)

    heroic_resource_name: str = "Wrath"
    heroic_resource_current: int = Field(default=0, ge=-20)  # Talent Clarity can go negative (Strain)
    surges: int = Field(default=0, ge=0)

    # Tactical Stats
    base_speed: int = Field(default=5, ge=0)
    base_stability: int = Field(default=0, ge=-10)
    base_disengage: int = Field(default=1, ge=0)
    immunities: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    conditions: list[DrawSteelCondition] = Field(default_factory=list)

    # Active Kits / Modifiers
    modifiers: list[DrawSteelModifier] = Field(default_factory=list)

    # Skills & Background
    skills: list[str] = Field(default_factory=list)
    skill_notes: dict[str, str] = Field(default_factory=dict)
    culture_environment: str = ""
    culture_organization: str = ""
    culture_upbringing: str = ""
    languages: list[str] = Field(default_factory=lambda: ["Caelian"])
    career: str = ""
    career_benefit: str = ""
    career_inciting_incident: str = ""
    complication_name: str = ""
    complication_benefit: str = ""
    complication_drawback: str = ""

    # Downtime Projects & Notes
    projects: list[DrawSteelProject] = Field(default_factory=list)
    gear_notes_md: str = ""
    biography_md: str = ""
