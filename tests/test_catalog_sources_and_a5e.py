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
    list_items,
    list_source_books,
    list_spells,
    list_weapons,
)
from app.services.stat_block_library import (
    apply_monster_templates_and_scaling,
    apply_um5_traits_and_minion,
    list_ally_presets,
    list_monster_templates,
    list_um5_adversary_traits,
)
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


async def test_um5_xenobestiary_adversary_traits_and_minion_helpers(db_session, test_user):
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR))
    owner = UserContext.from_user(test_user)

    # 1. Xenobestiary + REDUX adversaries & vehicles ingested without trait leakage
    um5_presets = await list_ally_presets(db_session, SheetStyle.UM5, owner)
    xeno = [p for p in um5_presets if p.source_book == "UM5 Xenobestiary"]
    redux = [p for p in um5_presets if p.source_book == "UM5 REDUX 1.2"]
    assert len(xeno) == 406
    assert len(redux) >= 20
    assert all(p.ally_type != "Trait" for p in um5_presets)

    # Vehicles & Mechs are available as Vehicle presets; Drones as Drone presets
    assert sum(1 for p in xeno if p.ally_type == "Vehicle") >= 70
    assert sum(1 for p in xeno if p.ally_type == "Drone") >= 25

    # Basic Combatant comes from Xenobestiary (not duplicated in REDUX 1.2) with explicit minion stats
    bc_matches = [p for p in um5_presets if p.name == "Basic Combatant"]
    assert len(bc_matches) == 1
    bc = bc_matches[0]
    assert bc.source_book == "UM5 Xenobestiary"
    assert (bc.extra_meta or {}).get("minion_ac") == 14
    assert (bc.extra_meta or {}).get("minion_hp") == 5
    bc_parsed = parse_combat_stats(bc.body_md, SheetStyle.UM5)
    assert bc_parsed["ac"] == 15 and bc_parsed["hp_max"] == 22

    # 2. Adversary Traits / Templates catalog
    traits = await list_um5_adversary_traits(db_session, owner_id=test_user.id)
    assert len(traits) == 129
    trait_by_name = {t["name"]: t for t in traits}
    assert {
        "Adversary Trait",
        "Animyst Trait",
        "Additional Equipment",
        "Bespoke Customization",
        "Martial Discipline",
        "Antecedent Mutation",
        "Grenade",
    } <= {t["category"] for t in traits}
    assert trait_by_name["Juggernaut"]["ac_delta"] == 2
    assert "psychic" in trait_by_name["Psionic"]["resistances"].lower()
    assert trait_by_name["Energy Shield (TL5, CR+1)"]["cr_delta"] == 1
    assert trait_by_name["Animyst: Ape"]["hp_per_hd"] == 2

    # 3. Apply listed Minion stats + Juggernaut + Psionic to Basic Combatant
    applied_minion = apply_um5_traits_and_minion(
        base_name=bc.name,
        base_ac=bc_parsed["ac"],
        base_hp=bc_parsed["hp_max"],
        base_cr=bc.challenge_rating or "1/2",
        base_resistances=bc_parsed.get("resistances", ""),
        base_immunities=bc_parsed.get("immunities", ""),
        base_body_md=bc.body_md,
        selected_traits=[trait_by_name["Juggernaut"], trait_by_name["Psionic"]],
        as_minion=True,
        minion_ac=bc.extra_meta.get("minion_ac"),
        minion_hp=bc.extra_meta.get("minion_hp"),
    )
    assert applied_minion["name"] == "Juggernaut Basic Combatant (Minion)"
    assert applied_minion["ac"] == 16  # 14 (listed minion AC) + 2 (Juggernaut)
    assert applied_minion["hp_max"] == 5  # listed minion HP
    assert "psychic" in applied_minion["resistances"].lower()
    assert "Minion Mode Active." in applied_minion["body_md"]
    assert "### Applied Traits / Templates" in applied_minion["body_md"]
    assert "***Juggernaut (Adversary Trait).***" in applied_minion["body_md"]
    assert "***Psionic (Adversary Trait).***" in applied_minion["body_md"]

    # 4. Generic Minion fallback (AC - 1, HP // 4)
    fallback_minion = apply_um5_traits_and_minion(
        base_name="Drone",
        base_ac=16,
        base_hp=40,
        base_cr="2",
        base_resistances="",
        base_immunities="",
        base_body_md="> ## Drone\n> - **Hit Points** 40 (8d8 + 4)",
        as_minion=True,
    )
    assert fallback_minion["ac"] == 15
    assert fallback_minion["hp_max"] == 10
    assert fallback_minion["name"] == "Drone (Minion)"

    # 5. Non-minion CR step (+1 CR Energy Shield) + per-HD HP (+2 HP/HD Animyst: Ape)
    boosted = apply_um5_traits_and_minion(
        base_name="Commando",
        base_ac=15,
        base_hp=44,
        base_cr="1/2",
        base_resistances="",
        base_immunities="",
        base_body_md="> ## Commando\n> - **Hit Points** 44 (8d8 + 8)",
        selected_traits=[trait_by_name["Animyst: Ape"], trait_by_name["Energy Shield (TL5, CR+1)"]],
        as_minion=False,
    )
    assert boosted["name"] == "Ape Commando"
    assert boosted["hp_max"] == 60  # 44 + (8 * 2)
    assert boosted["cr"] == "1"  # 1/2 -> 1 (+1 CR)


