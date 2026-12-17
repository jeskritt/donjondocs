"""
AI Helper Docstring
Purpose: Pure domain engine for multi-system Combat Encounter Difficulty calculation (zero DB or UI dependencies). Implements 6 calculators across all supported rule systems:
- `dnd2014_dmg`: D&D 5e (2014) DMG XP Thresholds, Encounter Multipliers (with <3 / >=6 party-size shifts), and Adventuring Day XP.
- `dnd2014_xanathar`: D&D 5e (2014) Xanathar's Guide Solo Monster CR and Multiple Monsters character-to-monster ratio tables.
- `dnd2024`: D&D 5e (2024 / SRD 5.2) Low / Moderate / High XP Budgets (no multiplier) and troubleshooting warnings.
- `a5e`: Level Up: Advanced 5e (Monstrous Menagerie Appendix D + Monstrous Menagerie II Appendices A & B — Tier 1 fractional CR step-up, Elite 2x CR / un-doubled max-CR cap, Horde 40%/20% CR & XP, Heroic advancement CR modifier, Friendly Ally CR x 3, Max Monster CR cap, and Encounter Points).
- `forge_of_foes`: Forge of Foes Lazy Encounter Benchmark (1/4 T1 or 1/2 T2+, optional Tier 3/4 scaling, analog tachometer gauge, and single-monster CR cap).
- `shadowdark`: Shadowdark RPG 1:1 Monster Level guideline by average party level with swarm/solo warnings.
Supports per-combatant `calc_inclusion` overrides (`auto`, `party`, `enemy`, `exclude`), Hidden Wave toggling, and automatic PC-roster detection with manual party fallback.
Interactions:
- `app.rule_systems.SheetStyle`: drives default calculator & allowed 5e cross-system options.
- `app.schemas.combat`: reads `CombatEncounterState`, `Combatant`, and `EncounterDifficultyConfig`.
- `app.ui.components.combat.difficulty_panel`: renders `DifficultyAssessment` in Setup Mode.
- `app.api.combat_routes`: serves `GET /api/combat/{encounter_id}/difficulty`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from typing import Any, Literal

from app.rule_systems import SheetStyle
from app.schemas.combat import (
    CombatEncounterState,
    Combatant,
    DifficultyCalculatorId,
    EncounterDifficultyConfig,
    MonsterRole,
)
from app.services.combat_conditions import resolve_style

DifficultySeverity = Literal[
    "none",
    "trivial",
    "easy",
    "medium",
    "hard",
    "deadly",
    "impossible",
]

# ---------------------------------------------------------------------------
# 1. Calculator Registry & System Mapping
# ---------------------------------------------------------------------------

CALCULATOR_LABELS: dict[DifficultyCalculatorId, str] = {
    "dnd2014_dmg": "D&D 2014 — DMG (XP & Multipliers)",
    "dnd2014_xanathar": "D&D 2014 — Xanathar's Guide",
    "dnd2024": "D&D 2024 — XP Budget",
    "a5e": "Level Up: A5e (MoMe + MoMe II)",
    "forge_of_foes": "Forge of Foes (Lazy Benchmark)",
    "shadowdark": "Shadowdark (1:1 Monster LV)",
    "draw_steel": "Draw Steel (ES / EV Budget)",
    "daggerheart": "Daggerheart (Battle Points)",
}

FIVE_E_CALCULATORS: tuple[DifficultyCalculatorId, ...] = (
    "dnd2014_dmg",
    "dnd2014_xanathar",
    "dnd2024",
    "a5e",
    "forge_of_foes",
)

_DEFAULT_CALCULATOR_BY_STYLE: dict[SheetStyle, DifficultyCalculatorId | None] = {
    SheetStyle.DND5E: "dnd2014_dmg",
    SheetStyle.DND5E_2024: "dnd2024",
    SheetStyle.A5E: "a5e",
    SheetStyle.VOIDRUNNER: "a5e",
    SheetStyle.UM5: "dnd2014_dmg",
    SheetStyle.CARBON: "dnd2014_dmg",
    SheetStyle.GENEFUNK: "dnd2014_dmg",
    SheetStyle.SHADOWDARK: "shadowdark",
    SheetStyle.SHADOWRUN_ANARCHY_2: None,
    SheetStyle.DRAW_STEEL: "draw_steel",
    SheetStyle.DAGGERHEART: "daggerheart",
}

_ALLOWED_CALCULATORS_BY_STYLE: dict[SheetStyle, tuple[DifficultyCalculatorId, ...]] = {
    SheetStyle.DND5E: FIVE_E_CALCULATORS,
    SheetStyle.DND5E_2024: FIVE_E_CALCULATORS,
    SheetStyle.A5E: FIVE_E_CALCULATORS,
    SheetStyle.VOIDRUNNER: FIVE_E_CALCULATORS,
    SheetStyle.UM5: FIVE_E_CALCULATORS,
    SheetStyle.CARBON: FIVE_E_CALCULATORS,
    SheetStyle.GENEFUNK: FIVE_E_CALCULATORS,
    SheetStyle.SHADOWDARK: ("shadowdark",),
    SheetStyle.SHADOWRUN_ANARCHY_2: (),
    SheetStyle.DRAW_STEEL: ("draw_steel",),
    SheetStyle.DAGGERHEART: ("daggerheart",),
}


def default_calculator_for_style(style_or_str: SheetStyle | str | None) -> DifficultyCalculatorId | None:
    """Return the default difficulty calculator for `style_or_str`, or `None` if unsupported."""
    return _DEFAULT_CALCULATOR_BY_STYLE.get(resolve_style(style_or_str))


def calculators_for_style(style_or_str: SheetStyle | str | None) -> tuple[DifficultyCalculatorId, ...]:
    """Return all allowed difficulty calculators for `style_or_str`."""
    return _ALLOWED_CALCULATORS_BY_STYLE.get(resolve_style(style_or_str), ())


def supports_difficulty_calculator(style_or_str: SheetStyle | str | None) -> bool:
    """Return True if `style_or_str` supports an encounter difficulty calculator."""
    return default_calculator_for_style(style_or_str) is not None


def is_shadowdark_style(style_or_str: SheetStyle | str | None) -> bool:
    """Return True if the encounter uses Shadowdark RPG rules."""
    return resolve_style(style_or_str) == SheetStyle.SHADOWDARK


def is_draw_steel_style_calc(style_or_str: SheetStyle | str | None) -> bool:
    """Return True if the encounter uses Draw Steel ES/EV encounter building rules."""
    return resolve_style(style_or_str) == SheetStyle.DRAW_STEEL


def is_daggerheart_style_calc(style_or_str: SheetStyle | str | None) -> bool:
    """Return True if the encounter uses Daggerheart Battle Points rules."""
    return resolve_style(style_or_str) == SheetStyle.DAGGERHEART


def is_a5e_style(style_or_str: SheetStyle | str | None) -> bool:
    """Return True if the encounter uses Level Up: A5e or Voidrunner rules."""
    return resolve_style(style_or_str) in (SheetStyle.A5E, SheetStyle.VOIDRUNNER)


def resolve_calculator_id(
    style_or_str: SheetStyle | str | None,
    requested: DifficultyCalculatorId | None = None,
) -> DifficultyCalculatorId | None:
    """Resolve the active calculator ID for `style_or_str`, validating cross-system compatibility."""
    allowed = calculators_for_style(style_or_str)
    if not allowed:
        return None
    if requested is not None and requested in allowed:
        return requested
    return default_calculator_for_style(style_or_str)


# ---------------------------------------------------------------------------
# 2. Canonical CR, XP & Rulebook Lookup Tables
# ---------------------------------------------------------------------------

CR_OPTIONS: tuple[str, ...] = (
    "0",
    "1/8",
    "1/4",
    "1/2",
    *(str(i) for i in range(1, 31)),
)

CR_TO_FLOAT: dict[str, float] = {
    "0": 0.0,
    "1/8": 0.125,
    "1/4": 0.25,
    "1/2": 0.5,
    **{str(i): float(i) for i in range(1, 31)},
}

CR_TO_XP: dict[str, int] = {
    "0": 10,
    "1/8": 25,
    "1/4": 50,
    "1/2": 100,
    "1": 200,
    "2": 450,
    "3": 700,
    "4": 1100,
    "5": 1800,
    "6": 2300,
    "7": 2900,
    "8": 3900,
    "9": 5000,
    "10": 5900,
    "11": 7200,
    "12": 8400,
    "13": 10000,
    "14": 11500,
    "15": 13000,
    "16": 15000,
    "17": 18000,
    "18": 20000,
    "19": 22000,
    "20": 25000,
    "21": 33000,
    "22": 41000,
    "23": 50000,
    "24": 62000,
    "25": 75000,
    "26": 90000,
    "27": 105000,
    "28": 120000,
    "29": 135000,
    "30": 155000,
}

_FLOAT_TO_CANONICAL_CR: tuple[tuple[float, str], ...] = tuple(
    (v, k) for k, v in CR_TO_FLOAT.items()
)

# D&D 2014 DMG (p.82) — XP Thresholds per Character Level: (Easy, Medium, Hard, Deadly)
DMG_2014_THRESHOLDS: dict[int, tuple[int, int, int, int]] = {
    1: (25, 50, 75, 100),
    2: (50, 100, 150, 200),
    3: (75, 150, 225, 400),
    4: (125, 250, 375, 500),
    5: (250, 500, 750, 1100),
    6: (300, 600, 900, 1400),
    7: (350, 750, 1100, 1700),
    8: (450, 900, 1400, 2100),
    9: (550, 1100, 1600, 2400),
    10: (600, 1200, 1900, 2800),
    11: (800, 1600, 2400, 3600),
    12: (1000, 2000, 3000, 4500),
    13: (1100, 2200, 3400, 5100),
    14: (1250, 2500, 3800, 5700),
    15: (1400, 2800, 4300, 6400),
    16: (1600, 3200, 4800, 7200),
    17: (2000, 3900, 5900, 8800),
    18: (2100, 4200, 6300, 9500),
    19: (2400, 4900, 7300, 10900),
    20: (2800, 5700, 8500, 12700),
}

# D&D 2014 DMG (p.84) — Adjusted XP per Adventuring Day per Character Level
DMG_2014_DAILY_XP: dict[int, int] = {
    1: 300,
    2: 600,
    3: 1200,
    4: 1700,
    5: 3500,
    6: 4000,
    7: 5000,
    8: 6000,
    9: 7500,
    10: 9000,
    11: 10500,
    12: 11500,
    13: 13500,
    14: 15000,
    15: 18000,
    16: 20000,
    17: 25000,
    18: 27000,
    19: 30000,
    20: 40000,
}

# D&D 2014 DMG (p.82-83) — Encounter Multipliers Ladder
_DMG_2014_MULT_LADDER: tuple[float, ...] = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0)

# D&D 2024 / SRD 5.2 (p.202) — XP Budget per Character Level: (Low, Moderate, High)
DND_2024_BUDGETS: dict[int, tuple[int, int, int]] = {
    1: (50, 75, 100),
    2: (100, 150, 200),
    3: (150, 225, 400),
    4: (250, 375, 500),
    5: (500, 750, 1100),
    6: (600, 1000, 1400),
    7: (750, 1300, 1700),
    8: (1000, 1700, 2100),
    9: (1300, 2000, 2600),
    10: (1600, 2300, 3100),
    11: (1900, 2900, 4100),
    12: (2200, 3700, 4700),
    13: (2600, 4200, 5400),
    14: (2900, 4900, 6200),
    15: (3300, 5400, 7800),
    16: (3800, 6100, 9800),
    17: (4500, 7200, 11700),
    18: (5000, 8700, 14200),
    19: (5500, 10700, 17200),
    20: (6400, 13200, 22000),
}

# Xanathar's Guide (p.89) — Solo Monster Optimal CR by Character Level: {party_size: cr}
XGE_SOLO_CR: dict[int, tuple[int, int, int]] = {
    # level: (4_chars, 5_chars, 6_chars)
    1: (1, 2, 2),
    2: (2, 3, 4),
    3: (3, 4, 5),
    4: (4, 5, 6),
    5: (7, 8, 9),
    6: (8, 9, 10),
    7: (9, 10, 11),
    8: (10, 11, 12),
    9: (11, 12, 13),
    10: (12, 13, 14),
    11: (13, 14, 15),
    12: (15, 16, 17),
    13: (16, 17, 18),
    14: (17, 18, 19),
    15: (18, 19, 20),
    16: (19, 20, 21),
    17: (20, 21, 22),
    18: (20, 21, 22),
    19: (21, 22, 23),
    20: (22, 23, 24),
}

# Xanathar's Guide (p.91) — Multiple Monsters Ratio Tables
# Stored as `{pc_level: {cr_str: pc_equivalents_per_single_monster}}`
# Ratio `A:B` (A characters : B monsters) => 1 monster = A / B PC-equivalents.
XGE_MULTI_RATIOS: dict[int, dict[str, float]] = {
    # 1st–5th Level
    1: {"1/8": 1 / 2, "1/4": 1.0, "1/2": 3.0, "1": 5.0},
    2: {"1/8": 1 / 3, "1/4": 1 / 2, "1/2": 1.0, "1": 3.0, "2": 6.0},
    3: {"1/8": 1 / 5, "1/4": 1 / 2, "1/2": 1.0, "1": 2.0, "2": 4.0, "3": 6.0},
    4: {"1/8": 1 / 8, "1/4": 1 / 4, "1/2": 1 / 2, "1": 1.0, "2": 2.0, "3": 4.0, "4": 6.0},
    5: {
        "1/8": 1 / 12,
        "1/4": 1 / 8,
        "1/2": 1 / 4,
        "1": 1 / 2,
        "2": 1.0,
        "3": 2.0,
        "4": 3.0,
        "5": 5.0,
        "6": 6.0,
    },
    # 6th–10th Level
    6: {
        "1/8": 1 / 12,
        "1/4": 1 / 9,
        "1/2": 1 / 5,
        "1": 1 / 2,
        "2": 1.0,
        "3": 2.0,
        "4": 2.0,
        "5": 4.0,
        "6": 5.0,
        "7": 6.0,
    },
    7: {
        "1/8": 1 / 12,
        "1/4": 1 / 12,
        "1/2": 1 / 6,
        "1": 1 / 3,
        "2": 1.0,
        "3": 1.0,
        "4": 2.0,
        "5": 3.0,
        "6": 4.0,
        "7": 5.0,
    },
    8: {
        "1/8": 1 / 12,
        "1/4": 1 / 12,
        "1/2": 1 / 7,
        "1": 1 / 4,
        "2": 1 / 2,
        "3": 1.0,
        "4": 2.0,
        "5": 3.0,
        "6": 3.0,
        "7": 4.0,
        "8": 6.0,
    },
    9: {
        "1/8": 1 / 12,
        "1/4": 1 / 12,
        "1/2": 1 / 8,
        "1": 1 / 4,
        "2": 1 / 2,
        "3": 1.0,
        "4": 1.0,
        "5": 2.0,
        "6": 3.0,
        "7": 4.0,
        "8": 5.0,
        "9": 6.0,
    },
    10: {
        "1/8": 1 / 12,
        "1/4": 1 / 12,
        "1/2": 1 / 10,
        "1": 1 / 5,
        "2": 1 / 2,
        "3": 1.0,
        "4": 1.0,
        "5": 2.0,
        "6": 2.0,
        "7": 3.0,
        "8": 4.0,
        "9": 5.0,
        "10": 6.0,
    },
    # 11th–15th Level
    11: {
        "1": 1 / 6,
        "2": 1 / 3,
        "3": 1 / 2,
        "4": 1.0,
        "5": 2.0,
        "6": 2.0,
        "7": 2.0,
        "8": 3.0,
        "9": 4.0,
        "10": 5.0,
        "11": 6.0,
    },
    12: {
        "1": 1 / 8,
        "2": 1 / 3,
        "3": 1 / 2,
        "4": 1.0,
        "5": 1.0,
        "6": 2.0,
        "7": 2.0,
        "8": 3.0,
        "9": 3.0,
        "10": 4.0,
        "11": 5.0,
        "12": 6.0,
    },
    13: {
        "1": 1 / 9,
        "2": 1 / 4,
        "3": 1 / 2,
        "4": 1 / 2,
        "5": 1.0,
        "6": 1.0,
        "7": 2.0,
        "8": 2.0,
        "9": 3.0,
        "10": 3.0,
        "11": 4.0,
        "12": 5.0,
        "13": 6.0,
    },
    14: {
        "1": 1 / 10,
        "2": 1 / 4,
        "3": 1 / 3,
        "4": 1 / 2,
        "5": 1.0,
        "6": 1.0,
        "7": 2.0,
        "8": 2.0,
        "9": 3.0,
        "10": 3.0,
        "11": 4.0,
        "12": 4.0,
        "13": 5.0,
        "14": 6.0,
    },
    15: {
        "1": 1 / 12,
        "2": 1 / 5,
        "3": 1 / 3,
        "4": 1 / 2,
        "5": 1.0,
        "6": 1.0,
        "7": 1.0,
        "8": 2.0,
        "9": 2.0,
        "10": 3.0,
        "11": 3.0,
        "12": 4.0,
        "13": 5.0,
        "14": 5.0,
        "15": 6.0,
    },
    # 16th–20th Level
    16: {
        "2": 1 / 5,
        "3": 1 / 3,
        "4": 1 / 2,
        "5": 1.0,
        "6": 1.0,
        "7": 1.0,
        "8": 2.0,
        "9": 2.0,
        "10": 2.0,
        "11": 3.0,
        "12": 4.0,
        "13": 4.0,
        "14": 5.0,
        "15": 5.0,
        "16": 6.0,
    },
    17: {
        "2": 1 / 7,
        "3": 1 / 4,
        "4": 1 / 3,
        "5": 1 / 2,
        "6": 1.0,
        "7": 1.0,
        "8": 1.0,
        "9": 2.0,
        "10": 2.0,
        "11": 2.0,
        "12": 3.0,
        "13": 3.0,
        "14": 4.0,
        "15": 4.0,
        "16": 5.0,
        "17": 6.0,
    },
    18: {
        "2": 1 / 7,
        "3": 1 / 5,
        "4": 1 / 3,
        "5": 1 / 2,
        "6": 1.0,
        "7": 1.0,
        "8": 1.0,
        "9": 2.0,
        "10": 2.0,
        "11": 2.0,
        "12": 3.0,
        "13": 3.0,
        "14": 4.0,
        "15": 4.0,
        "16": 5.0,
        "17": 6.0,
        "18": 6.0,
    },
    19: {
        "2": 1 / 8,
        "3": 1 / 5,
        "4": 1 / 3,
        "5": 1 / 2,
        "6": 1 / 2,
        "7": 1.0,
        "8": 1.0,
        "9": 1.0,
        "10": 2.0,
        "11": 2.0,
        "12": 2.0,
        "13": 3.0,
        "14": 3.0,
        "15": 4.0,
        "16": 4.0,
        "17": 5.0,
        "18": 6.0,
        "19": 6.0,
    },
    20: {
        "2": 1 / 9,
        "3": 1 / 6,
        "4": 1 / 4,
        "5": 1 / 2,
        "6": 1 / 2,
        "7": 1.0,
        "8": 1.0,
        "9": 1.0,
        "10": 1.0,
        "11": 2.0,
        "12": 2.0,
        "13": 2.0,
        "14": 3.0,
        "15": 3.0,
        "16": 4.0,
        "17": 4.0,
        "18": 5.0,
        "19": 5.0,
        "20": 6.0,
    },
}

# A5e MoMe (p.508) — Tier 1 (avg party level <= 4) Effective Encounter CR step-up
_A5E_TIER1_CR_STEP_UP: dict[str, float] = {
    "0": 0.125,
    "1/8": 0.25,
    "1/4": 0.5,
    "1/2": 1.0,
}


# ---------------------------------------------------------------------------
# 3. CR / Level Parsing & Formatting Helpers
# ---------------------------------------------------------------------------

FRAGILE_MONSTER_ROLES: frozenset[str] = frozenset({
    "horde",
    "minion_1hp",
    "minion_um5",
    "minion_um5_drone",
    "minion_mcdm",
})

MONSTER_ROLE_OPTIONS: dict[MonsterRole, str] = {
    "standard": "Standard",
    "minion_1hp": "1-HP Minion (4:1)",
    "minion_um5": "UM5 Minion (3:1)",
    "minion_um5_drone": "UM5 Drone Minion (4:1)",
    "minion_mcdm": "MCDM Minion (5/8/10:1)",
    "horde": "A5e Horde (40%/20%)",
    "elite": "A5e Elite (×2 CR)",
    "heroic": "A5e Heroic (+Lv)",
}


def is_fragile_role(role: str | None) -> bool:
    """Return True if `role` represents a fragile Horde or Minion scaling mode."""
    return (role or "").strip().lower() in FRAGILE_MONSTER_ROLES


def monster_role_badge_label(role: str | None, heroic_level: int = 0) -> str:
    """Return a concise UI badge label for non-standard `MonsterRole` values."""
    r = (role or "standard").strip().lower()
    if r == "elite":
        return "Elite"
    if r == "horde":
        return "Horde"
    if r == "heroic":
        return f"Heroic +{heroic_level}" if heroic_level > 0 else "Heroic"
    if r == "minion_1hp":
        return "1-HP Minion"
    if r == "minion_um5":
        return "UM5 Minion"
    if r == "minion_um5_drone":
        return "UM5 Drone"
    if r == "minion_mcdm":
        return "MCDM Minion"
    return ""


def _mcdm_minion_divisor(base_cr: float) -> int:
    """MCDM *Flee, Mortals!* minion-to-standard ratio: 5:1 (CR 0–4), 8:1 (CR 5–8), 10:1 (CR 9+)."""
    if base_cr <= 4.0:
        return 5
    if base_cr <= 8.0:
        return 8
    return 10


def _round_half_up(val: float) -> int:
    """Deterministic half-up rounding (e.g. 0.5 -> 1, 1.5 -> 2, 2.5 -> 3)."""
    return int(math.floor(val + 0.5 + 1e-9))

def normalize_cr(raw: str | int | float | None) -> str | None:
    """Normalize a raw CR value (`'CR 1/2'`, `'0.25'`, `2`, `' 10 '`) to canonical `CR_OPTIONS`."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        if val < 0:
            return None
        if abs(val - 0.125) < 0.01:
            return "1/8"
        if abs(val - 0.25) < 0.01:
            return "1/4"
        if abs(val - 0.5) < 0.01:
            return "1/2"
        ival = max(0, min(30, int(round(val))))
        return str(ival)

    s = str(raw).strip().upper()
    if not s or s in {"-", "—", "N/A", "NONE"}:
        return None
    if s.startswith("CR"):
        s = s[2:].strip(" :()")
    # Strip trailing parenthetical XP like "1/4 (50 XP)"
    if "(" in s:
        s = s[: s.index("(")].strip()
    if s in CR_TO_FLOAT:
        return s
    # Tolerate whitespace inside fractions like "1 / 4"
    compact = s.replace(" ", "")
    if compact in CR_TO_FLOAT:
        return compact
    # Decimal fallback ("0.125", "0.25", "0.5", "2.0")
    try:
        return normalize_cr(float(compact))
    except ValueError:
        return None


