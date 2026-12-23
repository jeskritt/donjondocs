"""Unit and integration tests for the Combat Tracker & Encounter Builder."""

from __future__ import annotations

import random
import time
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base
from app.models.combat import CombatEncounter, CombatEncounterGroup
from app.models.user import User
from app.rule_systems import SheetStyle
from app.schemas.combat import (
    ActiveCondition,
    CombatEncounterState,
    Combatant,
    EncounterCreate,
    EncounterGroupCreate,
    EncounterGroupUpdate,
    EncounterUpdate,
    InitiativeGroup,
    Sra2CombatWounds,
)
from app.services.backup_service import BACKUP_VERSION, RestoreMode, create_backup, restore_backup
from app.services.combat_conditions import conditions_for_style, is_sra2_style
from app.services.combat_engine import (
    advance_turn,
    apply_hp_delta,
    apply_sra2_damage,
    build_turn_slots,
    clear_non_keeps,
    copy_keeps_state,
    generate_combatant_names,
    hp_status,
    import_keeps_into,
    is_bloodied,
    move_combatant_to_group,
    reorder_turn_slots,
    roll_initiatives,
    sra2_wound_penalty,
)
from app.services.combat_io import parse_combat_import
from app.services.combat_parser import extract_character_combat_stats, parse_combat_stats
from app.services.combat_service import (
    CombatServiceError,
    create_encounter,
    create_encounter_group,
    delete_encounter,
    delete_encounter_group,
    duplicate_encounter,
    ensure_default_encounter,
    export_adventure_pack,
    export_encounter,
    get_encounter,
    get_encounter_group,
    import_combat_payload,
    list_encounter_groups,
    list_encounters,
    move_and_reorder_encounters,
    update_encounter,
    update_encounter_group,
)
from app.user_context import UserContext
from app.user_roles import UserRole


# ---------------------------------------------------------------------------
# 1. Stat Block Combat Parser (5e-family + SRA2 + ReDoS safety)
# ---------------------------------------------------------------------------

def test_parse_5e_and_a5e_stat_block():
    md = """___
> ## Dire Wolf
> *Large Beast (CR 1)*
> ___
> - **Armor Class** 14 (natural armor)
> - **Hit Points** 37 (5d10 + 10; bloodied 18)
> - **Damage Reduction** 2
> - **Speed** 50 ft.
> ___
> |STR|DEX|CON|INT|WIS|CHA|
> |:---:|:---:|:---:|:---:|:---:|:---:|
> |17 (+3)|15 (+2)|15 (+2)|3 (-4)|12 (+1)|7 (-2)|
> ___
> *Damage Vulnerabilities* fire
> *Damage Resistances* cold, slashing
> *Damage Immunities* poison
> *Condition Immunities* poisoned, charmed
"""
    parsed = parse_combat_stats(md, SheetStyle.A5E)
    assert parsed["name"] == "Dire Wolf"
    assert parsed["ac"] == 14
    assert parsed["hp_max"] == 37
    assert parsed["dr"] == 2
    assert parsed["init_mod"] == 2
    assert parsed["vulnerabilities"] == "fire"
    assert parsed["resistances"] == "cold, slashing"
    assert parsed["immunities"] == "poison"
    assert parsed["condition_immunities"] == "poisoned, charmed"


def test_parse_sra2_stat_block_and_template():
    tmpl_path = Path("app/ui/components/sheet/sra2_stat_block_template.md")
    md = tmpl_path.read_text(encoding="utf-8")
    parsed = parse_combat_stats(md, SheetStyle.SHADOWRUN_ANARCHY_2)
    assert parsed["name"] == "Threat Name"
    assert parsed["init_mod"] == 3
    assert parsed["armor"] == 2
    assert parsed["phys_thresholds"] == [5, 8, 11]
    assert parsed["mental_thresholds"] == [2, 5, 8]
    assert parsed["light_count"] == 2
    assert parsed["serious_count"] == 1

    spirit_md = """### Spirit of Earth *(Summoned Spirit)*
| STR | AGI | WIL | LOG | CHA |
|:---:|:---:|:---:|:---:|:---:|
| 5 | 2 | 3 | 2 | 2 |

**Wound Thresholds:** Physical `7 / 10 / 13` *(Armor 2; immune to mundane weapons)* · Mental `3 / 6 / 9`
**Condition Monitor:** `[ ]` `[ ]` Light · `[ ]` Serious · `[ ]` Incap.
"""
    sp = parse_combat_stats(spirit_md, SheetStyle.SHADOWRUN_ANARCHY_2)
    assert sp["name"] == "Spirit of Earth"
    assert sp["armor"] == 2
    assert sp["phys_thresholds"] == [7, 10, 13]
    assert sp["mental_thresholds"] == [3, 6, 9]
    assert sp["init_mod"] == 2
    assert "mundane weapons" in sp["immunities"]


