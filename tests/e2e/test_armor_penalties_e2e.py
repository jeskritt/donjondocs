"""E2E test for armor Strength requirement speed penalty and Stealth disadvantage surfacing."""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect

from tests.e2e.helpers import (
    active_dialog,
    fill_field,
    icon_button,
    select_quasar_option,
    sheet_card,
)


def test_armor_str_penalty_and_stealth_disadvantage_e2e(
    authed_page: Page, e2e_server: dict[str, str]
) -> None:
    """Equipping Plate Armor on a STR-10 Fighter surfaces:
    1. Red `STR 15` and amber `Stealth Disadv` badges on the Armor row (and expanded details).
    2. Top-bar Speed drops from 30 -> 20 (amber) with breakdown tooltip when equipped.
    3. Defenses card shows Speed 20 + Stealth Disadvantage badge.
    4. Skills card flags Stealth with amber `Disadv` badge.
    5. Unequipping restores Speed to 30 and clears Stealth Disadvantage.
    """
    base = e2e_server["base_url"]
    authed_page.goto(f"{base}/sheet/new")
    authed_page.locator(".q-card", has_text="Dungeons & Dragons 5e").first.click()

    dlg = active_dialog(authed_page)
    fill_field(dlg, "Name", "Sir Heavy")
    select_quasar_option(authed_page, dlg, "Class", "Fighter")
    dlg.get_by_role("button", name="Create").click()

    expect(authed_page).to_have_url(re.compile(r"/character/[0-9a-f-]+"))
    expect(authed_page.get_by_text("Sir Heavy").first).to_be_visible()

    eq_card = sheet_card(authed_page, "Equipment")
    def_card = sheet_card(authed_page, "Defenses")
    skills_card = sheet_card(authed_page, "Skills")

    # Baseline Speed = 30, Stealth has no Disadv badge.
    expect(def_card.locator("div.row", has_text=re.compile(r"^Speed")).get_by_text("30", exact=True)).to_be_visible()
    stealth_row = skills_card.locator("div.row", has_text="Stealth").first
    expect(stealth_row.get_by_text("Disadv", exact=True)).to_have_count(0)

    # Add Plate Armor (STR 15, Stealth Disadv) from Library on the Armor tab.
    eq_card.get_by_role("tab", name="Armor", exact=True).click()
    a_panel = eq_card.locator(".q-tab-panel", has_text="No armor carried.").first
    expect(a_panel).to_be_visible()
    a_panel.get_by_role("button", name="Add from Library").click()

    a_dlg = active_dialog(authed_page)
    expect(a_dlg.get_by_text("Add Armor from Library")).to_be_visible()
    select_quasar_option(authed_page, a_dlg, "Choose armor", "Plate Armor", filterable=True)
    a_dlg.get_by_role("button", name="Add").click()
    expect(a_dlg).to_be_hidden()

    # Armor row shows STR 15 and Stealth Disadv badges; still unequipped so Speed stays 30.
    a_panel = eq_card.locator(".q-tab-panel", has_text="Plate Armor").first
    plate_row = a_panel.locator("div.row", has_text="Plate Armor").first
    expect(plate_row.get_by_text("STR 15", exact=True)).to_be_visible()
    expect(plate_row.get_by_text("Stealth Disadv", exact=True)).to_be_visible()
    expect(def_card.locator("div.row", has_text=re.compile(r"^Speed")).get_by_text("30", exact=True)).to_be_visible()

    # Equip Plate Armor (first checkbox = Eq) -> Speed drops to 20 & Stealth gets Disadv.
    plate_row.locator(".q-checkbox").first.click()
    speed_val = def_card.locator("div.row", has_text=re.compile(r"^Speed")).get_by_text("20", exact=True)
    expect(speed_val).to_be_visible()
    speed_val.hover()
    expect(authed_page.locator(".q-tooltip").last).to_contain_text("Plate Armor requires STR 15")

    expect(def_card.locator("div.row", has_text="Stealth").get_by_text("Disadvantage", exact=True)).to_be_visible()
    expect(skills_card.locator("div.row", has_text="Stealth").first.get_by_text("Disadv", exact=True)).to_be_visible()
    expect(def_card.get_by_text("Armor Overrides")).to_have_count(0)

    # Enable character-level overrides in Defenses -> Edit while Plate Armor stays equipped.
    icon_button(def_card, "edit").first.click()
    def_card.get_by_text("Armor Penalty Overrides").click()
    def_card.locator(".q-checkbox", has_text="Ignore armor STR speed penalty").click()
    def_card.locator(".q-checkbox", has_text="Ignore armor Stealth disadvantage").click()
    def_card.get_by_role("button", name="Save").click()

    # Speed returns to 30, Stealth Disadv clears, and Armor Overrides line now appears on Defenses.
    expect(def_card.locator("div.row", has_text=re.compile(r"^Speed")).get_by_text("30", exact=True)).to_be_visible()
    expect(skills_card.locator("div.row", has_text="Stealth").first.get_by_text("Disadv", exact=True)).to_have_count(0)
    expect(def_card.get_by_text("Armor Overrides")).to_be_visible()

    # Unequip Plate Armor -> still clean.
    plate_row.locator(".q-checkbox").first.click()
    expect(def_card.locator("div.row", has_text=re.compile(r"^Speed")).get_by_text("30", exact=True)).to_be_visible()
