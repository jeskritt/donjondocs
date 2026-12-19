"""Unit tests for 5e multi-mode movement speeds (Walk, Swim, Climb, Fly, Custom)."""

from __future__ import annotations

from app.builders import get_builder
from app.builders.base import format_speed_modes
from app.rule_systems import SheetStyle
from app.schemas.char_sheet_specific import AbilityScore, Character, InventoryItem


def _char(style: SheetStyle = SheetStyle.DND5E_2024, **overrides) -> Character:
    base = dict(
        owner_id="u1",
        style=style,
        name="Aelar",
        race={"ancestry": "Elf", "culture": None, "lineage": None},
        background="Scout",
        prof_bonus=2,
        ac={"base": 10, "misc": 0},
        initiative={"base": 0, "misc": 0},
        inspiration=False,
        conditions=[],
        speed=9 if style == SheetStyle.GENEFUNK else 30,
        size="Medium",
        proficiency={"weapon": [], "armor": [], "language": [], "instrument": [], "tool": [], "game": []},
        str_score=AbilityScore(base=10),
    )
    base.update(overrides)
    return Character(**base)


def test_format_speed_modes_walk_only_keeps_compact_format():
    text, modes = format_speed_modes(walk=30)
    assert text == "30"
    assert len(modes) == 1 and modes[0]["key"] == "walk"

    text_m, _ = format_speed_modes(walk=9, speed_unit="m")
    assert text_m == "9 m"

    text_ft, _ = format_speed_modes(walk=30, speed_unit="ft")
    assert text_ft == "30 ft"

    text_zero, modes_zero = format_speed_modes(walk=0)
    assert text_zero == "0"
    assert modes_zero == []


def test_format_speed_modes_lists_only_nonzero_modes():
    text, modes = format_speed_modes(
        walk=30,
        swim=30,
        climb=0,
        fly=60,
        custom_label="Burrow",
        custom_speed=15,
    )
    assert text == "Walk 30, Swim 30, Fly 60, Burrow 15"
    assert [m["key"] for m in modes] == ["walk", "swim", "fly", "custom"]

    # Custom label with 0 speed stays hidden
    text_hidden, _ = format_speed_modes(walk=30, custom_label="Burrow", custom_speed=0)
    assert text_hidden == "30"

    # Custom speed with blank label defaults to "Other"
    text_other, _ = format_speed_modes(walk=30, custom_label="   ", custom_speed=20)
    assert text_other == "Walk 30, Other 20"

    # Walk == 0 hides Walk when another mode is active
    text_no_walk, modes_no_walk = format_speed_modes(walk=0, swim=40, fly=60)
    assert text_no_walk == "Swim 40, Fly 60"
    assert [m["key"] for m in modes_no_walk] == ["swim", "fly"]


def test_builder_top_bar_defaults_to_walking_and_surfaces_modes():
    c = _char(
        style=SheetStyle.DND5E_2024,
        speed=30,
        speed_swim=30,
        speed_climb=20,
        speed_fly=60,
        speed_custom_label="Burrow",
        speed_custom=15,
    )
    vd = get_builder(c).build()
    top = vd["top_bar"]

    assert top["speed"] == 30
    assert top["speed_display"] == "Walk 30, Swim 30, Climb 20, Fly 60, Burrow 15"
    assert top["has_extra_speeds"] is True
    assert top["speed_bar_tooltip"] == "Walk 30, Swim 30, Climb 20, Fly 60, Burrow 15"


def test_builder_respects_system_speed_units_across_5e_styles():
    gf = _char(style=SheetStyle.GENEFUNK, speed=9, speed_swim=6, speed_fly=12)
    gf_top = get_builder(gf).build()["top_bar"]
    assert gf_top["speed"] == 9
    assert gf_top["speed_display"] == "Walk 9 m, Swim 6 m, Fly 12 m"

    carb = _char(style=SheetStyle.CARBON, speed=30, speed_climb=20)
    carb_top = get_builder(carb).build()["top_bar"]
    assert carb_top["speed"] == 30
    assert carb_top["speed_display"] == "Walk 30 ft, Climb 20 ft"


def test_armor_str_penalty_combines_cleanly_with_extra_speed_modes():
    c = _char(
        style=SheetStyle.DND5E_2024,
        speed=30,
        speed_swim=30,
        str_score=AbilityScore(base=10),
        inventory=[
            InventoryItem(
                name="Plate Armor",
                item_type="armor",
                equipped=True,
                ac_base=18,
                armor_type="Heavy",
                strength_requirement="Str 15",
            )
        ],
    )
    top = get_builder(c).build()["top_bar"]
    assert top["speed"] == 20
    assert top["speed_penalty"] == 10
    assert top["speed_display"] == "Walk 20, Swim 30"
    assert "Walk 20, Swim 30" in top["speed_bar_tooltip"]
    assert "Plate Armor requires STR 15" in top["speed_bar_tooltip"]


def test_legacy_character_json_without_speed_mode_keys_defaults_to_zero():
    c = _char(style=SheetStyle.A5E, speed=30)
    raw = c.model_dump()
    for key in ("speed_swim", "speed_climb", "speed_fly", "speed_custom_label", "speed_custom"):
        raw.pop(key, None)

    parsed = Character(**raw)
    assert parsed.speed == 30
    assert parsed.speed_swim == 0
    assert parsed.speed_climb == 0
    assert parsed.speed_fly == 0
    assert parsed.speed_custom_label == ""
    assert parsed.speed_custom == 0
    assert get_builder(parsed).build()["top_bar"]["speed_display"] == "30"


def test_shadowdark_hides_extra_speed_modes():
    sd = _char(style=SheetStyle.SHADOWDARK, speed=30, speed_swim=30, speed_fly=60)
    vd = get_builder(sd).build()
    assert vd["style_flags"]["show_speed_modes"] is False
    assert vd["top_bar"]["speed"] == 30
    assert vd["top_bar"]["speed_display"] == "30"
    assert vd["top_bar"]["has_extra_speeds"] is False
    assert vd["top_bar"]["speed_bar_tooltip"] == ""

