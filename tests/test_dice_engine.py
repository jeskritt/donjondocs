"""Unit tests for the multi-system dice engine and DB-backed UI preferences persistence."""

from __future__ import annotations

import random
import pytest

from app.rule_systems import SheetStyle
from app.schemas.char_sheet_specific import CharacterClassEntry
from app.services.character_service import (
    CharacterServiceError,
    create_character,
    get_character,
    set_character_phb_style,
)
from app.services.dice_engine import (
    DiceExpressionError,
    build_standard_formula,
    reroll_entry,
    roll_daggerheart_duality,
    roll_daggerheart_gm_d20,
    roll_draw_steel_die,
    roll_draw_steel_power,
    roll_sra2_pool,
    roll_standard_expression,
    roller_mode_for_style,
    sra2_recommended_risk_dice,
)
from app.services.user_service import (
    MAX_DICE_LOG_ENTRIES,
    get_user_by_id,
    update_user_preferences,
)
from app.user_context import UserContext


class _FixedRng(random.Random):
    """Deterministic RNG yielding a scripted sequence of integer rolls."""

    def __init__(self, values: list[int]):
        super().__init__()
        self._iter = iter(values)

    def randint(self, a: int, b: int) -> int:
        val = next(self._iter)
        assert a <= val <= b, f"Scripted roll {val} out of range [{a}, {b}]"
        return val


# ---------------------------------------------------------------------------
# 1. Mode mapping
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "style, expected",
    [
        (SheetStyle.DND5E, "standard"),
        (SheetStyle.DND5E_2024, "standard"),
        (SheetStyle.A5E, "standard"),
        (SheetStyle.SHADOWDARK, "standard"),
        (SheetStyle.UM5, "standard"),
        (SheetStyle.VOIDRUNNER, "standard"),
        (SheetStyle.GENEFUNK, "standard"),
        (SheetStyle.CARBON, "standard"),
        (SheetStyle.SHADOWRUN_ANARCHY_2, "sra2"),
        (SheetStyle.DRAW_STEEL, "draw_steel"),
        (SheetStyle.DAGGERHEART, "daggerheart"),
        ("Draw Steel", "draw_steel"),
        ("Daggerheart", "daggerheart"),
        ("Shadowrun: Anarchy 2.0", "sra2"),
        (None, "standard"),
    ],
)
def test_roller_mode_for_style(style, expected):
    assert roller_mode_for_style(style) == expected


# ---------------------------------------------------------------------------
# 2. Standard Polyhedral Builder & Parser
# ---------------------------------------------------------------------------


def test_build_standard_formula_matches_foundry_order():
    assert build_standard_formula({20: 2, 4: 1}, modifier=3, keep_mode="kh") == "2d20kh + 1d4 + 3"
    assert build_standard_formula({20: 2}, modifier=-2, keep_mode="kl") == "2d20kl - 2"
    assert build_standard_formula({6: 4}, modifier=0, keep_mode="kh") == "4d6kh"
    assert build_standard_formula({8: 2, 6: 1}, modifier=4, keep_mode="none") == "1d6 + 2d8 + 4"
    assert build_standard_formula({}, modifier=0, keep_mode="none") == ""


def test_roll_standard_kh_ignores_dropped_nat1():
    # Rolls 1 and 18 on 2d20kh, plus 4 on 1d4, plus 3 -> kept 18 + 4 + 3 = 25, NOT a nat 1!
    entry = roll_standard_expression("2d20kh + 1d4 + 3", rng=_FixedRng([1, 18, 4]))
    assert entry["total"] == 25
    assert entry["formula"] == "2d20kh + 1d4 + 3"
    assert entry["badges"] == []
    d20_rolls = entry["terms"][0]["rolls"]
    assert [(r["value"], r["kept"]) for r in d20_rolls] == [(1, False), (18, True)]


