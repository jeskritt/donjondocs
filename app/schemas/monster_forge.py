"""
AI Helper Docstring
Purpose: Pydantic v2 data schemas for the 5e Monster Forge (`MonsterBlueprint`, `MonsterAttack`, `MonsterFeature`, `SaveActionSpec`, `MonsterSpellcasting`, `AppliedTemplateRef`, `ForgeBudgetReport`). Persisted inside `creatures.forge_data` JSON for lossless re-editing and live CR scaling.
Interactions:
- `app.services.monster_forge_data`: static CR benchmarks, roles, type templates, and powers.
- `app.services.monster_forge_engine`: CR scaling, weapon scaling, CR budget evaluation, Markdown rendering, and Markdown import.
- `app.ui.pages.monster_forge` & `app.ui.components.monster_forge.*`: interactive studio UI.
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.combat import MonsterRole

TacticalRole = Literal[
    "standard",
    "ambusher",
    "artillery",
    "bruiser",
    "controller",
    "defender",
    "leader",
    "skirmisher",
]

AttackKind = Literal[
    "melee_weapon",
    "ranged_weapon",
    "melee_or_ranged",
    "melee_spell",
    "ranged_spell",
]

AbilityKey = Literal["str", "dex", "con", "int", "wis", "cha"]
AttackAbilityMode = Literal["fof", "str", "dex", "int", "wis", "cha"]
WeaponScalingMode = Literal["fof_dice", "fof_bonus_elemental", "raw_weapon", "custom"]

FeatureSection = Literal[
    "trait",
    "action",
    "bonus_action",
    "reaction",
    "legendary_action",
    "lair_action",
]

SaveDamageScaling = Literal["aoe_half_dpr", "single_full_dpr", "4x_cr", "custom"]
AreaShape = Literal["cone", "line", "sphere", "cube", "emanation", "single"]

SpellcastingMode = Literal["innate", "slots"]
SlotProgression = Literal["full", "half", "third", "custom"]
SpellDcMode = Literal["fof", "ability_pb", "custom"]


def _short_id() -> str:
    return uuid.uuid4().hex[:10]


class SaveActionSpec(BaseModel):
    """Structured generator metadata for custom Save / AoE special actions (Breath Weapons, Gazes, Explosions)."""

    save_ability: AbilityKey = "dex"
    dc_offset: int = Field(default=0, ge=-5, le=5)
    area_shape: AreaShape = "cone"
    area_size_ft: int = Field(default=30, ge=5, le=300)
    line_width_ft: int = Field(default=5, ge=5, le=60)
    range_ft: int = Field(default=60, ge=5, le=300)
    damage_type: str = "fire"
    damage_scaling: SaveDamageScaling = "aoe_half_dpr"
    custom_damage_expr: str = ""
    half_on_success: bool = True
    rider_condition: str = ""
    rider_duration: str = "until the end of its next turn"


class MonsterAttack(BaseModel):
    """One melee, ranged, or spell attack action (custom or pulled from `GlobalWeapon`)."""

    id: str = Field(default_factory=_short_id)
    name: str = Field(default="Slam", max_length=100)
    kind: AttackKind = "melee_weapon"
    ability: AttackAbilityMode = "fof"
    catalog_weapon_name: str = ""
    catalog_system: str = ""
    base_damage_dice: str = "1d8"
    damage_type: str = "bludgeoning"
    reach_ft: int = Field(default=5, ge=5, le=60)
    range_normal: int = Field(default=60, ge=0, le=1200)
    range_long: int = Field(default=120, ge=0, le=2400)
    properties_note: str = ""
    scaling_mode: WeaponScalingMode = "fof_dice"
    bonus_damage_dice: str = ""
    bonus_damage_type: str = "fire"
    custom_to_hit: int | None = None
    custom_damage_expr: str = ""
    extra_effect: str = ""
    include_in_multiattack: bool = True
    multiattack_weight: int = Field(default=1, ge=1, le=6)


class MonsterFeature(BaseModel):
    """A Trait, Action, Bonus Action, Reaction, Legendary Action, or Lair Action."""

    id: str = Field(default_factory=_short_id)
    section: FeatureSection = "trait"
    name: str = Field(default="New Feature", max_length=120)
    recharge: str = ""
    text_template: str = ""
    power_id: str | None = None
    source_label: str = ""
    is_custom: bool = True
    element: str = "fire"
    save_action: SaveActionSpec | None = None


class AppliedTemplateRef(BaseModel):
    """Tracks one applied System Monster Template / Adversary Trait so it can be inspected or removed."""

    template_id: str
    name: str
    source_system: str = ""
    cr_delta: float = 0.0
    ac_delta: int = 0
    hp_pct_delta: int = 0
    added_resistances: list[str] = Field(default_factory=list)
    added_immunities: list[str] = Field(default_factory=list)
    added_vulnerabilities: list[str] = Field(default_factory=list)
    added_condition_immunities: list[str] = Field(default_factory=list)
    added_feature_ids: list[str] = Field(default_factory=list)
    previous_monster_role: MonsterRole | None = None


class MonsterSpellcasting(BaseModel):
    """Innate (Forge of Foes / 2024 Uses-per-Day) or Traditional Spell-Slots caster configuration."""

    enabled: bool = False
    mode: SpellcastingMode = "innate"
    caster_class: str = "wizard"
    caster_level: int = Field(default=5, ge=1, le=20)
    slot_progression: SlotProgression = "full"
    ability: AbilityKey = "int"
    dc_mode: SpellDcMode = "fof"
    dc_override: int | None = None
    attack_override: int | None = None
    no_material_components: bool = True
    # Innate uses/day lists
    at_will: list[str] = Field(default_factory=list)
    per_day_3: list[str] = Field(default_factory=list)
    per_day_2: list[str] = Field(default_factory=list)
    per_day_1: list[str] = Field(default_factory=list)
    # Traditional spell slots
    cantrips: list[str] = Field(default_factory=list)
    slot_counts: dict[str, int] = Field(default_factory=dict)
    slot_spells: dict[str, list[str]] = Field(default_factory=dict)


class MonsterSpeeds(BaseModel):
    walk: int = Field(default=30, ge=0, le=300)
    fly: int = Field(default=0, ge=0, le=300)
    hover: bool = False
    swim: int = Field(default=0, ge=0, le=300)
    climb: int = Field(default=0, ge=0, le=300)
    burrow: int = Field(default=0, ge=0, le=300)


class MonsterBlueprint(BaseModel):
    """Complete structured representation of a 5e Monster Forge creature."""

    schema_version: int = 1
    # Identity & Catalog metadata
    name: str = Field(default="Forged Monster", min_length=1, max_length=120)
    size: str = "Medium"
    creature_type: str = "Humanoid"
    subtype_tag: str = ""
    alignment: str = "any alignment"
    cr: str = "3"
    monster_role: MonsterRole = "standard"
    tactical_role: TacticalRole = "standard"
    habitat: str = "Any"
    columns: int = Field(default=1, ge=1, le=2)
    is_public: bool = False

    # Forge of Foes auto-scale locks & difficulty dials
    auto_scale_ac: bool = True
    auto_scale_hp: bool = True
    auto_scale_attacks: bool = True
    auto_scale_saves: bool = True
    auto_scale_abilities: bool = True
    hp_dial_pct: int = Field(default=100, ge=25, le=300)
    dmg_dial_pct: int = Field(default=100, ge=25, le=300)
    ac_offset: int = Field(default=0, ge=-6, le=8)
    atk_offset: int = Field(default=0, ge=-6, le=8)
    dc_offset: int = Field(default=0, ge=-6, le=8)
    num_attacks_override: int | None = Field(default=None, ge=1, le=8)

    # Armor, HP & Movement
    ac: int = Field(default=13, ge=1, le=35)
    ac_source: str = "natural armor"
    equipped_armor_name: str = ""
    equipped_armor_base_ac: int | None = None
    equipped_armor_dex_cap: int | None = None
    has_shield: bool = False
    hp: int = Field(default=65, ge=1, le=5000)
    hp_formula: str = "10d8 + 20"
    speeds: MonsterSpeeds = Field(default_factory=MonsterSpeeds)

    # Ability Scores, Saves & Skills
    str_score: int = Field(default=16, ge=1, le=30)
    dex_score: int = Field(default=12, ge=1, le=30)
    con_score: int = Field(default=14, ge=1, le=30)
    int_score: int = Field(default=10, ge=1, le=30)
    wis_score: int = Field(default=12, ge=1, le=30)
    cha_score: int = Field(default=10, ge=1, le=30)
    primary_ability: AbilityKey = "str"
    proficient_saves: list[AbilityKey] = Field(default_factory=lambda: ["str", "con"])
    skills: dict[str, Literal["prof", "expertise"]] = Field(default_factory=dict)
    custom_save_bonuses: dict[str, int] = Field(default_factory=dict)

    # Defenses, Senses & Languages
    vulnerabilities: list[str] = Field(default_factory=list)
    resistances: list[str] = Field(default_factory=list)
    immunities: list[str] = Field(default_factory=list)
    condition_immunities: list[str] = Field(default_factory=list)
    senses: dict[str, int] = Field(default_factory=dict)  # e.g. {"darkvision": 60}
    languages: list[str] = Field(default_factory=lambda: ["Common"])
    telepathy_ft: int = Field(default=0, ge=0, le=500)

    # Combat & Special Blocks
    attacks: list[MonsterAttack] = Field(default_factory=list)
    multiattack_auto: bool = True
    multiattack_text: str = ""
    features: list[MonsterFeature] = Field(default_factory=list)
    applied_templates: list[AppliedTemplateRef] = Field(default_factory=list)
    spellcasting: MonsterSpellcasting = Field(default_factory=MonsterSpellcasting)

    # Boss / Legendary / Lair controls
    is_legendary: bool = False
    legendary_resistances: int = Field(default=3, ge=0, le=5)
    legendary_actions_count: int = Field(default=3, ge=1, le=5)
    has_lair_actions: bool = False

    # Flavor / GM notes
    description_note: str = ""
    imported_from_markdown: bool = False
    source_reference: str = ""

    def ability_score(self, key: AbilityKey) -> int:
        return int(getattr(self, f"{key}_score"))

    def set_ability_score(self, key: AbilityKey, val: int) -> None:
        setattr(self, f"{key}_score", max(1, min(30, int(val))))

    def ability_mod(self, key: AbilityKey) -> int:
        return (self.ability_score(key) - 10) // 2


class BudgetMetric(BaseModel):
    label: str
    actual: int
    target: int
    target_low: int | None = None
    target_high: int | None = None
    delta: int = 0
    status: Literal["on_target", "high", "low", "extreme_high", "extreme_low"] = "on_target"
    tooltip: str = ""


class ForgeBudgetReport(BaseModel):
    target_cr: str
    effective_cr: str
    equiv_char_level: str
    xp: int
    prof_bonus: int
    fof_proficient_bonus: int
    ac: BudgetMetric
    hp: BudgetMetric
    attack_bonus: BudgetMetric
    save_dc: BudgetMetric
    dpr: BudgetMetric
    summary_tag: str = "On Target"
    summary_color: str = "emerald"
    notes: list[str] = Field(default_factory=list)
    extra_meta: dict[str, Any] = Field(default_factory=dict)
