"""
AI Helper Docstring
Purpose: Pydantic v2 schemas for the Combat Tracker & Encounter Builder (`CombatEncounterState`, `Combatant`, `InitiativeGroup`, `ActiveCondition`, `Sra2CombatWounds`, plus API CRUD payloads). Enforces strict field bounds (`max_length`) matching the app's security hardening standards.
Interactions:
- `app.models.combat.CombatEncounter`: validates `state_data` JSON blobs.
- `app.services.combat_engine`: pure domain mutations over `CombatEncounterState`.
- `app.services.combat_service` & `app.api.combat_routes`: request/response validation.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.rule_systems import SheetStyle

Disposition = Literal["friendly", "neutral", "enemy"]
CombatMode = Literal["setup", "play"]
ConditionTickTiming = Literal["end", "start"]
CombatantSourceKind = Literal["custom", "creature", "library", "character"]
MonsterRole = Literal[
    "standard",
    "elite",
    "horde",
    "heroic",
    "minion_1hp",
    "minion_um5",
    "minion_um5_drone",
    "minion_mcdm",
]
CalcInclusion = Literal["auto", "party", "enemy", "exclude"]
DifficultyCalculatorId = Literal[
    "dnd2014_dmg",
    "dnd2014_xanathar",
    "dnd2024",
    "a5e",
    "forge_of_foes",
    "shadowdark",
    "draw_steel",
    "daggerheart",
]
PartySourceMode = Literal["auto", "manual"]
DrawSteelSide = Literal["heroes", "director"]
DrawSteelOrg = Literal[
    "hero",
    "retainer",
    "minion",
    "horde",
    "platoon",
    "elite",
    "leader",
    "solo",
    "terrain",
]
DaggerheartAdversaryType = Literal[
    "hero",
    "minion",
    "social",
    "support",
    "horde",
    "ranged",
    "skulk",
    "standard",
    "leader",
    "bruiser",
    "solo",
    "environment",
]
DaggerheartCountdownKind = Literal["standard", "loop", "progress", "consequence"]
Sra2Archetype = Literal["pc", "prime_npc", "regular_npc"]
Sra2InitRealm = Literal["all", "physical", "astral", "vr"]
Sra2FightingSpirit = Literal["none", "null", "low", "high", "extreme"]
Sra2RangeBand = Literal["close", "short", "medium", "long"]


def _uuid() -> str:
    return str(uuid.uuid4())


class ActiveCondition(BaseModel):
    """A single condition active on a combatant, with optional round duration."""

    id: str = Field(default_factory=_uuid)
    name: str = Field(..., min_length=1, max_length=60)
    rounds_remaining: int | None = Field(default=None, ge=0, le=999)
    tick_on: ConditionTickTiming = "end"
    note: str = Field(default="", max_length=120)


class Sra2CombatWounds(BaseModel):
    """Shadowrun: Anarchy 2.0 combatant state: Condition Monitor, Wound Disadvantage, Actions, Initiative Amps, Edge & Morale."""

    armor: int = Field(default=0, ge=0, le=30)
    phys_thresholds: list[int] = Field(default_factory=lambda: [3, 6, 9], min_length=3, max_length=3)
    mental_thresholds: list[int] = Field(default_factory=lambda: [3, 6, 9], min_length=3, max_length=3)
    light: list[bool] = Field(default_factory=lambda: [False, False], max_length=6)
    serious: list[bool] = Field(default_factory=lambda: [False], max_length=4)
    incapacitated: bool = False
    stim_patch_active: bool = False
    # Narrative play, actions, initiative enhancements & Edge (SRA2 pp. 61, 65-70, 77-82)
    archetype: Sra2Archetype = "regular_npc"
    init_tier: int = Field(default=0, ge=0, le=3)
    init_realm: Sra2InitRealm = "all"
    init_realm_active: bool = True
    actions_spent: int = Field(default=0, ge=0, le=12)
    edge_extra_actions_this_turn: int = Field(default=0, ge=0, le=12)
    npc_bonus_action_used: bool = False
    moved_this_turn: bool = False
    narration_done: bool = False
    edge_current: int = Field(default=0, ge=0, le=99)
    edge_base: int = Field(default=0, ge=0, le=99)
    scene_edge_granted: bool = False
    # Light wound Disadvantage lasts until end of next narration (SRA2 p. 67)
    light_wound_disadv: bool = False
    light_wound_taken_this_narration: bool = False
    fighting_spirit: Sra2FightingSpirit = "none"
    range_band: Sra2RangeBand = "short"
    narration_order: int = Field(default=0, ge=0, le=9999)


class Sra2EncounterState(BaseModel):
    """Shadowrun: Anarchy 2.0 encounter-level play state: Shared Planning Pool, optional Threat Pool & Wound variant."""

    planning_pool: int = Field(default=0, ge=0, le=99)
    planning_pool_start: int = Field(default=0, ge=0, le=99)
    use_threat_pool: bool = False
    threat_pool: int = Field(default=0, ge=0, le=99)
    worsening_wounds: bool = False
    scene_started: bool = False


class DrawSteelCombatantState(BaseModel):
    """Draw Steel combatant metadata & play-time state (minion squads, EV, solo turns, villain actions)."""

    organization: DrawSteelOrg = "platoon"
    role: str = Field(default="", max_length=60)
    ev: int = Field(default=0, ge=0, le=9999)
    ev_per_four: int | None = Field(default=None, ge=0, le=999)
    minion_count: int = Field(default=4, ge=1, le=16)
    minion_stamina_each: int = Field(default=5, ge=1, le=999)
    with_captain: str = Field(default="", max_length=200)
    speed: int = Field(default=5, ge=0, le=50)
    stability: int = Field(default=0, ge=-20, le=50)
    size: str = Field(default="1M", max_length=16)
    free_strike: int = Field(default=0, ge=0, le=99)
    weaknesses: str = Field(default="", max_length=300)
    recoveries_current: int = Field(default=0, ge=0, le=50)
    recoveries_max: int = Field(default=0, ge=0, le=50)
    victories: int = Field(default=0, ge=0, le=99)
    heroic_resource_name: str = Field(default="", max_length=40)
    heroic_resource_current: int = Field(default=0, ge=-20, le=999)
    monster_family: str = Field(default="", max_length=80)
    turns_per_round: int = Field(default=1, ge=1, le=4)
    turns_taken_this_round: int = Field(default=0, ge=0, le=4)
    narration_order: int = Field(default=0, ge=0, le=9999)
    narration_done: bool = False
    villain_actions_used: list[bool] = Field(
        default_factory=lambda: [False, False, False], min_length=3, max_length=3
    )


class DrawSteelEncounterState(BaseModel):
    """Draw Steel encounter-level play state: alternating side initiative, Director Malice, and Villain Actions."""

    first_side: DrawSteelSide = "heroes"
    first_side_roll: int | None = Field(default=None, ge=1, le=10)
    current_side: DrawSteelSide = "heroes"
    last_activated_slot_id: str | None = Field(default=None, max_length=64)
    malice: int = Field(default=0, ge=0, le=999)
    malice_combat_started: bool = False
    villain_action_used_this_round: bool = False
    avg_victories: int = Field(default=0, ge=0, le=30)


class DaggerheartCountdown(BaseModel):
    """Interactive Daggerheart Countdown tracker (SRD p.34-35: Standard, Loop, Dynamic Progress/Consequence)."""

    id: str = Field(default_factory=_uuid)
    name: str = Field(..., min_length=1, max_length=80)
    kind: DaggerheartCountdownKind = "standard"
    starting_value: int = Field(default=4, ge=1, le=30)
    current_value: int = Field(default=4, ge=0, le=30)
    note: str = Field(default="", max_length=240)
    triggered_count: int = Field(default=0, ge=0, le=99)


class DaggerheartSharedPool(BaseModel):
    """Hope & Fear shared encounter token pool (e.g. Mechanorb Pool, Guahalan Pool)."""

    id: str = Field(default_factory=_uuid)
    name: str = Field(..., min_length=1, max_length=80)
    tokens: int = Field(default=0, ge=0, le=99)
    note: str = Field(default="", max_length=240)


class DaggerheartCombatantState(BaseModel):
    """Daggerheart combatant metadata & play-time state (Adversary, Hero, or Scene Environment)."""

    adv_type: DaggerheartAdversaryType = "standard"
    tier: int = Field(default=1, ge=1, le=4)
    difficulty: int = Field(default=11, ge=0, le=40)
    difficulty_label: str = Field(default="", max_length=40)
    major_threshold: int | None = Field(default=None, ge=0, le=200)
    severe_threshold: int | None = Field(default=None, ge=0, le=300)
    # Upward-marked HP & Stress (0 = healthy/calm, max = defeated/vulnerable)
    hp_marked: int = Field(default=0, ge=0, le=99)
    stress_marked: int = Field(default=0, ge=0, le=99)
    stress_max: int = Field(default=3, ge=0, le=99)
    # Hero-specific live mirror fields
    armor_slots_marked: int = Field(default=0, ge=0, le=12)
    armor_score: int = Field(default=0, ge=0, le=12)
    hope_current: int = Field(default=2, ge=0, le=6)
    hope_max: int = Field(default=6, ge=0, le=6)
    # Attack & stat summary
    atk_mod: str = Field(default="+0", max_length=16)
    weapon_name: str = Field(default="", max_length=80)
    weapon_range: str = Field(default="", max_length=40)
    weapon_damage: str = Field(default="", max_length=60)
    experiences: str = Field(default="", max_length=240)
    motives: str = Field(default="", max_length=300)
    # Special Daggerheart mechanics
    minion_count: int = Field(default=1, ge=1, le=24)
    minion_alive: int = Field(default=1, ge=0, le=24)
    minion_threshold: int = Field(default=0, ge=0, le=50)
    horde_reduced_damage: str = Field(default="", max_length=60)
    relentless_max: int = Field(default=1, ge=1, le=6)
    spotlights_this_turn: int = Field(default=0, ge=0, le=6)
    is_slow: bool = False
    slow_prepped: bool = False
    has_evolution: bool = False
    evolved: bool = False
    pool_name: str = Field(default="", max_length=80)
    # Environment-specific
    env_type: str = Field(default="", max_length=40)
    impulses: str = Field(default="", max_length=300)
    # Quick-spend Fear features extracted from stat block
    fear_features: list[dict] = Field(default_factory=list, max_length=16)
    # Optional SRD p.36 Action Tracker tokens (3 tokens per PC before reset)
    action_tokens: int = Field(default=0, ge=0, le=3)


class DaggerheartEncounterState(BaseModel):
    """Daggerheart encounter-level GM state: Fear Pool (0-12), Spotlight, Countdowns, Shared Pools."""

    fear: int = Field(default=2, ge=0, le=12)
    spotlight_holder: Literal["pcs", "gm"] = "pcs"
    spotlight_combatant_id: str | None = Field(default=None, max_length=64)
    use_action_tokens: bool = False
    countdowns: list[DaggerheartCountdown] = Field(default_factory=list, max_length=20)
    shared_pools: list[DaggerheartSharedPool] = Field(default_factory=list, max_length=10)


class InitiativeGroup(BaseModel):
    """Named initiative squad grouping multiple (possibly mixed-type) combatants onto one turn."""

    id: str = Field(default_factory=_uuid)
    name: str = Field(..., min_length=1, max_length=80)
    initiative: int | None = Field(default=None, ge=-99, le=999)
    init_mod: int = Field(default=0, ge=-50, le=50)
    tie_breaker: int = Field(default=0, ge=-999, le=999)
    turns_per_round: int = Field(default=1, ge=1, le=4)
    turns_taken_this_round: int = Field(default=0, ge=0, le=4)
    narration_order: int = Field(default=0, ge=0, le=9999)
    narration_done: bool = False


class Combatant(BaseModel):
    """One participant in a combat encounter (keyed strictly by UUID `id`; duplicate names allowed)."""

    id: str = Field(default_factory=_uuid)
    name: str = Field(..., min_length=1, max_length=100)
    disposition: Disposition = "enemy"
    keep: bool = False
    visible: bool = True

    # Provenance link for opening full stat blocks / character sheets in a new tab.
    source_kind: CombatantSourceKind = "custom"
    source_id: str | None = Field(default=None, max_length=120)
    stat_block_md: str = Field(default="", max_length=50_000)

    # Initiative & squad grouping.
    group_id: str | None = None
    initiative: int | None = Field(default=None, ge=-99, le=999)
    init_mod: int = Field(default=0, ge=-50, le=50)
    tie_breaker: int = Field(default=0, ge=-999, le=999)

    # 5e-family / Draw Steel health stats (hp_current may go negative for Draw Steel Dying heroes).
    hp_max: int = Field(default=10, ge=0, le=99999)
    hp_current: int = Field(default=10, ge=-9999, le=99999)
    hp_temp: int = Field(default=0, ge=0, le=99999)
    ac: int = Field(default=10, ge=0, le=99)
    dr: int = Field(default=0, ge=0, le=999)

    # Damage & condition modifiers.
    vulnerabilities: str = Field(default="", max_length=500)
    resistances: str = Field(default="", max_length=500)
    immunities: str = Field(default="", max_length=500)
    condition_immunities: str = Field(default="", max_length=500)

    # Encounter difficulty metadata (optional; auto-populated on import).
    # `cr` holds canonical 5e CR strings ("0", "1/8", "1/4", "1/2", "1".."30").
    # `level` holds PC level (all systems) or Monster LV (Shadowdark).
    # `monster_role` & `heroic_level` power A5e MoMe + MoMe II rules.
    # `calc_inclusion` lets GMs include neutral allies or exclude monsters fighting each other.
    cr: str | None = Field(default=None, max_length=10)
    level: int | None = Field(default=None, ge=0, le=20)
    monster_role: MonsterRole = "standard"
    heroic_level: int = Field(default=0, ge=0, le=20)
    calc_inclusion: CalcInclusion = "auto"

    # Play-time tracking.
    concentrating: bool = False
    conditions: list[ActiveCondition] = Field(default_factory=list, max_length=40)
    notes: str = Field(default="", max_length=2000)

    # Shadowrun: Anarchy 2.0 wound state (used when encounter style is SRA2).
    sra2: Sra2CombatWounds = Field(default_factory=Sra2CombatWounds)

    # Draw Steel combatant state (used when encounter style is Draw Steel).
    ds: DrawSteelCombatantState = Field(default_factory=DrawSteelCombatantState)

    # Daggerheart combatant state (used when encounter style is Daggerheart).
    dh: DaggerheartCombatantState = Field(default_factory=DaggerheartCombatantState)


class EncounterDifficultyConfig(BaseModel):
    """Per-encounter difficulty calculator preferences stored inside `state_data`."""

    # None = automatically follow the encounter's `system_style` default calculator.
    calculator: DifficultyCalculatorId | None = None
    party_mode: PartySourceMode = "auto"
    manual_party_size: int = Field(default=4, ge=1, le=20)
    manual_party_level: int = Field(default=1, ge=0, le=20)
    include_hidden: bool = False
    fof_tier_scaling: bool = False
    show_breakdown: bool = False
    # Daggerheart SRD p.37 optional GM Battle Points adjustments
    dh_easier: bool = False
    dh_harder: bool = False
    dh_damage_boost: bool = False


class CombatEncounterState(BaseModel):
    """Full serialized combat state stored inside `CombatEncounter.state_data`."""

    mode: CombatMode = "setup"
    round: int = Field(default=1, ge=1, le=9999)
    # ID of the currently active InitiativeGroup or ungrouped Combatant.
    active_slot_id: str | None = None
    auto_expand_active: bool = True
    init_groups: list[InitiativeGroup] = Field(default_factory=list, max_length=50)
    combatants: list[Combatant] = Field(default_factory=list, max_length=200)
    encounter_notes: str = Field(default="", max_length=5000)
    difficulty: EncounterDifficultyConfig = Field(default_factory=EncounterDifficultyConfig)
    draw_steel: DrawSteelEncounterState = Field(default_factory=DrawSteelEncounterState)
    daggerheart: DaggerheartEncounterState = Field(default_factory=DaggerheartEncounterState)
    sra2: Sra2EncounterState = Field(default_factory=Sra2EncounterState)


class EncounterGroupCreate(BaseModel):
    """Payload for creating an Adventure / Encounter Group folder."""

    name: str = Field(..., min_length=1, max_length=120)
    sort_order: int | None = Field(default=None, ge=0, le=100_000)


class EncounterGroupUpdate(BaseModel):
    """Partial update payload for an Adventure / Encounter Group folder."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    sort_order: int | None = Field(default=None, ge=0, le=100_000)


