"""Phase 4 regression tests: SystemSpec registry, unified DR & Mastery helpers, magic vocab, and dead-code cleanup."""

from __future__ import annotations

import pytest

from app.builders.base import (
    compute_damage_reduction,
    parse_dr_from_notes,
    resolve_magic_vocab,
)
from app.builders.dnd5e import default_weapon_mastery_limit
from app.builders.um5 import um5_default_weapon_mastery_limit
from app.rule_systems import (
    CREATOR_SYSTEM_SPECS,
    SYSTEM_SPECS,
    SheetStyle,
    SystemFamily,
    system_family_for,
    system_spec_for,
)
from app.schemas.char_sheet_global import MagicType
from app.schemas.char_sheet_specific import Character, CharacterClassEntry, InventoryItem
from app.services.character_seeding import default_money


def _blank_char(style: SheetStyle = SheetStyle.GENEFUNK, **overrides) -> Character:
    base = dict(
        owner_id="u1",
        style=style,
        name="Tester",
        race={"ancestry": "Human", "culture": None, "lineage": None},
        background="Technician",
        prof_bonus=2,
        ac={"base": 10, "misc": 0},
        initiative={"base": 0, "misc": 0},
        inspiration=False,
        conditions=[],
        speed=30,
        size="Medium",
        proficiency={"weapon": [], "armor": [], "language": [], "instrument": [], "tool": [], "game": []},
    )
    base.update(overrides)
    return Character(**base)


def test_system_specs_cover_every_sheet_style():
    """Every SheetStyle enum member has a complete SystemSpec entry."""
    assert set(SYSTEM_SPECS.keys()) == set(SheetStyle)
    assert len(CREATOR_SYSTEM_SPECS) == 10
    assert system_family_for(SheetStyle.DRAW_STEEL) == SystemFamily.DRAW_STEEL
    assert system_family_for(SheetStyle.DAGGERHEART) == SystemFamily.DAGGERHEART
    assert all(s.creator_visible for s in CREATOR_SYSTEM_SPECS)
    assert system_spec_for(SheetStyle.DND5E_2024).creator_visible is False
    assert system_spec_for(SheetStyle.DND5E_2024).origin_label == "Species"
    assert system_spec_for(SheetStyle.GENEFUNK).default_speed == 9
    assert system_spec_for(SheetStyle.CARBON).origin_label == "Origin"
    assert system_family_for(SheetStyle.SHADOWRUN_ANARCHY_2) == SystemFamily.SHADOWRUN_ANARCHY_2
    assert default_money(SheetStyle.CARBON) == {"₩": 0}
    assert default_money(SheetStyle.GENEFUNK) == {"シ": 0}
    assert default_money(SheetStyle.UM5) == {"$": 0}


@pytest.mark.parametrize(
    "notes, expected",
    [
        ("DR 4 | Concealable", 4),
        ("DR/3 Ballistic", 3),
        ("DR 2 (Ballistic)", 2),
        ("Light armor", 0),
        (None, 0),
    ],
)
def test_unified_parse_dr_from_notes(notes, expected):
    assert parse_dr_from_notes(notes) == expected


def test_unified_compute_damage_reduction_stacking_and_non_stacking():
    char = _blank_char(
        style=SheetStyle.CARBON,
        dr_misc=1,
        inventory=[
            InventoryItem(item_type="armor", name="Kevlar Vest", equipped=True, damage_reduction=2),
            InventoryItem(item_type="upgrade", name="Dermal Weave", equipped=True, damage_reduction=3, stacks_dr=False),
            InventoryItem(item_type="upgrade", name="Tungsten Frame", equipped=True, damage_reduction=2, stacks_dr=True),
        ],
    )
    # Non-stacking (GeneFunk): max(armor=2, upgrades=3) + misc=1 -> 4
    gf = compute_damage_reduction(char, allow_stacking_upgrades=False)
    assert gf["total"] == 4
    assert gf["base"] == 3
    assert gf["base_source"] == "Dermal Weave"

    # Stacking (Carbon): max(armor=2, non_stack=3) + stacking=2 + misc=1 -> 6
    cb = compute_damage_reduction(char, allow_stacking_upgrades=True)
    assert cb["total"] == 6
    assert cb["base"] == 5
    assert cb["base_source"] == "Dermal Weave + Tungsten Frame"


def test_table_driven_weapon_mastery_limits():
    dnd_char = _blank_char(
        style=SheetStyle.DND5E_2024,
        classes=[
            CharacterClassEntry(name="Fighter", level=10),
            CharacterClassEntry(name="Rogue", level=2),
        ],
    )
    assert default_weapon_mastery_limit(dnd_char) == 7  # 5 + 2

    um5_char = _blank_char(
        style=SheetStyle.UM5,
        classes=[
            CharacterClassEntry(name="Grounder", level=4),
            CharacterClassEntry(name="Gunslinger", level=1),
        ],
    )
    assert um5_default_weapon_mastery_limit(um5_char) == 7  # 4 + 3


def test_resolve_magic_vocab_presets():
    assert resolve_magic_vocab({"spell_noun": "Exploit"}, [])["dc_label"] == "Exploit Save DC"
    assert resolve_magic_vocab({"spell_noun": "Talent / Program"}, [])["atk_label"] == "Firewall Attack"
    assert resolve_magic_vocab({"spell_noun": "Hack"}, [])["ritual_label"] == "Take Your Time"
    assert resolve_magic_vocab({}, [{"magic_type": MagicType.HACKING.value}])["spell_noun"] == "Hack"
    assert resolve_magic_vocab({}, [{"magic_type": MagicType.PSIONICS.value}])["spell_noun"] == "Power"
    assert resolve_magic_vocab({}, [])["spell_noun"] == "Spell"


def test_removed_dead_symbols_stay_removed():
    import app.schemas.auth as auth_schema
    import app.schemas.char_sheet_global as global_schema
    import app.services.character_seeding as seeding_mod
    import app.services.user_service as user_mod
    import app.ui.theme as theme_mod

    assert not hasattr(theme_mod, "page_frame")
    assert not hasattr(user_mod, "get_user_count")
    assert not hasattr(auth_schema, "TokenPayload")
    assert not hasattr(global_schema, "CombatManeuver")
    assert not hasattr(seeding_mod, "_seed_classes_from_db")
    assert not hasattr(seeding_mod, "_aggregate_saves")
    assert not hasattr(seeding_mod, "_aggregate_proficiencies")
