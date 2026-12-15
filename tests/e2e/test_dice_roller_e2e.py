"""Playwright E2E tests for the floating multi-system Dice Roller and DB-backed UI preferences."""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect


def test_dice_roller_foundry_tray_all_modes_and_log_persistence(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    page = authed_page
    base = e2e_server["base_url"]

    js_errors: list[str] = []
    page.on("pageerror", lambda err: js_errors.append(str(err)))

    # 1. Open floating Dice Roller from header on Dashboard
    page.goto(f"{base}/")
    roller_btn = page.get_by_role("button", name="Dice Roller")
    expect(roller_btn).to_be_visible()
    roller_btn.click()

    tray = page.locator(".dice-tray-popup")
    expect(tray).to_be_visible()

    # 2. Foundry-style Standard tray: left-click d20 & d4, smart KH auto-bump, right-click d4 to remove, +3 mod
    d20_tile = tray.locator('[data-die="20"]')
    d4_tile = tray.locator('[data-die="4"]')
    formula_input = tray.get_by_role("textbox", name="Roll formula")

    d20_tile.click()
    expect(formula_input).to_have_value("1d20")

    d4_tile.click()
    expect(formula_input).to_have_value("1d20 + 1d4")

    # Smart KH auto-bumps 1d20 -> 2d20kh
    tray.get_by_role("button", name="Keep Highest (Advantage)").click()
    expect(formula_input).to_have_value("2d20kh + 1d4")

    # Right-click d4 removes it cleanly without opening a context menu
    d4_tile.click(button="right")
    expect(formula_input).to_have_value("2d20kh")

    # Add +3 flat modifier
    plus_btn = tray.get_by_role("button", name="Increase modifier")
    plus_btn.click()
    plus_btn.click()
    plus_btn.click()
    expect(formula_input).to_have_value("2d20kh + 3")

    # Cycle d20 Crit Range pill: Crit 20 -> Crit 19+ -> Crit 18+ -> right-click reset -> Crit 19+
    crit_pill = tray.get_by_role("button", name="d20 Crit Range")
    expect(crit_pill).to_have_text("Crit 20")
    crit_pill.click()
    expect(crit_pill).to_have_text("Crit 19+")
    crit_pill.click()
    expect(crit_pill).to_have_text("Crit 18+")
    crit_pill.click(button="right")
    expect(crit_pill).to_have_text("Crit 20")
    crit_pill.click()
    expect(crit_pill).to_have_text("Crit 19+")

    # Roll and verify log entry renders with expanded crit label
    tray.get_by_role("button", name="Roll Dice").click()
    expect(tray.get_by_text("Roll Log (1/25)")).to_be_visible()
    expect(tray.get_by_text("2d20kh + 3 · Crit 19+").first).to_be_visible()

    # 3. Switch to Shadowrun: Anarchy 2.0 mode and roll a pool
    tray.get_by_role("button", name="SRA2", exact=True).click()
    tray.get_by_role("button", name="Roll SRA2 Pool").click()
    expect(tray.get_by_text("Roll Log (2/25)")).to_be_visible()
    expect(tray.get_by_text(re.compile(r"\d+\s+Hits?")).first).to_be_visible()

    # 4. Switch to Draw Steel mode, roll 2d10 Power Roll with Edge +2, and quick 1d10 Init
    tray.get_by_role("button", name="Draw Steel", exact=True).click()
    tray.get_by_role("button", name="Edge +2", exact=True).click()
    tray.get_by_role("button", name="Roll Draw Steel Power Roll").click()
    expect(tray.get_by_text("Roll Log (3/25)")).to_be_visible()
    expect(tray.get_by_text(re.compile(r"Tier [123]")).first).to_be_visible()

    tray.get_by_role("button", name="1d10 Init", exact=True).click()
    expect(tray.get_by_text("Roll Log (4/25)")).to_be_visible()
    expect(tray.get_by_text(re.compile(r"(Heroes Go First|Director Goes First)")).first).to_be_visible()

    # 5. Switch to Daggerheart mode, roll Duality (2d12) with Adv (+1d6), and GM 1d20
    tray.get_by_role("button", name="Daggerheart", exact=True).click()
    tray.get_by_role("button", name="Adv (+1d6)", exact=True).click()
    tray.get_by_role("button", name="Roll Daggerheart Duality Dice").click()
    expect(tray.get_by_text("Roll Log (5/25)")).to_be_visible()
    expect(tray.get_by_text(re.compile(r"Hope \d+")).first).to_be_visible()
    expect(tray.get_by_text(re.compile(r"Fear \d+")).first).to_be_visible()

    tray.get_by_role("button", name="1d20", exact=True).click()
    expect(tray.get_by_text("Roll Log (6/25)")).to_be_visible()

    # 6. Navigate to another page (simulating full page reload) and verify DB-persisted roll log!
    page.wait_for_timeout(300)  # allow background DB preference write to commit
    page.goto(f"{base}/characters")
    page.get_by_role("button", name="Dice Roller").click()
    tray = page.locator(".dice-tray-popup")
    expect(tray).to_be_visible()
    expect(tray.get_by_text("Roll Log (6/25)")).to_be_visible()

    assert js_errors == [], f"Unexpected browser JS errors: {js_errors}"


def test_sidebar_and_per_character_phb_and_auto_dice_mode_persist(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    page = authed_page
    base = e2e_server["base_url"]

    js_errors: list[str] = []
    page.on("pageerror", lambda err: js_errors.append(str(err)))

    # 1. Verify sidebar collapse persists in DB across full page navigation
    page.goto(f"{base}/")
    expect(page.get_by_text("Navigation")).to_be_visible()
    page.locator("aside button").first.click()
    # After reload, sidebar is collapsed -> "Navigation" label hidden
    expect(page.get_by_text("Navigation")).to_be_hidden()

    page.goto(f"{base}/characters")
    expect(page.get_by_text("Navigation")).to_be_hidden()

    # Restore expanded sidebar
    page.locator("aside button").first.click()
    expect(page.get_by_text("Navigation")).to_be_visible()

    # 2. Create a Draw Steel character and confirm Dice Roller auto-selects Draw Steel mode
    page.goto(f"{base}/sheet/new")
    page.get_by_text("Draw Steel").first.click()
    page.get_by_label("Hero Name").fill("Vex the Censor")
    page.get_by_role("button", name="Create", exact=True).click()
    expect(page).to_have_url(re.compile(r"/character/[0-9a-f-]+"))
    expect(page.get_by_text("Vex the Censor")).to_be_visible()

    page.get_by_role("button", name="Dice Roller").click()
    tray = page.locator(".dice-tray-popup")
    expect(tray.get_by_role("button", name="Roll Draw Steel Power Roll")).to_be_visible()

    # 3. Create a 5e character, enable PHB style, reload, and verify it persists per-character
    page.goto(f"{base}/sheet/new")
    page.get_by_text("Dungeons & Dragons 5e").first.click()
    page.get_by_label("Name", exact=True).fill("Elara Parchment")
    page.get_by_role("button", name="Create", exact=True).click()
    expect(page).to_have_url(re.compile(r"/character/[0-9a-f-]+"))
    expect(page.get_by_text("Elara Parchment")).to_be_visible()

    phb_switch = page.locator(".q-toggle", has_text="PHB style").first
    expect(phb_switch).to_have_attribute("aria-checked", "false")
    phb_switch.click()
    expect(phb_switch).to_have_attribute("aria-checked", "true")
    page.wait_for_timeout(400)

    page.reload()
    expect(page.locator(".q-toggle", has_text="PHB style").first).to_have_attribute("aria-checked", "true")

    assert js_errors == [], f"Unexpected browser JS errors: {js_errors}"