async def test_srd_51_52_full_monsters_templates_and_tristate_minion_scaling(db_session, test_user):
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR))
    owner = UserContext.from_user(test_user)

    # 1. Full SRD 5.1 bestiary (monsters + beasts + NPCs) with zero template leakage
    dnd51_presets = await list_ally_presets(db_session, SheetStyle.DND5E, owner)
    assert len(dnd51_presets) >= 315
    assert all(p.ally_type != "Trait" for p in dnd51_presets)
    vet51 = next(p for p in dnd51_presets if p.name == "Veteran")
    vet51_p = parse_combat_stats(vet51.body_md, SheetStyle.DND5E)
    assert vet51_p["ac"] == 17 and vet51_p["hp_max"] == 58 and vet51_p["cr"] == "3"

    # 2. Full SRD 5.2 bestiary (234 Monsters A-Z + 92 Animals) including negative Initiative parsing
    dnd52_presets = await list_ally_presets(db_session, SheetStyle.DND5E_2024, owner)
    assert len(dnd52_presets) >= 325
    assert any(p.name == "Ogre Zombie" for p in dnd52_presets)
    z52 = next(p for p in dnd52_presets if p.name == "Zombie")
    z52_p = parse_combat_stats(z52.body_md, SheetStyle.DND5E_2024)
    assert z52_p["ac"] == 8 and z52_p["hp_max"] == 15 and z52_p["init_mod"] == -2
    assert "### Actions" in z52.body_md and "Slam" in z52.body_md

    # 3. SRD 5.1 Half-Dragon templates
    srd_tpls = await list_monster_templates(db_session, [SheetStyle.DND5E], owner_id=test_user.id)
    assert len(srd_tpls) == 5
    red_hd = next(t for t in srd_tpls if "Red" in t["name"])
    assert red_hd["resistances"] == "fire"

    # 4. Apply Half-Dragon template + 1-HP Minion scaling
    applied_1hp = apply_monster_templates_and_scaling(
        base_name=vet51.name,
        base_ac=vet51_p["ac"],
        base_hp=vet51_p["hp_max"],
        base_cr=vet51_p["cr"],
        base_resistances="",
        base_immunities="",
        base_body_md=vet51.body_md,
        selected_traits=[red_hd],
        scaling_mode="minion_1hp",
    )
    assert applied_1hp["name"] == "Half-Dragon Veteran (Minion)"
    assert applied_1hp["ac"] == 17
    assert applied_1hp["hp_max"] == 1
    assert applied_1hp["resistances"] == "fire"
    assert "Minion (1-HP Mode)." in applied_1hp["body_md"]
    assert "### Applied Traits / Templates" in applied_1hp["body_md"]

    # 5. Apply UM5 Minion scaling to a D&D monster (for GMs who want less squishy minions)
    applied_um5 = apply_monster_templates_and_scaling(
        base_name=vet51.name,
        base_ac=vet51_p["ac"],
        base_hp=vet51_p["hp_max"],
        base_cr=vet51_p["cr"],
        base_resistances="",
        base_immunities="",
        base_body_md=vet51.body_md,
        scaling_mode="minion_um5",
    )
    assert applied_um5["ac"] == 16  # 17 - 1
    assert applied_um5["hp_max"] == 14  # 58 // 4
    assert applied_um5["name"] == "Veteran (Minion)"


