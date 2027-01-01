"""Unit tests for the 5e Monster Forge (Forge of Foes math, weapon scaling, powers, spellcasting, templates, Bestiary Ability Extractor, Markdown round-trip, and Creature IO v3)."""

from __future__ import annotations

import pytest

from app.schemas.creature import CreatureCreate
from app.schemas.monster_forge import MonsterBlueprint, MonsterFeature, SaveActionSpec
from app.services.combat_parser import parse_combat_stats
from app.services.creature_io import EXPORT_VERSION, migrate_creature_data
from app.services.creature_parser import parse_stat_block
from app.services.monster_forge_data import (
    CR_ORDER,
    CREATURE_TYPE_TEMPLATES,
    FORGE_OF_FOES_CR_TABLE,
    FORGE_POWER_CATALOG,
    GENERAL_USE_STARTERS,
)
from app.services.monster_forge_engine import (
    accept_effective_cr,
    add_default_lair_kit,
    add_default_legendary_kit,
    add_forge_power,
    apply_caster_starter_pack,
    apply_creature_type_template,
    apply_system_template,
    apply_tactical_role,
    build_default_blueprint,
    clear_lair_actions,
    clear_legendary_actions,
    compute_hit_dice_formula,
    compute_spell_slots,
    detect_searched_element,
    equip_catalog_armor,
    evaluate_monster_budget,
    evaluate_power_budget,
    format_encounter_context,
    get_cr_benchmark,
    has_custom_dials,
    is_five_e_forgeable_markdown,
    matches_bestiary_ability_query,
    matches_fof_power_query,
    recalculate_blueprint,
    remove_system_template,
    render_blueprint_to_markdown,
    reset_difficulty_dials,
    resolve_attack_stats,
    resolve_power_text,
    resolve_save_action_text,
    seed_blueprint_from_markdown,
    step_cr,
    sync_abilities_to_cr_and_role,
    weapon_row_to_attack,
)
from app.services.monster_forge_library import (
    ExtractedBestiaryAbility,
    adapt_bestiary_ability_for_monster,
    extract_abilities_from_stat_block,
    extract_canonical_creature_type,
    filter_and_sort_bestiary_abilities,
    parse_bestiary_cr_float,
    reskin_monster_text,
)


def test_forge_of_foes_cr_table_completeness_and_anchor_rows():
    assert len(CR_ORDER) == 34
    assert CR_ORDER[0] == "0"
    assert CR_ORDER[-1] == "30"
    # Verify exact Forge of Foes p. 6 benchmarks
    assert FORGE_OF_FOES_CR_TABLE["0"].hp == 3
    assert FORGE_OF_FOES_CR_TABLE["1/2"].hp == 22
    assert FORGE_OF_FOES_CR_TABLE["3"].ac_dc == 13
    assert FORGE_OF_FOES_CR_TABLE["3"].hp == 65
    assert FORGE_OF_FOES_CR_TABLE["3"].dpr == 23
    assert FORGE_OF_FOES_CR_TABLE["5"].hp == 95
    assert FORGE_OF_FOES_CR_TABLE["15"].hp == 210
    assert FORGE_OF_FOES_CR_TABLE["20"].hp == 300
    assert FORGE_OF_FOES_CR_TABLE["30"].hp == 666
    assert FORGE_OF_FOES_CR_TABLE["30"].dpr == 312
    assert step_cr("1/2", 1) == "1"
    assert step_cr("1", -1) == "1/2"
    assert step_cr("0", -1) == "0"
    assert step_cr("30", 1) == "30"


