"""
AI Helper Docstring
Purpose: Pure schema -> view_data builder for Draw Steel heroes (`DrawSteelBuilder`). Derives Echelon (1-4), Potency (Weak/Average/Strong), Surge damage, active Kit/Modifier stat bonuses (handling Tactician dual-kit non-stacking rules cleanly), Winded & Dying Stamina thresholds, Recovery Value, grouped skills, and quick rules references with zero DB access.
Interactions:
- `app.schemas.draw_steel.DrawSteelCharacter`: input model.
- `app.builders.__init__.get_builder`: dispatches `SheetStyle.DRAW_STEEL` here.
- `app.ui.components.sheet_draw_steel.*` & `app.ui.components.cards.card_face`: consumes `view_data`.
"""

from __future__ import annotations

import re

from app.schemas.draw_steel import (
    DRAW_STEEL_CHARACTERISTICS,
    DRAW_STEEL_CLASS_DEFAULTS,
    DRAW_STEEL_SKILL_GROUPS,
    DrawSteelCharacter,
    DrawSteelModifier,
)

_TIER_BONUS_RE = re.compile(r"([+-]?\d+)\s*/\s*([+-]?\d+)\s*/\s*([+-]?\d+)")


def echelon_for_level(level: int) -> int:
    """Draw Steel Echelons: L1-3 = 1st, L4-6 = 2nd, L7-9 = 3rd, L10 = 4th."""
    lvl = max(1, min(10, int(level)))
    if lvl <= 3:
        return 1
    if lvl <= 6:
        return 2
    if lvl <= 9:
        return 3
    return 4


def parse_damage_tiers(raw: str | None) -> tuple[int, int, int]:
    """Parse a Kit damage bonus string like '+2/+2/+2' or '+0/+0/+4' into a 3-tuple."""
    if not raw:
        return (0, 0, 0)
    match = _TIER_BONUS_RE.search(str(raw))
    if not match:
        return (0, 0, 0)
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def format_damage_tiers(tiers: tuple[int, int, int]) -> str:
    """Format a non-zero 3-tier damage bonus tuple as '+2/+2/+2' (empty if all zero)."""
    if tiers == (0, 0, 0):
        return ""
    return "/".join(f"+{v}" if v >= 0 else str(v) for v in tiers)


def _aggregate_modifiers(modifiers: list[DrawSteelModifier], echelon: int) -> dict:
    """Aggregate active Kit and non-Kit modifiers.

    Draw Steel dual-kit rule (Tactician Field Arsenal): when two Kits are active,
    each numeric Kit bonus takes the HIGHER of the two Kits rather than summing.
    Non-Kit modifiers (Enchantment, Prayer, Augmentation, Ward, Other) stack additively.
    """
    active = [m for m in modifiers if m.active]
    kits = [m for m in active if m.modifier_kind == "Kit"]
    others = [m for m in active if m.modifier_kind != "Kit"]

    def _kit_max(attr: str) -> int:
        return max((int(getattr(m, attr, 0) or 0) for m in kits), default=0)

    def _other_sum(attr: str) -> int:
        return sum(int(getattr(m, attr, 0) or 0) for m in others)

    stamina_per_ech = _kit_max("stamina_per_echelon") + _other_sum("stamina_per_echelon")
    stamina_bonus = stamina_per_ech * echelon
    speed_bonus = _kit_max("speed_bonus") + _other_sum("speed_bonus")
    stability_bonus = _kit_max("stability_bonus") + _other_sum("stability_bonus")
    disengage_bonus = _kit_max("disengage_bonus") + _other_sum("disengage_bonus")
    melee_distance_bonus = _kit_max("melee_distance_bonus") + _other_sum("melee_distance_bonus")
    ranged_distance_bonus = _kit_max("ranged_distance_bonus") + _other_sum("ranged_distance_bonus")
    area_bonus = _kit_max("area_bonus") + _other_sum("area_bonus")

    def _combine_damage(attr: str) -> tuple[int, int, int]:
        kit_parsed = [parse_damage_tiers(getattr(m, attr, "")) for m in kits]
        best_kit = (
            max((t[0] for t in kit_parsed), default=0),
            max((t[1] for t in kit_parsed), default=0),
            max((t[2] for t in kit_parsed), default=0),
        )
        other_parsed = [parse_damage_tiers(getattr(m, attr, "")) for m in others]
        other_sum = (
            sum(t[0] for t in other_parsed),
            sum(t[1] for t in other_parsed),
            sum(t[2] for t in other_parsed),
        )
        return (
            best_kit[0] + other_sum[0],
            best_kit[1] + other_sum[1],
            best_kit[2] + other_sum[2],
        )

    melee_tiers = _combine_damage("melee_damage_bonus")
    ranged_tiers = _combine_damage("ranged_damage_bonus")

    return {
        "active_count": len(active),
        "kit_count": len(kits),
        "stamina_per_echelon": stamina_per_ech,
        "stamina_bonus": stamina_bonus,
        "speed_bonus": speed_bonus,
        "stability_bonus": stability_bonus,
        "disengage_bonus": disengage_bonus,
        "melee_distance_bonus": melee_distance_bonus,
        "ranged_distance_bonus": ranged_distance_bonus,
        "area_bonus": area_bonus,
        "melee_damage_tiers": melee_tiers,
        "ranged_damage_tiers": ranged_tiers,
        "melee_damage_display": format_damage_tiers(melee_tiers),
        "ranged_damage_display": format_damage_tiers(ranged_tiers),
    }