async def test_a5e_monster_templates_elite_and_horde_scaling(db_session, test_user):
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR))
    owner = UserContext.from_user(test_user)

    # 1. All 21 A5e templates (19 official + 2 Martial Artistry) ingested, with zero leakage into monster presets
    a5e_presets = await list_ally_presets(db_session, SheetStyle.A5E, owner)
    assert all(p.ally_type != "Trait" for p in a5e_presets)

    a5e_tpls = await list_monster_templates(db_session, [SheetStyle.A5E], owner_id=test_user.id)
    assert len(a5e_tpls) == 21
    by_name = {t["name"]: t for t in a5e_tpls}
    assert {
        "Dragon Lich", "Half-Dragon (A5e)", "Merfolk", "Sahuagin", "Skeleton", "Zombie", "Squad (5–10 Creatures)",
        "Carcine", "Polychromatic Dragon", "Runic Guardian", "Reborn God Avatar",
        "Infested (The Skar)", "Intelligent Arachnid", "Drowner (Zombie)",
        "Shadow Creature (A5e)", "Fiendish (A5e)", "Celestial (A5e)",
        "Fogborn", "Fiendbloom",
        "Minion (Martial Artistry)", "Grunt (Martial Artistry)",
    } == set(by_name.keys())

    # Pick a standard A5e monster (Owlbear, CR 3)
    owlbear = next(p for p in a5e_presets if p.name == "Owlbear")
    ob_p = parse_combat_stats(owlbear.body_md, SheetStyle.A5E)
    assert ob_p["cr"] == "3" and ob_p["hp_max"] > 0

    # 2. Official A5e Elite scaling (2x HP, Elite Recovery, monster_role = elite)
    elite_ob = apply_monster_templates_and_scaling(
        base_name=owlbear.name,
        base_ac=ob_p["ac"],
        base_hp=ob_p["hp_max"],
        base_cr=ob_p["cr"],
        base_resistances="",
        base_immunities="",
        base_body_md=owlbear.body_md,
        scaling_mode="a5e_elite",
    )
    assert elite_ob["name"] == "Owlbear (Elite)"
    assert elite_ob["hp_max"] == ob_p["hp_max"] * 2
    assert elite_ob["monster_role"] == "elite"
    assert "A5e Elite Monster (MM1)." in elite_ob["body_md"]
    assert "Elite Recovery (Bloodied Only)." in elite_ob["body_md"]

    # 3. Official A5e Horde scaling (MM2: HP = 8 + CR + CON mod, monster_role = horde)
    horde_ob = apply_monster_templates_and_scaling(
        base_name=owlbear.name,
        base_ac=ob_p["ac"],
        base_hp=ob_p["hp_max"],
        base_cr="3",
        base_resistances="",
        base_immunities="",
        base_body_md="> |STR|DEX|CON|INT|WIS|CHA|\n> |:---:|:---:|:---:|:---:|:---:|:---:|\n> |20 (+5)|12 (+1)|17 (+3)|3 (-4)|12 (+1)|7 (-2)|",
        scaling_mode="a5e_horde",
    )
    assert horde_ob["name"] == "Owlbear (Horde)"
    assert horde_ob["hp_max"] == 14  # 8 + 3 + 3
    assert horde_ob["monster_role"] == "horde"
    assert "A5e Horde Monster (MM2)." in horde_ob["body_md"]

    # 4. Skeleton template (vulnerabilities, immunities, condition immunities, prefix)
    skel_ob = apply_monster_templates_and_scaling(
        base_name="Owlbear",
        base_ac=13,
        base_hp=59,
        base_cr="3",
        base_resistances="",
        base_immunities="",
        base_body_md=owlbear.body_md,
        selected_traits=[by_name["Skeleton"]],
    )
    assert skel_ob["name"] == "Skeletal Owlbear"
    assert "bludgeoning" in skel_ob["vulnerabilities"].lower()
    assert "poison" in skel_ob["immunities"].lower()
    assert "fatigue" in skel_ob["condition_immunities"].lower()

    # 5. Carcine (+2 AC, +1 CR) and Squad (x5 HP, CR = ceil(old*4)+2)
    carcine = apply_monster_templates_and_scaling(
        base_name="Frost Giant",
        base_ac=15,
        base_hp=138,
        base_cr="8",
        base_resistances="",
        base_immunities="cold",
        base_body_md="> ## Frost Giant",
        selected_traits=[by_name["Carcine"]],
    )
    assert carcine["ac"] == 17 and carcine["cr"] == "9"

    squad = apply_monster_templates_and_scaling(
        base_name="Guard",
        base_ac=16,
        base_hp=11,
        base_cr="1/2",
        base_resistances="",
        base_immunities="",
        base_body_md="> ## Guard",
        selected_traits=[by_name["Squad (5–10 Creatures)"]],
    )
    assert squad["hp_max"] == 55  # 11 * 5
    assert squad["cr"] == "4"  # ceil(0.5 * 4) + 2

    # 6. Runic Guardian promotes to Elite; Reborn God Avatar demotes Elite -> Standard
    runic = apply_monster_templates_and_scaling(
        base_name="Stone Guardian",
        base_ac=17,
        base_hp=178,
        base_cr="10",
        base_resistances="",
        base_immunities="",
        base_body_md="> ## Stone Guardian",
        selected_traits=[by_name["Runic Guardian"]],
    )
    assert runic["monster_role"] == "elite"

    avatar = apply_monster_templates_and_scaling(
        base_name="Gloriana",
        base_ac=20,
        base_hp=400,
        base_cr="25",
        base_resistances="",
        base_immunities="",
        base_body_md="> ## Gloriana",
        base_monster_role="elite",
        selected_traits=[by_name["Reborn God Avatar"]],
    )
    assert avatar["monster_role"] == "standard"