def cr_to_float(cr_str: str | None) -> float | None:
    """Convert a CR string to its numeric float value (`0.0`..`30.0`), or `None` if invalid."""
    norm = normalize_cr(cr_str)
    if norm is None:
        return None
    return CR_TO_FLOAT.get(norm)


def cr_to_xp(cr_str: str | None) -> int:
    """Return the standard 5e/A5e/2024 XP value for a CR string (0 if unset/invalid)."""
    norm = normalize_cr(cr_str)
    if norm is None:
        return 0
    return CR_TO_XP.get(norm, 0)


def float_to_nearest_cr_str(val: float) -> str:
    """Map a numeric CR (e.g. from Heroic advancement) to the closest canonical CR string."""
    if val <= 0:
        return "0"
    if val >= 30:
        return "30"
    best = min(_FLOAT_TO_CANONICAL_CR, key=lambda pair: abs(pair[0] - val))
    return best[1]


def format_cr_value(val: float) -> str:
    """Format a CR float cleanly (`0.125 -> '1/8'`, `2.0 -> '2'`, `2.4 -> '2.4'`)."""
    if abs(val) < 1e-6:
        return "0"
    if abs(val - 0.125) < 1e-4:
        return "1/8"
    if abs(val - 0.25) < 1e-4:
        return "1/4"
    if abs(val - 0.5) < 1e-4:
        return "1/2"
    if abs(val - 0.75) < 1e-4:
        return "3/4"
    if abs(val - round(val)) < 1e-4:
        return str(int(round(val)))
    return f"{val:.2f}".rstrip("0").rstrip(".")


def heroic_cr_modifier(heroic_level: int) -> int:
    """Return the A5e MoMe II (p.283) Challenge Modifier for `heroic_level` (`1..20`).

    Lv 1-2: +1, Lv 3-4: +2, ..., Lv 19-20: +10.
    """
    lv = max(0, min(20, int(heroic_level)))
    return 0 if lv <= 0 else (lv + 1) // 2


@dataclass(frozen=True)
class MonsterRatingDetail:
    """Full effective encounter-math breakdown for one 5e/A5e combatant."""

    effective_cr: float | None
    actual_cap_cr: float | None
    xp_exact: float
    xp: int
    body_weight: float
    scale_factor: float
    role_note: str


