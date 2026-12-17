"""Tests for Rare Spell support (DB column, CharacterSpell, builder, and upgraded spell picker filters)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from app.builders import get_builder
from app.cli.ingest import ingest_json_file
from app.rule_systems import SheetStyle
from app.schemas.char_sheet_specific import CharacterSpell
from tests.test_builders import create_mock_character
from app.services.global_items_service import (
    extract_spell_classes,
    extract_spell_levels,
    extract_spell_schools,
    filter_spell_catalog_rows,
    format_spell_picker_label,
    list_classes,
    list_combat_maneuvers,
    list_destinies,
    list_spells,
    normalize_spell_level,
)


def _fake_spell(**kwargs):
    defaults = {
        "name": "Acid Arrow",
        "level": "2",
        "school": "Evocation",
        "classes": "Sorcerer, Wizard",
        "reference": "A5e AG",
        "source": SheetStyle.A5E.value,
        "rare": False,
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_spell_picker_extractors_and_default_rare_exclusion():
    rows = [
        _fake_spell(name="Acid Splash", level="0", school="Conjuration", classes="Sorcerer, wizard", reference="A5e AG", rare=False),
        _fake_spell(name="Accelerando", level="4", school="Transmutation", classes="Bard", reference="A5e AG", rare=False),
        _fake_spell(
            name="Brother Joney's Raucous Accelerando",
            level="4",
            school="Transmutation",
            classes="Bard",
            reference="A5e SotT",
            rare=True,
        ),
        _fake_spell(
            name="Acid Rain",
            level="8",
            school="Conjuration",
            classes="Cleric, druid, Pactweaver",
            reference="A5e SotT",
            rare=False,
        ),
    ]

    assert normalize_spell_level("Cantrip") == "0"
    assert normalize_spell_level("0") == "0"
    assert normalize_spell_level("4") == "4"

    levels = extract_spell_levels(rows)
    assert list(levels.keys()) == ["__all__", "0", "4", "8"]
    assert levels["0"] == "Cantrip"
    assert levels["4"] == "Level 4"

    classes = extract_spell_classes(rows)
    assert "Pactweaver" in classes
    assert "Wizard" in classes
    assert "Bard" in classes

    schools = extract_spell_schools(rows)
    assert list(schools.keys()) == ["__all__", "Conjuration", "Transmutation"]

    # Default rarity='standard' excludes rare spells
    std_only = filter_spell_catalog_rows(rows)
    assert [r.name for r in std_only] == ["Acid Splash", "Accelerando", "Acid Rain"]

    # rarity='all' includes both standard and rare
    all_rows = filter_spell_catalog_rows(rows, rarity="all")
    assert len(all_rows) == 4
    assert any(r.rare for r in all_rows)

    # rarity='rare' returns only rare spells
    rare_only = filter_spell_catalog_rows(rows, rarity="rare")
    assert [r.name for r in rare_only] == ["Brother Joney's Raucous Accelerando"]

    # Combined filters: Level + Class + School + Book
    pw = filter_spell_catalog_rows(rows, level="8", spell_class="Pactweaver", school="Conjuration", book="A5e SotT")
    assert [r.name for r in pw] == ["Acid Rain"]


def test_format_spell_picker_label_marks_rare_spells():
    std_row = _fake_spell(name="Accelerando", level="4", school="Transmutation", reference="A5e AG", rare=False)
    rare_row = _fake_spell(
        name="Brother Joney's Raucous Accelerando",
        level="4",
        school="Transmutation",
        reference="A5e SotT",
        rare=True,
    )
    cantrip_row = _fake_spell(name="Acid Splash", level="0", school="Conjuration", reference="A5e AG", rare=False)

    assert format_spell_picker_label(std_row, show_ref=True) == "Accelerando (Lvl 4 · Transmutation · A5e AG)"
    assert (
        format_spell_picker_label(rare_row, show_ref=True)
        == "Brother Joney's Raucous Accelerando (Rare · Lvl 4 · Transmutation · A5e SotT)"
    )
    assert format_spell_picker_label(cantrip_row, show_ref=False) == "Acid Splash (Cantrip · Conjuration)"


def test_character_spell_rare_roundtrip_and_builder_view():
    # Legacy spell dict without `rare` defaults cleanly to False
    legacy = CharacterSpell.model_validate({"name": "Bless", "level": 1})
    assert legacy.rare is False

    rare_sp = CharacterSpell(
        name="Brother Joney's Raucous Accelerando",
        level=4,
        school="Transmutation",
        rare=True,
        prepared=True,
    )
    cs = create_mock_character(SheetStyle.A5E)
    cs.spells = [legacy, rare_sp]
    cs = type(cs)(**cs.model_dump())
    vd = get_builder(cs).build()
    by_name = {s["name"]: s for s in vd["magic"]["spells"]}
    assert by_name["Bless"]["rare"] is False
    assert by_name["Brother Joney's Raucous Accelerando"]["rare"] is True


async def test_ingest_global_spell_rare_flag(db_session, tmp_path):
    payload = {
        "style": SheetStyle.A5E.value,
        "kind": "spells",
        "items": [
            {
                "name": "Acid Rain",
                "level": "8",
                "school": "Conjuration",
                "classes": "Cleric, Druid, Sorcerer",
                "casting_time": "1 action",
                "range": "Long",
                "duration": "1 minute",
                "ritual": False,
                "concentration": False,
                "reference": "A5e SotT",
                "description": "Acidic rain falls.",
            },
            {
                "name": "Eridna's Selective Acid Rain",
                "level": "8",
                "school": "Conjuration",
                "classes": "Cleric, Druid, Sorcerer",
                "casting_time": "1 action",
                "range": "Long",
                "duration": "1 minute",
                "ritual": False,
                "concentration": False,
                "rare": True,
                "reference": "A5e SotT",
                "description": "**Rare Spell Variant of Acid Rain.** Creatures you choose are unaffected.",
            },
        ],
    }
    p = tmp_path / "spells_sott_sample.json"
    p.write_text(json.dumps(payload), encoding="utf-8")

    counts = await ingest_json_file(db_session, str(p))
    await db_session.commit()
    assert counts == {"inserted": 2, "updated": 0}

    rows = await list_spells(db_session, SheetStyle.A5E)
    by_name = {r.name: r for r in rows}
    assert by_name["Acid Rain"].rare is False
    assert by_name["Eridna's Selective Acid Rain"].rare is True


async def test_a5e_step2_official_catalogs_ingest_and_filter(db_session):
    a5e_dir = Path(__file__).resolve().parents[1] / "data" / "a5e"
    for fn in (
        "classes.json",
        "destinies.json",
        "combat_maneuvers.json",
        "maneuvers_pets.json",
        "spells.json",
        "spells_rare_ag.json",
        "spells_ddg.json",
        "spells_planestrider.json",
        "spells_sott.json",
    ):
        await ingest_json_file(db_session, str(a5e_dir / fn))
    await db_session.commit()

    classes = {c.name: c for c in await list_classes(db_session, SheetStyle.A5E)}
    assert len(classes) == 16
    assert classes["Pactweaver"].reference == "A5e SotT"
    assert classes["Pactweaver"].hit_dice == "d8"
    assert classes["Savant"].reference == "A5e ZEITGEIST"
    assert classes["Savant"].primary_ability == "Intelligence"

    destinies = {d.name: d for d in await list_destinies(db_session, SheetStyle.A5E)}
    assert len(destinies) == 20
    assert {
        "Prophecy", "Slayer", "Darkness", "Death", "Fire", "Ice", "Light",
        "Return to Glory", "Preservation", "Foundation",
    } <= set(destinies.keys())

    maneuvers = await list_combat_maneuvers(db_session, SheetStyle.A5E)
    beast_unity = [m for m in maneuvers if m.tradition == "Beast Unity"]
    assert len(beast_unity) == 14
    assert any(m.name == "Shove" for m in maneuvers)

    all_spells = await list_spells(db_session, SheetStyle.A5E)
    std_spells = filter_spell_catalog_rows(all_spells, rarity="standard")
    rare_spells = filter_spell_catalog_rows(all_spells, rarity="rare")
    assert len(std_spells) >= 485
    assert len(rare_spells) >= 600

    pw_std = filter_spell_catalog_rows(all_spells, spell_class="Pactweaver", rarity="standard")
    assert len(pw_std) >= 60
    assert any(s.name == "Ancestral Ward" for s in pw_std)
    assert any(s.name == "Unseen Servant" for s in pw_std)
    assert any(s.name == "Magic Map" for s in pw_std)