def test_parse_combat_stats_linear_time_on_adversarial_input():
    adversarial = (">" + "*" * 4000 + " Armor Class " + "*" * 4000 + "\n") * 5
    t0 = time.perf_counter()
    parse_combat_stats(adversarial, SheetStyle.DND5E)
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.25


# ---------------------------------------------------------------------------
# 2. Mixed-Creature Initiative Grouping & Duplicate Names
# ---------------------------------------------------------------------------

def test_hound_masters_and_wolves_mixed_groups_and_duplicate_names():
    """2 Hound Masters + 2 Wolves each grouped into Pack Alpha & Pack Beta with duplicate names."""
    assert generate_combatant_names("Wolf", 2, number_copies=False) == ["Wolf", "Wolf"]
    assert generate_combatant_names("Wolf", 2, number_copies=True) == ["Wolf 1", "Wolf 2"]

    pack_a = InitiativeGroup(id="grp-a", name="Pack Alpha", init_mod=2)
    pack_b = InitiativeGroup(id="grp-b", name="Pack Beta", init_mod=1)

    hm1 = Combatant(id="hm-1", name="Hound Master", init_mod=2, hp_max=32, hp_current=32)
    w1 = Combatant(id="w-1", name="Wolf", init_mod=2, hp_max=11, hp_current=11)
    w2 = Combatant(id="w-2", name="Wolf", init_mod=2, hp_max=11, hp_current=11)

    hm2 = Combatant(id="hm-2", name="Hound Master", init_mod=1, hp_max=32, hp_current=32)
    w3 = Combatant(id="w-3", name="Wolf", init_mod=2, hp_max=11, hp_current=11)
    w4 = Combatant(id="w-4", name="Wolf", init_mod=2, hp_max=11, hp_current=11)

    pc = Combatant(id="pc-1", name="Aria", disposition="friendly", keep=True, init_mod=3, hp_max=40, hp_current=40)

    state = CombatEncounterState(
        init_groups=[pack_a, pack_b],
        combatants=[pc, hm1, w1, w2, hm2, w3, w4],
    )
    # Drag combatants into their two groups.
    for cid in ("hm-1", "w-1", "w-2"):
        state = move_combatant_to_group(state, cid, "grp-a")
    for cid in ("hm-2", "w-3", "w-4"):
        state = move_combatant_to_group(state, cid, "grp-b")

    # Roll initiative deterministically: 1 roll for PC, 1 roll for Pack Alpha, 1 roll for Pack Beta.
    rolled = roll_initiatives(state, reroll_all=True, die_sides=20, rng=random.Random(42))
    slots = build_turn_slots(rolled, include_hidden=False)
    assert len(slots) == 3  # Aria + Pack Alpha + Pack Beta
    group_slots = {s.name: s for s in slots if s.is_group}
    assert len(group_slots["Pack Alpha"].members) == 3
    assert len(group_slots["Pack Beta"].members) == 3
    # Every member in a group shares the group's rolled initiative.
    for m in group_slots["Pack Alpha"].members:
        assert m.initiative == group_slots["Pack Alpha"].initiative


# ---------------------------------------------------------------------------
# 3. Bloodied, HP/Temp/DR/Concentration DC, and SRA2 Wounds
# ---------------------------------------------------------------------------

