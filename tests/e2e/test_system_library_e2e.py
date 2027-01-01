"""Playwright E2E tests for the Creature Catalog System Bestiary / Templates tabs and unified `/library` System Library."""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect


def test_creatures_system_bestiary_templates_and_popout(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    """Verify `/creatures` 3 tabs (`User Catalog`, `System Bestiary`, `Templates & Malice`), pop-out viewer, and cloning."""
    page = authed_page
    base = e2e_server["base_url"]

    page.goto(f"{base}/creatures")
    expect(page.get_by_text("Creature Catalog").first).to_be_visible()
    expect(page.get_by_role("tab", name="User Catalog")).to_be_visible()
    expect(page.get_by_role("tab", name="System Bestiary")).to_be_visible()
    expect(page.get_by_role("tab", name="Templates & Malice")).to_be_visible()

    # 1. Switch to System Bestiary (defaults to All 5e Systems combined)
    page.get_by_role("tab", name="System Bestiary").click()
    expect(page.get_by_text(re.compile(r"Showing \d+ of [\d,]+ matching stat blocks"))).to_be_visible(timeout=15000)

    # Search for Aboleth across 5e systems & expand inline stat block
    search_in = page.get_by_placeholder("Search name, type, family, or source book…")
    search_in.fill("Aboleth")
    expect(page.get_by_text(re.compile(r"Showing \d+ of [1-9]\d? matching stat blocks"))).to_be_visible(timeout=10000)
    expect(page.get_by_text("Aboleth", exact=True).first).to_be_visible()

    # Verify pop-out link exists on an Aboleth card and loads `/creatures/library/{kind}/{id}` cleanly
    pop_href = page.locator("a[href^='/creatures/library/']").first.get_attribute("href")
    assert pop_href and pop_href.startswith("/creatures/library/")

    # Switch to Templates & Malice tab and verify both 5e Templates & Draw Steel Malice Features
    page.get_by_role("tab", name="Templates & Malice").click()
    expect(page.get_by_text(re.compile(r"Showing \d+ of \d+ templates / traits"))).to_be_visible(timeout=10000)
    page.get_by_role("button", name="Draw Steel Malice Features").click()
    expect(page.get_by_text("Basic Malice").first).to_be_visible(timeout=10000)

    # Open the pop-out System Bestiary viewer and verify Clone to User Catalog works
    page.goto(f"{base}{pop_href}")
    expect(page.get_by_text("Aboleth").first).to_be_visible(timeout=10000)
    expect(page.get_by_role("button", name="Clone to User Catalog")).to_be_visible()
    page.get_by_role("button", name="Clone to User Catalog").click()
    expect(page).to_have_url(re.compile(r"/creatures/[0-9a-f-]+$"), timeout=10000)
    expect(page.get_by_text("Owned by: me")).to_be_visible()


def test_system_library_granular_per_system_tabs(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    """Verify `/library` sidebar link, per-system routes, granular tabs (Spells, Maneuvers, Magic Items, Vehicles, Shadow Amps, Cards)."""
    page = authed_page
    base = e2e_server["base_url"]

    # 1. Navigate via sidebar "System Library"
    page.goto(f"{base}/")
    page.get_by_role("button", name="System Library").click()
    expect(page).to_have_url(re.compile(r"/library$"))
    expect(page.get_by_text("System Library").first).to_be_visible()

    # 2. Direct per-system route: Level Up: A5e
    page.goto(f"{base}/library/a5e")
    expect(page.get_by_role("tab", name=re.compile(r"Spells \("))).to_be_visible(timeout=15000)
    expect(page.get_by_role("tab", name=re.compile(r"Combat Maneuvers \("))).to_be_visible()
    expect(page.get_by_role("tab", name=re.compile(r"Magic Items \("))).to_be_visible()
    expect(page.get_by_role("tab", name=re.compile(r"Weapons \("))).to_be_visible()
    expect(page.get_by_role("tab", name=re.compile(r"Armor \("))).to_be_visible()
    expect(page.get_by_role("tab", name=re.compile(r"Vehicles & Mounts \("))).to_be_visible()
    expect(page.get_by_role("tab", name=re.compile(r"Options & Feats \("))).to_be_visible()
    expect(page.get_by_role("tab", name=re.compile(r"Classes & Destinies \("))).to_be_visible()

    # Search A5e Spells & switch to Combat Maneuvers
    page.get_by_placeholder("Search spell name, class, school, or effect…").fill("Acid Breath")
    expect(page.get_by_text("Acid Breath").first).to_be_visible(timeout=10000)
    page.get_by_role("tab", name=re.compile(r"Combat Maneuvers \(")).click()
    expect(page.get_by_text(re.compile(r"Showing \d+ of \d+ matching combat maneuvers"))).to_be_visible(timeout=10000)

    # 3. Direct per-system route: Voidrunner (Starships & Vehicles + Psionics & Spells)
    page.goto(f"{base}/library/voidrunner")
    expect(page.get_by_role("tab", name=re.compile(r"Psionics & Spells \("))).to_be_visible(timeout=15000)
    expect(page.get_by_role("tab", name=re.compile(r"Starships & Vehicles \("))).to_be_visible()
    page.get_by_role("tab", name=re.compile(r"Starships & Vehicles \(")).click()
    expect(page.get_by_text(re.compile(r"Showing \d+ of \d+ matching entries"))).to_be_visible(timeout=10000)

    # 4. Direct per-system route: Shadowrun: Anarchy 2.0 (Shadow Amps)
    page.goto(f"{base}/library/sra2")
    expect(page.get_by_role("tab", name=re.compile(r"Shadow Amps \("))).to_be_visible(timeout=15000)
    expect(page.get_by_text(re.compile(r"Showing \d+ Shadow Amps"))).to_be_visible(timeout=10000)

    # 5. Direct per-system route: Daggerheart (Cards + Weapons JSON-safe check)
    page.goto(f"{base}/library/daggerheart")
    expect(page.get_by_role("tab", name=re.compile(r"Cards \("))).to_be_visible(timeout=15000)
    expect(page.get_by_role("tab", name=re.compile(r"Weapons \("))).to_be_visible()
    page.get_by_role("tab", name=re.compile(r"Weapons \(")).click()
    page.get_by_placeholder("Search weapon name, damage, properties, or notes…").fill("Broadsword")
    expect(page.get_by_text(re.compile(r"Showing [1-9]\d? of [1-9]\d? matching weapons"))).to_be_visible(timeout=10000)
    page.get_by_text("Broadsword", exact=True).first.click()
    expect(page.get_by_text("Trait:").first).to_be_visible()
    expect(page.get_by_text('"base_major"')).to_have_count(0)

    # 6. Direct per-system route: Ultramodern5 (Powers & Spells + Options & Feats from Martial Manual)
    page.goto(f"{base}/library/um5")
    expect(page.get_by_role("tab", name=re.compile(r"Powers & Spells \("))).to_be_visible(timeout=15000)
    expect(page.get_by_role("tab", name=re.compile(r"Options & Feats \("))).to_be_visible()
    page.get_by_placeholder("Search spell name, class, school, or effect…").fill("Bullet-Time")
    expect(page.get_by_text("Bullet-Time").first).to_be_visible(timeout=10000)

    page.get_by_role("tab", name=re.compile(r"Options & Feats \(")).click()
    expect(page.get_by_text(re.compile(r"Showing \d+ of \d+ character options"))).to_be_visible(timeout=10000)
    page.get_by_placeholder("Search class features, archetypes, heritages, cultures, backgrounds, feats, or ladders…").fill("Achievement Hunter")
    expect(page.get_by_text("Achievement Hunter").first).to_be_visible(timeout=10000)
    page.get_by_text("Achievement Hunter", exact=True).first.click()
    expect(page.get_by_text("Proficiency in the History skill").first).to_be_visible()
