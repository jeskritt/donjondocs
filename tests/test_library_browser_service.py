"""Unit & integration tests for `app.services.library_browser_service`."""

from __future__ import annotations

from pathlib import Path

from app.cli.ingest import run_ingestion_in_session
from app.rule_systems import SheetStyle
from app.services.global_items_service import (
    list_abilities,
    list_armor,
    list_combat_maneuvers,
    list_items,
    list_spells,
    list_weapons,
)
from app.services.library_browser_service import (
    ALL_5E_KEY,
    SYSTEM_KEY_TO_SLUG,
    SYSTEM_SLUG_TO_KEY,
    classify_item_bucket,
    extract_item_rarity,
    filter_armor,
    filter_character_options,
    filter_items_bucket,
    filter_malice_sets,
    filter_maneuvers,
    filter_options_for_character,
    filter_shadow_amps,
    filter_spells_for_browser,
    filter_system_creatures,
    filter_templates,
    filter_vehicles,
    filter_weapons,
    format_armor_detail_md,
    format_item_detail_md,
    format_weapon_detail_md,
    get_system_creature_by_id,
    get_system_library_tabs,
    list_system_creatures,
    list_system_vehicles,
    load_character_editor_options,
    load_reference_bundle,
    resolve_styles_for_key,
    resolve_system_key,
    sort_system_creatures,
)
from app.services.stat_block_library import list_draw_steel_malice_sets, list_monster_templates
from app.user_context import UserContext

REPO_DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def test_system_slugs_and_resolution():
    for key, slug in SYSTEM_KEY_TO_SLUG.items():
        assert resolve_system_key(slug) == key
        assert resolve_system_key(key) == key
    assert resolve_system_key("draw-steel") == SheetStyle.DRAW_STEEL.value
    assert resolve_system_key("unknown-sys", default=ALL_5E_KEY) == ALL_5E_KEY
    assert len(resolve_styles_for_key(ALL_5E_KEY)) == 7
    assert resolve_styles_for_key(SheetStyle.DAGGERHEART.value) == [SheetStyle.DAGGERHEART]
    assert SYSTEM_SLUG_TO_KEY["a5e"] == SheetStyle.A5E.value


async def test_a5e_library_tabs_and_granular_filters(db_session, test_user):
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "a5e"))
    uctx = UserContext.from_user(test_user)

    tabs = await get_system_library_tabs(db_session, SheetStyle.A5E.value, uctx)
    tab_map = {t.key: t for t in tabs}
    assert set(tab_map.keys()) == {
        "spells",
        "maneuvers",
        "weapons",
        "armor",
        "magic_items",
        "items",
        "vehicles",
        "options",
        "reference",
    }
    assert tab_map["spells"].count >= 1294
    assert tab_map["maneuvers"].count >= 470
    assert tab_map["magic_items"].count >= 1000
    assert tab_map["items"].count >= 200
    assert tab_map["vehicles"].count >= 35
    assert tab_map["vehicles"].label == "Vehicles & Mounts"
    assert tab_map["options"].label == "Options & Feats"
    assert tab_map["options"].count >= 750
    assert tab_map["reference"].label == "Classes & Destinies"

    # Magic items rarity + attunable filter
    items = await list_items(db_session, SheetStyle.A5E, owner_id=test_user.id)
    magic_rows = filter_items_bucket(items, "magic", rarity="Very Rare", attunable_only=True)
    assert len(magic_rows) >= 5
    for r in magic_rows:
        assert classify_item_bucket(r) == "magic"
        assert extract_item_rarity(r).lower() == "very rare"
        assert r.is_attunable is True

    # Spells filter (rare + search + concentration)
    spells = await list_spells(db_session, SheetStyle.A5E, owner_id=test_user.id)
    rare_spells = filter_spells_for_browser(spells, rarity="rare")
    assert len(rare_spells) >= 100
    assert all(s.rare for s in rare_spells)
    conc_spells = filter_spells_for_browser(spells, concentration_only=True, level="3")
    assert len(conc_spells) >= 5
    assert all(s.concentration for s in conc_spells)

    # Maneuvers filter
    maneuvers = await list_combat_maneuvers(db_session, SheetStyle.A5E, owner_id=test_user.id)
    adamant_t1 = filter_maneuvers(maneuvers, tradition="Adamant Mountain", tier="1")
    assert len(adamant_t1) >= 3
    assert all(m.tradition == "Adamant Mountain" and str(m.tier) == "1" for m in adamant_t1)

    # System Bestiary + CR / Role / Pop-out lookup
    creatures = await list_system_creatures(db_session, SheetStyle.A5E.value, uctx)
    assert len(creatures) >= 1000
    elites = filter_system_creatures(creatures, monster_role="elite")
    assert len(elites) >= 5
    high_cr = filter_system_creatures(creatures, cr_bucket="17_plus")
    assert len(high_cr) >= 10
    assert all(c.cr_numeric is not None and c.cr_numeric >= 17.0 for c in high_cr)
    sorted_asc = sort_system_creatures(high_cr, "cr_asc")
    assert sorted_asc[0].cr_numeric <= sorted_asc[-1].cr_numeric

    # Pop-out lookup by (row_kind, row_id)
    sample = creatures[0]
    fetched = await get_system_creature_by_id(db_session, sample.row_kind, sample.row_id, uctx)
    assert fetched is not None
    assert fetched.name == sample.name
    assert fetched.body_md == sample.body_md

    # Reference bundle
    ref_bundle = await load_reference_bundle(db_session, SheetStyle.A5E.value, uctx)
    assert len(ref_bundle["classes"]) == 22
    assert len(ref_bundle["destinies"]) == 24
    assert len(ref_bundle["skills"]) == 20


