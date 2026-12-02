"""Playwright E2E tests for weapon ammo/magazine tracking and inventory containers
across both the 5e-family sheet (UM5) and Shadowrun: Anarchy 2.0.
"""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect

from tests.e2e.helpers import (
    active_dialog,
    click_and_wait_refresh,
    fill_field,
    icon_button,
    select_quasar_option,
    sheet_card,
)


def test_um5_ammo_tracker_and_containers_e2e(
    authed_page: Page, e2e_server: dict[str, str]
):
    """Verify magazine auto-detection, mag-linked reload, weapon qty spinner,
    and collapsible inventory containers on a UM5 character sheet."""
    page = authed_page
    page.goto(f"{e2e_server['base_url']}/sheet/new")
    page.locator(".q-card").filter(has_text="Ultramodern5").click()

    dlg = active_dialog(page)
    fill_field(dlg, "Name", "Rook")
    dlg.get_by_role("button", name="Create").click()
    page.wait_for_url(re.compile(r"/character/"))

    equip = sheet_card(page, "Equipment")

    # 1. Switch to Items tab and create a physical container ("Tactical Pack")
    #    plus a logical category ("Consumables") via quick preset.
    equip.locator(".q-tab", has_text="Items").click()
    items_panel = equip.locator(".q-tab-panel").first
    items_panel.get_by_role("button", name="New Group").click()
    c_dlg = active_dialog(page)
    fill_field(c_dlg, "Group Name*", "Tactical Pack")
    fill_field(c_dlg, "Notes (optional)", "Range ammo & gear")
    c_dlg.get_by_role("button", name="Create").click()
    expect(items_panel.get_by_text("Tactical Pack")).to_be_visible()

    items_panel.get_by_role("button", name="New Group").click()
    cat_dlg = active_dialog(page)
    cat_dlg.get_by_role("button", name="Consumables", exact=True).click()
    cat_dlg.get_by_role("button", name="Create").click()
    expect(items_panel.get_by_text("Consumables")).to_be_visible()

    # 2. Add custom item "9mm Magazine" (Qty 3) directly into Tactical Pack.
    items_panel.get_by_role("button", name="Add Custom").click()
    it_dlg = active_dialog(page)
    fill_field(it_dlg, "Name*", "9mm Magazine")
    fill_field(it_dlg, "Quantity", "3")
    fill_field(it_dlg, "Weight", "0.5 lb")
    select_quasar_option(page, it_dlg, "Group / Container", "Tactical Pack")
    it_dlg.get_by_role("button", name="Add").click()
    expect(items_panel.get_by_text("9mm Magazine")).to_be_visible()
    expect(items_panel.get_by_text("(1 item • 1.5 lb)")).to_be_visible()

    # 3. Switch to Weapons tab and add Glock 19 from Library (auto-detects 15 shots).
    equip.locator(".q-tab", has_text="Weapons").click()
    expect(equip.get_by_text("No weapons carried.")).to_be_visible()
    w_panel = equip.locator(".q-tab-panel").filter(has_text="No weapons carried.").first
    w_panel.get_by_role("button", name="Add from Library").click()
    w_dlg = page.locator(".q-dialog .q-card").filter(has_text="Add Weapon from Library").last
    expect(w_dlg).to_be_visible()
    select_quasar_option(page, w_dlg, "Choose weapon", "Glock 19", filterable=True)
    expect(w_dlg.get_by_text("Enable magazine tracker (15 shots)")).to_be_visible()
    w_dlg.get_by_role("button", name="Add").click()

    w_panel = equip.locator(".q-tab-panel").filter(has_text="Glock 19").first
    expect(w_panel.get_by_text("Glock 19", exact=True)).to_be_visible()
    expect(w_panel.get_by_text("15/15")).to_be_visible()

    # 4. Edit Glock 19 to link 9mm Magazine (1 item per reload) and stow in Tactical Pack.
    icon_button(w_panel, "edit").first.click()
    e_dlg = active_dialog(page)
    select_quasar_option(page, e_dlg, "Group / Container", "Tactical Pack")
    select_quasar_option(page, e_dlg, "Linked Reserve Item (optional)", "9mm Magazine (Qty 3)")
    e_dlg.get_by_role("button", name="Save").click()

    expect(w_panel.get_by_text("×3")).to_be_visible()
    expect(w_panel.locator(".q-badge", has_text="Tactical Pack").first).to_be_visible()

    # 5. Fire once (15/15 -> 14/15), then Reload (15/15, reserve ×3 -> ×2).
    click_and_wait_refresh(page, icon_button(w_panel, "remove").first)
    expect(w_panel.get_by_text("14/15")).to_be_visible()

    click_and_wait_refresh(page, icon_button(w_panel, "refresh").first)
    expect(w_panel.get_by_text("15/15")).to_be_visible()
    expect(w_panel.get_by_text("×2")).to_be_visible()

    # 6. Add custom Throwing Knife with Weapon Quantity (+/-) mode and throw 1 (4 -> 3).
    w_panel.get_by_role("button", name="Add Custom").click()
    tk_dlg = active_dialog(page)
    fill_field(tk_dlg, "Name*", "Throwing Knife")
    fill_field(tk_dlg, "Quantity", "4")
    select_quasar_option(
        page,
        tk_dlg,
        "Tracking Mode",
        "Weapon Quantity +/- (e.g. Throwing Axes / Knives)",
    )
    tk_dlg.get_by_role("button", name="Add").click()
    expect(w_panel.get_by_text("Throwing Knife")).to_be_visible()

    tk_row = w_panel.locator("div.row").filter(has_text="Throwing Knife").first
    click_and_wait_refresh(page, icon_button(tk_row, "remove").first)
    expect(tk_row.get_by_text("3", exact=True)).to_be_visible()

    # 7. Reload page and verify full persistence (including reserve Qty 2 in Tactical Pack).
    page.reload()
    equip = sheet_card(page, "Equipment")
    expect(equip.get_by_text("15/15")).to_be_visible()
    expect(equip.get_by_text("×2")).to_be_visible()
    equip.locator(".q-tab", has_text="Items").click()
    expect(equip.locator(".q-expansion-item", has_text="Tactical Pack").first).to_be_visible()
    expect(equip.locator(".q-expansion-item", has_text="Consumables").first).to_be_visible()
    expect(equip.get_by_text("9mm Magazine")).to_be_visible()