def test_hp_delta_bloodied_dr_temp_and_concentration():
    wizard = Combatant(
        id="c1",
        name="Wizard",
        hp_max=40,
        hp_current=40,
        hp_temp=5,
        dr=2,
        concentrating=True,
    )
    assert hp_status(wizard) == "healthy"
    assert not is_bloodied(wizard)

    # 27 damage - 2 DR = 25 -> absorbs 5 temp, 20 to HP -> 20/40 (Bloodied!), Conc DC = max(10, 25//2) = 12.
    after_hit, conc_dc = apply_hp_delta(wizard, 27, mode="damage", apply_dr=True)
    assert after_hit.hp_temp == 0
    assert after_hit.hp_current == 20
    assert is_bloodied(after_hit)
    assert hp_status(after_hit) == "bloodied"
    assert conc_dc == 12

    # Half damage (Resistance) of 10 = 5 -> 15/40, Conc DC = max(10, 5//2) = 10.
    after_res, conc_dc2 = apply_hp_delta(after_hit, 10, mode="damage", modifier="half")
    assert after_res.hp_current == 15
    assert conc_dc2 == 10

    # Double damage (Vulnerability) of 10 = 20 -> drops to 0 HP (Down).
    down, _ = apply_hp_delta(after_res, 10, mode="damage", modifier="double")
    assert down.hp_current == 0
    assert hp_status(down) == "down"

    # Heal caps at hp_max.
    healed, dc_none = apply_hp_delta(down, 999, mode="heal")
    assert healed.hp_current == 40
    assert dc_none is None


def test_sra2_damage_thresholds_escalation_and_stim_patch():
    w = Sra2CombatWounds(armor=3, phys_thresholds=[6, 9, 12], mental_thresholds=[3, 6, 9])
    assert sra2_wound_penalty(w) == (0, "")

    # SRA2 p. 68 & p. 72: strict > threshold; DV 6 <= 6 -> no wound
    w, msg = apply_sra2_damage(w, 6, track="physical")
    assert "No wound" in msg
    assert w.light == [False, False]

    # DV 7 > 6 -> Light 1 (Disadv Light until end of next narration)
    w, msg = apply_sra2_damage(w, 7, track="physical")
    assert "Light" in msg
    assert w.light_wound_disadv is True
    assert sra2_wound_penalty(w) == (-1, "Disadv (Light)")

    # DV 9 > 6 (still <= 9) -> Light 2
    w, _ = apply_sra2_damage(w, 9, track="physical")
    assert w.light == [True, True]

    # DV 7 again -> Light full -> escalates to Serious (Disadv Serious)
    w, msg = apply_sra2_damage(w, 7, track="physical")
    assert "Serious" in msg
    assert sra2_wound_penalty(w) == (-2, "Disadv (Serious)")

    # Stim patch suppresses Serious wound Disadvantage (clearing Light disadv -> "Stim")
    w_stim = w.model_copy(update={"stim_patch_active": True, "light_wound_disadv": False})
    assert sra2_wound_penalty(w_stim) == (0, "Stim")

    # DV 7 again -> Serious full -> Incapacitated
    w, msg = apply_sra2_damage(w, 7, track="physical")
    assert w.incapacitated is True
    assert sra2_wound_penalty(w) == (-99, "Incap")


# ---------------------------------------------------------------------------
# 4. Turn Advancement, Hidden Waves, Timed Conditions, Clear & Copy Keeps
# ---------------------------------------------------------------------------

