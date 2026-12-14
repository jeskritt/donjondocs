"""Unit and integration tests for Daggerheart GM Tools (Battle Points calculator,
Spotlight & Fear Pool combat engine, Adversary/Environment stat-block parser,
live PC import, templates, and example adventure pack import)."""

from __future__ import annotations

import json
from pathlib import Path

from app.rule_systems import SheetStyle
from app.schemas.combat import (
    CombatEncounterState,
    Combatant,
    DaggerheartCombatantState,
    DaggerheartCountdown,
    DaggerheartEncounterState,
    DaggerheartSharedPool,
    EncounterDifficultyConfig,
)
from app.services.character_service import import_character
from app.services.combat_conditions import conditions_for_style, is_daggerheart_style
from app.services.combat_difficulty import (
    default_calculator_for_style,
    evaluate_encounter_difficulty,
    supports_difficulty_calculator,
)
from app.services.combat_engine import (
    adjust_daggerheart_fear,
    adjust_daggerheart_shared_pool,
    adjust_daggerheart_stress,
    apply_daggerheart_damage,
    is_daggerheart_horde_half,
    return_spotlight_to_pcs,
    set_daggerheart_fear,
    spend_daggerheart_fear_feature,
    spotlight_daggerheart_combatant,
    tick_daggerheart_countdown,
)
from app.services.combat_parser import extract_character_combat_stats, parse_combat_stats
from app.services.combat_service import import_combat_payload
from app.user_context import UserContext

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_hero(name: str, level: int = 3, hp_max: int = 6, armor: int = 3) -> Combatant:
    return Combatant(
        name=name,
        disposition="friendly",
        level=level,
        hp_max=hp_max,
        hp_current=hp_max,
        ac=11,
        dh=DaggerheartCombatantState(
            adv_type="hero",
            tier=1 if level == 1 else (2 if level <= 4 else (3 if level <= 7 else 4)),
            difficulty=11,
            major_threshold=8,
            severe_threshold=16,
            hp_marked=0,
            stress_max=6,
            stress_marked=0,
            armor_score=armor,
            armor_slots_marked=0,
            hope_current=2,
            hope_max=6,
        ),
    )


def _make_adv(
    name: str,
    adv_type: str = "standard",
    *,
    tier: int = 2,
    hp_max: int = 6,
    stress_max: int = 3,
    major: int | None = 8,
    severe: int | None = 16,
    minion_count: int = 1,
    minion_threshold: int = 0,
    horde_reduced: str = "",
    relentless_max: int = 1,
    is_slow: bool = False,
    visible: bool = True,
) -> Combatant:
    return Combatant(
        name=name,
        disposition="enemy",
        visible=visible,
        hp_max=minion_count if adv_type == "minion" else hp_max,
        hp_current=minion_count if adv_type == "minion" else hp_max,
        ac=13,
        dh=DaggerheartCombatantState(
            adv_type=adv_type,  # type: ignore[arg-type]
            tier=tier,
            difficulty=13,
            major_threshold=major,
            severe_threshold=severe,
            hp_marked=0,
            stress_max=stress_max,
            stress_marked=0,
            minion_count=minion_count,
            minion_alive=minion_count,
            minion_threshold=minion_threshold,
            horde_reduced_damage=horde_reduced,
            relentless_max=relentless_max,
            is_slow=is_slow,
        ),
    )


# ---------------------------------------------------------------------------
# 1. Registry & Conditions
# ---------------------------------------------------------------------------

def test_daggerheart_combat_registry_and_conditions():
    assert is_daggerheart_style(SheetStyle.DAGGERHEART)
    assert is_daggerheart_style("Daggerheart")
    assert supports_difficulty_calculator(SheetStyle.DAGGERHEART)
    assert default_calculator_for_style(SheetStyle.DAGGERHEART) == "daggerheart"
    conds = conditions_for_style(SheetStyle.DAGGERHEART)
    assert {"Hidden", "Restrained", "Vulnerable", "Cloaked", "Unstuck"} <= set(conds)


# ---------------------------------------------------------------------------
# 2. Battle Points (BP) Encounter Difficulty Calculator (SRD p.37)
# ---------------------------------------------------------------------------