async def test_scifi_vehicles_cybernetics_and_all_5e_mode(db_session, test_user):
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "carbon"))
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "voidrunner"))
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "um5"))
    uctx = UserContext.from_user(test_user)

    # Carbon: vehicles deduplicated across GlobalItem (23) + GlobalAbility (23) -> 23 merged with stat blocks!
    carbon_tabs = {t.key: t for t in await get_system_library_tabs(db_session, SheetStyle.CARBON.value, uctx)}
    assert "cybernetics" in carbon_tabs
    assert carbon_tabs["cybernetics"].label == "Augmentations"
    assert carbon_tabs["spells"].label == "Exploits"
    assert carbon_tabs["vehicles"].label == "Vehicles"
    assert "options" in carbon_tabs and carbon_tabs["options"].count >= 30

    carbon_vehicles = await list_system_vehicles(db_session, SheetStyle.CARBON.value, uctx)
    assert len(carbon_vehicles) == 23
    assert all(v.stat_block_md for v in carbon_vehicles)

    # Voidrunner: Starships & Vehicles + Psionics & Spells + Options & Feats (VRC + Alpha Star Magazine)
    vr_tabs = {t.key: t for t in await get_system_library_tabs(db_session, SheetStyle.VOIDRUNNER.value, uctx)}
    assert vr_tabs["vehicles"].label == "Starships & Vehicles"
    assert vr_tabs["spells"].label == "Psionics & Spells"
    assert "options" in vr_tabs and vr_tabs["options"].count >= 150
    vr_vehicles = await list_system_vehicles(db_session, SheetStyle.VOIDRUNNER.value, uctx)
    assert len(vr_vehicles) >= 115
    vr_stat_vehicles = filter_vehicles(vr_vehicles, stat_block_only=True)
    assert len(vr_stat_vehicles) >= 100

    # UM5: Cybernetics, Powers & Spells (DARK + NeuroSpasta + Martial Manual Apex),
    # Vehicles & Drones, Options & Feats (Ladders, Archetypes, Feats, Backgrounds), Templates
    um5_tabs = {t.key: t for t in await get_system_library_tabs(db_session, SheetStyle.UM5.value, uctx)}
    assert um5_tabs["spells"].label == "Powers & Spells"
    assert um5_tabs["spells"].count >= 470
    assert um5_tabs["cybernetics"].count >= 150
    assert um5_tabs["vehicles"].count >= 700
    assert "options" in um5_tabs
    assert um5_tabs["options"].label == "Options & Feats"
    assert um5_tabs["options"].count >= 240
    um5_templates = await list_monster_templates(db_session, [SheetStyle.UM5], owner_id=test_user.id)
    assert len(filter_templates(um5_templates, source_system=SheetStyle.UM5.value)) >= 120

    # Verify Martial Manual + REDUX 1.2 + NeuroSpasta character options filter cleanly and never leak into Bestiary
    um5_abilities = await list_abilities(db_session, SheetStyle.UM5, owner_id=test_user.id)
    assert len(filter_character_options(um5_abilities, option_kind="ladder")) == 20
    assert len(filter_character_options(um5_abilities, option_kind="archetype")) == 44
    assert len(filter_character_options(um5_abilities, option_kind="feat")) == 166
    assert len(filter_character_options(um5_abilities, option_category="Epic Boon")) == 18
    assert len(filter_character_options(um5_abilities, option_kind="background")) == 44
    assert len(filter_character_options(um5_abilities, option_kind="heritage")) == 4
    um5_creatures = await list_system_creatures(db_session, SheetStyle.UM5.value, uctx)
    um5_creature_names = {c.name for c in um5_creatures}
    assert "Achievement Hunter" not in um5_creature_names
    assert "Animal Handler" not in um5_creature_names
    assert "Born Leader" not in um5_creature_names

    # Verify UM5 classes deduplication (17 Martial Manual + Magus, Techie, Freediver = 20 unique)
    um5_ref = await load_reference_bundle(db_session, SheetStyle.UM5.value, uctx)
    um5_class_names = [c.name for c in um5_ref["classes"]]
    assert len(um5_class_names) == 20
    assert len(set(um5_class_names)) == 20
    for expected_cls in ("Charlatan", "Chrysalis", "Equestrian", "Grounder", "Inquisitor", "Maven", "Maverick", "Striker", "Magus", "Techie", "Freediver"):
        assert expected_cls in um5_class_names

    # All 5e combined mode spans all ingested 5e systems
    all5e_creatures = await list_system_creatures(db_session, ALL_5E_KEY, uctx)
    systems_present = {c.source_system for c in all5e_creatures}
    assert SheetStyle.CARBON.value in systems_present
    assert SheetStyle.VOIDRUNNER.value in systems_present
    assert SheetStyle.UM5.value in systems_present
    only_vr = filter_system_creatures(all5e_creatures, source_system=SheetStyle.VOIDRUNNER.value)
    assert len(only_vr) >= 60
    assert all(c.source_system == SheetStyle.VOIDRUNNER.value for c in only_vr)