def test_turn_advance_hidden_waves_and_condition_expiry():
    c1 = Combatant(
        id="c1",
        name="Fighter",
        initiative=18,
        visible=True,
        keep=True,
        conditions=[ActiveCondition(name="Poisoned", rounds_remaining=1, tick_on="end")],
    )
    c2 = Combatant(
        id="c2",
        name="Goblin",
        initiative=12,
        visible=True,
        conditions=[ActiveCondition(name="Frightened", rounds_remaining=1, tick_on="start")],
    )
    wave2 = Combatant(id="c3", name="Reinforcement", initiative=25, visible=False)

    st = CombatEncounterState(combatants=[c1, c2, wave2], mode="play")
    # First Next Turn -> enters Fighter (c1); hidden wave2 is skipped.
    st, notices = advance_turn(st, 1)
    assert st.active_slot_id == "c1"
    assert st.round == 1
    assert notices == []

    # Second Next Turn -> leaves Fighter (Poisoned expires at end!), enters Goblin (Frightened expires at start!).
    st, notices = advance_turn(st, 1)
    assert st.active_slot_id == "c2"
    assert "Fighter: Poisoned expired" in notices
    assert "Goblin: Frightened expired" in notices
    assert next(c for c in st.combatants if c.id == "c1").conditions == []
    assert next(c for c in st.combatants if c.id == "c2").conditions == []

    # Third Next Turn -> wraps to Round 2 on Fighter.
    st, _ = advance_turn(st, 1)
    assert st.round == 2
    assert st.active_slot_id == "c1"


def test_clear_non_keeps_and_copy_keeps_and_import_keeps():
    grp_enemy = InitiativeGroup(id="g-e", name="Goblins", initiative=10)
    pc = Combatant(id="pc", name="Hero", disposition="friendly", keep=True, initiative=15)
    npc = Combatant(id="npc", name="Guide", disposition="friendly", keep=True, initiative=12)
    foe = Combatant(id="foe", name="Goblin", disposition="enemy", keep=False, group_id="g-e", initiative=10)

    st = CombatEncounterState(round=4, active_slot_id="pc", init_groups=[grp_enemy], combatants=[pc, npc, foe])

    cleared = clear_non_keeps(st)
    assert [c.name for c in cleared.combatants] == ["Hero", "Guide"]
    assert cleared.init_groups == []
    assert cleared.round == 1
    assert cleared.active_slot_id is None

    copied = copy_keeps_state(st)
    assert [c.name for c in copied.combatants] == ["Hero", "Guide"]
    assert all(c.initiative is None for c in copied.combatants)
    assert copied.combatants[0].id != pc.id

    target = CombatEncounterState(combatants=[Combatant(name="Boss", keep=False)])
    merged, added = import_keeps_into(st, target)
    assert added == 2
    assert [c.name for c in merged.combatants] == ["Boss", "Hero", "Guide"]
    # Re-importing doesn't double up existing keeps.
    _, added_again = import_keeps_into(st, merged)
    assert added_again == 0