async def test_genefunk_npcs_and_legendary_max_hd_template(db_session, test_user):
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR))
    owner = UserContext.from_user(test_user)

    gf_presets = await list_ally_presets(db_session, SheetStyle.GENEFUNK, owner)
    assert len(gf_presets) >= 115
    assert all(p.ally_type != "Trait" for p in gf_presets)

    # Verify DR parsing on Shadows of Korea General NPC (ARU Officer: AC 22, DR 6, HP 78)
    aru = next(p for p in gf_presets if p.name == "ARU Officer")
    aru_p = parse_combat_stats(aru.body_md, SheetStyle.GENEFUNK)
    assert aru_p["ac"] == 22 and aru_p["dr"] == 6 and aru_p["hp_max"] == 78 and aru_p["cr"] == "6"

    # Verify Core CRB NPC + Legendary NPC template (Max Hit Dice + +3 CR)
    hacker = next(p for p in gf_presets if p.name == "Adept Hacker")
    h_p = parse_combat_stats(hacker.body_md, SheetStyle.GENEFUNK)
    assert h_p["ac"] == 15 and h_p["dr"] == 2 and h_p["hp_max"] == 33 and h_p["cr"] == "2"

    gf_tpls = await list_monster_templates(db_session, [SheetStyle.GENEFUNK], owner_id=test_user.id)
    assert len(gf_tpls) == 1
    leg_tpl = gf_tpls[0]
    assert leg_tpl["name"] == "Legendary NPC (GeneFunk)"
    assert leg_tpl["max_hit_dice"] is True and leg_tpl["cr_delta"] == 3

    leg_hacker = apply_monster_templates_and_scaling(
        base_name=hacker.name,
        base_ac=h_p["ac"],
        base_hp=h_p["hp_max"],
        base_cr=h_p["cr"],
        base_resistances="",
        base_immunities="",
        base_body_md=hacker.body_md,
        selected_traits=[leg_tpl],
    )
    assert leg_hacker["name"] == "Legendary Adept Hacker"
    assert leg_hacker["hp_max"] == 54  # 6d8 + 6 maximized = 48 + 6
    assert leg_hacker["cr"] == "5"  # 2 + 3 CR steps


def test_elite_and_horde_edge_case_guards_and_xanathar_lone_elite():
    from app.schemas.combat import CombatEncounterState, Combatant
    from app.services.combat_difficulty import evaluate_encounter_difficulty

    # 1. Double-Elite guard: already-Elite monster keeps its HP (no 4x doubling)
    already_elite = apply_monster_templates_and_scaling(
        base_name="Ancient Aboleth",
        base_ac=17,
        base_hp=342,
        base_cr="11",
        base_resistances="",
        base_immunities="",
        base_monster_role="elite",
        base_body_md="> ## Ancient Aboleth",
        scaling_mode="a5e_elite",
    )
    assert already_elite["hp_max"] == 342
    assert already_elite["monster_role"] == "elite"
    assert "Already Elite" in already_elite["body_md"]

    # Already-Horde guard: bespoke Horde HP is preserved
    already_horde = apply_monster_templates_and_scaling(
        base_name="Host Angel",
        base_ac=14,
        base_hp=16,
        base_cr="5",
        base_resistances="radiant",
        base_immunities="",
        base_monster_role="horde",
        base_body_md="> ## Host Angel",
        scaling_mode="a5e_horde",
    )
    assert already_horde["hp_max"] == 16
    assert already_horde["monster_role"] == "horde"
    assert "Already Horde" in already_horde["body_md"]

    # 2. Xanathar's lone Elite routes through Multi-Monster ratio math and equals 2x Standard monsters of base CR
    cfg = {
        "calculator": "dnd2014_xanathar",
        "party_mode": "manual",
        "manual_party_size": 4,
        "manual_party_level": 5,
    }
    st_elite = CombatEncounterState(
        difficulty=cfg,
        combatants=[
            Combatant(id="e1", name="Elite Owlbear", disposition="enemy", cr="3", monster_role="elite", hp_max=118, hp_current=118, ac=13),
        ],
    )
    st_two_std = CombatEncounterState(
        difficulty=cfg,
        combatants=[
            Combatant(id="s1", name="Owlbear 1", disposition="enemy", cr="3", monster_role="standard", hp_max=59, hp_current=59, ac=13),
            Combatant(id="s2", name="Owlbear 2", disposition="enemy", cr="3", monster_role="standard", hp_max=59, hp_current=59, ac=13),
        ],
    )
    res_elite = evaluate_encounter_difficulty(st_elite, SheetStyle.DND5E)
    res_two = evaluate_encounter_difficulty(st_two_std, SheetStyle.DND5E)
    assert "PC-equiv" in res_elite.primary_metric_label
    assert res_elite.primary_value == res_two.primary_value
    assert res_elite.difficulty_label == res_two.difficulty_label


