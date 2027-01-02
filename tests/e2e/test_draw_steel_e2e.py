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

    # 4. Visit /library/draw_steel System Library and verify official seeded cards + our new public DM card appear
    page.goto(f"{base}/library/draw_steel")
    expect(page.get_by_text("System Library").first).to_be_visible()
    expect(page.get_by_text("DRAW STEEL Creator License")).to_be_visible()
    page.get_by_placeholder("Search title, cost, keyword, or effect…").fill("Sunblade of Delian Tomb")
    expect(page.get_by_text("Sunblade of Delian Tomb", exact=True)).to_be_visible()
    expect(page.get_by_text("Public •")).to_be_visible()


def test_draw_steel_tactician_dual_kits_xp_card_edit_modifiers_and_skill_notes(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    """Exercise XP display, Field Arsenal 2nd kit, ranged auto-distance, editing Purchased Trait cards,
    magic item flat stamina/recoveries/card notes, and skill annotations."""
    page = authed_page
    base = e2e_server["base_url"]

    # 1. Create a Tactician via /sheet/new
    page.goto(f"{base}/sheet/new")
    page.get_by_text("Draw Steel").first.click()
    expect(page.get_by_text("New Draw Steel Hero")).to_be_visible()
    page.get_by_label("Hero Name *").fill("Grinskuli Test")
    page.get_by_role("combobox", name="Class").click()
    page.get_by_role("option", name="Tactician").click()
    expect(page.get_by_role("combobox", name="2nd Starting Kit (Tactician Field Arsenal)")).to_be_visible()
    page.get_by_role("button", name="Create").click()
    expect(page).to_have_url(re.compile(r"/character/[0-9a-f-]+$"))

    # 2. Verify XP is prominently displayed in Top Bar & Field Arsenal badge shows 0/2 Kits
    expect(page.get_by_text("XP", exact=True)).to_be_visible()
    expect(page.get_by_text("0/16")).to_be_visible()
    expect(page.get_by_text("Field Arsenal: 0/2 Kits")).to_be_visible()

    # 3. Add a ranged Kit (Sniper: +10 Ranged Dist) via Add Kit and verify Ranged Free Strike updates to Ranged 15!
    page.get_by_role("button", name="Add Kit").click()
    expect(page.get_by_text("Add Kit from Catalog")).to_be_visible()
    page.get_by_role("combobox", name="Kit").click()
    page.get_by_role("option", name="Sniper").click()
    page.get_by_role("button", name="Add Kit").last.click()
    expect(page.get_by_text("Added Kit 'Sniper'")).to_be_visible()
    expect(page.get_by_text("Field Arsenal: 1/2 Kits")).to_be_visible()
    expect(page.get_by_text("Ranged 15").first).to_be_visible()

    # 4. Add a Magic Item modifier (Bloodbound Band + Blade of the Luxurious Fop style)
    page.get_by_role("button", name="Add Modifier / Item").click()
    expect(page.get_by_text("Add Custom Modifier / Magic Item")).to_be_visible()
    page.get_by_label("Name *").fill("Blade of the Luxurious Fop")
    page.get_by_label("Flat Stamina +").fill("6")
    page.get_by_label("Recoveries +").fill("1")
    page.get_by_label("Melee Dmg (+1 or +2/+2/+2)").fill("+1")
    page.get_by_label("Card Note (shown on matching ability cards)").fill("Shift 1 square on rolled damage")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Blade of the Luxurious Fop").first).to_be_visible()
    expect(page.get_by_text("Recoveries +1").first).to_be_visible()

    # 5. Annotate Alertness skill
    page.get_by_role("button", name="Annotate").click()
    expect(page.get_by_text("Skill Annotations & Edges")).to_be_visible()
    page.get_by_role("combobox", name="Skill").click()
    page.get_by_role("option", name="Alertness").click()
    page.get_by_label("Annotation / Note (leave blank to clear)").fill("Edge in natural environments (Danger Sense)")
    page.get_by_role("button", name="Save Note").click()
    page.get_by_role("button", name="Done").click()
    expect(page.get_by_text("Skill Notes & Edges")).to_be_visible()
    expect(page.get_by_text("Edge in natural environments (Danger Sense)").first).to_be_visible()

    # 6. Switch to Cards & Abilities tab: verify card note appears on Melee Free Strike,
    #    add Prismatic Scales (subtype: Purchased Trait), and verify editing/annotating works without error!
    page.get_by_role("tab", name="Cards & Abilities").click()
    expect(page.get_by_text("Blade of the Luxurious Fop: Shift 1 square on rolled damage").first).to_be_visible()

    page.get_by_role("button", name="Add from Catalog").click()
    expect(page.get_by_text("Add Draw Steel Cards from Catalog")).to_be_visible()
    page.get_by_role("combobox", name="Type", exact=True).click()
    page.get_by_role("option", name="Ancestry Trait").click()
    page.get_by_placeholder("Search title, cost, keyword, or effect…").fill("Prismatic Scales")
    page.get_by_text("Prismatic Scales").first.click()
    expect(page.get_by_text("Select one damage immunity granted by your Wyrmplate trait")).to_be_visible()
    page.get_by_role("button", name="Add to Deck").click()
    expect(page.get_by_text("Added", exact=True)).to_be_visible()
    page.get_by_role("button", name="Done").click()

    # Click Edit on Prismatic Scales card (previously crashed with ValueError on subtype 'Purchased Trait'!)
    page.get_by_role("button", name="Edit Prismatic Scales").click()
    expect(page.get_by_text("Edit Prismatic Scales")).to_be_visible()
    page.get_by_label("Personal Note / Choice Annotation (optional)").fill("Chosen Damage Immunity: Lightning")
    page.get_by_role("button", name="Save Changes").click()
    expect(page.get_by_text("Chosen Damage Immunity: Lightning").first).to_be_visible()

    # 7. Add Bloodbound Band treasure from Catalog & use 1-click "Add & Track Bonuses" -> auto-fills +6 flat Stamina!
    page.get_by_role("button", name="Add from Catalog").click()
    expect(page.get_by_text("Add Draw Steel Cards from Catalog")).to_be_visible()
    page.get_by_role("combobox", name="Type", exact=True).click()
    page.get_by_role("option", name="Treasure").click()
    page.get_by_placeholder("Search title, cost, keyword, or effect…").fill("Bloodbound Band")
    page.get_by_text("Bloodbound Band").first.click()
    expect(page.get_by_text("you gain a +6 bonus to Stamina")).to_be_visible()
    page.get_by_role("button", name="Add & Track Bonuses").click()
    expect(page.get_by_text("Track Treasure Bonuses")).to_be_visible()
    expect(page.get_by_label("Flat Stamina +")).to_have_value("6")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Tracked in Modifiers ✓").first).to_be_visible()
