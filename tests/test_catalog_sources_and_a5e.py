"""Integration & unit tests for multi-system/source-book catalog tagging and A5e/Voidrunner expansions."""

from __future__ import annotations

from pathlib import Path
import json

from app.cli.ingest import run_ingestion_in_session
from app.models.char_sheet import GlobalAbility, GlobalCombatManeuver, GlobalSpell
from app.rule_systems import (
    SheetStyle,
    compatible_catalog_styles,
    short_label_for_style,
)
from app.services.admin_service import get_global_source_book_stats
from app.services.backup_service import _prepare_global_row
from app.services.combat_parser import parse_combat_stats
from app.services.global_items_service import (
    list_combat_maneuvers,
    list_source_books,
    list_spells,
    list_weapons,
)
from app.services.stat_block_library import list_ally_presets
from app.user_context import UserContext
from app.user_roles import UserRole

REPO_DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def test_compatible_catalog_styles_and_short_labels():
    a5e_general = compatible_catalog_styles(SheetStyle.A5E, "monsters")
    assert a5e_general[0] == SheetStyle.A5E
    assert SheetStyle.DND5E_2024 in a5e_general
    assert SheetStyle.DND5E in a5e_general
    assert SheetStyle.VOIDRUNNER in a5e_general
    assert SheetStyle.DAGGERHEART not in a5e_general
    assert SheetStyle.SHADOWDARK not in a5e_general

    # Maneuvers cross-share strictly between A5e and Voidrunner.
    assert compatible_catalog_styles(SheetStyle.A5E, "combat_maneuvers") == (
        SheetStyle.A5E,
        SheetStyle.VOIDRUNNER,
    )
    assert compatible_catalog_styles(SheetStyle.VOIDRUNNER, "combat_maneuvers") == (
        SheetStyle.VOIDRUNNER,
        SheetStyle.A5E,
    )
    assert compatible_catalog_styles(SheetStyle.DAGGERHEART, "monsters") == (
        SheetStyle.DAGGERHEART,
    )
    assert short_label_for_style(SheetStyle.DND5E_2024) == "5e '24"
    assert short_label_for_style(SheetStyle.A5E) == "A5e"


def test_backup_prepare_global_row_coerces_null_reference():
    row = _prepare_global_row({"id": "x", "name": "Legacy Sword", "reference": None})
    assert row["reference"] == ""


async def test_same_name_coexistence_across_source_books_and_cross_system_filtering(
    db_session, test_user, tmp_path
):
    # Two books in the SAME system with colliding monster & spell names must coexist cleanly.
    book_a = {
        "style": SheetStyle.A5E.value,
        "kind": "abilities",
        "items": [
            {
                "name": "Goblin",
                "description": "Small Humanoid (CR 1/4) — AC 15, HP 7",
                "reference": "A5e MM",
                "features": {
                    "stat_block_only": True,
                    "ally_type": "Monster",
                    "cr": "1/4",
                    "stat_block_md": "> ## Goblin\n> *Small Humanoid (CR 1/4)*\n> - **Armor Class** 15\n> - **Hit Points** 7",
                },
            }
        ],
    }
    book_b = {
        "style": SheetStyle.A5E.value,
        "kind": "abilities",
        "items": [
            {
                "name": "Goblin",
                "description": "Small Humanoid (CR 1/2) — AC 14, HP 12",
                "reference": "Kobold Press: Tome of Beasts",
                "features": {
                    "stat_block_only": True,
                    "ally_type": "Monster",
                    "cr": "1/2",
                    "stat_block_md": "> ## Goblin\n> *Small Humanoid (CR 1/2)*\n> - **Armor Class** 14\n> - **Hit Points** 12",
                },
            }
        ],
    }
    book_dnd = {
        "style": SheetStyle.DND5E_2024.value,
        "kind": "abilities",
        "items": [
            {
                "name": "Goblin",
                "description": "Small Fey (CR 1/4) — AC 15, HP 10",
                "reference": "SRD 5.2",
                "features": {
                    "stat_block_only": True,
                    "ally_type": "Monster",
                    "cr": "1/4",
                    "stat_block_md": "> ## Goblin\n> *Small Fey (CR 1/4)*\n> - **Armor Class** 15\n> - **Hit Points** 10",
                },
            }
        ],
    }
    (tmp_path / "a.json").write_text(json.dumps(book_a), encoding="utf-8")
    (tmp_path / "b.json").write_text(json.dumps(book_b), encoding="utf-8")
    (tmp_path / "c.json").write_text(json.dumps(book_dnd), encoding="utf-8")

    rep1 = await run_ingestion_in_session(db_session, str(tmp_path))
    assert rep1["inserted"] == 3
    rep2 = await run_ingestion_in_session(db_session, str(tmp_path))
    assert rep2["inserted"] == 0
    assert rep2["updated"] == 3

    owner = UserContext.from_user(test_user)

    # Default: current system (A5e), all source books -> both A5e Goblins present with distinct source-book labels!
    a5e_presets = await list_ally_presets(db_session, SheetStyle.A5E, owner)
    assert len(a5e_presets) == 2
    assert {p.source_book for p in a5e_presets} == {"A5e MM", "Kobold Press: Tome of Beasts"}
    assert len({p.label for p in a5e_presets}) == 2

    # Source-book filter narrows cleanly to 1 book.
    only_kp = await list_ally_presets(
        db_session, SheetStyle.A5E, owner, references=["Kobold Press: Tome of Beasts"]
    )
    assert len(only_kp) == 1
    assert only_kp[0].source_book == "Kobold Press: Tome of Beasts"

    # Cross-system mixing (A5e + D&D 2024) returns all 3 Goblins with distinct labels!
    mixed = await list_ally_presets(
        db_session,
        SheetStyle.A5E,
        owner,
        include_styles=[SheetStyle.A5E, SheetStyle.DND5E_2024],
    )
    assert len(mixed) == 3
    assert {p.source_book for p in mixed} == {"A5e MM", "Kobold Press: Tome of Beasts", "SRD 5.2"}
    assert len({p.label for p in mixed}) == 3

    # Source book discovery helper returns sorted distinct books.
    books = await list_source_books(
        db_session, GlobalAbility, [SheetStyle.A5E, SheetStyle.DND5E_2024], owner_id=test_user.id
    )
    assert books == ["A5e MM", "Kobold Press: Tome of Beasts", "SRD 5.2"]


