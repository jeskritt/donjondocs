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

from app.builders.base import compute_damage_reduction, parse_dr_from_notes  # noqa: F401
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


def _compute_dr(character: Character) -> dict:
    """Derive GeneFunk 2090 Damage Reduction (non-stacking armor vs Dermal Weave + misc)."""
    return compute_damage_reduction(character, allow_stacking_upgrades=False)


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
