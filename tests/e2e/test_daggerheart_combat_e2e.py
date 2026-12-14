"""Playwright E2E test for Daggerheart GM Tools: Encounter Builder, Battle Points Calculator,
Adversary & Environment Library Picker, Spotlight & GM Fear Pool Play Mode, Countdowns,
Threshold Damage Modal, and DPCGL License Footer."""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect


def test_daggerheart_encounter_builder_and_spotlight_play_mode(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    """Create a Daggerheart encounter, verify Battle Points, and exercise Spotlight, Fear, Environment, Countdowns, and Threshold Damage."""
    page = authed_page
    base = e2e_server["base_url"]

    js_errors: list[str] = []
    page.on("pageerror", lambda err: js_errors.append(str(err)))

    # 1. Navigate to /combat and create a Daggerheart encounter
    page.goto(f"{base}/combat")
    page.get_by_role("button", name="New Encounter").first.click()
    expect(page.get_by_text("New Combat Encounter")).to_be_visible()

    page.get_by_label("Encounter Name").fill("Sunken Oasis Showdown")
    page.get_by_label("Rule System").click()
    page.get_by_role("option", name="Daggerheart").click()
    page.get_by_role("button", name="Create").click()

    expect(page).to_have_url(re.compile(r"/combat/[0-9a-f-]+"))
    expect(page.get_by_text("Sunken Oasis Showdown")).to_be_visible()
    expect(page.get_by_text("Daggerheart (Battle Points)")).to_be_visible()
    expect(page.get_by_text("Spotlight Play • No Initiative")).to_be_visible()
    expect(page.get_by_text("Darrington Press Community Gaming")).to_be_visible()

    # 2. Add an official Hope & Fear Adversary (Entombed Empress — Tier 2 Leader, 3 BP) from Library
    page.get_by_role("button", name="Add from Catalog / Stat Blocks").click()
    expect(page.get_by_text("Add from Creature Catalog & System Stat Blocks")).to_be_visible()
    picker_input = page.get_by_label("Choose creature / stat block")
    picker_input.click()
    picker_input.fill("Entombed Empress")
    page.get_by_role("option", name=re.compile(r"Entombed Empress")).first.click()
    page.get_by_role("button", name="Add to Encounter").click()
    expect(page.get_by_text("Entombed Empress").first).to_be_visible()

    # 3. Add an official Hope & Fear Environment (Vast Desert — 0 BP) using the Environments filter
    page.get_by_role("button", name="Add from Catalog / Stat Blocks").click()
    page.get_by_role("button", name="Environments").click()
    picker_input = page.get_by_label("Choose creature / stat block")
    picker_input.click()
    picker_input.fill("Vast Desert")
    page.get_by_role("option", name=re.compile(r"Vast Desert")).first.click()
    page.get_by_role("button", name="Add to Encounter").click()
    expect(page.get_by_text("Vast Desert").first).to_be_visible()

    # 4. Add a Custom Friendly Hero (Level 3)
    page.get_by_role("button", name="Add Custom / PC").click()
    expect(page.get_by_text("Add Custom / PC Combatant")).to_be_visible()
    page.get_by_label("Name", exact=True).fill("Vespera Ashveil")
    page.get_by_label("PC Level (1–10)").fill("3")
    page.get_by_role("button", name="Add", exact=True).click()
    expect(page.get_by_text("Vespera Ashveil").first).to_be_visible()

    # Verify Battle Points display (1 PC -> base 3*1 + 2 = 5 BP; Entombed Empress = 3 BP -> Standard)
    expect(page.get_by_text("3 / 5 BP")).to_be_visible()

    # 5. Switch to Play Mode -> verify Spotlight, GM Fear Pool, Pinned Environment & Heroes vs Adversaries
    page.get_by_role("button", name="Play").click()
    expect(page.get_by_text("SPOTLIGHT", exact=True)).to_be_visible()
    expect(page.get_by_text("FEAR", exact=True)).to_be_visible()
    expect(page.get_by_text("Heroes (1)")).to_be_visible()
    expect(page.get_by_text("Adversaries (1)")).to_be_visible()
    expect(page.get_by_text("Vast Desert").first).to_be_visible()
    expect(page.get_by_text("Darrington Press Community Gaming")).to_be_visible()

    # 6. Spotlight Entombed Empress with -1 Fear (Fear drops 2 -> 1)
    page.get_by_role("button", name="-1 Fear").first.click()
    expect(page.get_by_text("1 / 12")).to_be_visible()
    expect(page.get_by_text("GM — Entombed Empress")).to_be_visible()

    # Return Spotlight to Heroes
    page.get_by_role("button", name="Return to Heroes").click()
    expect(page.get_by_text("HEROES", exact=True)).to_be_visible()

    # 7. Open GM Fear Guide & Reference drawer
    page.get_by_role("button", name="Fear Guide").click()
    expect(page.get_by_text("GM Fear Spend & Daggerheart Reference")).to_be_visible()
    expect(page.get_by_text("Scene Fear Spend Guide")).to_be_visible()
    page.get_by_role("button", name="Close").last.click()

    # 8. Add a Dynamic Progress Countdown & tick it with Crit (-3)
    page.get_by_role("button", name="Countdown").click()
    expect(page.get_by_text("Add Daggerheart Countdown")).to_be_visible()
    page.get_by_label("Countdown Name").fill("Unseal Vault")
    page.get_by_label("Type").click()
    page.get_by_role("option", name="Dynamic Progress (PC successes)").click()
    page.get_by_label("Start Value").fill("6")
    page.get_by_role("button", name="Add Countdown").click()
    expect(page.get_by_text("Unseal Vault")).to_be_visible()
    expect(page.get_by_text("6/6")).to_be_visible()
    page.get_by_role("button", name="Crit (-3)").click()
    expect(page.get_by_text("3/6")).to_be_visible()

    # 9. Apply Threshold Damage to Entombed Empress
    page.get_by_role("button", name="Damage").nth(1).click()
    expect(page.get_by_text("Damage & Stress — Entombed Empress")).to_be_visible()
    page.get_by_label("Incoming Raw Damage").fill("25")
    page.get_by_role("button", name="Apply Raw Damage").click()
    expect(page.get_by_text("Severe (3 HP)")).to_be_visible()

    assert js_errors == [], f"Unexpected browser JS errors: {js_errors}"