def compute_monster_rating_detail(
    cr_str: str | None,
    *,
    role: MonsterRole = "standard",
    heroic_level: int = 0,
    a5e_tier1: bool = False,
) -> MonsterRatingDetail:
    """Compute exact encounter CR, cap CR, fractional XP, DMG body weight, and note for one monster.

    Supported non-standard roles:
    - `elite`: A5e Elite (×2 CR/XP; un-doubled base CR for Max-CR cap; 1.0 DMG body).
    - `horde`: A5e Horde (MoMe II p.266: 40% CR/XP/body at CR 1–4 [5=2 std]; 20% at CR 5+ [5=1 std];
      CR < 1 treated as Standard).
    - `heroic`: A5e Heroic (MoMe II p.282–283: `floor(base_cr + (lv+1)//2)` for CR, cap CR, and XP).
    - `minion_1hp`: Classic 1-HP Minion (4:1 — 25% CR/XP/body).
    - `minion_um5`: Ultramodern5 Minion (p.268: 3:1 — 33.3% CR/XP/body).
    - `minion_um5_drone`: UM5 Minion with Drone *More Than Expected* trait (4:1 — 25% CR/XP/body).
    - `minion_mcdm`: MCDM *Flee, Mortals!* tiered Minion (5:1 CR 0–4, 8:1 CR 5–8, 10:1 CR 9+).
    """
    norm = normalize_cr(cr_str)
    if norm is None:
        return MonsterRatingDetail(None, None, 0.0, 0, 0.0, 1.0, "")

    base_cr = CR_TO_FLOAT[norm]
    base_xp = float(CR_TO_XP[norm])
    tier1_stepped = a5e_tier1 and norm in _A5E_TIER1_CR_STEP_UP
    stepped_cr = _A5E_TIER1_CR_STEP_UP[norm] if tier1_stepped else base_cr

    if role == "elite":
        return MonsterRatingDetail(
            effective_cr=base_cr * 2.0,
            actual_cap_cr=base_cr,
            xp_exact=base_xp * 2.0,
            xp=int(round(base_xp * 2.0)),
            body_weight=1.0,
            scale_factor=2.0,
            role_note="Elite (×2 CR/XP; base CR for cap)",
        )

    if role == "horde":
        if 1.0 <= base_cr <= 4.0:
            return MonsterRatingDetail(
                effective_cr=base_cr * 0.4,
                actual_cap_cr=base_cr,
                xp_exact=base_xp * 0.4,
                xp=int(round(base_xp * 0.4)),
                body_weight=0.4,
                scale_factor=0.4,
                role_note="Horde CR 1–4 (40% / 2:5)",
            )
        if 5.0 <= base_cr <= 20.0:
            return MonsterRatingDetail(
                effective_cr=base_cr * 0.2,
                actual_cap_cr=base_cr,
                xp_exact=base_xp * 0.2,
                xp=int(round(base_xp * 0.2)),
                body_weight=0.2,
                scale_factor=0.2,
                role_note="Horde CR 5–20 (20% / 1:5)",
            )
        if base_cr < 1.0:
            return MonsterRatingDetail(
                effective_cr=stepped_cr,
                actual_cap_cr=base_cr,
                xp_exact=base_xp,
                xp=int(round(base_xp)),
                body_weight=1.0,
                scale_factor=1.0,
                role_note="Horde < CR 1 (treated as Standard)",
            )
        return MonsterRatingDetail(
            effective_cr=base_cr * 0.2,
            actual_cap_cr=base_cr,
            xp_exact=base_xp * 0.2,
            xp=int(round(base_xp * 0.2)),
            body_weight=0.2,
            scale_factor=0.2,
            role_note="Horde CR 20+ (20% / 1:5)",
        )

    if role == "minion_1hp":
        factor = 0.25
        note = "1-HP Minion (25% / 1:4)" + ("; Tier 1 step-up" if tier1_stepped else "")
        return MonsterRatingDetail(
            effective_cr=stepped_cr * factor,
            actual_cap_cr=base_cr,
            xp_exact=base_xp * factor,
            xp=int(round(base_xp * factor)),
            body_weight=factor,
            scale_factor=factor,
            role_note=note,
        )

    if role == "minion_um5":
        factor = 1.0 / 3.0
        note = "UM5 Minion (33% / 1:3)" + ("; Tier 1 step-up" if tier1_stepped else "")
        return MonsterRatingDetail(
            effective_cr=stepped_cr * factor,
            actual_cap_cr=base_cr,
            xp_exact=base_xp * factor,
            xp=int(round(base_xp * factor)),
            body_weight=factor,
            scale_factor=factor,
            role_note=note,
        )

    if role == "minion_um5_drone":
        factor = 0.25
        note = "UM5 Drone Minion (25% / 1:4)" + ("; Tier 1 step-up" if tier1_stepped else "")
        return MonsterRatingDetail(
            effective_cr=stepped_cr * factor,
            actual_cap_cr=base_cr,
            xp_exact=base_xp * factor,
            xp=int(round(base_xp * factor)),
            body_weight=factor,
            scale_factor=factor,
            role_note=note,
        )

    if role == "minion_mcdm":
        div = _mcdm_minion_divisor(base_cr)
        factor = 1.0 / float(div)
        pct_txt = "12.5%" if div == 8 else f"{100 // div}%"
        note = f"MCDM Minion ({pct_txt} / 1:{div})" + ("; Tier 1 step-up" if tier1_stepped else "")
        return MonsterRatingDetail(
            effective_cr=stepped_cr * factor,
            actual_cap_cr=base_cr,
            xp_exact=base_xp * factor,
            xp=int(round(base_xp * factor)),
            body_weight=factor,
            scale_factor=factor,
            role_note=note,
        )

    if role == "heroic" and heroic_level > 0:
        mod = heroic_cr_modifier(heroic_level)
        # MoMe II p.282: "The adjusted Challenge Rating is rounded down (e.g. CR 1/2 + 1 = CR 1)."
        adj_cr = float(math.floor(base_cr + mod))
        adj_key = float_to_nearest_cr_str(adj_cr)
        adj_xp = float(CR_TO_XP.get(adj_key, int(base_xp)))
        note = f"Heroic Lv {heroic_level} (+{mod} CR → CR {format_cr_value(adj_cr)})"
        return MonsterRatingDetail(
            effective_cr=adj_cr,
            actual_cap_cr=adj_cr,
            xp_exact=adj_xp,
            xp=int(round(adj_xp)),
            body_weight=1.0,
            scale_factor=1.0,
            role_note=note,
        )

    if tier1_stepped:
        return MonsterRatingDetail(
            effective_cr=stepped_cr,
            actual_cap_cr=base_cr,
            xp_exact=base_xp,
            xp=int(round(base_xp)),
            body_weight=1.0,
            scale_factor=1.0,
            role_note=f"Tier 1 step-up → CR {format_cr_value(stepped_cr)}",
        )

    return MonsterRatingDetail(
        effective_cr=base_cr,
        actual_cap_cr=base_cr,
        xp_exact=base_xp,
        xp=int(round(base_xp)),
        body_weight=1.0,
        scale_factor=1.0,
        role_note="",
    )


def compute_monster_effective_rating(
    cr_str: str | None,
    *,
    role: MonsterRole = "standard",
    heroic_level: int = 0,
    a5e_tier1: bool = False,
) -> tuple[float | None, float | None, int, str]:
    """Compute `(effective_cr, actual_cap_cr, xp, role_note)` for one 5e/A5e monster.

    - `effective_cr`: CR used for Encounter CR totals (doubled for Elite, 0.4x/0.2x for Horde,
      1/4 for 1-HP/UM5 Drone Minions, 1/3 for UM5 Minions, 1/5–1/10 for MCDM Minions,
      stepped up in A5e Tier 1, or `floor(base_cr + mod)` for Heroic).
    - `actual_cap_cr`: CR used for single-monster Max CR cap checks (un-doubled for Elite per
      A5e MoMe p.510; leveled CR for Heroic).
    - `xp`: Rounded XP adjusted for the monster's role.
    """
    d = compute_monster_rating_detail(
        cr_str, role=role, heroic_level=heroic_level, a5e_tier1=a5e_tier1
    )
    return d.effective_cr, d.actual_cap_cr, d.xp, d.role_note


# ---------------------------------------------------------------------------
# 4. Assessment Output Dataclasses
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DifficultyThreshold:
    """One labeled tier marker along a calculator's difficulty scale."""

    label: str
    value: float
    unit: str
    severity: DifficultySeverity
    reached: bool = False


@dataclass(frozen=True)
class CombatantContribution:
    """Row in the expandable breakdown drawer showing how a combatant affects the score."""

    combatant_id: str
    name: str
    disposition: str
    visible: bool
    calc_inclusion: str
    resolved_side: Literal["party_pc", "party_ally", "enemy", "hidden", "excluded"]
    raw_rating: str
    role: str = "standard"
    heroic_level: int = 0
    effective_value: float = 0.0
    effective_label: str = "—"
    xp: int = 0
    note: str = ""