RULES_REFERENCE: dict[str, object] = {
    "power_roll_tiers": [
        {"tier": "Tier 1", "range": "≤ 11", "note": "Base outcome"},
        {"tier": "Tier 2", "range": "12 – 16", "note": "Standard outcome"},
        {"tier": "Tier 3", "range": "17 +", "note": "High outcome (Nat 19–20 is always a Critical Tier 3)"},
    ],
    "edges_banes": [
        {"modifier": "1 Edge", "effect": "+2 to Power Roll"},
        {"modifier": "2 Edges (Double Edge)", "effect": "Increase outcome by 1 Tier (no +2)"},
        {"modifier": "1 Bane", "effect": "−2 to Power Roll"},
        {"modifier": "2 Banes (Double Bane)", "effect": "Decrease outcome by 1 Tier (no −2)"},
    ],
    "turn_actions": {
        "Move Actions": ["Advance (move up to Speed)", "Disengage (shift up to Disengage value)", "Ride"],
        "Maneuvers": [
            "Aid Attack",
            "Catch Breath (spend 1 Recovery)",
            "Escape Grab",
            "Grab",
            "Knockback",
            "Make or Assist a Test",
            "Search for Hidden Creature",
            "Stand Up",
            "Use Consumable",
        ],
        "Main Actions": [
            "Charge (move + Melee Free Strike / Charge ability)",
            "Defend (double bane on attacks against you until next turn)",
            "Free Strike (Melee or Ranged)",
            "Heal (adjacent ally spends a Recovery or makes a save)",
            "Trade for Maneuver or Move Action",
        ],
    },
}