def test_battle_points_standard_budget_and_minion_groups():
    # 4 Lv 3 Heroes (Tier 2) -> base BP = 3*4 + 2 = 14 BP
    state = CombatEncounterState(
        combatants=[
            _make_hero("Hero 1", 3),
            _make_hero("Hero 2", 3),
            _make_hero("Hero 3", 3),
            _make_hero("Hero 4", 3),
            _make_adv("Empress", "leader", tier=2),          # 3 BP
            _make_adv("Beetles", "horde", tier=2),           # 2 BP
            _make_adv("Stonemasons", "minion", tier=2, minion_count=4, minion_threshold=5),  # 1 BP (4/4)
            _make_adv("Landshark", "bruiser", tier=2),       # 4 BP
            _make_adv("Basilisk", "standard", tier=2),       # 2 BP
            Combatant(
                name="Vast Desert",
                disposition="neutral",
                hp_max=0,
                hp_current=0,
                dh=DaggerheartCombatantState(adv_type="environment", tier=2, env_type="Traversal", difficulty=14),
            ),  # 0 BP
        ]
    )
    res = evaluate_encounter_difficulty(state, SheetStyle.DAGGERHEART)
    assert res.supported and res.calculator_id == "daggerheart"
    assert res.primary_value == 12.0
    assert res.primary_target == 14.0
    assert res.difficulty_label == "Standard"
    assert res.warnings == ()


def test_battle_points_auto_and_gm_adjustments_and_warnings():
    # 4 Lv 3 PCs (Tier 2 -> base 14 BP)
    # 2 Solos -> auto -2 BP (budget 12 BP); 2 Solos spend 10 BP
    state = CombatEncounterState(
        combatants=[
            _make_hero("P1", 3),
            _make_hero("P2", 3),
            _make_hero("P3", 3),
            _make_hero("P4", 3),
            _make_adv("Solo A", "solo", tier=2),
            _make_adv("Solo B", "solo", tier=3),  # Higher tier warning!
        ]
    )
    res = evaluate_encounter_difficulty(state, SheetStyle.DAGGERHEART)
    assert res.primary_value == 10.0
    assert res.primary_target == 12.0  # 14 - 2 (2 Solos)
    assert any("Tier 3" in w for w in res.warnings)

    # No Bruiser/Horde/Leader/Solo (+1 BP) + lower-tier foe (+1 BP) + GM toggles (-1 easier, +2 harder, -2 dmg boost)
    state2 = CombatEncounterState(
        difficulty=EncounterDifficultyConfig(dh_easier=True, dh_harder=True, dh_damage_boost=True),
        combatants=[
            _make_hero("P1", 3),
            _make_hero("P2", 3),
            _make_hero("P3", 3),
            _make_hero("P4", 3),
            _make_adv("Lower Skulk", "skulk", tier=1),  # 2 BP, lower tier -> +1, no heavy -> +1
            _make_adv("Ranged", "ranged", tier=2),      # 2 BP
        ],
    )
    res2 = evaluate_encounter_difficulty(state2, SheetStyle.DAGGERHEART)
    # Base 14 + 1 (lower tier) + 1 (no heavy) - 1 (easier) + 2 (harder) - 2 (dmg boost) = 15 BP
    assert res2.primary_target == 15.0
    assert res2.primary_value == 4.0
    assert res2.difficulty_label == "Easy"


# ---------------------------------------------------------------------------
# 3. Pure Combat Engine (Fear, Spotlight, Thresholds, Minions, Horde, Countdowns)
# ---------------------------------------------------------------------------

