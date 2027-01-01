"""Playwright E2E test for the 5e Monster Forge (`/creatures/forge`):
launching from Creature Catalog, live CR stepping & Tactical Role dials,
pulling a weapon from the 5e Equipment Catalog, authoring a custom CR-scaling power,
mining a Bestiary Ability (SRD/Kobold Press/A5e), configuring Spellcasting,
saving to Creature Catalog, and lossless reopening & rescaling via `/creatures/forge/{id}`."""

from __future__ import annotations

import os
from pathlib import Path
import re

from playwright.sync_api import Page, expect


def test_monster_forge_full_workflow_e2e(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    page = authed_page
    base = e2e_server["base_url"]

    js_errors: list[str] = []
    page.on("pageerror", lambda err: js_errors.append(str(err)))

    # 1. Open Creature Catalog and launch Monster Forge
    page.goto(f"{base}/creatures")
    forge_btn = page.locator("main").get_by_role("button", name="Monster Forge")
    expect(forge_btn).to_be_visible()
    forge_btn.click()
    expect(page).to_have_url(re.compile(r"/creatures/forge$"))
    expect(page.get_by_text("5e Monster Forge")).to_be_visible()
    expect(page.get_by_text("Forge of Foes CR Budget")).to_be_visible()
    expect(page.get_by_text("On Target")).to_be_visible()

    # 2. Name monster, step CR from 2 -> 5, and pick Bruiser role
    name_in = page.get_by_label("Name", exact=True)
    name_in.fill("Ironjaw Warlord")
    for expected_cr in ("CR 3 (700 XP)", "CR 4 (1,100 XP)", "CR 5 (1,800 XP)"):
        page.get_by_role("button", name="Increase CR").click()
        expect(page.get_by_text(expected_cr).first).to_be_visible()
    expect(page.locator(".phb").get_by_role("heading", name="Ironjaw Warlord")).to_be_visible()

    page.get_by_role("button", name="Bruiser", exact=True).click()
    expect(page.get_by_text("AC −2, DPR +25%").first).to_be_visible()

    # 3. Attacks & Gear: pull Longsword from 5e Equipment Catalog
    page.get_by_role("tab", name="Attacks & Gear").click()
    search_w = page.get_by_placeholder("Search Longsword, Heavy Crossbow, Plasma Rifle…")
    expect(search_w).to_be_visible()
    search_w.fill("Longsword")
    expect(page.get_by_text("Longsword").first).to_be_visible(timeout=10000)
    page.get_by_role("button", name="+ Pull").first.click()
    expect(page.locator(".phb").get_by_text("Longsword").first).to_be_visible()

    # 4. Powers & Templates: add a Forge of Foes power + author a custom power + browse Bestiary Abilities
    page.get_by_role("tab", name="Powers & Templates").click()
    expect(page.get_by_text(re.compile(r"Rec.*1–2"))).to_be_visible()
    expect(page.get_by_text(re.compile(r"Recommended for Bruiser"))).to_be_visible()
    page.get_by_role("button", name="+ Add").first.click()

    page.get_by_text("Author Custom Power or AoE / Save Action").click()
    page.get_by_label("Custom Power Name*").fill("Iron Roar")
    page.get_by_label("Description (Markdown — static text OR click chips below for live CR-scaling tokens)").fill(
        "Enemies within 15 ft make a DC {ac_dc} WIS save or take {2cr} psychic damage."
    )
    page.get_by_role("button", name="Add Custom Power").click()
    expect(page.locator(".phb").get_by_text("Iron Roar").first).to_be_visible()
    expect(page.locator(".phb").get_by_text("10 psychic damage").first).to_be_visible()

    # Switch to Bestiary Abilities subtab and verify license-clean abilities load + General/Type filters, Sort & Pagination work
    page.get_by_role("tab", name=re.compile(r"Bestiary Abilities")).click()
    expect(page.get_by_text(re.compile(r"Showing 1–40 of .*deduplicated abilities")).first).to_be_visible(timeout=15000)
    expect(page.get_by_text("General", exact=True).first).to_be_visible(timeout=5000)
    expect(page.get_by_label("Sort")).to_be_visible()
    page.get_by_label("Next abilities page").first.click()
    expect(page.get_by_text(re.compile(r"Showing 41–80 of .*deduplicated abilities")).first).to_be_visible(timeout=5000)
    page.get_by_label("Creature Type").last.click()
    page.locator(".q-menu").get_by_text("Dragon", exact=True).click()
    expect(page.get_by_text("Dragon", exact=True).first).to_be_visible(timeout=5000)
    page.get_by_label("Creature Type").last.click()
    page.locator(".q-menu").get_by_text("All Creature Types", exact=True).click()

    # 5. Spellcasting Builder: load Evoker Blaster starter pack
    page.get_by_role("tab", name="Spellcasting").click()
    page.get_by_role("button", name="Evoker Blaster").click()
    expect(page.locator(".phb").get_by_text("Spellcasting.").first).to_be_visible()
    expect(page.locator(".phb").get_by_text("fireball").first).to_be_visible()

    # 6. Save to Creature Catalog, verify on /creatures, then reopen losslessly & bump CR -> 6
    page.get_by_role("button", name="Save to Catalog").click()
    expect(page.get_by_text("Editing Catalog Entry")).to_be_visible(timeout=10000)
    expect(page.get_by_role("button", name="Update Catalog")).to_be_visible()
    expect(page).to_have_url(re.compile(r"/creatures/forge/[0-9a-f-]+"))

    if os.environ.get("CAPTURE_GALLERY") == "1":
        img_dir = Path(__file__).resolve().parents[2] / "docs" / "images"
        img_dir.mkdir(parents=True, exist_ok=True)
        page.set_viewport_size({"width": 1440, "height": 960})
        # Hide stacked Quasar toasts for crisp documentation screenshots
        page.add_style_tag(content=".q-notifications { display: none !important; }")
        page.get_by_role("tab", name="Core & Dials").click()
        page.wait_for_timeout(400)
        page.screenshot(path=str(img_dir / "monster_forge_studio.png"), full_page=False)
        page.get_by_role("tab", name="Powers & Templates").click()
        page.get_by_text("Author Custom Power or AoE / Save Action").click()
        page.get_by_role("tab", name=re.compile(r"Bestiary Abilities")).click()
        expect(page.get_by_text(re.compile(r"deduplicated abilities")).first).to_be_visible(timeout=15000)
        page.wait_for_timeout(400)
        page.screenshot(path=str(img_dir / "monster_forge_powers.png"), full_page=False)

    page.goto(f"{base}/creatures")
    expect(page.get_by_text("Ironjaw Warlord")).to_be_visible()
    expect(page.get_by_text("CR 5").first).to_be_visible()
    expect(page.get_by_text("Forge", exact=True).first).to_be_visible()

    # Reopen via Edit in Monster Forge button on card
    page.get_by_role("button", name="Edit in Monster Forge").first.click()
    expect(page).to_have_url(re.compile(r"/creatures/forge/[0-9a-f-]+"))
    expect(page.get_by_text("Editing Catalog Entry")).to_be_visible(timeout=10000)
    expect(page.locator(".phb").get_by_text("Iron Roar").first).to_be_visible()

    # Bump CR 5 -> 6 and verify custom power {2cr} dynamically updates 10 -> 12
    page.get_by_role("button", name="Increase CR").click()
    expect(page.get_by_text("CR 6 (2,300 XP)").first).to_be_visible()
    expect(page.locator(".phb").get_by_text("12 psychic damage").first).to_be_visible()

    page.get_by_role("button", name="Update Catalog").click()
    expect(page.get_by_text("Updated 'Ironjaw Warlord' in Creature Catalog")).to_be_visible(timeout=10000)

    # Verify tuning out of CR budget displays the red warning badge
    ac_off = page.get_by_label("AC Offset")
    ac_off.fill("5")
    ac_off.press("Tab")
    expect(page.locator(".q-badge.bg-red-6", has_text="⚠")).to_be_visible(timeout=5000)

    # Verify Quick Monster Design Guide modal opens cleanly
    page.get_by_role("button", name="Guide", exact=True).click()
    expect(page.get_by_text("Forge of Foes — Quick Monster Design Guide")).to_be_visible(timeout=5000)
    expect(page.get_by_text("1. How Many Powers? (2–5 Round Rule)")).to_be_visible()
    page.locator(".q-dialog").get_by_label("Close").click()

    if os.environ.get("CAPTURE_GALLERY") == "1":
        img_dir = Path(__file__).resolve().parents[2] / "docs" / "images"
        ac_off.fill("6")
        ac_off.press("Tab")
        atk_off = page.get_by_label("Atk Offset")
        atk_off.fill("4")
        atk_off.press("Tab")
        page.set_viewport_size({"width": 1440, "height": 960})
        page.add_style_tag(content=".q-notifications { display: none !important; }")
        page.wait_for_timeout(400)
        page.screenshot(path=str(img_dir / "monster_forge_budget_warning.png"), full_page=False)

    # Verify 1-click Reset Dials snaps back to On Target
    expect(page.get_by_role("button", name="Reset Dials")).to_be_visible(timeout=5000)
    page.get_by_role("button", name="Reset Dials").click()
    expect(page.get_by_text("On Target")).to_be_visible(timeout=5000)

    # Verify changing Role & Creature Type immediately updates Powers tab Recommended summary & Role/Type sub-filters
    page.get_by_role("button", name="Controller", exact=True).click()
    ctype = page.get_by_label("Creature Type")
    ctype.click()
    ctype.fill("Undead")
    page.locator(".q-menu").get_by_text("Undead", exact=True).click()
    page.get_by_role("tab", name="Powers & Templates").click()
    expect(page.get_by_text(re.compile(r"Recommended for Controller · Undead"))).to_be_visible(timeout=5000)

    # Verify Role Powers & Creature Type Powers show contextual sub-filters defaulting to active Role & Type
    page.get_by_label("Filter").click()
    page.locator(".q-menu").get_by_text("Role Powers", exact=True).click()
    expect(page.get_by_text(re.compile(r"Controller Role Powers \(\d+\)"))).to_be_visible(timeout=5000)
    expect(page.get_by_label("Element")).to_have_count(0)
    page.get_by_label("Filter").click()
    page.locator(".q-menu").get_by_text("Creature Type Powers", exact=True).click()
    expect(page.get_by_text(re.compile(r"Undead Type Powers \(\d+\)"))).to_be_visible(timeout=5000)
    # Verify per-power inline Element selector appears only on elemental powers and updates preview live
    page.get_by_label("Filter").click()
    page.locator(".q-menu").get_by_text("Common Powers", exact=True).click()
    el_sel = page.get_by_label("Element").first
    expect(el_sel).to_be_visible(timeout=5000)
    el_sel.click()
    page.locator(".q-menu").get_by_text("cold", exact=True).click()
    expect(page.get_by_text(re.compile(r"cold damage")).first).to_be_visible(timeout=5000)

    # Verify searching "fire damage" matches assignable {element} Forge of Foes powers live
    fof_search = page.get_by_placeholder("Search powers…")
    fof_search.fill("fire damage")
    expect(page.get_by_text("Damaging Aura").first).to_be_visible(timeout=5000)
    expect(page.get_by_text(re.compile(r"fire damage")).first).to_be_visible(timeout=5000)
    fof_search.fill("")

    # Verify Legendary & Lair toggles add features when enabled and remove them cleanly when disabled
    leg_sw = page.get_by_role("switch", name="Legendary")
    lair_sw = page.get_by_role("switch", name="Lair Actions")
    leg_sw.click()
    expect(page.locator(".phb").get_by_text("Legendary Actions").first).to_be_visible(timeout=5000)
    expect(page.get_by_text("Quick Movement").first).to_be_visible(timeout=5000)
    lair_sw.click()
    expect(page.locator(".phb").get_by_text("Lair Actions").first).to_be_visible(timeout=5000)
    expect(page.get_by_text("Collapsing Hazard").first).to_be_visible(timeout=5000)
    expect(page.get_by_text(re.compile(r"Active Traits & Powers \(\d+ core · 3 leg · 3 lair\)"))).to_be_visible(timeout=5000)
    expect(page.get_by_text("Rec: 2–3 core powers")).to_be_visible(timeout=5000)
    leg_sw.click()
    expect(page.locator(".phb").get_by_text("Legendary Actions")).to_have_count(0)
    expect(page.get_by_text("Quick Movement")).to_have_count(0)
    lair_sw.click()
    expect(page.locator(".phb").get_by_text("Lair Actions")).to_have_count(0)
    expect(page.get_by_text("Collapsing Hazard")).to_have_count(0)

    # Verify Spellcasting Innate <-> Spell Slots toggle refreshes catalog picker buttons immediately
    page.get_by_role("tab", name="Spellcasting").click()
    expect(page.get_by_role("button", name="+At Will").first).to_be_visible(timeout=10000)
    page.get_by_role("button", name="Spell Slots (Lvl 1–20)").click()
    expect(page.get_by_role("button", name=re.compile(r"\+ Add \(L")).first).to_be_visible(timeout=5000)

    # Verify Reskin from System Bestiary dialog loads seeded 5e creatures
    page.get_by_role("button", name="Reskin", exact=True).click()
    expect(page.get_by_text("Starters & Reskin from System Bestiary")).to_be_visible(timeout=5000)
    expect(page.get_by_text(re.compile(r"seeded 5e creatures"))).to_be_visible(timeout=15000)
    page.locator(".q-dialog").get_by_label("Close").click()

    assert not js_errors, f"Unexpected JS errors: {js_errors}"