def test_roll_standard_kl_and_nat20_and_4d6kh3_and_slash_r():
    e_crit = roll_standard_expression("/r d20 + 5", rng=_FixedRng([20]))
    assert e_crit["total"] == 25
    assert e_crit["formula"] == "1d20 + 5"
    assert any(b["label"] == "NAT 20!" for b in e_crit["badges"])

    e_dis = roll_standard_expression("2d20kl - 1", rng=_FixedRng([19, 1]))
    assert e_dis["total"] == 0
    assert any(b["label"] == "NAT 1" for b in e_dis["badges"])

    e_stat = roll_standard_expression("4d6kh3", rng=_FixedRng([2, 6, 4, 5]))
    assert e_stat["total"] == 15
    assert sum(1 for r in e_stat["terms"][0]["rolls"] if r["kept"]) == 3

    e_drop = roll_standard_expression("4d6dl1", rng=_FixedRng([1, 5, 4, 6]))
    assert e_drop["total"] == 15


def test_roll_standard_expanded_crit_range_and_inline_cs():
    # Champion Fighter Lv 3: Crit 19+ triggers CRIT! (19+) on a 19
    e_19 = roll_standard_expression("1d20 + 7", crit_min=19, rng=_FixedRng([19]))
    assert e_19["total"] == 26
    assert "Crit 19+" in e_19["formula"]
    assert any(b["label"] == "CRIT! (19+)" for b in e_19["badges"])
    assert e_19["terms"][0]["rolls"][0]["is_crit"] is True

    # Champion Fighter Lv 15: Crit 18+ triggers CRIT! (18+) on an 18, and NAT 20! on a 20
    e_18 = roll_standard_expression("1d20 + 7", crit_min=18, rng=_FixedRng([18]))
    assert any(b["label"] == "CRIT! (18+)" for b in e_18["badges"])

    e_20 = roll_standard_expression("1d20 + 7", crit_min=18, rng=_FixedRng([20]))
    assert any(b["label"] == "NAT 20!" for b in e_20["badges"])

    # Dropped 19 on 2d20kl does NOT trigger an expanded crit!
    e_dis = roll_standard_expression("2d20kl + 5", crit_min=19, rng=_FixedRng([19, 11]))
    assert e_dis["total"] == 16
    assert e_dis["badges"] == []

    # Inline Foundry/Roll20 syntax `1d20cs>=19 + 4` works too
    e_inline = roll_standard_expression("1d20cs>=19 + 4", rng=_FixedRng([19]))
    assert e_inline["total"] == 23
    assert any(b["label"] == "CRIT! (19+)" for b in e_inline["badges"])

    # Re-roll preserves crit_min in reroll_payload
    replayed = reroll_entry(e_19, rng=_FixedRng([19]))
    assert replayed["crit_min"] == 19
    assert any(b["label"] == "CRIT! (19+)" for b in replayed["badges"])


@pytest.mark.parametrize(
    "bad_expr",
    [
        "",
        "   ",
        "2d20 +",
        "0d20",
        "1d1",
        "150d6",
        "1d5000",
        "2d20 + __import__('os')",
        "1d6 * 2",
    ],
)
def test_roll_standard_rejects_malformed_or_excessive_expressions(bad_expr):
    with pytest.raises(DiceExpressionError):
        roll_standard_expression(bad_expr)


# ---------------------------------------------------------------------------
# 3. Shadowrun: Anarchy 2.0 Dice Pool
# ---------------------------------------------------------------------------


def test_sra2_recommended_risk_dice_table():
    assert sra2_recommended_risk_dice(0, "normal", 10) == 2
    assert sra2_recommended_risk_dice(1, "high", 11) == 7
    assert sra2_recommended_risk_dice(3, "extreme", 12) == 12
    assert sra2_recommended_risk_dice(2, "high", 6) == 6  # clamped to pool


def test_sra2_pool_hits_double_risk_rr_and_glitches():
    # 5 normal dice: [5, 6, 1, 2, 4] -> 2 normal hits (normal 1 ignored in SRA2)
    # 4 risk dice: [6, 5, 1, 1] -> 2 risk hits = 4 hits, 2 risk 1s; RR 1 cancels 1 -> 1 remaining = Minor Glitch
    entry = roll_sra2_pool(
        pool=9,
        risk_dice=4,
        risk_reduction=1,
        condition="normal",
        threshold=4,
        rng=_FixedRng([5, 6, 1, 2, 4, 6, 5, 1, 1]),
    )
    assert entry["normal_hits"] == 2
    assert entry["risk_hits"] == 4
    assert entry["total_hits"] == 6
    assert entry["remaining_ones"] == 1
    assert entry["canceled_ones"] == 1
    assert entry["glitch_level"] == "minor"
    assert entry["net_hits"] == 2
    assert any("Minor Glitch" in b["label"] for b in entry["badges"])
    assert any("Success (+2 Net)" in b["label"] for b in entry["badges"])
    # Verify exactly one Risk 1 is marked canceled and one active
    ones = [d for d in entry["risk_dice"] if d["is_one"]]
    assert [d["canceled"] for d in ones] == [True, False]