def test_cr_scaling_and_tactical_roles():
    bp = build_default_blueprint("soldier")
    assert bp.cr == "1/2"
    assert bp.hp == 22

    # Bump CR to 5 -> auto-scales AC, HP, Hit Dice, attacks
    bp.cr = "5"
    recalculate_blueprint(bp)
    assert bp.ac == 15
    assert bp.hp == 95
    assert "d8" in bp.hp_formula

    # Apply Bruiser role -> AC -2, DPR +25%, STR/CON-focused ability profile
    apply_tactical_role(bp, "bruiser")
    assert bp.ac == 13
    assert bp.primary_ability == "str"
    assert bp.str_score > bp.cha_score
    budget = evaluate_monster_budget(bp)
    assert budget.dpr.actual > get_cr_benchmark("5").dpr

    # Switch to Controller -> INT/WIS-focused ability profile & saves
    apply_tactical_role(bp, "controller")
    assert bp.primary_ability == "int"
    assert bp.int_score > bp.str_score
    assert "int" in bp.proficient_saves and "wis" in bp.proficient_saves

    # Switch to Leader -> CHA/WIS-focused ability profile
    apply_tactical_role(bp, "leader")
    assert bp.primary_ability == "cha"
    assert bp.cha_score > bp.int_score

    # Switch to Defender -> AC +3, HP +30%, Atk -2, CON/STR-focused
    apply_tactical_role(bp, "defender")
    assert bp.ac == 18
    assert bp.hp > 115
    assert bp.con_score >= bp.str_score

    # Switch to Skirmisher -> speed +20 ft, AC -2, DEX-focused
    base_walk = bp.speeds.walk
    apply_tactical_role(bp, "skirmisher")
    assert bp.speeds.walk == base_walk + 20
    assert bp.ac == 13
    assert bp.primary_ability == "dex"
    assert bp.dex_score > bp.str_score

    # Built-in Forge of Foes starters never false-alarm red out of the box
    for starter_key in ("minion", "soldier", "brute", "specialist", "myrmidon", "sentinel", "champion"):
        st_rep = evaluate_monster_budget(build_default_blueprint(starter_key))
        assert st_rep.summary_color in ("green", "amber"), f"{starter_key} unexpectedly flagged {st_rep.summary_tag}"

    # Budget warning badge flips to red when tuned clearly off target
    bp_warn = build_default_blueprint("soldier")
    bp_warn.cr = "5"
    recalculate_blueprint(bp_warn)
    assert evaluate_monster_budget(bp_warn).summary_color == "green"
    bp_warn.hp_dial_pct = 200
    bp_warn.dmg_dial_pct = 180
    recalculate_blueprint(bp_warn)
    warn_report = evaluate_monster_budget(bp_warn)
    assert warn_report.summary_color == "red"
    assert "Tunes like CR" in warn_report.summary_tag

    # Extreme single-stat override (e.g. +5 AC) also flags red Off Target
    bp_ac = build_default_blueprint("soldier")
    bp_ac.cr = "5"
    bp_ac.ac_offset = 5
    recalculate_blueprint(bp_ac)
    ac_report = evaluate_monster_budget(bp_ac)
    assert ac_report.ac.status == "extreme_high"
    assert ac_report.summary_color == "red"

    # Hit dice formula scales by creature size
    _, tiny_hd = compute_hit_dice_formula(20, "Tiny", 0)
    _, huge_hd = compute_hit_dice_formula(150, "Huge", 4)
    assert "d4" in tiny_hd
    assert "d12" in huge_hd


