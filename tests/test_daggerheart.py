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
    assert vd["combat"]["primary_weapon"]["damage_scaled"] == "2d6+3 mag"