def test_fear_pool_and_spotlight_relentless_slow_and_action_tokens():
    h1 = _make_hero("Vespera", 3)
    h2 = _make_hero("Korrak", 3)
    boss = _make_adv("Adult Flickerfly", "solo", tier=3, relentless_max=3)
    slow_foe = _make_adv("Stone Titan", "solo", tier=3, is_slow=True)
    state = CombatEncounterState(
        combatants=[h1, h2, boss, slow_foe],
        daggerheart=DaggerheartEncounterState(fear=2, use_action_tokens=True),
    )

    # Fear clamping 0..12
    st, _ = adjust_daggerheart_fear(state, 20)
    assert st.daggerheart.fear == 12
    st = set_daggerheart_fear(st, -5)
    assert st.daggerheart.fear == 0
    st = set_daggerheart_fear(st, 3)

    # Boss Relentless (3) spotlights + Fear spend
    st, m1 = spotlight_daggerheart_combatant(st, boss.id, spend_fear=False)
    assert st.daggerheart.spotlight_holder == "gm"
    assert st.daggerheart.fear == 3
    assert "[1/3]" in m1
    st, m2 = spotlight_daggerheart_combatant(st, boss.id, spend_fear=True)
    assert st.daggerheart.fear == 2
    assert "[2/3]" in m2
    st, m3 = spotlight_daggerheart_combatant(st, boss.id, spend_fear=True)
    assert st.daggerheart.fear == 1
    assert "[3/3]" in m3
    st, m4 = spotlight_daggerheart_combatant(st, boss.id, spend_fear=False)
    assert "Relentless (3) cap reached" in m4

    # Slow adversary: 1st spotlight preps, 2nd executes
    st, ms1 = spotlight_daggerheart_combatant(st, slow_foe.id, spend_fear=False)
    assert "Slow prep token" in ms1
    assert next(c for c in st.combatants if c.id == slow_foe.id).dh.slow_prepped is True
    # Return to Heroes resets Relentless counters
    st, _ = return_spotlight_to_pcs(st)
    assert st.daggerheart.spotlight_holder == "pcs"
    assert next(c for c in st.combatants if c.id == boss.id).dh.spotlights_this_turn == 0
    # Now 2nd Slow spotlight executes
    st, ms2 = spotlight_daggerheart_combatant(st, slow_foe.id, spend_fear=False)
    assert "resolved Slow action" in ms2
    assert next(c for c in st.combatants if c.id == slow_foe.id).dh.slow_prepped is False

    # Optional Action Tokens auto-reset when all living PCs reach 3
    for _ in range(3):
        st, _ = spotlight_daggerheart_combatant(st, h1.id)
    for _ in range(2):
        st, _ = spotlight_daggerheart_combatant(st, h2.id)
    st, m_reset = spotlight_daggerheart_combatant(st, h2.id)
    assert "Action Tokens refreshed" in m_reset
    assert all(c.dh.action_tokens == 0 for c in st.combatants if c.dh.adv_type == "hero")


def test_threshold_damage_armor_reduce_minion_overflow_horde_and_stress():
    hero = _make_hero("Vespera", 3, hp_max=6, armor=3)  # Major 8, Severe 16
    # Severe (18 dmg) with Armor reduction -> steps down to Major (2 HP) and marks 1 Armor Slot
    h_after, msg = apply_daggerheart_damage(hero, 18, armor_reduce=True)
    assert h_after.dh.hp_marked == 2
    assert h_after.dh.armor_slots_marked == 1
    assert "Major (2 HP)" in msg

    # Minion (5) overflow: 12 dmg defeats 1 + (12 // 5) = 3 minions!
    squad = _make_adv("Stonemasons", "minion", minion_count=5, minion_threshold=5)
    s_after, s_msg = apply_daggerheart_damage(squad, 12)
    assert s_after.dh.minion_alive == 2
    assert "defeats 3 minion(s)" in s_msg

    # Horde half-HP reduced damage alert (HP 6 -> half is 3)
    horde = _make_adv("Skin Beetles", "horde", hp_max=6, major=8, severe=16, horde_reduced="1d8+2 phy")
    assert not is_daggerheart_horde_half(horde)
    horde2, h_msg = apply_daggerheart_damage(horde, 18)  # Severe = 3 HP -> crosses half HP!
    assert is_daggerheart_horde_half(horde2)
    assert "1d8+2 phy" in h_msg

    # Stress overflow marks HP (SRD p.20)
    adv = _make_adv("Guard", "standard", hp_max=5, stress_max=2)
    adv, msg_s1 = adjust_daggerheart_stress(adv, 2)
    assert adv.dh.stress_marked == 2 and "VULNERABLE" in msg_s1
    adv, msg_s2 = adjust_daggerheart_stress(adv, 1)
    assert adv.dh.hp_marked == 1 and "overflow HP" in msg_s2