class EncounterGroupResponse(BaseModel):
    """API representation of an Adventure / Encounter Group folder."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    name: str
    sort_order: int = 0
    created_at: datetime
    updated_at: datetime


class EncounterCreate(BaseModel):
    """Payload for creating a new combat encounter."""

    name: str = Field(default="New Encounter", min_length=1, max_length=120)
    system_style: str = Field(default=SheetStyle.DND5E.value, max_length=64)
    group_id: str | None = Field(default=None, max_length=36)
    sort_order: int | None = Field(default=None, ge=0, le=100_000)
    state_data: CombatEncounterState = Field(default_factory=CombatEncounterState)


class EncounterUpdate(BaseModel):
    """Partial update payload for a combat encounter."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    system_style: str | None = Field(default=None, max_length=64)
    group_id: str | None = Field(default=None, max_length=36)
    sort_order: int | None = Field(default=None, ge=0, le=100_000)
    state_data: CombatEncounterState | None = None


class EncounterResponse(BaseModel):
    """Full API representation of a saved combat encounter."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    group_id: str | None = None
    name: str
    sort_order: int = 0
    system_style: str
    state_data: CombatEncounterState
    created_at: datetime
    updated_at: datetime


class EncounterReorderRequest(BaseModel):
    """Drag-and-drop payload moving an encounter into a group and updating target order."""

    encounter_id: str
    target_group_id: str | None = None
    ordered_ids: list[str] = Field(default_factory=list, max_length=500)


class EncounterSummary(BaseModel):
    """Lightweight encounter summary for listing & switching."""

    id: str
    group_id: str | None = None
    name: str
    sort_order: int = 0
    system_style: str
    combatant_count: int = 0
    keep_count: int = 0
    round: int = 1
    mode: CombatMode = "setup"