def test_equipment_weapon_and_armor_pull_in_with_cr_tweaking():
    bp = build_default_blueprint("brute")
    bp.cr = "6"
    sync_abilities_to_cr_and_role(bp)

    # Pull Half Plate + Shield from armor catalog
    equip_catalog_armor(bp, {"name": "Half plate", "type": "Medium", "base_ac": 15, "dex_cap": 2, "is_shield": False})
    equip_catalog_armor(bp, {"name": "Shield", "type": "Shield", "base_ac": 2, "is_shield": True})
    assert bp.equipped_armor_name == "Half plate"
    assert bp.has_shield is True
    assert bp.ac >= 17
    assert "half plate, shield" in bp.ac_source

    longsword_row = {
        "name": "Longsword",
        "type": "Martial Melee",
        "damage": "1d8",
        "damage_type": "slashing",
        "range": "-",
        "notes": "Versatile (1d10)",
        "source": "Dungeons & Dragons 5e",
    }
    # 1. FoF Dice scaling preserves d8 die size and scales count to match CR 6 per-hit target
    atk_dice = weapon_row_to_attack(longsword_row, bp, scaling_mode="fof_dice")
    res_dice = resolve_attack_stats(atk_dice, bp)
    assert "d8" in res_dice.base_expr
    assert res_dice.avg_damage >= 12
    assert "*Melee Weapon Attack:*" in res_dice.markdown_line

    # 2. FoF + Elemental keeps authentic 1d8 weapon die and adds elemental bonus dice
    atk_el = weapon_row_to_attack(longsword_row, bp, scaling_mode="fof_bonus_elemental")
    atk_el.bonus_damage_type = "necrotic"
    res_el = resolve_attack_stats(atk_el, bp)
    assert res_el.base_expr.startswith("1d8")
    assert res_el.bonus_avg > 0
    assert "necrotic damage" in res_el.markdown_line

    # 3. Raw weapon uses unmodified 1d8 + STR mod
    atk_raw = weapon_row_to_attack(longsword_row, bp, scaling_mode="raw_weapon")
    res_raw = resolve_attack_stats(atk_raw, bp)
    assert res_raw.base_expr.startswith("1d8")
    assert res_raw.bonus_avg == 0

    # 4. Sci-fi UM5 ranged rifle pull-in infers ranged_weapon + range
    rifle_row = {
        "name": "Pulse Rifle",
        "type": "Ranged Energy",
        "damage": "2d8",
        "damage_type": "radiant",
        "range": "100/300",
        "notes": "Burst fire",
        "source": "Ultramodern5",
    }
    atk_rifle = weapon_row_to_attack(rifle_row, bp, scaling_mode="fof_dice")
    assert atk_rifle.kind == "ranged_weapon"
    assert atk_rifle.range_normal == 100
    assert atk_rifle.range_long == 300


def test_powers_custom_cr_formulas_save_actions_and_templates():
    bp = build_default_blueprint("champion")
    bp.cr = "8"
    recalculate_blueprint(bp)

    # Power CR token substitution (CR 8: dc_12 = 16, 4cr = 32, aura_dmg = 5)
    add_forge_power(bp, "dragons_breath", element="lightning")
    breath = bp.features[-1]
    resolved_8 = resolve_power_text(breath.text_template, bp, element=breath.element)
    assert "DC 16" in resolved_8
    assert "32 lightning damage" in resolved_8

    # Custom power with CR tokens scales dynamically when CR moves to 1/4 (clamps to min 1)
    custom = MonsterFeature(
        section="reaction",
        name="Spiteful Burst",
        recharge="Recharge 6",
        text_template="Creatures within 10 ft must make a DC {ac_dc} DEX save or take {2cr} necrotic damage.",
    )
    bp.features.append(custom)
    assert "32" in resolved_8
    bp.cr = "1/4"
    recalculate_blueprint(bp)
    resolved_low = resolve_power_text(custom.text_template, bp)
    assert "DC 11" in resolved_low
    assert "1 necrotic damage" in resolved_low

    # Structured Save/AoE Special Action Builder
    bp.cr = "5"
    recalculate_blueprint(bp)
    spec = SaveActionSpec(
        save_ability="con",
        area_shape="cone",
        area_size_ft=30,
        damage_type="cold",
        damage_scaling="aoe_half_dpr",
        half_on_success=True,
        rider_condition="restrained",
    )
    aoe_txt = resolve_save_action_text(spec, bp)
    assert "30-foot cone" in aoe_txt
    assert "Constitution saving throw" in aoe_txt
    assert "cold damage" in aoe_txt
    assert "restrained" in aoe_txt

    # System Monster Template apply & clean removal
    tpl_dict = {
        "id": "tpl:vampire",
        "name": "Vampire Spawn",
        "source_system": "D&D 5e",
        "summary": "Gains necrotic resistance and Spider Climb.",
        "meta": {"ac_delta": 1, "hp_mult": 1.2, "resistances": ["necrotic"], "cr_delta": 1},
    }
    ac_before = bp.ac
    ref = apply_system_template(bp, tpl_dict)
    assert ref is not None
    assert "necrotic" in bp.resistances
    assert bp.cr == "6"
    assert bp.ac >= ac_before + 1
    assert remove_system_template(bp, "tpl:vampire") is True
    assert "necrotic" not in bp.resistances
    assert bp.cr == "5"