async def test_card_systems_and_sra2_and_json_safe_formatting(db_session, test_user):
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "daggerheart"))
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "draw_steel"))
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "sra2"))
    uctx = UserContext.from_user(test_user)

    # Daggerheart: Cards + Weapons + Armor + Items + Classes, JSON-safe weapon/armor formatters
    dh_tabs = {t.key: t for t in await get_system_library_tabs(db_session, SheetStyle.DAGGERHEART.value, uctx)}
    assert set(dh_tabs.keys()) == {"cards", "weapons", "armor", "items", "reference"}
    assert dh_tabs["cards"].count >= 300

    dh_weapons = await list_weapons(db_session, SheetStyle.DAGGERHEART, owner_id=test_user.id)
    filtered_w = filter_weapons(dh_weapons, damage_type="Physical", search="Broadsword")
    assert len(filtered_w) >= 1
    w_md = format_weapon_detail_md(filtered_w[0])
    assert '"category"' not in w_md  # Never leak raw JSON!
    assert "**Trait:**" in w_md

    dh_armor = await list_armor(db_session, SheetStyle.DAGGERHEART, owner_id=test_user.id)
    a_md = format_armor_detail_md(dh_armor[0])
    assert '"base_major"' not in a_md
    assert "**Thresholds:**" in a_md

    dh_creatures = await list_system_creatures(db_session, SheetStyle.DAGGERHEART.value, uctx)
    t1_solos = filter_system_creatures(dh_creatures, dh_tier="1", dh_subtype="Solo")
    assert len(t1_solos) >= 1
    assert all(c.dh_tier == 1 and c.dh_subtype.lower() == "solo" for c in t1_solos)

    # Draw Steel: Cards + Reference, plus Monsters & Malice Sets
    ds_tabs = {t.key: t for t in await get_system_library_tabs(db_session, SheetStyle.DRAW_STEEL.value, uctx)}
    assert set(ds_tabs.keys()) == {"cards", "reference"}
    assert ds_tabs["cards"].count >= 1800

    ds_creatures = await list_system_creatures(db_session, SheetStyle.DRAW_STEEL.value, uctx)
    ds_minions = filter_system_creatures(ds_creatures, ds_org="minion", ds_level="2")
    assert len(ds_minions) >= 1
    assert all(c.ds_organization == "minion" and c.ds_level == 2 for c in ds_minions)

    malice_sets = await list_draw_steel_malice_sets(db_session, owner_id=test_user.id)
    assert len(malice_sets) >= 60
    assert len(filter_malice_sets(malice_sets, search="Basic")) >= 1

    # Shadowrun: Anarchy 2.0: Shadow Amps + Spells + Weapons + Armor + Items + Vehicles + Reference
    sra_tabs = {t.key: t for t in await get_system_library_tabs(db_session, SheetStyle.SHADOWRUN_ANARCHY_2.value, uctx)}
    assert "shadow_amps" in sra_tabs
    assert sra_tabs["shadow_amps"].count >= 60
    assert "vehicles" in sra_tabs
    sra_abilities = await list_abilities(db_session, SheetStyle.SHADOWRUN_ANARCHY_2, owner_id=test_user.id)
    cyber_amps = filter_shadow_amps(sra_abilities, amp_type="Cyberware")
    assert len(cyber_amps) >= 10
    sra_items = await list_items(db_session, SheetStyle.SHADOWRUN_ANARCHY_2, owner_id=test_user.id)
    assert format_item_detail_md(sra_items[0]) is not None


