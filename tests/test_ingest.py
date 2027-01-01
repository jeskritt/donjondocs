"""
AI Helper Docstring
Purpose: Integration tests for the JSON catalog ingest pipeline covering classes, armor, weapons, equipment, skills, idempotent upserts, and armor AC stat extraction (base_ac, dex_cap, is_shield).
Interactions:
- Tracks against async `session.execute` queries from `conftest.py`. Operates directly over `app.cli.ingest.py`.
"""

import json
import os
import tempfile

import pytest
from sqlalchemy import select

from app.cli.ingest import ingest_file, ingest_json_file, normalize_attribute
from app.models.char_sheet import (
    GlobalArmor,
    GlobalClass,
    GlobalItem,
    GlobalSkill,
    GlobalWeapon,
)
from app.schemas.char_sheet_global import SheetStyle


def _write_json_catalog(payload: dict) -> str:
    tf = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8")
    try:
        json.dump(payload, tf)
        return tf.name
    finally:
        tf.close()


def test_normalize_attribute():
    assert normalize_attribute("Strength") == "STR"
    assert normalize_attribute("dex") == "DEX"
    assert normalize_attribute("Vigor") == "VIG"
    assert normalize_attribute("Technology") == "TEC"
    assert normalize_attribute("Willpower") == "WIL"
    assert normalize_attribute(None) is None


@pytest.mark.asyncio
async def test_ingest_classes_phb2014(db_session):
    filepath = _write_json_catalog({
        "style": SheetStyle.DND5E.value,
        "kind": "classes",
        "items": [
            {
                "name": "Fighter",
                "hit_dice": "d10",
                "primary_ability": "Strength",
                "saving_throws": "Strength, Constitution",
                "proficiencies": "All armor, shields, simple and martial weapons",
            },
            {
                "name": "Wizard",
                "hit_dice": "d6",
                "primary_ability": "Intelligence",
                "saving_throws": "Intelligence, Wisdom",
                "proficiencies": "Daggers, darts, slings, quarterstaffs, light crossbows",
            },
        ],
    })
    try:
        await ingest_file(db_session, filepath)

        fighter = (await db_session.execute(
            select(GlobalClass).where(GlobalClass.name == "Fighter")
        )).scalars().first()
        assert fighter is not None
        assert fighter.source == "Dungeons & Dragons 5e"
        assert fighter.owner_id is None
        assert fighter.hit_dice == "d10"

        wizard = (await db_session.execute(
            select(GlobalClass).where(GlobalClass.name == "Wizard")
        )).scalars().first()
        assert wizard is not None
        assert wizard.hit_dice == "d6"
        assert wizard.source == "Dungeons & Dragons 5e"
    finally:
        os.remove(filepath)


@pytest.mark.asyncio
async def test_ingest_armor_a5e(db_session):
    filepath = _write_json_catalog({
        "style": SheetStyle.A5E.value,
        "kind": "armor",
        "items": [
            {
                "name": "Chain Mail",
                "type": "Heavy",
                "value": "75 gp",
                "armor_class": "16",
                "strength_requirement": "13",
                "disadvantage_on_stealth": "Yes",
                "weight": "55 lb.",
                "notes": "-",
            },
            {
                "name": "Leather",
                "type": "Light",
                "value": "10 gp",
                "armor_class": "11 + Dex modifier",
                "strength_requirement": "-",
                "disadvantage_on_stealth": None,
                "weight": "10 lb.",
                "notes": "-",
            },
        ],
    })
    try:
        await ingest_json_file(db_session, filepath)

        chain_mail = (await db_session.execute(
            select(GlobalArmor).where(GlobalArmor.name == "Chain Mail")
        )).scalars().first()
        assert chain_mail is not None
        assert chain_mail.source == "Level Up: Advanced 5e"
        assert chain_mail.armor_class == "16"
        assert chain_mail.strength_requirement == "13"
        assert chain_mail.disadvantage_on_stealth == "Yes"
        assert chain_mail.owner_id is None

        leather = (await db_session.execute(
            select(GlobalArmor).where(GlobalArmor.name == "Leather")
        )).scalars().first()
        assert leather is not None
    finally:
        os.remove(filepath)


