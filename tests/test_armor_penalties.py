"""Unit and service tests for armor Strength requirements and Stealth disadvantage surfacing."""

from __future__ import annotations

import pytest

from app.builders.dnd5e import DnD2024Builder
from app.builders.genefunk import GeneFunkBuilder
from app.rule_systems import SheetStyle
from app.schemas.char_sheet_global import CustomArmorInput
from app.schemas.char_sheet_specific import (
    AbilityScore,
    Character,
    CharacterSkillSimple,
    InventoryItem,
)
from app.services.global_items_service import add_custom_armor
from app.services.inventory_helpers import (
    parse_armor_stealth_disadv,
    parse_armor_strength_req,
)


def _char(style: SheetStyle = SheetStyle.DND5E_2024, **overrides) -> Character:
    base = dict(
        owner_id="u1",
        style=style,
        name="Brann",
        race={"ancestry": "Human", "culture": None, "lineage": None},
        background="Soldier",
        prof_bonus=2,
        ac={"base": 10, "misc": 0},
        initiative={"base": 0, "misc": 0},
        inspiration=False,
        conditions=[],
        speed=9 if style == SheetStyle.GENEFUNK else 30,
        size="Medium",
        proficiency={"weapon": [], "armor": [], "language": [], "instrument": [], "tool": [], "game": []},
        str_score=AbilityScore(base=10),
        skills=[
            CharacterSkillSimple(name="Stealth", attribute="DEX"),
            CharacterSkillSimple(name="Athletics", attribute="STR"),
        ],
    )
    base.update(overrides)
    return Character(**base)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Str 15", 15),
        ("STR 13", 13),
        ("14", 14),
        (15, 15),
        ("-", None),
        ("—", None),
        ("", None),
        (None, None),
        (0, None),
        (True, None),
    ],
)
def test_parse_armor_strength_req(raw, expected):
    assert parse_armor_strength_req(raw) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        (True, True),
        ("Yes", True),
        ("Disadvantage", True),
        ("disadv", True),
        ("No", False),
        ("-", False),
        ("", False),
        (None, False),
        (False, False),
    ],
)
def test_parse_armor_stealth_disadv(raw, expected):
    assert parse_armor_stealth_disadv(raw) is expected


def test_unequipped_heavy_armor_imposes_no_penalties():
    c = _char(
        inventory=[
            InventoryItem(
                item_type="armor",
                name="Plate Armor",
                equipped=False,
                base_ac=18,
                dex_cap=0,
                strength_requirement="Str 15",
                stealth_disadvantage=True,
            )
        ]
    )
    vd = DnD2024Builder(c).build()
    assert vd["top_bar"]["speed"] == 30
    assert vd["top_bar"]["speed_penalty"] == 0
    assert vd["top_bar"]["speed_tooltip"] == ""
    assert vd["armor_penalties"]["stealth_disadvantage"] is False
    stealth = next(s for s in vd["skills"] if s["name"] == "Stealth")
    assert stealth["disadvantage"] is False


def test_equipped_heavy_armor_reduces_speed_and_flags_stealth():
    c = _char(
        str_score=AbilityScore(base=12),
        inventory=[
            InventoryItem(
                item_type="armor",
                name="Plate Armor",
                equipped=True,
                base_ac=18,
                dex_cap=0,
                strength_requirement="Str 15",
                stealth_disadvantage=True,
            )
        ],
    )
    vd = DnD2024Builder(c).build()
    assert vd["top_bar"]["speed"] == 20
    assert vd["top_bar"]["speed_base"] == 30
    assert vd["top_bar"]["speed_penalty"] == 10
    assert "Plate Armor" in vd["top_bar"]["speed_tooltip"]
    assert "STR 15" in vd["top_bar"]["speed_tooltip"]
    assert "STR 12" in vd["top_bar"]["speed_tooltip"]

    pen = vd["armor_penalties"]
    assert pen["str_unmet"] is True
    assert pen["stealth_disadvantage"] is True
    assert pen["stealth_sources"] == ["Plate Armor"]

    stealth = next(s for s in vd["skills"] if s["name"] == "Stealth")
    athletics = next(s for s in vd["skills"] if s["name"] == "Athletics")
    assert stealth["disadvantage"] is True
    assert "Plate Armor" in stealth["disadvantage_reason"]
    assert athletics["disadvantage"] is False


