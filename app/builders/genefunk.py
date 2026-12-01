"""
AI Helper Docstring
Purpose: Concrete Builder for GeneFunk 2090 — a biopunk/cyberpunk expansion of
D&D 5e (OGL 1.0a). Inherits the D&D 2014 baseline (no A5e Destiny, Strife, or
combat maneuvers; standard "Exhaustion" track) and layers on GeneFunk-specific
mechanics: Damage Reduction (DR) derived from equipped armor or non-stacking
Dermal Weave upgrades plus misc, Extra Senses, Bioware/Cybernetic/Daemon
Upgrades (cap 8, replacing 5e Attunement), Hacking vocabulary (levels 1–5),
Cadre & Mosaic Score, and metric movement.
Interactions:
- `app.builders.dnd5e.DnD2014Builder`: Base 5e view model.
- `app.builders.__init__.get_builder`: Dispatches `SheetStyle.GENEFUNK` here.
"""

from __future__ import annotations

import re

from app.builders.dnd5e import DnD2014Builder
from app.schemas.char_sheet_specific import Character

GENEFUNK_DEFAULT_UPGRADE_LIMIT = 8

GENEFUNK_SENSES: tuple[str, ...] = (
    "Acute Olfaction",
    "Darkvision",
    "Macrovision",
    "Microvision",
    "Penetration",
    "Spectrum",
)

MOSAIC_LIFESTYLES: dict[int, str] = {
    1: "Struggling",
    2: "Middle Class",
    3: "Middle Class",
    4: "Well Off",
    5: "Well Off",
    6: "Affluent",
    7: "Affluent",
    8: "Wealthy",
    9: "Wealthy",
    10: "Lavish",
}

_DR_RE = re.compile(r"\bDR\s+(\d+)\b", re.IGNORECASE)


def parse_dr_from_notes(notes: str | None) -> int:
    """Extract numeric Damage Reduction from an item's `notes` string (e.g. 'DR 4 | Concealable')."""
    if not notes:
        return 0
    m = _DR_RE.search(notes)
    return int(m.group(1)) if m else 0


def _compute_dr(character: Character) -> dict:
    """Derive GeneFunk 2090 Damage Reduction from equipped armor, Dermal Weave, and misc.

    Per GeneFunk 2090 rules, Dermal Weave DR does not stack with armor DR (use
    whichever is higher), while misc bonuses (e.g. vehicle DR or class features)
    add on top.
    """
    equipped_armor = next(
        (i for i in character.inventory
         if i.equipped and i.item_type == "armor" and not i.is_shield),
        None,
    )
    armor_dr = 0
    armor_name = None
    if equipped_armor is not None:
        armor_dr = (
            int(equipped_armor.damage_reduction)
            if equipped_armor.damage_reduction is not None
            else parse_dr_from_notes(equipped_armor.item_notes)
        )
        armor_name = equipped_armor.name

    # Installed upgrades that grant non-stacking base DR (e.g., Dermal Weave)
    upgrade_dr = 0
    upgrade_name = None
    for it in character.inventory:
        if it.item_type == "upgrade" and it.equipped and it.damage_reduction:
            val = int(it.damage_reduction)
            if val > upgrade_dr:
                upgrade_dr = val
                upgrade_name = it.name

    if upgrade_dr > armor_dr:
        base_dr = upgrade_dr
        base_source = upgrade_name
    elif armor_dr > 0:
        base_dr = armor_dr
        base_source = armor_name
    else:
        base_dr = 0
        base_source = None

    misc = int(character.dr_misc or 0)
    return {
        "total": max(0, base_dr + misc),
        "armor": armor_dr,
        "upgrade": upgrade_dr,
        "base": base_dr,
        "base_source": base_source,
        "misc": misc,
    }


class GeneFunkBuilder(DnD2014Builder):
    """GeneFunk 2090 sheet builder."""

    def build_top_bar(self):
        super().build_top_bar()
        dr_bd = _compute_dr(self.character)
        self.view_data["dr_breakdown"] = dr_bd
        self.view_data["top_bar"]["dr"] = dr_bd["total"]
        return self

    def build_combat_stats(self):
        super().build_combat_stats()
        dr_bd = self.view_data.get("dr_breakdown") or _compute_dr(self.character)
        self.view_data["dr_breakdown"] = dr_bd
        self.view_data["combat"]["dr"] = dr_bd["total"]
        self.view_data["combat"]["extra_senses"] = list(self.character.extra_senses or [])
        return self

    def build_details(self):
        super().build_details()
        score = max(1, min(10, int(self.character.mosaic_score or 1)))
        self.view_data["details"].update({
            "cadre": self.character.cadre or "",
            "mosaic_score": score,
            "mosaic_lifestyle": MOSAIC_LIFESTYLES.get(score, "Struggling"),
            "show_cadre_mosaic": True,
            "deity_suppressed": True,
        })
        return self

    def build_style_flags(self):
        super().build_style_flags()
        self.view_data["style_flags"].update({
            "show_attunement": False,
            "show_upgrades": True,
            "upgrade_default_limit": GENEFUNK_DEFAULT_UPGRADE_LIMIT,
            "show_damage_reduction": True,
            "show_extra_senses": True,
            "extra_sense_options": list(GENEFUNK_SENSES),
            "magic_tab_label": "Hacking",
            "spell_noun": "Hack",
            "speed_unit": "m",
            "ability_sources": [
                "Class",
                "Genome",
                "Genetic Enhancement",
                "Background",
                "Feat",
                "Upgrade",
                "Item",
                "DM Gift",
                "General",
            ],
        })
        return self