async def test_kobold_press_ogl_bestiaries_source_filtering_and_cross_system(db_session, test_user):
    kp_files = [
        "monsters_kp_tob.json",
        "monsters_kp_cc.json",
        "monsters_kp_tob2.json",
        "monsters_kp_tob3.json",
    ]
    for fn in kp_files:
        assert (REPO_DATA_DIR / "dnd5e" / fn).exists(), f"Missing {fn}"
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "dnd5e"))

    owner = UserContext.from_user(test_user)

    # Verify all 4 Kobold Press Source Books appear cleanly under D&D 5e
    sources = await list_source_books(db_session, GlobalAbility, SheetStyle.DND5E, test_user.id)
    for expected_ref in (
        "Kobold Press: Tome of Beasts",
        "Kobold Press: Creature Codex",
        "Kobold Press: Tome of Beasts 2",
        "Kobold Press: Tome of Beasts 3",
    ):
        assert expected_ref in sources

    # Source Book filtering per Kobold Press volume
    tob = await list_ally_presets(
        db_session, SheetStyle.DND5E, owner, references=["Kobold Press: Tome of Beasts"]
    )
    cc = await list_ally_presets(
        db_session, SheetStyle.DND5E, owner, references=["Kobold Press: Creature Codex"]
    )
    tob2 = await list_ally_presets(
        db_session, SheetStyle.DND5E, owner, references=["Kobold Press: Tome of Beasts 2"]
    )
    tob3 = await list_ally_presets(
        db_session, SheetStyle.DND5E, owner, references=["Kobold Press: Tome of Beasts 3"]
    )
    assert len(tob) == 421
    assert len(cc) == 356
    assert len(tob2) == 383
    assert len(tob3) == 397

    # Spot-check ToB 2023 preferred + repaired speed + restored prefix + 2016 exclusive
    sea_dragon = next(p for p in tob if p.name == "Adult Sea Dragon")
    assert "40 ft., fly 80 ft., swim 60 ft." in sea_dragon.body_md
    parsed_sd = parse_combat_stats(sea_dragon.body_md, SheetStyle.DND5E)
    assert parsed_sd["ac"] == 19 and parsed_sd["hp_max"] == 275 and parsed_sd["cr"] == "18"
    assert any(p.name == "Kobold Alchemist" for p in tob)
    assert any(p.name == "Zaratan" for p in tob)
    assert any(p.name == "Akyishigal" for p in tob)

    # Verify Berberoka (ToB 3) action split fix
    berberoka = next(p for p in tob3 if p.name == "Berberoka")
    assert "### Actions" in berberoka.body_md

    # Verify cross-system browsing from an A5e encounter can pull Kobold Press monsters
    cross = await list_ally_presets(
        db_session,
        SheetStyle.A5E,
        owner,
        include_styles=[SheetStyle.DND5E],
        references=["Kobold Press: Creature Codex"],
    )
    assert len(cross) == 356


async def test_creature_library_seed_payload_with_scaling_and_cross_system_templates(
    db_session, test_user
):
    from app.ui.components.creature_library_seed import build_seeded_creature_payload

    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "dnd5e"))
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "a5e"))
    owner = UserContext.from_user(test_user)

    tob = await list_ally_presets(
        db_session, SheetStyle.DND5E, owner, references=["Kobold Press: Tome of Beasts"]
    )
    duelist = next(p for p in tob if p.name == "Shadow Fey Duelist")

    # 1. Plain seed preserves full stat block and extracts canonical metadata
    plain = build_seeded_creature_payload(duelist, SheetStyle.DND5E)
    assert plain["name"] == "Shadow Fey Duelist"
    assert plain["size"] == "Medium"
    assert plain["creature_type"] == "Humanoid"
    assert plain["challenge_rating"] == "6"
    assert plain["source_label"] == "Kobold Press: Tome of Beasts"

    # 2. Baking A5e Elite + A5e Skeleton template updates heading, HP, defenses, and appended sections
    a5e_tpls = await list_monster_templates(
        db_session, [SheetStyle.A5E], owner_id=test_user.id, primary_style=SheetStyle.A5E
    )
    skel = next(t for t in a5e_tpls if t["name"] == "Skeleton")
    baked = build_seeded_creature_payload(
        duelist,
        SheetStyle.DND5E,
        scaling_mode="a5e_elite",
        selected_templates=[skel],
    )
    assert baked["name"] == "Skeletal Shadow Fey Duelist (Elite)"
    assert "> ## Skeletal Shadow Fey Duelist (Elite)" in baked["body_md"]
    assert "A5e Elite Monster (MM1)" in baked["body_md"]
    assert "Applied Traits / Templates" in baked["body_md"]
    # Verify baked header lines parse back cleanly for future Combat Tracker import!
    reparsed = parse_combat_stats(baked["body_md"], SheetStyle.DND5E)
    assert reparsed["hp_max"] == 234
    assert reparsed["ac"] == 17
    assert "bludgeoning" in (reparsed.get("vulnerabilities") or "").lower()
    assert "poison" in (reparsed.get("immunities") or "").lower()


