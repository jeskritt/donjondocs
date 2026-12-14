"""
AI Helper Docstring
Purpose: Pure schema -> view_data builder for Daggerheart (Core + Hope & Fear) characters (`DaggerheartBuilder`). Derives Tier (1-4), effective Evasion, Armor Score (capped at 12), Major & Severe Damage Thresholds (armored vs unarmored + level + bonuses), Proficiency-scaled weapon damage expressions (including Brawler dual-die `d8+d6`), Hope cap (`6 - scars`), Burden status, Gold summary, and an inline Daggerheart rules reference with zero DB access.
Interactions:
- `app.schemas.daggerheart.DaggerheartCharacter`: input model.
- `app.builders.__init__.get_builder`: dispatches `SheetStyle.DAGGERHEART` here.
- `app.ui.components.sheet_daggerheart.*` & `app.ui.components.cards.card_face`: consumes `view_data`.
"""

from __future__ import annotations

import re

from app.schemas.daggerheart import (
    DAGGERHEART_DOMAINS,
    DAGGERHEART_TRAITS,
    DaggerheartCharacter,
    DaggerheartWeapon,
)


_DIE_TERM_RE = re.compile(r"(?<!\d)d(\d+)", re.I)


def tier_for_level(level: int) -> int:
    """Official Daggerheart Tiers: L1 = Tier 1, L2-4 = Tier 2, L5-7 = Tier 3, L8-10 = Tier 4."""
    lvl = max(1, min(10, int(level)))
    if lvl == 1:
        return 1
    if lvl <= 4:
        return 2
    if lvl <= 7:
        return 3
    return 4


def scale_weapon_damage(damage_expr: str, proficiency: int) -> str:
    """Apply Daggerheart Proficiency to a weapon's damage dice expression.

    Examples:
        - `d8+1 phy` with prof 2 -> `2d8+1 phy`
        - `d8+d6 phy` (Brawler's Strike) with prof 3 -> `3d8+3d6 phy`
        - `2d6+3 mag` (already has explicit count) -> unchanged
    """
    expr = (damage_expr or "").strip()
    if not expr:
        return ""
    prof = max(1, int(proficiency or 1))
    return _DIE_TERM_RE.sub(lambda m: f"{prof}d{m.group(1)}", expr)


def evaluate_damage_severity(raw_damage: int, major: int, severe: int) -> dict[str, object]:
    """Classify incoming raw damage against Major & Severe thresholds (SRD p.20)."""
    dmg = max(0, int(raw_damage))
    if dmg <= 0:
        return {"severity": "None", "hp_loss": 0, "reduced_severity": "None", "reduced_hp_loss": 0}
    if dmg >= severe:
        return {"severity": "Severe", "hp_loss": 3, "reduced_severity": "Major", "reduced_hp_loss": 2}
    if dmg >= major:
        return {"severity": "Major", "hp_loss": 2, "reduced_severity": "Minor", "reduced_hp_loss": 1}
    return {"severity": "Minor", "hp_loss": 1, "reduced_severity": "None", "reduced_hp_loss": 0}


def _burden_hands(weapon: DaggerheartWeapon | None) -> int:
    if weapon is None:
        return 0
    low = (weapon.burden or "").lower()
    if "two" in low or "2" in low:
        return 2
    if "one" in low or "1" in low:
        return 1
    return 0


DAGGERHEART_RULES_REFERENCE: dict[str, object] = {
    "duality_outcomes": [
        {"outcome": "Critical Success", "rule": "Doubles on Hope & Fear dice — automatic success, gain 1 Hope, clear 1 Stress, and deal max possible die damage + rolled damage!"},
        {"outcome": "Success with Hope", "rule": "Total ≥ Difficulty and Hope > Fear — you succeed and gain 1 Hope."},
        {"outcome": "Success with Fear", "rule": "Total ≥ Difficulty and Fear > Hope — you succeed with a complication/cost; GM gains 1 Fear."},
        {"outcome": "Failure with Hope", "rule": "Total < Difficulty and Hope > Fear — you fail with a minor consequence, but still gain 1 Hope."},
        {"outcome": "Failure with Fear", "rule": "Total < Difficulty and Fear > Hope — things go badly; GM gains 1 Fear and makes a hard move."},
    ],
    "hope_uses": [
        "Help an Ally (1 Hope): roll a d6 Advantage Die and add to their roll.",
        "Utilize an Experience (1 Hope): add an applicable Experience modifier to your roll.",
        "Tag Team Roll (3 Hope, 1/session): combine actions with an ally and pick the better roll.",
        "Class Hope Feature (3 Hope): trigger your class's signature Hope Feature.",
    ],
    "ranges": [
        {"range": "Melee", "desc": "Within reach (touching / 1 sq)"},
        {"range": "Very Close", "desc": "5–10 ft (card length / 3 sq) — move to Melee free as part of an action"},
        {"range": "Close", "desc": "10–30 ft (pencil length / 6 sq) — move to Melee free as part of an action"},
        {"range": "Far", "desc": "30–100 ft (paper length / 12 sq) — Agility Roll required to sprint in danger"},
        {"range": "Very Far", "desc": "100–300 ft (13+ sq) — Agility Roll required to reposition in danger"},
    ],
    "death_moves": [
        {"move": "Blaze of Glory", "desc": "Take one final action that automatically critically succeeds (with GM approval), then cross the veil of death."},
        {"move": "Avoid Death", "desc": "Drop unconscious; roll Hope Die — if ≤ Level, gain a Scar (permanently cross out 1 Hope slot)."},
        {"move": "Risk It All", "desc": "Roll Duality Dice — if Hope > Fear, stay up and clear HP/Stress equal to Hope Die; if Fear > Hope, cross the veil of death; on doubles, clear ALL HP & Stress!"},
    ],
    "downtime_moves": {
        "Short Rest (Pick 2, max 3 in a row)": [
            "Tend to Wounds: Clear 1d4 + Tier Hit Points (self or ally).",
            "Clear Stress: Clear 1d4 + Tier Stress.",
            "Repair Armor: Clear 1d4 + Tier Armor Slots (self or ally).",
            "Prepare: Gain 1 Hope (or 2 Hope each if preparing with 1+ allies).",
        ],
        "Long Rest (Pick 2)": [
            "Tend to All Wounds: Clear ALL Hit Points (self or ally).",
            "Clear All Stress: Clear ALL Stress.",
            "Repair All Armor: Clear ALL Armor Slots (self or ally).",
            "Prepare: Gain 1 Hope (or 2 Hope each with allies).",
            "Work on a Project: Advance a long-term countdown.",
        ],
    },
}


