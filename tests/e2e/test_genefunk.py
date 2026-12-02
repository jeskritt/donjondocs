"""Playwright E2E tests for GeneFunk 2090 (OGL 1.0a Core + Shadows of Korea Part 5)."""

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
VEX_EXAMPLE_JSON = REPO_ROOT / "examples" / "Vex Takahashi (GeneFunk).json"


def test_genefunk_2090_full_sheet_flow(
    authed_page: Page, e2e_server: dict[str, str]
) -> None:
    """Create a GeneFunk 2090 Codehacker and verify every GeneFunk-specific feature:
    1. /sheet/new card -> Genome / Sub-Genome labels, Codehacker class, 20 custom skills, Satoshi (シ), 9 m speed.
    2. Defenses card: Damage Reduction (DR 0 -> 1 via DR Misc), Extra Senses ('None' -> 'Darkvision, Macrovision').
    3. Armor DR auto-derivation (Durile Outfit DR 2 -> total DR 3) + Upgrades tab ('Upgrades 0 / 8', no Attuned):
       installing Dermal Weave (Hexie) (DR 4) -> 'Upgrades 1 / 8' and non-stacking DR 4 + 1 = 5;
       installing Cosmetic Alteration -> 'Exempt' badge, counter remains 'Upgrades 1 / 8'.
    4. Features card: 'Hacking' tab label, Add Hacking Resource (Hacking type, L1 slots), Add Hack ('Mind Reader').
    5. Description card: Cadre & Mosaic Score (4 -> Well Off).
    6. Persistence across full page reload and '/characters' badge.
    """
    base = e2e_server["base_url"]
    authed_page.goto(f"{base}/sheet/new")
    expect(authed_page.get_by_text("Select Game System")).to_be_visible()

    authed_page.locator(".q-card", has_text="GeneFunk 2090").first.click()

    dlg = active_dialog(authed_page)
    expect(dlg.get_by_text("New GENEFUNK 2090 Character")).to_be_visible()
    expect(dlg.locator(".q-field__label", has_text=re.compile(r"^Genome$"))).to_be_visible()

    fill_field(dlg, "Name", "Sora K.")
    fill_field(dlg, "Genome", "Eucypher")
    select_quasar_option(authed_page, dlg, "Class", "Codehacker")
    dlg.get_by_role("button", name="Create").click()

    expect(authed_page).to_have_url(re.compile(r"/character/[0-9a-f-]+"))
    expect(authed_page.get_by_text("Sora K.").first).to_be_visible()

    # --- 1. Skills (20 GeneFunk skills) & Defenses initial state ---
    skills_card = sheet_card(authed_page, "Skills")
    expect(skills_card.get_by_text("Computers", exact=True).first).to_be_visible()
    expect(skills_card.get_by_text("Drive", exact=True).first).to_be_visible()
    expect(skills_card.get_by_text("Streetwise", exact=True).first).to_be_visible()

    def_card = sheet_card(authed_page, "Defenses")
    expect(def_card.get_by_text("Damage Reduction (DR)")).to_be_visible()
    expect(def_card.get_by_text("9 m")).to_be_visible()
    expect(def_card.get_by_text("Extra Senses:")).to_be_visible()
    # Initially no senses checked -> 'None' (both Conditions and Extra Senses display 'None')
    expect(def_card.get_by_text("None", exact=True)).to_have_count(2)

    # Edit Defenses: set DR Misc = 1 and check Darkvision & Macrovision
    icon_button(def_card, "edit").click()
    fill_field(def_card, "DR Misc", "1")
    def_card.locator(".q-checkbox", has_text="Darkvision").click()
    def_card.locator(".q-checkbox", has_text="Macrovision").click()
    def_card.get_by_role("button", name="Save").click()

    expect(def_card.get_by_text("Darkvision, Macrovision")).to_be_visible()
    expect(def_card.get_by_text("DR: 0 + 1 misc")).to_be_visible()

    # --- 2. Equipment: Satoshi currency, Armor DR, and Upgrades (cap 8, no Attuned) ---
    eq_card = sheet_card(authed_page, "Equipment")
    expect(eq_card.get_by_text("Upgrades 0 / 8")).to_be_visible()
    expect(eq_card.get_by_text("Attuned")).to_be_hidden()

    # Verify Satoshi (シ) currency on Currency tab
    eq_card.get_by_role("tab", name="Currency", exact=True).click()
    expect(eq_card.get_by_text("シ", exact=True)).to_be_visible()

    # Add Durile Outfit (DR 2) from Armor library and equip it -> DR = 2 + 1 = 3
    eq_card.get_by_role("tab", name="Armor", exact=True).click()
    a_panel = eq_card.locator(".q-tab-panel", has_text="No armor carried.").first
    expect(a_panel).to_be_visible()
    a_panel.get_by_role("button", name="Add from Library").click()
    a_dlg = active_dialog(authed_page)
    select_quasar_option(authed_page, a_dlg, "Choose armor", "Durile Outfit", filterable=True)
    a_dlg.get_by_role("button", name="Add").click()
    expect(a_dlg).to_be_hidden()

    a_panel = eq_card.locator(".q-tab-panel", has_text="Durile Outfit").first
    expect(a_panel.get_by_text("DR", exact=True)).to_be_visible()
    durile_row = a_panel.locator("div.row", has_text="Durile Outfit").first
    durile_row.locator(".q-checkbox").first.click()
    expect(def_card.get_by_text("DR: 2 (Durile Outfit) + 1 misc")).to_be_visible()

    # Open Upgrades tab -> add Dermal Weave (Hexie) (DR 4 Cybernetic) & Cosmetic Alteration (Exempt)
    eq_card.get_by_role("tab", name="Upgrades", exact=True).click()
    u_panel = eq_card.locator(".q-tab-panel", has_text="No bioware, cybernetic, or daemon upgrades").first
    expect(u_panel).to_be_visible()
    u_panel.get_by_role("button", name="Add Upgrade from Library").click()

    u_dlg = active_dialog(authed_page)
    select_quasar_option(authed_page, u_dlg, "Filter by Upgrade Type", "Cybernetic")
    select_quasar_option(authed_page, u_dlg, "Choose upgrade", "Dermal Weave (Hexie)", filterable=True)
    upg_ab_box = u_dlg.locator(".q-checkbox", has_text="Also add to Abilities (Upgrade)").first
    expect(upg_ab_box).to_be_visible()
    expect(upg_ab_box).to_have_attribute("aria-checked", "false")
    upg_ab_box.click()
    u_dlg.get_by_role("button", name="Add").click()
    expect(u_dlg).to_be_hidden()

    expect(eq_card.get_by_text("Upgrades 1 / 8")).to_be_visible()
    # Dermal Weave DR 4 overrides armor DR 2 (non-stacking) -> 4 + 1 misc = 5
    expect(def_card.get_by_text("DR: 4 (Dermal Weave (Hexie)) + 1 misc")).to_be_visible()

    # Add Cosmetic Alteration (does not count toward 8-upgrade cap)
    u_panel = eq_card.locator(".q-tab-panel", has_text="Dermal Weave (Hexie)").first
    u_panel.get_by_role("button", name="Add Upgrade from Library").click()
    u_dlg2 = active_dialog(authed_page)
    select_quasar_option(authed_page, u_dlg2, "Filter by Upgrade Type", "Bioware")
    select_quasar_option(authed_page, u_dlg2, "Choose upgrade", "Cosmetic Alteration", filterable=True)
    u_dlg2.get_by_role("button", name="Add").click()
    expect(u_dlg2).to_be_hidden()

    expect(eq_card.get_by_text("Cosmetic Alteration", exact=True)).to_be_visible()
    expect(eq_card.get_by_text("Exempt", exact=True)).to_be_visible()
    expect(eq_card.get_by_text("Upgrades 1 / 8")).to_be_visible()

    # --- 3. Character tab: Hacking & Description (Cadre + Mosaic Score) ---
    authed_page.get_by_role("tab", name="Character", exact=True).click()

    feat_card = sheet_card(authed_page, "Abilities, Hacking & Features")
    expect(feat_card).to_be_visible()
    feat_card.get_by_role("tab", name="Upgrade", exact=True).click()
    expect(feat_card.locator(".q-expansion-item", has_text="Dermal Weave (Hexie)").first).to_be_visible()
    feat_card.get_by_role("tab", name="Hacking", exact=True).click()

    h_panel = feat_card.locator(".q-tab-panel", has_text="Add Hacking Resource").first
    expect(h_panel).to_be_visible()
    h_panel.get_by_role("button", name="Add Hacking Resource").click()
    hr_dlg = active_dialog(authed_page)
    expect(hr_dlg.get_by_text("Add Hacking Resource")).to_be_visible()
    fill_field(hr_dlg, "Hack Slots L1–L5 (comma-separated, e.g. 2,0,0,0,0)", "2,0,0,0,0")
    hr_dlg.get_by_role("button", name="Add").click()
    expect(hr_dlg).to_be_hidden()

    expect(feat_card.get_by_text("Hacking (Hacking)")).to_be_visible()

    feat_card.get_by_role("button", name="Add Hack", exact=True).click()
    hk_dlg = active_dialog(authed_page)
    expect(hk_dlg.get_by_text("Add Hack")).to_be_visible()
    select_quasar_option(
        authed_page,
        hk_dlg,
        "Pick from Library (optional)",
        "Mind Reader (Lvl 1 · Mind)",
        filterable=True,
    )
    hk_dlg.get_by_role("button", name="Add").click()
    expect(hk_dlg).to_be_hidden()
    expect(feat_card.get_by_text("Mind Reader", exact=True)).to_be_visible()

    # Description card: set Cadre & Mosaic Score = 4 (Well Off)
    desc_card = sheet_card(authed_page, "Description")
    icon_button(desc_card, "edit").click()
    fill_field(desc_card, "Cadre", "Busan Ghosts")
    fill_field(desc_card, "Mosaic Score (1-10)", "4")
    desc_card.get_by_role("button", name="Save").click()

    expect(desc_card.get_by_text("Busan Ghosts")).to_be_visible()
    expect(desc_card.get_by_text("4 (Well Off)")).to_be_visible()

    # --- 4. Reload persistence & /characters badge ---
    authed_page.reload()
    expect(authed_page.get_by_text("Sora K.").first).to_be_visible()
    def_after = sheet_card(authed_page, "Defenses")
    expect(def_after.get_by_text("Darkvision, Macrovision")).to_be_visible()
    expect(def_after.get_by_text("DR: 4 (Dermal Weave (Hexie)) + 1 misc")).to_be_visible()
    eq_after = sheet_card(authed_page, "Equipment")
    expect(eq_after.get_by_text("Upgrades 1 / 8")).to_be_visible()

    authed_page.goto(f"{base}/characters")
    row = authed_page.locator("tr", has_text="Sora K.").first
    expect(row).to_be_visible()
    expect(row.get_by_text("GeneFunk 2090")).to_be_visible()


