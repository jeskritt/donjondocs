"""Unit & integration tests for Draw Steel Encounter Builder, Combat Engine, Malice, Minion Squads, and EV Difficulty."""

from __future__ import annotations

import random

from app.rule_systems import SheetStyle
from app.schemas.combat import (
    ActiveCondition,
    CombatEncounterState,
    Combatant,
    DrawSteelCombatantState,
    DrawSteelEncounterState,
    EncounterDifficultyConfig,
    InitiativeGroup,
)
from app.services.combat_conditions import (
    DRAW_STEEL_CONDITIONS,
    conditions_for_style,
    is_draw_steel_style,
)
from app.services.combat_difficulty import (
    default_calculator_for_style,
    evaluate_encounter_difficulty,
)
from app.services.combat_engine import (
    activate_draw_steel_slot,
    apply_draw_steel_stamina,
    apply_last_stand_stamina,
    build_draw_steel_side_slots,
    compute_draw_steel_avg_victories,
    draw_steel_stamina_status,
    end_draw_steel_turn,
    living_hero_count,
    minions_alive_count,
    roll_draw_steel_first_side,
    start_draw_steel_combat_malice,
    start_draw_steel_next_round,
    toggle_draw_steel_slot_acted,
    toggle_draw_steel_villain_action,
)
from app.services.combat_parser import extract_character_combat_stats, parse_combat_stats


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _hero(name: str, *, level: int = 1, stamina: int = 30, victories: int = 0) -> Combatant:
    return Combatant(
        name=name,
        disposition="friendly",
        source_kind="character",
        level=level,
        hp_current=stamina,
        hp_max=stamina,
        ds=DrawSteelCombatantState(
            organization="hero",
            victories=victories,
            recoveries_current=8,
            recoveries_max=8,
            heroic_resource_name="Wrath",
            heroic_resource_current=2,
        ),
    )


def _monster(
    name: str,
    *,
    level: int = 1,
    org: str = "platoon",
    ev: int = 6,
    stamina: int = 30,
    group_id: str | None = None,
    turns_per_round: int = 1,
    minion_count: int = 4,
    minion_stamina_each: int = 4,
    visible: bool = True,
) -> Combatant:
    hp = minion_count * minion_stamina_each if org == "minion" else stamina
    return Combatant(
        name=name,
        disposition="enemy",
        level=level,
        hp_current=hp,
        hp_max=hp,
        group_id=group_id,
        visible=visible,
        ds=DrawSteelCombatantState(
            organization=org,  # type: ignore[arg-type]
            role="Brute",
            ev=ev,
            turns_per_round=turns_per_round,
            minion_count=minion_count,
            minion_stamina_each=minion_stamina_each,
            family="Goblin",
        ),
    )


# ---------------------------------------------------------------------------
# Conditions & Style Helpers
# ---------------------------------------------------------------------------


def test_draw_steel_conditions_and_style_detection():
    assert is_draw_steel_style(SheetStyle.DRAW_STEEL.value) is True
    assert is_draw_steel_style("Draw Steel") is True
    assert is_draw_steel_style(SheetStyle.DND5E_2024.value) is False
    conds = conditions_for_style(SheetStyle.DRAW_STEEL.value)
    assert conds == DRAW_STEEL_CONDITIONS
    for expected in ("Bleeding", "Dazed", "Frightened", "Grabbed", "Prone", "Restrained", "Slowed", "Taunted", "Weakened", "Surprised"):
        assert expected in conds
    assert default_calculator_for_style(SheetStyle.DRAW_STEEL.value) == "draw_steel"


# ---------------------------------------------------------------------------
# Minion Squads & Hero Dying/Dead Stamina
# ---------------------------------------------------------------------------


def test_minion_squad_shared_stamina_drops_and_area_cap():
    squad = _monster(
        "Goblin Snipers",
        org="minion",
        ev=3,
        minion_count=4,
        minion_stamina_each=4,
    )
    assert squad.hp_max == 16
    assert minions_alive_count(squad) == 4
    assert draw_steel_stamina_status(squad) == "healthy"

    # Minions cannot heal or gain Temp Stamina.
    unchanged, msg = apply_draw_steel_stamina(squad, 5, mode="heal")
    assert unchanged.hp_current == 16
    assert "cannot regain Stamina" in msg
    unchanged_t, _ = apply_draw_steel_stamina(squad, 5, mode="temp")
    assert unchanged_t.hp_temp == 0

    # Deal 5 damage -> pool drops to 11 -> ceil(11/4) = 3 alive (1 dropped).
    s1, msg1 = apply_draw_steel_stamina(squad, 5, mode="damage")
    assert s1.hp_current == 11
    assert minions_alive_count(s1) == 3
    assert "1 minion dropped" in msg1

    # Area effect hitting only 1 minion for 10 damage -> capped at 1 * 4 = 4 damage.
    s2, msg2 = apply_draw_steel_stamina(s1, 10, mode="damage", area_targets=1)
    assert s2.hp_current == 7
    assert minions_alive_count(s2) == 2
    assert "1 minion dropped" in msg2

    # Wipe out remaining 2 minions.
    s3, msg3 = apply_draw_steel_stamina(s2, 20, mode="damage")
    assert s3.hp_current == 0
    assert minions_alive_count(s3) == 0
    assert draw_steel_stamina_status(s3) == "down"
    assert "wiped out" in msg3


