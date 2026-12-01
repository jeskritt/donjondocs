"""
AI Helper Docstring
Purpose: Concrete Builder for Carbon 2185 — a cyberpunk 5e OGL 1.0a RPG.
Inherits the D&D 2014 baseline and layers on Carbon-specific mechanics:
- Six abilities: STR, DEX, CON, INT, TEC (Technology), PEO (People)
- Three named saving throws: Fortitude (CON), Reflex (DEX), Mind (INT)
- Ballistic Damage Reduction (DR) from equipped armor plus stacking DR
  augmentations (e.g., Tungsten Armored Bodyform) and misc
- Augmentations across 7 body slots (Tiers 0–5) with Blood Toxicity tracking
  (Basic Limit = max(2, 2 × CON mod), Upper = 4 × CON mod, Fatal = 5 × CON mod)
- Street & Corporate Influence (0–20), Vice, and Careers
- Hacker Exploits & Botnet Uses (single-pool resource, no spell slots)
- Helmets (+1/+2/+3 AC) via `is_shield`, Wonlongs ('₩') currency
Interactions:
- `app.builders.dnd5e.DnD2014Builder`: Base 5e view model.
- `app.builders.__init__.get_builder`: Dispatches `SheetStyle.CARBON` here.
"""

from __future__ import annotations

import re

from app.builders.base import _PROF_MULT, _modifier, _score_total
from app.builders.dnd5e import DnD2014Builder
from app.schemas.char_sheet_specific import Character

CARBON_BLOOD_TOX_BY_TIER: dict[int, int] = {
    0: 0,
    1: 1,
    2: 2,
    3: 4,
    4: 6,
    5: 8,
}

CARBON_SAVE_LABELS: dict[str, str] = {
    "CON": "Fortitude",
    "DEX": "Reflex",
    "INT": "Mind",
}

CARBON_BODY_SLOTS: tuple[str, ...] = (
    "Neural",
    "Eyes",
    "Right Arm",
    "Left Arm",
    "Arms (Either)",
    "Arm (Dominant)",
    "Arms (Both)",
    "Torso",
    "Skin",
    "Legs",
    "Any",
)

_CARBON_DR_RE = re.compile(r"\bDR\s*/?\s*(\d+)\b", re.IGNORECASE)


def parse_carbon_dr_from_notes(notes: str | None) -> int:
    """Extract numeric Damage Reduction from Carbon armor notes (e.g. 'DR 2 (Ballistic)' or 'DR/3 Ballistic')."""
    if not notes:
        return 0
    m = _CARBON_DR_RE.search(notes)
    return int(m.group(1)) if m else 0


def _compute_carbon_dr(character: Character) -> dict:
    """Derive Carbon 2185 Ballistic DR from equipped armor, stacking DR augmentations, and misc."""
    equipped_armor = next(
        (
            i for i in character.inventory
            if i.equipped and i.item_type == "armor" and not i.is_shield
        ),
        None,
    )
    armor_dr = 0
    armor_name = None
    if equipped_armor is not None:
        armor_dr = (
            int(equipped_armor.damage_reduction)
            if equipped_armor.damage_reduction is not None
            else parse_carbon_dr_from_notes(equipped_armor.item_notes)
        )
        armor_name = equipped_armor.name

    stacking_aug_dr = 0
    non_stacking_aug_dr = 0
    non_stacking_aug_name = None
    stacking_sources: list[str] = []

    for it in character.inventory:
        if it.item_type == "upgrade" and it.equipped and it.damage_reduction:
            val = int(it.damage_reduction)
            if it.stacks_dr:
                stacking_aug_dr += val
                stacking_sources.append(it.name)
            elif val > non_stacking_aug_dr:
                non_stacking_aug_dr = val
                non_stacking_aug_name = it.name

    if non_stacking_aug_dr > armor_dr:
        base_dr = non_stacking_aug_dr
        base_source = non_stacking_aug_name
    elif armor_dr > 0:
        base_dr = armor_dr
        base_source = armor_name
    else:
        base_dr = 0
        base_source = None

    misc = int(character.dr_misc or 0)
    total = max(0, base_dr + stacking_aug_dr + misc)
    source_parts = [p for p in [base_source, *stacking_sources] if p]
    return {
        "total": total,
        "armor": armor_dr,
        "upgrade": stacking_aug_dr + non_stacking_aug_dr,
        "base": base_dr + stacking_aug_dr,
        "base_source": " + ".join(source_parts) if source_parts else None,
        "misc": misc,
    }


