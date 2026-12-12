"""Unit tests for Draw Steel schema, pure DrawSteelBuilder, and derived tactical math."""

from __future__ import annotations

import pytest

from app.builders import get_builder
from app.builders.draw_steel import (
    DrawSteelBuilder,
    echelon_for_level,
    format_damage_tiers,
    parse_damage_tiers,
)
from app.rule_systems import SheetStyle
from app.schemas.draw_steel import DrawSteelCharacter, DrawSteelModifier
from app.schemas.registry import parse_character


@pytest.mark.parametrize(
    "level, expected",
    [(1, 1), (3, 1), (4, 2), (6, 2), (7, 3), (9, 3), (10, 4)],
)
def test_echelon_for_level(level: int, expected: int):
    assert echelon_for_level(level) == expected


def test_parse_and_format_damage_tiers():
    assert parse_damage_tiers("+2/+2/+2") == (2, 2, 2)
    assert parse_damage_tiers("+0/+0/+4") == (0, 0, 4)
    assert parse_damage_tiers("") == (0, 0, 0)
    assert format_damage_tiers((2, 2, 2)) == "+2/+2/+2"
    assert format_damage_tiers((0, 0, 0)) == ""


def test_draw_steel_builder_vitals_potency_and_negative_dying_stamina():
    hero = DrawSteelCharacter(
        name="Ser Kaelen",
        hero_class="Censor",
        level=4,  # 2nd Echelon
        might=3,
        agility=1,
        reason=0,
        intuition=2,
        presence=2,
        potency_characteristic="presence",
        stamina_max=48,
        stamina_current=30,
        recoveries_max=12,
        recoveries_current=9,
        modifiers=[
            DrawSteelModifier(
                name="Shining Armor",
                modifier_kind="Kit",
                stamina_per_echelon=12,  # +24 at 2nd Echelon -> 72 effective max
                stability_bonus=1,
                melee_damage_bonus="+2/+2/+2",
            )
        ],
    )

    # Dispatch through parse_character + get_builder
    parsed = parse_character(SheetStyle.DRAW_STEEL, hero.model_dump(mode="json"))
    vd = get_builder(parsed).build()

    assert vd["top_bar"]["echelon"] == 2
    assert vd["top_bar"]["echelon_label"] == "2nd Echelon"
    assert vd["potency"] == {
        "base_attr": "Presence",
        "base_value": 2,
        "weak": 0,
        "average": 1,
        "strong": 2,
    }
    assert vd["vitals"]["surge_damage"] == 3  # highest characteristic is Might=3
    assert vd["vitals"]["stamina_max"] == 72  # 48 + 12*2
    assert vd["vitals"]["winded"] == 36
    assert vd["vitals"]["dying_limit"] == -36
    assert vd["vitals"]["recovery_value"] == 24  # 72 // 3
    assert vd["vitals"]["stamina_state"] == "winded"  # 30 <= 36
    assert vd["combat_bonuses"]["melee_damage_display"] == "+2/+2/+2"
    assert vd["tactical"]["stability"] == 1

    # Dying state (negative Stamina down to -winded)
    dying_hero = hero.model_copy(update={"stamina_current": -10})
    assert DrawSteelBuilder(dying_hero).build()["vitals"]["stamina_state"] == "dying"

    dead_hero = hero.model_copy(update={"stamina_current": -36})
    assert DrawSteelBuilder(dead_hero).build()["vitals"]["stamina_state"] == "dead"


def test_dual_kit_takes_higher_while_enchantments_stack():
    """Tactician Field Arsenal: two active Kits take the max of each stat; Wards/Enchantments stack."""
    hero = DrawSteelCharacter(
        name="Commander Vane",
        hero_class="Tactician",
        level=1,
        stamina_max=21,
        stamina_current=21,
        modifiers=[
            DrawSteelModifier(
                name="Mountain",
                modifier_kind="Kit",
                stamina_per_echelon=9,
                stability_bonus=2,
                melee_damage_bonus="+0/+0/+4",
            ),
            DrawSteelModifier(
                name="Panther",
                modifier_kind="Kit",
                stamina_per_echelon=6,
                speed_bonus=1,
                melee_damage_bonus="+0/+0/+4",
            ),
            DrawSteelModifier(
                name="Bastion Ward",
                modifier_kind="Ward",
                stamina_per_echelon=3,
                stability_bonus=1,
            ),
        ],
    )
    vd = DrawSteelBuilder(hero).build()
    # Kits take max(9, 6) = 9, plus Ward +3 = +12 stamina at 1st echelon
    assert vd["combat_bonuses"]["stamina_bonus"] == 12
    assert vd["vitals"]["stamina_max"] == 33
    assert vd["tactical"]["speed"] == 6  # 5 + max(0, 1)
    assert vd["tactical"]["stability"] == 3  # max(2, 0) + 1


def test_draw_steel_skills_grouping_and_custom_skills():
    hero = DrawSteelCharacter(
        name="Lyra",
        skills=["Alchemy", "Intimidate", "Star Navigation"],
    )
    vd = DrawSteelBuilder(hero).build()
    groups = {g["group"]: {s["name"]: s["proficient"] for s in g["skills"]} for g in vd["skills_by_group"]}
    assert groups["Crafting"]["Alchemy"] is True
    assert groups["Crafting"]["Fletching"] is False
    assert groups["Interpersonal"]["Intimidate"] is True
    assert vd["custom_skills"] == ["Star Navigation"]
