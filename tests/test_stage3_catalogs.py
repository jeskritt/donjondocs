"""Integration tests covering all 6 rule systems' rich JSON catalogs under data/."""

from __future__ import annotations

from pathlib import Path

from app.cli.ingest import run_ingestion_in_session
from app.rule_systems import SheetStyle
from app.services.global_items_service import (
    list_armor,
    list_attributes,
    list_classes,
    list_combat_maneuvers,
    list_destinies,
    list_items,
    list_skills,
    list_spells,
    list_weapons,
)
from app.services.stat_block_library import (
    extract_item_stat_block,
    list_ally_presets,
    list_draw_steel_malice_sets,
)
from app.user_context import UserContext

REPO_DATA_DIR = Path(__file__).resolve().parents[1] / "data"


async def test_full_data_dir_json_only_ingestion_all_six_systems_and_idempotency(
    db_session, test_user
):
    # Confirm no legacy CSV files remain in data/ — all 6 systems are rich JSON.
    assert list(REPO_DATA_DIR.glob("*.csv")) == []

    report1 = await run_ingestion_in_session(db_session, str(REPO_DATA_DIR))
    assert report1["files"] == 159
    assert report1["inserted"] > 16500

    # Re-running ingestion updates every seeded row in place with zero duplicates.
    report2 = await run_ingestion_in_session(db_session, str(REPO_DATA_DIR))
    assert report2["inserted"] == 0
    assert report2["updated"] == report1["inserted"]

    owner = UserContext.from_user(test_user)

    # --- D&D 5e 2024 (SRD 5.2) ---
    dnd24_attrs = await list_attributes(db_session, SheetStyle.DND5E_2024, owner_id=test_user.id)
    dnd24_skills = await list_skills(db_session, SheetStyle.DND5E_2024, owner_id=test_user.id)
    dnd24_classes = await list_classes(db_session, SheetStyle.DND5E_2024, owner_id=test_user.id)
    dnd24_weapons = await list_weapons(db_session, SheetStyle.DND5E_2024, owner_id=test_user.id)
    dnd24_armor = await list_armor(db_session, SheetStyle.DND5E_2024, owner_id=test_user.id)
    dnd24_spells = await list_spells(db_session, SheetStyle.DND5E_2024, owner_id=test_user.id)
    dnd24_items = await list_items(db_session, SheetStyle.DND5E_2024, owner_id=test_user.id)
    dnd24_presets = await list_ally_presets(db_session, SheetStyle.DND5E_2024, owner)
    assert len(dnd24_attrs) == 6
    assert len(dnd24_skills) == 18
    assert len(dnd24_classes) == 12
    assert len(dnd24_weapons) == 38
    assert any(w.name == "Musket" and "Slow" in (w.notes or "") for w in dnd24_weapons)
    assert any(w.name == "Longsword" and "Mastery: Sap" in (w.notes or "") for w in dnd24_weapons)
    assert len(dnd24_armor) == 13
    assert any(a.name == "Plate Armor" and a.base_ac == 18 and a.dex_cap == 0 for a in dnd24_armor)
    assert len(dnd24_spells) == 339
    chill = next(s for s in dnd24_spells if s.name == "Chill Touch")
    assert chill.school == "Necromancy" and chill.duration == "Instantaneous"
    alarm = next(s for s in dnd24_spells if s.name == "Alarm")
    assert alarm.ritual is True and alarm.duration == "8 hours"
    assert len(dnd24_items) >= 150
    alch = next(i for i in dnd24_items if i.name == "Alchemist's Supplies")
    assert "Utilize:" in (alch.description or "") and "Craft:" in (alch.description or "")
    airship = next(i for i in dnd24_items if i.name == "Airship")
    assert extract_item_stat_block(airship)["ally_type"] == "Vehicle"
    warhorse = next(i for i in dnd24_items if i.name == "Warhorse")
    assert extract_item_stat_block(warhorse)["ally_type"] == "Mount"
    assert len(dnd24_presets) >= 325
    assert any(p.name == "Allosaurus" for p in dnd24_presets)
    assert any(p.name == "Aboleth" for p in dnd24_presets)
    assert any(p.name == "Ancient Red Dragon" for p in dnd24_presets)
    assert any(p.name == "Owl" for p in dnd24_presets)

    # --- D&D 5e 2014 (SRD 5.1) ---
    dnd_spells = await list_spells(db_session, SheetStyle.DND5E, owner_id=test_user.id)
    dnd_items = await list_items(db_session, SheetStyle.DND5E, owner_id=test_user.id)
    dnd_armor = await list_armor(db_session, SheetStyle.DND5E, owner_id=test_user.id)
    dnd_presets = await list_ally_presets(db_session, SheetStyle.DND5E, owner)
    assert len(dnd_spells) == 319
    assert len(dnd_items) >= 170
    assert any(a.name == "Plate" and a.base_ac == 18 and a.dex_cap == 0 for a in dnd_armor)
    assert len(dnd_presets) >= 315
    assert any(p.name == "Aboleth" for p in dnd_presets)
    assert any(p.name == "Veteran" for p in dnd_presets)
    assert any(p.name == "Mastiff" for p in dnd_presets)
    assert any(p.name == "Owl" for p in dnd_presets)

    # --- Ultramodern5 (REDUX 1.2 + Martial Manual + Armoury + Desert Power + NeuroSpasta) ---
    um5_attrs = await list_attributes(db_session, SheetStyle.UM5, owner_id=test_user.id)
    um5_classes = await list_classes(db_session, SheetStyle.UM5, owner_id=test_user.id)
    um5_weapons = await list_weapons(db_session, SheetStyle.UM5, owner_id=test_user.id)
    um5_armor = await list_armor(db_session, SheetStyle.UM5, owner_id=test_user.id)
    um5_spells = await list_spells(db_session, SheetStyle.UM5, owner_id=test_user.id)
    um5_items = await list_items(db_session, SheetStyle.UM5, owner_id=test_user.id)
    um5_presets = await list_ally_presets(db_session, SheetStyle.UM5, owner)
    assert len(um5_attrs) == 7  # Includes Vigor
    assert len(um5_classes) == 20
    assert any(c.name == "Freediver" for c in um5_classes)
    assert any(c.name == "Chrysalis" and c.reference == "UM5 Martial Manual" for c in um5_classes)
    assert any(c.name == "Striker" and c.reference == "UM5 Martial Manual" for c in um5_classes)
    assert len(um5_weapons) >= 700
    assert any(w.name == "Heckler & Koch HK433" and "Mastery: Vex" in (w.notes or "") for w in um5_weapons)
    mod_w = next(w for w in um5_weapons if w.name == "Modular Weapon (Custom Build)")
    assert "### Modular Weapon Build" in (mod_w.description or "")
    assert any(w.name == "Las Pistol" for w in um5_weapons)  # Desert Power
    assert len(um5_armor) >= 240
    assert any(a.name == "KDH Magnum TAC-1" and a.base_ac == 16 and a.dex_cap == 2 for a in um5_armor)
    assert any(a.name == "Desert Suit" and a.base_ac == 12 for a in um5_armor)
    assert any(a.name == "Kinetic Shield" and a.is_shield is True for a in um5_armor)
    assert len(um5_spells) >= 470
    # Confirm legacy garbled spell rows and school typo are gone
    assert not any(s.name in {"V,S,M", "V, S", "V,S", "S, M"} for s in um5_spells)
    assert not any((s.school or "") == "Path of Knowlegdge" for s in um5_spells)
    assert any(s.name == "Attack Blocker" and s.school == "Dive Talent" for s in um5_spells)
    assert any(s.name == "Bullet-Time" and s.school == "Apex: Flux" for s in um5_spells)
    assert any(s.name == "Worm (Program)" and "Program" in (s.school or "") for s in um5_spells)
    biofort = next(i for i in um5_items if i.name == "Biofort")
    assert "+2 bonus to Constitution" in (biofort.description or "")
    apc = next(i for i in um5_items if i.name == "APC")
    assert extract_item_stat_block(apc)["ally_type"] == "Vehicle"
    floater = next(i for i in um5_items if i.name == "Security Floater")
    assert extract_item_stat_block(floater)["ally_type"] == "Drone"
    assert any(i.name == "SEED — Model Baal-002" for i in um5_items)
    assert len(um5_presets) >= 450
    emp = next(p for p in um5_presets if p.name == "Emperor")
    assert "MINOTAUR BATTLE ARMOR" not in emp.body_md
    assert any(p.name == "XR-0 Bodyguard Android" for p in um5_presets)
    assert any(p.name == "Buzz-Bot" for p in um5_presets)
    assert any(p.name == "Conquistador" for p in um5_presets)

    # --- Voidrunner ---
    vr_powers = await list_spells(db_session, SheetStyle.VOIDRUNNER, owner_id=test_user.id)
    vr_maneuvers = await list_combat_maneuvers(db_session, SheetStyle.VOIDRUNNER, owner_id=test_user.id)
    vr_destinies = await list_destinies(db_session, SheetStyle.VOIDRUNNER, owner_id=test_user.id)
    vr_items = await list_items(db_session, SheetStyle.VOIDRUNNER, owner_id=test_user.id)
    vr_presets = await list_ally_presets(db_session, SheetStyle.VOIDRUNNER, owner)
    assert len(vr_powers) == 94
    assert len(vr_maneuvers) >= 245
    vr_maneuver_names = {m.name for m in vr_maneuvers}
    assert "Bombing Formation" in vr_maneuver_names  # Voidrunner-specific
    assert "Blackout" in vr_maneuver_names  # Ch. 4 Hacking Maneuver
    assert "Emergency Repairs" in vr_maneuver_names  # Star Captain's Manual Basic
    assert "Catch Your Breath" in vr_maneuver_names  # Core A5e tradition
    assert len(vr_destinies) == 14
    drone = next(i for i in vr_items if i.name == "Combat drone")
    assert extract_item_stat_block(drone)["ally_type"] == "Drone"
    hover = next(i for i in vr_items if i.name == "Hovercycle")
    assert extract_item_stat_block(hover)["ally_type"] == "Vehicle"
    assert any(p.name == "Construction Robot" for p in vr_presets)

    # --- Shadowdark RPG ---
    sd_classes = await list_classes(db_session, SheetStyle.SHADOWDARK, owner_id=test_user.id)
    sd_weapons = await list_weapons(db_session, SheetStyle.SHADOWDARK, owner_id=test_user.id)
    sd_items = await list_items(db_session, SheetStyle.SHADOWDARK, owner_id=test_user.id)
    sd_presets = await list_ally_presets(db_session, SheetStyle.SHADOWDARK, owner)
    assert len(sd_classes) == 4
    assert len(sd_weapons) == 15
    assert len(sd_items) == 18
    assert all(p.ally_type != "Vehicle" for p in sd_presets)
    torch = next(i for i in sd_items if i.name == "Torch")
    assert "1 hour" in (torch.description or "")

    # --- GeneFunk 2090 (OGL 1.0a Core + Shadows of Korea Part 5) ---
    gf_attrs = await list_attributes(db_session, SheetStyle.GENEFUNK, owner_id=test_user.id)
    gf_skills = await list_skills(db_session, SheetStyle.GENEFUNK, owner_id=test_user.id)
    gf_classes = await list_classes(db_session, SheetStyle.GENEFUNK, owner_id=test_user.id)
    gf_armor = await list_armor(db_session, SheetStyle.GENEFUNK, owner_id=test_user.id)
    gf_weapons = await list_weapons(db_session, SheetStyle.GENEFUNK, owner_id=test_user.id)
    gf_items = await list_items(db_session, SheetStyle.GENEFUNK, owner_id=test_user.id)
    gf_hacks = await list_spells(db_session, SheetStyle.GENEFUNK, owner_id=test_user.id)
    gf_presets = await list_ally_presets(db_session, SheetStyle.GENEFUNK, owner)
    assert len(gf_attrs) == 6
    assert len(gf_skills) == 20
    assert any(s.name == "Computers" and s.attribute == "INT" for s in gf_skills)
    assert any(s.name == "Drive" and s.attribute == "DEX" for s in gf_skills)
    assert len(gf_classes) == 8
    assert {c.name for c in gf_classes} == {
        "Biohacker", "Codehacker", "Crook", "Engineer",
        "Gunfighter", "Hardcase", "Samurai", "Suit",
    }
    assert len(gf_armor) == 29
    assert any(a.name == "Atomos Outfit" and a.base_ac == 17 and "DR 6" in (a.notes or "") for a in gf_armor)
    assert any(a.name == "Taser Shield" and a.is_shield is True for a in gf_armor)
    assert len(gf_weapons) == 87
    assert any(w.name == "Masamune Katana" for w in gf_weapons)
    assert any(i.name == "Dermal Weave (Hexie)" and i.type == "Cybernetic Upgrade" for i in gf_items)
    assert any(i.name == "Cosmetic Alteration" and i.type == "Bioware Upgrade" for i in gf_items)
    assert any(i.name == "Cortical Hack Drive (Hexie)" and i.type == "Daemon Upgrade" for i in gf_items)
    airbus = next(i for i in gf_items if i.name == "Air-Bus")
    assert extract_item_stat_block(airbus)["ally_type"] == "Vehicle"
    assert len(gf_hacks) == 165
    assert any(h.name == "Mind Reader" and h.level == "1" for h in gf_hacks)
    assert any(h.name == "Puppeteer" and h.level == "5" and "Codehacker" in (h.classes or "") for h in gf_hacks)
    assert len(gf_presets) >= 115
    assert any(p.name == "Basic Daemon AI" for p in gf_presets)
    assert any(p.name == "Driver 3.4" for p in gf_presets)
    assert any(p.name == "Quillion" for p in gf_presets)
    assert any(p.name == "Adept Hacker" for p in gf_presets)
    assert any(p.name == "ARU Officer" for p in gf_presets)

    # --- Carbon 2185 (Core Rulebook + Cities Sourcebook v1.1 + Interlinked, OGL 1.0a) ---
    cb_attrs = await list_attributes(db_session, SheetStyle.CARBON, owner_id=test_user.id)
    cb_skills = await list_skills(db_session, SheetStyle.CARBON, owner_id=test_user.id)
    cb_classes = await list_classes(db_session, SheetStyle.CARBON, owner_id=test_user.id)
    cb_armor = await list_armor(db_session, SheetStyle.CARBON, owner_id=test_user.id)
    cb_weapons = await list_weapons(db_session, SheetStyle.CARBON, owner_id=test_user.id)
    cb_items = await list_items(db_session, SheetStyle.CARBON, owner_id=test_user.id)
    cb_exploits = await list_spells(db_session, SheetStyle.CARBON, owner_id=test_user.id)
    cb_presets = await list_ally_presets(db_session, SheetStyle.CARBON, owner)
    assert len(cb_attrs) == 6
    assert {a.alias for a in cb_attrs} == {"STR", "DEX", "CON", "INT", "TEC", "PEO"}
    assert len(cb_skills) == 27
    assert any(s.name == "Hacking" and s.attribute == "TEC" for s in cb_skills)
    assert any(s.name == "Bureaucracy" and s.attribute == "PEO" for s in cb_skills)
    assert len(cb_classes) == 6
    assert any(c.name == "Hacker" and c.hit_dice == "d8" for c in cb_classes)
    assert len(cb_armor) == 20
    assert any(a.name == "Light Helmet" and a.is_shield and a.base_ac == 1 for a in cb_armor)
    assert any(a.name == "Crown Tech Enforcer Armor Mk II" and a.base_ac == 19 for a in cb_armor)
    assert len(cb_weapons) == 37
    assert any(w.name == "Katanzi Nanocable Blade" for w in cb_weapons)
    assert len(cb_items) == 159
    assert any(i.name == "Tungsten Armored Bodyform" and i.type == "Tier 1 Augmentation" for i in cb_items)
    assert len(cb_exploits) == 14
    assert any(e.name == "Hack Mech" and e.level == "1" for e in cb_exploits)
    assert any(e.name == "Master Ghosting" and e.level == "2" for e in cb_exploits)
    assert any(p.name == "Canine Mech" for p in cb_presets)
    assert any(p.name == "Yamamoto VX Ronin Hoverbike" for p in cb_presets)

    # --- Admin global stats reports all 9 rule systems including maneuvers & destinies ---
    from app.services.admin_service import get_global_table_stats
    from app.user_roles import UserRole

    admin_ctx = UserContext(
        id=test_user.id,
        username=test_user.username,
        email=test_user.email,
        role=UserRole.ADMIN,
        is_active=True,
    )
    stats = await get_global_table_stats(db_session, admin_ctx)
    sources = {row["source"] for row in stats}
    assert len(sources) == 11
    assert SheetStyle.DRAW_STEEL.value in sources
    assert SheetStyle.DAGGERHEART.value in sources
    dh_row = next(r for r in stats if r["source"] == SheetStyle.DAGGERHEART.value)
    assert dh_row["classes"] == 13
    assert dh_row["cards"] == 321  # 210 Domain + 26 Subclass + 24 Ancestry + 15 Community + 6 Transformation + 40 Forms/Stances
    assert dh_row["weapons"] >= 300
    assert dh_row["armor"] >= 60
    assert dh_row["items"] == 240  # 120 Items + 120 Consumables
    assert dh_row["abilities"] == 311  # 264 Adversaries (129 Core + 135 H&F) + 47 Environments (19 Core + 28 H&F)
    dh_presets = await list_ally_presets(db_session, SheetStyle.DAGGERHEART, owner)
    assert len(dh_presets) == 311
    assert sum(1 for p in dh_presets if p.ally_type == "Adversary") == 264
    assert sum(1 for p in dh_presets if p.ally_type == "Environment") == 47
    acid_b = next(p for p in dh_presets if p.name == "Acid Burrower")
    assert acid_b.extra_meta["kind"] == "adversary" and acid_b.extra_meta["adv_type"] == "solo"
    vast_d = next(p for p in dh_presets if p.name == "Vast Desert")
    assert vast_d.extra_meta["kind"] == "environment" and vast_d.extra_meta["tier"] == 2
    dh_weapons = await list_weapons(db_session, SheetStyle.DAGGERHEART, owner_id=test_user.id)
    assert any(w.name == "Katana" and w.damage == "d10+3 phy" for w in dh_weapons)  # Hope & Fear
    assert any(w.name == "Broadsword" and w.damage == "d8 phy" for w in dh_weapons)  # Core SRD
    dh_armor = await list_armor(db_session, SheetStyle.DAGGERHEART, owner_id=test_user.id)
    assert any(a.name == "Gambeson Armor" and a.base_ac == 3 for a in dh_armor)
    assert any(a.name == "Mage Robes" and a.base_ac == 2 for a in dh_armor)  # Hope & Fear
    dh_items = await list_items(db_session, SheetStyle.DAGGERHEART, owner_id=test_user.id)
    assert sum(1 for i in dh_items if i.is_consumable) == 120
    ds_row = next(r for r in stats if r["source"] == SheetStyle.DRAW_STEEL.value)
    assert ds_row["classes"] == 11
    assert ds_row["cards"] >= 1800
    assert ds_row["abilities"] >= 570

    # Verify Admin stats split `options` (Feats/Heritages/Cultures/Backgrounds/Archetypes)
    # cleanly from `abilities` (Bestiary/Allies/Templates/Shadow Amps) across all 7 5e systems
    by_src = {r["source"]: r for r in stats}
    assert by_src[SheetStyle.DND5E.value]["options"] >= 200
    assert by_src[SheetStyle.DND5E_2024.value]["options"] >= 200
    assert by_src[SheetStyle.A5E.value]["options"] >= 1750
    assert by_src[SheetStyle.UM5.value]["options"] >= 380
    assert by_src[SheetStyle.VOIDRUNNER.value]["options"] >= 300
    assert by_src[SheetStyle.GENEFUNK.value]["options"] >= 220
    assert by_src[SheetStyle.CARBON.value]["options"] >= 80
    assert by_src[SheetStyle.DAGGERHEART.value]["options"] == 0

    ds_presets = await list_ally_presets(db_session, SheetStyle.DRAW_STEEL, owner)
    assert len(ds_presets) >= 500
    assert all(p.ally_type != "Malice" for p in ds_presets)
    assert any(p.ally_type == "Monster" and p.extra_meta.get("ev") is not None for p in ds_presets)
    assert any(p.ally_type == "Dynamic Terrain" for p in ds_presets)

    ds_malice_sets = await list_draw_steel_malice_sets(db_session, test_user.id)
    assert len(ds_malice_sets) >= 60
    assert any(m["name"] == "Basic Malice" for m in ds_malice_sets)
    assert SheetStyle.CARBON.value in sources
    assert SheetStyle.GENEFUNK.value in sources
    assert SheetStyle.DND5E_2024.value in sources
    assert SheetStyle.DND5E.value in sources
    dnd24_row = next(r for r in stats if r["source"] == SheetStyle.DND5E_2024.value)
    assert dnd24_row["spells"] == 339
    assert dnd24_row["abilities"] == 326  # 92 Animals + 234 Monsters A-Z
    a5e_row = next(r for r in stats if r["source"] == SheetStyle.A5E.value)
    assert a5e_row["maneuvers"] >= 470
    assert a5e_row["spells"] >= 1294
    assert a5e_row["abilities"] >= 1390
    assert a5e_row["destinies"] == 24