async def test_a5e_step3_official_monsters_and_heroic_companions(db_session, test_user):
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "a5e"))
    owner = UserContext.from_user(test_user)

    expected_books = {
        "A5e AG": 25,
        "A5e DDG": 57,
        "A5e To Save A Kingdom": 73,
        "A5e GPG": 39,
        "A5e SotT": 8,
        "A5e Planestrider": 56,
        "A5e ZEITGEIST": 24,
        "A5e Pets & Sidekicks": 152,
    }
    for ref_book, min_count in expected_books.items():
        presets = await list_ally_presets(
            db_session, SheetStyle.A5E, owner, references=[ref_book]
        )
        assert len(presets) >= min_count, f"{ref_book}: got {len(presets)}, expected >= {min_count}"

    # Verify iconic entries parse cleanly for the Combat Tracker
    sott = await list_ally_presets(db_session, SheetStyle.A5E, owner, references=["A5e SotT"])
    eridna = next(p for p in sott if p.name == "Eridna White Scales")
    ep = parse_combat_stats(eridna.body_md, SheetStyle.A5E)
    assert ep["ac"] == 16 and ep["hp_max"] == 142 and ep["cr"] == "11"

    z_presets = await list_ally_presets(db_session, SheetStyle.A5E, owner, references=["A5e ZEITGEIST"])
    borenbog = next(p for p in z_presets if p.name == "The Dread Borenbog")
    bp = parse_combat_stats(borenbog.body_md, SheetStyle.A5E)
    assert bp["cr"] == "15" and bp["hp_max"] > 0

    pets = await list_ally_presets(db_session, SheetStyle.A5E, owner, references=["A5e Pets & Sidekicks"])
    badger = next(p for p in pets if p.name == "Badger Companion")
    assert badger.ally_type in {"Companion", "Pet"}
    assert "### Heroic Advancement" in badger.body_md
    assert (badger.extra_meta or {}).get("monster_role") == "heroic"


async def test_a5e_step4_weapons_vehicles_gear_and_magic_items(db_session, test_user):
    await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "a5e"))

    weapons = await list_weapons(db_session, SheetStyle.A5E)
    w_names = {w.name for w in weapons}
    assert len(weapons) == 95
    assert {"Lariat", "Pistol", "Carbine", "Musket", "Rifled Musket", "Arcane Fusil, Fire"} <= w_names

    items = await list_items(db_session, SheetStyle.A5E)
    by_ref: dict[str, list] = {}
    for it in items:
        by_ref.setdefault(it.reference, []).append(it)
    assert len(by_ref.get("A5e T&T", [])) == 780
    assert len(by_ref.get("A5e SotT", [])) == 75
    assert len(by_ref.get("A5e ZEITGEIST", [])) >= 40
    assert len(by_ref.get("A5e Pets & Sidekicks", [])) >= 55
    assert len(by_ref.get("A5e DDG", [])) >= 35
    assert len(by_ref.get("A5e Planestrider", [])) >= 17

    # Verify vehicles expose stat_block_md for Allies & Stat Blocks seeding
    from app.services.stat_block_library import extract_item_stat_block
    vehicles = [it for it in items if it.type == "Vehicle"]
    assert len(vehicles) >= 23  # 14 AG + 8 Planestrider + 1 Pets Sleigh
    webjammer = next(v for v in vehicles if v.name == "Webjammer")
    sb = extract_item_stat_block(webjammer)
    assert sb["ally_type"] == "Vehicle"
    assert "**Armor Class** 16" in sb["stat_block_md"]
    assert "**Hit Points** 500" in sb["stat_block_md"]

    # Verify Legendary Tome in Secrets of the Tome
    eridna_tome = next(it for it in by_ref["A5e SotT"] if it.name == "Eridna’s Unending Tome")
    assert eridna_tome.type == "Magic Item — Tome"
    assert eridna_tome.is_attunable is True