def test_hero_winded_dying_dead_and_temp_stamina():
    hero = _hero("Ser Kaelen", stamina=30)
    assert draw_steel_stamina_status(hero) == "healthy"

    # Temp Stamina uses max(existing, new) and absorbs damage first.
    h1, _ = apply_draw_steel_stamina(hero, 6, mode="temp")
    assert h1.hp_temp == 6
    h1b, _ = apply_draw_steel_stamina(h1, 4, mode="temp")
    assert h1b.hp_temp == 6

    # 21 damage -> 6 absorbed by temp, 15 to Stamina -> 15/30 = Winded.
    h2, msg2 = apply_draw_steel_stamina(h1b, 21, mode="damage")
    assert h2.hp_temp == 0
    assert h2.hp_current == 15
    assert draw_steel_stamina_status(h2) == "winded"
    assert "Winded" in msg2

    # 20 more damage -> -5 Stamina (Dying, floor is -15).
    h3, msg3 = apply_draw_steel_stamina(h2, 20, mode="damage")
    assert h3.hp_current == -5
    assert draw_steel_stamina_status(h3) == "dying"
    assert "Dying" in msg3

    # 20 more damage -> clamps at -15 (Dead).
    h4, msg4 = apply_draw_steel_stamina(h3, 20, mode="damage")
    assert h4.hp_current == -15
    assert draw_steel_stamina_status(h4) == "dead"
    assert "Dead" in msg4


# ---------------------------------------------------------------------------
# Alternating Side Initiative, Solo 2-Turns, Villain Actions, Malice & Next Round
# ---------------------------------------------------------------------------


def test_alternating_side_initiative_and_overflow_and_next_round():
    h1 = _hero("Kaelen", level=1, stamina=30, victories=2)
    h2 = _hero("Lyra", level=1, stamina=24, victories=4)
    h1.conditions.append(ActiveCondition(name="Bleeding", note="Save Ends"))
    h1.conditions.append(ActiveCondition(name="Slowed", rounds_remaining=1, tick_on="end", note="EoT"))
    h1.conditions.append(ActiveCondition(name="Surprised", note="EoR"))

    grp = InitiativeGroup(name="Goblin Pack")
    m_minions = _monster("Goblin Snipers", org="minion", ev=3, group_id=grp.id)
    m_captain = _monster("Goblin Warrior", org="horde", ev=3, stamina=18, group_id=grp.id)

    state = CombatEncounterState(
        mode="play",
        round=1,
        init_groups=[grp],
        combatants=[h1, h2, m_minions, m_captain],
    )

    # First Side roll (deterministic RNG): find seeds yielding <=5 and >=6.
    s_roll, roll_val, first_side = roll_draw_steel_first_side(state, rng=random.Random(1))
    assert 1 <= roll_val <= 10
    assert first_side == ("heroes" if roll_val >= 6 else "director")
    assert s_roll.draw_steel.current_side == first_side

    # Avg Victories computed from imported PCs when encounter avg_victories == 0: (2+4)//2 = 3
    assert compute_draw_steel_avg_victories(state) == 3
    assert living_hero_count(state) == 2

    # Start Combat Malice = avg_victories(3) + living_heroes(2) + 1 = 6
    state, start_gain = start_draw_steel_combat_malice(state)
    assert start_gain == 6
    assert state.draw_steel.malice == 6
    assert state.draw_steel.malice_combat_started is True

    # Build side slots: 2 Hero slots, 1 Director Group slot with Captain active!
    h_slots, d_slots, terrain = build_draw_steel_side_slots(state)
    assert len(h_slots) == 2
    assert len(d_slots) == 1
    assert terrain == []
    assert d_slots[0].is_group is True
    assert d_slots[0].has_captain is True
    assert d_slots[0].total_ev == 6

    # Activate Hero 1 -> End Turn -> EoT Slowed expires, Bleeding Save Ends reminder fires, flips to Director!
    state, _ = activate_draw_steel_slot(state, h1.id)
    assert state.active_slot_id == h1.id
    state, notices, round_done = end_draw_steel_turn(state)
    assert round_done is False
    assert state.active_slot_id is None
    assert state.draw_steel.current_side == "director"
    assert any("Save Ends" in n and "Bleeding" in n for n in notices)
    assert any("Slowed expired" in n for n in notices)
    h1_now = next(c for c in state.combatants if c.id == h1.id)
    assert [cd.name for cd in h1_now.conditions] == ["Bleeding", "Surprised"]

    # Activate Director Group -> End Turn -> flips back to Heroes (Lyra still ready).
    state, _ = activate_draw_steel_slot(state, grp.id)
    state, _, round_done = end_draw_steel_turn(state)
    assert round_done is False
    assert state.draw_steel.current_side == "heroes"

    # Activate Hero 2 -> End Turn -> all slots acted -> round_done is True!
    state, _ = activate_draw_steel_slot(state, h2.id)
    state, _, round_done = end_draw_steel_turn(state)
    assert round_done is True

    # Re-ready undo test on Hero 2.
    state = toggle_draw_steel_slot_acted(state, h2.id)
    h_slots2, _, _ = build_draw_steel_side_slots(state)
    assert any(s.slot_id == h2.id and s.is_ready for s in h_slots2)

    # Next Round (Round 2): resets Ready flags, expires Surprised, adds Malice = living_heroes(2) + round(2) = 4.
    state, r2_gain = start_draw_steel_next_round(state, auto_add_malice=True)
    assert state.round == 2
    assert r2_gain == 4
    assert state.draw_steel.malice == 10
    h1_r2 = next(c for c in state.combatants if c.id == h1.id)
    assert all(cd.name != "Surprised" for cd in h1_r2.conditions)
    h_slots_r2, d_slots_r2, _ = build_draw_steel_side_slots(state)
    assert all(s.is_ready for s in h_slots_r2 + d_slots_r2)