@pytest.mark.asyncio
async def test_ingest_weapon_voidrunner(db_session):
    filepath = _write_json_catalog({
        "style": SheetStyle.VOIDRUNNER.value,
        "kind": "weapons",
        "items": [
            {
                "name": "Laser pistol",
                "type": "Light Firearm; laser",
                "value": "70 cr",
                "range": "40/100",
                "damage": "2d4 radiant",
                "weight": "2 lbs.",
                "notes": "Ammunition (range 40/100), reload (20 shots), simple",
            }
        ],
    })
    try:
        await ingest_json_file(db_session, filepath)

        laser = (await db_session.execute(
            select(GlobalWeapon).where(GlobalWeapon.name == "Laser pistol")
        )).scalars().first()
        assert laser is not None
        assert laser.source == "Voidrunner"
        assert laser.damage == "2d4 radiant"
        assert laser.range == "40/100"
        assert laser.owner_id is None
    finally:
        os.remove(filepath)


@pytest.mark.asyncio
async def test_ingest_weapon_phb2014(db_session):
    filepath = _write_json_catalog({
        "style": SheetStyle.DND5E.value,
        "kind": "weapons",
        "items": [
            {
                "name": "Longsword",
                "type": "Martial Melee",
                "value": "15 gp",
                "damage": "1d8 slashing",
                "weight": "3 lb.",
                "notes": "Versatile (1d10)",
            }
        ],
    })
    try:
        await ingest_json_file(db_session, filepath)

        longsword = (await db_session.execute(
            select(GlobalWeapon).where(GlobalWeapon.name == "Longsword")
        )).scalars().first()
        assert longsword is not None
        assert longsword.source == "Dungeons & Dragons 5e"
        assert longsword.damage == "1d8 slashing"
        assert longsword.notes == "Versatile (1d10)"
        assert longsword.owner_id is None
    finally:
        os.remove(filepath)


@pytest.mark.asyncio
async def test_ingest_equipment_shadowdark(db_session):
    filepath = _write_json_catalog({
        "style": SheetStyle.SHADOWDARK.value,
        "kind": "equipment",
        "items": [{"name": "Torch", "value": "1 gp", "weight": "1 lb."}],
    })
    try:
        await ingest_json_file(db_session, filepath)

        torch = (await db_session.execute(
            select(GlobalItem).where(GlobalItem.name == "Torch")
        )).scalars().first()
        assert torch is not None
        assert torch.source == "Shadowdark RPG"
        assert torch.value == "1 gp"
        assert torch.owner_id is None
    finally:
        os.remove(filepath)


@pytest.mark.asyncio
async def test_ingest_equipment_type_and_effects_columns(db_session):
    """Equipment JSON rows may carry structured or text Type + Effects."""
    filepath = _write_json_catalog({
        "style": SheetStyle.UM5.value,
        "kind": "equipment",
        "items": [
            {
                "name": "4-wheel ATV",
                "value": "$500",
                "weight": "-",
                "type": "Vehicle",
                "effects": {"summary": "Cap 2; Speed 30 ft.; HP 20; Size M"},
            }
        ],
    })
    try:
        await ingest_json_file(db_session, filepath)
        atv = (await db_session.execute(
            select(GlobalItem).where(GlobalItem.name == "4-wheel ATV")
        )).scalars().first()
        assert atv is not None
        assert atv.source == "Ultramodern 5e"
        assert atv.value == "$500"
        assert atv.type == "Vehicle"
        assert "Speed 30 ft." in (atv.effects or "")
    finally:
        os.remove(filepath)


@pytest.mark.asyncio
async def test_ingest_unknown_kind_skipped(db_session, capsys):
    """An unrecognized JSON catalog kind should be skipped with a print message."""
    filepath = _write_json_catalog({
        "style": SheetStyle.DND5E.value,
        "kind": "unknown_kind",
        "items": [{"name": "Foo"}],
    })
    try:
        counts = await ingest_json_file(db_session, filepath)
        captured = capsys.readouterr()
        assert counts == {"inserted": 0, "updated": 0}
        assert "Skipping unknown JSON catalog kind" in captured.out
    finally:
        os.remove(filepath)