class DaggerheartBuilder:
    """Pure schema -> view_data builder for `DaggerheartCharacter`."""

    def __init__(self, character: DaggerheartCharacter):
        self.c = character

    def build(self) -> dict:
        c = self.c
        tier = tier_for_level(c.level)

        # Effective Evasion & Armor Score (hard cap 12 per SRD p.29)
        evasion = max(0, int(c.evasion_base) + int(c.evasion_bonus))
        has_armor = c.active_armor is not None and bool((c.active_armor.name or "").strip())
        base_armor_score = int(c.active_armor.base_armor_score) if has_armor and c.active_armor else 0
        armor_score = max(0, min(12, base_armor_score + int(c.armor_score_bonus)))
        armor_marked = max(0, min(armor_score, int(c.armor_slots_marked)))
        armor_remaining = max(0, armor_score - armor_marked)

        # Damage Thresholds (SRD p.29: Armored = base + level + bonus; Unarmored = level / 2*level + bonus)
        if has_armor and c.active_armor:
            major_threshold = max(1, int(c.active_armor.base_major) + c.level + int(c.major_threshold_bonus))
            severe_threshold = max(major_threshold + 1, int(c.active_armor.base_severe) + c.level + int(c.severe_threshold_bonus))
        else:
            major_threshold = max(1, c.level + int(c.major_threshold_bonus))
            severe_threshold = max(major_threshold + 1, (2 * c.level) + int(c.severe_threshold_bonus))

        # HP, Stress, Hope & Scars (upward marking with remaining shown clearly)
        hp_marked = max(0, min(c.hp_max, int(c.hp_marked)))
        hp_remaining = max(0, c.hp_max - hp_marked)
        stress_marked = max(0, min(c.stress_max, int(c.stress_marked)))
        stress_remaining = max(0, c.stress_max - stress_marked)
        stress_full = stress_marked >= c.stress_max
        hp_full = hp_marked >= c.hp_max

        hope_max = max(0, 6 - max(0, min(6, int(c.scars))))
        hope_current = max(0, min(hope_max, int(c.hope_current)))

        # Traits list
        marked_set = {m.strip().lower() for m in (c.marked_traits or [])}
        traits_list = []
        traits_map: dict[str, int] = {}
        for key, label, keywords in DAGGERHEART_TRAITS:
            val = int(getattr(c, key, 0))
            traits_map[key] = val
            traits_list.append(
                {
                    "key": key,
                    "label": label,
                    "keywords": keywords,
                    "value": val,
                    "display": f"+{val}" if val >= 0 else str(val),
                    "marked": key in marked_set,
                }
            )

        # Active Domains (including optional Multiclass domain)
        active_domains: list[dict[str, str]] = []
        seen_dom: set[str] = set()
        for dom in list(c.domains or []) + ([c.multiclass_domain] if c.multiclass_domain else []):
            clean_dom = (dom or "").strip()
            if clean_dom and clean_dom.lower() not in seen_dom:
                seen_dom.add(clean_dom.lower())
                active_domains.append(
                    {"name": clean_dom, "color": DAGGERHEART_DOMAINS.get(clean_dom, "#A855F7")}
                )

        # Weapon views with Proficiency-scaled dice & Burden calculation
        def _weapon_view(w: DaggerheartWeapon | None) -> dict | None:
            if w is None:
                return None
            trait_key = (w.trait or "").strip().lower()
            t_mod = traits_map.get(trait_key, 0)
            return {
                "id": w.id,
                "name": w.name,
                "category": w.category,
                "tier": w.tier,
                "trait": w.trait,
                "trait_mod": f"+{t_mod}" if t_mod >= 0 else str(t_mod),
                "range": w.range,
                "damage_raw": w.damage,
                "damage_scaled": scale_weapon_damage(w.damage, c.proficiency),
                "burden": w.burden,
                "hands": _burden_hands(w),
                "feature": w.feature,
                "is_custom": w.is_custom,
            }

        primary_view = _weapon_view(c.primary_weapon)
        secondary_view = _weapon_view(c.secondary_weapon)
        inv_weapon_views = [_weapon_view(w) for w in (c.inventory_weapons or [])]
        total_hands = _burden_hands(c.primary_weapon) + _burden_hands(c.secondary_weapon)
        # Warrior's Combat Training ignores burden; everyone else maxes at 2 hands.
        burden_warning = total_hands > 2 and c.hero_class.strip().lower() != "warrior"

        # Heritage & Class display
        ancestry_display = (
            f"{c.ancestry} / {c.mixed_ancestry}" if c.mixed_ancestry.strip() else c.ancestry
        )
        heritage_bits = [b for b in (c.community, ancestry_display, c.transformation) if b and b.strip()]
        heritage_display = " • ".join(heritage_bits)
        class_display = f"{c.hero_class} ({c.subclass})" if c.subclass else c.hero_class
        if c.multiclass_class:
            mc = f"{c.multiclass_class} ({c.multiclass_subclass})" if c.multiclass_subclass else c.multiclass_class
            class_display = f"{class_display} / {mc}"

        # Gold summary
        g = c.gold
        total_handfuls_equiv = (g.chests * 100) + (g.bags * 10) + g.handfuls + (g.coins / 10.0 if g.use_coins else 0.0)
        gold_parts = []
        if g.chests:
            gold_parts.append(f"{g.chests} Chest" + ("s" if g.chests != 1 else ""))
        if g.bags:
            gold_parts.append(f"{g.bags} Bag" + ("s" if g.bags != 1 else ""))
        if g.handfuls or not gold_parts:
            gold_parts.append(f"{g.handfuls} Handful" + ("s" if g.handfuls != 1 else ""))
        if g.use_coins and g.coins:
            gold_parts.append(f"{g.coins} Coin" + ("s" if g.coins != 1 else ""))

        return {
            "style": c.style.value,
            "top_bar": {
                "name": c.name,
                "pronouns": c.pronouns,
                "heritage_display": heritage_display,
                "ancestry_display": ancestry_display,
                "community": c.community,
                "transformation": c.transformation,
                "hero_class": c.hero_class,
                "subclass": c.subclass,
                "class_display": class_display,
                "level": c.level,
                "tier": tier,
                "tier_label": f"Tier {tier}",
                "evasion": evasion,
                "armor_score": armor_score,
                "armor_marked": armor_marked,
                "armor_remaining": armor_remaining,
                "hp_marked": hp_marked,
                "hp_max": c.hp_max,
                "hp_remaining": hp_remaining,
                "hp_full": hp_full,
                "stress_marked": stress_marked,
                "stress_max": c.stress_max,
                "stress_remaining": stress_remaining,
                "stress_full": stress_full,
                "hope_current": hope_current,
                "hope_max": hope_max,
                "scars": c.scars,
                "proficiency": c.proficiency,
                "domains": active_domains,
                "spellcast_trait": c.spellcast_trait,
                "short_rests_since_long": c.short_rests_since_long,
            },
            "traits": traits_list,
            "traits_map": traits_map,
            "vitals": {
                "evasion": evasion,
                "evasion_base": c.evasion_base,
                "evasion_bonus": c.evasion_bonus,
                "armor_score": armor_score,
                "armor_marked": armor_marked,
                "armor_remaining": armor_remaining,
                "hp_marked": hp_marked,
                "hp_max": c.hp_max,
                "hp_remaining": hp_remaining,
                "hp_full": hp_full,
                "stress_marked": stress_marked,
                "stress_max": c.stress_max,
                "stress_remaining": stress_remaining,
                "stress_full": stress_full,
                "hope_current": hope_current,
                "hope_max": hope_max,
                "scars": c.scars,
                "major_threshold": major_threshold,
                "severe_threshold": severe_threshold,
                "unarmored": not has_armor,
            },
            "combat": {
                "proficiency": c.proficiency,
                "primary_weapon": primary_view,
                "secondary_weapon": secondary_view,
                "inventory_weapons": inv_weapon_views,
                "total_hands": total_hands,
                "burden_warning": burden_warning,
                "active_armor": c.active_armor.model_dump() if has_armor and c.active_armor else None,
            },
            "gold": {
                "coins": g.coins,
                "handfuls": g.handfuls,
                "bags": g.bags,
                "chests": g.chests,
                "use_coins": g.use_coins,
                "summary": ", ".join(gold_parts),
                "total_handfuls_equiv": round(total_handfuls_equiv, 1),
                "over_chest_limit": g.chests > 1,
            },
            "domains": active_domains,
            "rules_reference": DAGGERHEART_RULES_REFERENCE,
        }