def test_spellcasting_innate_and_slots_and_markdown_roundtrip():
    bp = build_default_blueprint("myrmidon")
    bp.name = "Ashbound Archon"
    bp.cr = "7"
    apply_creature_type_template(bp, "Fiend")
    apply_caster_starter_pack(bp, "evoker")
    bp.is_legendary = True
    add_default_legendary_kit(bp)
    bp.has_lair_actions = True
    add_default_lair_kit(bp)
    recalculate_blueprint(bp)

    md_innate = render_blueprint_to_markdown(bp)
    assert "> ## Ashbound Archon" in md_innate
    assert "**At will:**" in md_innate
    assert "### Legendary Actions" in md_innate
    assert "### Lair Actions" in md_innate

    # Verify Creature Catalog parser & Combat Tracker parser round-trip cleanly!
    cat_meta = parse_stat_block(md_innate)
    assert cat_meta["name"] == "Ashbound Archon"
    assert cat_meta["challenge_rating"] == "7"
    assert "Fiend" in cat_meta["creature_type"]

    combat_meta = parse_combat_stats(md_innate)
    assert combat_meta["ac"] == bp.ac
    assert combat_meta["hp_max"] == bp.hp
    assert combat_meta["cr"] == "7"
    assert "poison" in (combat_meta.get("immunities") or "").lower()

    # Switch to Traditional Spell Slots mode
    bp.spellcasting.mode = "slots"
    bp.spellcasting.caster_level = 9
    bp.spellcasting.slot_counts = compute_spell_slots(9, "full")
    bp.spellcasting.cantrips = ["fire bolt", "mage hand"]
    bp.spellcasting.slot_spells = {"1": ["shield", "magic missile"], "3": ["fireball"], "5": ["cone of cold"]}
    md_slots = render_blueprint_to_markdown(bp)
    assert "9th-level spellcaster" in md_slots
    assert "**1st level (4 slots):**" in md_slots
    assert "**5th level (1 slot):**" in md_slots

    # Reskin/Import back from rendered Markdown
    reseeded = seed_blueprint_from_markdown(md_innate)
    assert reseeded.name == "Ashbound Archon"
    assert reseeded.cr == "7"
    assert reseeded.ac == bp.ac
    assert reseeded.hp == bp.hp
    assert reseeded.is_legendary is True


