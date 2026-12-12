"""Comprehensive unit and API tests for the multi-system Combat Difficulty Calculator."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.character import CharacterRecord
from app.models.user import User
from app.rule_systems import SheetStyle
from app.schemas.combat import (
    CombatEncounterState,
    Combatant,
    EncounterCreate,
    EncounterDifficultyConfig,
)
from app.services.combat_difficulty import (
    FIVE_E_CALCULATORS,
    calculators_for_style,
    compute_monster_effective_rating,
    default_calculator_for_style,
    evaluate_encounter_difficulty,
    heroic_cr_modifier,
    normalize_cr,
    supports_difficulty_calculator,
)
from app.services.combat_engine import copy_keeps_state
from app.services.combat_parser import extract_character_combat_stats, parse_combat_stats
from app.services.combat_service import create_encounter
from app.services.creature_parser import parse_stat_block
from app.user_context import UserContext
from app.user_roles import UserRole


def _pcs(*levels: int) -> list[Combatant]:
    return [
        Combatant(name=f"PC {i + 1}", disposition="friendly", keep=True, level=lv)
        for i, lv in enumerate(levels)
    ]


def _enemies(*crs: str, visible: bool = True, role: str = "standard", heroic_level: int = 0) -> list[Combatant]:
    return [
        Combatant(
            name=f"Foe {i + 1}",
            disposition="enemy",
            visible=visible,
            cr=cr,
            monster_role=role,  # type: ignore[arg-type]
            heroic_level=heroic_level,
        )
        for i, cr in enumerate(crs)
    ]


# ---------------------------------------------------------------------------
# 1. System Capability Matrix & Normalization Helpers
# ---------------------------------------------------------------------------

def test_system_calculator_defaults_and_compatibility():
    assert default_calculator_for_style(SheetStyle.DND5E) == "dnd2014_dmg"
    assert default_calculator_for_style(SheetStyle.UM5) == "dnd2014_dmg"
    assert default_calculator_for_style(SheetStyle.CARBON) == "dnd2014_dmg"
    assert default_calculator_for_style(SheetStyle.GENEFUNK) == "dnd2014_dmg"
    assert default_calculator_for_style(SheetStyle.DND5E_2024) == "dnd2024"
    assert default_calculator_for_style(SheetStyle.A5E) == "a5e"
    assert default_calculator_for_style(SheetStyle.VOIDRUNNER) == "a5e"
    assert default_calculator_for_style(SheetStyle.SHADOWDARK) == "shadowdark"
    assert default_calculator_for_style(SheetStyle.SHADOWRUN_ANARCHY_2) is None

    for style in (
        SheetStyle.DND5E,
        SheetStyle.DND5E_2024,
        SheetStyle.A5E,
        SheetStyle.VOIDRUNNER,
        SheetStyle.UM5,
        SheetStyle.CARBON,
        SheetStyle.GENEFUNK,
    ):
        assert calculators_for_style(style) == FIVE_E_CALCULATORS
        assert supports_difficulty_calculator(style) is True

    assert calculators_for_style(SheetStyle.SHADOWDARK) == ("shadowdark",)
    assert supports_difficulty_calculator(SheetStyle.SHADOWDARK) is True
    assert calculators_for_style(SheetStyle.SHADOWRUN_ANARCHY_2) == ()
    assert supports_difficulty_calculator(SheetStyle.SHADOWRUN_ANARCHY_2) is False


def test_normalize_cr_formats():
    assert normalize_cr("CR 1/4 (50 XP)") == "1/4"
    assert normalize_cr("0.125") == "1/8"
    assert normalize_cr(0.5) == "1/2"
    assert normalize_cr(" 15 ") == "15"
    assert normalize_cr("0") == "0"
    assert normalize_cr("—") is None
    assert normalize_cr("") is None


def test_sra2_returns_unsupported():
    st = CombatEncounterState(combatants=_enemies("2"))
    res = evaluate_encounter_difficulty(st, SheetStyle.SHADOWRUN_ANARCHY_2)
    assert res.supported is False
    assert res.calculator_id is None


# ---------------------------------------------------------------------------
# 2. D&D 2014 DMG (p.82–84)
# ---------------------------------------------------------------------------

def test_dmg_2014_worked_example_and_party_size_shifts():
    # DMG p.82-83 exact worked example:
    # Three 3rd-level + one 2nd-level PCs -> Easy 275, Medium 550, Hard 825, Deadly 1400.
    # 1 Bugbear (CR 1 = 200 XP) + 3 Hobgoblins (CR 1/2 = 100 XP each) = 500 raw XP x 2 = 1,000 Adj XP -> Hard!
    st = CombatEncounterState(
        combatants=_pcs(3, 3, 3, 2) + _enemies("1", "1/2", "1/2", "1/2"),
    )
    res = evaluate_encounter_difficulty(st, SheetStyle.DND5E)
    assert res.supported is True
    assert res.calculator_id == "dnd2014_dmg"
    assert res.difficulty_label == "Hard"
    assert res.severity == "hard"
    assert res.primary_value == 1000.0
    assert res.primary_target == 1400.0
    thr_map = {t.label: t.value for t in res.thresholds}
    assert thr_map == {"Easy": 275.0, "Medium": 550.0, "Hard": 825.0, "Deadly": 1400.0}

    # Small party (<3 PCs) shifts multiplier up one step (1 monster -> x1.5).
    st_small = CombatEncounterState(combatants=_pcs(3, 3) + _enemies("2"))  # 450 XP * 1.5 = 675
    res_small = evaluate_encounter_difficulty(st_small, SheetStyle.DND5E)
    assert res_small.primary_value == 675.0
    assert res_small.difficulty_label == "Hard"  # Hard=450, Deadly=800

    # Large party (6+ PCs) shifts multiplier down one step (1 monster -> x0.5).
    st_large = CombatEncounterState(combatants=_pcs(3, 3, 3, 3, 3, 3) + _enemies("3"))  # 700 XP * 0.5 = 350
    res_large = evaluate_encounter_difficulty(st_large, SheetStyle.DND5E)
    assert res_large.primary_value == 350.0
    assert res_large.difficulty_label == "Trivial"  # Easy=450


# ---------------------------------------------------------------------------
# 3. D&D 2014 Xanathar's Guide (p.89–91)
# ---------------------------------------------------------------------------

def test_xanathar_solo_and_multiple_monsters():
    # Solo example (XGE p.89): Five 9th-level PCs vs CR 12 = Optimal; CR 14 = Perilous; CR 9 = Easy.
    st_opt = CombatEncounterState(
        combatants=_pcs(9, 9, 9, 9, 9) + _enemies("12"),
        difficulty=EncounterDifficultyConfig(calculator="dnd2014_xanathar"),
    )
    res_opt = evaluate_encounter_difficulty(st_opt, SheetStyle.DND5E)
    assert res_opt.calculator_id == "dnd2014_xanathar"
    assert res_opt.difficulty_label == "Challenging (Optimal)"
    assert res_opt.primary_target == 12.0

    st_peril = CombatEncounterState(
        combatants=_pcs(9, 9, 9, 9, 9) + _enemies("14"),
        difficulty=EncounterDifficultyConfig(calculator="dnd2014_xanathar"),
    )
    assert evaluate_encounter_difficulty(st_peril, SheetStyle.DND5E).difficulty_label == "Perilous"

    st_easy = CombatEncounterState(
        combatants=_pcs(9, 9, 9, 9, 9) + _enemies("9"),
        difficulty=EncounterDifficultyConfig(calculator="dnd2014_xanathar"),
    )
    assert evaluate_encounter_difficulty(st_easy, SheetStyle.DND5E).difficulty_label == "Easy"

    # Multiple Monsters example (XGE p.90): Four 3rd-level PCs vs 1x CR 1 (2 PCs) + 1x CR 1/2 (1 PC) + 2x CR 1/4 (0.5 each = 1 PC) = 4.0 PCs!
    st_multi = CombatEncounterState(
        combatants=_pcs(3, 3, 3, 3) + _enemies("1", "1/2", "1/4", "1/4"),
        difficulty=EncounterDifficultyConfig(calculator="dnd2014_xanathar"),
    )
    res_multi = evaluate_encounter_difficulty(st_multi, SheetStyle.DND5E)
    assert res_multi.primary_value == 4.0
    assert res_multi.difficulty_label == "Challenging"

    # Deadly example (XGE p.90): Four 3rd-level PCs facing 6 PCs' worth -> Deadly!
    st_deadly = CombatEncounterState(
        combatants=_pcs(3, 3, 3, 3) + _enemies("1", "1", "1"),  # 3 * 2.0 = 6.0 PCs = 1.5x
        difficulty=EncounterDifficultyConfig(calculator="dnd2014_xanathar"),
    )
    assert evaluate_encounter_difficulty(st_deadly, SheetStyle.DND5E).difficulty_label == "Deadly"

    # Low-CR 1:12 rule (XGE p.90): Lv 15 PCs vs 12x CR 1/4 -> 1.0 PC-equiv total.
    st_low = CombatEncounterState(
        combatants=_pcs(15, 15, 15, 15) + _enemies(*(["1/4"] * 12)),
        difficulty=EncounterDifficultyConfig(calculator="dnd2014_xanathar"),
    )
    assert evaluate_encounter_difficulty(st_low, SheetStyle.DND5E).primary_value == pytest.approx(1.0, abs=0.02)


# ---------------------------------------------------------------------------
# 4. D&D 2024 / SRD 5.2 (p.202–203)
# ---------------------------------------------------------------------------

def test_dnd_2024_examples_and_warnings():
    # Example 1: Four Lv 1 PCs -> Low budget 200 XP; 2 Giant Wasps (100 XP each = 200 XP) -> Low.
    st1 = CombatEncounterState(combatants=_pcs(1, 1, 1, 1) + _enemies("1/2", "1/2"))
    r1 = evaluate_encounter_difficulty(st1, SheetStyle.DND5E_2024)
    assert r1.calculator_id == "dnd2024"
    assert r1.primary_value == 200.0
    assert r1.difficulty_label == "Low"

    # Example 2: Five Lv 3 PCs -> Moderate budget 1,125 XP; 2x CR 2 (450) + 9x CR 1/8 (25) = 1,125 XP -> Moderate + >2/PC warning!
    st2 = CombatEncounterState(
        combatants=_pcs(3, 3, 3, 3, 3) + _enemies("2", "2", *(["1/8"] * 9))
    )
    r2 = evaluate_encounter_difficulty(st2, SheetStyle.DND5E_2024)
    assert r2.primary_value == 1125.0
    assert r2.difficulty_label == "Moderate"
    assert any("More than 2 creatures" in w for w in r2.warnings)

    # Example 3: Six Lv 15 PCs -> High budget 46,800 XP; 2x CR 17 (18,000) + 2x CR 9 (5,000) = 46,000 XP -> High + CR>level warning!
    st3 = CombatEncounterState(
        combatants=_pcs(15, 15, 15, 15, 15, 15) + _enemies("17", "17", "9", "9")
    )
    r3 = evaluate_encounter_difficulty(st3, SheetStyle.DND5E_2024)
    assert r3.primary_value == 46000.0
    assert r3.difficulty_label == "High"
    assert any("exceeds party level" in w for w in r3.warnings)


# ---------------------------------------------------------------------------
# 5. Level Up: A5e (MoMe Appendix D + MoMe II Appendices A & B)
# ---------------------------------------------------------------------------

def test_a5e_tier1_step_up_and_max_cr_cap():
    # MoMe p.508: Three Lv 1 PCs (TPL 3) vs two CR 1/4 Goblins -> Tier 1 step-up makes each CR 1/2 -> Encounter CR 1.0 -> Medium!
    st_gob = CombatEncounterState(combatants=_pcs(1, 1, 1) + _enemies("1/4", "1/4"))
    r_gob = evaluate_encounter_difficulty(st_gob, SheetStyle.A5E)
    assert r_gob.calculator_id == "a5e"
    assert r_gob.primary_value == 1.0
    assert r_gob.difficulty_label == "Medium"

    # MoMe p.508: Four Lv 1 PCs (TPL 4) vs two CR 1/2 Worgs -> step-up to CR 1 each -> Encounter CR 2.0 -> Hard!
    st_worg = CombatEncounterState(combatants=_pcs(1, 1, 1, 1) + _enemies("1/2", "1/2"))
    r_worg = evaluate_encounter_difficulty(st_worg, SheetStyle.A5E)
    assert r_worg.primary_value == 2.0
    assert r_worg.difficulty_label == "Hard"

    # MoMe p.508: Four Lv 1 PCs vs CR 2 Ogre -> Impossible due to Max Monster CR cap (1)!
    st_ogre = CombatEncounterState(combatants=_pcs(1, 1, 1, 1) + _enemies("2"))
    r_ogre = evaluate_encounter_difficulty(st_ogre, SheetStyle.A5E)
    assert r_ogre.severity == "impossible"
    assert any("Max Monster CR" in w for w in r_ogre.warnings)


def test_a5e_elite_horde_heroic_and_allies():
    # MoMe p.508 & p.510: Four Lv 14 PCs (TPL 56, Max CR 21) vs CR 18 Demilich (Medium) vs Elite CR 18 Demilich (eff CR 36 -> Deadly, cap CR 18 <= 21!).
    st_norm = CombatEncounterState(combatants=_pcs(14, 14, 14, 14) + _enemies("18"))
    assert evaluate_encounter_difficulty(st_norm, SheetStyle.A5E).difficulty_label == "Medium"

    st_elite = CombatEncounterState(combatants=_pcs(14, 14, 14, 14) + _enemies("18", role="elite"))
    r_elite = evaluate_encounter_difficulty(st_elite, SheetStyle.A5E)
    assert r_elite.primary_value == 36.0
    assert r_elite.difficulty_label == "Deadly"
    assert not any("Max Monster CR" in w for w in r_elite.warnings)

    # MoMe II p.268: Horde CR 1–4 -> 40% (5 replace 2 standard); Horde CR 5–20 -> 20% (5 replace 1 standard).
    st_horde_low = CombatEncounterState(
        combatants=_pcs(5, 5, 5, 5) + _enemies(*(["3"] * 5), role="horde")
    )
    r_hl = evaluate_encounter_difficulty(st_horde_low, SheetStyle.A5E)
    assert r_hl.primary_value == pytest.approx(6.0, abs=1e-4)  # 5 * 3 * 0.4 = 6.0 = 2 standard CR 3

    st_horde_hi = CombatEncounterState(
        combatants=_pcs(10, 10, 10, 10) + _enemies(*(["10"] * 5), role="horde")
    )
    r_hh = evaluate_encounter_difficulty(st_horde_hi, SheetStyle.VOIDRUNNER)
    assert r_hh.calculator_id == "a5e"
    assert r_hh.primary_value == pytest.approx(10.0, abs=1e-4)  # 5 * 10 * 0.2 = 10.0 = 1 standard CR 10

    # MoMe II p.282-283: Heroic Monster Advancement Table!
    assert heroic_cr_modifier(0) == 0
    assert heroic_cr_modifier(1) == 1
    assert heroic_cr_modifier(2) == 1
    assert heroic_cr_modifier(3) == 2
    assert heroic_cr_modifier(4) == 2
    assert heroic_cr_modifier(19) == 10
    assert heroic_cr_modifier(20) == 10

    # CR 1/2 + Heroic Lv 1 (+1) -> floor(1.5) = CR 1!
    eff_cr, cap_cr, xp, _ = compute_monster_effective_rating("1/2", role="heroic", heroic_level=1)
    assert eff_cr == 1.0 and cap_cr == 1.0 and xp == 200

    # CR 2 + Heroic Lv 4 (+2) -> CR 4!
    st_hero = CombatEncounterState(
        combatants=_pcs(4, 4, 4, 4) + _enemies("2", "2", role="heroic", heroic_level=4)
    )
    r_hero = evaluate_encounter_difficulty(st_hero, SheetStyle.A5E)
    assert r_hero.primary_value == 8.0  # two CR 4 heroic ogres vs TPL 16 -> Hard (50%)
    assert r_hero.difficulty_label == "Hard"

    # MoMe p.507: Friendly monster ally adds CR * 3 to Total Party Level!
    ally = Combatant(name="Allied Knight", disposition="friendly", cr="2")
    st_ally = CombatEncounterState(combatants=_pcs(5, 5, 5, 5) + [ally] + _enemies("5", "5"))
    r_ally = evaluate_encounter_difficulty(st_ally, SheetStyle.A5E)
    # TPL = 20 + (2 * 3) = 26; Encounter CR 10 / 26 = 38.5% -> Medium!
    assert r_ally.primary_target == 26.0
    assert r_ally.ally_count == 1
    assert r_ally.difficulty_label == "Medium"


# ---------------------------------------------------------------------------
# 6. Forge of Foes — Lazy Encounter Benchmark (p.71–72)
# ---------------------------------------------------------------------------

def test_forge_of_foes_lazy_benchmark_and_tier_scaling():
    # FoF p.71: Five Lv 4 PCs (20 / 4 = 5) vs four CR 2 Ogres (total CR 8) -> Potentially Deadly!
    st1 = CombatEncounterState(
        combatants=_pcs(4, 4, 4, 4, 4) + _enemies("2", "2", "2", "2"),
        difficulty=EncounterDifficultyConfig(calculator="forge_of_foes"),
    )
    r1 = evaluate_encounter_difficulty(st1, SheetStyle.DND5E)
    assert r1.calculator_id == "forge_of_foes"
    assert r1.primary_value == 8.0
    assert r1.primary_target == 5.0
    assert r1.difficulty_label == "Potentially Deadly"

    # FoF p.71: Five Lv 5 PCs (25 / 2 = 12.5) vs four CR 2 Ogres (8) -> Moderate (64%)!
    st2 = CombatEncounterState(
        combatants=_pcs(5, 5, 5, 5, 5) + _enemies("2", "2", "2", "2"),
        difficulty=EncounterDifficultyConfig(calculator="forge_of_foes"),
    )
    r2 = evaluate_encounter_difficulty(st2, SheetStyle.DND5E)
    assert r2.primary_target == 12.5
    assert r2.difficulty_label == "Moderate"

    # Optional Tier 3 scaling (Lv 11-16 -> 3/4 of total levels) + Single-Monster CR Cap warning!
    st3 = CombatEncounterState(
        combatants=_pcs(12, 12, 12, 12) + _enemies("18"),
        difficulty=EncounterDifficultyConfig(calculator="forge_of_foes", fof_tier_scaling=True),
    )
    r3 = evaluate_encounter_difficulty(st3, SheetStyle.DND5E)
    assert r3.primary_target == 36.0  # 48 * 3/4
    assert any("Single-Monster CR Cap" in w for w in r3.warnings)  # CR 18 >= 1.5 * 12


# ---------------------------------------------------------------------------
# 7. Shadowdark RPG (p.197)
# ---------------------------------------------------------------------------

def test_shadowdark_1_to_1_monster_level():
    # Shadowdark p.197: Four 4th-level PCs -> 3 LV per PC = 12 combined Monster LV = Average!
    foes = [
        Combatant(name="Ogre A", disposition="enemy", level=6),
        Combatant(name="Ogre B", disposition="enemy", level=6),
    ]
    st = CombatEncounterState(combatants=_pcs(4, 4, 4, 4) + foes)
    res = evaluate_encounter_difficulty(st, SheetStyle.SHADOWDARK)
    assert res.calculator_id == "shadowdark"
    assert res.primary_value == 12.0
    assert res.primary_target == 12.0
    assert res.difficulty_label == "Average"


# ---------------------------------------------------------------------------
# 8. Inclusion Overrides (Exclude / Neutral->Party), Hidden Waves & Manual Fallback
# ---------------------------------------------------------------------------

def test_inclusion_overrides_hidden_waves_and_manual_fallback():
    # Two CR 2 monsters fighting each other -> exclude one; plus a Neutral Lv 3 guard helping the party!
    c_enemy_1 = Combatant(name="Ogre A", disposition="enemy", cr="2", calc_inclusion="auto")
    c_enemy_2 = Combatant(name="Ogre B", disposition="enemy", cr="2", calc_inclusion="exclude")
    c_hidden = Combatant(name="Reinforcement", disposition="enemy", cr="2", visible=False)
    c_neutral_ally = Combatant(name="Town Guard", disposition="neutral", level=3, calc_inclusion="party")

    st = CombatEncounterState(
        combatants=_pcs(3, 3, 3) + [c_neutral_ally, c_enemy_1, c_enemy_2, c_hidden],
        difficulty=EncounterDifficultyConfig(include_hidden=False),
    )
    r = evaluate_encounter_difficulty(st, SheetStyle.DND5E)
    # Party has 4 Lv 3 PCs (3 friendly + 1 neutral marked Party); only 1 active CR 2 enemy (450 XP * 1 = 450 XP -> Easy/Medium).
    assert r.party_levels == (3, 3, 3, 3)
    assert r.rated_enemy_count == 1
    assert r.hidden_enemy_count == 1
    assert r.primary_value == 450.0  # Easy=300, Medium=600 -> Easy!
    assert r.difficulty_label == "Easy"

    # Toggle include_hidden=True -> now 2 CR 2 enemies (900 * 1.5 = 1350 -> Hard).
    st_inc = st.model_copy(update={"difficulty": EncounterDifficultyConfig(include_hidden=True)})
    r_inc = evaluate_encounter_difficulty(st_inc, SheetStyle.DND5E)
    assert r_inc.rated_enemy_count == 2
    assert r_inc.hidden_enemy_count == 0
    assert r_inc.primary_value == 1350.0
    assert r_inc.difficulty_label == "Hard"

    # Manual fallback when no PCs are in roster yet!
    st_no_pcs = CombatEncounterState(
        combatants=[c_enemy_1],
        difficulty=EncounterDifficultyConfig(manual_party_size=4, manual_party_level=2),
    )
    r_fb = evaluate_encounter_difficulty(st_no_pcs, SheetStyle.DND5E)
    assert r_fb.party_source == "manual_fallback"
    assert r_fb.party_levels == (2, 2, 2, 2)


# ---------------------------------------------------------------------------
# 9. Stat Block CR / Role / Level Parsers & copy_keeps_state
# ---------------------------------------------------------------------------

def test_parsers_extract_cr_role_and_levels():
    srd24 = "> ## Allosaurus\n> *Large Beast*\n> - **Armor Class** 13\n> - **CR** 2 (XP 450; PB +2)"
    p24 = parse_combat_stats(srd24, SheetStyle.DND5E_2024)
    assert p24["cr"] == "2"
    assert parse_stat_block(srd24)["challenge_rating"] == "2"

    a5e_elite = "> ## Skull of Medon\n> *Elite Tiny Undead (CR 18)*\n> - **Armor Class** 20"
    pe = parse_combat_stats(a5e_elite, SheetStyle.A5E)
    assert pe["cr"] == "18"
    assert pe["monster_role"] == "elite"
    assert parse_stat_block(a5e_elite)["challenge_rating"] == "18"

    a5e_horde = "> ## Kobold Dragon Warrior\n> *Horde Small Humanoid*\n> - **Challenge** 15 (2,600 XP)"
    ph = parse_combat_stats(a5e_horde, SheetStyle.A5E)
    assert ph["cr"] == "15"
    assert ph["monster_role"] == "horde"

    sd_block = "> ## Cave Troll\n> *LV 6*\n> - **AC** 14\n> - **HP** 29"
    psd = parse_combat_stats(sd_block, SheetStyle.SHADOWDARK)
    assert psd["level"] == 6

    # Native verbatim inline Shadowdark book stat block (AC, HP, D +1 -> init_mod, LV 3).
    sd_inline = (
        "> ## Angel, Seraph\n"
        "> *Medium Celestial*\n"
        "> AC 14 (chainmail), HP 14, ATK 2 longsword +3 (1d8), MV near (fly), "
        "S +3, D +1, C +1, I +2, W +3, Ch +3, AL L, LV 3"
    )
    psd_in = parse_combat_stats(sd_inline, SheetStyle.SHADOWDARK)
    assert psd_in["ac"] == 14
    assert psd_in["hp_max"] == 14
    assert psd_in["init_mod"] == 1
    assert psd_in["level"] == 3
    assert parse_stat_block(sd_inline)["challenge_rating"] == "LV 3"

    # Verify all three new Creature Catalog templates parse cleanly.
    from pathlib import Path
    tdir = Path("app/ui/components/sheet")

    sd_tmpl = (tdir / "shadowdark_stat_block_template.md").read_text(encoding="utf-8")
    p_sd_t = parse_combat_stats(sd_tmpl, SheetStyle.SHADOWDARK)
    assert p_sd_t["ac"] == 13 and p_sd_t["hp_max"] == 14 and p_sd_t["init_mod"] == 2 and p_sd_t["level"] == 3
    assert parse_stat_block(sd_tmpl)["challenge_rating"] == "LV 3"

    a5e_tmpl = (tdir / "a5e_stat_block_template.md").read_text(encoding="utf-8")
    p_a5e_t = parse_combat_stats(a5e_tmpl, SheetStyle.A5E)
    assert p_a5e_t["ac"] == 15 and p_a5e_t["hp_max"] == 45 and p_a5e_t["init_mod"] == 2 and p_a5e_t["cr"] == "3"
    assert parse_stat_block(a5e_tmpl)["challenge_rating"] == "3"

    cp_tmpl = (tdir / "cyberpunk_stat_block_template.md").read_text(encoding="utf-8")
    p_cp_t = parse_combat_stats(cp_tmpl, SheetStyle.GENEFUNK)
    assert p_cp_t["ac"] == 15 and p_cp_t["hp_max"] == 33 and p_cp_t["dr"] == 2 and p_cp_t["cr"] == "2"
    assert parse_stat_block(cp_tmpl)["challenge_rating"] == "2"

@pytest.mark.asyncio
async def test_extract_character_level_for_combat_tracker(db_session: AsyncSession):
    from app.schemas.char_sheet_specific import CharacterClassEntry
    from app.security import hash_password
    from app.services.character_service import create_character

    u = User(username="lv_pc_owner", email="lv_pc_owner@example.com", hashed_password=hash_password("Pass1234!"), role=UserRole.STANDARD)
    db_session.add(u)
    await db_session.commit()

    rec = await create_character(
        db_session,
        "Lyra",
        SheetStyle.DND5E,
        UserContext.from_user(u),
        classes=[CharacterClassEntry(name="Fighter", level=3), CharacterClassEntry(name="Rogue", level=2)],
    )
    pc_stats = extract_character_combat_stats(rec)
    assert pc_stats["level"] == 5


def test_copy_keeps_preserves_difficulty_and_levels():
    src_st = CombatEncounterState(
        combatants=_pcs(5, 5) + _enemies("3"),
        difficulty=EncounterDifficultyConfig(calculator="forge_of_foes", fof_tier_scaling=True),
    )
    copied = copy_keeps_state(src_st)
    assert len(copied.combatants) == 2
    assert [c.level for c in copied.combatants] == [5, 5]
    assert copied.difficulty.calculator == "forge_of_foes"
    assert copied.difficulty.fof_tier_scaling is True


# ---------------------------------------------------------------------------
# 10. REST API Endpoint: GET /api/combat/{encounter_id}/difficulty
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_api_combat_difficulty_endpoint_and_rbac(
    client,
    db_session: AsyncSession,
    create_test_user,
):
    from tests.conftest import auth_cookies

    gm = await create_test_user(username="calc_gm", email="calc_gm@example.com")
    other = await create_test_user(username="calc_other", email="calc_other@example.com")
    await db_session.commit()

    enc = await create_encounter(
        db_session,
        UserContext.from_user(gm),
        EncounterCreate(
            name="Bugbear Ambush",
            system_style=SheetStyle.DND5E.value,
            state_data=CombatEncounterState(
                combatants=_pcs(3, 3, 3, 2) + _enemies("1", "1/2", "1/2", "1/2"),
            ),
        ),
    )

    gm_cookie = "; ".join(f"{k}={v}" for k, v in auth_cookies(gm).items())
    other_cookie = "; ".join(f"{k}={v}" for k, v in auth_cookies(other).items())

    # Default calculator (DMG 2014) -> Hard (1000 Adj XP)
    resp = await client.get(
        f"/api/combat/{enc.id}/difficulty",
        headers={"Cookie": gm_cookie},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["supported"] is True
    assert body["calculator_id"] == "dnd2014_dmg"
    assert body["difficulty_label"] == "Hard"
    assert body["primary_value"] == 1000.0

    # Query override to Forge of Foes -> works on 5e encounter!
    resp_fof = await client.get(
        f"/api/combat/{enc.id}/difficulty?calculator=forge_of_foes",
        headers={"Cookie": gm_cookie},
    )
    assert resp_fof.status_code == 200
    assert resp_fof.json()["calculator_id"] == "forge_of_foes"

    # Non-owner gets 403
    resp_403 = await client.get(
        f"/api/combat/{enc.id}/difficulty",
        headers={"Cookie": other_cookie},
    )
    assert resp_403.status_code == 403