@pytest.mark.asyncio
async def test_ingest_skills_phb2014(db_session):
    """Skills catalogs populate GlobalSkill with example_uses + normalized attribute codes."""
    filepath = _write_json_catalog({
        "style": SheetStyle.DND5E.value,
        "kind": "skills",
        "items": [
            {
                "name": "Athletics",
                "attribute": "Strength",
                "example_uses": "Climbing, swimming, jumping.",
                "specialties": "",
            },
            {
                "name": "Arcana",
                "attribute": "Intelligence",
                "example_uses": "Recall lore about spells and magical traditions.",
                "specialties": "Runes, Planes",
            },
        ],
    })
    try:
        await ingest_json_file(db_session, filepath)

        ath = (await db_session.execute(
            select(GlobalSkill).where(GlobalSkill.name == "Athletics")
        )).scalars().first()
        assert ath is not None
        assert ath.attribute == "STR"
        assert "Climbing" in (ath.example_uses or "")
        assert ath.owner_id is None

        arc = (await db_session.execute(
            select(GlobalSkill).where(GlobalSkill.name == "Arcana")
        )).scalars().first()
        assert arc is not None
        assert arc.attribute == "INT"
        assert arc.specialties == "Runes, Planes"
    finally:
        os.remove(filepath)


@pytest.mark.asyncio
async def test_ingest_upsert_updates_existing_row(db_session):
    """Running ingest twice with the same name+source should update, not duplicate."""
    payloads = [
        {
            "style": SheetStyle.DND5E.value,
            "kind": "classes",
            "items": [{
                "name": "Ranger",
                "hit_dice": "d10",
                "primary_ability": "Dexterity",
                "saving_throws": "Strength, Dexterity",
                "proficiencies": "Light+medium armor, shields, simple+martial weapons",
            }],
        },
        {
            "style": SheetStyle.DND5E.value,
            "kind": "classes",
            "items": [{
                "name": "Ranger",
                "hit_dice": "d10",
                "primary_ability": "Dexterity & Wisdom",
                "saving_throws": "Strength, Dexterity",
                "proficiencies": "Light+medium armor, shields, simple+martial weapons",
            }],
        },
    ]

    for payload in payloads:
        filepath = _write_json_catalog(payload)
        try:
            await ingest_json_file(db_session, filepath)
        finally:
            os.remove(filepath)

    rangers = (await db_session.execute(
        select(GlobalClass).where(GlobalClass.name == "Ranger")
    )).scalars().all()
    assert len(rangers) == 1
    assert rangers[0].primary_ability == "Dexterity & Wisdom"


# ---------------------------------------------------------------------------
# Armor AC numerics come through ingest
# ---------------------------------------------------------------------------

def test_parse_armor_stats_light_uncapped():
    from app.cli.ingest import parse_armor_stats
    assert parse_armor_stats("Light", "11", "-") == (11, None, False)


def test_parse_armor_stats_medium_capped_at_two():
    from app.cli.ingest import parse_armor_stats
    assert parse_armor_stats("Medium", "12", "2") == (12, 2, False)


def test_parse_armor_stats_heavy_cap_zero():
    from app.cli.ingest import parse_armor_stats
    assert parse_armor_stats("Heavy", "18", "0") == (18, 0, False)


def test_parse_armor_stats_shield_from_type():
    from app.cli.ingest import parse_armor_stats
    assert parse_armor_stats("Shield", "2", "-") == (2, None, True)


def test_parse_armor_stats_a5e_shield_plus_prefix():
    from app.cli.ingest import parse_armor_stats
    assert parse_armor_stats("Shield", "+2", "-") == (2, None, True)


def test_parse_armor_stats_a5e_light_unlimited():
    from app.cli.ingest import parse_armor_stats
    assert parse_armor_stats("Light", "11", "Unlimited") == (11, None, False)


