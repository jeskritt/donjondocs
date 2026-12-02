"""
AI Helper Docstring
Purpose: Concrete execution of the Builder pattern for D&D 5e (2014 / SRD 5.1 and 2024 / SRD 5.2) logic.
Interactions:
- `app.builders.base.py`: Inherits `BaseSheetBuilder` functionality.
- `app.builders.__init__.py`: Dispatches `SheetStyle.DND5E` (`DnD2014Builder`) and `SheetStyle.DND5E_2024` (`DnD2024Builder`).
"""

from app.builders.base import BaseSheetBuilder, compute_weapon_mastery_limit


_DND2024_MASTERY_TIERS: dict[str, tuple[tuple[int, int], ...]] = {
    "fighter": ((16, 6), (10, 5), (4, 4), (1, 3)),
    "barbarian": ((10, 4), (4, 3), (1, 2)),
    "paladin": ((1, 2),),
    "ranger": ((1, 2),),
    "rogue": ((1, 2),),
}


class DnD2014Builder(BaseSheetBuilder):
    def build_details(self):
        super().build_details()
        # Drop Destiny
        self.view_data['details']['destiny'] = None
        return self

    def build_combat_stats(self):
        super().build_combat_stats()
        # Rename fatigue label to Exhaustion (D&D 5e terminology)
        self.view_data['combat']['fatigue_label'] = 'Exhaustion'
        self.view_data['combat']['exhaustion_label'] = 'Exhaustion'
        return self

    def build_combat_maneuvers(self):
        # DnD 5e does not use Combat Maneuvers (A5e only)
        self.view_data['combat_maneuvers'] = None
        return self


def default_weapon_mastery_limit(character) -> int:
    """Compute the default 2024 D&D 5e Weapon Mastery cap from class levels."""
    return compute_weapon_mastery_limit(character, _DND2024_MASTERY_TIERS)


class DnD2024Builder(DnD2014Builder):
    """Builder for D&D 5e (2024 / SRD 5.2) sheets.

    Shares the core 5e view structure with `DnD2014Builder` and adds lightweight
    2024 terminology/rules hints (Species label, Weapon Mastery tracking, and
    2024 Exhaustion penalty tooltip).
    """

    def build_combat_stats(self):
        super().build_combat_stats()
        self.view_data['combat']['exhaustion_tooltip'] = (
            "2024 rules: Each level imposes −2 to D20 Tests and −5 ft Speed (6 = Death)."
        )
        return self

    def build_style_flags(self):
        super().build_style_flags()
        self.view_data['style_flags']['species_label'] = 'Species'
        self.view_data['style_flags']['show_weapon_mastery'] = True
        self.view_data['style_flags']['weapon_mastery_default_limit'] = default_weapon_mastery_limit(self.character)
        return self