def test_sra2_advantage_disadvantage_and_disaster():
    # Advantage hits on 4+; 3 risk dice rolling [1, 1, 1] with RR 0 -> Disaster (+2 Edge)
    e_adv = roll_sra2_pool(
        pool=5,
        risk_dice=3,
        risk_reduction=0,
        condition="advantage",
        rng=_FixedRng([4, 3, 1, 1, 1]),
    )
    assert e_adv["total_hits"] == 1
    assert e_adv["glitch_level"] == "disaster"
    assert "Disaster (+2 Edge)" in e_adv["glitch_label"]

    # Disadvantage hits on 6 only; 0 risk dice with normal 1s shows footnote but no SRA2 glitch
    e_dis = roll_sra2_pool(
        pool=4,
        risk_dice=0,
        risk_reduction=0,
        condition="disadvantage",
        rng=_FixedRng([5, 6, 1, 1]),
    )
    assert e_dis["total_hits"] == 1
    assert e_dis["glitch_level"] == "none"
    assert "2× 1s on normal dice" in e_dis["footnote"]


# ---------------------------------------------------------------------------
# 4. Draw Steel Power Roll & Utility Dice
# ---------------------------------------------------------------------------


def test_draw_steel_power_tiers_edges_banes_and_crits():
    # Tier 1 (<=11) upgraded to Tier 2 by Double Edge
    e1 = roll_draw_steel_power(modifier=1, edge_bane="double_edge", rng=_FixedRng([4, 5]))
    assert e1["total"] == 10
    assert e1["base_tier"] == 1
    assert e1["final_tier"] == 2
    assert e1["is_crit"] is False

    # Edge adds +2 -> 6 + 6 + 2 + 2 = 16 (Tier 2)
    e2 = roll_draw_steel_power(modifier=2, edge_bane="edge", rng=_FixedRng([6, 6]))
    assert e2["total"] == 16
    assert e2["final_tier"] == 2

    # Natural 19 is always a Critical Hit (Tier 3 even with negative mod / Double Bane)
    e_crit = roll_draw_steel_power(modifier=-3, edge_bane="double_bane", rng=_FixedRng([9, 10]))
    assert e_crit["natural_sum"] == 19
    assert e_crit["is_crit"] is True
    assert e_crit["final_tier"] == 3
    assert any("CRITICAL!" in b["label"] for b in e_crit["badges"])


def test_draw_steel_quick_dice_initiative_and_d3():
    e_hero = roll_draw_steel_die(10, count=1, purpose="initiative", rng=_FixedRng([6]))
    assert e_hero["total"] == 6
    assert any("Heroes Go First" in b["label"] for b in e_hero["badges"])

    e_dir = roll_draw_steel_die(10, count=1, purpose="initiative", rng=_FixedRng([5]))
    assert any("Director Goes First" in b["label"] for b in e_dir["badges"])

    e_d3 = roll_draw_steel_die(3, count=1, rng=_FixedRng([3]))
    assert e_d3["total"] == 3


# ---------------------------------------------------------------------------
# 5. Daggerheart Duality Dice & GM d20
# ---------------------------------------------------------------------------


def test_daggerheart_duality_hope_fear_crit_and_adv():
    # Hope > Fear with Advantage (+1d6)
    e_hope = roll_daggerheart_duality(modifier=2, advantage="advantage", rng=_FixedRng([9, 4, 5]))
    assert e_hope["total"] == 9 + 4 + 2 + 5
    assert e_hope["outcome"] == "hope"
    assert e_hope["adv_signed"] == 5

    # Fear > Hope with Disadvantage (-1d6)
    e_fear = roll_daggerheart_duality(modifier=1, advantage="disadvantage", rng=_FixedRng([3, 11, 4]))
    assert e_fear["total"] == 3 + 11 + 1 - 4
    assert e_fear["outcome"] == "fear"

    # Doubles -> Critical Success
    e_crit = roll_daggerheart_duality(modifier=0, advantage="normal", rng=_FixedRng([7, 7]))
    assert e_crit["outcome"] == "critical"
    assert "CRITICAL SUCCESS!" in e_crit["headline"]