def test_bestiary_ability_extractor_and_non_5e_detection():
    sample_md = """___
> ## Adult Cave Dragon
> *Huge dragon, neutral evil*
> ___
> - **Armor Class** 18 (natural armor)
> - **Hit Points** 270 (20d12 + 140)
> - **Speed** 40 ft., burrow 40 ft.
> ___
> |STR|DEX|CON|INT|WIS|CHA|
> |:---:|:---:|:---:|:---:|:---:|:---:|
> |27 (+8)|12 (+1)|25 (+7)|12 (+1)|14 (+2)|16 (+3)|
> ___
> - **Challenge** 19 (22,000 XP)
> ___
> ***Darkness Aura.*** The cave dragon emits magical darkness in a 30-foot radius around it. A successful dispel magic (DC 14) suppresses this aura.
>
> ***Overrun.*** Boilerplate A5e maneuver that should be skipped.
>
> ### Actions
> ***Multiattack.*** The dragon makes three attacks.
>
> ***Bite.*** Melee Weapon Attack: +14 to hit, reach 10 ft., one target. Hit: 19 (2d10 + 8) piercing damage.
>
> ***Poison Breath (Recharge 5-6).*** The dragon exhales poisonous gas in a 60-foot cone. Each target must make a DC 21 Constitution saving throw or take 56 (16d6) poison damage.
>
> ### Reactions
> ***Ruff Spikes.*** When a creature moves within 5 feet of the cave dragon, it must succeed on a DC 21 Dexterity saving throw or take 9 (2d8) piercing damage.
"""
    extracted = extract_abilities_from_stat_block(
        sample_md,
        monster_name="Adult Cave Dragon",
        source_cr="19",
        source_book="Kobold Press: Tome of Beasts",
        source_system="Dungeons & Dragons 5e",
    )
    names = {a.name for a in extracted}
    assert "Darkness Aura" in names
    assert "Poison Breath" in names
    assert "Ruff Spikes" in names
    assert "Multiattack" not in names
    assert "Overrun" not in names
    assert "Bite" not in names  # basic attack without save/condition skipped

    ruff = next(a for a in extracted if a.name == "Ruff Spikes")
    assert ruff.section == "reaction"
    assert ruff.source_group == "Kobold Press"

    adapted = adapt_bestiary_ability_for_monster(ruff, "Iron Beetle", sync_dc_to_cr=True)
    assert "{the_name}" in adapted.text_template
    assert "DC {ac_dc}" in adapted.text_template
    assert "DC 21" not in adapted.text_template
    # Verify live `{the_name}` updates automatically even when monster is renamed later
    bp_rename = build_default_blueprint("brute")
    bp_rename.name = "Iron Beetle"
    assert "the iron beetle" in resolve_power_text(adapted.text_template, bp_rename).lower()
    bp_rename.name = "Obsidian Scarab"
    assert "the obsidian scarab" in resolve_power_text(adapted.text_template, bp_rename).lower()

    # Self-subject fallback catches Sneak Attack ("the assassin") and Abominable Snowman ("The yeti's vision")
    sneak_clean = reskin_monster_text(
        "Once per turn, the assassin deals an extra 14 (4d6) damage when it hits a target with a weapon attack.",
        source_monster="Wolf",
        target_monster_name="Shadow Stalker",
    )
    assert "assassin" not in sneak_clean.lower()
    assert "the shadow stalker deals" in sneak_clean.lower()
    yeti_clean = reskin_monster_text(
        "The yeti’s vision is not obscured by weather conditions.",
        source_monster="Abominable Snowman",
        target_monster_name="Frost Golem",
    )
    assert "yeti" not in yeti_clean.lower()
    assert "The frost golem's vision" in yeti_clean

    # Per-creature hardcoded UM5 Minion sidebar is excluded from generic bestiary abilities
    um5_md = """> ## Ammo Waster
> *Medium humanoid (CR 5)*
> - **Challenge** 5 (1,800 XP)
> ___
> ***Minion.*** Ammo wasters can be used as minions. An ammo waster used this way decreases its AC to 17, and its hit points to 16.
"""
    assert extract_abilities_from_stat_block(um5_md, monster_name="Ammo Waster", source_system="Ultramodern 5e") == []

    # Reskinning handles plurals, indefinite articles ("An ..."), possessives, bare names & PDF hyphenation
    cleaned = reskin_monster_text(
        "Ammo wasters love chaos. An ammo waster's gear is re- strained when the ammo waster falls.",
        source_monster="Ammo Waster",
        target_monster_name="Cyber Goblin",
    )
    assert "ammo waster" not in cleaned.lower()
    assert "Cyber goblins love chaos." in cleaned
    assert "The cyber goblin's gear is restrained" in cleaned
    assert "the cyber goblin falls." in cleaned

    # Applying UM5 Drone template automatically sets minion_um5_drone & rescales AC/HP, and restores on removal
    bp_um5 = build_default_blueprint("soldier")
    bp_um5.cr = "5"
    recalculate_blueprint(bp_um5)
    orig_ac, orig_hp = bp_um5.ac, bp_um5.hp
    drone_tpl = {
        "id": "tpl:um5_drone",
        "name": "Drone",
        "source_system": "Ultramodern 5e",
        "summary": "When fielding creatures with the minion property, increase the number of minions to 4 instead of 3.",
        "meta": {"resistances": ["lightning", "poison"]},
    }
    apply_system_template(bp_um5, drone_tpl)
    assert bp_um5.monster_role == "minion_um5_drone"
    assert bp_um5.ac == orig_ac - 1
    assert bp_um5.hp < orig_hp
    remove_system_template(bp_um5, "tpl:um5_drone")
    assert bp_um5.monster_role == "standard"
    assert bp_um5.ac == orig_ac
    assert bp_um5.hp == orig_hp

    # Non-5e stat block detection
    assert is_five_e_forgeable_markdown(sample_md) is True
    assert is_five_e_forgeable_markdown("> |STR|AGI|WIL|LOG|CHA|\n> Wound Thresholds: Physical 6 / 9 / 12") is False
    assert is_five_e_forgeable_markdown("Tier 2 Bruiser · Difficulty: 14 | Thresholds: 12 / 24 | HP: 7 | Stress: 4") is False
    assert is_five_e_forgeable_markdown("> |M|A|R|I|P|\n> Stamina 30") is False