def test_solo_two_turns_villain_actions_and_last_stand():
    h1 = _hero("Kaelen", level=2, stamina=36)
    solo = _monster("Bugbear Overlord", level=2, org="solo", ev=48, stamina=240, turns_per_round=2)
    minions = _monster("Goblin Grunts", level=1, org="minion", ev=3, minion_count=4, minion_stamina_each=4)
    state = CombatEncounterState(mode="play", round=1, combatants=[h1, solo, minions])

    # Solo has 2 turns/round and Villain Actions.
    _, d_slots, _ = build_draw_steel_side_slots(state)
    solo_slot = next(s for s in d_slots if s.slot_id == solo.id)
    assert solo_slot.turns_per_round == 2
    assert solo_slot.has_villain_actions is True

    # Solo acts once -> still ready (1/2) and marked just_acted_last.
    state, _ = activate_draw_steel_slot(state, solo.id)
    state, _, round_done = end_draw_steel_turn(state)
    assert round_done is False
    _, d_slots2, _ = build_draw_steel_side_slots(state)
    solo_slot2 = next(s for s in d_slots2 if s.slot_id == solo.id)
    assert solo_slot2.turns_taken == 1
    assert solo_slot2.is_ready is True
    assert solo_slot2.just_acted_last is True

    # Toggle Villain Action 1 -> sets villain_action_used_this_round flag.
    state, va_msg = toggle_draw_steel_villain_action(state, solo.id, 0)
    assert "Villain Action 1" in va_msg
    assert state.draw_steel.villain_action_used_this_round is True
    assert next(c for c in state.combatants if c.id == solo.id).ds.villain_actions_used == [True, False, False]

    # Last-Stand Stamina optional rule drops living enemies to 1 Stamina (and 1 per living minion).
    state, affected = apply_last_stand_stamina(state)
    assert affected == 2
    solo_after = next(c for c in state.combatants if c.id == solo.id)
    min_after = next(c for c in state.combatants if c.id == minions.id)
    assert solo_after.hp_current == 1
    assert min_after.hp_current == 4
    assert min_after.ds.minion_stamina_each == 1


# ---------------------------------------------------------------------------
# Draw Steel EV / ES Encounter Difficulty Calculator
# ---------------------------------------------------------------------------