async def test_voidrunner_expansion_catalogs_and_idempotency(db_session, test_user):
    report1 = await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "voidrunner"))
    assert report1["files"] == 14
    assert report1["inserted"] >= 1000

    # Double-ingest idempotency: zero new rows inserted on second pass
    report2 = await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "voidrunner"))
    assert report2["inserted"] == 0
    assert report2["updated"] == report1["inserted"]

    owner = UserContext.from_user(test_user)

    # Step 1: 94 Psionics (all with disciplines), 23 Hacking + 10 Starfighter Basic maneuvers,
    # Starglaives + Vehicle Weapons, 32 Armor/Shields, 44 Planetary Vehicles
    powers = await list_spells(db_session, SheetStyle.VOIDRUNNER)
    assert len(powers) == 94
    assert all((p.school or "").strip() not in {"", "Psionic"} for p in powers)
    assert any(p.name == "Bend Space" and p.level == "0" for p in powers)
    assert any(p.name == "Fold Space" and p.level == "5" for p in powers)

    maneuvers = await list_combat_maneuvers(db_session, SheetStyle.VOIDRUNNER)
    assert len(maneuvers) == 245
    assert sum(1 for m in maneuvers if m.tradition == "Hacking") == 23
    assert sum(1 for m in maneuvers if m.tradition == "Starfighter Basic") == 10
    assert any(m.name == "Lock On" and m.tradition == "Ace Starfighter" for m in maneuvers)
    assert any(m.name == "Deflect Missile" and m.tradition == "Blazing Starglaive" for m in maneuvers)

    weapons = await list_weapons(db_session, SheetStyle.VOIDRUNNER)
    assert len(weapons) == 59
    starglaive = next(w for w in weapons if w.name == "Starglaive")
    assert "Crystal Color" in (starglaive.description or "") and "Radiant" in (starglaive.description or "")
    assert sum(1 for w in weapons if (w.type or "").startswith("Vehicle Weapon")) == 22

    # Step 2: Alpha Star Magazine #1 & #2 destinies, gear, and Vending Machine
    from app.services.global_items_service import list_destinies
    destinies = await list_destinies(db_session, SheetStyle.VOIDRUNNER)
    assert len(destinies) == 14
    assert {"Survival", "Ascendance"} <= {d.name for d in destinies}

    asm2_presets = await list_ally_presets(
        db_session, SheetStyle.VOIDRUNNER, owner, references=["Alpha Star Magazine #2"]
    )
    vending = next(p for p in asm2_presets if p.name == "Vending Machine")
    vp = parse_combat_stats(vending.body_md, SheetStyle.VOIDRUNNER)
    assert vp["ac"] == 10 and vp["hp_max"] == 37 and vp["cr"] == "1/4"

    # Step 3: Star Captain's Manual (59 ships) + Escape from Death Planet (6 ships) + Planetary Vehicles (44)
    from app.services.stat_block_library import extract_item_stat_block
    items = await list_items(db_session, SheetStyle.VOIDRUNNER)
    assert len(items) == 450
    by_ref: dict[str, list] = {}
    for it in items:
        by_ref.setdefault(it.reference, []).append(it)
    assert len(by_ref.get("Star Captain's Manual", [])) == 59
    assert len(by_ref.get("Escape from Death Planet", [])) == 6
    assert len(by_ref.get("Alpha Star Magazine #1", [])) == 22
    assert len(by_ref.get("Alpha Star Magazine #2", [])) == 38

    vehicles = [it for it in items if it.type == "Vehicle"]
    assert len(vehicles) == 109  # 21 existing VRC + 23 military VRC + 59 SCM + 6 EFDP
    endeavour = next(v for v in vehicles if v.name == "Endeavour Class Cruiser")
    sb = extract_item_stat_block(endeavour)
    assert sb["ally_type"] == "Vehicle"
    ep = parse_combat_stats(sb["stat_block_md"], SheetStyle.VOIDRUNNER)
    assert ep["ac"] == 13 and ep["hp_max"] == 1000