class DrawSteelBuilder:
    """Pure schema → view_data builder for `DrawSteelCharacter`."""

    def __init__(self, character: DrawSteelCharacter):
        self.c = character

    def build(self) -> dict:
        c = self.c
        echelon = echelon_for_level(c.level)

        char_scores: dict[str, int] = {
            key: int(getattr(c, key, 0)) for key, _, _ in DRAW_STEEL_CHARACTERISTICS
        }
        highest_char = max(char_scores.values()) if char_scores else 0

        # Potency characteristic: explicit override -> class default -> highest characteristic.
        potency_attr = c.potency_characteristic.strip().lower()
        if potency_attr not in char_scores:
            cls_defaults = DRAW_STEEL_CLASS_DEFAULTS.get(c.hero_class, {})
            potency_attr = str(cls_defaults.get("potency_attr", ""))
        potency_base = char_scores[potency_attr] if potency_attr in char_scores else highest_char
        potency = {
            "base_attr": potency_attr.title() if potency_attr in char_scores else "Highest",
            "base_value": potency_base,
            "weak": potency_base - 2,
            "average": potency_base - 1,
            "strong": potency_base,
        }

        surge_damage = max(1, highest_char)
        mod_totals = _aggregate_modifiers(c.modifiers, echelon)

        effective_stamina_max = max(1, c.stamina_max + mod_totals["stamina_bonus"])
        winded_threshold = effective_stamina_max // 2
        dying_limit = -winded_threshold
        recovery_value = (
            c.recovery_value_override
            if c.recovery_value_override is not None
            else max(1, effective_stamina_max // 3)
        )

        if c.stamina_current <= dying_limit:
            stamina_state = "dead"
            stamina_label = "Dead"
        elif c.stamina_current <= 0:
            stamina_state = "dying"
            stamina_label = "Dying"
        elif c.stamina_current <= winded_threshold:
            stamina_state = "winded"
            stamina_label = "Winded"
        else:
            stamina_state = "healthy"
            stamina_label = "Healthy"

        total_speed = max(0, c.base_speed + mod_totals["speed_bonus"])
        total_stability = c.base_stability + mod_totals["stability_bonus"]
        total_disengage = max(0, c.base_disengage + mod_totals["disengage_bonus"])

        # Group hero skills into the 5 official Draw Steel groups plus Custom.
        owned_lower = {s.strip().lower(): s.strip() for s in c.skills if s.strip()}
        known_lower: set[str] = set()
        skills_by_group: list[dict] = []
        for group_name, canonical_list in DRAW_STEEL_SKILL_GROUPS.items():
            entries = []
            for skill_name in canonical_list:
                known_lower.add(skill_name.lower())
                entries.append(
                    {
                        "name": skill_name,
                        "proficient": skill_name.lower() in owned_lower,
                    }
                )
            skills_by_group.append({"group": group_name, "skills": entries})

        custom_skills = [
            orig for low, orig in owned_lower.items() if low not in known_lower
        ]

        characteristics_list = [
            {
                "key": key,
                "label": label,
                "code": code,
                "value": char_scores[key],
                "display": f"+{char_scores[key]}" if char_scores[key] >= 0 else str(char_scores[key]),
            }
            for key, label, code in DRAW_STEEL_CHARACTERISTICS
        ]

        class_display = f"{c.hero_class} ({c.subclass})" if c.subclass else c.hero_class
        echelon_ordinal = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}[echelon]

        return {
            "style": c.style.value,
            "top_bar": {
                "name": c.name,
                "ancestry": c.ancestry,
                "hero_class": c.hero_class,
                "subclass": c.subclass,
                "class_display": class_display,
                "level": c.level,
                "echelon": echelon,
                "echelon_label": f"{echelon_ordinal} Echelon",
                "xp": c.xp,
                "victories": c.victories,
                "stamina_current": c.stamina_current,
                "stamina_max": effective_stamina_max,
                "stamina_temp": c.stamina_temp,
                "stamina_state": stamina_state,
                "stamina_label": stamina_label,
                "recoveries_current": c.recoveries_current,
                "recoveries_max": c.recoveries_max,
                "recovery_value": recovery_value,
                "heroic_resource_name": c.heroic_resource_name or "Heroic Resource",
                "heroic_resource_current": c.heroic_resource_current,
                "surges": c.surges,
                "surge_damage": surge_damage,
                "hero_tokens": c.hero_tokens,
            },
            "characteristics": characteristics_list,
            "characteristics_map": char_scores,
            "highest_characteristic": highest_char,
            "potency": potency,
            "vitals": {
                "stamina_current": c.stamina_current,
                "stamina_base_max": c.stamina_max,
                "stamina_kit_bonus": mod_totals["stamina_bonus"],
                "stamina_max": effective_stamina_max,
                "stamina_temp": c.stamina_temp,
                "winded": winded_threshold,
                "dying_limit": dying_limit,
                "stamina_state": stamina_state,
                "stamina_label": stamina_label,
                "recoveries_current": c.recoveries_current,
                "recoveries_max": c.recoveries_max,
                "recovery_value": recovery_value,
                "heroic_resource_name": c.heroic_resource_name or "Heroic Resource",
                "heroic_resource_current": c.heroic_resource_current,
                "surges": c.surges,
                "surge_damage": surge_damage,
            },
            "tactical": {
                "size": c.size,
                "speed": total_speed,
                "base_speed": c.base_speed,
                "speed_bonus": mod_totals["speed_bonus"],
                "stability": total_stability,
                "base_stability": c.base_stability,
                "stability_bonus": mod_totals["stability_bonus"],
                "disengage": total_disengage,
                "base_disengage": c.base_disengage,
                "disengage_bonus": mod_totals["disengage_bonus"],
                "immunities": list(c.immunities),
                "weaknesses": list(c.weaknesses),
            },
            "combat_bonuses": mod_totals,
            "skills_by_group": skills_by_group,
            "custom_skills": custom_skills,
            "rules_reference": RULES_REFERENCE,
        }
