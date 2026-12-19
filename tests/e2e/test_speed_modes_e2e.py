"""E2E test for 5e multi-mode movement speeds on the Defenses card and sticky top bar."""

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


def test_5e_speed_modes_edit_display_and_sticky_bar_e2e(
    authed_page: Page, e2e_server: dict[str, str]
) -> None:
    """Editing movement modes in Defenses:
    1. Defaults to walk-only display (`30`) on Defenses card and sticky top bar.
    2. Adding Swimming, Flying, and a Custom speed displays only non-zero modes on Defenses.
    3. Sticky top bar SPEED chip keeps showing Walking speed (`30`) with full modes in tooltip.
    4. Persists across page reload.
    5. Zeroing out all extra speeds restores the clean walk-only display (`30`).
    """
    base = e2e_server["base_url"]
    authed_page.goto(f"{base}/sheet/new")
    authed_page.locator(".q-card", has_text="Dungeons & Dragons 5e").first.click()

    dlg = active_dialog(authed_page)
    fill_field(dlg, "Name", "Zephyr Swift")
    select_quasar_option(authed_page, dlg, "Class", "Ranger")
    dlg.get_by_role("button", name="Create").click()

    expect(authed_page).to_have_url(re.compile(r"/character/[0-9a-f-]+"))
    expect(authed_page.get_by_text("Zephyr Swift").first).to_be_visible()

    def_card = sheet_card(authed_page, "Defenses")
    top_bar = authed_page.locator("div.sticky").first

    # Default: walk-only "30" on Defenses card and sticky top bar.
    expect(def_card.locator("div.row", has_text=re.compile(r"^Speed")).get_by_text("30", exact=True)).to_be_visible()
    expect(top_bar.locator(".items-center", has_text="SPEED").get_by_text("30", exact=True)).to_be_visible()

    # Edit Defenses -> enter Swim 30, Fly 60, Custom Mode "Burrow" 15 (leave Climb at 0).
    icon_button(def_card, "edit").first.click()
    fill_field(def_card, "Swimming", "30")
    fill_field(def_card, "Flying", "60")
    fill_field(def_card, "Custom Mode", "Burrow")
    fill_field(def_card, "Custom Speed", "15")
    def_card.get_by_role("button", name="Save").click()

    # Defenses card lists only non-zero modes (Climb omitted).
    expected_display = "Walk 30, Swim 30, Fly 60, Burrow 15"
    expect(
        def_card.locator("div.row", has_text=re.compile(r"^Speed")).get_by_text(expected_display, exact=True)
    ).to_be_visible()

    # Sticky top bar still displays walking speed (30), with all modes in hover tooltip.
    top_speed_val = top_bar.locator(".items-center", has_text="SPEED").get_by_text("30", exact=True)
    expect(top_speed_val).to_be_visible()
    top_speed_val.hover()
    expect(authed_page.locator(".q-tooltip").last).to_contain_text(expected_display)

    # Reload persists speeds.
    authed_page.reload()
    def_card = sheet_card(authed_page, "Defenses")
    expect(
        def_card.locator("div.row", has_text=re.compile(r"^Speed")).get_by_text(expected_display, exact=True)
    ).to_be_visible()

    # Zero out Swim, Fly, and Custom Speed (even with Custom Mode label still filled) -> back to "30".
    icon_button(def_card, "edit").first.click()
    fill_field(def_card, "Swimming", "0")
    fill_field(def_card, "Flying", "0")
    fill_field(def_card, "Custom Speed", "0")
    def_card.get_by_role("button", name="Save").click()

    expect(def_card.locator("div.row", has_text=re.compile(r"^Speed")).get_by_text("30", exact=True)).to_be_visible()