async def test_a5e_moar_and_martial_artistry_expansion(db_session, test_user):
    from app.services.global_items_service import list_armor, list_classes, list_destinies

    report1 = await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "a5e"))
    assert report1["files"] == 37
    report2 = await run_ingestion_in_session(db_session, str(REPO_DATA_DIR / "a5e"))
    assert report2["inserted"] == 0
    assert report2["updated"] == report1["inserted"]

    owner = UserContext.from_user(test_user)

    # Classes: +2 MoAR Complete (Elementalist, Wielder) + 4 Martial Artistry (Champion, Gunslinger, Sentinel, Warcaster)
    classes = await list_classes(db_session, SheetStyle.A5E, owner_id=test_user.id)
    cls_by_name = {c.name: c for c in classes}
    assert len(classes) == 22
    assert {"Elementalist", "Wielder", "Champion", "Gunslinger", "Sentinel", "Warcaster"} <= set(cls_by_name)
    assert cls_by_name["Elementalist"].reference == "MoAR Complete"
    assert cls_by_name["Warcaster"].reference == "Martial Artistry"

    # Destinies: +4 MoAR Complete
    destinies = await list_destinies(db_session, SheetStyle.A5E, owner_id=test_user.id)
    dest_names = {d.name for d in destinies}
    assert len(destinies) == 24
    assert {"Atonement", "Legacy", "Monster", "Saint"} <= dest_names

    # Spells: Wall of Snow + 8 MoAR Rare flags + Elementalist/Wielder/Warcaster class tags + Righteous Strike
    spells = await list_spells(db_session, SheetStyle.A5E, owner_id=test_user.id)
    sp_by_name = {s.name: s for s in spells}
    assert "Wall of Snow" in sp_by_name
    assert sp_by_name["Wall of Snow"].reference == "MoAR Complete"
    assert "Righteous Strike" in sp_by_name
    assert sp_by_name["Righteous Strike"].reference == "Martial Artistry"
    moar_rare = [s for s in spells if s.reference == "MoAR Complete" and getattr(s, "rare", False)]
    assert len(moar_rare) == 8
    elem_spells = [s for s in spells if "Elementalist" in (s.classes or "")]
    wielder_spells = [s for s in spells if "Wielder" in (s.classes or "")]
    warcaster_spells = [s for s in spells if "Warcaster" in (s.classes or "")]
    assert len(elem_spells) >= 130
    assert len(wielder_spells) >= 74
    assert len(warcaster_spells) == 18

    # Weapons & Armor: MoAR (6 weapons + 2 shields) & Martial Artistry (14 weapons + 5 armor/mobility)
    weapons = await list_weapons(db_session, SheetStyle.A5E, owner_id=test_user.id)
    w_names = {w.name for w in weapons}
    assert len(weapons) == 95
    assert {"Hook Sword", "Kpinga", "Sai", "Tetsubo", "Battle Book", "Lantern Shield"} <= w_names
    assert {
        "Obsidian Dagger", "Scalpel", "Double Crescent Axe", "Dueling Saber",
        "Elven Longblade", "Light One-Handed Firearm", "Heavy Two-Handed Firearm",
    } <= w_names

    armor = await list_armor(db_session, SheetStyle.A5E, owner_id=test_user.id)
    a_by_name = {a.name: a for a in armor}
    assert len(armor) == 29
    assert a_by_name["Battle Book (Shield)"].is_shield is True
    assert a_by_name["Lantern Shield (Shield)"].is_shield is True
    assert {"Armored Leg Braces", "Combat Wheelchair", "Armored Combat Wheelchair", "Ehler's Armor", "Jack Chains"} <= set(a_by_name)

    # Elemental Companion (Elementalist) hero companion stat block
    moar_presets = await list_ally_presets(db_session, SheetStyle.A5E, owner, references=["MoAR Complete"])
    elem_comp = next(p for p in moar_presets if p.name == "Elemental Companion (Elementalist)")
    assert elem_comp.ally_type == "Companion"
    assert (elem_comp.extra_meta or {}).get("monster_role") == "heroic"

    # Martial Artistry 30 magic items (banners, musical instruments, firearm upgrades)
    items = await list_items(db_session, SheetStyle.A5E, owner_id=test_user.id)
    ma_items = [i for i in items if i.reference == "Martial Artistry"]
    assert len(ma_items) == 30
    assert sum(1 for i in ma_items if (i.type or "").startswith("Magic Item — Banner")) == 19
    assert sum(1 for i in ma_items if (i.type or "").startswith("Magic Item — Instrument")) == 5
    assert sum(1 for i in ma_items if i.type in {"Weapon Upgrade", "Ammunition"}) == 6

    # Martial Artistry Minion & Grunt templates apply cleanly
    a5e_tpls = await list_monster_templates(db_session, [SheetStyle.A5E], owner_id=test_user.id)
    tpl_by_name = {t["name"]: t for t in a5e_tpls}
    minion_res = apply_monster_templates_and_scaling(
        base_name="Guard",
        base_ac=16,
        base_hp=11,
        base_cr="1/2",
        base_resistances="",
        base_immunities="",
        base_body_md="> ## Guard",
        selected_traits=[tpl_by_name["Minion (Martial Artistry)"]],
    )
    assert minion_res["name"] == "Minion Guard"
    assert "Easily Defeated." in minion_res["body_md"]

    grunt_res = apply_monster_templates_and_scaling(
        base_name="Ogre",
        base_ac=11,
        base_hp=60,
        base_cr="2",
        base_resistances="",
        base_immunities="",
        base_body_md="> ## Ogre",
        selected_traits=[tpl_by_name["Grunt (Martial Artistry)"]],
    )
    assert grunt_res["name"] == "Grunt Ogre"
    assert "Hit Points & Damage Threshold." in grunt_res["body_md"]