def _compute_blood_toxicity(character: Character) -> dict:
    """Compute Carbon 2185 Blood Toxicity from installed augmentations and CON modifier.

    Rules (CRB p.89-90):
    - Basic Blood Toxicity Limit = max(2, 2 × CON mod) (+ misc from meds like Lukolite/Lymphomight)
    - Upper Blood Toxicity Limit = max(4, 4 × CON mod) (+ 2 × misc)
    - Fatal Threshold = max(5, 5 × CON mod)
    - Above basic: Poisoned
    - Above upper: Poisoned & Incapacitated
    - Above fatal: Instant death
    """
    con_mod = _modifier(_score_total(character.con_score))
    misc = int(character.blood_tox_limit_misc or 0)
    basic_limit = max(2, 2 * con_mod) + misc
    upper_limit = max(4, 4 * con_mod) + (2 * misc)
    fatal_limit = max(5, 5 * con_mod) + (2 * misc)

    current = 0
    for it in character.inventory:
        if it.item_type != "upgrade" or not it.equipped:
            continue
        if it.blood_toxicity is not None:
            current += max(0, int(it.blood_toxicity))
        elif it.upgrade_tier is not None:
            current += CARBON_BLOOD_TOX_BY_TIER.get(int(it.upgrade_tier), 0)

    if current > fatal_limit:
        status = "Fatal"
    elif current > upper_limit:
        status = "Poisoned & Incapacitated"
    elif current > basic_limit:
        status = "Poisoned"
    else:
        status = "Safe"

    return {
        "current": current,
        "basic_limit": basic_limit,
        "upper_limit": upper_limit,
        "fatal_limit": fatal_limit,
        "misc": misc,
        "status": status,
    }


class CarbonBuilder(DnD2014Builder):
    """Carbon 2185 sheet builder."""

    def build_top_bar(self):
        super().build_top_bar()
        dr_bd = _compute_carbon_dr(self.character)
        self.view_data["dr_breakdown"] = dr_bd
        self.view_data["top_bar"]["dr"] = dr_bd["total"]
        self.view_data["blood_toxicity"] = _compute_blood_toxicity(self.character)
        return self

    def build_attributes(self):
        """Emit Carbon 2185's 6 abilities (STR, DEX, CON, INT, TEC, PEO) and 3 named saves."""
        c = self.character
        save_map = {st.attribute: st for st in c.saving_throws}

        scores = [
            ("STR", c.str_score),
            ("DEX", c.dex_score),
            ("CON", c.con_score),
            ("INT", c.int_score),
            ("TEC", c.tec_score),
            ("PEO", c.peo_score),
        ]

        self.view_data["vigor_enabled"] = False
        attributes = []
        for label, s in scores:
            total = _score_total(s)
            mod = _modifier(total)
            save_label = CARBON_SAVE_LABELS.get(label, "")
            has_save = bool(save_label)

            if has_save:
                st = save_map.get(label)
                save_prof = st.proficiency if st else 0
                save_misc = st.misc if st else 0
                save_bonus = int(c.prof_bonus * _PROF_MULT.get(save_prof, 0))
                save_total = mod + save_bonus + save_misc
            else:
                save_prof = 0
                save_misc = 0
                save_total = mod

            attributes.append({
                "label": label,
                "total": total,
                "modifier": mod,
                "base": s.base,
                "racial": s.racial,
                "level": s.level,
                "misc": s.misc,
                "has_save": has_save,
                "save_label": save_label,
                "save_proficiency": save_prof,
                "save_misc": save_misc,
                "save_total": save_total,
            })

        self.view_data["attributes"] = attributes
        return self

    def build_combat_stats(self):
        super().build_combat_stats()
        dr_bd = self.view_data.get("dr_breakdown") or _compute_carbon_dr(self.character)
        btox = self.view_data.get("blood_toxicity") or _compute_blood_toxicity(self.character)
        self.view_data["dr_breakdown"] = dr_bd
        self.view_data["blood_toxicity"] = btox
        self.view_data["combat"]["dr"] = dr_bd["total"]
        self.view_data["combat"]["blood_toxicity"] = btox
        return self

    def build_details(self):
        super().build_details()
        self.view_data["details"].update({
            "street_influence": max(0, min(20, int(self.character.street_influence or 0))),
            "corporate_influence": max(0, min(20, int(self.character.corporate_influence or 0))),
            "vice": self.character.vice or "",
            "careers": self.character.careers or "",
            "show_carbon_details": True,
            "deity_suppressed": True,
            "alignment_suppressed": True,
        })
        return self

    def build_style_flags(self):
        super().build_style_flags()
        self.view_data["style_flags"].update({
            "attribute_order": ["STR", "DEX", "CON", "INT", "TEC", "PEO"],
            "named_saves": True,
            "show_attunement": False,
            "show_upgrades": True,
            "upgrade_noun": "Augmentation",
            "upgrade_tab_label": "Augmentations",
            "use_blood_toxicity": True,
            "show_damage_reduction": True,
            "dr_label": "DR (Ballistic)",
            "shield_noun": "Helmet",
            "magic_tab_label": "Hacking",
            "spell_noun": "Exploit",
            "exploit_pool_label": "Botnet Uses",
            "speed_unit": "ft",
            "ability_sources": [
                "Class",
                "Origin",
                "Career",
                "Augmentation",
                "Vice",
                "Item",
                "DM Gift",
                "General",
            ],
        })
        return self
