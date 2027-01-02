"""Unit tests for Draw Steel schema, pure DrawSteelBuilder, and derived tactical math."""

from __future__ import annotations

import pytest

from app.builders import get_builder
from app.builders.draw_steel import (
    DrawSteelBuilder,
    draw_steel_live_hint,
    echelon_for_level,
    effective_draw_steel_distance,
    format_damage_tiers,
    matching_card_notes,
    modifier_from_treasure_card,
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
    assert parse_damage_tiers("+1") == (1, 1, 1)
    assert parse_damage_tiers("2") == (2, 2, 2)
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


def test_grinskuli_dual_kit_magic_items_auto_range_card_notes_and_skill_notes():
    """Verify Field Arsenal dual kits, flat stamina/recoveries treasures, auto-range, card notes, and skill notes."""
    from types import SimpleNamespace

    hero = DrawSteelCharacter(
        name="Grinskuli",
        hero_class="Tactician",
        level=2,
        xp=25,
        stamina_max=30,
        stamina_current=42,
        recoveries_max=10,
        recoveries_current=10,
        skills=["Alertness", "Track"],
        skill_notes={"Alertness": "Edge in natural environments (Danger Sense)"},
        modifiers=[
            DrawSteelModifier(
                name="Shining Armor",
                modifier_kind="Kit",
                stamina_per_echelon=12,
                stability_bonus=1,
                melee_damage_bonus="+2/+2/+2",
            ),
            DrawSteelModifier(
                name="Sniper",
                modifier_kind="Kit",
                speed_bonus=1,
                disengage_bonus=1,
                ranged_damage_bonus="+0/+0/+4",
                ranged_distance_bonus=10,
            ),
            DrawSteelModifier(
                name="Bloodbound Band",
                modifier_kind="Treasure",
                stamina_bonus=6,
                recoveries_bonus=1,
                recovery_value_bonus=2,
            ),
            DrawSteelModifier(
                name="Blade of the Luxurious Fop",
                modifier_kind="Treasure",
                melee_damage_bonus="+1",
                card_note="Shift 1 square whenever you deal rolled damage",
                card_note_scope="melee_weapon",
            ),
        ],
    )

    vd = DrawSteelBuilder(hero).build()

    # XP & next level threshold
    assert vd["top_bar"]["xp"] == 25
    assert vd["top_bar"]["xp_next_level"] == 32

    # Stamina: 30 base + 12 (Shining Armor, 1st ech) + 6 (Bloodbound Band flat) = 48
    assert vd["vitals"]["stamina_max"] == 48
    assert vd["vitals"]["stamina_kit_bonus"] == 12
    assert vd["vitals"]["stamina_other_bonus"] == 6
    # Recoveries: 10 base + 1 mod = 11; Recovery Value: (48 // 3) + 2 = 18
    assert vd["vitals"]["recoveries_max"] == 11
    assert vd["vitals"]["recovery_value"] == 18
    assert vd["top_bar"]["recoveries_max"] == 11

    # Combined melee damage: +2/+2/+2 (Kit) + +1/+1/+1 (Treasure) = +3/+3/+3
    assert vd["combat_bonuses"]["melee_damage_display"] == "+3/+3/+3"
    assert vd["combat_bonuses"]["ranged_damage_display"] == "+0/+0/+4"
    assert vd["combat_bonuses"]["ranged_distance_bonus"] == 10

    # Ranged Free Strike (Ranged + Weapon): Ranged 5 -> Ranged 15
    ranged_fs = SimpleNamespace(
        card_type="ability",
        cost="Free Strike",
        category="Common",
        tags=["Ranged", "Strike", "Weapon"],
        meta={"distance": "Ranged 5"},
        body_md="",
    )
    eff_d, tip = effective_draw_steel_distance(ranged_fs, vd)
    assert eff_d == "Ranged 15"
    assert "+10" in tip

    # Dual melee/ranged weapon ability: Melee 1 or ranged 5 -> Melee 1 or ranged 15
    inspiring_strike = SimpleNamespace(
        card_type="ability",
        cost="3 Focus",
        category="Tactician",
        tags=["Melee", "Ranged", "Strike", "Weapon"],
        meta={"distance": "Melee 1 or ranged 5"},
        body_md="",
    )
    eff_is, _ = effective_draw_steel_distance(inspiring_strike, vd)
    assert eff_is == "Melee 1 or ranged 15"

    # Non-weapon Ranged ability ("Mark"): NOT modified by ranged weapon kit!
    mark_card = SimpleNamespace(
        card_type="ability",
        cost="",
        category="Tactician",
        tags=["Ranged"],
        meta={"distance": "Ranged 10"},
        body_md="",
    )
    eff_mark, _ = effective_draw_steel_distance(mark_card, vd)
    assert eff_mark == "Ranged 10"
    assert draw_steel_live_hint(mark_card, vd) == ""

    # Sniper's own Kit Signature Ability ("Patient Shot") already has Ranged 15 baked in — do NOT double-add!
    patient_shot = SimpleNamespace(
        card_type="ability",
        cost="Signature",
        category="Kit: Sniper",
        tags=["Ranged", "Strike", "Weapon"],
        meta={"distance": "Ranged 15"},
        body_md="",
    )
    eff_ps, tip_ps = effective_draw_steel_distance(patient_shot, vd)
    assert eff_ps == "Ranged 15"
    assert "Sniper" in tip_ps

    # Shining Armor's Signature Ability ("Protective Attack") shows its baked-in kit bonus
    # AND Blade of the Luxurious Fop (+1/+1/+1 + card note), without double-counting Shining Armor!
    protective_attack = SimpleNamespace(
        card_type="ability",
        cost="Signature",
        category="Shining Armor",
        tags=["Melee", "Strike", "Weapon"],
        meta={"distance": "Melee 1"},
        body_md="",
    )
    pa_hint = draw_steel_live_hint(protective_attack, vd)
    assert "Shining Armor (+2/+2/+2) included" in pa_hint
    assert "Mod Melee: +1/+1/+1" in pa_hint

    # Sniper's Patient Shot also shows its included kit bonus
    ps_hint = draw_steel_live_hint(patient_shot, vd)
    assert "Sniper (+0/+0/+4, Ranged +10) included" in ps_hint
    notes_pa = matching_card_notes(protective_attack, vd)
    assert len(notes_pa) == 1
    assert notes_pa[0]["source"] == "Blade of the Luxurious Fop"
    assert "Shift 1 square" in notes_pa[0]["note"]
    # Ranged Free Strike should NOT receive melee_weapon card note
    assert matching_card_notes(ranged_fs, vd) == []

    # Skill notes propagated
    intrigue = next(g for g in vd["skills_by_group"] if g["group"] == "Intrigue")
    alertness = next(s for s in intrigue["skills"] if s["name"] == "Alertness")
    assert alertness["proficient"] is True
    assert alertness["note"] == "Edge in natural environments (Danger Sense)"
    assert len(vd["annotated_skills"]) == 1
    assert vd["annotated_skills"][0]["name"] == "Alertness"


def test_modifier_from_treasure_card_level_scaling_and_card_notes():
    from types import SimpleNamespace

    band = SimpleNamespace(
        title="Bloodbound Band",
        subtype="Other",
        tags=["Magic", "Ring"],
        body_md=(
            "**1st Level:** While you wear this ring, you gain a +6 bonus to Stamina.\n\n"
            "**5th Level:** The ring's bonus to Stamina increases to +12.\n\n"
            "**9th Level:** The ring's bonus to Stamina increases to +21."
        ),
    )
    assert modifier_from_treasure_card(band, hero_level=2)["stamina_bonus"] == 6
    assert modifier_from_treasure_card(band, hero_level=5)["stamina_bonus"] == 12
    assert modifier_from_treasure_card(band, hero_level=9)["stamina_bonus"] == 21

    sword = SimpleNamespace(
        title="Blade of the Luxurious Fop",
        subtype="Weapon",
        tags=["Light Weapon", "Magic"],
        body_md=(
            "**1st Level:** Any weapon ability that deals rolled damage using this weapon gains a +1 damage bonus. "
            "Additionally, whenever you deal rolled damage with this weapon, you can immediately shift 1 square.\n\n"
            "**5th Level:** The weapon's damage bonus increases to +2.\n\n"
            "**9th Level:** The weapon's damage bonus increases to +3."
        ),
    )
    m2 = modifier_from_treasure_card(sword, hero_level=2)
    assert m2["modifier_kind"] == "Treasure"
    assert m2["melee_damage_bonus"] == "+1"
    assert m2["card_note_scope"] == "melee_weapon"
    assert "shift 1 square" in m2["card_note"].lower()
    assert modifier_from_treasure_card(sword, hero_level=6)["melee_damage_bonus"] == "+2"
    assert modifier_from_treasure_card(sword, hero_level=10)["melee_damage_bonus"] == "+3"

    ring = SimpleNamespace(
        title="Delian Knight Commander's Ring",
        subtype="Trinket",
        tags=["Magic", "Ring"],
        body_md=(
            "While you wear this ring, the distance of ranged abilities "
            "that target only you or your allies increases by 2."
        ),
    )
    mr = modifier_from_treasure_card(ring, hero_level=2)
    assert mr["ranged_ally_distance_bonus"] == 2
    assert mr["ranged_distance_bonus"] == 0
    assert mr["card_note_scope"] == "ranged_ally"


def test_grinskuli_example_json_and_ranged_ally_distance():
    """Verify the repo example `examples/Grinskuli (Draw Steel).json` parses and applies all bonuses cleanly."""
    import json
    from pathlib import Path
    from types import SimpleNamespace

    raw = json.loads(Path("examples/Grinskuli (Draw Steel).json").read_text(encoding="utf-8"))
    cs = parse_character(SheetStyle.DRAW_STEEL, raw["character_data"])
    vd = get_builder(cs).build()

    assert vd["vitals"]["stamina_max"] == 54  # 30 base + 12 Shining Armor + 6 Shrouded Memory + 6 Bloodbound Band
    assert vd["top_bar"]["xp"] == 25
    assert vd["top_bar"]["xp_next_level"] == 32
    assert vd["combat_bonuses"]["ranged_distance_bonus"] == 7
    assert vd["combat_bonuses"]["ranged_ally_distance_bonus"] == 2
    assert vd["combat_bonuses"]["melee_damage_display"] == "+3/+3/+3"
    assert vd["combat_bonuses"]["ranged_damage_display"] == "+2/+2/+2"

    cards_by_title = {c["title"]: SimpleNamespace(**c) for c in raw["cards"]}

    # Ally-targeting ranged abilities get +2 from Delian Knight Commander's Ring
    assert effective_draw_steel_distance(cards_by_title['"Strike Now!"'], vd)[0] == "Ranged 12"
    assert effective_draw_steel_distance(cards_by_title["Advanced Tactics"], vd)[0] == "Ranged 12"
    assert any(
        n["source"] == "Delian Knight Commander's Ring"
        for n in matching_card_notes(cards_by_title['"Strike Now!"'], vd)
    )

    # Mark targets "One creature" (not allies-only) -> stays Ranged 10 with no ring note
    assert effective_draw_steel_distance(cards_by_title["Mark"], vd)[0] == "Ranged 10"
    assert matching_card_notes(cards_by_title["Mark"], vd) == []

    # Ranged Free Strike gets Rapid-Fire +7 (Ranged 5 -> Ranged 12), NOT the ally ring +2
    assert effective_draw_steel_distance(cards_by_title["Ranged Free Strike"], vd)[0] == "Ranged 12"
    # Two Shot already has Rapid-Fire +7 baked in -> stays Ranged 12
    assert effective_draw_steel_distance(cards_by_title["Two Shot"], vd)[0] == "Ranged 12"
    assert "Rapid-Fire (+2/+2/+2, Ranged +7) included" in draw_steel_live_hint(cards_by_title["Two Shot"], vd)

    # Protective Attack shows Shining Armor included + Blade of the Luxurious Fop (+1) + both melee card notes
    pa_hint = draw_steel_live_hint(cards_by_title["Protective Attack"], vd)
    assert "Shining Armor (+2/+2/+2) included" in pa_hint
    assert "Mod Melee: +1/+1/+1" in pa_hint
    pa_note_sources = {n["source"] for n in matching_card_notes(cards_by_title["Protective Attack"], vd)}
    assert pa_note_sources == {"Blade of the Luxurious Fop", "Delian Delver (Mail Breaker)"}