def test_play_mode_reorder_four_way_tie_delay_and_ready():
    # 4 slots tied on Init 15 (3 solos + 1 group) with differing init_mods.
    g = InitiativeGroup(id="grp-1", name="Pack Alpha", initiative=15, init_mod=1)
    a = Combatant(id="c-a", name="Alpha", initiative=15, init_mod=4)
    b = Combatant(id="c-b", name="Bravo", initiative=15, init_mod=2)
    d = Combatant(id="c-d", name="Delta", initiative=15, init_mod=-1)
    wolf = Combatant(id="c-w", name="Wolf", group_id="grp-1", initiative=15, init_mod=2)
    fast = Combatant(id="c-f", name="Fast", initiative=20, init_mod=3)
    slow = Combatant(id="c-s", name="Slow", initiative=8, init_mod=0)

    state = CombatEncounterState(init_groups=[g], combatants=[a, b, d, wolf, fast, slow])
    # Default tie order breaks by init_mod DESC: Fast(20), Alpha(15,+4), Bravo(15,+2), Pack Alpha(15,+1), Delta(15,-1), Slow(8)
    slots = build_turn_slots(state)
    assert [s.slot_id for s in slots] == ["c-f", "c-a", "c-b", "grp-1", "c-d", "c-s"]

    # 1. Reorder inside 4-way tie: move Delta (init_mod -1!) to top of the Init 15 tie cluster!
    state, msg = reorder_turn_slots(state, ["c-f", "c-d", "c-a", "c-b", "grp-1", "c-s"], "c-d")
    assert "tie order updated" in msg
    slots = build_turn_slots(state)
    assert [s.slot_id for s in slots] == ["c-f", "c-d", "c-a", "c-b", "grp-1", "c-s"]
    # All 4 stay at Init 15 with strictly descending integer tie-breakers (4, 3, 2, 1).
    tied = [s for s in slots if s.initiative == 15]
    assert [s.tie_breaker for s in tied] == [4, 3, 2, 1]

    # 2. Move Pack Alpha above Alpha inside the same 4-way tie -> persists exact group-vs-solo order.
    state, msg = reorder_turn_slots(state, ["c-f", "c-d", "grp-1", "c-a", "c-b", "c-s"], "grp-1")
    slots = build_turn_slots(state)
    assert [s.slot_id for s in slots] == ["c-f", "c-d", "grp-1", "c-a", "c-b", "c-s"]
    assert [s.tie_breaker for s in slots if s.initiative == 15] == [4, 3, 2, 1]

    # 3. Delay (drag down across initiatives): Fast (20) dragged below Delta (15) -> adopts 15 after Delta.
    state, msg = reorder_turn_slots(state, ["c-d", "c-f", "grp-1", "c-a", "c-b", "c-s"], "c-f")
    assert "20 → 15" in msg
    slots = build_turn_slots(state)
    assert [s.slot_id for s in slots] == ["c-d", "c-f", "grp-1", "c-a", "c-b", "c-s"]
    assert next(s for s in slots if s.slot_id == "c-f").initiative == 15

    # 4. Ready (drag up across initiatives): Slow (8) dragged to very top above Delta (15) -> adopts 15 before Delta.
    state, msg = reorder_turn_slots(state, ["c-s", "c-d", "c-f", "grp-1", "c-a", "c-b"], "c-s")
    assert "8 → 15" in msg
    slots = build_turn_slots(state)
    assert [s.slot_id for s in slots] == ["c-s", "c-d", "c-f", "grp-1", "c-a", "c-b"]
    assert [s.tie_breaker for s in slots] == [6, 5, 4, 3, 2, 1]

    # 5. Roll All resets tie_breakers back to 0 cleanly.
    rerolled = roll_initiatives(state, reroll_all=True, rng=random.Random(7))
    assert all(c.tie_breaker == 0 for c in rerolled.combatants)
    assert all(grp.tie_breaker == 0 for grp in rerolled.init_groups)


@pytest.mark.asyncio
async def test_extract_character_combat_stats_5e_and_sra2(db_session):
    from app.schemas.char_sheet_specific import CharacterClassEntry
    from app.security import hash_password
    from app.services.character_service import create_character, update_character

    u = User(
        id="pc-extract-u1",
        username="pc_extract_gm",
        email="pc_extract@example.com",
        hashed_password=hash_password("Pass123!"),
        role=UserRole.STANDARD,
    )
    db_session.add(u)
    await db_session.commit()
    u_ctx = UserContext.from_user(u)

    # 1. 5e character with custom HP, Temp HP, DEX, and resistance.
    rec_5e = await create_character(
        db_session,
        "Torak Hero",
        SheetStyle.DND5E,
        u,
        classes=[CharacterClassEntry(name="Fighter", level=3)],
    )
    rec_5e = await update_character(
        db_session,
        rec_5e.id,
        {
            "hp_max": 32,
            "hp_current": 25,
            "hp_temp": 5,
            "dex_score": {"base": 16, "racial": 0, "level": 0, "misc": 0},
            "resistances": "fire, poison",
        },
        u_ctx,
    )
    stats_5e = extract_character_combat_stats(rec_5e)
    assert stats_5e["name"] == "Torak Hero"
    assert stats_5e["hp_max"] == 32
    assert stats_5e["hp_current"] == 25
    assert stats_5e["hp_temp"] == 5
    assert stats_5e["init_mod"] == 3
    assert stats_5e["ac"] >= 13
    assert "fire" in stats_5e["resistances"]

    # 2. Shadowrun: Anarchy 2.0 character with main armor, thresholds, and checked wound.
    rec_sra2 = await create_character(
        db_session,
        "Kestrel",
        SheetStyle.SHADOWRUN_ANARCHY_2,
        u,
    )
    rec_sra2 = await update_character(
        db_session,
        rec_sra2.id,
        {
            "strength": 4,
            "agility": 5,
            "willpower": 3,
            "armor": [{"name": "Armor Jacket", "rating": 3, "slot": "main"}],
            "wounds": {"light": [True, False], "serious": [False], "incapacitated": False, "stim_patch_active": True},
        },
        u_ctx,
    )
    stats_sra2 = extract_character_combat_stats(rec_sra2)
    assert stats_sra2["name"] == "Kestrel"
    assert stats_sra2["init_mod"] == 5
    assert stats_sra2["armor"] == 3
    assert stats_sra2["phys_thresholds"] == [7, 10, 13]  # STR 4 + Armor 3 = 7 / 10 / 13
    assert stats_sra2["mental_thresholds"] == [3, 6, 9]  # WIL 3 = 3 / 6 / 9
    assert stats_sra2["light"] == [True, False]
    assert stats_sra2["stim_patch_active"] is True