def test_daggerheart_gm_d20():
    e_adv = roll_daggerheart_gm_d20(modifier=3, advantage="advantage", rng=_FixedRng([4, 20]))
    assert e_adv["total"] == 23
    assert any("CRIT!" in b["label"] for b in e_adv["badges"])

    e_dis = roll_daggerheart_gm_d20(modifier=2, advantage="disadvantage", rng=_FixedRng([17, 1]))
    assert e_dis["total"] == 3
    assert any("NAT 1" in b["label"] for b in e_dis["badges"])


def test_reroll_entry_round_trips_all_modes():
    samples = [
        roll_standard_expression("2d20kh + 3", rng=_FixedRng([5, 14])),
        roll_sra2_pool(6, risk_dice=2, risk_reduction=1, rng=_FixedRng([5, 2, 3, 4, 6, 1])),
        roll_draw_steel_power(modifier=2, edge_bane="edge", rng=_FixedRng([7, 8])),
        roll_draw_steel_die(10, purpose="initiative", rng=_FixedRng([8])),
        roll_daggerheart_duality(modifier=1, advantage="advantage", rng=_FixedRng([8, 5, 3])),
        roll_daggerheart_gm_d20(modifier=4, advantage="normal", rng=_FixedRng([12])),
    ]
    for sample in samples:
        replayed = reroll_entry(sample, rng=random.Random(42))
        assert replayed["mode"] == sample["mode"]
        assert replayed["id"] != sample["id"]


# ---------------------------------------------------------------------------
# 6. DB-Backed User Preferences & Per-Character PHB Style Persistence
# ---------------------------------------------------------------------------


async def test_user_preferences_persist_sidebar_and_bounded_dice_log(db_session, test_user):
    # Persist sidebar_collapsed
    merged = await update_user_preferences(
        db_session, test_user.id, {"sidebar_collapsed": True, "dice_mode": "draw_steel"}
    )
    assert merged["sidebar_collapsed"] is True
    assert merged["dice_mode"] == "draw_steel"

    # Persist >25 dice log entries and verify cap at MAX_DICE_LOG_ENTRIES (25)
    oversized = [{"id": f"r{i}", "headline": str(i)} for i in range(40)]
    merged2 = await update_user_preferences(db_session, test_user.id, {"dice_log": oversized})
    assert merged2["sidebar_collapsed"] is True  # preserved across shallow merge
    assert len(merged2["dice_log"]) == MAX_DICE_LOG_ENTRIES
    assert merged2["dice_log"][0]["id"] == "r0"

    reloaded = await get_user_by_id(db_session, test_user.id)
    assert reloaded.preferences["sidebar_collapsed"] is True
    assert reloaded.preferences["dice_mode"] == "draw_steel"
    assert len(reloaded.preferences["dice_log"]) == MAX_DICE_LOG_ENTRIES


async def test_per_character_phb_style_persistence_and_ownership(
    db_session, test_user, test_premium
):
    u1 = UserContext.from_user(test_user)
    u2 = UserContext.from_user(test_premium)

    c1 = await create_character(
        db_session,
        "Hero One",
        SheetStyle.DND5E_2024,
        u1,
        classes=[CharacterClassEntry(name="Fighter", level=1)],
    )
    c2 = await create_character(
        db_session,
        "Hero Two",
        SheetStyle.DND5E_2024,
        u1,
        classes=[CharacterClassEntry(name="Wizard", level=1)],
    )
    assert c1.phb_style is False
    assert c2.phb_style is False

    # Enable PHB style only on c1
    await set_character_phb_style(db_session, c1.id, True, u1)
    r1 = await get_character(db_session, c1.id, u1)
    r2 = await get_character(db_session, c2.id, u1)
    assert r1.phb_style is True
    assert r2.phb_style is False

    # Another non-admin user cannot mutate c1's PHB preference
    with pytest.raises(CharacterServiceError) as exc_info:
        await set_character_phb_style(db_session, c1.id, False, u2)
    assert exc_info.value.status_code == 403