async def test_load_character_editor_options_across_systems(db_session, test_user):
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "dnd2024"))
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "um5"))
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "voidrunner"))
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "carbon"))

    # D&D 2024: 9 Species, 4 Backgrounds, class-keyed Subclasses (suffix stripped)
    d24 = await load_character_editor_options(db_session, SheetStyle.DND5E_2024, owner_id=test_user.id)
    assert len(d24["heritages"]) == 9 and "Goliath" in d24["heritages"]
    assert d24["backgrounds"] == ["Acolyte", "Criminal", "Sage", "Soldier"]
    assert d24["archetypes_by_class"]["barbarian"] == ["Path of the Berserker"]
    assert d24["archetypes_by_class"]["wizard"] == ["Evoker"]

    # UM5: 44 class-agnostic archetypes under __any__ + 44 backgrounds + 4 NeuroSpasta births
    um5 = await load_character_editor_options(db_session, SheetStyle.UM5, owner_id=test_user.id)
    assert len(um5["backgrounds"]) == 44
    assert len(um5["archetypes_by_class"]["__any__"]) == 44
    assert "Animal Handler" in um5["archetypes_by_class"]["__any__"]
    assert "Darkslinger" in um5["archetypes_by_class"]["__any__"]
    assert "Nugenic" in um5["heritages"]

    # Voidrunner: Heritages (excluding Paragon Gifts), Cultures, Backgrounds, Psion archetypes
    vr = await load_character_editor_options(db_session, SheetStyle.VOIDRUNNER, owner_id=test_user.id)
    assert "Android" in vr["heritages"] and "Felan" in vr["heritages"] and "Borian" in vr["heritages"]
    assert len(vr["cultures"]) >= 20
    assert len(vr["backgrounds"]) >= 20
    assert "Augur" in vr["archetypes_by_class"]["psion"]
    assert "Fulcrum" in vr["archetypes_by_class"]["psion"]

    # Carbon 2185: Origins + Backgrounds with disambiguator `(Background)` cleanly stripped
    cb = await load_character_editor_options(db_session, SheetStyle.CARBON, owner_id=test_user.id)
    assert "Badlander" in cb["heritages"] and "Lab Rat" in cb["heritages"]
    assert "Merchant" in cb["backgrounds"] and "Merchant (Background)" not in cb["backgrounds"]