def test_parse_armor_stats_shadowdark_flex_format():
    from app.cli.ingest import parse_armor_stats
    assert parse_armor_stats("-", "11 + DEX mod", "-") == (11, None, False)
    assert parse_armor_stats("-", "15", "-") == (15, 0, False)


@pytest.mark.asyncio
async def test_ingest_armor_populates_ac_numerics(db_session):
    filepath = _write_json_catalog({
        "style": SheetStyle.DND5E.value,
        "kind": "armor",
        "items": [
            {"name": "Leather", "type": "Light", "value": "10 gp", "armor_class": "11", "max_dex": "-"},
            {"name": "Plate", "type": "Heavy", "value": "1500 gp", "armor_class": "18", "max_dex": "0", "strength_requirement": "15", "disadvantage_on_stealth": "Yes"},
            {"name": "Shield", "type": "Shield", "value": "10 gp", "armor_class": "2", "max_dex": "-"},
        ],
    })
    try:
        await ingest_json_file(db_session, filepath)

        rows = (await db_session.execute(select(GlobalArmor))).scalars().all()
        by_name = {r.name: r for r in rows}

        assert by_name["Leather"].base_ac == 11
        assert by_name["Leather"].dex_cap is None
        assert by_name["Leather"].is_shield is False

        assert by_name["Plate"].base_ac == 18
        assert by_name["Plate"].dex_cap == 0

        assert by_name["Shield"].is_shield is True
        assert by_name["Shield"].base_ac == 2
    finally:
        os.remove(filepath)


@pytest.mark.asyncio
async def test_ingest_supersedes_reference_in_place_without_duplicates(db_session):
    """Updating a catalog entry with `supersedes_reference` repoints the old seeded row
    in-place (preserving UUID) and removes stale duplicates if both already exist."""
    old_path = _write_json_catalog({
        "style": SheetStyle.UM5.value,
        "kind": "classes",
        "items": [
            {
                "name": "Grounder",
                "hit_dice": "d10",
                "primary_ability": "Strength",
                "saving_throws": "Strength, Dexterity",
                "proficiencies": "All armor",
                "reference": "UM5 REDUX 1.2",
            },
            {
                "name": "Magus",
                "hit_dice": "d6",
                "primary_ability": "Vigor",
                "saving_throws": "Intelligence, Vigor",
                "proficiencies": "Simple weapons",
                "reference": "UM5 REDUX 1.2",
            },
        ],
    })
    new_path = _write_json_catalog({
        "style": SheetStyle.UM5.value,
        "kind": "classes",
        "items": [
            {
                "name": "Grounder",
                "hit_dice": "d10",
                "primary_ability": "Strength or Dexterity",
                "saving_throws": "Strength, Dexterity",
                "proficiencies": "All armour, shields; Simple weapons",
                "description": "Updated Martial Manual Grounder",
                "reference": "UM5 Martial Manual",
                "supersedes_reference": "UM5 REDUX 1.2",
            },
            {
                "name": "Magus",
                "hit_dice": "d6",
                "primary_ability": "Vigor",
                "saving_throws": "Intelligence, Vigor",
                "proficiencies": "Simple weapons",
                "reference": "UM5 REDUX 1.2",
            },
        ],
    })
    try:
        await ingest_json_file(db_session, old_path)
        await db_session.commit()
        old_grounder = (await db_session.execute(
            select(GlobalClass).where(GlobalClass.name == "Grounder")
        )).scalars().one()
        original_id = old_grounder.id

        await ingest_json_file(db_session, new_path)
        await db_session.commit()

        grounders = (await db_session.execute(
            select(GlobalClass).where(GlobalClass.name == "Grounder")
        )).scalars().all()
        assert len(grounders) == 1
        assert grounders[0].id == original_id
        assert grounders[0].reference == "UM5 Martial Manual"
        assert grounders[0].description == "Updated Martial Manual Grounder"

        # Preserved non-superseded class untouched
        magus = (await db_session.execute(
            select(GlobalClass).where(GlobalClass.name == "Magus")
        )).scalars().one()
        assert magus.reference == "UM5 REDUX 1.2"
    finally:
        os.remove(old_path)
        os.remove(new_path)