def test_anarchy_ammo_tracker_and_containers_e2e(
    authed_page: Page, e2e_server: dict[str, str]
):
    """Verify containers + linked magazine ammo/reload on a Shadowrun: Anarchy 2.0 runner."""
    page = authed_page
    page.goto(f"{e2e_server['base_url']}/sheet/new")
    page.locator(".q-card").filter(has_text="Shadowrun: Anarchy 2.0").click()
    dlg = active_dialog(page)
    dlg.get_by_label("Streetname").fill("Jinx")
    dlg.get_by_role("button", name="Create").click()
    page.wait_for_url(re.compile(r"/character/"))

    gear_card = page.locator(".q-card").filter(
        has=page.get_by_role("button", name="Add Gear")
    ).first

    # 1. Create container "Go-Bag" and add "Heavy Pistol Clip" (Qty 2) into it.
    gear_card.get_by_role("button", name="New Group").click()
    c_dlg = active_dialog(page)
    fill_field(c_dlg, "Group Name*", "Go-Bag")
    c_dlg.get_by_role("button", name="Create").click()
    expect(gear_card.get_by_text("Go-Bag")).to_be_visible()

    gear_card.get_by_role("button", name="Add Gear").click()
    g_dlg = active_dialog(page)
    fill_field(g_dlg, "Item Name*", "Heavy Pistol Clip")
    fill_field(g_dlg, "Qty", "2")
    select_quasar_option(page, g_dlg, "Group / Container", "Go-Bag")
    g_dlg.get_by_role("button", name="Add").click()
    expect(gear_card.get_by_text("Heavy Pistol Clip")).to_be_visible()
    expect(gear_card.get_by_text("×2")).to_be_visible()

    # 2. Add weapon "Ares Predator" with magazine tracker linked to Heavy Pistol Clip.
    ws_card = page.locator(".q-card").filter(
        has=page.get_by_role("button", name="Add Weapon")
    ).first
    ws_card.get_by_role("button", name="Add Weapon").click()
    w_dlg = active_dialog(page)
    fill_field(w_dlg, "Weapon Name*", "Ares Predator")
    select_quasar_option(
        page,
        w_dlg,
        "Tracking Mode",
        "Magazine / Clip (loaded / capacity + Reload)",
    )
    fill_field(w_dlg, "Mag Capacity", "15")
    fill_field(w_dlg, "Loaded", "15")
    select_quasar_option(
        page,
        w_dlg,
        "Linked Reserve Item (optional)",
        "Heavy Pistol Clip (Qty 2)",
    )
    w_dlg.get_by_role("button", name="Add").click()

    expect(ws_card.get_by_text("Ares Predator")).to_be_visible()
    expect(ws_card.get_by_text("15/15")).to_be_visible()
    expect(ws_card.get_by_text("×2")).to_be_visible()

    # 3. Fire once (15/15 -> 14/15), then Reload (15/15, reserve ×1).
    click_and_wait_refresh(page, icon_button(ws_card, "remove").first)
    expect(ws_card.get_by_text("14/15")).to_be_visible()

    click_and_wait_refresh(page, icon_button(ws_card, "refresh").first)
    expect(ws_card.get_by_text("15/15")).to_be_visible()
    expect(ws_card.get_by_text("×1")).to_be_visible()
    expect(gear_card.get_by_text("×1")).to_be_visible()

    # 4. Reload browser and confirm persistence.
    page.reload()
    expect(page.get_by_text("Ares Predator")).to_be_visible()
    expect(page.get_by_text("15/15")).to_be_visible()
    expect(page.get_by_text("Go-Bag")).to_be_visible()


