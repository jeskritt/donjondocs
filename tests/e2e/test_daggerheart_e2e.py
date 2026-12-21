"""Playwright E2E tests for Daggerheart (Core + Hope & Fear) character sheet, Abstract Gold, Loadout/Vault Cards & `/cards` Library."""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect


def test_daggerheart_character_sheet_gold_cards_and_library(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    """Create a Hope & Fear Daggerheart character via `/sheet/new`, exercise Vitals/Gold/Loadout/Vault/Custom Cards & `/cards`."""
    page = authed_page
    base = e2e_server["base_url"]

    # 1. Navigate to /sheet/new and create a Hope & Fear Daggerheart character (Warlock + Vampire)
    page.goto(f"{base}/sheet/new")
    expect(page.get_by_text("Daggerheart", exact=True)).to_be_visible()
    page.get_by_text("Daggerheart", exact=True).first.click()

    expect(page.get_by_text("New Daggerheart Character")).to_be_visible()
    page.get_by_label("Character Name *").fill("Vespera Ashveil")
    page.get_by_label("Pronouns").fill("she/her")
    page.get_by_role("button", name="Create").click()

    # Wait for redirect to /character/<uuid>
    expect(page).to_have_url(re.compile(r"/character/[0-9a-f-]+$"))
    expect(page.get_by_text("Vespera Ashveil")).to_be_visible()
    expect(page.get_by_text("Tier 1")).to_be_visible()
    expect(page.get_by_text("Active Loadout (Domain Cards)")).to_be_visible()
    expect(page.get_by_text("Gold", exact=True)).to_be_visible()
    # Scoped DPCGL footer MUST appear on Daggerheart sheet (and NOT Draw Steel's MCDM footer)
    expect(page.get_by_text("Daggerheart System Reference Document 2.0")).to_be_visible()
    expect(page.get_by_text("DRAW STEEL Creator License")).to_have_count(0)

    # 2. Test Take Damage modal
    page.get_by_role("button", name="Take Damage").click()
    expect(page.get_by_text("Take Incoming Damage")).to_be_visible()
    page.get_by_role("button", name="Apply Damage").click()
    expect(page.get_by_text("2/5").or_(page.get_by_text("2 / 5")).first).to_be_visible()

    # 2b. Equip Leather Armor (6/13, score 3) + Fighting Cloak (Padded: +2 to damage thresholds)
    # Level 1 => Major 6+1+2 = 9, Severe 13+1+2 = 16
    page.get_by_role("button", name="Equip Armor").click()
    expect(page.get_by_text("Equip Daggerheart Armor")).to_be_visible()
    page.get_by_placeholder("Search armor or feature…").fill("Leather Armor")
    expect(page.get_by_text("Leather Armor", exact=True).first).to_be_visible()
    page.get_by_role("button", name="Equip", exact=True).first.click()
    expect(page.get_by_text("7 – 13")).to_be_visible()
    expect(page.get_by_text("14+")).to_be_visible()

    # Equip Fighting Cloak in Secondary Weapon slot (the second "Catalog" button)
    page.get_by_role("button", name="Catalog").nth(1).click()
    expect(page.get_by_text("Choose Daggerheart Weapon (Secondary)")).to_be_visible()
    page.get_by_placeholder("Search weapon, trait, or feature…").fill("Fighting Cloak")
    expect(page.get_by_text("Fighting Cloak", exact=True).first).to_be_visible()
    page.get_by_role("button", name="Equip", exact=True).first.click()
    expect(page.get_by_text("9 – 15")).to_be_visible()
    expect(page.get_by_text("16+")).to_be_visible()

    # Swap Secondary to Tower Shield (Barrier: +2 Armor Score, -1 Evasion) => Armor 0/5
    page.get_by_role("button", name="Catalog").nth(1).click()
    expect(page.get_by_text("Choose Daggerheart Weapon (Secondary)")).to_be_visible()
    page.get_by_placeholder("Search weapon, trait, or feature…").fill("Tower Shield")
    expect(page.get_by_text("Tower Shield", exact=True).first).to_be_visible()
    page.get_by_role("button", name="Equip", exact=True).first.click()
    expect(page.get_by_text("0/5").first).to_be_visible()
    expect(page.get_by_text("7 – 13")).to_be_visible()

    # 2c. Exercise inline Class Die switcher on the Class Resource bar (default Bard starts with Rally Die d6 -> switch to d8)
    expect(page.get_by_role("button", name="d6")).to_be_visible()
    page.get_by_role("button", name="d6").click()
    page.locator(".q-menu").get_by_text("d8", exact=True).click()
    expect(page.get_by_role("button", name="d8")).to_be_visible()

    # 2d. Background, Connections & Biography lives on the Notes tab with seeded Markdown templates
    expect(page.get_by_text("Background, Connections & Biography")).to_have_count(0)
    page.get_by_role("tab", name="Notes").click()
    expect(page.get_by_text("Background, Connections & Biography")).to_be_visible()
    expect(page.get_by_text("Origin & Calling:")).to_be_visible()

    # 3. Switch to Cards & Loadout tab and auto-fill an official Domain Card from Catalog
    page.get_by_role("tab", name="Cards & Loadout").click()
    expect(page.get_by_role("button", name="Add from Catalog")).to_be_visible()
    page.get_by_role("button", name="Add from Catalog").click()

    expect(page.get_by_text("Add Daggerheart Cards from Catalog")).to_be_visible()
    page.get_by_placeholder("Search title, cost, keyword, or effect…").fill("Book of Ava")
    expect(page.get_by_text("Book of Ava").first).to_be_visible()
    page.get_by_role("button", name="Add to Loadout").click()
    expect(page.get_by_text("Added", exact=True)).to_be_visible()
    page.get_by_role("button", name="Done").click()

    # Verify Book of Ava appears on the Cards & Loadout tab, then test adding & removing a token tracker
    expect(page.get_by_text("Book of Ava").first).to_be_visible()
    page.get_by_role("button", name="Place token on Book of Ava").click()
    expect(page.get_by_text("Tokens: 1")).to_be_visible()
    page.get_by_role("button", name="Remove token tracker from Book of Ava").click()
    expect(page.get_by_text("Tokens: 1")).to_have_count(0)
    expect(page.get_by_role("button", name="Place token on Book of Ava")).to_be_visible()

    # 4. Create a Custom Card and save publicly to Card Library
    page.get_by_role("button", name="Custom Card").click()
    expect(page.get_by_text("New Custom Card")).to_be_visible()
    page.get_by_label("Title *").fill("Lantern of Dying Stars")
    page.get_by_label("Effect / Rules Body (Markdown supported)").fill("Illuminates Dread spirits within Far range.")
    page.get_by_text("Also save copy to Card Library (reusable)").click()
    page.get_by_text("Share publicly (DM / 3rd-party)").click()
    page.get_by_role("button", name="Create Card").click()
    expect(page.get_by_text("Lantern of Dying Stars", exact=True)).to_be_visible()

    # 5. Visit /library/draw_steel System Library, switch Game System to Daggerheart, verify DPCGL footer & Dread card
    page.goto(f"{base}/library/draw_steel")
    expect(page.get_by_text("DRAW STEEL Creator License")).to_be_visible()
    page.get_by_label("Game System").click()
    page.get_by_role("option", name="Daggerheart").click()
    expect(page.get_by_text("Daggerheart System Reference Document 2.0")).to_be_visible()
    expect(page.get_by_text("DRAW STEEL Creator License")).to_have_count(0)
    page.get_by_placeholder("Search title, cost, keyword, or effect…").fill("Blighting Strike")
    expect(page.get_by_text("Blighting Strike").first).to_be_visible()


def test_daggerheart_beastbound_companion_sheet_e2e(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    """Create a Beastbound Ranger and verify collapsible Companion Sheet, Experiences, Stress pips, and Training auto-bonuses/reversals."""
    page = authed_page
    base = e2e_server["base_url"]

    page.goto(f"{base}/sheet/new")
    page.get_by_text("Daggerheart", exact=True).first.click()
    expect(page.get_by_text("New Daggerheart Character")).to_be_visible()

    page.get_by_label("Character Name *").fill("Thornwild")
    page.get_by_label("Class (Core + Hope & Fear)").click()
    page.get_by_role("option", name="Ranger").click()
    # Beastbound is the default first subclass for Ranger
    page.get_by_role("button", name="Create").click()

    expect(page).to_have_url(re.compile(r"/character/[0-9a-f-]+$"))
    expect(page.get_by_text("Ranger Features")).to_be_visible()
    expect(page.get_by_text("Companion: Unnamed")).to_be_visible()
    expect(page.get_by_text("Companion Experiences")).to_be_visible()
    expect(page.get_by_text("Training (Level-Up Options)")).to_be_visible()

    # 1. Edit companion basics (Name, Species, Attack)
    comp_exp = page.locator(".q-expansion-item").filter(has_text="Companion:")
    comp_exp.get_by_role("button", name="Edit").first.click()
    expect(page.get_by_text("Edit Ranger Companion")).to_be_visible()
    dlg = page.locator(".q-dialog")
    dlg.get_by_label("Name").fill("Bramble")
    dlg.get_by_label("Species").fill("Wolf")
    dlg.get_by_label("Standard Attack").fill("Bite")
    dlg.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Companion: Bramble (Wolf)")).to_be_visible()

    # 2. Mark a Companion Stress pip (0 / 3 -> 1 / 3)
    page.get_by_role("button", name="Companion Stress 1").click()
    expect(comp_exp.get_by_text("1 / 3")).to_be_visible()

    # 3. Deterministic Training: Aware (+2 Evasion -> 12), Resilient (+1 Max Stress -> 1 / 4), Light in the Dark (+1 Hope slot -> / 7)
    page.get_by_role("button", name="Aware 1").click()
    expect(comp_exp.get_by_text("Ev 12 •")).to_be_visible()

    page.get_by_role("button", name="Resilient 1").click()
    expect(comp_exp.get_by_text("1 / 4")).to_be_visible()

    page.get_by_role("button", name="Light in the Dark 1").click()
    expect(page.get_by_text("+1 Companion")).to_be_visible()
    expect(page.get_by_text("2 / 7")).to_be_visible()

    # 4. Choice-based Training: Vicious (d6 -> d8, then uncheck reverts d8 -> d6)
    page.get_by_role("button", name="Vicious 1").click()
    expect(page.get_by_text("Vicious — Upgrade Attack")).to_be_visible()
    page.get_by_role("button", name="Step up Damage Die (d6 → d8)").click()
    expect(comp_exp.get_by_text("1d8 phy", exact=True)).to_be_visible()

    page.get_by_role("button", name="Vicious 1").click()
    expect(comp_exp.get_by_text("1d6 phy", exact=True)).to_be_visible()

    # 5. Choice-based Training: Intelligent (boosts Experience 1 +2 -> +3, then uncheck reverts +3 -> +2)
    page.get_by_role("button", name="Intelligent 1").click()
    expect(page.get_by_text("Intelligent — Boost Experience (+1)")).to_be_visible()
    page.get_by_role("button", name="Experience 1 (+2 → +3)").click()
    expect(comp_exp.get_by_text("+3", exact=True)).to_be_visible()

    page.get_by_role("button", name="Intelligent 1").click()
    expect(comp_exp.get_by_text("+3", exact=True)).to_have_count(0)

    # 6. Companion panel collapses cleanly when header is clicked
    comp_exp.locator(".q-item").first.click()
    expect(page.get_by_text("Training (Level-Up Options)")).not_to_be_visible()


def test_daggerheart_martial_stances_and_druid_beastform_e2e(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    """Verify collapsible Martial Artist Stances (Manage Stances, Focus shift, auto-bonuses) and Druid Beastform (1 Stress transform, auto-stats)."""
    page = authed_page
    base = e2e_server["base_url"]

    # 1. Create a Martial Artist Brawler (Level 1 -> unarmed Evasion 10 + 1 = 11, Focus 0/6)
    page.goto(f"{base}/sheet/new")
    page.get_by_text("Daggerheart", exact=True).first.click()
    expect(page.get_by_text("New Daggerheart Character")).to_be_visible()
    page.get_by_label("Character Name *").fill("Taro Ironfist")
    page.get_by_label("Class (Core + Hope & Fear)").click()
    page.get_by_role("option", name="Brawler").click()
    page.get_by_label("Subclass").click()
    page.get_by_role("option", name="Martial Artist").click()
    page.get_by_role("button", name="Create").click()

    expect(page).to_have_url(re.compile(r"/character/[0-9a-f-]+$"))
    expect(page.get_by_text("Brawler Features")).to_be_visible()
    expect(page.get_by_text("Martial Stances", exact=True)).to_be_visible()

    # Open Manage Stances and select Reliable + Anchored
    stances_exp = page.locator(".q-expansion-item").filter(has_text="Martial Stances")
    stances_exp.get_by_role("button", name="Manage Stances").click()
    expect(page.get_by_text("Manage Known Martial Stances")).to_be_visible()
    dlg = page.locator(".q-dialog")
    dlg.locator(".q-checkbox").nth(3).click()  # Reliable (Tier 1 #4)
    dlg.locator(".q-checkbox").nth(5).click()  # Anchored (Tier 2 #2)
    dlg.get_by_role("button", name="Save Stances").click()
    expect(stances_exp.get_by_text("Anchored", exact=True)).to_be_visible()

    # Shift into Anchored using Free shift (bolt) => Active Stance banner appears & Unarmored Major threshold bumps 1 -> 3
    stances_exp.get_by_role("button", name="Free shift Anchored").click()
    expect(stances_exp.get_by_text("ACTIVE STANCE", exact=True)).to_be_visible()
    expect(page.get_by_text("< 3", exact=True)).to_be_visible()

    # Drop Stance => threshold returns to < 1
    stances_exp.get_by_role("button", name="Drop Stance").click()
    expect(stances_exp.get_by_text("ACTIVE STANCE", exact=True)).to_have_count(0)
    expect(page.get_by_text("< 1", exact=True)).to_be_visible()

    # 2. Create a Druid and transform into Pack Predator (+1 Stress, Strength 0 -> +2, Evasion 10 -> 11)
    page.goto(f"{base}/sheet/new")
    page.get_by_text("Daggerheart", exact=True).first.click()
    expect(page.get_by_text("New Daggerheart Character")).to_be_visible()
    page.get_by_label("Character Name *").fill("Sylva Thorn")
    page.get_by_label("Class (Core + Hope & Fear)").click()
    page.get_by_role("option", name="Druid").click()
    page.get_by_role("button", name="Create").click()

    expect(page).to_have_url(re.compile(r"/character/[0-9a-f-]+$"))
    expect(page.get_by_text("Druid Features")).to_be_visible()
    bf_exp = page.locator(".q-expansion-item").filter(has_text="Beastform")
    expect(bf_exp).to_be_visible()

    bf_exp.get_by_label("Choose Beastform").click()
    page.get_by_role("option", name=re.compile(r"Pack Predator")).click()
    bf_exp.get_by_role("button", name="1 Stress").click()
    expect(bf_exp.get_by_text("BEASTFORM", exact=True)).to_be_visible()
    expect(page.get_by_text("1/6").or_(page.get_by_text("1 / 6")).first).to_be_visible()

    bf_exp.get_by_role("button", name="Drop Beastform").click()
    expect(bf_exp.get_by_text("BEASTFORM", exact=True)).to_have_count(0)


def test_ui_import_preserves_cards_and_login_favicon_is_donjon_tower(
    authed_page: Page,
    browser,
    e2e_server: dict[str, str],
) -> None:
    """Verify UI character import preserves Daggerheart cards AND unauthenticated /login + /favicon.ico serve DonjonDocs tower icon."""
    from pathlib import Path

    page = authed_page
    base = e2e_server["base_url"]

    # 1. Unauthenticated /login page has DonjonDocs SVG favicon link and /favicon.ico returns 200 SVG (not 307 redirect!)
    anon_ctx = browser.new_context()
    try:
        anon_page = anon_ctx.new_page()
        fav_resp = anon_page.request.get(f"{base}/favicon.ico", max_redirects=0)
        assert fav_resp.status == 200
        assert "DonjonDocs" in fav_resp.text()

        static_fav = anon_page.request.get(f"{base}/_static/donjon-tower.svg", max_redirects=0)
        assert static_fav.status == 200
        assert "DonjonDocs" in static_fav.text()

        anon_page.goto(f"{base}/login")
        icon_hrefs = anon_page.locator("head link[rel='icon']").evaluate_all(
            "els => els.map(e => e.getAttribute('href'))"
        )
        assert "/_static/donjon-tower.svg" in icon_hrefs
    finally:
        anon_ctx.close()

    # 2. Import bundled Vespera Ashveil (Daggerheart).json through the /characters UI Import dialog
    sample_json = Path(__file__).resolve().parents[2] / "examples" / "Vespera Ashveil (Daggerheart).json"
    assert sample_json.is_file()

    page.goto(f"{base}/characters")
    page.get_by_role("button", name="Import").click()
    expect(page.get_by_text("Import Character")).to_be_visible()
    page.locator(".q-dialog input[type='file']").set_input_files(str(sample_json))
    expect(page.get_by_text("Imported 'Vespera Ashveil' successfully!")).to_be_visible()

    # Open the newly imported character (most recently updated row) and verify all 10 cards survived UI import!
    page.locator("tbody tr").filter(has_text="Vespera Ashveil").first.locator("button[title='Open Sheet']").click()
    expect(page).to_have_url(re.compile(r"/character/[0-9a-f-]+$"))
    page.get_by_role("tab", name="Cards & Loadout").click()
    expect(page.get_by_text("Pact of the Endless").first).to_be_visible()
    expect(page.get_by_text("Blighting Strike").first).to_be_visible()
    expect(page.get_by_text("Loadout: 5 / 5")).to_be_visible()
