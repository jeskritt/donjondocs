"""Unit tests for drag-to-reorder, cross-container moves, and list sorting helpers."""

from __future__ import annotations

from app.schemas.char_sheet_global import SheetStyle
from app.schemas.char_sheet_specific import Character, InventoryItem
from app.services.reorder_helpers import (
    move_item_to_container_order,
    reorder_by_ordered_ids,
    sort_maneuvers_for_display,
    sort_spells_for_display,
    sort_subset_in_place,
)


def test_reorder_by_ordered_ids_preserves_other_slots():
    """Reordering weapons leaves armor and item indices untouched."""
    full = [
        {"id": "w1", "item_type": "weapon", "name": "Dagger"},
        {"id": "a1", "item_type": "armor", "name": "Chain"},
        {"id": "w2", "item_type": "weapon", "name": "Longsword"},
        {"id": "i1", "item_type": "item", "name": "Rope"},
        {"id": "w3", "item_type": "weapon", "name": "Axe"},
    ]
    reordered = reorder_by_ordered_ids(full, ["w3", "w1", "w2"])
    assert [x["id"] for x in reordered] == ["w3", "a1", "w1", "i1", "w2"]


def test_reorder_by_ordered_ids_filtered_subset():
    """Reordering only visible filtered spells preserves hidden spells in place."""
    spells = [
        {"id": "s1", "name": "Shield", "prepared": True},
        {"id": "s2", "name": "Detect Magic", "prepared": False},
        {"id": "s3", "name": "Fireball", "prepared": True},
        {"id": "s4", "name": "Light", "prepared": False},
        {"id": "s5", "name": "Misty Step", "prepared": True},
    ]
    reordered = reorder_by_ordered_ids(spells, ["s5", "s3", "s1"])
    assert [s["id"] for s in reordered] == ["s5", "s2", "s3", "s4", "s1"]


def test_reorder_by_ordered_ids_ignores_unknown_and_duplicates():
    full = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
    reordered = reorder_by_ordered_ids(full, ["c", "c", "missing", "a", "b"])
    assert [x["id"] for x in reordered] == ["c", "a", "b"]


def test_move_item_to_container_order_between_containers():
    """Dragging an item from bag A into the middle of bag B updates container_id and order."""
    full = [
        {"id": "w1", "item_type": "weapon", "container_id": None},
        {"id": "i1", "item_type": "item", "container_id": "bagA"},
        {"id": "i2", "item_type": "item", "container_id": "bagB"},
        {"id": "i3", "item_type": "item", "container_id": "bagB"},
    ]
    moved = move_item_to_container_order(full, "i1", "bagB", ["i2", "i1", "i3"])
    bag_b = [x["id"] for x in moved if x.get("container_id") == "bagB"]
    assert bag_b == ["i2", "i1", "i3"]
    assert moved[0]["id"] == "w1"
    assert next(x for x in moved if x["id"] == "i1")["container_id"] == "bagB"


def test_move_item_to_empty_container_and_back_to_loose():
    """Dropping into an empty container and back into Loose Gear (None) both work cleanly."""
    full = [
        InventoryItem(id="i1", item_type="item", name="Torch", container_id="bagA"),
        InventoryItem(id="i2", item_type="item", name="Rations", container_id="bagA"),
    ]
    # Drop i1 into empty bagB
    step1 = move_item_to_container_order(full, "i1", "bagB", ["i1"])
    assert next(x for x in step1 if x.id == "i1").container_id == "bagB"
    assert next(x for x in step1 if x.id == "i2").container_id == "bagA"

    # Drop i1 into Loose Gear (container_id = None)
    step2 = move_item_to_container_order(step1, "i1", None, ["i1"])
    assert next(x for x in step2 if x.id == "i1").container_id is None


def test_move_item_same_container_reorder():
    full = [
        {"id": "i1", "container_id": "bagA"},
        {"id": "i2", "container_id": "bagA"},
        {"id": "i3", "container_id": "bagA"},
    ]
    reordered = move_item_to_container_order(full, "i3", "bagA", ["i3", "i1", "i2"])
    assert [x["id"] for x in reordered] == ["i3", "i1", "i2"]


def test_sort_subset_in_place_leaves_non_matching_items_alone():
    full = [
        {"id": "w1", "item_type": "weapon", "name": "Longsword", "equipped": False},
        {"id": "a1", "item_type": "armor", "name": "Leather", "equipped": True},
        {"id": "w2", "item_type": "weapon", "name": "Battleaxe", "equipped": True},
    ]
    by_name = sort_subset_in_place(
        full,
        lambda d: d["item_type"] == "weapon",
        lambda d: d["name"].lower(),
    )
    assert [x["id"] for x in by_name] == ["w2", "a1", "w1"]

    by_eq = sort_subset_in_place(
        full,
        lambda d: d["item_type"] == "weapon",
        lambda d: (0 if d["equipped"] else 1, d["name"].lower()),
    )
    assert [x["id"] for x in by_eq] == ["w2", "a1", "w1"]


def test_sort_spells_and_maneuvers_modes():
    spells = [
        {"id": "1", "name": "Fireball", "level": 3, "prepared": False},
        {"id": "2", "name": "Acid Splash", "level": 0, "prepared": False},
        {"id": "3", "name": "Shield", "level": 1, "prepared": True},
    ]
    assert [s["name"] for s in sort_spells_for_display(spells, "level")] == [
        "Acid Splash", "Shield", "Fireball"
    ]
    assert [s["name"] for s in sort_spells_for_display(spells, "name")] == [
        "Acid Splash", "Fireball", "Shield"
    ]
    assert [s["name"] for s in sort_spells_for_display(spells, "prepared")] == [
        "Shield", "Acid Splash", "Fireball"
    ]
    assert [s["name"] for s in sort_spells_for_display(spells, "custom")] == [
        "Fireball", "Acid Splash", "Shield"
    ]

    maneuvers = [
        {"id": "m1", "name": "Whirlwind", "degree": 3},
        {"id": "m2", "name": "Disarm", "degree": 1},
        {"id": "m3", "name": "Charge", "degree": 1},
    ]
    assert [m["name"] for m in sort_maneuvers_for_display(maneuvers, "degree")] == [
        "Charge", "Disarm", "Whirlwind"
    ]
    assert [m["name"] for m in sort_maneuvers_for_display(maneuvers, "name")] == [
        "Charge", "Disarm", "Whirlwind"
    ]
    assert [m["name"] for m in sort_maneuvers_for_display(maneuvers, "custom")] == [
        "Whirlwind", "Disarm", "Charge"
    ]


def test_character_sort_mode_defaults_and_roundtrip():
    base = {
        "name": "Aria",
        "style": SheetStyle.DND5E.value,
        "owner_id": "owner-1",
        "race": {"ancestry": "Elf", "culture": None, "lineage": None},
        "background": "Sage",
        "prof_bonus": 2,
        "ac": {"base": 10, "misc": 0},
        "initiative": {"base": 0, "misc": 0},
        "inspiration": False,
        "conditions": [],
        "speed": 30,
        "size": "Medium",
        "proficiency": {
            "weapon": [],
            "armor": [],
            "language": [],
            "instrument": [],
            "tool": [],
            "game": [],
        },
    }
    c = Character.model_validate(base)
    assert c.spell_sort == "level"
    assert c.maneuver_sort == "degree"

    c2 = Character.model_validate({
        **base,
        "spell_sort": "custom",
        "maneuver_sort": "name",
    })
    assert c2.spell_sort == "custom"
    assert c2.maneuver_sort == "name"
