"""Unit tests for Shadowrun: Anarchy 2.0 Narrative Combat Tracker & Initiative Enhancement Amp integration."""

from __future__ import annotations

import json
from pathlib import Path

from app.builders import get_builder
from app.rule_systems import SheetStyle
from app.schemas.combat import (
    CombatEncounterState,
    Combatant,
    InitiativeGroup,
    Sra2CombatWounds,
    Sra2EncounterState,
)
from app.schemas.registry import parse_character
from app.schemas.shadowrun_anarchy import AmpEffect, AmpType, AnarchyCharacter, ShadowAmp
from app.services.combat_engine import (
    adjust_sra2_edge,
    adjust_sra2_planning_pool,
    advance_sra2_narration,
    apply_sra2_damage,
    build_sra2_narration_slots,
    buy_sra2_extra_action,
    reorder_sra2_narration_slots,
    reset_sra2_encounter,
    skip_sra2_narration,
    sort_sra2_narration_slots,
    spend_sra2_action,
    spotlight_sra2_slot,
    sra2_actions_remaining,
    sra2_base_actions,
    sra2_can_buy_extra_action,
    sra2_effective_init_tier,
    sra2_morale_warning,
    sra2_scene_edge_bonus,
    sra2_wound_status,
    start_sra2_new_turn,
    start_sra2_scene_edge,
    toggle_sra2_wound_box,
)
from app.services.combat_parser import parse_combat_stats


def _make_sra2_encounter() -> CombatEncounterState:
    return CombatEncounterState(
        mode="play",
        round=1,
        combatants=[
            Combatant(
                id="pc-wired",
                name="Wild Jane",
                disposition="friendly",
                keep=True,
                sra2=Sra2CombatWounds(
                    archetype="pc",
                    armor=3,
                    phys_thresholds=[6, 9, 12],
                    mental_thresholds=[2, 5, 8],
                    init_tier=2,
                    init_realm="all",
                    edge_current=3,
                    edge_base=3,
                ),
            ),
            Combatant(
                id="pc-decker",
                name="Kestrel",
                disposition="friendly",
                keep=True,
                sra2=Sra2CombatWounds(
                    archetype="pc",
                    armor=3,
                    phys_thresholds=[6, 9, 12],
                    mental_thresholds=[2, 5, 8],
                    init_tier=2,
                    init_realm="vr",
                    init_realm_active=False,
                    edge_current=3,
                    edge_base=3,
                ),
            ),
            Combatant(
                id="npc-g1",
                name="Ganger 1",
                disposition="enemy",
                group_id="grp-gangers",
                sra2=Sra2CombatWounds(
                    archetype="regular_npc",
                    armor=1,
                    phys_thresholds=[4, 7, 10],
                    mental_thresholds=[2, 5, 8],
                    init_tier=1,
                    fighting_spirit="low",
                ),
            ),
            Combatant(
                id="npc-g2",
                name="Ganger 2",
                disposition="enemy",
                group_id="grp-gangers",
                sra2=Sra2CombatWounds(
                    archetype="regular_npc",
                    armor=1,
                    phys_thresholds=[4, 7, 10],
                    mental_thresholds=[2, 5, 8],
                    init_tier=0,
                    fighting_spirit="high",
                ),
            ),
        ],
        init_groups=[InitiativeGroup(id="grp-gangers", name="Ganger Pack")],
        sra2=Sra2EncounterState(planning_pool=4, planning_pool_start=4),
    )


def test_sra2_builder_init_enhancement_non_stacking_and_kestrel_example():
    # Kestrel (SRA2).json has Cyberjack MCT Decker-Pro -> auto-detected Tier 2 VR
    kestrel_path = Path(__file__).resolve().parents[1] / "examples" / "Kestrel (SRA2).json"
    env = json.loads(kestrel_path.read_text(encoding="utf-8"))
    parsed = parse_character(SheetStyle(env["style"]), env["character_data"])
    vd = get_builder(parsed).build()
    assert vd["initiative_enhancement"]["tier"] == 2
    assert vd["initiative_enhancement"]["realm"] == "vr"
    assert vd["initiative_enhancement"]["actions_per_narration"] == 2
    assert vd["initiative_enhancement"]["scene_edge_bonus"] == 1
    assert vd["initiative_enhancement"]["unlimited_edge_actions"] is True

    # Multiple initiative enhancement amps do NOT stack: highest tier wins (p. 61)
    runner = AnarchyCharacter(
        name="Chrome Sam",
        shadow_amps=[
            ShadowAmp(
                name="Reflexes Boost",
                amp_type=AmpType.ADEPT_POWER,
                rating=3,
                effects=[AmpEffect(kind="initiative_enhancement", target="all", value=1)],
            ),
            ShadowAmp(
                name="Wired Reflexes Max",
                amp_type=AmpType.CYBERWARE,
                rating=8,
                essence_cost=1.0,
                effects=[AmpEffect(kind="initiative_enhancement", target="all", value=3)],
            ),
        ],
    )
    vd_runner = get_builder(runner).build()
    assert vd_runner["initiative_enhancement"]["tier"] == 3
    assert vd_runner["initiative_enhancement"]["scene_edge_bonus"] == 2
    assert vd_runner["initiative_enhancement"]["actions_per_narration"] == 2


