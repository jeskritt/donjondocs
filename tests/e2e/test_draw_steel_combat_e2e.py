"""Playwright E2E test for Draw Steel Encounter Builder, EV Difficulty Calculator, Alternating Play Mode, Minion Squads & Malice Drawer."""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect


def test_draw_steel_encounter_builder_and_alternating_play_mode(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    """Build a Draw Steel encounter with a Hero & Goblin Minion Squad, verify EV Difficulty, and run alternating turns + Malice."""
    page = authed_page
    base = e2e_server["base_url"]

    js_errors: list[str] = []
    page.on("pageerror", lambda err: js_errors.append(str(err)))

    # 1. Navigate to /combat and create a Draw Steel encounter
    page.goto(f"{base}/combat")
    page.get_by_role("button", name="New Encounter").first.click()
    expect(page.get_by_text("New Combat Encounter")).to_be_visible()

    page.get_by_label("Encounter Name").fill("Delian Tomb Ambush")
    # Select Rule System -> Draw Steel
    page.get_by_label("Rule System").click()
    page.get_by_role("option", name="Draw Steel").click()
    page.get_by_role("button", name="Create").click()

    # Wait for redirect to /combat/<uuid>?mode=setup
    expect(page).to_have_url(re.compile(r"/combat/[0-9a-f-]+"))
    expect(page.get_by_text("Delian Tomb Ambush")).to_be_visible()
    expect(page.get_by_text("Draw Steel (ES / EV Budget)")).to_be_visible()
    expect(page.get_by_text("DRAW STEEL Creator License")).to_be_visible()

    # 2. Add an official Draw Steel Goblin Sniper Minion Squad from System Library
    page.get_by_role("button", name="Add from Catalog / Stat Blocks").click()
    expect(page.get_by_text("Add from Creature Catalog & System Stat Blocks")).to_be_visible()
    picker_input = page.get_by_label("Choose creature / stat block")
    picker_input.click()
    picker_input.fill("Goblin Sniper")
    page.get_by_role("option", name=re.compile(r"Goblin Sniper")).first.click()
    expect(page.get_by_role("button", name="Add to Encounter")).to_be_visible()
    page.get_by_role("button", name="Add to Encounter").click()

    # Verify Minion Squad appears in Setup Mode with Squad badge & EV
    expect(page.get_by_text("Goblin Sniper").first).to_be_visible()
    expect(page.get_by_text("Squad 4×", exact=False).first).to_be_visible()

    # 3. Add a custom Friendly Hero (Level 1, 30 Stamina)
    page.get_by_role("button", name="Add Custom / PC").click()
    expect(page.get_by_text("Add Custom / PC Combatant")).to_be_visible()
    page.get_by_label("Name").fill("Ser Kaelen")
    page.get_by_label("Max Stamina").fill("30")
    page.get_by_label("Current Stamina").fill("30")
    page.get_by_role("button", name="Add", exact=True).click()

    expect(page.get_by_text("Ser Kaelen").first).to_be_visible()

    # 4. Switch to Play Mode -> verify Draw Steel two-column alternating board & Malice pool
    page.get_by_role("button", name="Play").click()
    expect(page.get_by_text("MALICE", exact=True)).to_be_visible()
    expect(page.get_by_text("Heroes Side", exact=True)).to_be_visible()
    expect(page.get_by_text("Director Side", exact=True)).to_be_visible()
    expect(page.get_by_text("DRAW STEEL Creator License")).to_be_visible()

    # 5. Damage the Goblin Sniper Minion Squad (4x3 = 12 pool) and verify minion drop pip update
    page.get_by_role("button", name="4/4 (12/12)").click()
    expect(page.get_by_text("Stamina — Goblin Sniper")).to_be_visible()
    page.get_by_label("Damage / Healing Amount").fill("4")
    page.get_by_role("button", name="Damage").click()
    expect(page.get_by_text("1 minion dropped")).to_be_visible()
    expect(page.get_by_role("button", name="3/4 (8/12)")).to_be_visible()

    # 6. Start Combat Malice (0 avg victories + 1 living hero + 1 = +2)
    page.get_by_role("button", name=re.compile(r"Start Combat \(\+\d+\)")).click()
    expect(page.get_by_text("Start of Combat: +2 Malice")).to_be_visible()

    # Roll d10 First Side
    page.get_by_role("button", name="d10").click()
    expect(page.get_by_text("Rolled d10:")).to_be_visible()

    # 7. Activate Hero -> End Turn -> Activate Minion Squad -> End Turn -> Round Complete
    page.get_by_role("button", name="Activate").first.click()
    expect(page.get_by_text("ACTING:")).to_be_visible()
    page.get_by_role("button", name="End Turn").first.click()

    # Activate remaining ready unit
    page.get_by_role("button", name="Activate").first.click()
    expect(page.get_by_text("ACTING:")).to_be_visible()
    page.get_by_role("button", name="End Turn").first.click()

    # Both sides acted -> Round Complete + Next Round (+Malice) button (gains +3 -> total 5 Malice!)
    expect(page.get_by_text("ROUND COMPLETE")).to_be_visible()
    page.get_by_role("button", name=re.compile(r"Next Round \(\+\d+ Malice\)")).click()
    expect(page.get_by_text("Round 2", exact=True)).to_be_visible()

    # 8. Open Malice Features Drawer -> verify Basic Malice + auto-matched Goblin Malice -> Spend 3 Malice
    page.get_by_role("button", name="Malice Features").click()
    expect(page.get_by_text("Director's Malice Features")).to_be_visible()
    expect(page.get_by_text("Basic Malice")).to_be_visible()
    expect(page.get_by_text("Goblin Malice (In Encounter)")).to_be_visible()
    page.get_by_role("button", name="Spend 3").first.click()
    expect(page.get_by_text("Spent 3 Malice")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_text("Director's Malice Features")).not_to_be_visible()

    assert js_errors == [], f"Uncaught JS errors during Draw Steel combat E2E: {js_errors}"