def test_countdowns_shared_pools_and_fear_feature_spend():
    cd_loop = DaggerheartCountdown(name="Sandstorm", kind="loop", starting_value=2, current_value=1)
    cd_prog = DaggerheartCountdown(name="Unseal Vault", kind="progress", starting_value=6, current_value=6)
    cd_cons = DaggerheartCountdown(name="Collapse", kind="consequence", starting_value=5, current_value=5)
    pool = DaggerheartSharedPool(name="Mechanorb Pool", tokens=1)
    state = CombatEncounterState(
        daggerheart=DaggerheartEncounterState(
            fear=3,
            countdowns=[cd_loop, cd_prog, cd_cons],
            shared_pools=[pool],
        )
    )

    # Loop auto-resets at 0 and increments trigger count
    state, ml = tick_daggerheart_countdown(state, cd_loop.id, delta=-1)
    assert "Loop reset to 2" in ml
    assert next(c for c in state.daggerheart.countdowns if c.id == cd_loop.id).current_value == 2
    assert next(c for c in state.daggerheart.countdowns if c.id == cd_loop.id).triggered_count == 1

    # Dynamic Progress: Crit = -3, Success w/ Hope = -2, Success w/ Fear = -1, Failure = 0
    state, _ = tick_daggerheart_countdown(state, cd_prog.id, duality_outcome="crit")
    assert next(c for c in state.daggerheart.countdowns if c.id == cd_prog.id).current_value == 3
    state, _ = tick_daggerheart_countdown(state, cd_prog.id, duality_outcome="failure_fear")
    assert next(c for c in state.daggerheart.countdowns if c.id == cd_prog.id).current_value == 3

    # Dynamic Consequence: Failure w/ Fear = -3, Failure w/ Hope = -2
    state, _ = tick_daggerheart_countdown(state, cd_cons.id, duality_outcome="failure_fear")
    assert next(c for c in state.daggerheart.countdowns if c.id == cd_cons.id).current_value == 2
    state, mc = tick_daggerheart_countdown(state, cd_cons.id, duality_outcome="failure_hope")
    assert "TRIGGERED" in mc

    # Shared pool & Fear feature spend
    state = adjust_daggerheart_shared_pool(state, pool.id, 2)
    assert state.daggerheart.shared_pools[0].tokens == 3
    state, mf = spend_daggerheart_fear_feature(state, "Vast Desert", "Sandstorm", 2)
    assert state.daggerheart.fear == 1 and "Spent 2 Fear" in mf


# ---------------------------------------------------------------------------
# 4. Parser, Templates, Live PC Import & Example Adventure Pack Import
# ---------------------------------------------------------------------------

def test_daggerheart_stat_block_parser_and_templates():
    adv_tpl = (REPO_ROOT / "app/ui/components/sheet/daggerheart_adversary_template.md").read_text(encoding="utf-8")
    p_adv = parse_combat_stats(adv_tpl, SheetStyle.DAGGERHEART)
    assert p_adv["name"] == "Custom Adversary Name"
    assert p_adv["tier"] == 1 and p_adv["adv_type"] == "standard"
    assert p_adv["difficulty"] == 12
    assert p_adv["major_threshold"] == 6 and p_adv["severe_threshold"] == 12
    assert p_adv["hp_max"] == 5 and p_adv["stress_max"] == 3
    assert p_adv["atk_mod"] == "+1" and p_adv["weapon_name"] == "Longsword"
    assert len(p_adv["fear_features"]) == 1 and p_adv["fear_features"][0]["name"] == "Rallying Cry"

    env_tpl = (REPO_ROOT / "app/ui/components/sheet/daggerheart_environment_template.md").read_text(encoding="utf-8")
    p_env = parse_combat_stats(env_tpl, SheetStyle.DAGGERHEART)
    assert p_env["name"] == "Custom Environment Name"
    assert p_env["adv_type"] == "environment" and p_env["env_type"] == "Exploration"
    assert p_env["difficulty"] == 12 and p_env["hp_max"] == 0
    assert len(p_env["fear_features"]) == 1 and p_env["fear_features"][0]["name"] == "Sudden Hazard"


async def test_daggerheart_live_pc_import_and_example_adventure_pack(db_session, test_user):
    user_ctx = UserContext.from_user(test_user)

    # 1. Live PC import from example character Vespera Ashveil
    vespera_raw = json.loads(
        (REPO_ROOT / "examples/Vespera Ashveil (Daggerheart).json").read_text(encoding="utf-8")
    )
    char_row = await import_character(
        db_session,
        vespera_raw["name"],
        SheetStyle(vespera_raw["style"]),
        vespera_raw["character_data"],
        user_ctx,
        version=vespera_raw["version"],
        cards=vespera_raw.get("cards"),
    )
    pc_stats = extract_character_combat_stats(char_row)
    assert pc_stats["adv_type"] == "hero"
    assert pc_stats["level"] == 2 and pc_stats["tier"] == 2
    assert pc_stats["hp_max"] >= 5 and pc_stats["stress_max"] >= 5
    assert pc_stats["major_threshold"] < pc_stats["severe_threshold"]

    # 2. Example Adventure Pack import via combat_service.import_combat_payload
    pack_raw = json.loads(
        (REPO_ROOT / "examples/Sunken_Oasis_Ambush.daggerheart.adventure.json").read_text(encoding="utf-8")
    )
    group, encounters = await import_combat_payload(db_session, user_ctx, pack_raw)
    assert len(encounters) == 1
    assert group is not None
    assert group.name == "Sunken Oasis Ambush (Daggerheart Example)"