def test_sra2_strict_thresholds_and_light_wound_disadvantage_lifecycle():
    st = _make_sra2_encounter()
    # Spotlight Wild Jane first
    st, _ = spotlight_sra2_slot(st, "pc-wired")

    # Kestrel (NOT currently narrating) takes DV 6 -> <= 6 -> No wound (p. 68 & p. 72!)
    kestrel = next(c for c in st.combatants if c.id == "pc-decker")
    w0, msg0 = apply_sra2_damage(kestrel.sra2, 6, track="physical", is_active_narration=False)
    assert "No wound" in msg0
    assert w0.light_wound_disadv is False

    # Kestrel takes DV 7 (> 6, <= 9) -> 1 Light wound + Disadvantage until end of next narration
    w1, msg1 = apply_sra2_damage(w0, 7, track="physical", is_active_narration=False)
    assert "Light wound" in msg1
    assert w1.light_wound_disadv is True
    assert w1.light_wound_taken_this_narration is False
    st.combatants = [c.model_copy(update={"sra2": w1}) if c.id == "pc-decker" else c for c in st.combatants]
    assert sra2_wound_status(w1)["label"] == "DISADV (Light)"

    # Advance to Kestrel's narration: Disadvantage STILL active during their narration
    st, _ = advance_sra2_narration(st)
    assert st.active_slot_id == "pc-decker"
    kestrel = next(c for c in st.combatants if c.id == "pc-decker")
    assert kestrel.sra2.light_wound_disadv is True

    # Finish Kestrel's narration -> Light wound Disadvantage auto-clears!
    st, notices = advance_sra2_narration(st)
    assert any("Light wound Disadvantage cleared" in n for n in notices)
    kestrel = next(c for c in st.combatants if c.id == "pc-decker")
    assert kestrel.sra2.light_wound_disadv is False

    # Now test taking a Light wound *during* own active narration (e.g. Close Combat riposte):
    # Disadvantage must persist through their *next* narration (p. 67)!
    st, _ = start_sra2_new_turn(st, spotlight_first=True)
    assert st.active_slot_id == "pc-wired"
    st = toggle_sra2_wound_box(st, "pc-wired", "light", 0)
    jane = next(c for c in st.combatants if c.id == "pc-wired")
    assert jane.sra2.light_wound_disadv is True
    assert jane.sra2.light_wound_taken_this_narration is True

    # End Wild Jane's current narration -> Disadvantage stays True, flag resets to False
    st, _ = advance_sra2_narration(st)
    jane = next(c for c in st.combatants if c.id == "pc-wired")
    assert jane.sra2.light_wound_disadv is True
    assert jane.sra2.light_wound_taken_this_narration is False

    # Next turn, Wild Jane narrates again and finishes -> NOW Light Disadvantage clears!
    st, _ = start_sra2_new_turn(st, spotlight_first=True)
    assert st.active_slot_id == "pc-wired"
    st, notices = advance_sra2_narration(st)
    assert any("Wild Jane: Light wound Disadvantage cleared" in n for n in notices)
    jane = next(c for c in st.combatants if c.id == "pc-wired")
    assert jane.sra2.light_wound_disadv is False

    # Worsening Wounds optional rule (p. 69): Light wound stays Disadv while checked; Stim suppresses Light only, not Serious
    w_light = Sra2CombatWounds(light=[True, False], serious=[False], light_wound_disadv=False)
    assert sra2_wound_status(w_light, worsening_wounds=True)["label"] == "DISADV (Light)"
    assert sra2_wound_status(w_light.model_copy(update={"stim_patch_active": True}), worsening_wounds=True)["label"] == "Stim"
    w_ser = Sra2CombatWounds(light=[False, False], serious=[True], stim_patch_active=True)
    assert sra2_wound_status(w_ser, worsening_wounds=True)["label"] == "DISADV (Serious)"