def test_import_genefunk_level5_example_character(
    authed_page: Page, e2e_server: dict[str, str]
) -> None:
    """Import examples/Vex Takahashi (GeneFunk).json via /characters and verify
    the Level 5 Codehacker sheet renders DR, Extra Senses, Upgrades (4 / 8 + Exempt),
    Hacking L1-L2 slots & Hacks, Cadre/Mosaic, and linked Motorbike Stat Block jump.
    """
    base = e2e_server["base_url"]
    authed_page.goto(f"{base}/characters")
    expect(authed_page.get_by_text("My Characters")).to_be_visible()

    authed_page.get_by_role("button", name="Import", exact=True).click()
    imp_dlg = active_dialog(authed_page)
    imp_dlg.locator("input[type='file']").set_input_files(str(VEX_EXAMPLE_JSON))
    expect(imp_dlg).to_be_hidden()

    table = authed_page.locator("table").first
    expect(table.get_by_text("Vex Takahashi").first).to_be_visible()
    table.locator("tbody tr", has_text="Vex Takahashi").first.click()

    expect(authed_page).to_have_url(re.compile(r"/character/[0-9a-f-]+"))
    expect(authed_page.get_by_text("Vex Takahashi").first).to_be_visible()

    # Sticky top bar includes DR right after AC and before INIT.
    top_bar = authed_page.locator("div.sticky").first
    chip_labels = [t.strip() for t in top_bar.locator(".text-xs.text-gray-400").all_text_contents()]
    assert chip_labels == ["HP", "AC", "DR", "INIT", "SPEED", "PROF"], chip_labels
    expect(top_bar.locator(".items-center", has_text="DR").get_by_text("4", exact=True)).to_be_visible()

    # Defenses: AC 15, Dermal Weave DR 4, 9 m speed, and Extra Senses from Cyberoptics.
    def_card = sheet_card(authed_page, "Defenses")
    expect(def_card.get_by_text("DR: 4 (Dermal Weave (Hexie))")).to_be_visible()
    expect(def_card.get_by_text("9 m")).to_be_visible()
    expect(def_card.get_by_text("Darkvision, Macrovision, Microvision")).to_be_visible()

    # Equipment: Upgrades 4 / 8 (Cosmetic Alteration exempt), Satoshi currency, linked Motorbike.
    eq_card = sheet_card(authed_page, "Equipment")
    expect(eq_card.get_by_text("Upgrades 4 / 8")).to_be_visible()
    eq_card.get_by_role("tab", name="Upgrades", exact=True).click()
    expect(eq_card.get_by_text("Cyberoptics (Vitruvian)", exact=True)).to_be_visible()
    expect(eq_card.get_by_text("Cosmetic Alteration", exact=True)).to_be_visible()
    expect(eq_card.get_by_text("Exempt", exact=True)).to_be_visible()

    # Linked Motorbike Stat Block button jumps straight to Allies & Stat Blocks.
    eq_card.get_by_role("tab", name="Items", exact=True).click()
    expect(eq_card.get_by_text("Motorbike, Premium", exact=True)).to_be_visible()
    eq_card.get_by_role("button", name="Stat Block").first.click()
    expect(authed_page.get_by_text("Open Seating.")).to_be_visible()

    # Character tab: Hacking L1-L2 slots + Hacks & Description Cadre/Mosaic.
    authed_page.get_by_role("tab", name="Character", exact=True).click()
    expect(authed_page.locator(".q-transition--slide-left-leave-active")).to_have_count(0)
    feat_card = sheet_card(authed_page, "Abilities, Hacking & Features")
    feat_card.get_by_role("tab", name="Hacking", exact=True).click()
    expect(feat_card.get_by_text("Codehacker Slots (Hacking)")).to_be_visible()
    expect(feat_card.get_by_text("Disable Vehicle", exact=True)).to_be_visible()

    desc_card = sheet_card(authed_page, "Description")
    expect(desc_card.get_by_text("Neon Jackals", exact=True)).to_be_visible()
    expect(desc_card.get_by_text("3 (Middle Class)", exact=True)).to_be_visible()
