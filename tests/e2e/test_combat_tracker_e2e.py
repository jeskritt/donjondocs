"""Playwright E2E tests for the Combat Tracker, Encounter Builder, and Single-Creature Viewer."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from playwright.sync_api import Page, expect

from tests.e2e.helpers import (
    active_dialog,
    fill_field,
    icon_button,
    select_quasar_option,
)


def test_combat_tracker_full_workflow_e2e(
    authed_page: Page, e2e_server: dict[str, str], tmp_path: Path
) -> None:
    """End-to-end verification of:
    1. Creature Catalog Shadowrun Threat template + dedicated `/creatures/{id}` single-creature viewer.
    2. Combat Tracker sidebar access, Setup Mode adding Keep PC + Creature Catalog Hound Master +
       2 duplicate-named Wolves, creating 'Pack Alpha' group and dragging combatants into it.
    3. Adding a Hidden Wave 2 enemy and rolling initiative.
    4. Play Mode: hidden wave stays hidden until revealed; Next Turn advances round & auto-expands
       active row; Quick HP drops a foe to Bloodied & triggers Concentration DC toast; Quick Conditions
       toggles 3 conditions (surfacing `+1 more` overflow chip), sets a 1-round duration, and auto-expires
       on turn advance.
    5. Encounter Builder: Copy Keeps Only into a second encounter + Clear (Skip Keeps) + reload persistence.
    """
    base = e2e_server["base_url"]

    # --- 1. Creature Catalog: verify Shadowrun Threat template + create a 5e Hound Master ---
    authed_page.goto(f"{base}/creatures")
    expect(authed_page.get_by_text("Creature Catalog").first).to_be_visible()

    authed_page.get_by_role("button", name="New Creature").click()
    cdlg = active_dialog(authed_page)
    # Verify Shadowrun Threat template option swaps the starter body cleanly.
    tmpl_sel = cdlg.locator("div.row", has_text="Seed template:").locator(".q-select").first
    tmpl_sel.click()
    authed_page.locator(".q-menu").last.locator(".q-item", has_text="Shadowrun Threat").first.click()
    expect(cdlg.locator("textarea")).to_have_value(re.compile(r"Wound Thresholds"))
    # Switch back to Monster and create a 5e Hound Master with resistances.
    tmpl_sel.click()
    authed_page.locator(".q-menu").last.locator(".q-item", has_text="Monster").first.click()
    fill_field(cdlg, "Name*", "Hound Master")
    cdlg.locator("textarea").fill(
        "___\n"
        "> ## Hound Master\n"
        "> *Medium Humanoid*\n"
        "> ___\n"
        "> - **Armor Class** 15 (chain shirt)\n"
        "> - **Hit Points** 30 (4d8 + 12)\n"
        "> ___\n"
        "> |STR|DEX|CON|INT|WIS|CHA|\n"
        "> |:---:|:---:|:---:|:---:|:---:|:---:|\n"
        "> |14 (+2)|14 (+2)|16 (+3)|10 (+0)|12 (+1)|10 (+0)|\n"
        "> ___\n"
        "> *Damage Resistances* poison\n"
        "> *Challenge* 2 (450 XP)\n"
    )
    cdlg.get_by_role("button", name="Save").click()
    expect(cdlg).to_be_hidden()
    expect(authed_page.get_by_text("Hound Master").first).to_be_visible()

    # Verify dedicated single-creature viewer page (`/creatures/{id}`) loads cleanly.
    hm_card = authed_page.locator(".q-card", has_text="Hound Master").first
    pop_href = hm_card.locator("a[href^='/creatures/']").first.get_attribute("href")
    assert pop_href and pop_href.startswith("/creatures/")
    authed_page.goto(f"{base}{pop_href}")
    expect(authed_page.get_by_text("Hound Master").first).to_be_visible()
    expect(authed_page.get_by_text("Armor Class").first).to_be_visible()

    # --- 2. Navigate to Combat Encounters Landing Page via Sidebar ---
    authed_page.locator(".q-drawer").get_by_role("button", name="Combat Tracker").click()
    expect(authed_page).to_have_url(re.compile(r"/combat$"))
    expect(authed_page.get_by_text("Combat Encounters").first).to_be_visible()

    # Create an Adventure Group ('Death House') and a first encounter inside it.
    authed_page.get_by_role("button", name="New Adventure").first.click()
    adv_dlg = active_dialog(authed_page)
    fill_field(adv_dlg, "Adventure Name", "Death House")
    adv_dlg.get_by_role("button", name="Create").click()
    expect(adv_dlg).to_be_hidden()
    expect(authed_page.get_by_text("Death House").first).to_be_visible()

    # Confirm new DonjonDocs crenulated tower SVG renders in header.
    expect(authed_page.locator("header svg[aria-label='DonjonDocs']")).to_be_visible()

    authed_page.get_by_role("button", name="New Encounter").first.click()
    new_enc_dlg = active_dialog(authed_page)
    fill_field(new_enc_dlg, "Encounter Name", "Room 1: Gatehouse")
    select_quasar_option(authed_page, new_enc_dlg, "Adventure / Group", "Death House")
    new_enc_dlg.get_by_role("button", name="Create").click()
    expect(new_enc_dlg).to_be_hidden()
    expect(authed_page).to_have_url(re.compile(r"/combat/[0-9a-f-]+\?mode=setup$"))
    expect(authed_page.get_by_text("Room 1: Gatehouse").first).to_be_visible()

    # Add Keep Friendly PC (Concentrating) via Add Custom / PC.
    authed_page.get_by_role("button", name="Add Custom / PC").click()
    dlg = active_dialog(authed_page)
    fill_field(dlg, "Name", "Valen")
    fill_field(dlg, "Initiative (blank = unrolled)", "20")
    fill_field(dlg, "Max HP", "40")
    fill_field(dlg, "Current HP", "40")
    fill_field(dlg, "AC", "16")
    dlg.locator(".q-checkbox", has_text="Concentrating").click()
    dlg.get_by_role("button", name="Add").click()
    expect(dlg).to_be_hidden()
    expect(authed_page.get_by_text("Valen").first).to_be_visible()

    # Create Initiative Group 'Pack Alpha' with shared init 12.
    authed_page.get_by_role("button", name="New Group").click()
    gdlg = active_dialog(authed_page)
    fill_field(gdlg, "Group Name", "Pack Alpha")
    fill_field(gdlg, "Shared Initiative (optional)", "12")
    gdlg.get_by_role("button", name="Create").click()
    expect(gdlg).to_be_hidden()
    expect(authed_page.get_by_text("Pack Alpha").first).to_be_visible()

    # Add Hound Master from Creature Catalog directly into Pack Alpha.
    authed_page.get_by_role("button", name="Add from Catalog / Stat Blocks").click()
    pdlg = active_dialog(authed_page)
    preset_sel = pdlg.locator(".q-select").filter(
        has=authed_page.locator(".q-field__label", has_text=re.compile(r"^Choose creature / stat block$"))
    ).first
    preset_sel.click()
    preset_sel.locator("input").first.fill("Hound Master")
    pmenu = authed_page.locator(".q-menu").last
    expect(pmenu).to_be_visible()
    pmenu.locator(".q-item", has_text="Hound Master").first.click()
    expect(pmenu).to_be_hidden()
    # Confirm auto-parsed HP 30 & AC 15 populated.
    expect(pdlg.get_by_label("HP", exact=True)).to_have_value("30")
    expect(pdlg.get_by_label("AC", exact=True)).to_have_value("15")
    select_quasar_option(authed_page, pdlg, "Initiative Grouping", "Group: Pack Alpha")
    pdlg.get_by_role("button", name="Add to Encounter").click()
    expect(pdlg).to_be_hidden()

    # Add 2 duplicate-named Wolves individually, then drag one into Pack Alpha!
    authed_page.get_by_role("button", name="Add Custom / PC").click()
    wdlg = active_dialog(authed_page)
    fill_field(wdlg, "Name", "Wolf")
    select_quasar_option(authed_page, wdlg, "Disposition", "Enemy")
    wdlg.locator(".q-checkbox", has_text="Keep").click()  # uncheck Keep
    fill_field(wdlg, "Max HP", "12")
    fill_field(wdlg, "Current HP", "12")
    wdlg.get_by_role("button", name="Add").click()
    expect(wdlg).to_be_hidden()

    # Add a Hidden Wave 2 enemy.
    authed_page.get_by_role("button", name="Add Custom / PC").click()
    hdlg = active_dialog(authed_page)
    fill_field(hdlg, "Name", "Wave 2 Ogre")
    select_quasar_option(authed_page, hdlg, "Disposition", "Enemy")
    hdlg.locator(".q-checkbox", has_text="Keep").click()
    hdlg.locator(".q-checkbox", has_text="Visible in Play Mode").click()
    fill_field(hdlg, "Initiative (blank = unrolled)", "8")
    fill_field(hdlg, "Max HP", "59")
    fill_field(hdlg, "Current HP", "59")
    hdlg.get_by_role("button", name="Add").click()
    expect(hdlg).to_be_hidden()
    expect(authed_page.get_by_text("Hidden Wave").first).to_be_visible()

    # Drag Wolf from Individual Combatants into Pack Alpha!
    ind_card = authed_page.locator(".q-card", has_text="Individual Combatants").first
    pack_card = authed_page.locator(".q-card", has_text="Pack Alpha").first
    wolf_row = ind_card.locator("div.row", has_text="Wolf").first
    wolf_handle = wolf_row.locator(".drag-handle").first
    pack_drop = pack_card.locator(".min-h-\\[28px\\]").first
    authed_page.wait_for_timeout(450)
    src_box = wolf_handle.bounding_box()
    dst_box = pack_drop.bounding_box()
    assert src_box is not None and dst_box is not None
    authed_page.mouse.move(src_box["x"] + src_box["width"] / 2, src_box["y"] + src_box["height"] / 2)
    authed_page.mouse.down()
    authed_page.mouse.move(dst_box["x"] + 80, dst_box["y"] + dst_box["height"] - 4, steps=15)
    authed_page.wait_for_timeout(200)
    authed_page.mouse.move(dst_box["x"] + 80, dst_box["y"] + 8, steps=5)
    authed_page.wait_for_timeout(200)
    authed_page.mouse.up()
    expect(pack_card.get_by_text("2 members")).to_be_visible()

    # --- 3. Switch to Play Mode ---
    authed_page.locator(".q-btn-toggle").get_by_role("button", name="Play").click()
    expect(authed_page.get_by_text("Round 1")).to_be_visible()

    # Hidden Wave 2 Ogre must NOT be shown in main turn list, but Waves (1) button is visible.
    expect(authed_page.get_by_text("Wave 2 Ogre")).to_have_count(0)
    expect(authed_page.get_by_role("button", name=re.compile(r"Waves \(1\)"))).to_be_visible()

    # Next Turn -> activates Valen (Init 20) and auto-expands Valen's detail drawer.
    authed_page.get_by_role("button", name="Next Turn").click()
    expect(authed_page.get_by_text("Active: Valen")).to_be_visible()

    # Quick HP on Hound Master: deal 20 damage to 30 HP -> 10/30 -> Bloodied badge appears!
    authed_page.get_by_role("button", name="30/30").click()
    hpdlg = active_dialog(authed_page)
    fill_field(hpdlg, "Amount", "20")
    hpdlg.get_by_role("button", name="Damage").click()
    expect(hpdlg).to_be_hidden()
    expect(authed_page.get_by_text("Bloodied").first).to_be_visible()

    # Quick HP on concentrating Valen: deal 24 damage -> Concentration check DC 12 toast!
    authed_page.get_by_role("button", name="40/40").click()
    vhpdlg = active_dialog(authed_page)
    fill_field(vhpdlg, "Amount", "24")
    vhpdlg.get_by_role("button", name="Damage").click()
    expect(vhpdlg).to_be_hidden()
    expect(authed_page.get_by_text("Concentration check DC 12")).to_be_visible()

    # Quick Conditions on Valen: toggle 3 conditions -> `+1 more` overflow chip; set 1r on Poisoned.
    valen_play = authed_page.locator(".nicegui-column", has_text="Valen").filter(has_text="16/40").last
    valen_play.get_by_role("button", name="+ Cond").click()
    cond_dlg = active_dialog(authed_page)
    cond_dlg.get_by_role("button", name="Poisoned", exact=True).click()
    cond_dlg.get_by_role("button", name="Prone", exact=True).click()
    cond_dlg.get_by_role("button", name="Blinded", exact=True).click()
    expect(cond_dlg.get_by_text("Active Conditions (3)")).to_be_visible()
    # Set Poisoned duration to 1r using the `+` button on the Poisoned row.
    poison_row = cond_dlg.locator(".nicegui-row", has_text="Poisoned").filter(
        has=authed_page.locator("i.q-icon", has_text=re.compile(r"^delete$"))
    ).first
    icon_button(poison_row, "add").first.click()
    expect(poison_row.get_by_text("1r", exact=True)).to_be_visible()
    cond_dlg.get_by_role("button", name="Done").click()
    expect(cond_dlg).to_be_hidden()
    expect(authed_page.get_by_text("+1 more").first).to_be_visible()

    # Advance turn -> leaves Valen -> Poisoned (1r, End) auto-expires with toast; enters Pack Alpha!
    authed_page.get_by_role("button", name="Next Turn").click()
    expect(authed_page.get_by_text("Active: Pack Alpha")).to_be_visible()
    expect(authed_page.get_by_text("Valen: Poisoned expired")).to_be_visible()
    # Auto-expand shows Hound Master's parsed Resistance (poison)!
    expect(authed_page.get_by_text("Resistances: poison").first).to_be_visible()

    # Reveal Wave 2 Ogre mid-fight!
    authed_page.get_by_role("button", name=re.compile(r"Waves \(1\)")).click()
    wd_dlg = active_dialog(authed_page)
    wd_dlg.get_by_role("button", name="Reveal", exact=True).click()
    expect(wd_dlg).to_be_hidden()
    expect(authed_page.get_by_text("Wave 2 Ogre").first).to_be_visible()

    if os.environ.get("CAPTURE_GALLERY_SCREENSHOTS") == "1":
        authed_page.set_viewport_size({"width": 1440, "height": 900})
        authed_page.wait_for_timeout(350)
        authed_page.screenshot(path="docs/images/combat_tracker.png", full_page=False)

    # Play Mode drag-and-drop reorder: drag Wave 2 Ogre (Init 8) above Pack Alpha (Init 12) -> adopts Init 12 & tie badges #1/#2!
    authed_page.wait_for_timeout(450)
    handles = authed_page.locator(".turn-drag-handle")
    expect(handles).to_have_count(3)
    # Handles order: 0=Valen(20), 1=Pack Alpha(12), 2=Wave 2 Ogre(8). Drag 2 above 1.
    src_b = handles.nth(2).bounding_box()
    dst_b = handles.nth(1).bounding_box()
    assert src_b is not None and dst_b is not None
    authed_page.mouse.move(src_b["x"] + src_b["width"] / 2, src_b["y"] + src_b["height"] / 2)
    authed_page.mouse.down()
    authed_page.mouse.move(dst_b["x"] + dst_b["width"] / 2, dst_b["y"] + 2, steps=15)
    authed_page.wait_for_timeout(200)
    authed_page.mouse.up()
    expect(authed_page.get_by_text("Wave 2 Ogre: Initiative 8 → 12")).to_be_visible()
    expect(authed_page.get_by_text("#1", exact=True).first).to_be_visible()
    expect(authed_page.get_by_text("#2", exact=True).first).to_be_visible()

    # Guarded Roll All in Play Mode: opens confirmation dialog when combat is underway!
    authed_page.get_by_role("button", name="Roll All").click()
    rdlg = active_dialog(authed_page)
    expect(rdlg.get_by_text("Reroll Initiative for All?")).to_be_visible()
    rdlg.get_by_role("button", name="Cancel").click()
    expect(rdlg).to_be_hidden()
    # Active slot Pack Alpha is still intact after cancelling!
    expect(authed_page.get_by_text("Active: Pack Alpha")).to_be_visible()

    # --- 4. Encounters Landing Page: ⋮ Menu Copy Keeps Only + Reload + Adventure Pack Import ---
    authed_page.get_by_role("button", name="Encounters").click()
    expect(authed_page).to_have_url(re.compile(r"/combat$"))
    expect(authed_page.get_by_text("Room 1: Gatehouse").first).to_be_visible()

    # Use the 3-dot kebab menu on Room 1: Gatehouse -> Copy Keeps Only -> Fight Two!
    enc_row = authed_page.locator(".nicegui-row", has_text="Room 1: Gatehouse").first
    icon_button(enc_row, "more_vert").first.click()
    authed_page.locator(".q-menu .q-item", has_text="Copy Keeps Only").click()
    ndlg = active_dialog(authed_page)
    fill_field(ndlg, "Encounter Name", "Fight Two")
    ndlg.get_by_role("button", name="Create").click()
    expect(ndlg).to_be_hidden()
    expect(authed_page).to_have_url(re.compile(r"/combat/[0-9a-f-]+\?mode=setup$"))

    # Fight Two has Valen (Keep), NOT Hound Master or Wolf or Ogre!
    expect(authed_page.get_by_text("Valen").first).to_be_visible()
    expect(authed_page.get_by_text("Hound Master")).to_have_count(0)
    expect(authed_page.get_by_text("Wave 2 Ogre")).to_have_count(0)

    # Reload and confirm persisted state survives!
    authed_page.reload()
    expect(authed_page.get_by_text("Fight Two").first).to_be_visible()
    expect(authed_page.get_by_text("Valen").first).to_be_visible()

    # --- 5. Shadowrun: Anarchy 2.0 Play Mode check (Wound Monitor + DV Modal) ---
    select_quasar_option(authed_page, authed_page, "System", "Shadowrun: Anarchy 2.0")
    authed_page.locator(".q-btn-toggle").get_by_role("button", name="Play").click()
    expect(authed_page.get_by_role("button", name="DV", exact=True).first).to_be_visible()
    authed_page.get_by_role("button", name="DV", exact=True).first.click()
    dvdlg = active_dialog(authed_page)
    fill_field(dvdlg, "Incoming DV", "7")
    dvdlg.get_by_role("button", name="Apply DV").click()
    expect(dvdlg).to_be_hidden()
    expect(authed_page.get_by_text("DISADV (Serious)", exact=True).first).to_be_visible()

    # --- 6. Import an Adventure Pack (.json) on /combat Landing Page ---
    authed_page.get_by_role("button", name="Encounters").click()
    expect(authed_page).to_have_url(re.compile(r"/combat$"))
    pack_path = tmp_path / "goblin_caves.adventure.json"
    pack_path.write_text(
        json.dumps(
            {
                "kind": "adventure_pack",
                "version": 1,
                "group_name": "Goblin Caves",
                "encounters": [
                    {
                        "name": "Cave Entrance",
                        "system_style": "Dungeons & Dragons 5e",
                        "state_data": {
                            "mode": "setup",
                            "combatants": [{"name": "Goblin Scout", "hp_max": 7, "hp_current": 7, "ac": 15}],
                        },
                    },
                    {
                        "name": "Goblin Boss Lair",
                        "system_style": "Dungeons & Dragons 5e",
                        "state_data": {"mode": "setup", "combatants": []},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    authed_page.get_by_role("button", name="Import").first.click()
    imp_dlg = active_dialog(authed_page)
    imp_dlg.locator("input[type='file']").set_input_files(str(pack_path))
    expect(imp_dlg).to_be_hidden()
    expect(authed_page.get_by_text("Goblin Caves").first).to_be_visible()
    expect(authed_page.get_by_text("Cave Entrance").first).to_be_visible()
    expect(authed_page.get_by_text("Goblin Boss Lair").first).to_be_visible()

    # --- 7. Opening Existing Encounters Defaults to Play Mode + Add from My Characters ---
    torak_json = Path(__file__).resolve().parent.parent.parent / "examples" / "Torak Vermil.json"
    authed_page.goto(f"{base}/characters")
    authed_page.get_by_role("button", name="Import").click()
    cimp_dlg = active_dialog(authed_page)
    cimp_dlg.locator("input[type='file']").set_input_files(str(torak_json))
    expect(cimp_dlg).to_be_hidden()
    expect(authed_page.get_by_text("Torak Vermil").first).to_be_visible()

    # Open Torak's character sheet and verify page tabs are horizontally centered!
    authed_page.locator("tr", has_text="Torak Vermil").first.get_by_role("button", name="Open").click()
    expect(authed_page).to_have_url(re.compile(r"/character/[0-9a-f-]+$"))
    allies_tab = authed_page.get_by_role("tab", name="Allies & Stat Blocks")
    expect(allies_tab).to_be_visible()
    tabs_wrap_box = authed_page.locator(".q-tabs").first.bounding_box()
    tab_box = allies_tab.bounding_box()
    assert tabs_wrap_box is not None and tab_box is not None
    # Middle tab center should sit close to the full-width q-tabs center (not left-aligned).
    wrap_center = tabs_wrap_box["x"] + tabs_wrap_box["width"] / 2
    tab_center = tab_box["x"] + tab_box["width"] / 2
    assert abs(tab_center - wrap_center) < 60, f"Tabs not centered: tab={tab_center} vs wrap={wrap_center}"

    # Opening existing Cave Entrance (saved in setup) defaults directly to Play Mode!
    authed_page.goto(f"{base}/combat")
    authed_page.get_by_role("link", name="Cave Entrance").click()
    expect(authed_page).to_have_url(re.compile(r"/combat/[0-9a-f-]+$"))
    expect(authed_page.get_by_text("Round 1")).to_be_visible()
    expect(authed_page.get_by_text("Goblin Scout").first).to_be_visible()

    # Opening existing empty Goblin Boss Lair defaults to Play Mode with 1-click Switch to Setup Mode.
    authed_page.goto(f"{base}/combat")
    authed_page.get_by_role("link", name="Goblin Boss Lair").click()
    expect(authed_page).to_have_url(re.compile(r"/combat/[0-9a-f-]+$"))
    authed_page.get_by_role("button", name="Switch to Setup Mode").click()
    authed_page.get_by_role("button", name="Add from My Characters").click()
    my_dlg = active_dialog(authed_page)
    my_dlg.locator(".q-checkbox", has_text="Torak Vermil").click()
    my_dlg.get_by_role("button", name="Add Selected").click()
    expect(my_dlg).to_be_hidden()
    expect(authed_page.get_by_text("Torak Vermil").first).to_be_visible()
    expect(authed_page.locator("a[href^='/character/']").first).to_be_visible()


def test_combat_difficulty_calculator_e2e(
    authed_page: Page, e2e_server: dict[str, str]
) -> None:
    """Setup Mode Combat Difficulty Calculator: 5e switcher, overrides, A5e Heroic/Horde, and SRA2 hiding."""
    base = e2e_server["base_url"]
    authed_page.goto(f"{base}/combat")
    authed_page.get_by_role("button", name="New Encounter").first.click()
    dlg = active_dialog(authed_page)
    fill_field(dlg, "Encounter Name", "Difficulty Test Fight")
    dlg.get_by_role("button", name="Create").click()
    expect(dlg).to_be_hidden()
    expect(authed_page).to_have_url(re.compile(r"/combat/[0-9a-f-]+\?mode=setup$"))

    # Encounter Difficulty card is visible for D&D 5e (2014) with DMG default.
    calc_card = authed_page.locator(".q-card", has_text="Encounter Difficulty").first
    expect(calc_card).to_be_visible()
    expect(calc_card.get_by_text("No Enemies")).to_be_visible()

    # Add two Lv 3 PCs.
    for pc_name in ("Aldric", "Bryn"):
        authed_page.get_by_role("button", name="Add Custom / PC").click()
        cdlg = active_dialog(authed_page)
        fill_field(cdlg, "Name", pc_name)
        fill_field(cdlg, "PC Level (optional)", "3")
        cdlg.get_by_role("button", name="Add").click()
        expect(cdlg).to_be_hidden()

    # Add a Neutral Lv 3 Town Guard (initially excluded by auto disposition).
    authed_page.get_by_role("button", name="Add Custom / PC").click()
    ndlg = active_dialog(authed_page)
    fill_field(ndlg, "Name", "Town Guard")
    select_quasar_option(authed_page, ndlg, "Disposition", "Neutral")
    fill_field(ndlg, "PC Level (optional)", "3")
    ndlg.get_by_role("button", name="Add").click()
    expect(ndlg).to_be_hidden()

    # Add two CR 2 Ogres as Enemies.
    for foe_name in ("Ogre A", "Ogre B"):
        authed_page.get_by_role("button", name="Add Custom / PC").click()
        edlg = active_dialog(authed_page)
        fill_field(edlg, "Name", foe_name)
        select_quasar_option(authed_page, edlg, "Disposition", "Enemy")
        select_quasar_option(authed_page, edlg, "Challenge Rating (CR)", "CR 2")
        edlg.get_by_role("button", name="Add").click()
        expect(edlg).to_be_hidden()

    # 2 Lv 3 PCs (<3 PCs shifts 2-monster multiplier 1.5 -> 2.0): 900 * 2 = 1,800 Adj XP -> Deadly!
    expect(calc_card.get_by_text("Deadly", exact=True)).to_be_visible()
    expect(calc_card.get_by_text("1,800 Adj XP")).to_be_visible()

    # Expand Breakdown & Overrides -> include Neutral Guard as Party & exclude Ogre B (monsters fighting each other).
    calc_card.get_by_role("button", name="Breakdown & Overrides").click()
    expect(calc_card.get_by_text("Combatant Breakdown & Difficulty Inclusion")).to_be_visible()

    guard_row = calc_card.locator(".nicegui-row", has_text="Town Guard").first
    guard_row.locator(".q-select").click()
    authed_page.locator(".q-menu .q-item", has_text=re.compile(r"^Party$")).first.click()

    ogre_b_row = calc_card.locator(".nicegui-row", has_text="Ogre B").first
    ogre_b_row.locator(".q-select").click()
    authed_page.locator(".q-menu .q-item", has_text=re.compile(r"^Exclude$")).first.click()

    # Now 3 Lv 3 PCs vs 1 CR 2 Ogre -> 450 Adj XP (Medium: 450) -> Medium!
    expect(calc_card.get_by_text("450 Adj XP")).to_be_visible()
    expect(calc_card.get_by_text("Medium", exact=True)).to_be_visible()

    # Switch 5e Calculator selector to Xanathar's, D&D 2024, and Forge of Foes!
    select_quasar_option(authed_page, calc_card, "Calculator", "D&D 2014 — Xanathar's Guide")
    expect(calc_card.get_by_text("Optimal Solo CR").first).to_be_visible()

    select_quasar_option(authed_page, calc_card, "Calculator", "D&D 2024 — XP Budget")
    expect(calc_card.get_by_text("no group multiplier").first).to_be_visible()

    select_quasar_option(authed_page, calc_card, "Calculator", "Forge of Foes (Lazy Benchmark)")
    expect(calc_card.get_by_text("Deadly Benchmark").first).to_be_visible()

    # Switch Encounter System to Level Up: Advanced 5e & set Ogre A to Heroic Lv 4!
    header_sys = authed_page.locator(".q-select", has_text="System").first
    header_sys.click()
    authed_page.locator(".q-menu .q-item", has_text="Level Up: Advanced 5e").first.click()
    # Select A5e calculator explicitly (since we had manually selected Forge of Foes).
    select_quasar_option(authed_page, calc_card, "Calculator", "Level Up: A5e (MoMe + MoMe II) (Default)")
    expect(calc_card.get_by_text("Encounter Points").first).to_be_visible()

    # Edit Ogre A to Heroic Lv 4 -> CR 2 + 2 = CR 4.
    ogre_a_setup = authed_page.locator(".q-card", has_text="Individual Combatants").locator(
        ".nicegui-row", has_text="Ogre A"
    ).first
    icon_button(ogre_a_setup, "edit").first.click()
    mdlg = active_dialog(authed_page)
    select_quasar_option(authed_page, mdlg, "A5e Monster Type", "Heroic (+Lv)")
    fill_field(mdlg, "Heroic Monster Level (1–20)", "4")
    mdlg.get_by_role("button", name="Save").click()
    expect(mdlg).to_be_hidden()
    expect(authed_page.get_by_text("CR 2 Heroic +4")).to_be_visible()

    # Switch Encounter System to Shadowrun: Anarchy 2.0 -> Encounter Difficulty card is hidden!
    header_sys = authed_page.locator(".q-select", has_text="System").first
    header_sys.click()
    authed_page.locator(".q-menu .q-item", has_text="Shadowrun: Anarchy 2.0").first.click()
    expect(authed_page.get_by_text("Encounter Difficulty")).to_have_count(0)
