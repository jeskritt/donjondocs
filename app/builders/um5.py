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

from app.builders.dnd5e import DnD2014Builder
from app.schemas.char_sheet_global import MagicType


_UM5_THREE_MASTERY_CLASSES = frozenset({
    "gunslinger",
    "heavy",
    "infiltrator",
    "marshal",
    "marshall",
    "martial artist",
    "sniper",
})


def um5_default_weapon_mastery_limit(character) -> int:
    """Compute the default UM5 2024 optional Weapon Mastery cap from class levels.

    Matches Ultramodern5-REDUX-DD2024-V1:
    - Grounder: 3 (L1–3), 4 (L4–9), 5 (L10–15), 6 (L16+)
    - Gunslinger / Heavy / Infiltrator / Marshal / Martial Artist / Sniper: 3
    - Other classes (Civilian, Face, Freediver, Magus, Medic, Techie): 0
      (can still be overridden manually via the Masteries limit dialog).
    """
    total = 0
    for ce in getattr(character, "classes", []) or []:
        cname = (ce.name or "").strip().lower()
        lvl = int(ce.level or 1)
        if cname == "grounder":
            total += 6 if lvl >= 16 else (5 if lvl >= 10 else (4 if lvl >= 4 else 3))
        elif cname in _UM5_THREE_MASTERY_CLASSES:
            total += 3
    return total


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
        has_dark_or_vigor = bool(c.vigor_enabled) or any(
            r.magic_type == MagicType.DARK for r in (c.magic_resources or [])
        )
        if has_freediver and not has_dark_or_vigor:
            flags["spell_noun"] = "Talent / Program"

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