def test_creature_io_v3_migration_and_schema_roundtrip():
    assert EXPORT_VERSION == 3
    v1_payload = {"name": "Goblin", "body_md": "> ## Goblin", "creature_type": "Humanoid", "size": "Small", "challenge_rating": "1/4"}
    migrated = migrate_creature_data(v1_payload, 1)
    assert migrated["monster_role"] == "standard"
    assert migrated["forge_data"] is None

    bp = build_default_blueprint("specialist")
    create_payload = CreatureCreate(
        name=bp.name,
        body_md=render_blueprint_to_markdown(bp),
        creature_type=bp.creature_type,
        size=bp.size,
        challenge_rating=bp.cr,
        monster_role=bp.monster_role,
        forge_data=bp.model_dump(mode="json"),
    )
    assert isinstance(create_payload.forge_data, dict)
    restored = MonsterBlueprint.model_validate(create_payload.forge_data)
    assert restored.cr == "4"
    assert restored.tactical_role == "skirmisher"


def test_power_budget_and_creature_type_guidance():
    # Every Creature Type template has concise Forge of Foes design guidance
    assert len(CREATURE_TYPE_TEMPLATES) == 14
    for c_type, spec in CREATURE_TYPE_TEMPLATES.items():
        assert isinstance(spec.get("guidance"), str) and len(spec["guidance"]) >= 20, c_type

    # Standard monster: recommends 1–2 powers; flips busy/heavy when stacked
    bp = build_default_blueprint("soldier")
    bp.features = []
    pb0 = evaluate_power_budget(bp)
    assert pb0["tier"] == "Standard"
    assert pb0["status"] == "light"
    assert "1–2" in pb0["badge"]

    bp.features = [MonsterFeature(name=f"P{i}", section="trait", text_template="x") for i in range(2)]
    assert evaluate_power_budget(bp)["status"] == "good"

    bp.features.append(MonsterFeature(name="P3", section="action", text_template="x"))
    assert evaluate_power_budget(bp)["status"] == "busy"

    bp.features.append(MonsterFeature(name="P4", section="reaction", text_template="x"))
    assert evaluate_power_budget(bp)["status"] == "heavy"

    # Minion tier recommends 0–1 power
    bp.monster_role = "minion_1hp"
    bp.features = []
    assert evaluate_power_budget(bp)["status"] == "good"
    assert "0–1" in evaluate_power_budget(bp)["badge"]

    # Boss / Legendary ignores legendary & lair actions in core power count
    bp.monster_role = "standard"
    bp.is_legendary = True
    bp.features = [MonsterFeature(name=f"Core{i}", section="trait", text_template="x") for i in range(3)]
    add_default_legendary_kit(bp)
    add_default_lair_kit(bp)
    pb_boss = evaluate_power_budget(bp)
    assert pb_boss["tier"] == "Boss / Elite"
    assert pb_boss["count"] == 3
    assert pb_boss["legendary_count"] == 3
    assert pb_boss["lair_count"] == 3
    assert pb_boss["header_summary"] == "3 core · 3 leg · 3 lair"
    assert pb_boss["badge"] == "Rec: 2–3 core powers"
    assert pb_boss["status"] == "good"

    # Disabling Legendary & Lair cleans out their features while keeping core powers intact
    assert clear_legendary_actions(bp) == 3
    assert clear_lair_actions(bp) == 3
    assert all(f.section not in ("legendary_action", "lair_action") for f in bp.features)
    assert len(bp.features) == 3