def test_example_hound_master_adventure_pack_validates():
    import json

    pack_path = Path(__file__).resolve().parent.parent / "examples" / "Hound_Master_Ambush.adventure.json"
    envelope = json.loads(pack_path.read_text(encoding="utf-8"))
    kind, group_name, entries = parse_combat_import(envelope)
    assert kind == "adventure_pack"
    assert group_name == "Woodland Patrol (Example)"
    assert len(entries) == 2
    ambush_name, _style, ambush_state = entries[0]
    assert "2 Hound Masters + 4 Wolves" in ambush_name
    assert len(ambush_state.init_groups) == 2
    # 2 Keep PCs + 2 Hound Masters + 4 Wolves + 1 Hidden Wave 2 Dire Wolf = 9 combatants.
    assert len(ambush_state.combatants) == 9
    assert sum(1 for c in ambush_state.combatants if c.keep) == 2
    assert sum(1 for c in ambush_state.combatants if not c.visible) == 1
    assert sum(1 for c in ambush_state.combatants if c.name == "Wolf") == 4


def test_system_aware_conditions_lists():
    assert "Rattled" in conditions_for_style(SheetStyle.A5E)
    assert "Rattled" not in conditions_for_style(SheetStyle.DND5E)
    assert "Glitching / Hacked" in conditions_for_style(SheetStyle.GENEFUNK)
    assert "Suppressed" in conditions_for_style(SheetStyle.SHADOWRUN_ANARCHY_2)
    assert is_sra2_style(SheetStyle.SHADOWRUN_ANARCHY_2)
    assert not is_sra2_style(SheetStyle.DND5E)