def test_draw_steel_ev_difficulty_bands_victories_and_warnings():
    # 4 Level 1 Heroes: hero_es = 4 + 2*1 = 6; base ES = 4 * 6 = 24.
    # Bands: Trivial < 18, Easy 18..23, Standard 24..30, Hard 31..42, Extreme > 42.
    party = [_hero(f"Hero {i}", level=1) for i in range(4)]

    def _eval(enemies: list[Combatant], avg_victories: int = 0):
        st = CombatEncounterState(
            combatants=party + enemies,
            draw_steel=DrawSteelEncounterState(avg_victories=avg_victories),
            difficulty=EncounterDifficultyConfig(calculator="draw_steel"),
        )
        return evaluate_encounter_difficulty(st, SheetStyle.DRAW_STEEL.value)

    # Trivial (EV 12 < 18)
    r_triv = _eval([_monster("M1", ev=6), _monster("M2", ev=6)])
    assert r_triv.difficulty_label == "Trivial"
    assert r_triv.primary_value == 12

    # Easy (EV 20 -> 18..23)
    r_easy = _eval([_monster("M1", ev=10), _monster("M2", ev=10)])
    assert r_easy.difficulty_label == "Easy"

    # Standard (EV 24..30)
    r_std = _eval([_monster("M1", ev=12), _monster("M2", ev=14)])
    assert r_std.difficulty_label == "Standard"
    assert r_std.primary_value == 26

    # Hard (EV 36 -> 31..42)
    r_hard = _eval([_monster("M1", ev=18), _monster("M2", ev=18)])
    assert r_hard.difficulty_label == "Hard"

    # Extreme (EV 48 > 42)
    r_ext = _eval([_monster("Boss", level=2, org="solo", ev=48)])
    assert r_ext.difficulty_label == "Extreme"

    # With 4 Avg Victories (+2 virtual heroes -> +12 ES -> base ES = 36), EV 36 drops from Hard to Standard!
    r_vic = _eval([_monster("M1", ev=18), _monster("M2", ev=18)], avg_victories=4)
    assert r_vic.difficulty_label == "Standard"
    assert any("Victories" in v for _, v in r_vic.secondary_metrics)

    # Level-cap warning (Lv 4 monster vs Lv 1 party -> exceeds avg + 2 = 3)
    r_warn = _eval([_monster("Overleveled", level=4, org="elite", ev=24)])
    assert any("recommended level cap" in w for w in r_warn.warnings)

    # Solo-cap warning (Lv 3 Solo vs Lv 1 party -> exceeds avg + 1 = 2)
    r_solo_warn = _eval([_monster("Huge Solo", level=3, org="solo", ev=48)])
    assert any("Solo" in w and "exceeds" in w for w in r_solo_warn.warnings)


# ---------------------------------------------------------------------------
# Parser & Live Draw Steel Character Extraction
# ---------------------------------------------------------------------------


def test_parse_draw_steel_markdown_stat_block_and_character_extraction():
    from types import SimpleNamespace

    md = """### Goblin Sniper
*Level 1 Minion Artillery · EV 3 for four minions*

**Size** 1S | **Speed** 5 | **Stamina** 4 | **Stability** 0 | **Free Strike** 2
**With Captain:** +5 distance to ranged strikes
"""
    parsed = parse_combat_stats(md, style=SheetStyle.DRAW_STEEL.value)
    assert parsed["level"] == 1
    assert parsed["hp_max"] == 4
    assert parsed["organization"] == "minion"
    assert parsed["role"] == "Artillery"
    assert parsed["ev"] == 3
    assert parsed["size"] == "1S"
    assert parsed["speed"] == 5
    assert parsed["stability"] == 0
    assert parsed["free_strike"] == 2
    assert parsed["with_captain"] == "+5 distance to ranged strikes"

    fake_record = SimpleNamespace(
        name="Ser Kaelen",
        style=SheetStyle.DRAW_STEEL.value,
        character_data={
            "name": "Ser Kaelen",
            "hero_class": "Censor",
            "level": 3,
            "stamina_current": 36,
            "stamina_max": 42,
            "stamina_temp": 4,
            "recoveries_current": 10,
            "recoveries_max": 12,
            "victories": 3,
            "heroic_resource_name": "Wrath",
            "heroic_resource_current": 5,
            "size": "1M",
            "base_speed": 5,
            "base_stability": 1,
        },
    )
    ext = extract_character_combat_stats(fake_record)
    assert ext["name"] == "Ser Kaelen"
    assert ext["level"] == 3
    assert ext["hp_current"] == 36
    assert ext["hp_max"] == 42
    assert ext["hp_temp"] == 4
    assert ext["organization"] == "hero"
    assert ext["victories"] == 3
    assert ext["recoveries_current"] == 10
    assert ext["recoveries_max"] == 12
    assert ext["heroic_resource_name"] == "Wrath"
    assert ext["heroic_resource_current"] == 5
    assert ext["stability"] == 1