def test_sra2_early_close_combat_actions_edge_interrupts_and_skip():
    st = _make_sra2_encounter()
    # Kestrel has VR amp currently INACTIVE -> effective tier 0 -> 1 base action, max 1 Edge extra action/turn
    kestrel = next(c for c in st.combatants if c.id == "pc-decker")
    assert sra2_effective_init_tier(kestrel.sra2) == 0
    assert sra2_base_actions(kestrel.sra2) == 1

    # Ganger Pack goes first; attacks Kestrel in Close Combat -> Kestrel spends their 1 action early to riposte!
    st, _ = spotlight_sra2_slot(st, "grp-gangers")
    st, msg = spend_sra2_action(st, "pc-decker", delta=1)
    assert "early" in msg.lower()
    assert "Defend Only" in msg
    kestrel = next(c for c in st.combatants if c.id == "pc-decker")
    assert sra2_actions_remaining(kestrel.sra2) == 0

    # When spotlight reaches Kestrel, GM gets explicit "0 Actions left (spent early)" alert
    st, notices = spotlight_sra2_slot(st, "pc-decker")
    assert any("0 Actions left" in n for n in notices)

    # Kestrel can skip their narration cleanly (marking done and clearing any Light wound Disadv)
    st, _ = skip_sra2_narration(st, "pc-decker")
    kestrel = next(c for c in st.combatants if c.id == "pc-decker")
    assert kestrel.sra2.narration_done is True

    # Edge extra action cap: Kestrel (eff tier 0) can buy 1 extra action via Edge, NOT a 2nd in same turn
    st, notices = buy_sra2_extra_action(st, "pc-decker")
    assert any("+1 Extra Action" in n for n in notices)
    kestrel = next(c for c in st.combatants if c.id == "pc-decker")
    assert kestrel.sra2.edge_current == 2
    ok_2nd, reason_2nd = sra2_can_buy_extra_action(kestrel.sra2)
    assert ok_2nd is False
    assert "Max 1 Edge" in reason_2nd

    # Wild Jane (Init Tier 2) has 2 base actions + unlimited Edge extra actions + +1 Scene Edge
    jane = next(c for c in st.combatants if c.id == "pc-wired")
    assert sra2_base_actions(jane.sra2) == 2
    assert sra2_scene_edge_bonus(jane.sra2) == 1
    st, scene_notices = start_sra2_scene_edge(st)
    assert any("Wild Jane (+1 Edge)" in n for n in scene_notices)
    jane = next(c for c in st.combatants if c.id == "pc-wired")
    assert jane.sra2.edge_current == 4
    st, _ = buy_sra2_extra_action(st, "pc-wired")
    st, _ = buy_sra2_extra_action(st, "pc-wired")
    jane = next(c for c in st.combatants if c.id == "pc-wired")
    assert jane.sra2.edge_extra_actions_this_turn == 2
    assert jane.sra2.edge_current == 2

    # Regular NPC with Tier 1 Init Amp gets 1 bonus action per combat (no Edge; p. 81)
    st, g_notices = buy_sra2_extra_action(st, "npc-g1")
    assert any("1/combat" in n for n in g_notices)
    g1 = next(c for c in st.combatants if c.id == "npc-g1")
    assert g1.sra2.npc_bonus_action_used is True
    ok_g2, _ = sra2_can_buy_extra_action(g1.sra2)
    assert ok_g2 is False


