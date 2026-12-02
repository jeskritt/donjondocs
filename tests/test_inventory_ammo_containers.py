"""Unit tests for weapon ammo/magazine tracking and inventory containers."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.builders.shadowrun_anarchy import ShadowrunAnarchyBuilder
from app.rule_systems import SheetStyle
from app.schemas.char_sheet_global import InventoryContainer, WeaponAmmo
from app.schemas.char_sheet_specific import InventoryItem
from app.schemas.registry import parse_character
from app.schemas.shadowrun_anarchy import (
    AnarchyCharacter,
    AnarchyEquipmentItem,
    AnarchyWeapon,
)
from app.services.inventory_helpers import (
    adjust_weapon_ammo,
    default_ammo_for_weapon_notes,
    is_thrown_weapon,
    looks_like_container_item,
    parse_ammo_bundle,
    parse_weapon_magazine_capacity,
    parse_weight_value,
    reload_weapon_ammo,
    remove_container_and_unassign,
    summarize_container_stats,
)


@pytest.mark.parametrize(
    ("notes", "expected"),
    [
        ("TL2 Light, Mag+ (15 rounds), Mod(S/U) | Mastery: Slow", 15),
        ("TL2 Auto (1d8), Mag (30 rounds), Special | Mastery: Vex", 30),
        ("TL0 Breech (2 shells, 10G), Double (2d8), Shotgun | Mastery: Push", 2),
        ("TL2 Load(40 rounds), Light", 40),
        ("TL0 Cap&Ball (5 shots), Draw", 5),
        ("TL0 Muzzle (1 shot), Flint", 1),
        ("TL2 Light, Mag (2 M-cell) | Mastery: Sap", 2),
        ("Ammo: 9mm | 17 Shots, Light, Unlocked", 17),
        ("Ammo: 5.56mm | 30 Shots (2 Handed), Spray, Biolocked", 30),
        ("Recoil 1 | Close, light, reload (15)", 15),
        ("Recoil 0 | Reload (6), two-handed", 6),
        ("Ammunition (range 50/150), reload (20 shots), simple", 20),
        ("Ammunition (range 150/600), reload (1 shot), two-handed", 1),
        ("Loading (holds 6 bullets)", 6),
        # Melee / bows / thrown should NOT false-positive
        ("Finesse, Light, Thrown (Range 20/60) | Mastery: Nick", None),
        ("Ammunition (Range 150/600), Heavy, Two-Handed", None),
        ("Versatile (1d10), Double (2d8)", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_weapon_magazine_capacity(notes, expected):
    assert parse_weapon_magazine_capacity(notes) == expected


def test_is_thrown_and_container_heuristics():
    assert is_thrown_weapon("Light, Thrown (20/60)") is True
    assert is_thrown_weapon("Finesse, Light") is False
    assert looks_like_container_item("Backpack") is True
    assert looks_like_container_item("Scroll Case") is True
    assert looks_like_container_item("Custom Box", is_container_flag=True) is True
    assert looks_like_container_item("Longsword", is_container_flag=False) is False


@pytest.mark.parametrize(
    ("name", "item_type", "effects", "expected"),
    [
        ("Arrows (20)", "Ammunition", "", (20, "Arrows", True)),
        ("Crossbow bolts (20)", "Gear", "", (20, "Crossbow bolts", True)),
        ("Blowgun needles (50)", "Ammunition", "", (50, "Blowgun needles", True)),
        (
            "Arrows / Bolts — High Penetration Bodkin (TL1+, 5)",
            "Ammunition",
            "",
            (5, "Arrows / Bolts — High Penetration Bodkin (TL1+)", True),
        ),
        ("GPS Bullets (10mm x10)", "Ammunition", "", (10, "GPS Bullets (10mm)", True)),
        ("Traditional bullet (1d4-1d6)", "Ammunition", "QTY 20; Fits/dmg: 1d4-1d6", (20, "Traditional bullet (1d4-1d6)", True)),
        ("Caseless round", "Ammunition", "QTY 20; Fits any", (20, "Caseless round", True)),
        # Whole-unit magazines / cells / kegs detect pack size, default_unpack=False
        ("Caster cell (light/medium/heavy caster; 20)", "Ammunition", "", (20, "Caster cell (light/medium/heavy caster)", False)),
        ("Firearm magazine (pistol/rifle/cannon; 20)", "Ammunition", "", (20, "Firearm magazine (pistol/rifle/cannon)", False)),
        ("Minigun Keg (30 shots)", "Ammunition", "", (30, "Minigun Keg", False)),
        # Non-bundle or single items return None
        ("Quiver", "Adventuring Gear", "", (None, "Quiver", False)),
        ("Spare Magazine — Handgun", "Ammunition", "", (None, "Spare Magazine — Handgun", False)),
        ("Rope, hempen (50 feet)", "Gear", "", (None, "Rope, hempen (50 feet)", False)),
    ],
)
def test_parse_ammo_bundle(name, item_type, effects, expected):
    assert parse_ammo_bundle(name, item_type, effects) == expected


def test_default_ammo_for_weapon_notes():
    ammo = default_ammo_for_weapon_notes("TL2 Light, Mag+ (15 rounds)")
    assert ammo == {
        "mode": "magazine",
        "loaded": 15,
        "capacity": 15,
        "linked_item_id": None,
        "reload_consumes": "magazine",
        "label": "",
    }
    assert default_ammo_for_weapon_notes("Finesse, light") is None


def test_magazine_fire_and_reload_consumes_mag():
    inv = [
        InventoryItem(
            id="w-glock",
            item_type="weapon",
            name="Glock 19",
            ammo=WeaponAmmo(
                mode="magazine",
                loaded=15,
                capacity=15,
                linked_item_id="i-mag",
                reload_consumes="magazine",
            ),
        ).model_dump(),
        InventoryItem(
            id="i-mag",
            item_type="item",
            name="9mm Magazine",
            quantity=3,
        ).model_dump(),
    ]

    # Fire 2 rounds
    inv, _, notice = adjust_weapon_ammo(inv, "w-glock", -1)
    assert notice is None
    assert inv[0]["ammo"]["loaded"] == 14
    assert inv[1]["quantity"] == 3

    inv, _, notice = adjust_weapon_ammo(inv, "w-glock", -1)
    assert inv[0]["ammo"]["loaded"] == 13

    # Reload consumes 1 magazine from inventory
    inv, _, notice, changed = reload_weapon_ammo(inv, "w-glock")
    assert changed is True
    assert notice is None
    assert inv[0]["ammo"]["loaded"] == 15
    assert inv[1]["quantity"] == 2

    # Reloading when already full does not consume a mag
    inv, _, notice, changed = reload_weapon_ammo(inv, "w-glock")
    assert changed is False
    assert "full" in (notice or "").lower()
    assert inv[1]["quantity"] == 2

    # Deplete reserve and attempt reload
    inv[0]["ammo"]["loaded"] = 0
    inv[1]["quantity"] = 0
    inv, _, notice, changed = reload_weapon_ammo(inv, "w-glock")
    assert changed is False
    assert "Out of 9mm Magazine" in (notice or "")
    assert inv[0]["ammo"]["loaded"] == 0


def test_magazine_reload_consumes_loose_rounds_and_partial_reload():
    inv = [
        InventoryItem(
            id="w-shot",
            item_type="weapon",
            name="Pump Shotgun",
            ammo=WeaponAmmo(
                mode="magazine",
                loaded=2,
                capacity=6,
                linked_item_id="i-shells",
                reload_consumes="round",
            ),
        ).model_dump(),
        InventoryItem(
            id="i-shells",
            item_type="item",
            name="12G Shells",
            quantity=6,
        ).model_dump(),
    ]

    # Reload needs 4 rounds -> pulls 4 from 6, leaving 2
    inv, _, notice, changed = reload_weapon_ammo(inv, "w-shot")
    assert changed is True
    assert notice is None
    assert inv[0]["ammo"]["loaded"] == 6
    assert inv[1]["quantity"] == 2

    # Fire 5 rounds -> 1 loaded; reload pulls remaining 2 -> partial reload to 3/6
    inv[0]["ammo"]["loaded"] = 1
    inv, _, notice, changed = reload_weapon_ammo(inv, "w-shot")
    assert changed is True
    assert "Partial reload (+2)" in (notice or "")
    assert inv[0]["ammo"]["loaded"] == 3
    assert inv[1]["quantity"] == 0


def test_magazine_reload_unlinked():
    inv = [
        InventoryItem(
            id="w-rifle",
            item_type="weapon",
            name="HK433",
            ammo=WeaponAmmo(mode="magazine", loaded=4, capacity=30),
        ).model_dump(),
    ]
    inv, _, notice, changed = reload_weapon_ammo(inv, "w-rifle")
    assert changed is True
    assert notice is None
    assert inv[0]["ammo"]["loaded"] == 30


def test_reserve_link_and_weapon_quantity_modes():
    inv = [
        InventoryItem(
            id="w-bow",
            item_type="weapon",
            name="Longbow",
            ammo=WeaponAmmo(mode="reserve", linked_item_id="i-arrows"),
        ).model_dump(),
        InventoryItem(
            id="w-axe",
            item_type="weapon",
            name="Handaxe",
            quantity=4,
            ammo=WeaponAmmo(mode="quantity"),
        ).model_dump(),
        InventoryItem(
            id="i-arrows",
            item_type="item",
            name="Arrows",
            quantity=20,
        ).model_dump(),
    ]

    inv, _, notice = adjust_weapon_ammo(inv, "w-bow", -1)
    assert notice is None
    assert inv[2]["quantity"] == 19

    inv, _, notice = adjust_weapon_ammo(inv, "w-axe", -1)
    assert notice is None
    assert inv[1]["quantity"] == 3

    # Clamps at 0
    inv[1]["quantity"] = 0
    inv, _, _ = adjust_weapon_ammo(inv, "w-axe", -1)
    assert inv[1]["quantity"] == 0


def test_anarchy_separate_weapons_and_equipment_lists():
    weapons = [
        AnarchyWeapon(
            id="aw-1",
            name="Ares Predator",
            ammo=WeaponAmmo(
                mode="magazine",
                loaded=10,
                capacity=15,
                linked_item_id="ae-mag",
                reload_consumes="magazine",
            ),
        ).model_dump(),
    ]
    equipment = [
        AnarchyEquipmentItem(id="ae-mag", name="Heavy Pistol Clip", quantity=2).model_dump(),
    ]

    weapons, equipment, notice = adjust_weapon_ammo(weapons, "aw-1", -1, reserve_items=equipment)
    assert notice is None
    assert weapons[0]["ammo"]["loaded"] == 9
    assert equipment[0]["quantity"] == 2

    weapons, equipment, notice, changed = reload_weapon_ammo(weapons, "aw-1", reserve_items=equipment)
    assert changed is True
    assert notice is None
    assert weapons[0]["ammo"]["loaded"] == 15
    assert equipment[0]["quantity"] == 1


def test_container_weight_summary_and_safe_delete():
    assert parse_weight_value("5 lb.") == (5.0, "lb")
    assert parse_weight_value("0.5 lbs") == (0.5, "lb")
    assert parse_weight_value("—") is None

    items = [
        {"name": "Rations", "weight": "2 lb.", "quantity": 5, "container_id": "c-pack"},
        {"name": "Rope", "weight": "10 lb.", "quantity": 1, "container_id": "c-pack"},
    ]
    assert summarize_container_stats(items) == "2 items • 20 lb"

    containers = [
        InventoryContainer(id="c-pack", name="Backpack").model_dump(),
        InventoryContainer(id="c-case", name="Scroll Case").model_dump(),
    ]
    new_c, [new_items] = remove_container_and_unassign(containers, [items], "c-pack")
    assert [c["id"] for c in new_c] == ["c-case"]
    assert all(it["container_id"] is None for it in new_items)


def test_schema_round_trip_5e_and_anarchy():
    # 5e-family Character round-trip (legacy items without id auto-generate id)
    sample_path = Path("examples/Marcus Hale (UM5 Armoury).json")
    raw = json.loads(sample_path.read_text(encoding="utf-8"))["character_data"]
    raw["inventory_containers"] = [
        {"id": "c1", "name": "Tactical Pack", "kind": "container", "notes": "Range gear", "carried": True},
        {"id": "c2", "name": "Consumables", "kind": "category", "notes": "Potions & stims"},
    ]
    raw["inventory"].append(
        {"item_type": "item", "name": "5.56mm Magazine", "quantity": 4, "container_id": "c1"},
    )
    parsed = parse_character(SheetStyle.UM5, raw)
    assert len(parsed.inventory_containers) == 2
    assert parsed.inventory_containers[0].kind == "container"
    assert parsed.inventory_containers[1].kind == "category"
    assert all(it.id for it in parsed.inventory)
    mag_item = next(it for it in parsed.inventory if it.name == "5.56mm Magazine")
    assert mag_item.container_id == "c1"

    # Shadowrun: Anarchy 2.0 round-trip + builder passthrough
    runner = AnarchyCharacter(
        name="Vex",
        inventory_containers=[InventoryContainer(id="bag1", name="Duffel Bag", carried=False)],
        weapons=[
            AnarchyWeapon(
                id="w1",
                name="Katana",
                container_id="bag1",
                quantity=2,
                ammo=WeaponAmmo(mode="quantity"),
            )
        ],
        equipment=[
            AnarchyEquipmentItem(id="e1", name="Credstick", quantity=3, container_id="bag1")
        ],
    )
    vd = ShadowrunAnarchyBuilder(runner).build()
    assert vd["inventory_containers"][0]["name"] == "Duffel Bag"
    assert vd["weapons"][0]["container_id"] == "bag1"
    assert vd["weapons"][0]["ammo"]["mode"] == "quantity"
    assert vd["equipment"][0]["quantity"] == 3
    assert vd["equipment"][0]["container_id"] == "bag1"