@dataclass(frozen=True)
class DifficultyAssessment:
    """Complete structured encounter difficulty evaluation for UI and REST API."""

    supported: bool
    calculator_id: DifficultyCalculatorId | None = None
    calculator_label: str = ""
    default_calculator_id: DifficultyCalculatorId | None = None
    available_calculators: tuple[DifficultyCalculatorId, ...] = ()

    # Party context
    party_source: Literal["auto", "manual_fallback", "manual"] = "manual_fallback"
    party_levels: tuple[int, ...] = ()
    party_summary: str = ""
    ally_count: int = 0

    # Enemy context
    enemy_count: int = 0
    rated_enemy_count: int = 0
    hidden_enemy_count: int = 0
    unrated_enemy_names: tuple[str, ...] = ()
    unrated_pc_names: tuple[str, ...] = ()

    # Headline result
    difficulty_label: str = "No Enemies"
    severity: DifficultySeverity = "none"
    primary_metric_label: str = ""
    primary_value: float = 0.0
    primary_target: float = 0.0
    gauge_pct: float = 0.0  # 0..100+ visual fill percentage

    thresholds: tuple[DifficultyThreshold, ...] = ()
    secondary_metrics: tuple[tuple[str, str], ...] = ()
    warnings: tuple[str, ...] = ()
    contributions: tuple[CombatantContribution, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-safe dictionary for REST API responses."""
        return asdict(self)


# ---------------------------------------------------------------------------
# 5. Combatant Side Resolution
# ---------------------------------------------------------------------------

@dataclass
class _ResolvedRoster:
    party_pcs: list[Combatant] = field(default_factory=list)
    party_allies: list[Combatant] = field(default_factory=list)
    enemies: list[Combatant] = field(default_factory=list)
    hidden_enemies: list[Combatant] = field(default_factory=list)
    excluded: list[Combatant] = field(default_factory=list)
    unrated_pcs: list[Combatant] = field(default_factory=list)
    unrated_enemies: list[Combatant] = field(default_factory=list)


def _classify_combatants(
    state: CombatEncounterState,
    *,
    calc_id: DifficultyCalculatorId,
    include_hidden: bool,
) -> _ResolvedRoster:
    roster = _ResolvedRoster()
    shadowdark = calc_id == "shadowdark"
    draw_steel = calc_id == "draw_steel"
    daggerheart = calc_id == "daggerheart"
    a5e = calc_id == "a5e"

    for c in state.combatants:
        inc = c.calc_inclusion
        if inc == "exclude":
            roster.excluded.append(c)
            continue

        # Daggerheart Scene Environments cost 0 BP and are never unrated enemies/PCs.
        if daggerheart and c.dh.adv_type == "environment":
            if c.visible or include_hidden:
                roster.excluded.append(c)
            else:
                roster.hidden_enemies.append(c)
            continue

        if inc == "party" or (inc == "auto" and c.disposition == "friendly"):
            if c.level is not None:
                roster.party_pcs.append(c)
            elif not shadowdark and not draw_steel and not daggerheart and normalize_cr(c.cr) is not None:
                if a5e or inc == "party":
                    roster.party_allies.append(c)
                else:
                    # Friendly CR-only pets/familiars in non-A5e auto mode don't inflate PC count.
                    roster.excluded.append(c)
            else:
                roster.unrated_pcs.append(c)
            continue

        if inc == "enemy" or (inc == "auto" and c.disposition == "enemy"):
            if not c.visible and not include_hidden:
                roster.hidden_enemies.append(c)
                continue
            if daggerheart:
                has_rating = c.dh.adv_type != "hero"
            elif draw_steel:
                has_rating = int(c.ds.ev or 0) > 0
            elif shadowdark:
                has_rating = c.level is not None
            else:
                has_rating = normalize_cr(c.cr) is not None
            if has_rating:
                roster.enemies.append(c)
            else:
                roster.unrated_enemies.append(c)
            continue

        # Neutral in "auto" mode -> excluded by default.
        roster.excluded.append(c)

    return roster


def _resolve_party_levels(
    roster: _ResolvedRoster,
    cfg: EncounterDifficultyConfig,
    *,
    calc_id: DifficultyCalculatorId,
) -> tuple[list[int], Literal["auto", "manual_fallback", "manual"], list[tuple[Combatant, int]]]:
    """Return `(pc_levels, party_source, explicit_non_a5e_allies)`."""
    if cfg.party_mode == "manual":
        lv = max(1 if calc_id != "shadowdark" else 0, min(20, int(cfg.manual_party_level)))
        sz = max(1, min(20, int(cfg.manual_party_size)))
        return [lv] * sz, "manual", []

    levels: list[int] = [max(0 if calc_id == "shadowdark" else 1, min(20, int(c.level or 0))) for c in roster.party_pcs]
    explicit_allies: list[tuple[Combatant, int]] = []
    if calc_id != "a5e" and calc_id != "shadowdark":
        for ally in roster.party_allies:
            eff_cr, _, _, _ = compute_monster_effective_rating(
                ally.cr, role=ally.monster_role, heroic_level=ally.heroic_level
            )
            approx_lv = max(1, min(20, int(round(eff_cr or 1.0))))
            levels.append(approx_lv)
            explicit_allies.append((ally, approx_lv))

    if levels or (calc_id == "a5e" and roster.party_allies):
        return levels, "auto", explicit_allies

    lv = max(1 if calc_id != "shadowdark" else 0, min(20, int(cfg.manual_party_level)))
    sz = max(1, min(20, int(cfg.manual_party_size)))
    return [lv] * sz, "manual_fallback", []


def _format_party_summary(
    party_levels: list[int],
    party_source: Literal["auto", "manual_fallback", "manual"],
    *,
    ally_count: int = 0,
    a5e_ally_tpl: float = 0.0,
) -> str:
    n = len(party_levels)
    if n == 0:
        base = "0 PCs"
    elif len(set(party_levels)) == 1:
        base = f"{n} PC{'s' if n != 1 else ''} (Lv {party_levels[0]})"
    else:
        lv_txt = ", ".join(str(x) for x in party_levels[:6])
        if n > 6:
            lv_txt += ", …"
        base = f"{n} PCs (Lv {lv_txt})"

    if ally_count > 0 and a5e_ally_tpl > 0:
        base += f" + {ally_count} Ally (+{format_cr_value(a5e_ally_tpl)} TPL)"
    elif ally_count > 0:
        base += f" (incl. {ally_count} Ally)"

    if party_source == "manual":
        return f"Custom: {base}"
    if party_source == "manual_fallback":
        return f"Default: {base}"
    return f"Roster: {base}"


def _build_base_contributions(
    roster: _ResolvedRoster,
    *,
    calc_id: DifficultyCalculatorId,
    party_source: Literal["auto", "manual_fallback", "manual"],
    a5e_tier1: bool = False,
) -> list[CombatantContribution]:
    """Build non-enemy contribution rows (PCs, allies, hidden, excluded, unrated)."""
    rows: list[CombatantContribution] = []
    shadowdark = calc_id == "shadowdark"
    a5e = calc_id == "a5e"

    for c in roster.party_pcs:
        note = "Ignored (Custom party active)" if party_source == "manual" else "Party PC"
        rows.append(
            CombatantContribution(
                combatant_id=c.id,
                name=c.name,
                disposition=c.disposition,
                visible=c.visible,
                calc_inclusion=c.calc_inclusion,
                resolved_side="party_pc",
                raw_rating=f"Lv {c.level}",
                effective_value=float(c.level or 0),
                effective_label=f"Lv {c.level}",
                note=note,
            )
        )

    for c in roster.party_allies:
        eff_cr, _, xp, role_note = compute_monster_effective_rating(
            c.cr, role=c.monster_role, heroic_level=c.heroic_level, a5e_tier1=False
        )
        if a5e:
            tpl_add = (eff_cr or 0.0) * 3.0
            note = f"A5e Ally (CR × 3 = +{format_cr_value(tpl_add)} TPL)"
            if role_note:
                note = f"{role_note}; {note}"
            rows.append(
                CombatantContribution(
                    combatant_id=c.id,
                    name=c.name,
                    disposition=c.disposition,
                    visible=c.visible,
                    calc_inclusion=c.calc_inclusion,
                    resolved_side="party_ally",
                    raw_rating=f"CR {normalize_cr(c.cr)}",
                    role=c.monster_role,
                    heroic_level=c.heroic_level,
                    effective_value=tpl_add,
                    effective_label=f"+{format_cr_value(tpl_add)} TPL",
                    xp=xp,
                    note="Ignored (Custom party active)" if party_source == "manual" else note,
                )
            )
        else:
            approx_lv = max(1, min(20, int(round(eff_cr or 1.0))))
            rows.append(
                CombatantContribution(
                    combatant_id=c.id,
                    name=c.name,
                    disposition=c.disposition,
                    visible=c.visible,
                    calc_inclusion=c.calc_inclusion,
                    resolved_side="party_ally",
                    raw_rating=f"CR {normalize_cr(c.cr)}",
                    role=c.monster_role,
                    heroic_level=c.heroic_level,
                    effective_value=float(approx_lv),
                    effective_label=f"≈ Lv {approx_lv}",
                    xp=xp,
                    note="Ignored (Custom party active)" if party_source == "manual" else f"Ally CR → approx. Lv {approx_lv}",
                )
            )

    for c in roster.unrated_pcs:
        rows.append(
            CombatantContribution(
                combatant_id=c.id,
                name=c.name,
                disposition=c.disposition,
                visible=c.visible,
                calc_inclusion=c.calc_inclusion,
                resolved_side="party_pc",
                raw_rating="Unset",
                note="Missing PC Level (set in Edit to include)",
            )
        )

    for c in roster.unrated_enemies:
        rows.append(
            CombatantContribution(
                combatant_id=c.id,
                name=c.name,
                disposition=c.disposition,
                visible=c.visible,
                calc_inclusion=c.calc_inclusion,
                resolved_side="enemy",
                raw_rating="LV ?" if shadowdark else "CR ?",
                note="Missing LV (not counted)" if shadowdark else "Missing CR (not counted)",
            )
        )

    for c in roster.hidden_enemies:
        rating_s = (
            f"LV {c.level}" if (shadowdark and c.level is not None)
            else (f"CR {normalize_cr(c.cr)}" if normalize_cr(c.cr) is not None else "Unset")
        )
        rows.append(
            CombatantContribution(
                combatant_id=c.id,
                name=c.name,
                disposition=c.disposition,
                visible=c.visible,
                calc_inclusion=c.calc_inclusion,
                resolved_side="hidden",
                raw_rating=rating_s,
                role=c.monster_role,
                heroic_level=c.heroic_level,
                note="Hidden Wave (excluded)",
            )
        )

    for c in roster.excluded:
        rating_s = (
            f"LV {c.level}" if (shadowdark and c.level is not None)
            else (
                f"CR {normalize_cr(c.cr)}"
                if normalize_cr(c.cr) is not None
                else (f"Lv {c.level}" if c.level is not None else "—")
            )
        )
        if c.calc_inclusion == "exclude":
            note = "Excluded manually"
        elif c.disposition == "friendly" and normalize_cr(c.cr) is not None:
            note = "Friendly ally/pet (set to Party to count)"
        else:
            note = "Neutral (excluded by default)"
        rows.append(
            CombatantContribution(
                combatant_id=c.id,
                name=c.name,
                disposition=c.disposition,
                visible=c.visible,
                calc_inclusion=c.calc_inclusion,
                resolved_side="excluded",
                raw_rating=rating_s,
                role=c.monster_role,
                heroic_level=c.heroic_level,
                note=note,
            )
        )

    return rows


# ---------------------------------------------------------------------------
# 6. Individual Calculator Implementations
# ---------------------------------------------------------------------------

def _dmg2014_multiplier(enemy_count: int, party_size: int) -> float:
    if enemy_count <= 0:
        return 1.0
    if enemy_count == 1:
        idx = 1  # 1.0
    elif enemy_count == 2:
        idx = 2  # 1.5
    elif enemy_count <= 6:
        idx = 3  # 2.0
    elif enemy_count <= 10:
        idx = 4  # 2.5
    elif enemy_count <= 14:
        idx = 5  # 3.0
    else:
        idx = 6  # 4.0

    if party_size < 3:
        idx = min(len(_DMG_2014_MULT_LADDER) - 1, idx + 1)
    elif party_size >= 6:
        idx = max(0, idx - 1)
    return _DMG_2014_MULT_LADDER[idx]


def _eval_dnd2014_dmg(
    roster: _ResolvedRoster,
    party_levels: list[int],
    party_source: Literal["auto", "manual_fallback", "manual"],
    base_kwargs: dict[str, Any],
) -> DifficultyAssessment:
    clamped = [max(1, min(20, lv)) for lv in party_levels] or [1]
    easy = sum(DMG_2014_THRESHOLDS[lv][0] for lv in clamped)
    medium = sum(DMG_2014_THRESHOLDS[lv][1] for lv in clamped)
    hard = sum(DMG_2014_THRESHOLDS[lv][2] for lv in clamped)
    deadly = sum(DMG_2014_THRESHOLDS[lv][3] for lv in clamped)
    daily = sum(DMG_2014_DAILY_XP[lv] for lv in clamped)
    avg_level = sum(clamped) / len(clamped)

    enemy_rows: list[CombatantContribution] = []
    raw_xp_exact = 0.0
    effective_bodies = 0.0
    warnings: list[str] = []
    high_cr_names: list[str] = []
    high_cr_fragile_names: list[str] = []

    for c in roster.enemies:
        detail = compute_monster_rating_detail(
            c.cr, role=c.monster_role, heroic_level=c.heroic_level
        )
        raw_xp_exact += detail.xp_exact
        effective_bodies += detail.body_weight
        if detail.actual_cap_cr is not None and detail.actual_cap_cr > avg_level:
            tag = f"{c.name} (CR {format_cr_value(detail.actual_cap_cr)})"
            if is_fragile_role(c.monster_role):
                high_cr_fragile_names.append(tag)
            else:
                high_cr_names.append(tag)
        enemy_rows.append(
            CombatantContribution(
                combatant_id=c.id,
                name=c.name,
                disposition=c.disposition,
                visible=c.visible,
                calc_inclusion=c.calc_inclusion,
                resolved_side="enemy",
                raw_rating=f"CR {normalize_cr(c.cr)}",
                role=c.monster_role,
                heroic_level=c.heroic_level,
                effective_value=detail.xp_exact,
                effective_label=f"{detail.xp:,} XP",
                xp=detail.xp,
                note=detail.role_note,
            )
        )

    raw_xp = int(round(raw_xp_exact))
    eff_foe_count = max(1, _round_half_up(effective_bodies)) if roster.enemies else 0
    mult = _dmg2014_multiplier(eff_foe_count, len(clamped))
    adj_xp = int(round(raw_xp_exact * mult))

    if not roster.enemies:
        label, sev = "No Enemies", "none"
    elif adj_xp >= deadly:
        label, sev = "Deadly", "deadly"
    elif adj_xp >= hard:
        label, sev = "Hard", "hard"
    elif adj_xp >= medium:
        label, sev = "Medium", "medium"
    elif adj_xp >= easy:
        label, sev = "Easy", "easy"
    else:
        label, sev = "Trivial", "trivial"

    if high_cr_names:
        warnings.append(
            f"Monster CR exceeds avg party level ({avg_level:.1f}): {', '.join(high_cr_names[:3])}"
            + ("…" if len(high_cr_names) > 3 else "")
            + " — risk of one-shotting a PC."
        )
    if high_cr_fragile_names:
        warnings.append(
            f"Horde/Minion base CR exceeds avg party level ({avg_level:.1f}): {', '.join(high_cr_fragile_names[:3])}"
            + ("…" if len(high_cr_fragile_names) > 3 else "")
            + " — fragile HP, but attacks may hit hard."
        )

    thresholds = (
        DifficultyThreshold("Easy", float(easy), "XP", "easy", adj_xp >= easy),
        DifficultyThreshold("Medium", float(medium), "XP", "medium", adj_xp >= medium),
        DifficultyThreshold("Hard", float(hard), "XP", "hard", adj_xp >= hard),
        DifficultyThreshold("Deadly", float(deadly), "XP", "deadly", adj_xp >= deadly),
    )
    daily_pct = (adj_xp / daily * 100.0) if daily > 0 else 0.0
    gauge_pct = min(130.0, (adj_xp / deadly * 100.0)) if deadly > 0 else 0.0

    if roster.enemies and abs(effective_bodies - len(roster.enemies)) > 1e-6:
        eff_s = f"{effective_bodies:.2f}".rstrip("0").rstrip(".")
        mult_desc = f"×{mult:g} ({eff_s} eff. foes / {len(roster.enemies)} bodies, {len(clamped)} PCs)"
    else:
        mult_desc = f"×{mult:g} ({len(roster.enemies)} foe{'s' if len(roster.enemies) != 1 else ''}, {len(clamped)} PCs)"

    secondary = (
        ("Raw XP", f"{raw_xp:,} XP ({raw_xp // len(clamped):,}/PC)"),
        ("Multiplier", mult_desc),
        ("Daily Budget", f"{daily_pct:.0f}% of {daily:,} XP"),
    )
    all_rows = tuple(
        enemy_rows + _build_base_contributions(roster, calc_id="dnd2014_dmg", party_source=party_source)
    )
    return DifficultyAssessment(
        **base_kwargs,
        difficulty_label=label,
        severity=sev,
        primary_metric_label=f"{adj_xp:,} Adj XP (Deadly: {deadly:,})",
        primary_value=float(adj_xp),
        primary_target=float(deadly),
        gauge_pct=gauge_pct,
        thresholds=thresholds,
        secondary_metrics=secondary,
        warnings=tuple(warnings),
        contributions=all_rows,
    )


def _xge_multi_pc_equiv(pc_level: int, cr_val: float, cr_norm: str) -> tuple[float, bool]:
    """Return `(pc_equivalents, extrapolated_above_table)` for one monster at `pc_level`."""
    row = XGE_MULTI_RATIOS[max(1, min(20, pc_level))]
    if cr_norm in row:
        return row[cr_norm], False
    min_cr = min(CR_TO_FLOAT[k] for k in row)
    if cr_val < min_cr:
        # XGE p.90: low CRs not appearing on higher-level tables assume a 1:12 ratio.
        return 1.0 / 12.0, False
    # Above table's max (6:1): scale from the highest listed CR by XP ratio.
    max_key = max(row, key=lambda k: CR_TO_FLOAT[k])
    max_xp = max(1, CR_TO_XP[max_key])
    cur_xp = max(1, CR_TO_XP.get(cr_norm, max_xp))
    return row[max_key] * (cur_xp / max_xp), True


def _eval_dnd2014_xanathar(
    roster: _ResolvedRoster,
    party_levels: list[int],
    party_source: Literal["auto", "manual_fallback", "manual"],
    base_kwargs: dict[str, Any],
) -> DifficultyAssessment:
    clamped = [max(1, min(20, lv)) for lv in party_levels] or [1]
    party_size = len(clamped)
    avg_level = sum(clamped) / party_size
    rounded_lv = max(1, min(20, int(round(avg_level))))
    warnings: list[str] = []
    enemy_rows: list[CombatantContribution] = []

    if not roster.enemies:
        all_rows = tuple(
            _build_base_contributions(roster, calc_id="dnd2014_xanathar", party_source=party_source)
        )
        return DifficultyAssessment(
            **base_kwargs,
            difficulty_label="No Enemies",
            severity="none",
            primary_metric_label=f"0 / {party_size} PC-equiv",
            primary_value=0.0,
            primary_target=float(party_size),
            gauge_pct=0.0,
            thresholds=(),
            secondary_metrics=(("Avg Party Level", f"Lv {rounded_lv}"),),
            warnings=(),
            contributions=all_rows,
        )

    # Branch 1: Solo Enemy (Xanathar's p.89 Solo Monster Challenge Rating table).
    # Route lone Elite (counts as 2 monsters of base CR), Horde, or Minion foes through Branch 2's
    # ratio table instead of comparing doubled/fractional CR against the nonlinear Solo Boss table.
    if len(roster.enemies) == 1 and roster.enemies[0].monster_role not in (FRAGILE_MONSTER_ROLES | {"elite"}):
        boss = roster.enemies[0]
        eff_cr, cap_cr, xp, role_note = compute_monster_effective_rating(
            boss.cr, role=boss.monster_role, heroic_level=boss.heroic_level
        )
        boss_cr = eff_cr or 0.0
        c4, c5, c6 = XGE_SOLO_CR[rounded_lv]
        if party_size == 4:
            opt_cr = float(c4)
        elif party_size == 5:
            opt_cr = float(c5)
        elif party_size == 6:
            opt_cr = float(c6)
        elif party_size < 4:
            opt_cr = max(0.5, float(c4) - (4 - party_size))
            warnings.append(
                f"Xanathar's Solo table covers 4–6 PCs; optimal CR adjusted for {party_size} PCs."
            )
        else:
            opt_cr = min(30.0, float(c6) + (party_size - 6))
            warnings.append(
                f"Xanathar's Solo table covers 4–6 PCs; optimal CR adjusted for {party_size} PCs."
            )

        diff = boss_cr - opt_cr
        if diff <= -3.0:
            label, sev = "Easy", "easy"
        elif diff <= 0.0:
            label, sev = "Challenging (Optimal)", "medium"
        elif diff <= 2.0:
            label, sev = "Perilous", "hard" if diff <= 1.0 else "deadly"
        else:
            label, sev = "Overwhelming", "impossible"

        enemy_rows.append(
            CombatantContribution(
                combatant_id=boss.id,
                name=boss.name,
                disposition=boss.disposition,
                visible=boss.visible,
                calc_inclusion=boss.calc_inclusion,
                resolved_side="enemy",
                raw_rating=f"CR {normalize_cr(boss.cr)}",
                role=boss.monster_role,
                heroic_level=boss.heroic_level,
                effective_value=boss_cr,
                effective_label=f"CR {format_cr_value(boss_cr)} (Opt {format_cr_value(opt_cr)})",
                xp=xp,
                note=role_note or "Solo Legendary benchmark",
            )
        )

        easy_t = max(0.0, opt_cr - 3.0)
        peril_t = opt_cr + 1.0
        over_t = opt_cr + 3.0
        thresholds = (
            DifficultyThreshold("Easy", easy_t, "CR", "easy", boss_cr >= easy_t),
            DifficultyThreshold("Optimal", opt_cr, "CR", "medium", boss_cr >= opt_cr - 2.0),
            DifficultyThreshold("Perilous", peril_t, "CR", "deadly", boss_cr >= peril_t),
            DifficultyThreshold("Overwhelming", over_t, "CR", "impossible", boss_cr >= over_t),
        )
        gauge_pct = min(130.0, (boss_cr / max(1.0, peril_t + 1.0)) * 100.0)
        secondary = (
            ("Mode", "Solo Monster Table (Legendary recommended)"),
            ("Optimal Solo CR", f"CR {format_cr_value(opt_cr)} (Lv {rounded_lv}, {party_size} PCs)"),
            ("Raw XP", f"{xp:,} XP"),
        )
        all_rows = tuple(
            enemy_rows
            + _build_base_contributions(roster, calc_id="dnd2014_xanathar", party_source=party_source)
        )
        return DifficultyAssessment(
            **base_kwargs,
            difficulty_label=label,
            severity=sev,
            primary_metric_label=f"CR {format_cr_value(boss_cr)} vs Optimal Solo CR {format_cr_value(opt_cr)}",
            primary_value=boss_cr,
            primary_target=opt_cr,
            gauge_pct=gauge_pct,
            thresholds=thresholds,
            secondary_metrics=secondary,
            warnings=tuple(warnings),
            contributions=all_rows,
        )

    # Branch 2: Multiple Monsters (Xanathar's p.90-91 Ratio Tables)
    total_pc_equiv = 0.0
    total_xp_exact = 0.0
    over_table_names: list[str] = []

    for c in roster.enemies:
        detail = compute_monster_rating_detail(
            c.cr, role=c.monster_role, heroic_level=c.heroic_level
        )
        total_xp_exact += detail.xp_exact
        norm_base = normalize_cr(c.cr) or "0"
        if c.monster_role == "elite":
            base_eq, over = _xge_multi_pc_equiv(rounded_lv, CR_TO_FLOAT[norm_base], norm_base)
            eq = base_eq * 2.0
            warn_cr_lbl = norm_base
        elif is_fragile_role(c.monster_role) and detail.scale_factor != 1.0:
            base_eq, over = _xge_multi_pc_equiv(rounded_lv, CR_TO_FLOAT[norm_base], norm_base)
            eq = base_eq * detail.scale_factor
            warn_cr_lbl = norm_base
        else:
            adj_key = float_to_nearest_cr_str(detail.effective_cr or 0.0)
            eq, over = _xge_multi_pc_equiv(rounded_lv, detail.effective_cr or 0.0, adj_key)
            warn_cr_lbl = format_cr_value(detail.effective_cr or 0.0)

        if over:
            over_table_names.append(f"{c.name} (CR {warn_cr_lbl})")
        total_pc_equiv += eq
        enemy_rows.append(
            CombatantContribution(
                combatant_id=c.id,
                name=c.name,
                disposition=c.disposition,
                visible=c.visible,
                calc_inclusion=c.calc_inclusion,
                resolved_side="enemy",
                raw_rating=f"CR {norm_base}",
                role=c.monster_role,
                heroic_level=c.heroic_level,
                effective_value=eq,
                effective_label=f"{eq:.2f} PCs",
                xp=detail.xp,
                note=detail.role_note,
            )
        )

    total_xp = int(round(total_xp_exact))

    if over_table_names:
        warnings.append(
            f"CR exceeds Xanathar's Multiple Monsters table for Lv {rounded_lv}: "
            + ", ".join(over_table_names[:3])
            + " (extrapolated by XP)."
        )

    easy_cap = party_size * (2.0 / 3.0)
    std_target = float(party_size)
    deadly_cap = party_size * 1.5
    ratio = total_pc_equiv / party_size

    if ratio < 0.35:
        label, sev = "Trivial", "trivial"
    elif ratio <= (2.0 / 3.0) + 1e-6:
        label, sev = "Easy", "easy"
    elif ratio <= 1.15:
        label, sev = "Challenging", "medium"
    elif ratio <= 1.35:
        label, sev = "Hard", "hard"
    elif ratio <= 1.50 + 1e-6:
        label, sev = "Deadly", "deadly"
    else:
        label, sev = "Overwhelming", "impossible"

    thresholds = (
        DifficultyThreshold("Easy (2/3)", round(easy_cap, 2), "PCs", "easy", total_pc_equiv >= easy_cap * 0.5),
        DifficultyThreshold("Standard (1×)", round(std_target, 2), "PCs", "medium", total_pc_equiv > easy_cap),
        DifficultyThreshold("Deadly (1.5×)", round(deadly_cap, 2), "PCs", "deadly", total_pc_equiv > std_target * 1.15),
    )
    gauge_pct = min(130.0, (total_pc_equiv / deadly_cap) * 100.0) if deadly_cap > 0 else 0.0
    secondary = (
        ("Mode", f"Multiple Monsters Table (Avg Lv {rounded_lv})"),
        ("Budget Ratio", f"{total_pc_equiv:.2f} / {party_size} PCs ({ratio * 100:.0f}%)"),
        ("Raw XP", f"{total_xp:,} XP"),
    )
    all_rows = tuple(
        enemy_rows
        + _build_base_contributions(roster, calc_id="dnd2014_xanathar", party_source=party_source)
    )
    return DifficultyAssessment(
        **base_kwargs,
        difficulty_label=label,
        severity=sev,
        primary_metric_label=f"{total_pc_equiv:.2f} / {party_size} PC-equiv ({label})",
        primary_value=round(total_pc_equiv, 2),
        primary_target=round(deadly_cap, 2),
        gauge_pct=gauge_pct,
        thresholds=thresholds,
        secondary_metrics=secondary,
        warnings=tuple(warnings),
        contributions=all_rows,
    )


def _eval_dnd2024(
    roster: _ResolvedRoster,
    party_levels: list[int],
    party_source: Literal["auto", "manual_fallback", "manual"],
    base_kwargs: dict[str, Any],
) -> DifficultyAssessment:
    clamped = [max(1, min(20, lv)) for lv in party_levels] or [1]
    party_size = len(clamped)
    avg_level = sum(clamped) / party_size
    low_b = sum(DND_2024_BUDGETS[lv][0] for lv in clamped)
    mod_b = sum(DND_2024_BUDGETS[lv][1] for lv in clamped)
    high_b = sum(DND_2024_BUDGETS[lv][2] for lv in clamped)

    enemy_rows: list[CombatantContribution] = []
    total_xp_exact = 0.0
    effective_bodies = 0.0
    non_fragile_count = 0
    high_cr_names: list[str] = []
    high_cr_fragile_names: list[str] = []
    cr0_count = 0

    for c in roster.enemies:
        detail = compute_monster_rating_detail(
            c.cr, role=c.monster_role, heroic_level=c.heroic_level
        )
        total_xp_exact += detail.xp_exact
        effective_bodies += detail.body_weight
        fragile = is_fragile_role(c.monster_role)
        if not fragile:
            non_fragile_count += 1
        if normalize_cr(c.cr) == "0" and not fragile:
            cr0_count += 1
        if detail.actual_cap_cr is not None and detail.actual_cap_cr > avg_level:
            tag = f"{c.name} (CR {format_cr_value(detail.actual_cap_cr)})"
            if fragile:
                high_cr_fragile_names.append(tag)
            else:
                high_cr_names.append(tag)
        enemy_rows.append(
            CombatantContribution(
                combatant_id=c.id,
                name=c.name,
                disposition=c.disposition,
                visible=c.visible,
                calc_inclusion=c.calc_inclusion,
                resolved_side="enemy",
                raw_rating=f"CR {normalize_cr(c.cr)}",
                role=c.monster_role,
                heroic_level=c.heroic_level,
                effective_value=detail.xp_exact,
                effective_label=f"{detail.xp:,} XP",
                xp=detail.xp,
                note=detail.role_note,
            )
        )

    total_xp = int(round(total_xp_exact))

    if not roster.enemies:
        label, sev = "No Enemies", "none"
    elif total_xp > high_b:
        label, sev = "Over High Budget", "impossible"
    elif total_xp > mod_b:
        label, sev = "High", "deadly"
    elif total_xp > low_b:
        label, sev = "Moderate", "medium"
    elif total_xp >= low_b * 0.5:
        label, sev = "Low", "easy"
    else:
        label, sev = "Trivial (< Low)", "trivial"

    warnings: list[str] = []
    if non_fragile_count > 2 * party_size:
        extra = " (especially dangerous at levels 1–2)" if avg_level <= 2 else ""
        warnings.append(
            f"More than 2 creatures per character ({non_fragile_count} vs {party_size} PCs){extra} — prefer fragile foes."
        )
    elif effective_bodies > 2 * party_size + 1e-6:
        eff_s = f"{effective_bodies:.1f}".rstrip("0").rstrip(".")
        warnings.append(
            f"Very large swarm ({len(roster.enemies)} bodies / {eff_s} eff. foes vs {party_size} PCs) — action economy may swing quickly."
        )
    if high_cr_names:
        warnings.append(
            f"Creature CR exceeds party level ({avg_level:.1f}): {', '.join(high_cr_names[:3])}"
            + ("…" if len(high_cr_names) > 3 else "")
            + " — could drop a PC in one action."
        )
    if high_cr_fragile_names:
        warnings.append(
            f"Horde/Minion base CR exceeds party level ({avg_level:.1f}): {', '.join(high_cr_fragile_names[:3])}"
            + ("…" if len(high_cr_fragile_names) > 3 else "")
            + " — fragile HP, but attacks may spike hard."
        )
    if cr0_count >= 4:
        warnings.append(f"{cr0_count} CR 0 creatures — SRD 5.2 recommends using swarms instead.")

    thresholds = (
        DifficultyThreshold("Low", float(low_b), "XP", "easy", total_xp >= low_b * 0.5 and total_xp > 0),
        DifficultyThreshold("Moderate", float(mod_b), "XP", "medium", total_xp > low_b),
        DifficultyThreshold("High", float(high_b), "XP", "deadly", total_xp > mod_b),
    )
    gauge_pct = min(130.0, (total_xp / high_b * 100.0)) if high_b > 0 else 0.0
    secondary = (
        ("XP per PC", f"{total_xp // party_size:,} XP (no group multiplier)"),
        ("Budget Remaining (High)", f"{max(0, high_b - total_xp):,} XP" if total_xp <= high_b else f"+{total_xp - high_b:,} XP over"),
    )
    all_rows = tuple(
        enemy_rows + _build_base_contributions(roster, calc_id="dnd2024", party_source=party_source)
    )
    return DifficultyAssessment(
        **base_kwargs,
        difficulty_label=label,
        severity=sev,
        primary_metric_label=f"{total_xp:,} / {high_b:,} XP ({label})",
        primary_value=float(total_xp),
        primary_target=float(high_b),
        gauge_pct=gauge_pct,
        thresholds=thresholds,
        secondary_metrics=secondary,
        warnings=tuple(warnings),
        contributions=all_rows,
    )


def _a5e_daily_encounter_points(avg_level: float) -> tuple[str, int]:
    """A5e MoMe p.511 daily encounter points by tier."""
    if avg_level <= 2.0:
        return "Tier 0", 1
    if avg_level <= 4.0:
        return "Tier 1", 2
    if avg_level <= 10.0:
        return "Tier 2", 4
    if avg_level <= 16.0:
        return "Tier 3", 6
    return "Tier 4", 8


def _eval_a5e(
    roster: _ResolvedRoster,
    party_levels: list[int],
    party_source: Literal["auto", "manual_fallback", "manual"],
    base_kwargs: dict[str, Any],
) -> DifficultyAssessment:
    clamped = [max(1, min(20, lv)) for lv in party_levels]
    pc_tpl = float(sum(clamped))

    # A5e MoMe p.507: Friendly monster/NPC allies add CR * 3 to Total Party Level.
    ally_tpl = 0.0
    if party_source != "manual":
        for ally in roster.party_allies:
            eff_cr, _, _, _ = compute_monster_effective_rating(
                ally.cr, role=ally.monster_role, heroic_level=ally.heroic_level, a5e_tier1=False
            )
            ally_tpl += (eff_cr or 0.0) * 3.0

    total_party_level = max(1.0, pc_tpl + ally_tpl)
    avg_level = (sum(clamped) / len(clamped)) if clamped else max(1.0, total_party_level / 4.0)
    is_tier1 = avg_level <= 4.0
    # MoMe p.508-509: Max Monster CR = floor(1.5 * avg_party_level) (min 1 at Lv 1).
    max_monster_cr = max(1.0, float(math.floor(1.5 * avg_level)))

    enemy_rows: list[CombatantContribution] = []
    encounter_cr = 0.0
    total_xp_exact = 0.0
    max_cap_cr = 0.0
    over_cap_names: list[str] = []
    warnings: list[str] = []

    for c in roster.enemies:
        detail = compute_monster_rating_detail(
            c.cr,
            role=c.monster_role,
            heroic_level=c.heroic_level,
            a5e_tier1=is_tier1,
        )
        ec = detail.effective_cr or 0.0
        cc = detail.actual_cap_cr or 0.0
        encounter_cr += ec
        total_xp_exact += detail.xp_exact
        if cc > max_cap_cr:
            max_cap_cr = cc
        if cc > max_monster_cr + 1e-6:
            over_cap_names.append(f"{c.name} (CR {format_cr_value(cc)})")

        if c.monster_role == "horde" and (cr_to_float(c.cr) or 0.0) < 1.0:
            warnings.append(
                f"{c.name}: Horde template is intended for CR 1–20 (MoMe II p.269); counted as Standard."
            )

        enemy_rows.append(
            CombatantContribution(
                combatant_id=c.id,
                name=c.name,
                disposition=c.disposition,
                visible=c.visible,
                calc_inclusion=c.calc_inclusion,
                resolved_side="enemy",
                raw_rating=f"CR {normalize_cr(c.cr)}",
                role=c.monster_role,
                heroic_level=c.heroic_level,
                effective_value=ec,
                effective_label=f"CR {format_cr_value(ec)}",
                xp=detail.xp,
                note=detail.role_note,
            )
        )

    total_xp = int(round(total_xp_exact))

    easy_t = total_party_level / 6.0
    med_t = total_party_level / 3.0
    hard_t = total_party_level / 2.0
    deadly_t = total_party_level * (2.0 / 3.0)
    imp_t = total_party_level

    ratio = encounter_cr / total_party_level

    if not roster.enemies:
        label, sev, enc_pts = "No Enemies", "none", 0.0
    elif over_cap_names:
        label, sev, enc_pts = "Impossible (CR Cap)", "impossible", 4.0
        warnings.append(
            f"Max Monster CR ({format_cr_value(max_monster_cr)} for Avg Lv {avg_level:.1f}) exceeded by "
            + ", ".join(over_cap_names[:3])
            + ("…" if len(over_cap_names) > 3 else "")
            + "."
        )
    elif ratio >= 1.0 - 1e-6:
        label, sev, enc_pts = "Impossible", "impossible", 4.0
    elif ratio >= (7.0 / 12.0):  # midpoint between 1/2 (Hard) and 2/3 (Deadly)
        label, sev, enc_pts = "Deadly", "deadly", 4.0
    elif ratio >= (5.0 / 12.0):  # midpoint between 1/3 (Medium) and 1/2 (Hard)
        label, sev, enc_pts = "Hard", "hard", 2.0
    elif ratio >= 0.25:  # midpoint between 1/6 (Easy) and 1/3 (Medium)
        label, sev, enc_pts = "Medium", "medium", 1.0
    elif ratio >= (1.0 / 12.0):
        label, sev, enc_pts = "Easy", "easy", 0.5
    else:
        label, sev, enc_pts = "Trivial", "trivial", 0.0

    if is_tier1 and sev in ("hard", "deadly"):
        warnings.append("Tier 1 party (Lv 1–4): Hard/Deadly encounters can turn lethal quickly.")

    tier_name, daily_pts = _a5e_daily_encounter_points(avg_level)
    thresholds = (
        DifficultyThreshold("Easy (1/6)", round(easy_t, 2), "CR", "easy", encounter_cr >= easy_t * 0.5 and encounter_cr > 0),
        DifficultyThreshold("Medium (1/3)", round(med_t, 2), "CR", "medium", ratio >= 0.25),
        DifficultyThreshold("Hard (1/2)", round(hard_t, 2), "CR", "hard", ratio >= 5.0 / 12.0),
        DifficultyThreshold("Deadly (2/3)", round(deadly_t, 2), "CR", "deadly", ratio >= 7.0 / 12.0),
        DifficultyThreshold("Impossible (1×)", round(imp_t, 2), "CR", "impossible", ratio >= 1.0 - 1e-6 or bool(over_cap_names)),
    )
    gauge_pct = min(130.0, (encounter_cr / imp_t) * 100.0) if imp_t > 0 else 0.0
    if over_cap_names:
        gauge_pct = max(gauge_pct, 100.0)

    # Refresh party summary with A5e ally TPL breakdown.
    updated_kwargs = dict(base_kwargs)
    updated_kwargs["party_summary"] = _format_party_summary(
        clamped,
        party_source,
        ally_count=len(roster.party_allies) if party_source != "manual" else 0,
        a5e_ally_tpl=ally_tpl,
    )
    secondary = (
        ("Total Party Level", f"{format_cr_value(total_party_level)} (Max Monster CR {format_cr_value(max_monster_cr)})"),
        ("Encounter Points", f"{enc_pts:g} / {daily_pts} daily ({tier_name})"),
        ("Total XP", f"{total_xp:,} XP"),
    )
    if is_tier1:
        secondary = secondary + (("Tier 1 Rule", "CR < 1 stepped up 1 notch"),)

    all_rows = tuple(
        enemy_rows
        + _build_base_contributions(roster, calc_id="a5e", party_source=party_source, a5e_tier1=is_tier1)
    )
    return DifficultyAssessment(
        **updated_kwargs,
        difficulty_label=label,
        severity=sev,
        primary_metric_label=f"CR {format_cr_value(encounter_cr)} / {format_cr_value(total_party_level)} TPL ({ratio * 100:.0f}%)",
        primary_value=round(encounter_cr, 3),
        primary_target=round(total_party_level, 2),
        gauge_pct=gauge_pct,
        thresholds=thresholds,
        secondary_metrics=secondary,
        warnings=tuple(warnings),
        contributions=all_rows,
    )


def _eval_forge_of_foes(
    roster: _ResolvedRoster,
    party_levels: list[int],
    party_source: Literal["auto", "manual_fallback", "manual"],
    cfg: EncounterDifficultyConfig,
    base_kwargs: dict[str, Any],
) -> DifficultyAssessment:
    clamped = [max(1, min(20, lv)) for lv in party_levels] or [1]
    total_levels = sum(clamped)
    avg_level = total_levels / len(clamped)

    if cfg.fof_tier_scaling:
        if avg_level <= 4.0:
            mult, tier_txt = 0.25, "Tier 1 (÷4)"
        elif avg_level <= 10.0:
            mult, tier_txt = 0.50, "Tier 2 (÷2)"
        elif avg_level <= 16.0:
            mult, tier_txt = 0.75, "Tier 3 (×3/4)"
        else:
            mult, tier_txt = 1.00, "Tier 4 (×1)"
    else:
        if avg_level <= 4.0:
            mult, tier_txt = 0.25, "Lv 1–4 (÷4)"
        else:
            mult, tier_txt = 0.50, "Lv 5+ (÷2)"

    benchmark = total_levels * mult
    single_cap = avg_level if avg_level <= 4.0 else (1.5 * avg_level)

    enemy_rows: list[CombatantContribution] = []
    total_cr = 0.0
    total_xp_exact = 0.0
    over_cap_names: list[str] = []
    over_cap_fragile_names: list[str] = []

    for c in roster.enemies:
        detail = compute_monster_rating_detail(
            c.cr, role=c.monster_role, heroic_level=c.heroic_level
        )
        ec = detail.effective_cr or 0.0
        cc = detail.actual_cap_cr or 0.0
        total_cr += ec
        total_xp_exact += detail.xp_exact
        if is_fragile_role(c.monster_role):
            if cc > single_cap + 1e-6:
                over_cap_fragile_names.append(f"{c.name} (CR {format_cr_value(cc)})")
        elif cc >= single_cap - 1e-6 and cc > 0:
            over_cap_names.append(f"{c.name} (CR {format_cr_value(cc)})")
        enemy_rows.append(
            CombatantContribution(
                combatant_id=c.id,
                name=c.name,
                disposition=c.disposition,
                visible=c.visible,
                calc_inclusion=c.calc_inclusion,
                resolved_side="enemy",
                raw_rating=f"CR {normalize_cr(c.cr)}",
                role=c.monster_role,
                heroic_level=c.heroic_level,
                effective_value=ec,
                effective_label=f"CR {format_cr_value(ec)}",
                xp=detail.xp,
                note=detail.role_note,
            )
        )

    total_xp = int(round(total_xp_exact))
    ratio = (total_cr / benchmark) if benchmark > 0 else 0.0
    warnings: list[str] = []
    if over_cap_names:
        warnings.append(
            f"Single-Monster CR Cap (CR ≥ {format_cr_value(single_cap)}): "
            + ", ".join(over_cap_names[:3])
            + ("…" if len(over_cap_names) > 3 else "")
            + " — potentially deadly on its own."
        )
    if over_cap_fragile_names:
        warnings.append(
            f"High Base CR Horde/Minion (CR > {format_cr_value(single_cap)}): "
            + ", ".join(over_cap_fragile_names[:3])
            + ("…" if len(over_cap_fragile_names) > 3 else "")
            + " — fragile HP, but attacks may spike hard."
        )

    if not roster.enemies:
        label, sev = "No Enemies", "none"
    elif total_cr > benchmark + 1e-6:
        label, sev = "Potentially Deadly", "deadly"
    elif ratio >= 0.75:
        label, sev = "Hard (Near Redline)", "hard"
    elif ratio >= 0.50:
        label, sev = "Moderate", "medium"
    else:
        label, sev = "Light / Safe", "easy"

    thresholds = (
        DifficultyThreshold("Light (<50%)", round(benchmark * 0.5, 2), "CR", "easy", ratio > 0),
        DifficultyThreshold("Moderate (50%)", round(benchmark * 0.5, 2), "CR", "medium", ratio >= 0.5),
        DifficultyThreshold("Hard (75%)", round(benchmark * 0.75, 2), "CR", "hard", ratio >= 0.75),
        DifficultyThreshold("Deadly Redline", round(benchmark, 2), "CR", "deadly", total_cr > benchmark + 1e-6),
    )
    gauge_pct = min(130.0, ratio * 100.0)
    secondary = (
        ("Deadly Benchmark", f"CR {format_cr_value(benchmark)} ({tier_txt})"),
        ("Single-Foe Cap", f"CR < {format_cr_value(single_cap)}"),
        ("Total XP", f"{total_xp:,} XP"),
    )
    all_rows = tuple(
        enemy_rows + _build_base_contributions(roster, calc_id="forge_of_foes", party_source=party_source)
    )
    return DifficultyAssessment(
        **base_kwargs,
        difficulty_label=label,
        severity=sev,
        primary_metric_label=f"CR {format_cr_value(total_cr)} / {format_cr_value(benchmark)} Benchmark ({ratio * 100:.0f}%)",
        primary_value=round(total_cr, 3),
        primary_target=round(benchmark, 2),
        gauge_pct=gauge_pct,
        thresholds=thresholds,
        secondary_metrics=secondary,
        warnings=tuple(warnings),
        contributions=all_rows,
    )


def _shadowdark_lv_per_pc(avg_level: float) -> int:
    """Shadowdark Core p.197 — 1:1 Monsters table."""
    if avg_level <= 3.0:
        return 1
    if avg_level <= 6.0:
        return 3
    if avg_level <= 9.0:
        return 5
    return 7


def _eval_shadowdark(
    roster: _ResolvedRoster,
    party_levels: list[int],
    party_source: Literal["auto", "manual_fallback", "manual"],
    base_kwargs: dict[str, Any],
) -> DifficultyAssessment:
    clamped = [max(0, min(10, lv)) for lv in party_levels] or [1]
    party_size = len(clamped)
    avg_level = sum(clamped) / party_size
    lv_per_pc = _shadowdark_lv_per_pc(avg_level)
    target_lv = float(party_size * lv_per_pc)

    enemy_rows: list[CombatantContribution] = []
    total_enemy_lv = 0
    for c in roster.enemies:
        lv = max(0, int(c.level or 0))
        total_enemy_lv += lv
        enemy_rows.append(
            CombatantContribution(
                combatant_id=c.id,
                name=c.name,
                disposition=c.disposition,
                visible=c.visible,
                calc_inclusion=c.calc_inclusion,
                resolved_side="enemy",
                raw_rating=f"LV {lv}",
                effective_value=float(lv),
                effective_label=f"LV {lv}",
            )
        )

    ratio = (total_enemy_lv / target_lv) if target_lv > 0 else 0.0
    if not roster.enemies:
        label, sev = "No Enemies", "none"
    elif ratio > 1.50 + 1e-6:
        label, sev = "Deadly", "deadly"
    elif ratio > 1.15 + 1e-6:
        label, sev = "Hard", "hard"
    elif ratio >= 0.65 - 1e-6:
        label, sev = "Average", "medium"
    else:
        label, sev = "Easy", "easy"

    warnings: list[str] = []
    if len(roster.enemies) > party_size * 1.5:
        warnings.append(
            f"Large group ({len(roster.enemies)} foes vs {party_size} PCs) — extra enemy actions can make this deadlier than total LV suggests."
        )
    elif len(roster.enemies) == 1 and party_size >= 3:
        warnings.append(
            "Solo monster — Shadowdark notes a single foe can be swarmed easily unless given terrain or tactical edge."
        )

    easy_t = round(target_lv * 0.65, 1)
    hard_t = round(target_lv * 1.15, 1)
    deadly_t = round(target_lv * 1.50, 1)
    thresholds = (
        DifficultyThreshold("Easy", easy_t, "LV", "easy", total_enemy_lv > 0),
        DifficultyThreshold("Average (1:1)", target_lv, "LV", "medium", ratio >= 0.65 - 1e-6),
        DifficultyThreshold("Hard", hard_t, "LV", "hard", ratio > 1.15 + 1e-6),
        DifficultyThreshold("Deadly", deadly_t, "LV", "deadly", ratio > 1.50 + 1e-6),
    )
    gauge_pct = min(130.0, (total_enemy_lv / deadly_t) * 100.0) if deadly_t > 0 else 0.0
    secondary = (
        ("1:1 Target", f"{lv_per_pc} LV / PC × {party_size} = {int(target_lv)} LV"),
        ("Avg Party Level", f"Lv {avg_level:.1f}"),
    )
    all_rows = tuple(
        enemy_rows + _build_base_contributions(roster, calc_id="shadowdark", party_source=party_source)
    )
    return DifficultyAssessment(
        **base_kwargs,
        difficulty_label=label,
        severity=sev,
        primary_metric_label=f"{total_enemy_lv} / {int(target_lv)} Monster LV ({label})",
        primary_value=float(total_enemy_lv),
        primary_target=target_lv,
        gauge_pct=gauge_pct,
        thresholds=thresholds,
        secondary_metrics=secondary,
        warnings=tuple(warnings),
        contributions=all_rows,
    )


# ---------------------------------------------------------------------------
# 7. Public Entrypoint
# ---------------------------------------------------------------------------

def evaluate_encounter_difficulty(
    state: CombatEncounterState,
    system_style: SheetStyle | str | None,
    *,
    calculator_override: DifficultyCalculatorId | None = None,
) -> DifficultyAssessment:
    """Evaluate combat difficulty for `state` under `system_style` (with optional calculator override)."""
    style = resolve_style(system_style)
    default_id = default_calculator_for_style(style)
    allowed = calculators_for_style(style)
    if default_id is None or not allowed:
        return DifficultyAssessment(supported=False)

    cfg = state.difficulty or EncounterDifficultyConfig()
    calc_id = resolve_calculator_id(style, calculator_override or cfg.calculator)
    if calc_id is None:
        return DifficultyAssessment(supported=False)

    roster = _classify_combatants(state, calc_id=calc_id, include_hidden=bool(cfg.include_hidden))
    party_levels, party_source, explicit_allies = _resolve_party_levels(roster, cfg, calc_id=calc_id)
    party_summary = _format_party_summary(
        party_levels,
        party_source,
        ally_count=len(explicit_allies),
    )

    base_kwargs: dict[str, Any] = {
        "supported": True,
        "calculator_id": calc_id,
        "calculator_label": CALCULATOR_LABELS[calc_id],
        "default_calculator_id": default_id,
        "available_calculators": allowed,
        "party_source": party_source,
        "party_levels": tuple(party_levels),
        "party_summary": party_summary,
        "ally_count": len(roster.party_allies) if party_source != "manual" else 0,
        "enemy_count": len(roster.enemies) + len(roster.unrated_enemies),
        "rated_enemy_count": len(roster.enemies),
        "hidden_enemy_count": len(roster.hidden_enemies),
        "unrated_enemy_names": tuple(c.name for c in roster.unrated_enemies),
        "unrated_pc_names": tuple(c.name for c in roster.unrated_pcs),
    }

    if calc_id == "dnd2014_dmg":
        return _eval_dnd2014_dmg(roster, party_levels, party_source, base_kwargs)
    if calc_id == "dnd2014_xanathar":
        return _eval_dnd2014_xanathar(roster, party_levels, party_source, base_kwargs)
    if calc_id == "dnd2024":
        return _eval_dnd2024(roster, party_levels, party_source, base_kwargs)
    if calc_id == "a5e":
        return _eval_a5e(roster, party_levels, party_source, base_kwargs)
    if calc_id == "forge_of_foes":
        return _eval_forge_of_foes(roster, party_levels, party_source, cfg, base_kwargs)
    if calc_id == "shadowdark":
        return _eval_shadowdark(roster, party_levels, party_source, base_kwargs)
    if calc_id == "draw_steel":
        return _eval_draw_steel(state, roster, party_levels, party_source, base_kwargs)
    if calc_id == "daggerheart":
        return _eval_daggerheart(state, roster, party_levels, party_source, cfg, base_kwargs)
    return DifficultyAssessment(supported=False)


def _eval_draw_steel(
    state: CombatEncounterState,
    roster: _ResolvedRoster,
    party_levels: list[int],
    party_source: str,
    base_kwargs: dict[str, Any],
) -> DifficultyAssessment:
    """Official Draw Steel v1.01 Encounter Strength (ES) & EV budget calculator (Monsters p.17-19)."""
    party_size = max(1, len(party_levels))
    clamped_levels = [max(1, min(10, lv)) for lv in party_levels]
    avg_level = sum(clamped_levels) / party_size
    base_party_es = sum(4 + 2 * lv for lv in clamped_levels)
    one_hero_es = max(6, base_party_es // party_size)

    # Victories bonus: +1 virtual hero per 2 average Victories.
    avg_victories = int(state.draw_steel.avg_victories or 0)
    if avg_victories == 0 and party_source != "manual":
        pc_v = [int(c.ds.victories or 0) for c in roster.party_pcs if c.source_kind == "character"]
        if pc_v:
            avg_victories = sum(pc_v) // len(pc_v)
    virtual_heroes = avg_victories // 2
    party_es = base_party_es + virtual_heroes * one_hero_es

    total_ev = 0
    enemy_rows: list[CombatantContribution] = []
    total_creatures = 0
    minion_creatures = 0
    distinct_types: set[str] = set()
    warnings: list[str] = []
    level_cap = int(math.floor(avg_level)) + (3 if avg_victories >= 6 else 2)
    solo_cap = int(math.floor(avg_level)) + 1

    for c in roster.enemies:
        ev = max(0, int(c.ds.ev or 0))
        total_ev += ev
        org = c.ds.organization
        if org != "terrain":
            cnt = int(c.ds.minion_count or 4) if org == "minion" else 1
            total_creatures += cnt
            if org == "minion":
                minion_creatures += cnt
            distinct_types.add(c.name.strip().lower())
            if c.level is not None:
                if org == "solo" and c.level > solo_cap:
                    warnings.append(
                        f"Solo '{c.name}' (Lvl {c.level}) exceeds recommended Solo cap (Lvl {solo_cap} for party avg Lvl {avg_level:.1f})."
                    )
                elif org != "solo" and c.level > level_cap:
                    warnings.append(
                        f"'{c.name}' (Lvl {c.level}) exceeds recommended level cap (Lvl {level_cap})."
                    )

        org_lbl = org.title()
        if org == "minion":
            rating_lbl = f"L{c.level or '?'} {org_lbl} ({c.ds.minion_count})"
        elif org == "terrain":
            rating_lbl = f"Terrain (L{c.level or '?'})"
        else:
            rating_lbl = f"L{c.level or '?'} {org_lbl}"
        enemy_rows.append(
            CombatantContribution(
                combatant_id=c.id,
                name=c.name,
                disposition=c.disposition,
                visible=c.visible,
                calc_inclusion=c.calc_inclusion,
                resolved_side="enemy",
                raw_rating=rating_lbl,
                effective_value=float(ev),
                effective_label=f"{ev} EV",
                note=c.ds.role,
            )
        )

    # Guardrail: Initiative Group EV balance (1x to 2x Hero ES for multi-creature groups).
    group_ev_map: dict[str, int] = {}
    group_member_count: dict[str, int] = {}
    for c in roster.enemies:
        if c.group_id and c.ds.organization != "terrain":
            group_ev_map[c.group_id] = group_ev_map.get(c.group_id, 0) + int(c.ds.ev or 0)
            group_member_count[c.group_id] = group_member_count.get(c.group_id, 0) + 1
    groups_by_id = {g.id: g.name for g in state.init_groups}
    for gid, gev in group_ev_map.items():
        if group_member_count.get(gid, 0) > 1 and gev > 2 * one_hero_es:
            warnings.append(
                f"Initiative Group '{groups_by_id.get(gid, 'Group')}' has {gev} EV (recommended ≤ {2 * one_hero_es} EV = 2× Hero ES)."
            )

    if total_creatures > 8 * party_size:
        warnings.append(
            f"{total_creatures} creatures exceeds recommended max of {8 * party_size} (8 per hero)."
        )
    elif total_creatures > 3 * party_size and minion_creatures * 2 < total_creatures:
        warnings.append(
            f"{total_creatures} creatures (>3/hero) with fewer than half minions — consider converting some foes to minion squads."
        )
    if len(distinct_types) > 6:
        warnings.append(
            f"{len(distinct_types)} distinct monster stat blocks (Monsters p.19 recommends ≤ 6 to keep cognitive load low)."
        )

    # Budget thresholds (Draw Steel: Monsters p.18)
    easy_min = max(0, party_es - one_hero_es)
    std_min = party_es
    std_max = party_es + one_hero_es
    hard_max = party_es + 3 * one_hero_es

    if total_ev <= 0:
        label, sev, vic_hint = "No Threats", "none", "0 Victories"
    elif total_ev < easy_min:
        label, sev, vic_hint = "Trivial", "trivial", "0 Victories"
    elif total_ev < std_min:
        label, sev, vic_hint = "Easy", "easy", "1 Victory"
    elif total_ev <= std_max:
        label, sev, vic_hint = "Standard", "medium", "1 Victory"
    elif total_ev <= hard_max:
        label, sev, vic_hint = "Hard", "hard", "2 Victories"
    else:
        label, sev, vic_hint = "Extreme", "deadly", "2+ Victories"

    thresholds = (
        DifficultyThreshold("Easy", float(easy_min), "EV", "easy", total_ev >= easy_min),
        DifficultyThreshold("Standard", float(std_min), "EV", "medium", total_ev >= std_min),
        DifficultyThreshold("Hard", float(std_max + 1), "EV", "hard", total_ev > std_max),
        DifficultyThreshold("Extreme", float(hard_max + 1), "EV", "deadly", total_ev > hard_max),
    )
    gauge_pct = min(130.0, (total_ev / max(1, hard_max)) * 100.0) if total_ev > 0 else 0.0
    secondary = (
        ("Party ES", f"{party_es} ES" + (f" (base {base_party_es} + {virtual_heroes}×{one_hero_es} Victories)" if virtual_heroes else "")),
        ("Standard Budget", f"{std_min}–{std_max} EV"),
        ("Hard Budget", f"{std_max + 1}–{hard_max} EV"),
        ("Reward", vic_hint),
    )
    all_rows = tuple(
        enemy_rows + _build_base_contributions(roster, calc_id="draw_steel", party_source=party_source)
    )
    return DifficultyAssessment(
        **base_kwargs,
        difficulty_label=label,
        severity=sev,
        primary_metric_label=f"{total_ev} EV / {party_es} ES ({label} • {vic_hint})",
        primary_value=float(total_ev),
        primary_target=float(std_max),
        gauge_pct=gauge_pct,
        thresholds=thresholds,
        secondary_metrics=secondary,
        warnings=tuple(warnings),
        contributions=all_rows,
    )


_DAGGERHEART_BP_COST: dict[str, int] = {
    "minion": 1,   # per party-sized group
    "social": 1,
    "support": 1,
    "horde": 2,
    "ranged": 2,
    "skulk": 2,
    "standard": 2,
    "leader": 3,
    "bruiser": 4,
    "solo": 5,
    "environment": 0,
}

_DAGGERHEART_HEAVY_TYPES: frozenset[str] = frozenset({"bruiser", "horde", "leader", "solo"})


def _dh_tier_for_avg_level(avg_level: float) -> int:
    lvl = max(1, min(10, int(round(avg_level))))
    if lvl == 1:
        return 1
    if lvl <= 4:
        return 2
    if lvl <= 7:
        return 3
    return 4


def _eval_daggerheart(
    state: CombatEncounterState,
    roster: _ResolvedRoster,
    party_levels: list[int],
    party_source: str,
    cfg: EncounterDifficultyConfig,
    base_kwargs: dict[str, Any],
) -> DifficultyAssessment:
    """Official Daggerheart SRD p.37 Battle Points (BP) Encounter Calculator."""
    party_size = max(1, len(party_levels))
    clamped_levels = [max(1, min(10, lv)) for lv in party_levels]
    avg_level = sum(clamped_levels) / party_size
    party_tier = _dh_tier_for_avg_level(avg_level)

    base_bp = (3 * party_size) + 2

    non_env_enemies = [c for c in roster.enemies if c.dh.adv_type != "environment"]
    solo_count = sum(1 for c in non_env_enemies if c.dh.adv_type == "solo")
    has_lower_tier = any(int(c.dh.tier or 1) < party_tier for c in non_env_enemies)
    has_heavy = any(c.dh.adv_type in _DAGGERHEART_HEAVY_TYPES for c in non_env_enemies)

    # SRD p.37 Budget Adjustments
    adj_parts: list[str] = []
    adj_delta = 0
    if cfg.dh_easier:
        adj_delta -= 1
        adj_parts.append("-1 easier")
    if solo_count >= 2:
        adj_delta -= 2
        adj_parts.append(f"-2 ({solo_count} Solos)")
    if cfg.dh_damage_boost:
        adj_delta -= 2
        adj_parts.append("-2 (+1d4/+2 dmg)")
    if has_lower_tier:
        adj_delta += 1
        adj_parts.append("+1 lower-tier foe")
    if non_env_enemies and not has_heavy:
        adj_delta += 1
        adj_parts.append("+1 no Bruiser/Horde/Leader/Solo")
    if cfg.dh_harder:
        adj_delta += 2
        adj_parts.append("+2 harder")

    budget_bp = max(1, base_bp + adj_delta)

    # Calculate Battle Points spent (Minions = 1 BP per party-sized group, ceil across minion pool)
    total_minions = sum(max(1, int(c.dh.minion_count or 1)) for c in non_env_enemies if c.dh.adv_type == "minion")
    minion_groups_bp = math.ceil(total_minions / party_size) if total_minions > 0 else 0

    spent_bp = minion_groups_bp
    enemy_rows: list[CombatantContribution] = []
    warnings: list[str] = []

    for c in non_env_enemies:
        adv_t = c.dh.adv_type
        tier = max(1, min(4, int(c.dh.tier or 1)))
        if tier > party_tier:
            warnings.append(
                f"'{c.name}' is Tier {tier} (Party is Tier {party_tier}) — higher-tier adversaries deal significantly heavier damage!"
            )
        if adv_t == "minion":
            cnt = max(1, int(c.dh.minion_count or 1))
            share_bp = cnt / party_size
            enemy_rows.append(
                CombatantContribution(
                    combatant_id=c.id,
                    name=c.name,
                    disposition=c.disposition,
                    visible=c.visible,
                    calc_inclusion=c.calc_inclusion,
                    resolved_side="enemy",
                    raw_rating=f"T{tier} Minion (×{cnt})",
                    effective_value=round(share_bp, 2),
                    effective_label=f"{share_bp:.2g} BP ({cnt}/{party_size} grp)",
                    note=f"Diff {c.dh.difficulty} • Minion ({c.dh.minion_threshold or 3})",
                )
            )
        else:
            bp = _DAGGERHEART_BP_COST.get(adv_t, 2)
            spent_bp += bp
            enemy_rows.append(
                CombatantContribution(
                    combatant_id=c.id,
                    name=c.name,
                    disposition=c.disposition,
                    visible=c.visible,
                    calc_inclusion=c.calc_inclusion,
                    resolved_side="enemy",
                    raw_rating=f"T{tier} {adv_t.title()}",
                    effective_value=float(bp),
                    effective_label=f"{bp} BP",
                    note=f"Diff {c.dh.difficulty} • HP {c.hp_max}",
                )
            )

    # Show active Environments in the breakdown at 0 BP
    env_count = 0
    for c in state.combatants:
        if c.dh.adv_type == "environment" and (c.visible or cfg.include_hidden):
            env_count += 1
            enemy_rows.append(
                CombatantContribution(
                    combatant_id=c.id,
                    name=c.name,
                    disposition=c.disposition,
                    visible=c.visible,
                    calc_inclusion=c.calc_inclusion,
                    resolved_side="excluded",
                    raw_rating=f"T{c.dh.tier} {c.dh.env_type or 'Environment'}",
                    effective_value=0.0,
                    effective_label="0 BP",
                    note="Scene Environment (no BP cost)",
                )
            )

    if spent_bp > budget_bp:
        warnings.append(
            f"Spent {spent_bp} BP exceeds adjusted budget of {budget_bp} BP (+{spent_bp - budget_bp} BP over)."
        )

    easy_cap = max(1, budget_bp - 3)
    hard_cap = budget_bp + 2

    if not non_env_enemies:
        label, sev = "No Adversaries", "none"
    elif spent_bp <= easy_cap:
        label, sev = "Easy", "easy"
    elif spent_bp <= budget_bp:
        label, sev = "Standard", "medium"
    elif spent_bp <= hard_cap:
        label, sev = "Hard", "hard"
    else:
        label, sev = "Deadly", "deadly"

    thresholds = (
        DifficultyThreshold("Easy", float(easy_cap), "BP", "easy", spent_bp > 0),
        DifficultyThreshold("Standard", float(budget_bp), "BP", "medium", spent_bp > easy_cap),
        DifficultyThreshold("Hard", float(hard_cap), "BP", "hard", spent_bp > budget_bp),
        DifficultyThreshold("Deadly", float(hard_cap + 1), "BP", "deadly", spent_bp > hard_cap),
    )
    gauge_pct = min(130.0, (spent_bp / max(1, budget_bp)) * 100.0) if spent_bp > 0 else 0.0

    adj_summary = ", ".join(adj_parts) if adj_parts else "None"
    secondary = (
        ("Party Tier", f"Tier {party_tier} ({party_size} PCs, avg Lv {avg_level:.1f})"),
        ("Base Budget", f"{base_bp} BP (3×{party_size} + 2)"),
        ("Adjustments", adj_summary),
        ("Active Environments", f"{env_count} (0 BP)"),
    )
    all_rows = tuple(
        enemy_rows + _build_base_contributions(roster, calc_id="daggerheart", party_source=party_source)
    )
    return DifficultyAssessment(
        **base_kwargs,
        difficulty_label=label,
        severity=sev,
        primary_metric_label=f"{spent_bp} / {budget_bp} BP ({label} • Tier {party_tier})",
        primary_value=float(spent_bp),
        primary_target=float(budget_bp),
        gauge_pct=gauge_pct,
        thresholds=thresholds,
        secondary_metrics=secondary,
        warnings=tuple(warnings),
        contributions=all_rows,
    )