def test_meeting_strength_clears_speed_penalty_but_keeps_stealth_disadv():
    c = _char(
        str_score=AbilityScore(base=15),
        inventory=[
            InventoryItem(
                item_type="armor",
                name="Plate Armor",
                equipped=True,
                base_ac=18,
                dex_cap=0,
                strength_requirement="Str 15",
                stealth_disadvantage=True,
            )
        ],
    )
    vd = DnD2024Builder(c).build()
    assert vd["top_bar"]["speed"] == 30
    assert vd["top_bar"]["speed_penalty"] == 0
    assert vd["armor_penalties"]["str_unmet"] is False
    assert vd["armor_penalties"]["stealth_disadvantage"] is True


def test_genefunk_metric_speed_penalty_and_zero_floor():
    c = _char(
        style=SheetStyle.GENEFUNK,
        speed=9,
        str_score=AbilityScore(base=10),
        inventory=[
            InventoryItem(
                item_type="armor",
                name="Ceramic Plate Body Armor",
                equipped=True,
                base_ac=17,
                dex_cap=0,
                strength_requirement="Str 13",
                stealth_disadvantage=True,
            )
        ],
    )
    vd = GeneFunkBuilder(c).build()
    assert vd["top_bar"]["speed"] == 6
    assert vd["top_bar"]["speed_penalty"] == 3
    assert "3 m" in vd["top_bar"]["speed_tooltip"]

    # Zero floor when base speed < penalty.
    c_slow = _char(
        style=SheetStyle.DND5E_2024,
        speed=5,
        str_score=AbilityScore(base=8),
        inventory=[
            InventoryItem(
                item_type="armor",
                name="Plate Armor",
                equipped=True,
                strength_requirement="Str 15",
            )
        ],
    )
    vd_slow = DnD2024Builder(c_slow).build()
    assert vd_slow["top_bar"]["speed"] == 0


@pytest.mark.asyncio
async def test_add_custom_armor_persists_str_and_stealth(db_session, test_user):
    row = await add_custom_armor(
        db_session,
        test_user.id,
        SheetStyle.DND5E_2024,
        CustomArmorInput(
            name="Mithral Heavy Plate",
            armor_type="Heavy",
            armor_class="18",
            strength_requirement="Str 15",
            disadvantage_on_stealth="Yes",
        ),
    )
    assert row.strength_requirement == "Str 15"
    assert row.disadvantage_on_stealth == "Yes"


def test_character_level_armor_overrides_suppress_penalties():
    c = _char(
        str_score=AbilityScore(base=10),
        ignore_armor_str_penalty=True,
        ignore_armor_stealth_disadv=True,
        inventory=[
            InventoryItem(
                item_type="armor",
                name="Plate Armor",
                equipped=True,
                base_ac=18,
                dex_cap=0,
                strength_requirement="Str 15",
                stealth_disadvantage=True,
            )
        ],
    )
    vd = DnD2024Builder(c).build()
    assert vd["top_bar"]["speed"] == 30
    assert vd["top_bar"]["speed_penalty"] == 0
    assert vd["top_bar"]["speed_tooltip"] == ""
    assert vd["armor_penalties"]["str_unmet"] is False
    assert vd["armor_penalties"]["stealth_disadvantage"] is False
    assert vd["armor_penalties"]["ignore_str_penalty"] is True
    assert vd["armor_penalties"]["ignore_stealth_disadv"] is True
    stealth = next(s for s in vd["skills"] if s["name"] == "Stealth")
    assert stealth["disadvantage"] is False