def test_accept_effective_cr_reset_dials_and_encounter_context():
    bp = build_default_blueprint("soldier")
    bp.cr = "5"
    recalculate_blueprint(bp)
    assert has_custom_dials(bp) is False

    bp.hp_dial_pct = 180
    bp.ac_offset = 4
    recalculate_blueprint(bp)
    assert has_custom_dials(bp) is True
    rep = evaluate_monster_budget(bp)
    assert rep.summary_color == "red"
    assert rep.effective_cr != "5"

    # Reset dials snaps back to CR 5 On Target
    reset_difficulty_dials(bp)
    assert has_custom_dials(bp) is False
    assert bp.cr == "5"
    assert evaluate_monster_budget(bp).summary_color == "green"

    # Accept Effective CR adopts the higher CR cleanly and snaps back On Target
    bp.hp_dial_pct = 180
    bp.dmg_dial_pct = 170
    recalculate_blueprint(bp)
    eff = evaluate_monster_budget(bp).effective_cr
    assert eff != "5"
    accept_effective_cr(bp, eff)
    assert bp.cr == eff
    assert has_custom_dials(bp) is False
    assert evaluate_monster_budget(bp).summary_color == "green"

    # Encounter context covers fractional, mid, and epic CRs
    ctx_low = format_encounter_context("1/4")
    assert "Swarm of 8" in ctx_low
    ctx_mid = format_encounter_context("5")
    assert "Solo boss" in ctx_mid and "Squad of 4" in ctx_mid
    ctx_epic = format_encounter_context("20")
    assert "Solo boss" in ctx_epic and "Squad of 4" not in ctx_epic


def test_power_search_matches_body_text_and_assignable_elements():
    assert detect_searched_element("fire damage") == "fire"
    assert detect_searched_element("cold breath") == "cold"
    assert detect_searched_element("pack tactics") is None

    # Searching "fire damage" matches all 9 parameterized {element} Forge of Foes powers
    fire_hits = [p.id for p in FORGE_POWER_CATALOG if matches_fof_power_query(p, "fire damage")]
    assert "damaging_aura" in fire_hits
    assert "dragons_breath" in fire_hits
    assert "elemental_aura" in fire_hits
    assert "leg_blast" in fire_hits
    assert "lair_elemental_damage" in fire_hits

    # Multi-word elemental search ("cold breath") matches Dragon's Breath via {element}
    cold_breath_hits = [p.id for p in FORGE_POWER_CATALOG if matches_fof_power_query(p, "cold breath")]
    assert "dragons_breath" in cold_breath_hits

    # Bestiary Abilities search matches full description text & multi-word queries
    from types import SimpleNamespace

    ab = SimpleNamespace(
        name="Storm of Cinders",
        description="Each creature in a 15-foot cone must make a DC 13 Dexterity saving throw, taking 14 (4d6) fire damage on a failed save.",
        source_monster="Ash Goblin",
        creature_type="Humanoid",
        source_book="Kobold Press",
    )
    assert matches_bestiary_ability_query(ab, "fire damage") is True
    assert matches_bestiary_ability_query(ab, "fire cone") is True
    assert matches_bestiary_ability_query(ab, "storm cinders") is True
    assert matches_bestiary_ability_query(ab, "cold damage") is False