async def test_filter_options_for_character_smart_defaults_and_override(db_session, test_user):
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "dnd2024"))
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "um5"))

    # 1. D&D 2024 Wizard (Elf, Sage, no archetype set yet)
    d24_rows = list(await list_abilities(db_session, SheetStyle.DND5E_2024, owner_id=test_user.id))
    wiz_archs, chips = filter_options_for_character(
        d24_rows,
        classes=["Wizard"],
        ancestry="Elf",
        background="Sage",
        option_kind="archetype",
        match_character=True,
    )
    arch_names = [r.name for r, _ in wiz_archs]
    assert "Evoker (Wizard)" in arch_names
    assert "Path of the Berserker (Barbarian)" not in arch_names
    assert any("Wizard" in c for c in chips)

    # Class features default to Wizard only (not Barbarian Rage)
    wiz_feats, _ = filter_options_for_character(
        d24_rows,
        classes=["Wizard"],
        option_kind="feature",
        match_character=True,
    )
    assert all(inf["requirement"].lower().startswith("wizard") for _, inf in wiz_feats)
    assert len(wiz_feats) >= 5

    # Heritage & Background default to the character's set Elf / Sage
    elf_only, _ = filter_options_for_character(d24_rows, ancestry="Elf", option_kind="heritage", match_character=True)
    assert [r.name for r, _ in elf_only] == ["Elf"]
    sage_only, _ = filter_options_for_character(d24_rows, background="Sage", option_kind="background", match_character=True)
    assert [r.name for r, _ in sage_only] == ["Sage"]

    # Custom/homebrew ancestry falls back cleanly to showing all 9 Species
    custom_anc, _ = filter_options_for_character(d24_rows, ancestry="Starforged Homebrew", option_kind="heritage", match_character=True)
    assert len(custom_anc) == 9

    # Disabling `match_character` removes all restrictions (Wizard can view Barbarian subclass)
    unfiltered_archs, chips_off = filter_options_for_character(
        d24_rows,
        classes=["Wizard"],
        option_kind="archetype",
        match_character=False,
    )
    assert len(unfiltered_archs) == 12
    assert chips_off == []

    # 2. UM5 archetypes are class-agnostic -> Grounder with no archetype sees all 44 archetypes!
    um5_rows = list(await list_abilities(db_session, SheetStyle.UM5, owner_id=test_user.id))
    um5_archs_all, _ = filter_options_for_character(
        um5_rows,
        classes=["Grounder"],
        option_kind="archetype",
        match_character=True,
    )
    assert len(um5_archs_all) == 44

    # Once an archetype IS set on UM5, it narrows to that archetype (and Grounder class features)
    um5_arch_one, _ = filter_options_for_character(
        um5_rows,
        classes=["Grounder"],
        archetypes=["Animal Handler"],
        option_kind="archetype",
        match_character=True,
    )
    assert [r.name for r, _ in um5_arch_one] == ["Animal Handler"]
    um5_gf, _ = filter_options_for_character(
        um5_rows,
        classes=["Grounder"],
        option_kind="feature",
        match_character=True,
    )
    assert len(um5_gf) >= 5
    assert all(inf["requirement"] == "Grounder" for _, inf in um5_gf)

    # 3. System Library `filter_character_options`: Class + Class-Agnostic filtering in All 5e mode
    combined_rows = d24_rows + um5_rows
    wiz_lib = filter_character_options(combined_rows, req_class="Wizard")
    assert any(r.name == "Evoker (Wizard)" for r, _ in wiz_lib)
    assert all(r.source != SheetStyle.UM5.value for r, _ in wiz_lib)  # UM5 class-agnostic doesn't pollute Wizard!

    agnostic_lib = filter_character_options(combined_rows, req_class="__agnostic__")
    assert len(agnostic_lib) == 44
    assert all(inf["option_kind"] == "archetype" and not inf["requirement"] for _, inf in agnostic_lib)

    um5_grounder_lib = filter_character_options(
        combined_rows,
        source_system=SheetStyle.UM5.value,
        req_class="Grounder",
    )
    assert any(r.name == "Animal Handler" for r, _ in um5_grounder_lib)
    assert any(inf["option_kind"] == "feature" and inf["requirement"] == "Grounder" for _, inf in um5_grounder_lib)
