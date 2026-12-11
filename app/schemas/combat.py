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
MonsterRole = Literal["standard", "elite", "horde", "heroic"]
CalcInclusion = Literal["auto", "party", "enemy", "exclude"]
DifficultyCalculatorId = Literal[
    "dnd2014_dmg",
    "dnd2014_xanathar",
    "dnd2024",
    "a5e",
    "forge_of_foes",
    "shadowdark",
]
PartySourceMode = Literal["auto", "manual"]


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
    """Shadowrun: Anarchy 2.0 Condition Monitor & Wound Thresholds for a combatant."""

    armor: int = Field(default=0, ge=0, le=30)
    phys_thresholds: list[int] = Field(default_factory=lambda: [3, 6, 9], min_length=3, max_length=3)
    mental_thresholds: list[int] = Field(default_factory=lambda: [3, 6, 9], min_length=3, max_length=3)
    light: list[bool] = Field(default_factory=lambda: [False, False], max_length=6)
    serious: list[bool] = Field(default_factory=lambda: [False], max_length=4)
    incapacitated: bool = False
    stim_patch_active: bool = False


class InitiativeGroup(BaseModel):
    """Named initiative squad grouping multiple (possibly mixed-type) combatants onto one turn."""

    id: str = Field(default_factory=_uuid)
    name: str = Field(..., min_length=1, max_length=80)
    initiative: int | None = Field(default=None, ge=-99, le=999)
    init_mod: int = Field(default=0, ge=-50, le=50)
    tie_breaker: int = Field(default=0, ge=-999, le=999)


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

    # 5e-family combat stats.
    hp_max: int = Field(default=10, ge=0, le=99999)
    hp_current: int = Field(default=10, ge=0, le=99999)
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