def test_sra2_narrative_order_sorting_threat_pool_and_morale():
    st = _make_sra2_encounter()
    st.sra2.use_threat_pool = True
    st.sra2.planning_pool = 2
    st.sra2.planning_pool_start = 2

    # Quick sort: Threats First puts Ganger Pack at #1
    st, _ = sort_sra2_narration_slots(st, mode="threats_first")
    slots = build_sra2_narration_slots(st)
    assert [s.slot_id for s in slots] == ["grp-gangers", "pc-wired", "pc-decker"]

    # Quick sort: Enhanced First puts Wild Jane (T2) -> Ganger Pack (max T1) -> Kestrel (T0 inactive VR)
    st, _ = sort_sra2_narration_slots(st, mode="enhanced_first")
    slots = build_sra2_narration_slots(st)
    assert [s.slot_id for s in slots] == ["pc-wired", "grp-gangers", "pc-decker"]

    # Drag-and-drop reorder persists exact order
    st = reorder_sra2_narration_slots(st, ["pc-decker", "pc-wired", "grp-gangers"])
    slots = build_sra2_narration_slots(st)
    assert [s.slot_id for s in slots] == ["pc-decker", "pc-wired", "grp-gangers"]

    # Threat Pool increments on PC Edge spend & Planning Pool spend & New Turn -> Disaster when > start (2)
    st, _ = adjust_sra2_edge(st, "pc-wired", -1)  # Threat -> 1
    assert st.sra2.threat_pool == 1
    st, _ = adjust_sra2_planning_pool(st, -1)  # Threat -> 2
    assert st.sra2.threat_pool == 2
    st, turn_notices = start_sra2_new_turn(st)  # Threat -> 3 (> 2 -> DISASTER!)
    assert st.sra2.threat_pool == 3
    assert any("DISASTER" in n for n in turn_notices)

    # Fighting Spirit morale: Ganger 1 (Low) triggers on 1st Light wound; Ganger 2 (High) triggers when 1/2 allies down
    g1 = next(c for c in st.combatants if c.id == "npc-g1")
    g2 = next(c for c in st.combatants if c.id == "npc-g2")
    assert sra2_morale_warning(g1, st) is None
    assert sra2_morale_warning(g2, st) is None
    st = toggle_sra2_wound_box(st, "npc-g1", "light", 0)
    g1 = next(c for c in st.combatants if c.id == "npc-g1")
    assert "Low Fighting Spirit" in (sra2_morale_warning(g1, st) or "")
    st = toggle_sra2_wound_box(st, "npc-g1", "incap")
    g2 = next(c for c in st.combatants if c.id == "npc-g2")
    assert "High Fighting Spirit" in (sra2_morale_warning(g2, st) or "")

    # Reset clears turn state cleanly
    st = reset_sra2_encounter(st)
    assert st.round == 1
    assert st.active_slot_id is None
    assert st.sra2.threat_pool == 0

    # Parser checks Fighting Spirit & Prime NPC detection
    prime_md = """### Red Samurai Captain *(Prime NPC)*
| STR | AGI | WIL | LOG | CHA |
|:---:|:---:|:---:|:---:|:---:|
| 4 | 4 | 4 | 3 | 3 |

**Wound Thresholds:** Physical `8 / 11 / 14` *(Full Body Armor 4)* · Mental `4 / 7 / 10`
**Fighting Spirit:** Extreme
**Shadow Amps:** Wired Reflexes (+1 Edge per action scene, +1 action per narration)
"""
    parsed = parse_combat_stats(prime_md, SheetStyle.SHADOWRUN_ANARCHY_2)
    assert parsed["archetype"] == "prime_npc"
    assert parsed["fighting_spirit"] == "extreme"
    assert parsed["init_tier"] == 2


def test_example_tacoma_docks_sra2_adventure_pack_validates():
    from app.services.combat_io import parse_combat_import

    pack_path = Path(__file__).resolve().parents[1] / "examples" / "Tacoma_Docks_Extraction.sra2.adventure.json"
    raw = json.loads(pack_path.read_text(encoding="utf-8"))
    kind, group_name, encounters = parse_combat_import(raw)
    assert kind == "adventure_pack"
    assert "Tacoma Docks" in (group_name or "")
    assert len(encounters) == 1
    _enc_name, enc_style, st = encounters[0]
    assert enc_style == SheetStyle.SHADOWRUN_ANARCHY_2.value
    assert st.sra2.planning_pool == 6
    slots = build_sra2_narration_slots(st, include_hidden=False)
    assert len(slots) == 5  # 4 solo + 1 group; Roto-Drone hidden in Waves
    assert any(not c.visible for c in st.combatants)
    lightning = next(c for c in st.combatants if c.name == "Lightning")
    assert sra2_actions_remaining(lightning.sra2) == 0
    assert sra2_wound_status(lightning.sra2)["label"] == "DISADV (Light)"
    dock_guard = next(c for c in st.combatants if c.name == "Dock Guard")
    assert "Low Fighting Spirit" in (sra2_morale_warning(dock_guard, st) or "")