# ---------------------------------------------------------------------------
# 5. Async Service CRUD, RBAC & Backup v4 Round-Trip
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_combat_service_crud_rbac_and_backup_v4(db_session):
    gm = User(
        id="gm-1",
        username="gm_one",
        email="gm1@example.com",
        hashed_password="$argon2id$v=19$m=65536,t=3,p=4$fake$fake",
        role=UserRole.STANDARD,
    )
    other = User(
        id="gm-2",
        username="gm_two",
        email="gm2@example.com",
        hashed_password="$argon2id$v=19$m=65536,t=3,p=4$fake$fake",
        role=UserRole.STANDARD,
    )
    admin = User(
        id="admin-1",
        username="boss_admin",
        email="admin@example.com",
        hashed_password="$argon2id$v=19$m=65536,t=3,p=4$fake$fake",
        role=UserRole.ADMIN,
    )
    db_session.add_all([gm, other, admin])
    await db_session.commit()

    gm_ctx = UserContext.from_user(gm)
    other_ctx = UserContext.from_user(other)
    admin_ctx = UserContext.from_user(admin)

    default_enc = await ensure_default_encounter(db_session, gm_ctx)
    assert default_enc.name == "Active Combat"

    # Update with 1 Keep PC + 1 Enemy.
    st = CombatEncounterState(
        combatants=[
            Combatant(name="Paladin", disposition="friendly", keep=True, hp_max=50, hp_current=50),
            Combatant(name="Orc", disposition="enemy", keep=False, hp_max=15, hp_current=15),
        ]
    )
    updated = await update_encounter(
        db_session,
        default_enc.id,
        gm_ctx,
        EncounterUpdate(name="Bridge Fight", state_data=st),
    )
    assert updated.name == "Bridge Fight"

    # Non-owner gets 403; Admin succeeds.
    with pytest.raises(CombatServiceError) as exc_info:
        await get_encounter(db_session, updated.id, other_ctx)
    assert exc_info.value.status_code == 403
    assert (await get_encounter(db_session, updated.id, admin_ctx)).id == updated.id

    # Copy Keeps Only produces a fresh encounter with only the Keep PC.
    party_enc = await duplicate_encounter(db_session, updated.id, gm_ctx, keeps_only=True, new_name="Boss Room")
    party_st = CombatEncounterState.model_validate(party_enc.state_data)
    assert [c.name for c in party_st.combatants] == ["Paladin"]
    assert len(await list_encounters(db_session, gm_ctx)) == 2

    # Backup v5 round-trip (including Adventure Groups + Encounters) into a fresh DB engine.
    adv = await create_encounter_group(db_session, gm_ctx, EncounterGroupCreate(name="Death House"))
    await update_encounter(db_session, updated.id, gm_ctx, EncounterUpdate(group_id=adv.id))
    await update_encounter_group(db_session, adv.id, gm_ctx, EncounterGroupUpdate(name="Curse of Strahd"))
    assert (await get_encounter_group(db_session, adv.id, gm_ctx)).name == "Curse of Strahd"
    with pytest.raises(CombatServiceError) as grp_err:
        await get_encounter_group(db_session, adv.id, other_ctx)
    assert grp_err.value.status_code == 403

    # Export single encounter & Adventure Pack, then re-import for another GM cleanly.
    single_export = await export_encounter(db_session, updated.id, gm_ctx)
    assert single_export["kind"] == "encounter"
    pack_export = await export_adventure_pack(db_session, adv.id, gm_ctx)
    assert pack_export["kind"] == "adventure_pack"
    assert pack_export["group_name"] == "Curse of Strahd"
    assert len(pack_export["encounters"]) == 1

    imp_grp, imp_rows = await import_combat_payload(db_session, other_ctx, pack_export)
    assert imp_grp is not None and imp_grp.name == "Curse of Strahd"
    assert len(imp_rows) == 1 and imp_rows[0].group_id == imp_grp.id

    # Move & reorder encounters between groups and Ungrouped.
    second_enc = await create_encounter(
        db_session, gm_ctx, EncounterCreate(name="Cellar", group_id=adv.id)
    )
    await move_and_reorder_encounters(db_session, gm_ctx, second_enc.id, adv.id, [second_enc.id, updated.id])
    gm_encs = await list_encounters(db_session, gm_ctx)
    adv_encs = [e for e in gm_encs if e.group_id == adv.id]
    assert [e.id for e in adv_encs] == [second_enc.id, updated.id]

    envelope = await create_backup(db_session)
    assert envelope.backup_version == BACKUP_VERSION
    assert BACKUP_VERSION >= 5
    assert len(envelope.combat_encounter_groups) == 2
    assert len(envelope.combat_encounters) == 4

    target_engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with target_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(target_engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with factory() as target_db:
            report = await restore_backup(target_db, envelope, mode=RestoreMode.MERGE)
            assert report.combat_encounter_groups_inserted == 2
            assert report.combat_encounters_inserted == 4
            restored_grp = await target_db.get(CombatEncounterGroup, adv.id)
            assert restored_grp is not None and restored_grp.name == "Curse of Strahd"
            restored = await target_db.get(CombatEncounter, updated.id)
            assert restored is not None
            assert restored.name == "Bridge Fight"
            assert restored.group_id == adv.id
    finally:
        await target_engine.dispose()

    # Delete group without cascade -> ungroups encounters safely.
    await delete_encounter_group(db_session, adv.id, gm_ctx, delete_encounters=False)
    assert len(await list_encounter_groups(db_session, gm_ctx)) == 0
    assert (await get_encounter(db_session, updated.id, gm_ctx)).group_id is None

    await delete_encounter(db_session, party_enc.id, gm_ctx)
    await delete_encounter(db_session, second_enc.id, gm_ctx)
    assert len(await list_encounters(db_session, gm_ctx)) == 1
