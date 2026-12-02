"""Playwright E2E tests for drag-to-reorder, cross-container drag, and Sort menus."""

from __future__ import annotations

import json
import re
from pathlib import Path

from playwright.sync_api import Page, expect

from tests.e2e.helpers import (
    active_dialog,
    fill_field,
    icon_button,
    select_quasar_option,
    sheet_card,
)


def _import_character_json(page: Page, base_url: str, tmp_path: Path, payload: dict) -> None:
    char_file = tmp_path / "reorder_hero.json"
    char_file.write_text(json.dumps(payload), encoding="utf-8")

    page.goto(f"{base_url}/characters")
    expect(page.get_by_text("My Characters").first).to_be_visible()
    page.get_by_role("button", name="Import").click()
    dlg = active_dialog(page)
    dlg.locator('input[type="file"]').set_input_files(str(char_file))
    expect(dlg).to_be_hidden()

    table = page.locator(".q-table")
    char_name = payload["name"]
    expect(table.get_by_text(char_name).first).to_be_visible()
    table.locator("tbody tr", has_text=char_name).first.click()
    expect(page).to_have_url(re.compile(r"/character/[0-9a-f-]+"))
    expect(page.get_by_text(char_name).first).to_be_visible()


def test_reorder_sort_menus_and_cross_container_drag_e2e(
    authed_page: Page, e2e_server: dict[str, str], tmp_path: Path
) -> None:
    """Verify:
    1. Weapons `Sort -> Name (A-Z)` sorts and persists across reload.
    2. Weapons drag-to-reorder via `.drag-handle` updates order and persists across reload.
    3. Cross-container drag on Items moves an item from Backpack into empty Belt Pouch
       and persists across reload (while keeping the assign-container button intact).
    4. Spells `Sort:` switches between `Level -> Name`, `Name (A-Z)`, and `Custom (Drag)`,
       persists `Custom (Drag)` across reload, and `Reset` restores `Level -> Name`.
    """
    payload = {
        "version": 7,
        "name": "Orderly Otto",
        "style": "Dungeons & Dragons 5e",
        "character_data": {
            "name": "Orderly Otto",
            "style": "Dungeons & Dragons 5e",
            "owner_id": "00000000-0000-0000-0000-000000000001",
            "race": {"ancestry": "Human", "culture": None, "lineage": None},
            "background": "Sage",
            "prof_bonus": 3,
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
            "level": 5,
            "classes": [{"name": "Wizard", "level": 5, "hit_dice": "d6"}],
            "inventory_containers": [
                {"id": "bag-backpack", "name": "Backpack", "kind": "container", "carried": True},
                {"id": "bag-pouch", "name": "Belt Pouch", "kind": "container", "carried": True},
            ],
            "inventory": [
                {"id": "w-z", "item_type": "weapon", "name": "Zweihander", "damage": "2d6", "equipped": False},
                {"id": "w-a", "item_type": "weapon", "name": "Acid Dagger", "damage": "1d4", "equipped": True},
                {"id": "i-rope", "item_type": "item", "name": "Hempen Rope", "quantity": 1, "container_id": "bag-backpack"},
                {"id": "i-torch", "item_type": "item", "name": "Torch", "quantity": 3, "container_id": "bag-backpack"},
            ],
            "magic_resources": [
                {
                    "id": "mr-1",
                    "name": "Wizard Slots",
                    "magic_type": "Slots / Level",
                    "attribute": "INT",
                    "current": [4, 3, 2],
                    "maximum": [4, 3, 2],
                }
            ],
            "spells": [
                {"id": "sp-fireball", "name": "Fireball", "level": 3, "prepared": False},
                {"id": "sp-acid", "name": "Acid Splash", "level": 0, "prepared": False},
                {"id": "sp-shield", "name": "Shield", "level": 1, "prepared": True},
            ],
        },
        "allies": [],
        "notes": [],
    }
    _import_character_json(authed_page, e2e_server["base_url"], tmp_path, payload)

    eq_card = sheet_card(authed_page, "Equipment")

    # --- 1. Weapons Sort -> Name (A-Z) ---
    eq_card.get_by_role("tab", name="Weapons", exact=True).click()
    w_panel = eq_card.locator(".q-tab-panel", has_text="Zweihander").first
    expect(w_panel).to_be_visible()

    def _weapon_order() -> list[str]:
        txt = w_panel.inner_text()
        return sorted(
            ["Zweihander", "Acid Dagger"],
            key=lambda n: txt.index(n),
        )

    assert _weapon_order() == ["Zweihander", "Acid Dagger"]

    w_panel.get_by_role("button", name="Sort").click()
    authed_page.locator(".q-menu .q-item", has_text="Name (A–Z)").click()
    expect(w_panel).to_be_visible()
    authed_page.wait_for_timeout(400)
    assert _weapon_order() == ["Acid Dagger", "Zweihander"]

    # Reload and confirm persisted order.
    authed_page.reload()
    eq_card = sheet_card(authed_page, "Equipment")
    eq_card.get_by_role("tab", name="Weapons", exact=True).click()
    w_panel = eq_card.locator(".q-tab-panel", has_text="Zweihander").first
    expect(w_panel).to_be_visible()
    assert _weapon_order() == ["Acid Dagger", "Zweihander"]

    # --- 2. Weapons drag-to-reorder via .drag-handle ---
    handles = w_panel.locator(".drag-handle")
    expect(handles).to_have_count(2)
    handles.nth(1).drag_to(handles.nth(0))
    authed_page.wait_for_timeout(500)
    assert _weapon_order() == ["Zweihander", "Acid Dagger"]

    authed_page.reload()
    eq_card = sheet_card(authed_page, "Equipment")
    eq_card.get_by_role("tab", name="Weapons", exact=True).click()
    w_panel = eq_card.locator(".q-tab-panel", has_text="Zweihander").first
    expect(w_panel).to_be_visible()
    assert _weapon_order() == ["Zweihander", "Acid Dagger"]

    # --- 3. Cross-container drag on Items (Backpack -> empty Belt Pouch) ---
    eq_card.get_by_role("tab", name="Items", exact=True).click()
    i_panel = eq_card.locator(".q-tab-panel", has_text="Backpack").first
    expect(i_panel).to_be_visible()

    backpack_exp = i_panel.locator(".q-expansion-item", has_text="Backpack").first
    pouch_exp = i_panel.locator(".q-expansion-item", has_text="Belt Pouch").first
    expect(backpack_exp.get_by_text("Hempen Rope")).to_be_visible()
    expect(pouch_exp.get_by_text("Empty — drag items here.")).to_be_visible()

    # Assign-container button is still present alongside drag handle.
    rope_row = backpack_exp.locator("div.row", has_text="Hempen Rope").first
    expect(rope_row.locator(".drag-handle")).to_be_visible()
    expect(icon_button(rope_row, "drive_file_move")).to_be_visible()

    # Wait for Quasar tab-slide animation to settle, then drag Hempen Rope into Belt Pouch.
    pouch_drop_zone = pouch_exp.locator(".q-expansion-item__content .min-h-\\[24px\\]").first
    authed_page.wait_for_timeout(450)
    pouch_drop_zone.scroll_into_view_if_needed()
    src_box = rope_row.locator(".drag-handle").bounding_box()
    dst_box = pouch_drop_zone.bounding_box()
    assert src_box is not None and dst_box is not None
    authed_page.mouse.move(src_box["x"] + src_box["width"] / 2, src_box["y"] + src_box["height"] / 2)
    authed_page.mouse.down()
    authed_page.mouse.move(dst_box["x"] + dst_box["width"] / 2, dst_box["y"] + dst_box["height"] / 2, steps=15)
    authed_page.wait_for_timeout(250)
    authed_page.mouse.move(dst_box["x"] + dst_box["width"] / 2 + 2, dst_box["y"] + dst_box["height"] / 2, steps=3)
    authed_page.wait_for_timeout(150)
    authed_page.mouse.up()
    expect(pouch_exp.get_by_text("Hempen Rope")).to_be_visible()

    # Reload and verify Hempen Rope persisted inside Belt Pouch.
    authed_page.reload()
    eq_card = sheet_card(authed_page, "Equipment")
    eq_card.get_by_role("tab", name="Items", exact=True).click()
    i_panel = eq_card.locator(".q-tab-panel", has_text="Backpack").first
    pouch_exp = i_panel.locator(".q-expansion-item", has_text="Belt Pouch").first
    expect(pouch_exp.get_by_text("Hempen Rope")).to_be_visible()

    # --- 4. Spells Sort dropdown (Level -> Custom (Drag) + Reset) ---
    feat_card = sheet_card(authed_page, "Abilities, Magic & Features")
    feat_card.get_by_role("tab", name="Magic", exact=True).click()
    m_panel = feat_card.locator(".q-tab-panel", has_text="Fireball").first
    expect(m_panel).to_be_visible()

    def _spell_order() -> list[str]:
        txt = m_panel.inner_text()
        return sorted(["Acid Splash", "Shield", "Fireball"], key=lambda n: txt.index(n))

    # Default Level -> Name: Acid Splash (0), Shield (1), Fireball (3)
    assert _spell_order() == ["Acid Splash", "Shield", "Fireball"]
    expect(m_panel.locator(".drag-handle")).to_have_count(0)

    # Switch to Custom (Drag): shows drag handles and Reset button, displays stored order.
    sort_sel = m_panel.locator(".q-select").last
    sort_sel.click()
    authed_page.locator(".q-menu .q-item", has_text="Custom (Drag)").click()
    expect(m_panel.locator(".drag-handle")).to_have_count(3)
    expect(m_panel.get_by_role("button", name="Reset")).to_be_visible()
    assert _spell_order() == ["Fireball", "Acid Splash", "Shield"]

    # Reload and confirm Custom (Drag) mode persisted.
    authed_page.reload()
    feat_card = sheet_card(authed_page, "Abilities, Magic & Features")
    feat_card.get_by_role("tab", name="Magic", exact=True).click()
    m_panel = feat_card.locator(".q-tab-panel", has_text="Fireball").first
    expect(m_panel.locator(".drag-handle")).to_have_count(3)
    assert _spell_order() == ["Fireball", "Acid Splash", "Shield"]

    # Click Reset -> stored order resets to Level -> Name.
    m_panel.get_by_role("button", name="Reset").click()
    authed_page.wait_for_timeout(400)
    assert _spell_order() == ["Acid Splash", "Shield", "Fireball"]