def test_all_json_catalogs_match_postgres_column_types():
    """Verify every JSON catalog value matches its SQLAlchemy column type.

    SQLite silently coerces ints into VARCHAR columns, whereas Postgres/asyncpg
    raises DataError at runtime. Catching mismatches here protects production
    reseeds.
    """
    import json
    from sqlalchemy import Boolean, Integer, String
    from app.cli.ingest import _JSON_KIND_TO_MODEL

    mismatches: list[str] = []
    for path in sorted(REPO_DATA_DIR.rglob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        model_cls = _JSON_KIND_TO_MODEL.get(str(payload.get("kind", "")).lower())
        assert model_cls is not None, f"Unknown kind in {path}"
        cols = {c.name: c.type for c in model_cls.__table__.columns}
        for item in payload["items"]:
            for k, v in item.items():
                if k not in cols or v is None:
                    continue
                ct = cols[k]
                if isinstance(ct, String) and not isinstance(v, (str, dict, list)):
                    mismatches.append(f"{path.relative_to(REPO_DATA_DIR)}:{item.get('name')}.{k} ({type(v).__name__} != str)")
                elif isinstance(ct, Integer) and (isinstance(v, bool) or not isinstance(v, int)):
                    mismatches.append(f"{path.relative_to(REPO_DATA_DIR)}:{item.get('name')}.{k} ({type(v).__name__} != int)")
                elif isinstance(ct, Boolean) and not isinstance(v, bool):
                    mismatches.append(f"{path.relative_to(REPO_DATA_DIR)}:{item.get('name')}.{k} ({type(v).__name__} != bool)")
    assert mismatches == []