def test_ammo_bundle_unpack_and_restock_merge_e2e(
    authed_page: Page, e2e_server: dict[str, str]
):
    """Verify bundled library ammo (UM5 High Penetration Bodkin (TL1+, 5)) unpacks to
    Qty 5 with a clean name, links to Carbon Crossbow, and restocking merges into the
    existing linked stack rather than creating a duplicate row."""
    page = authed_page
    page.goto(f"{e2e_server['base_url']}/sheet/new")
    page.locator(".q-card").filter(has_text="Ultramodern5").click()
    dlg = active_dialog(page)
    fill_field(dlg, "Name", "Vesper")
    dlg.get_by_role("button", name="Create").click()
    page.wait_for_url(re.compile(r"/character/"))

    equip = sheet_card(page, "Equipment")

    # 1. Add Arrows / Bolts — High Penetration Bodkin (TL1+, 5) from Items Library:
    #    Unpack checkbox defaults ON and pre-fills Quantity = 5.
    equip.locator(".q-tab", has_text="Items").click()
    i_panel = equip.locator(".q-tab-panel", has_text="No equipment carried.").first
    expect(i_panel).to_be_visible()
    i_panel.get_by_role("button", name="Add from Library").click()
    lib_dlg = active_dialog(page)
    select_quasar_option(
        page,
        lib_dlg,
        "Choose item",
        "Arrows / Bolts — High Penetration Bodkin (TL1+, 5)",
        filterable=True,
    )
    unpack_cb = lib_dlg.locator(".q-checkbox", has_text="Unpack to individual rounds (5/pack").first
    expect(unpack_cb).to_be_visible()
    expect(unpack_cb).to_have_attribute("aria-checked", "true")
    click_and_wait_refresh(page, lib_dlg.get_by_role("button", name="Add", exact=True))

    # Clean unpacked name with Qty 5 appears in Items.
    i_panel = equip.locator(".q-tab-panel", has_text="Arrows / Bolts — High Penetration Bodkin (TL1+)").first
    expect(i_panel.get_by_text("Arrows / Bolts — High Penetration Bodkin (TL1+)", exact=True)).to_be_visible()
    expect(i_panel.get_by_text("5", exact=True)).to_be_visible()

    # 2. Add Carbon Crossbow and link it in reserve mode to the unpacked bolts, then fire 1 (5 -> 4).
    equip.locator(".q-tab", has_text="Weapons").click()
    w_panel = equip.locator(".q-tab-panel", has_text="No weapons carried.").first
    expect(w_panel).to_be_visible()
    w_panel.get_by_role("button", name="Add from Library").click()
    w_dlg = page.locator(".q-dialog .q-card").filter(has_text="Add Weapon from Library").last
    expect(w_dlg).to_be_visible()
    select_quasar_option(page, w_dlg, "Choose weapon", "Carbon Crossbow", filterable=True)
    click_and_wait_refresh(page, w_dlg.get_by_role("button", name="Add", exact=True))

    w_panel = equip.locator(".q-tab-panel", has_text="Carbon Crossbow").first
    icon_button(w_panel, "edit").first.click()
    e_dlg = active_dialog(page)
    select_quasar_option(
        page,
        e_dlg,
        "Tracking Mode",
        "Linked Inventory Item (e.g. Arrows / Bolts)",
    )
    select_quasar_option(
        page,
        e_dlg,
        "Linked Inventory Item",
        "Arrows / Bolts — High Penetration Bodkin (TL1+) (Qty 5)",
    )
    fill_field(e_dlg, "Short Label (optional, defaults to item name)", "Bodkin")
    click_and_wait_refresh(page, e_dlg.get_by_role("button", name="Save", exact=True))

    expect(w_panel.get_by_text("Bodkin: 5")).to_be_visible()
    click_and_wait_refresh(page, icon_button(w_panel, "remove").first)
    expect(w_panel.get_by_text("Bodkin: 4")).to_be_visible()

    # 3. Restock another bundle of 5 from Items Library -> merges into existing stack (4 -> 9).
    equip.locator(".q-tab", has_text="Items").click()
    i_panel = equip.locator(".q-tab-panel", has_text="Arrows / Bolts — High Penetration Bodkin (TL1+)").first
    expect(i_panel).to_be_visible()
    i_panel.get_by_role("button", name="Add from Library").click()
    lib_dlg2 = active_dialog(page)
    select_quasar_option(
        page,
        lib_dlg2,
        "Choose item",
        "Arrows / Bolts — High Penetration Bodkin (TL1+, 5)",
        filterable=True,
    )
    merge_cb = lib_dlg2.locator(".q-checkbox", has_text="Add to existing 'Arrows / Bolts — High Penetration Bodkin (TL1+)' stack (4 → 9)").first
    expect(merge_cb).to_be_visible()
    expect(merge_cb).to_have_attribute("aria-checked", "true")
    click_and_wait_refresh(page, lib_dlg2.get_by_role("button", name="Add", exact=True))

    # Still a single row (no duplicate), now Qty 9, and Carbon Crossbow immediately shows Bodkin: 9!
    expect(equip.get_by_text("Arrows / Bolts — High Penetration Bodkin (TL1+)", exact=True)).to_have_count(1)
    equip.locator(".q-tab", has_text="Weapons").click()
    expect(equip.get_by_text("Bodkin: 9")).to_be_visible()

