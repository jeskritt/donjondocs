"""Unit & integration tests for Daggerheart (Core + Hope & Fear / SRD 2.0)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.builders import get_builder
from app.builders.daggerheart import (
    evaluate_damage_severity,
    scale_weapon_damage,
    tier_for_level,
)
from app.cli.ingest import run_ingestion_in_session
from app.rule_systems import SheetStyle, SystemFamily, system_family_for
from app.schemas.card_systems import DAGGERHEART_DPCGL_FOOTER, card_system_for
from app.schemas.cards import CharacterCardCreate, CharacterCardUpdate
from app.schemas.daggerheart import (
    DaggerheartArmor,
    DaggerheartCharacter,
    DaggerheartGold,
    DaggerheartWeapon,
)
from app.services._errors import CardServiceError
from app.services.backup_service import RestoreMode, create_backup, restore_backup
from app.services.card_service import (
    add_card_from_catalog,
    create_character_card,
    list_character_cards,
    list_global_cards,
    swap_character_card_zones,
    update_character_card,
)
from app.services.character_mechanics import adjust_daggerheart_gold, apply_rest
from app.services.character_service import (
    create_character,
    export_character,
    import_character,
    rest_character,
)
from app.user_context import UserContext
from app.user_roles import UserRole

DAGGERHEART_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "daggerheart"


def test_daggerheart_builder_thresholds_proficiency_scars_and_burden():
    assert [tier_for_level(l) for l in range(1, 11)] == [1, 2, 2, 2, 3, 3, 3, 4, 4, 4]
    assert scale_weapon_damage("d8+1 phy", 3) == "3d8+1 phy"
    assert scale_weapon_damage("d8+d6 phy", 2) == "2d8+2d6 phy"
    assert scale_weapon_damage("2d6+3 mag", 4) == "2d6+3 mag"

    # Unarmored Level 3: Major=3, Severe=6, Armor Score=0
    unarmored = DaggerheartCharacter(name="Vex", level=3, scars=2, hope_current=6)
    vd_u = get_builder(unarmored).build()
    assert vd_u["vitals"]["unarmored"] is True
    assert vd_u["vitals"]["major_threshold"] == 3
    assert vd_u["vitals"]["severe_threshold"] == 6
    assert vd_u["vitals"]["armor_score"] == 0
    assert vd_u["vitals"]["hope_max"] == 4
    assert vd_u["vitals"]["hope_current"] == 4  # clamped to 6 - scars

    # Armored Level 5 with Gambeson (5/11, score 3) + bonus pushing score over 12 -> clamped to 12
    armored = DaggerheartCharacter(
        name="Kael",
        hero_class="Warlock",
        subclass="Pact of the Endless",
        level=5,
        proficiency=3,
        armor_score_bonus=11,
        major_threshold_bonus=1,
        severe_threshold_bonus=2,
        active_armor=DaggerheartArmor(
            name="Gambeson Armor", tier=1, base_major=5, base_severe=11, base_armor_score=3
        ),
        primary_weapon=DaggerheartWeapon(
            name="Katana", category="Primary", tier=1, trait="Agility", range="Melee", damage="d10+3 phy", burden="Two-Handed"
        ),
        secondary_weapon=DaggerheartWeapon(
            name="Round Shield", category="Secondary", tier=1, trait="Strength", range="Melee", damage="d4 phy", burden="One-Handed"
        ),
    )
    vd_a = get_builder(armored).build()
    assert vd_a["top_bar"]["tier"] == 3
    assert vd_a["vitals"]["major_threshold"] == 5 + 5 + 1
    assert vd_a["vitals"]["severe_threshold"] == 11 + 5 + 2
    assert vd_a["vitals"]["armor_score"] == 12
    assert vd_a["combat"]["primary_weapon"]["damage_scaled"] == "3d10+3 phy"
    assert vd_a["combat"]["burden_warning"] is True  # 2 + 1 = 3 hands for non-Warrior

    # Warrior ignores burden
    warrior = armored.model_copy(update={"hero_class": "Warrior"})
    assert get_builder(warrior).build()["combat"]["burden_warning"] is False

    # Damage severity classification
    assert evaluate_damage_severity(10, 11, 18) == {
        "severity": "Minor", "hp_loss": 1, "reduced_severity": "None", "reduced_hp_loss": 0
    }
    assert evaluate_damage_severity(11, 11, 18) == {
        "severity": "Major", "hp_loss": 2, "reduced_severity": "Minor", "reduced_hp_loss": 1
    }
    assert evaluate_damage_severity(20, 11, 18) == {
        "severity": "Severe", "hp_loss": 3, "reduced_severity": "Major", "reduced_hp_loss": 2
    }


def test_daggerheart_abstract_gold_rollover_and_borrowing():
    # 9 Handfuls + 1 -> 1 Bag, 0 Handfuls
    g = adjust_daggerheart_gold({"coins": 0, "handfuls": 9, "bags": 0, "chests": 0, "use_coins": False}, "handfuls", 1)
    assert (g["handfuls"], g["bags"], g["chests"]) == (0, 1, 0)

    # 1 Bag - 1 Handful -> 0 Bags, 9 Handfuls (borrowing)
    g2 = adjust_daggerheart_gold(g, "handfuls", -1)
    assert (g2["handfuls"], g2["bags"], g2["chests"]) == (9, 0, 0)

    # 9 Bags + 1 Bag -> 1 Chest
    g3 = adjust_daggerheart_gold({"coins": 0, "handfuls": 0, "bags": 9, "chests": 0, "use_coins": False}, "bags", 1)
    assert (g3["handfuls"], g3["bags"], g3["chests"]) == (0, 0, 1)

    # Optional Coins mode: 9 Coins + 1 -> 1 Handful
    gc = adjust_daggerheart_gold({"coins": 9, "handfuls": 0, "bags": 0, "chests": 0, "use_coins": True}, "coins", 1)
    assert (gc["coins"], gc["handfuls"], gc["bags"], gc["chests"]) == (0, 1, 0, 0)

    # Manual non-converting mode
    gm = adjust_daggerheart_gold(
        {"coins": 0, "handfuls": 9, "bags": 0, "chests": 0, "use_coins": False},
        "handfuls",
        1,
        auto_convert=False,
    )
    assert (gm["handfuls"], gm["bags"]) == (10, 0)


def test_daggerheart_rest_downtime_mechanics():
    base = DaggerheartCharacter(
        name="Mirella",
        level=3,  # Tier 2
        hp_marked=4,
        hp_max=6,
        stress_marked=5,
        stress_max=6,
        armor_slots_marked=3,
        hope_current=1,
        conditions=[{"name": "Vulnerable", "is_temporary": True}, {"name": "Cursed", "is_temporary": False}],
    ).model_dump(mode="json")

    after_short = apply_rest(
        base,
        "short",
        {"moves": ["tend_wounds", "prepare_party"], "tend_wounds_roll": 3},
        style=SheetStyle.DAGGERHEART,
    )
    assert after_short["short_rests_since_long"] == 1
    assert after_short["hp_marked"] == 1
    assert after_short["hope_current"] == 3

    after_long = apply_rest(
        after_short,
        "long",
        {"moves": ["tend_all_wounds", "clear_all_stress"]},
        style=SheetStyle.DAGGERHEART,
    )
    assert after_long["short_rests_since_long"] == 0
    assert after_long["hp_marked"] == 0
    assert after_long["stress_marked"] == 0
    assert [c["name"] for c in after_long["conditions"]] == ["Cursed"]


def test_daggerheart_card_system_config_and_license_isolation():
    assert system_family_for(SheetStyle.DAGGERHEART) == SystemFamily.DAGGERHEART
    dh_cfg = card_system_for(SheetStyle.DAGGERHEART)
    ds_cfg = card_system_for(SheetStyle.DRAW_STEEL)
    assert dh_cfg is not None and ds_cfg is not None
    assert dh_cfg.zone_spec("loadout").max_cards == 5
    assert dh_cfg.zone_spec("vault").max_cards is None
    assert dh_cfg.zone_spec("active").max_cards is None
    assert dh_cfg.license_footer == DAGGERHEART_DPCGL_FOOTER
    assert "DPCGL" in dh_cfg.license_footer
    assert "DRAW STEEL" not in dh_cfg.license_footer
    assert "DPCGL" not in (ds_cfg.license_footer or "")


async def test_daggerheart_seeding_loadout_cap_swap_export_and_backup(db_session, test_user):
    await run_ingestion_in_session(db_session, str(DAGGERHEART_DATA_DIR))
    owner = UserContext.from_user(test_user)

    # Create a Hope & Fear Warlock with Dread domain, Emberkin ancestry, Duneborne community, Vampire transformation
    char = await create_character(
        db_session,
        "Vespera Ashveil",
        SheetStyle.DAGGERHEART,
        owner,
        hero_class="Warlock",
        subclass="Pact of the Endless",
        ancestry="Emberkin",
        community="Duneborne",
        transformation="Vampire",
        pronouns="she/her",
        level=2,
    )
    assert char.character_data["domains"] == ["Dread", "Grace"]
    assert char.character_data["spellcast_trait"] == "Presence"
    assert char.character_data["class_resource_name"] == "Favor"
    assert char.character_data["class_resource_current"] == 3
    assert char.character_data["class_resource_die_label"] == "Patron Die"
    assert char.character_data["class_resource_die"] == "d6"
    # Official Warlock starting traits (+1 Agi, -1 Str, 0 Fin, +1 Ins, +2 Pre, 0 Kno)
    assert (
        char.character_data["agility"],
        char.character_data["strength"],
        char.character_data["finesse"],
        char.character_data["instinct"],
        char.character_data["presence"],
        char.character_data["knowledge"],
    ) == (1, -1, 0, 1, 2, 0)

    # Level 5 Bard gets d8 Rally Die; Call of the Slayer Warrior gets d6 Slayer Dice
    bard5 = await create_character(
        db_session,
        "Lyra",
        SheetStyle.DAGGERHEART,
        owner,
        hero_class="Bard",
        subclass="Wordsmith",
        level=5,
    )
    assert bard5.character_data["class_resource_name"] == "Rally Die"
    assert bard5.character_data["class_resource_die"] == "d8"

    slayer = await create_character(
        db_session,
        "Krag",
        SheetStyle.DAGGERHEART,
        owner,
        hero_class="Warrior",
        subclass="Call of the Slayer",
        level=1,
    )
    assert slayer.character_data["class_resource_name"] == "Slayer Dice"
    assert slayer.character_data["class_resource_die"] == "d6"

    # Starter Heritage & Feature cards auto-seeded into `active` zone (0 Loadout slots used!)
    starter = await list_character_cards(db_session, char.id, owner)
    starter_titles = {c.title for c in starter}
    assert {"Pact of the Endless", "Emberkin", "Duneborne", "Vampire"}.issubset(starter_titles)
    assert all(c.zone == "active" for c in starter)

    # Fetch 6 Dread Domain cards from official catalog
    dread_cards = await list_global_cards(
        db_session,
        owner,
        source=SheetStyle.DAGGERHEART.value,
        card_type="domain",
        category="Dread",
    )
    assert len(dread_cards) == 21

    # Add first 5 -> all land in `loadout`
    added_loadout = []
    for gc in dread_cards[:5]:
        cc = await add_card_from_catalog(db_session, char.id, gc.id, owner)
        assert cc.zone == "loadout"
        added_loadout.append(cc)

    # Explicit 6th add into `loadout` must fail (cap = 5)
    with pytest.raises(CardServiceError, match="full"):
        await add_card_from_catalog(db_session, char.id, dread_cards[5].id, owner, zone="loadout")

    # Implicit 6th add (zone=None) automatically overflows into `vault`
    sixth = await add_card_from_catalog(db_session, char.id, dread_cards[5].id, owner)
    assert sixth.zone == "vault"

    # Atomic swap between Vault card and Loadout card
    swapped_in, swapped_out = await swap_character_card_zones(
        db_session, sixth.id, added_loadout[0].id, owner
    )
    assert swapped_in.zone == "loadout"
    assert swapped_out.zone == "vault"

    # Custom DM card saved publicly to Card Library
    custom = await create_character_card(
        db_session,
        char.id,
        CharacterCardCreate(
            card_type="loot",
            subtype="Item",
            category="Campaign Relic",
            title="Lantern of Dying Stars",
            cost="1 Hope",
            body_md="Reveals hidden Dread spirits within Far range.",
            zone="active",
            uses_current=3,
            uses_max=3,
        ),
        owner,
        save_to_library=True,
        library_is_public=True,
    )
    assert custom.zone == "active"

    # Rest via service layer
    rested = await rest_character(
        db_session, char.id, "short", {"moves": ["prepare_party"]}, owner
    )
    assert rested.character_data["hope_current"] == 4

    # Export -> Import round-trip preserves character_data + all cards & zones
    exported = await export_character(db_session, char.id, owner)
    assert exported["style"] == SheetStyle.DAGGERHEART.value
    assert len(exported["cards"]) == len(starter) + 6 + 1

    imported = await import_character(
        db_session,
        "Vespera Imported",
        SheetStyle.DAGGERHEART,
        exported["character_data"],
        owner,
        version=exported["version"],
        cards=exported["cards"],
    )
    imp_cards = await list_character_cards(db_session, imported.id, owner)
    assert len(imp_cards) == len(exported["cards"])
    assert sum(1 for c in imp_cards if c.zone == "loadout") == 5
    assert sum(1 for c in imp_cards if c.zone == "vault") == 1

    # Full DB Backup & Restore round-trip
    env = await create_backup(db_session, include_passwords=True)
    summary = await restore_backup(db_session, env, mode=RestoreMode.REPLACE, force=True)
    assert summary.characters_inserted >= 2
    assert summary.character_addons_inserted >= len(exported["cards"]) * 2


async def test_daggerheart_example_character_import_roundtrip(db_session, test_user):
    """Ensure `examples/Vespera Ashveil (Daggerheart).json` imports cleanly with all cards, allies & notes."""
    example_path = Path(__file__).resolve().parents[1] / "examples" / "Vespera Ashveil (Daggerheart).json"
    assert example_path.exists()
    envelope = json.loads(example_path.read_text(encoding="utf-8"))
    owner = UserContext.from_user(test_user)

    rec = await import_character(
        db_session,
        envelope["name"],
        SheetStyle(envelope["style"]),
        envelope["character_data"],
        owner,
        version=envelope["version"],
        allies=envelope.get("allies"),
        notes=envelope.get("notes"),
        cards=envelope.get("cards"),
    )
    assert rec.style == SheetStyle.DAGGERHEART
    assert rec.name == "Vespera Ashveil"
    cards = await list_character_cards(db_session, rec.id, owner)
    assert sum(1 for c in cards if c.zone == "loadout") == 5
    assert sum(1 for c in cards if c.zone == "vault") == 1
    assert sum(1 for c in cards if c.zone == "active") == 4
    vd = get_builder(DaggerheartCharacter(**rec.character_data)).build()
    assert vd["top_bar"]["tier"] == 2
    assert vd["vitals"]["major_threshold"] == 6 + 2 + 2  # Improved Mage Robes (6) + Lvl (2) + Enchanted Presence (+2)
    assert vd["vitals"]["severe_threshold"] == 15 + 2 + 2
    assert "Enchanted +2" in vd["vitals"]["major_threshold_tooltip"]
    assert vd["combat"]["primary_weapon"]["damage_scaled"] == "2d6+3 mag"


def test_daggerheart_passive_equipment_modifiers_shields_weapons_and_armor():
    """Verify passive feature modifiers from shields, weapons, and armor apply automatically with tooltips."""
    # 1. Warlock Level 1 + Leather Armor (6/13, score 3) + Shadowblade (Primary) + Fighting Cloak (Secondary: Padded +2)
    warlock = DaggerheartCharacter(
        name="Nyx",
        hero_class="Warlock",
        subclass="Pact of the Endless",
        spellcast_trait="Presence",
        level=1,
        evasion_base=11,
        presence=2,
        finesse=1,
        active_armor=DaggerheartArmor(
            name="Leather Armor", tier=1, base_major=6, base_severe=13, base_armor_score=3, feature=""
        ),
        primary_weapon=DaggerheartWeapon(
            name="Shadowblade",
            category="Primary",
            tier=1,
            trait="Finesse",
            range="Melee",
            damage="d8 phy",
            burden="One-Handed",
            feature="Otherworldly: On a successful attack, you can deal physical or magic damage.",
        ),
        secondary_weapon=DaggerheartWeapon(
            name="Fighting Cloak",
            category="Secondary",
            tier=1,
            trait="Agility",
            range="Melee",
            damage="d4 phy",
            burden="One-Handed",
            feature="Padded: +2 to damage thresholds",
        ),
    )
    vd_w = get_builder(warlock).build()
    assert vd_w["vitals"]["major_threshold"] == 6 + 1 + 2  # 9
    assert vd_w["vitals"]["severe_threshold"] == 13 + 1 + 2  # 16
    assert vd_w["vitals"]["major_equip_bonus"] == 2
    assert vd_w["vitals"]["severe_equip_bonus"] == 2
    assert "Fighting Cloak (Padded +2)" in vd_w["vitals"]["major_threshold_tooltip"]
    assert "Fighting Cloak (Padded +2)" in vd_w["vitals"]["severe_threshold_tooltip"]

    # 2. Shields: Round Shield (Protective +1 Armor Score) & Tower Shield (Barrier +2 Armor Score; −1 Evasion)
    with_round = warlock.model_copy(
        update={
            "secondary_weapon": DaggerheartWeapon(
                name="Round Shield",
                category="Secondary",
                tier=1,
                trait="Strength",
                range="Melee",
                damage="d4 phy",
                burden="One-Handed",
                feature="Protective: +1 to Armor Score",
            )
        }
    )
    vd_rs = get_builder(with_round).build()
    assert vd_rs["vitals"]["armor_score"] == 4
    assert vd_rs["top_bar"]["armor_score"] == 4
    assert "Round Shield (Protective +1)" in vd_rs["vitals"]["armor_score_tooltip"]
    assert vd_rs["vitals"]["major_threshold"] == 6 + 1  # Fighting Cloak unequipped

    with_tower = warlock.model_copy(
        update={
            "secondary_weapon": DaggerheartWeapon(
                name="Tower Shield",
                category="Secondary",
                tier=1,
                trait="Strength",
                range="Melee",
                damage="d6 phy",
                burden="One-Handed",
                feature="Barrier: +2 to Armor Score; −1 to Evasion",
            )
        }
    )
    vd_ts = get_builder(with_tower).build()
    assert vd_ts["vitals"]["armor_score"] == 5
    assert vd_ts["vitals"]["evasion"] == 10
    assert vd_ts["top_bar"]["evasion"] == 10
    assert "Tower Shield (Barrier +2)" in vd_ts["vitals"]["armor_score_tooltip"]
    assert "Tower Shield (Barrier −1)" in vd_ts["vitals"]["evasion_tooltip"]

    # 3. Spiked Shield (Double Duty), Paired Shortsword, Reliable + Trusty, Bravesword, Bonded, Sharpwing
    fighter = DaggerheartCharacter(
        name="Bram",
        hero_class="Warrior",
        level=5,
        proficiency=2,
        evasion_base=11,
        agility=2,
        strength=2,
        active_armor=DaggerheartArmor(
            name="Full Plate Armor",
            tier=1,
            base_major=8,
            base_severe=17,
            base_armor_score=4,
            feature="Very Heavy: −2 to Evasion; −1 to Agility",
        ),
        primary_weapon=DaggerheartWeapon(
            name="Broadsword",
            category="Primary",
            tier=1,
            trait="Agility",
            range="Melee",
            damage="d8 phy",
            burden="One-Handed",
            feature="Reliable: +1 to attack rolls",
        ),
        secondary_weapon=DaggerheartWeapon(
            name="Spiked Shield",
            category="Secondary",
            tier=2,
            trait="Strength",
            range="Melee",
            damage="d6 phy",
            burden="One-Handed",
            feature="Double Duty: +1 to Armor Score; +1 to primary weapon damage within Melee range",
        ),
        inventory_weapons=[
            # Stowed backup weapon must NOT apply passive modifiers!
            DaggerheartWeapon(
                name="Legendary Tower Shield",
                category="Secondary",
                tier=4,
                trait="Strength",
                range="Melee",
                damage="d6+6 phy",
                burden="One-Handed",
                feature="Barrier: +5 to Armor Score; −1 to Evasion.",
            )
        ],
    )
    vd_f = get_builder(fighter).build()
    assert vd_f["vitals"]["evasion"] == 9  # 11 - 2 (Full Plate); stowed Tower Shield ignored
    assert vd_f["vitals"]["armor_score"] == 5  # 4 + 1 (Spiked Shield)
    assert vd_f["traits_map"]["agility"] == 1  # 2 - 1 (Full Plate)
    agil_entry = next(t for t in vd_f["traits"] if t["key"] == "agility")
    assert agil_entry["equip_bonus"] == -1
    assert "Full Plate Armor (Very Heavy −1)" in agil_entry["tooltip"]
    # Primary Broadsword uses effective Agility (+1) + Reliable (+1) = +2 attack mod
    pw = vd_f["combat"]["primary_weapon"]
    assert pw["trait_mod"] == "+1"
    assert pw["attack_bonus"] == 1
    assert pw["attack_mod_display"] == "+2"
    assert len(pw["conditional_damage_bonuses"]) == 1
    assert pw["conditional_damage_bonuses"][0]["label"] == "+1 dmg (Melee)"

    # Trusty + Bravesword (Severe-only +3) + ASCII hyphen custom feature
    trusty_build = fighter.model_copy(
        update={
            "active_armor": DaggerheartArmor(
                name="Gambeson Armor", tier=1, base_major=5, base_severe=11, base_armor_score=3, feature="Flexible: +1 to Evasion"
            ),
            "primary_weapon": DaggerheartWeapon(
                name="Bravesword",
                category="Primary",
                tier=3,
                trait="Strength",
                range="Melee",
                damage="d10+4 phy",
                burden="Two-Handed",
                feature="Brave: -1 to Evasion; +3 to Severe damage threshold",
            ),
            "secondary_weapon": DaggerheartWeapon(
                name="Tinker's Hammer",
                category="Secondary",
                tier=3,
                trait="Finesse",
                range="Melee",
                damage="d6+2 phy",
                burden="One-Handed",
                feature="Trusty: +1 to attack rolls made with your primary weapon",
            ),
        }
    )
    vd_tb = get_builder(trusty_build).build()
    assert vd_tb["vitals"]["evasion"] == 11  # 11 + 1 (Flexible) - 1 (Brave)
    assert vd_tb["vitals"]["major_threshold"] == 5 + 5  # unchanged
    assert vd_tb["vitals"]["severe_threshold"] == 11 + 5 + 3  # +3 Severe only
    assert vd_tb["combat"]["primary_weapon"]["attack_bonus"] == 1

    # Bonded (+Level damage) & Sharpwing (+Agility damage)
    bonded_c = DaggerheartCharacter(
        name="Zara",
        level=8,
        proficiency=3,
        agility=3,
        primary_weapon=DaggerheartWeapon(
            name="Fusion Gloves",
            category="Primary",
            tier=4,
            trait="Knowledge",
            range="Very Far",
            damage="d6+9 mag",
            burden="Two-Handed",
            feature="Bonded: Gain a bonus to your damage rolls equal to your level.",
        ),
        secondary_weapon=DaggerheartWeapon(
            name="Flickerfly Blade",
            category="Primary",
            tier=3,
            trait="Agility",
            range="Melee",
            damage="d8+5 phy",
            burden="One-Handed",
            feature="Sharpwing: Gain a bonus to your damage rolls equal to your Agility.",
        ),
    )
    vd_b = get_builder(bonded_c).build()
    assert vd_b["combat"]["primary_weapon"]["damage_scaled"] == "3d6+17 mag"
    assert vd_b["combat"]["secondary_weapon"]["damage_scaled"] == "3d8+8 phy"

    # 4. Special Armors: Savior Chainmail (Difficult), Granminster's Finery (Magnificent),
    #    Rune-Forged Exosuit (Attuned), Irontree Breastplate (Reinforced)
    savior = DaggerheartCharacter(
        name="Paladin",
        evasion_base=10,
        agility=1,
        strength=2,
        finesse=0,
        instinct=1,
        presence=1,
        knowledge=0,
        active_armor=DaggerheartArmor(
            name="Savior Chainmail",
            tier=4,
            base_major=18,
            base_severe=48,
            base_armor_score=8,
            feature="Difficult: −1 to all character traits and Evasion",
        ),
    )
    vd_sav = get_builder(savior).build()
    assert vd_sav["vitals"]["evasion"] == 9
    assert vd_sav["traits_map"] == {
        "agility": 0, "strength": 1, "finesse": -1, "instinct": 0, "presence": 0, "knowledge": -1
    }

    mag_armor = DaggerheartCharacter(
        name="Noble",
        presence=3,
        active_armor=DaggerheartArmor(
            name="Granminster's Finery",
            tier=3,
            base_major=12,
            base_severe=28,
            base_armor_score=5,
            feature="Magnificent: Gain a bonus to your Armor Score equal to your Presence.",
        ),
    )
    assert get_builder(mag_armor).build()["vitals"]["armor_score"] == 8

    attuned = DaggerheartCharacter(
        name="Exo",
        level=8,  # Tier 4
        active_armor=DaggerheartArmor(
            name="Rune-Forged Exosuit",
            tier=4,
            base_major=15,
            base_severe=35,
            base_armor_score=6,
            feature="Attuned: The maximum number of domain cards in your loadout is reduced by one, but you gain a bonus to your damage thresholds equal to your tier.",
        ),
    )
    vd_att = get_builder(attuned).build()
    assert vd_att["vitals"]["major_threshold"] == 15 + 8 + 4
    assert vd_att["vitals"]["severe_threshold"] == 35 + 8 + 4
    assert vd_att["vitals"]["loadout_max"] == 4

    reinforced_unmarked = DaggerheartCharacter(
        name="Iron",
        level=2,
        armor_slots_marked=3,
        active_armor=DaggerheartArmor(
            name="Irontree Breastplate Armor",
            tier=2,
            base_major=9,
            base_severe=20,
            base_armor_score=4,
            feature="Reinforced: When you mark your last Armor Slot, increase your damage thresholds by +2 until you clear at least 1 Armor Slot.",
        ),
    )
    assert get_builder(reinforced_unmarked).build()["vitals"]["major_threshold"] == 9 + 2
    reinforced_full = reinforced_unmarked.model_copy(update={"armor_slots_marked": 4})
    vd_rf = get_builder(reinforced_full).build()
    assert vd_rf["vitals"]["major_threshold"] == 9 + 2 + 2
    assert vd_rf["vitals"]["severe_threshold"] == 20 + 2 + 2
    assert "all armor slots marked" in vd_rf["vitals"]["major_threshold_tooltip"]

    # 5. Non-passive / active / adversary-targeting features must NOT cause false positives
    non_passive = DaggerheartCharacter(
        name="CheckFalsePositives",
        level=4,
        evasion_base=11,
        active_armor=DaggerheartArmor(
            name="Resonant Harness",
            tier=4,
            base_major=14,
            base_severe=32,
            base_armor_score=5,
            feature="Vitreous: When you would take Severe or greater damage, you can mark 2 Armor Slots to negate that damage. If you do, you gain a −5 penalty to your damage thresholds until you choose to repair your armor as a downtime move.",
        ),
        primary_weapon=DaggerheartWeapon(
            name="Twisted Dagger",
            category="Primary",
            tier=1,
            trait="Knowledge",
            range="Melee",
            damage="d8 phy",
            burden="One-Handed",
            feature="Piercing: Damage dealt with this weapon treats the target’s Major threshold as having a −2 penalty.",
        ),
        secondary_weapon=DaggerheartWeapon(
            name="Buckler",
            category="Secondary",
            tier=3,
            trait="Agility",
            range="Melee",
            damage="d4+4 phy",
            burden="One-Handed",
            feature="Deflecting: When you are attacked, you can mark an Armor Slot to gain a bonus to your Evasion equal to your available Armor Score against the attack.",
        ),
    )
    vd_np = get_builder(non_passive).build()
    assert vd_np["vitals"]["evasion"] == 11
    assert vd_np["vitals"]["armor_score"] == 5
    assert vd_np["vitals"]["major_threshold"] == 14 + 4
    assert vd_np["vitals"]["severe_threshold"] == 32 + 4


async def test_beastbound_companion_seeding_training_and_rest(db_session, test_user):
    """Beastbound Companion seeds 2 Experiences, derives Training bonuses (Aware, Resilient, Light in the Dark), and clears Stress on rest."""
    from app.schemas.daggerheart import (
        DaggerheartCompanion,
        DaggerheartCompanionTraining,
        DaggerheartExperience,
    )
    from app.services.character_mechanics import apply_rest

    owner = UserContext(
        id=test_user.id,
        username=test_user.username,
        email=test_user.email,
        role=UserRole.STANDARD,
        is_active=True,
    )

    # 1. Seeding a new Beastbound Ranger auto-enables companion & seeds 2 starter +2 Experiences
    rec = await create_character(
        db_session,
        "Kaelen",
        SheetStyle.DAGGERHEART,
        owner,
        hero_class="Ranger",
        subclass="Beastbound",
        level=2,
    )
    seeded = DaggerheartCharacter.model_validate(rec.character_data)
    assert seeded.companion.enabled is True
    assert len(seeded.companion.experiences) == 2
    assert all(e.modifier == 2 for e in seeded.companion.experiences)
    assert seeded.companion.training.aware == 0

    # 2. Legacy companion JSON without `training` parses backward-compatibly
    legacy_char = DaggerheartCharacter.model_validate(
        {
            "name": "LegacyRanger",
            "hero_class": "Ranger",
            "subclass": "Beastbound",
            "companion": {
                "enabled": True,
                "name": "Fang",
                "species": "Wolf",
                "evasion": 10,
                "stress_marked": 1,
                "stress_max": 3,
                "attack_name": "Bite",
                "attack_range": "Melee",
                "damage_die": "d6",
                "experiences": [],
            },
        }
    )
    assert legacy_char.companion.training.resilient == 0
    assert legacy_char.companion.training.light_in_the_dark is False

    # 3. Derived builder math: Aware (+2 Evasion each), Resilient (+1 Max Stress each),
    #    Light in the Dark (+1 Hope slot => 7 max), and Proficiency-scaled damage die
    trained = DaggerheartCharacter(
        name="Kaelen",
        hero_class="Ranger",
        subclass="Beastbound",
        level=5,
        proficiency=2,
        hope_current=7,
        scars=0,
        companion=DaggerheartCompanion(
            enabled=True,
            name="Bramble",
            species="Timber Wolf",
            evasion=10,
            stress_marked=2,
            stress_max=3,
            attack_name="Savage Bite",
            attack_range="Very Close",
            damage_die="d8",
            experiences=[DaggerheartExperience(id="ce1", name="Loyal Until the End", modifier=3)],
            training=DaggerheartCompanionTraining(
                aware=2,
                resilient=2,
                light_in_the_dark=True,
                vicious=1,
                intelligent=1,
                armored=True,
                intelligent_choices=["ce1"],
                vicious_choices=["die"],
            ),
        ),
    )
    vd = get_builder(trained).build()
    assert vd["vitals"]["hope_max"] == 7
    assert vd["vitals"]["hope_total_slots"] == 7
    assert vd["vitals"]["hope_light_in_the_dark"] is True
    assert vd["top_bar"]["hope_max"] == 7
    assert vd["top_bar"]["hope_current"] == 7

    cv = vd["companion"]
    assert cv["evasion"] == 14  # 10 + 2*2 (Aware)
    assert "Aware (×2) +4" in cv["evasion_tooltip"]
    assert cv["stress_max"] == 5  # 3 + 2 (Resilient)
    assert cv["stress_remaining"] == 3
    assert "Resilient +2" in cv["stress_tooltip"]
    assert cv["damage_scaled"] == "2d8 phy"
    assert cv["training_total"] == 8

    # 4. Short Rest clear_stress clears an equal amount on companion; Prepare caps at 7 with Light in the Dark
    d = trained.model_dump()
    d["stress_marked"] = 4
    d["hope_current"] = 6
    d["companion"]["stress_marked"] = 4
    after_short = apply_rest(
        d,
        "short",
        {"moves": ["clear_stress", "prepare"], "clear_stress_roll": 2},
        style=SheetStyle.DAGGERHEART,
    )
    assert after_short["stress_marked"] == 2
    assert after_short["companion"]["stress_marked"] == 2
    assert after_short["hope_current"] == 7

    # 5. Long Rest: clear_all_stress clears companion stress; without it, a fled companion returns with 1 Stress cleared
    fled = trained.model_dump()
    fled["companion"]["stress_marked"] = 5  # full (3 + 2 Resilient)
    after_long_no_stress = apply_rest(
        fled,
        "long",
        {"moves": ["tend_all_wounds", "repair_all_armor"]},
        style=SheetStyle.DAGGERHEART,
    )
    assert after_long_no_stress["companion"]["stress_marked"] == 4

    after_long_clear = apply_rest(
        fled,
        "long",
        {"moves": ["tend_all_wounds", "clear_all_stress"]},
        style=SheetStyle.DAGGERHEART,
    )
    assert after_long_clear["companion"]["stress_marked"] == 0


async def test_daggerheart_official_guide_defaults_and_stance_tiers(db_session, test_user):
    """All 13 Daggerheart classes match official Character Guide recommended traits, Hope & Fear defaults, and Martial Stance Tier 1-4 data."""
    from app.schemas.daggerheart import DAGGERHEART_CLASS_DEFAULTS

    owner = UserContext.from_user(test_user)

    # Every class must use the official starting array {-1, 0, 0, +1, +1, +2}
    for cls_name, info in DAGGERHEART_CLASS_DEFAULTS.items():
        traits = info["recommended_traits"]
        assert sorted(traits.values()) == [-1, 0, 0, 1, 1, 2], f"{cls_name} traits array mismatch: {traits}"

    # Spot-check all 6 classes corrected against official Core & Hope & Fear Character Guides
    assert DAGGERHEART_CLASS_DEFAULTS["Warlock"]["recommended_traits"] == {
        "agility": 1, "strength": -1, "finesse": 0, "instinct": 1, "presence": 2, "knowledge": 0
    }
    assert DAGGERHEART_CLASS_DEFAULTS["Assassin"]["recommended_traits"] == {
        "agility": 2, "strength": -1, "finesse": 1, "instinct": 0, "presence": 0, "knowledge": 1
    }
    assert DAGGERHEART_CLASS_DEFAULTS["Assassin"]["spellcast_by_subclass"]["Executioners Guild"] == "Agility"
    assert DAGGERHEART_CLASS_DEFAULTS["Brawler"]["recommended_traits"] == {
        "agility": 1, "strength": 1, "finesse": 0, "instinct": 2, "presence": 0, "knowledge": -1
    }
    assert DAGGERHEART_CLASS_DEFAULTS["Witch"]["recommended_traits"] == {
        "agility": 0, "strength": -1, "finesse": 0, "instinct": 2, "presence": 1, "knowledge": 1
    }
    assert DAGGERHEART_CLASS_DEFAULTS["Seraph"]["recommended_traits"] == {
        "agility": 0, "strength": 2, "finesse": 0, "instinct": 1, "presence": 1, "knowledge": -1
    }
    assert DAGGERHEART_CLASS_DEFAULTS["Warrior"]["recommended_traits"] == {
        "agility": 2, "strength": 1, "finesse": 0, "instinct": 1, "presence": -1, "knowledge": 0
    }

    # Level 5 Warlock gets d8 Patron Die & 3 starting Favor
    w5 = await create_character(
        db_session, "Morgath", SheetStyle.DAGGERHEART, owner, hero_class="Warlock", subclass="Pact of the Wrathful", level=5
    )
    assert w5.character_data["class_resource_current"] == 3
    assert w5.character_data["class_resource_die"] == "d8"

    # Brawler: Martial Artist gets Focus (max 6) + Combo Die d4; Juggernaut gets Combo Die d4 without Focus
    ma = await create_character(
        db_session, "Taro", SheetStyle.DAGGERHEART, owner, hero_class="Brawler", subclass="Martial Artist", level=1
    )
    assert ma.character_data["class_resource_name"] == "Focus"
    assert ma.character_data["class_resource_max"] == 6
    assert ma.character_data["class_resource_die"] == "d4"

    jug = await create_character(
        db_session, "Brick", SheetStyle.DAGGERHEART, owner, hero_class="Brawler", subclass="Juggernaut", level=1
    )
    assert jug.character_data["class_resource_name"] == ""
    assert jug.character_data["class_resource_die"] == "d4"

    # Martial Stances catalog has 4 stances per Tier (Tier 1..4) and no stray 'TIER N' parse artifacts
    raw = json.loads((DAGGERHEART_DATA_DIR / "cards_forms_stances.json").read_text(encoding="utf-8"))
    stances = [it for it in raw["items"] if it.get("card_type") == "martial_stance"]
    assert len(stances) == 16
    by_tier: dict[int, list[str]] = {}
    for st in stances:
        assert "TIER " not in st["body_md"]
        assert st["category"] == f"Tier {st['level']}"
        by_tier.setdefault(int(st["level"]), []).append(st["title"])
    assert {t: len(names) for t, names in by_tier.items()} == {1: 4, 2: 4, 3: 4, 4: 4}
    assert "Anchored" in by_tier[2]
    assert "Grappling" in by_tier[3]
    assert "Crushing" in by_tier[4]


def test_daggerheart_martial_stances_beastforms_brawler_unarmed_and_patron():
    """Active Martial Stances, Druid Beastforms, Brawler unarmed Evasion, and Warlock Patron fields compute cleanly."""
    # 1. Brawler unarmed I Am the Weapon (+1 Evasion when no Active Weapons equipped)
    brawler = DaggerheartCharacter(
        name="Taro",
        hero_class="Brawler",
        subclass="Martial Artist",
        level=2,
        proficiency=2,
        evasion_base=10,
        active_armor=DaggerheartArmor(
            name="Leather Armor", tier=1, base_major=6, base_severe=13, base_armor_score=3
        ),
        known_stances=["Reliable", "Aggressive", "Anchored"],
    )
    vd_unarmed = get_builder(brawler).build()
    assert vd_unarmed["vitals"]["evasion"] == 11  # 10 + 1 unarmed
    assert "I Am the Weapon" in vd_unarmed["vitals"]["evasion_tooltip"]

    # Equipping a weapon drops unarmed bonus; Aggressive gives -1 Evasion; Anchored gives +2 Thresholds; Reliable gives +1 atk
    with_wpn = brawler.model_copy(
        update={
            "primary_weapon": DaggerheartWeapon(
                name="Quarterstaff", category="Primary", tier=1, trait="Instinct", range="Melee", damage="d8 phy"
            ),
            "instinct": 2,
            "active_stance": "Reliable",
        }
    )
    vd_rel = get_builder(with_wpn).build()
    assert vd_rel["vitals"]["evasion"] == 10
    assert vd_rel["combat"]["primary_weapon"]["attack_bonus"] == 1
    assert vd_rel["combat"]["primary_weapon"]["attack_mod_display"] == "+3"
    assert "Stance: Reliable (+1)" in vd_rel["combat"]["primary_weapon"]["attack_tooltip"]

    vd_agg = get_builder(brawler.model_copy(update={"active_stance": "Aggressive"})).build()
    assert vd_agg["vitals"]["evasion"] == 10  # 10 + 1 unarmed - 1 Aggressive
    assert "Stance: Aggressive" in vd_agg["vitals"]["evasion_tooltip"]

    vd_anc = get_builder(brawler.model_copy(update={"active_stance": "Anchored"})).build()
    assert vd_anc["vitals"]["major_threshold"] == 6 + 2 + 2  # base 6 + lvl 2 + Anchored 2
    assert vd_anc["vitals"]["severe_threshold"] == 13 + 2 + 2
    assert "Stance: Anchored (+2)" in vd_anc["vitals"]["major_threshold_tooltip"]

    # 2. Druid Beastform auto-applies Trait + Evasion + Proficiency-scaled attack (and Thick Hide for Powerful Beast)
    druid = DaggerheartCharacter(
        name="Sylva",
        hero_class="Druid",
        subclass="Warden of the Elements",
        level=3,
        proficiency=2,
        evasion_base=10,
        strength=0,
        active_armor=DaggerheartArmor(
            name="Leather Armor", tier=1, base_major=6, base_severe=13, base_armor_score=3
        ),
        active_beastform="Pack Predator",
    )
    vd_pp = get_builder(druid).build()
    assert vd_pp["vitals"]["evasion"] == 11  # 10 + 1
    assert vd_pp["traits_map"]["strength"] == 2  # 0 + 2
    assert vd_pp["active_beastform_info"]["damage_scaled"] == "2d8+2 phy"
    assert "Beastform: Pack Predator (+1)" in vd_pp["vitals"]["evasion_tooltip"]

    vd_pb = get_builder(druid.model_copy(update={"active_beastform": "Powerful Beast"})).build()
    assert vd_pb["traits_map"]["strength"] == 3
    assert vd_pb["vitals"]["major_threshold"] == 6 + 3 + 2  # Thick Hide +2
    assert "Thick Hide +2" in vd_pb["vitals"]["major_threshold_tooltip"]

    # 3. Warlock Patron Name & Sphere of Influence
    w = DaggerheartCharacter(
        name="Vespera",
        hero_class="Warlock",
        patron_name="Ashen Sovereign",
        patron_sphere="Darkness & Secrets",
    )
    assert w.patron_name == "Ashen Sovereign"
    assert w.patron_sphere == "Darkness & Secrets"


async def test_daggerheart_narrative_templates_card_token_clear_and_draw_steel_card_roundtrip(db_session, test_user):
    """Verify seeded Background/Connections/Biography templates, clearing card token trackers, and Draw Steel + Daggerheart card export/import roundtrip."""
    from app.schemas.daggerheart import (
        DAGGERHEART_BACKGROUND_TEMPLATE,
        DAGGERHEART_BIOGRAPHY_TEMPLATE,
        DAGGERHEART_CONNECTIONS_TEMPLATE,
    )
    from app.ui.middleware import _is_public

    owner = UserContext.from_user(test_user)

    # 1. Unauthenticated /favicon.ico and /_static/donjon-tower.svg must both be public (fixes /login favicon redirect!)
    assert _is_public("/favicon.ico") is True
    assert _is_public("/_static/donjon-tower.svg") is True
    assert _is_public("/login") is True

    # 2. Newly seeded Daggerheart character gets Markdown starter templates for Background, Connections & Biography
    dh = await create_character(
        db_session,
        "Akvan Test",
        SheetStyle.DAGGERHEART,
        owner,
        hero_class="Warlock",
        subclass="Pact of the Endless",
        level=1,
    )
    assert dh.character_data["background_md"] == DAGGERHEART_BACKGROUND_TEMPLATE
    assert dh.character_data["connections_md"] == DAGGERHEART_CONNECTIONS_TEMPLATE
    assert dh.character_data["biography_md"] == DAGGERHEART_BIOGRAPHY_TEMPLATE

    # 3. Card token tracker can be added and cleanly removed back to None/None
    card = await create_character_card(
        db_session,
        dh.id,
        CharacterCardCreate(
            card_type="domain",
            subtype="Spell",
            category="Dread",
            title="Umbral Veil",
            level=1,
            cost="Recall 1",
            zone="loadout",
            body_md="Place tokens on this card.",
            uses_current=None,
            uses_max=None,
        ),
        owner,
    )
    with_tok = await update_character_card(db_session, card.id, CharacterCardUpdate(uses_current=2), owner)
    assert with_tok.uses_current == 2
    cleared = await update_character_card(
        db_session, card.id, CharacterCardUpdate(uses_current=None, uses_max=None), owner
    )
    assert cleared.uses_current is None
    assert cleared.uses_max is None

    # 4. Draw Steel export -> import roundtrip preserves all cards too
    ds = await create_character(db_session, "Kael DrawSteel", SheetStyle.DRAW_STEEL, owner)
    await create_character_card(
        db_session,
        ds.id,
        CharacterCardCreate(
            card_type="ability",
            subtype="Main Action",
            category="Fury",
            title="Brutal Slam",
            level=1,
            cost="Signature",
            zone="pinned",
            body_md="Strike hard and push 2.",
        ),
        owner,
    )
    ds_env = await export_character(db_session, ds.id, owner)
    assert any(c["title"] == "Brutal Slam" for c in ds_env["cards"])
    ds_re = await import_character(
        db_session,
        "Kael Imported",
        SheetStyle.DRAW_STEEL,
        ds_env["character_data"],
        owner,
        version=ds_env["version"],
        allies=ds_env.get("allies"),
        notes=ds_env.get("notes"),
        cards=ds_env.get("cards"),
    )
    ds_cards = await list_character_cards(db_session, ds_re.id, owner)
    assert any(c.title == "Brutal Slam" and c.zone == "pinned" for c in ds_cards)