def test_bestiary_ability_creature_type_tagging_filtering_and_sorting():
    assert extract_canonical_creature_type("Medium humanoid (goblinoid)") == "Humanoid"
    assert extract_canonical_creature_type("", "> ## Wolf\n> *Medium beast, unaligned*") == "Beast"
    assert extract_canonical_creature_type("", "> ## Swarm of Bats\n> *Medium swarm of Tiny beasts, unaligned*") == "Beast"
    assert extract_canonical_creature_type("", "> ## Adult Red Dragon\n> *Huge dragon, chaotic evil*") == "Dragon"
    assert parse_bestiary_cr_float("1/4") == 0.25
    assert parse_bestiary_cr_float("12 (8,400 XP)") == 12.0
    assert parse_bestiary_cr_float("") == -1.0

    rows = [
        ExtractedBestiaryAbility(
            id="1", name="Magic Resistance", section="trait", recharge="",
            description="Advantage on saves vs spells.", source_monster="Archmage",
            source_cr="12", source_book="SRD 5.1", source_group="SRD 5e",
            creature_type="General", monster_count=200,
            creature_types=("Celestial", "Construct", "Fiend", "Humanoid"),
            is_general=True, source_cr_float=12.0,
        ),
        ExtractedBestiaryAbility(
            id="2", name="Undead Fortitude", section="trait", recharge="",
            description="Drop to 1 HP on Con save.", source_monster="Zombie",
            source_cr="1/4", source_book="SRD 5.1", source_group="SRD 5e",
            creature_type="Undead", monster_count=35,
            creature_types=("Undead",),
            is_general=False, source_cr_float=0.25,
        ),
        ExtractedBestiaryAbility(
            id="3", name="Frightful Presence", section="action", recharge="",
            description="Frighten foes in 120 ft.", source_monster="Adult Red Dragon",
            source_cr="17", source_book="SRD 5.1", source_group="SRD 5e",
            creature_type="Dragon, Fiend", monster_count=40,
            creature_types=("Dragon", "Fiend"),
            is_general=False, source_cr_float=17.0,
        ),
    ]

    # General filter returns only 3+ type general abilities
    gen = filter_and_sort_bestiary_abilities(rows, creature_type_filter="__general__")
    assert [r.name for r in gen] == ["Magic Resistance"]

    # Specific Creature Type excludes general abilities so signature powers stand out
    undead_only = filter_and_sort_bestiary_abilities(rows, creature_type_filter="Undead")
    assert [r.name for r in undead_only] == ["Undead Fortitude"]

    # Active + General combines active creature type with general abilities
    undead_plus_gen = filter_and_sort_bestiary_abilities(
        rows, creature_type_filter="__active_and_general__", active_creature_type="Undead"
    )
    assert [r.name for r in undead_plus_gen] == ["Magic Resistance", "Undead Fortitude"]

    # Active Type First sort puts Undead signature abilities ahead of General and unrelated types
    active_sorted = filter_and_sort_bestiary_abilities(
        rows, active_creature_type="Undead", sort_by="active_first"
    )
    assert [r.name for r in active_sorted] == ["Undead Fortitude", "Magic Resistance", "Frightful Presence"]

    # CR ascending & descending sorts
    cr_asc = filter_and_sort_bestiary_abilities(rows, sort_by="cr_asc")
    assert [r.name for r in cr_asc] == ["Undead Fortitude", "Magic Resistance", "Frightful Presence"]
    cr_desc = filter_and_sort_bestiary_abilities(rows, sort_by="cr_desc")
    assert [r.name for r in cr_desc] == ["Frightful Presence", "Magic Resistance", "Undead Fortitude"]
