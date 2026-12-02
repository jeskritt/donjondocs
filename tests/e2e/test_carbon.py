"""Playwright E2E tests for Carbon 2185 (OGL 1.0a Core + Cities Sourcebook v1.1 + Interlinked)."""

from __future__ import annotations

import re
from pathlib import Path

from playwright.sync_api import Page, expect

from tests.e2e.helpers import (
    active_dialog,
    fill_field,
    icon_button,
    select_quasar_option,
    sheet_card,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SORA_EXAMPLE_JSON = REPO_ROOT / "examples" / "Sora Vance (Carbon 2185).json"


def test_carbon_2185_full_sheet_flow(
    authed_page: Page, e2e_server: dict[str, str]
) -> None:
    """Create a Carbon 2185 Hacker and verify Carbon-specific mechanics end to end:
    1. /sheet/new card -> Origin label, Hacker class, TEC & PEO abilities, 3 named saves
       (Fortitude / Reflex / Mind), 27 Carbon skills, Wonlongs (₩) currency.
    2. Armor (Concealable Ballistic Vest DR 2) + Helmet (Light Helmet +1 AC) -> AC 14, DR 2.
    3. Augmentations tab & Blood Toxicity: installing Tungsten Armored Bodyform (Tier 1,
       Tox 1, stacking DR +1) -> Blood Tox 1 / 2 and DR 3; installing Runners (Tier 2, Tox 2)
       -> Blood Tox 3 / 2 with Poisoned warning badge.
    4. Hacking tab -> Botnets resource (TEC, Botnet Uses: 5 / 5) + Hack Mech Exploit.
    5. Description card -> Street Influence, Corporate Influence, Vice, Careers.
    6. Persistence across reload and '/characters' badge.
    """
    base = e2e_server["base_url"]
    authed_page.goto(f"{base}/sheet/new")
    expect(authed_page.get_by_text("Select Game System")).to_be_visible()

    authed_page.locator(".q-card", has_text="Carbon 2185").first.click()

    dlg = active_dialog(authed_page)
    expect(dlg.get_by_text("New CARBON 2185 Character")).to_be_visible()
    expect(dlg.locator(".q-field__label", has_text=re.compile(r"^Origin$"))).to_be_visible()

    fill_field(dlg, "Name", "Kaelen R.")
    fill_field(dlg, "Origin", "Gutter Punk")
    select_quasar_option(authed_page, dlg, "Class", "Hacker")
    dlg.get_by_role("button", name="Create").click()

    expect(authed_page).to_have_url(re.compile(r"/character/[0-9a-f-]+"))
    expect(authed_page.get_by_text("Kaelen R.").first).to_be_visible()

    # --- 1. Abilities (TEC & PEO) and 3 named saves (Fortitude, Reflex, Mind) ---
    ab_card = sheet_card(authed_page, "Abilities & Saves")
    expect(ab_card.get_by_text("TEC", exact=True).first).to_be_visible()
    expect(ab_card.get_by_text("PEO", exact=True).first).to_be_visible()
    expect(ab_card.get_by_text("Fortitude", exact=True)).to_be_visible()
    expect(ab_card.get_by_text("Reflex", exact=True)).to_be_visible()
    expect(ab_card.get_by_text("Mind", exact=True)).to_be_visible()

    # Skills: 27 Carbon skills
    skills_card = sheet_card(authed_page, "Skills")
    expect(skills_card.get_by_text("Hacking", exact=True).first).to_be_visible()
    expect(skills_card.get_by_text("Robotics", exact=True).first).to_be_visible()
    expect(skills_card.get_by_text("Bureaucracy", exact=True).first).to_be_visible()

    # Defenses: DR (Ballistic) & Blood Toxicity
    def_card = sheet_card(authed_page, "Defenses")
    expect(def_card.get_by_text("DR (Ballistic)")).to_be_visible()
    expect(def_card.get_by_text("Blood Toxicity")).to_be_visible()

    # --- 2. Equipment: Wonlongs (₩), Armor DR + Helmet, Augmentations & Blood Tox ---
    eq_card = sheet_card(authed_page, "Equipment")
    expect(eq_card.get_by_text("Blood Tox 0 / 2")).to_be_visible()
    expect(eq_card.get_by_text("Attuned")).to_be_hidden()

    eq_card.get_by_role("tab", name="Currency", exact=True).click()
    expect(eq_card.get_by_text("₩", exact=True)).to_be_visible()

    # Equip Concealable Ballistic Vest (DR 2) + Light Helmet (+1 AC)
    eq_card.get_by_role("tab", name="Armor", exact=True).click()
    a_panel = eq_card.locator(".q-tab-panel", has_text="No armor carried.").first
    expect(a_panel).to_be_visible()
    a_panel.get_by_role("button", name="Add from Library").click()
    a_dlg = active_dialog(authed_page)
    select_quasar_option(authed_page, a_dlg, "Choose armor", "Concealable Ballistic Vest", filterable=True)
    a_dlg.get_by_role("button", name="Add").click()
    expect(a_dlg).to_be_hidden()

    a_panel = eq_card.locator(".q-tab-panel", has_text="Concealable Ballistic Vest").first
    expect(a_panel.get_by_text("Helmet?", exact=True)).to_be_visible()
    a_panel.locator("div.row", has_text="Concealable Ballistic Vest").first.locator(".q-checkbox").first.click()
    expect(def_card.get_by_text("DR: 2 (Concealable Ballistic Vest)")).to_be_visible()

    # Add Light Helmet (+1 AC) and equip it
    a_panel.get_by_role("button", name="Add from Library").click()
    h_dlg = active_dialog(authed_page)
    select_quasar_option(authed_page, h_dlg, "Choose armor", "Light Helmet", filterable=True)
    h_dlg.get_by_role("button", name="Add").click()
    expect(h_dlg).to_be_hidden()
    a_panel = eq_card.locator(".q-tab-panel", has_text="Light Helmet").first
    a_panel.locator("div.row", has_text="Light Helmet").first.locator(".q-checkbox").first.click()
    expect(def_card.get_by_text("13 base + 0 DEX + 1 helmet")).to_be_visible()

    # Open Augmentations tab -> install Tungsten Armored Bodyform (DR +1 stacks, Tox 1)
    eq_card.get_by_role("tab", name="Augmentations", exact=True).click()
    u_panel = eq_card.locator(".q-tab-panel", has_text="No cybernetic augmentations installed.").first
    expect(u_panel).to_be_visible()
    u_panel.get_by_role("button", name="Add Augmentation from Library").click()

    u_dlg = active_dialog(authed_page)
    select_quasar_option(authed_page, u_dlg, "Filter by Tier", "Tier 1")
    select_quasar_option(authed_page, u_dlg, "Choose augmentation", "Tungsten Armored Bodyform", filterable=True)
    u_dlg.get_by_role("button", name="Add").click()
    expect(u_dlg).to_be_hidden()

    expect(eq_card.get_by_text("Blood Tox 1 / 2")).to_be_visible()
    expect(def_card.get_by_text("DR: 3 (Concealable Ballistic Vest + Tungsten Armored Bodyform)")).to_be_visible()

    # Install Tier 2 Runners (Tox 2 -> total Tox 3 / 2 -> Poisoned!)
    # and opt in to seeding it under Abilities -> Augmentation.
    u_panel = eq_card.locator(".q-tab-panel", has_text="Tungsten Armored Bodyform").first
    u_panel.get_by_role("button", name="Add Augmentation from Library").click()
    u_dlg2 = active_dialog(authed_page)
    select_quasar_option(authed_page, u_dlg2, "Filter by Tier", "Tier 2")
    select_quasar_option(authed_page, u_dlg2, "Choose augmentation", "Runners", filterable=True)
    aug_ab_box = u_dlg2.locator(".q-checkbox", has_text="Also add to Abilities (Augmentation)").first
    expect(aug_ab_box).to_be_visible()
    expect(aug_ab_box).to_have_attribute("aria-checked", "false")
    aug_ab_box.click()
    u_dlg2.get_by_role("button", name="Add").click()
    expect(u_dlg2).to_be_hidden()

    expect(eq_card.get_by_text("Blood Tox 3 / 2")).to_be_visible()
    expect(eq_card.get_by_text("Poisoned", exact=True)).to_be_visible()

    # --- 3. Abilities (seeded Augmentation), Hacking (Botnets + Exploit) & Description ---
    feat_card = sheet_card(authed_page, "Abilities, Hacking & Features")
    feat_card.get_by_role("tab", name="Augmentation", exact=True).click()
    expect(feat_card.locator(".q-expansion-item", has_text="Runners").first).to_be_visible()
    feat_card.get_by_role("tab", name="Hacking", exact=True).click()
    h_panel = feat_card.locator(".q-tab-panel", has_text="Add Hacking Resource").first
    expect(h_panel).to_be_visible()
    h_panel.get_by_role("button", name="Add Hacking Resource").click()

    hr_dlg = active_dialog(authed_page)
    fill_field(hr_dlg, "Botnet Uses (single number, e.g. 5)", "5")
    hr_dlg.get_by_role("button", name="Add").click()
    expect(hr_dlg).to_be_hidden()

    expect(feat_card.get_by_text("Botnets (Spell Points)")).to_be_visible()

    feat_card.get_by_role("button", name="Add Exploit", exact=True).click()
    ex_dlg = active_dialog(authed_page)
    select_quasar_option(
        authed_page,
        ex_dlg,
        "Pick from Library (optional)",
        "Hack Mech (Lvl 1 · Exploit)",
        filterable=True,
    )
    ex_dlg.get_by_role("button", name="Add").click()
    expect(ex_dlg).to_be_hidden()
    expect(feat_card.get_by_text("Hack Mech", exact=True)).to_be_visible()

    # Description card: set Street/Corporate Influence & Vice
    desc_card = sheet_card(authed_page, "Description")
    icon_button(desc_card, "edit").click()
    fill_field(desc_card, "Street Influence (0-20)", "5")
    fill_field(desc_card, "Corporate Influence (0-20)", "1")
    fill_field(desc_card, "Vice", "Synth-Coffee")
    fill_field(desc_card, "Careers (e.g. Criminal 3 yrs, Technician 2 yrs)", "Technician (2 yrs)")
    desc_card.get_by_role("button", name="Save").click()

    expect(desc_card.get_by_text("5 / 20", exact=True)).to_be_visible()
    expect(desc_card.get_by_text("Synth-Coffee", exact=True)).to_be_visible()

    # --- 4. Reload persistence & /characters badge ---
    authed_page.reload()
    expect(authed_page.get_by_text("Kaelen R.").first).to_be_visible()
    expect(sheet_card(authed_page, "Equipment").get_by_text("Blood Tox 3 / 2")).to_be_visible()

    authed_page.goto(f"{base}/characters")
    row = authed_page.locator("tr", has_text="Kaelen R.").first
    expect(row).to_be_visible()
    expect(row.get_by_text("Carbon 2185")).to_be_visible()


def test_import_carbon_level5_example_character(
    authed_page: Page, e2e_server: dict[str, str]
) -> None:
    """Import examples/Sora Vance (Carbon 2185).json via /characters and verify
    the Level 5 Hacker (Robomancer) sheet renders sticky top bar DR, TEC/PEO & 3 saves,
    Blood Tox 4 / 4, linked Yamamoto Hoverbike Stat Block jump, Botnets, and Influence/Vice.
    """
    base = e2e_server["base_url"]
    authed_page.goto(f"{base}/characters")
    expect(authed_page.get_by_text("My Characters")).to_be_visible()

    authed_page.get_by_role("button", name="Import", exact=True).click()
    imp_dlg = active_dialog(authed_page)
    imp_dlg.locator("input[type='file']").set_input_files(str(SORA_EXAMPLE_JSON))
    expect(imp_dlg).to_be_hidden()

    table = authed_page.locator("table").first
    expect(table.get_by_text("Sora Vance").first).to_be_visible()
    table.locator("tbody tr", has_text="Sora Vance").first.click()

    expect(authed_page).to_have_url(re.compile(r"/character/[0-9a-f-]+"))
    expect(authed_page.get_by_text("Sora Vance").first).to_be_visible()

    # Sticky top bar includes DR right after AC and before INIT (AC 17, DR 3).
    top_bar = authed_page.locator("div.sticky").first
    chip_labels = [t.strip() for t in top_bar.locator(".text-xs.text-gray-400").all_text_contents()]
    assert chip_labels == ["HP", "AC", "DR", "INIT", "SPEED", "PROF"], chip_labels
    expect(top_bar.locator(".items-center", has_text="AC").get_by_text("17", exact=True)).to_be_visible()
    expect(top_bar.locator(".items-center", has_text="DR").get_by_text("3", exact=True)).to_be_visible()

    # Abilities & 3 named saves
    ab_card = sheet_card(authed_page, "Abilities & Saves")
    expect(ab_card.get_by_text("TEC", exact=True).first).to_be_visible()
    expect(ab_card.get_by_text("PEO", exact=True).first).to_be_visible()
    expect(ab_card.get_by_text("Fortitude", exact=True)).to_be_visible()
    expect(ab_card.get_by_text("Reflex", exact=True)).to_be_visible()
    expect(ab_card.get_by_text("Mind", exact=True)).to_be_visible()

    # Equipment: Blood Tox 4 / 4 & Augmentations tab & linked Hoverbike Stat Block jump
    eq_card = sheet_card(authed_page, "Equipment")
    expect(eq_card.get_by_text("Blood Tox 4 / 4")).to_be_visible()
    eq_card.get_by_role("tab", name="Augmentations", exact=True).click()
    expect(eq_card.get_by_text("Tungsten Armored Bodyform", exact=True)).to_be_visible()
    expect(eq_card.get_by_text("Runners", exact=True)).to_be_visible()

    eq_card.get_by_role("tab", name="Items", exact=True).click()
    expect(eq_card.get_by_text("Yamamoto VX Ronin Hoverbike", exact=True)).to_be_visible()
    eq_card.get_by_role("button", name="Stat Block").first.click()
    expect(authed_page.get_by_text("Speed 120 MPH (1050 ft/rd)", exact=True)).to_be_visible()
    expect(authed_page.get_by_text("Sparky (Canine Mech)").first).to_be_visible()

    # Return to Character tab: Hacking Botnets & Description Influence/Vice
    authed_page.get_by_role("tab", name="Character", exact=True).click()
    expect(authed_page.locator(".q-transition--slide-left-leave-active")).to_have_count(0)
    feat_card = sheet_card(authed_page, "Abilities, Hacking & Features")
    feat_card.get_by_role("tab", name="Hacking", exact=True).click()
    expect(feat_card.get_by_text("Botnets (Spell Points)")).to_be_visible()
    expect(feat_card.get_by_text("Overcrowded HUD", exact=True)).to_be_visible()

    desc_card = sheet_card(authed_page, "Description")
    expect(desc_card.get_by_text("6 / 20", exact=True)).to_be_visible()
    expect(desc_card.get_by_text("Arcade Stim-Sims", exact=True)).to_be_visible()
