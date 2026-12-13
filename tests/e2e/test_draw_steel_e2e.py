"""Playwright E2E tests for Draw Steel hero sheet, modular Cards tab, Catalog Picker, and `/cards` Card Library."""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect


def test_draw_steel_hero_creation_sheet_cards_and_library(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    """Create a Draw Steel Hero via `/sheet/new`, exercise Character & Cards tabs, and verify `/cards` Library."""
    page = authed_page
    base = e2e_server["base_url"]

    # 1. Navigate to /sheet/new and create a Draw Steel Hero
    page.goto(f"{base}/sheet/new")
    expect(page.get_by_text("Draw Steel")).to_be_visible()
    page.get_by_text("Draw Steel").first.click()

    expect(page.get_by_text("New Draw Steel Hero")).to_be_visible()
    page.get_by_label("Hero Name *").fill("Ser Kaelen")
    page.get_by_role("button", name="Create").click()

    # Wait for redirect to /character/<uuid>
    expect(page).to_have_url(re.compile(r"/character/[0-9a-f-]+$"))
    expect(page.get_by_text("Ser Kaelen")).to_be_visible()
    expect(page.get_by_text("1st Echelon")).to_be_visible()
    expect(page.get_by_text("Pinned Combat Cards")).to_be_visible()
    expect(page.get_by_text("Melee Free Strike")).to_be_visible()
    expect(page.get_by_text("DRAW STEEL Creator License")).to_be_visible()

    # 2. Switch to Cards & Abilities tab and auto-fill an official Censor ability from Catalog
    page.get_by_role("tab", name="Cards & Abilities").click()
    expect(page.get_by_role("button", name="Add from Catalog")).to_be_visible()
    page.get_by_role("button", name="Add from Catalog").click()

    expect(page.get_by_text("Add Draw Steel Cards from Catalog")).to_be_visible()
    page.get_by_placeholder("Search title, cost, keyword, or effect…").fill("Arrest")
    expect(page.get_by_text("Arrest").first).to_be_visible()
    page.get_by_role("button", name="Add & Pin").click()
    expect(page.get_by_text("Added", exact=True)).to_be_visible()
    page.get_by_role("button", name="Done").click()

    # Verify Arrest is rendered on the Cards tab
    expect(page.get_by_text("Arrest").first).to_be_visible()

    # 3. Create a custom adventure reward treasure card and save it publicly to Card Library
    page.get_by_role("button", name="Custom Card").click()
    expect(page.get_by_text("New Custom Card")).to_be_visible()
    page.get_by_label("Title *").fill("Sunblade of Delian Tomb")
    page.get_by_label("Effect / Rules Body (Markdown supported)").fill("Glows brightly near undead.")
    page.get_by_text("Also save copy to Card Library (reusable)").click()
    page.get_by_text("Share publicly (DM / 3rd-party)").click()
    page.get_by_role("button", name="Create Card").click()
    expect(page.get_by_text("Sunblade of Delian Tomb", exact=True)).to_be_visible()

    # 4. Visit /cards Card Library and verify official seeded cards + our new public DM card appear
    page.goto(f"{base}/cards")
    expect(page.get_by_role("heading", name="Card Library").or_(page.get_by_text("Card Library").first)).to_be_visible()
    expect(page.get_by_text("DRAW STEEL Creator License")).to_be_visible()
    page.get_by_placeholder("Search title, cost, keyword, or effect…").fill("Sunblade of Delian Tomb")
    page.get_by_role("button", name="Filter").click()
    expect(page.get_by_text("Sunblade of Delian Tomb", exact=True)).to_be_visible()
    expect(page.get_by_text("Public •")).to_be_visible()
