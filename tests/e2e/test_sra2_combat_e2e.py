"""Playwright E2E test for Shadowrun: Anarchy 2.0 Narrative Combat Tracker:
Setup Mode (no d6 init rolls), Narrative Narration Queue, Initiative Enhancement Amps,
early Close Combat Action spending & Defend Only / Skip, 1-Edge Extra Action interrupts,
strict DV > threshold Wound Disadvantage tracking (auto-clearing on narration end),
Planning Pool & Shared Storytelling Threat Pool, and Rules Quick-Ref drawer."""

from __future__ import annotations

import os
from pathlib import Path
import re

from playwright.sync_api import Page, expect


def test_sra2_narrative_combat_tracker_e2e(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    page = authed_page
    base = e2e_server["base_url"]

    js_errors: list[str] = []
    page.on("pageerror", lambda err: js_errors.append(str(err)))

    # 1. Create a Shadowrun: Anarchy 2.0 encounter
    page.goto(f"{base}/combat")
    page.get_by_role("button", name="New Encounter").first.click()
    expect(page.get_by_text("New Combat Encounter")).to_be_visible()

    page.get_by_label("Encounter Name").fill("Tacoma Docks Ambush")
    page.get_by_label("Rule System").click()
    page.get_by_role("option", name="Shadowrun: Anarchy 2.0").click()
    page.get_by_role("button", name="Create").click()

    expect(page).to_have_url(re.compile(r"/combat/[0-9a-f-]+"))
    expect(page.get_by_text("Tacoma Docks Ambush")).to_be_visible()
    # Setup Mode uses Narrative Order (no d6 Roll Missing / Roll All buttons)
    expect(page.get_by_text("Narrative Order • No Init Rolls")).to_be_visible()
    expect(page.get_by_role("button", name=re.compile(r"Roll Missing"))).to_have_count(0)

    # 2. Add a Wired Runner PC (Tier 2 Init Amp -> 2 actions/narration + +1 Edge/scene)
    page.get_by_role("button", name="Add Custom / PC").click()
    dlg = page.locator(".q-dialog")
    expect(dlg.get_by_text("Add Custom / PC Combatant")).to_be_visible()
    dlg.get_by_label("Name", exact=True).fill("Wild Jane")
    dlg.get_by_label("Initiative Amp Enhancement").click()
    page.get_by_role("option", name=re.compile(r"Tier 2")).click()
    dlg.get_by_label("Armor", exact=True).fill("3")
    dlg.get_by_label("Physical Thresholds (DV > L/S/I)").fill("6 / 9 / 12")
    dlg.get_by_role("button", name="Add", exact=True).click()
    expect(page.get_by_text("Wild Jane").first).to_be_visible()
    expect(page.get_by_text("⚡ T2").first).to_be_visible()

    # 3. Add a standard Runner PC (Tier 0 -> 1 action/narration)
    page.get_by_role("button", name="Add Custom / PC").click()
    dlg = page.locator(".q-dialog")
    dlg.get_by_label("Name", exact=True).fill("Cipher")
    dlg.get_by_label("Armor", exact=True).fill("2")
    dlg.get_by_label("Physical Thresholds (DV > L/S/I)").fill("5 / 8 / 11")
    dlg.get_by_role("button", name="Add", exact=True).click()
    expect(page.get_by_text("Cipher").first).to_be_visible()

    # 4. Add a Street Ganger from System Stat Blocks
    page.get_by_role("button", name="Add from Catalog / Stat Blocks").click()
    dlg = page.locator(".q-dialog")
    expect(dlg.get_by_text("Add from Creature Catalog & System Stat Blocks")).to_be_visible()
    picker_in = dlg.get_by_label("Choose creature / stat block")
    picker_in.click()
    picker_in.fill("Street Ganger")
    page.get_by_role("option", name=re.compile(r"Street Ganger")).first.click()
    dlg.get_by_role("button", name="Add to Encounter").click()
    expect(page.get_by_text("Street Ganger").first).to_be_visible()

    # 5. Switch to Play Mode -> verify Narrative Play UI (Turn 1, Planning Pool, no d6 rolls)
    page.get_by_role("button", name="Play").click()
    expect(page.get_by_text("Turn 1")).to_be_visible()
    expect(page.get_by_text("Planning")).to_be_visible()
    expect(page.get_by_role("button", name="Next Narration")).to_be_visible()

    # 6. Grant start-of-scene Initiative Amp Edge (+1E to Wild Jane: 3 -> 4)
    page.get_by_role("button", name=re.compile(r"Scene \+1E")).click()
    expect(page.get_by_text("E:4")).to_be_visible()

    # 7. Start Wild Jane's narration via Next Narration
    page.get_by_role("button", name="Next Narration").click()
    expect(page.get_by_text("Spotlight: Wild Jane")).to_be_visible()

    # 8. Cipher spends their 1 action early in Close Combat -> shows "Defend Only"
    page.get_by_role("button", name="Cipher Action 1").click()
    expect(page.get_by_text("Defend Only", exact=True)).to_be_visible()

    # 9. Cipher buys +1 Extra Action via 1 Edge (E:3 -> E:2, Defend Only clears!)
    page.get_by_role("button", name="Buy extra action for Cipher").click()
    expect(page.get_by_text("E:2")).to_be_visible()
    expect(page.get_by_text("Defend Only", exact=True)).to_have_count(0)

    # 10. Apply DV 6 (> 5 Light threshold) to Cipher -> DISADV (Light) appears + header Wound Disadv badge!
    cipher_row = page.locator("div.border-l-4").filter(has_text="Cipher").first
    cipher_row.get_by_role("button", name="DV", exact=True).click()
    dlg = page.locator(".q-dialog")
    expect(dlg.get_by_text("Apply Damage (DV) — Cipher")).to_be_visible()
    dlg.get_by_label("Incoming DV").fill("6")
    dlg.get_by_role("button", name="Apply DV").click()
    expect(page.get_by_text("DISADV (Light)").first).to_be_visible()
    expect(page.get_by_text("Wound Disadv: Cipher")).to_be_visible()

    # 11. Advance to Cipher's narration (still DISADV (Light)), then finish -> auto-clears!
    page.get_by_role("button", name="Next Narration").click()
    expect(page.get_by_text("Spotlight: Cipher")).to_be_visible()
    expect(page.get_by_text("DISADV (Light)").first).to_be_visible()

    page.get_by_role("button", name="Next Narration").click()
    expect(page.get_by_text("Spotlight: Street Ganger")).to_be_visible()
    expect(page.get_by_text("DISADV (Light)")).to_have_count(0)

    # 12. Open Rules drawer & enable optional Threat Pool
    page.get_by_role("button", name="Rules").click()
    dlg = page.locator(".q-dialog")
    expect(dlg.get_by_text("Shadowrun: Anarchy 2.0 — Combat & Rules Reference")).to_be_visible()
    dlg.get_by_text("Shared Storytelling Threat Pool (p. 127)").click()
    dlg.get_by_role("button", name="Close").click()
    expect(page.get_by_text("Threat", exact=True)).to_be_visible()

    # 13. Reload encounter directly into Play Mode (strip ?mode=setup) to confirm full DB persistence & zero JS errors
    page.wait_for_timeout(600)
    play_url = page.url.split("?")[0]
    page.goto(play_url)
    expect(page.get_by_text("Turn 1")).to_be_visible()
    expect(page.get_by_text("Spotlight: Street Ganger")).to_be_visible()
    expect(page.get_by_text("Threat", exact=True)).to_be_visible()
    assert js_errors == [], f"Unexpected browser JS errors: {js_errors}"


def test_sra2_example_adventure_pack_import_and_gallery(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    """Import examples/Tacoma_Docks_Extraction.sra2.adventure.json via UI and optionally capture gallery PNGs."""
    page = authed_page
    base = e2e_server["base_url"]
    pack_path = Path(__file__).resolve().parents[2] / "examples" / "Tacoma_Docks_Extraction.sra2.adventure.json"

    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(f"{base}/combat")
    page.get_by_role("button", name="Import", exact=True).click()
    dlg = page.locator(".q-dialog")
    expect(dlg.get_by_text("Import Encounter / Adventure Pack")).to_be_visible()
    dlg.locator("input[type='file']").set_input_files(str(pack_path))
    expect(page.get_by_text("Pier 47 Warehouse — Matrix & Wetwork Extraction").first).to_be_visible(timeout=10000)

    page.get_by_link("Pier 47 Warehouse — Matrix & Wetwork Extraction").first.click() if hasattr(page, "get_by_link") else page.get_by_role("link", name="Pier 47 Warehouse — Matrix & Wetwork Extraction").first.click()
    expect(page.get_by_text("Turn 1")).to_be_visible()
    expect(page.get_by_text("Spotlight: Wild Jane")).to_be_visible()
    expect(page.get_by_text("Wound Disadv: Lightning, Dock Guard")).to_be_visible()
    expect(page.get_by_text("Defend Only", exact=True)).to_be_visible()
    expect(page.get_by_text("Morale!", exact=True)).to_be_visible()

    if os.environ.get("CAPTURE_GALLERY_SCREENSHOTS") == "1":
        page.wait_for_timeout(450)
        page.screenshot(path="docs/images/sra2_combat_play.png", full_page=False)
        page.get_by_role("button", name="Rules").click()
        expect(page.get_by_text("Shadowrun: Anarchy 2.0 — Combat & Rules Reference")).to_be_visible()
        page.wait_for_timeout(350)
        page.screenshot(path="docs/images/sra2_combat_rules_drawer.png", full_page=False)
        page.locator(".q-dialog").get_by_role("button", name="Close").click()
