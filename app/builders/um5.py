"""
AI Helper Docstring
Purpose: Concrete Builder for Ultramodern5 (UM5) — a sci-fi/modern *expansion* of
D&D 5e that shares the core 5e math while supporting UM5-specific optional rules:
- Optional 7th "Vigor" attribute & DARK magic (Phase 2/3, handled in BaseSheetBuilder)
- Optional 2024 Weapon Mastery tracking (`weapon_mastery_enabled`, per-character opt-in)
- Context-aware Magic / Hacking tab wording (Freediver → "Hacking", Vigor/DARK → "Magic",
  general/multiclass → "Magic & Hacking")
Interactions:
- `app.builders.dnd5e.py`: Inherits `DnD2014Builder` — the closest 5e baseline.
- `app.builders.__init__.get_builder`: dispatches `SheetStyle.UM5` here.
"""

from app.builders.base import compute_weapon_mastery_limit
from app.builders.dnd5e import DnD2014Builder
from app.schemas.char_sheet_global import MagicType


_UM5_MASTERY_TIERS: dict[str, tuple[tuple[int, int], ...]] = {
    "equestrian": ((1, 3),),
    "grounder": ((16, 6), (10, 5), (4, 4), (1, 3)),
    "gunslinger": ((1, 3),),
    "heavy": ((1, 3),),
    "infiltrator": ((1, 3),),
    "marshal": ((1, 3),),
    "marshall": ((1, 3),),
    "martial artist": ((1, 3),),
    "maverick": ((1, 3),),
    "sniper": ((1, 3),),
    "striker": ((1, 3),),
}


def um5_default_weapon_mastery_limit(character) -> int:
    """Compute the default UM5 2024 optional Weapon Mastery cap from class levels."""
    return compute_weapon_mastery_limit(character, _UM5_MASTERY_TIERS)


class Um5Builder(DnD2014Builder):
    """Ultramodern5 sheet builder with optional 2024 Weapon Mastery and context-aware Magic/Hacking labels."""

    def build_style_flags(self):
        super().build_style_flags()
        c = self.character
        flags = self.view_data["style_flags"]

        # Optional per-character 2024 Weapon Mastery tracking (mirrors Include Vigor).
        mastery_on = bool(getattr(c, "weapon_mastery_enabled", False))
        flags["show_weapon_mastery"] = mastery_on
        if mastery_on:
            flags["weapon_mastery_default_limit"] = um5_default_weapon_mastery_limit(c)

        # Uniform UM5 tab label so every UM5 sheet shares the same predictable
        # "Magic & Hacking" tab, while Freedivers without Vigor/DARK still get
        # native Dive Talent / Program wording inside the tab.
        flags["magic_tab_label"] = "Magic & Hacking"
        has_freediver = any(
            (ce.name or "").strip().lower() == "freediver"
            for ce in (c.classes or [])
        )
        has_chrysalis = any(
            (ce.name or "").strip().lower() == "chrysalis"
            for ce in (c.classes or [])
        )
        has_dark_or_vigor = bool(c.vigor_enabled) or any(
            r.magic_type == MagicType.DARK for r in (c.magic_resources or [])
        )
        if has_freediver and not has_dark_or_vigor:
            flags["spell_noun"] = "Talent / Program"
        elif has_chrysalis and not has_dark_or_vigor:
            flags["spell_noun"] = "Apex Talent"

        # Include UM5-native sources (Ladder, Archetype, Cybernetic) so players
        # can add active cybernetic abilities/trackers right from the Abilities tab.
        flags["ability_sources"] = [
            "Class",
            "Archetype",
            "Ladder",
            "Background",
            "Heritage",
            "Feat",
            "Cybernetic",
            "Item",
            "DM Gift",
            "General",
        ]
        return self