async def test_a5e_and_voidrunner_expanded_catalogs_and_errata(db_session, test_user):
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR))
    owner = UserContext.from_user(test_user)

    # --- A5e Monsters (MM1 + MM2) ---
    a5e_presets = await list_ally_presets(db_session, SheetStyle.A5E, owner)
    mm1 = [p for p in a5e_presets if p.source_book == "A5e MM"]
    mm2 = [p for p in a5e_presets if p.source_book == "A5e MM2"]
    assert len(mm1) >= 650
    assert len(mm2) >= 250

    # Verify MM1 Elite & Legendary parsing
    aboleth = next(p for p in mm1 if p.name == "Aboleth")
    assert parse_combat_stats(aboleth.body_md, SheetStyle.A5E)["cr"] == "11"
    anc_aboleth = next(p for p in mm1 if p.name == "Ancient Aboleth")
    assert (anc_aboleth.extra_meta or {}).get("monster_role") == "elite"
    assert parse_combat_stats(anc_aboleth.body_md, SheetStyle.A5E)["monster_role"] == "elite"

    # Verify MM2 Horde, Heroic, and Variant monsters (including MM1-inherited Great Wyrms)
    horde_mm2 = [p for p in mm2 if (p.extra_meta or {}).get("monster_role") == "horde"]
    heroic_mm2 = [p for p in mm2 if (p.extra_meta or {}).get("monster_role") == "heroic"]
    assert len(horde_mm2) >= 45
    assert len(heroic_mm2) >= 20
    nimbus = next(p for p in heroic_mm2 if "Guardian Nimbus" in p.name)
    assert "Heroic Advancement" in nimbus.body_md
    assert "Level 1:" in nimbus.body_md
    assert parse_combat_stats(nimbus.body_md, SheetStyle.A5E)["monster_role"] == "heroic"

    # Spot-check MM2 variant stat overrides (Elite, Horde, Heroic, and MM1-base Great Wyrm)
    mouthless = next(p for p in mm2 if p.name == "The Mouthless One")
    ml_stats = parse_combat_stats(mouthless.body_md, SheetStyle.A5E)
    assert ml_stats["cr"] == "26" and ml_stats["hp_max"] == 630 and ml_stats["monster_role"] == "elite"

    citizen = next(p for p in mm2 if p.name == "Arcanocordyceps Citizen")
    cit_stats = parse_combat_stats(citizen.body_md, SheetStyle.A5E)
    assert cit_stats["cr"] == "2" and cit_stats["hp_max"] == 12 and cit_stats["monster_role"] == "horde"

    earth_gw = next(p for p in mm2 if p.name == "Earth Great Wyrm")
    egw_stats = parse_combat_stats(earth_gw.body_md, SheetStyle.A5E)
    assert egw_stats["cr"] == "24" and egw_stats["hp_max"] == 851 and egw_stats["monster_role"] == "elite"

    wdh = next(p for p in heroic_mm2 if p.name == "Wing Devil Henchman")
    assert "Level 1:" in wdh.body_md and "Level 10:" in wdh.body_md

    # --- A5e Maneuvers (AG + GPG Annuals 2022-2025 + MoAR Complete + Martial Artistry, deduped) ---
    a5e_mans = await list_combat_maneuvers(db_session, SheetStyle.A5E, owner_id=test_user.id)
    man_books = {m.reference for m in a5e_mans}
    assert {"A5e AG", "GPG Annual 2022", "GPG Annual 2023", "GPG Annual 2024", "GPG Annual 2025", "MoAR Complete", "Martial Artistry"} <= man_books
    assert len(a5e_mans) >= 440

    # Verify deduplication: Arcane Knight is in GPG Annual 2022 (not duplicated in Martial Artistry)
    ak_refs = {m.reference for m in a5e_mans if (m.tradition or "").lower() == "arcane knight"}
    assert ak_refs == {"GPG Annual 2022"}

    # Verify MoAR Errata (Jan 2025) on Magical Reserves maneuver
    mag_res = next(m for m in a5e_mans if m.name == "Magical Reserves")
    assert "cannot be reduced or prevented" in (mag_res.description or "").lower()

    # --- A5e Spells (AG + GPG Annuals 2022-2025 + MoAR Complete) ---
    a5e_spells = await list_spells(db_session, SheetStyle.A5E, owner_id=test_user.id)
    spell_books = {s.reference for s in a5e_spells}
    assert {"A5e AG", "GPG Annual 2022", "GPG Annual 2023", "GPG Annual 2024", "GPG Annual 2025", "MoAR Complete"} <= spell_books
    assert len(a5e_spells) >= 550

    # Verify MoAR Errata on Ventriloquism & Razor Whirlwind
    vent = next(s for s in a5e_spells if s.name == "Ventriloquism" and s.reference == "MoAR Complete")
    assert "30" in (vent.range or "")
    razor = next(s for s in a5e_spells if s.name == "Razor Whirlwind" and s.reference == "MoAR Complete")
    assert "Dexterity" in (razor.description or "")

    # --- Voidrunner Alien Bestiary & Variants ---
    vr_presets = await list_ally_presets(db_session, SheetStyle.VOIDRUNNER, owner)
    assert len(vr_presets) >= 80
    assert any(p.name == "Astral Whale" for p in vr_presets)
    assert any(p.name == "Behemoth Tyrant" for p in vr_presets)
    ext_cmd = next(p for p in vr_presets if p.name == "Exterminator Commander")
    ext_stats = parse_combat_stats(ext_cmd.body_md, SheetStyle.VOIDRUNNER)
    assert ext_stats["cr"] == "6" and ext_stats["hp_max"] == 234 and ext_stats["monster_role"] == "elite"
    vm_alpha = next(p for p in vr_presets if p.name == "Voidmaw Alpha")
    assert parse_combat_stats(vm_alpha.body_md, SheetStyle.VOIDRUNNER)["hp_max"] == 90
    assert any(p.name == "Engineer" for p in vr_presets)
    assert any(p.name == "Saboteur" for p in vr_presets)

    # --- Cross-system A5e + D&D 2024 monsters & A5e + Voidrunner maneuvers ---
    mixed_presets = await list_ally_presets(
        db_session,
        SheetStyle.A5E,
        owner,
        include_styles=[SheetStyle.A5E, SheetStyle.DND5E_2024],
    )
    assert any(p.source_book == "SRD 5.2" for p in mixed_presets)
    assert any(p.source_book == "A5e MM2" for p in mixed_presets)

    # --- Admin Source-Book Breakdown ---
    admin_ctx = UserContext(
        id=test_user.id,
        username=test_user.username,
        email=test_user.email,
        role=UserRole.ADMIN,
        is_active=True,
    )
    book_stats = await get_global_source_book_stats(db_session, admin_ctx)
    assert any(r["source"] == SheetStyle.A5E.value and r["reference"] == "A5e MM2" and r["abilities"] >= 150 for r in book_stats)
    assert any(r["source"] == SheetStyle.A5E.value and r["reference"] == "MoAR Complete" and r["spells"] >= 110 for r in book_stats)
