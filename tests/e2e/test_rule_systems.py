"""
AI Helper Docstring
Purpose: Playwright E2E smoke tests for non-A5e rule-system UI branches:
- Shadowdark RPG (suppresses Skills card, Attunement, Combat Maneuvers tab,
  Inspiration, PROF chip, and Vehicle ally-type suggestion; GP-only currency).
- Ultramodern5 Magus (auto-checks and locks Vigor on the creation dialog,
  surfaces the 7th VIG attribute, uses `$` currency, and renders DARK magic
  with Vessel/River/VR stats, +/- pool spend, and "River" spell filter label).
Interactions:
- Uses fixtures from `tests/e2e/conftest.py` and helpers from `tests/e2e/helpers.py`.
"""

from __future__ import annotations

from pathlib import Path
import re

from playwright.sync_api import Page, expect

REPO_ROOT = Path(__file__).resolve().parents[2]

from tests.e2e.helpers import (
    active_dialog,
    click_and_wait_refresh,
    fill_field,
    icon_button,
    select_quasar_option,
    sheet_card,
)


def test_shadowdark_ui_suppressions_and_currency(
    authed_page: Page, e2e_server: dict[str, str]
) -> None:
    """Shadowdark sheets hide 5e-only chrome (skills, attunement, maneuvers, inspiration, PROF, Vehicle)."""
    authed_page.goto(f"{e2e_server['base_url']}/sheet/new")
    authed_page.locator(".q-card", has_text="Shadowdark RPG").first.click()
    dlg = active_dialog(authed_page)
    fill_field(dlg, "Name", "Vex the Torchbearer")
    select_quasar_option(authed_page, dlg, "Class", "Fighter")
    dlg.get_by_role("button", name="Create").click()

    expect(authed_page).to_have_url(re.compile(r"/character/[0-9a-f-]+"))
    expect(authed_page.get_by_text("Vex the Torchbearer").first).to_be_visible()

    # Skills card, Attuned header, Combat Maneuvers tab, Inspiration row, and PROF chip are hidden.
    expect(
        authed_page.locator(".q-card").filter(
            has=authed_page.locator(".text-xl", has_text=re.compile(r"^Skills$"))
        )
    ).to_have_count(0)
    expect(authed_page.get_by_text(re.compile(r"^Attuned \d+ / \d+$"))).to_have_count(0)
    feat_card = sheet_card(authed_page, "Abilities, Magic & Features")
    expect(feat_card.get_by_role("tab", name="Combat Maneuvers", exact=True)).to_have_count(0)
    def_card = sheet_card(authed_page, "Defenses")
    expect(def_card.get_by_text("Inspiration", exact=True)).to_have_count(0)
    expect(authed_page.locator(".text-xs", has_text=re.compile(r"^PROF$"))).to_have_count(0)

    # Currency tab shows GP only (no SP/CP/EP/PP).
    eq_card = sheet_card(authed_page, "Equipment")
    eq_card.get_by_role("tab", name="Currency", exact=True).click()
    expect(
        eq_card.locator(".border").filter(
            has=authed_page.locator("div", has_text=re.compile(r"^GP$"))
        )
    ).to_be_visible()
    expect(
        eq_card.locator(".border").filter(
            has=authed_page.locator("div", has_text=re.compile(r"^SP$"))
        )
    ).to_have_count(0)

    # Allies tab: "Vehicle" is omitted from Shadowdark's type suggestions.
    authed_page.get_by_role("tab", name="Allies & Stat Blocks", exact=True).click()
    authed_page.get_by_role("button", name="Add Ally").click()
    ally_dlg = active_dialog(authed_page)
    type_select = ally_dlg.locator(".q-select").filter(
        has=authed_page.locator(".q-field__label", has_text=re.compile(r"^Type$"))
    ).first
    type_select.click()
    menu = authed_page.locator(".q-menu").last
    expect(menu).to_be_visible()
    expect(menu.locator(".q-item", has_text="Pet")).to_be_visible()
    expect(menu.locator(".q-item", has_text="Vehicle")).to_have_count(0)


def test_um5_magus_vigor_lock_and_dark_magic(
    authed_page: Page, e2e_server: dict[str, str]
) -> None:
    """UM5 Magus force-enables Vigor, surfaces VIG + `$` currency, and renders DARK magic."""
    authed_page.goto(f"{e2e_server['base_url']}/sheet/new")
    authed_page.locator(".q-card", has_text="Ultramodern5").first.click()
    dlg = active_dialog(authed_page)
    fill_field(dlg, "Name", "Kaelen Voss")

    # Picking Magus (a Vigor-caster) auto-checks and disables the Include Vigor checkbox.
    vigor_box = dlg.locator(".q-checkbox", has_text="Include Vigor").first
    expect(vigor_box).to_have_attribute("aria-checked", "false")
    select_quasar_option(authed_page, dlg, "Class", "Magus")
    expect(vigor_box).to_have_attribute("aria-checked", "true")
    expect(vigor_box).to_have_attribute("aria-disabled", "true")
    dlg.get_by_role("button", name="Create").click()

    expect(authed_page).to_have_url(re.compile(r"/character/[0-9a-f-]+"))
    expect(authed_page.get_by_text("Kaelen Voss").first).to_be_visible()

    # 7th attribute VIG renders in Abilities & Saves.
    ab_card = sheet_card(authed_page, "Abilities & Saves")
    expect(
        ab_card.locator("div.row").filter(
            has=authed_page.locator("div", has_text=re.compile(r"^VIG$"))
        ).first
    ).to_be_visible()

    # Currency tab shows `$`.
    eq_card = sheet_card(authed_page, "Equipment")
    eq_card.get_by_role("tab", name="Currency", exact=True).click()
    expect(
        eq_card.locator(".border").filter(
            has=authed_page.locator("div", has_text=re.compile(r"^\$$"))
        )
    ).to_be_visible()

    # Magic & Hacking tab: add a DARK resource -> auto-defaults Attribute to VIG, shows Vessel/River/VR.
    feat_card = sheet_card(authed_page, "Abilities, Magic, Hacking & Features")
    feat_card.get_by_role("tab", name="Magic & Hacking", exact=True).click()
    m_panel = feat_card.locator(".q-tab-panel", has_text="Add Magic Resource").first
    expect(m_panel).to_be_visible()

    m_panel.get_by_role("button", name="Add Magic Resource").click()
    m_dlg = active_dialog(authed_page)
    fill_field(m_dlg, "Name", "Dark Conduit")
    select_quasar_option(authed_page, m_dlg, "Magic Type", "Dark")
    expect(m_dlg.get_by_text("Vessel (base)")).to_be_visible()
    fill_field(m_dlg, "Vessel (base)", "10")
    fill_field(m_dlg, "Current Dark", "10")
    fill_field(m_dlg, "VR base", "2")
    m_dlg.get_by_role("button", name="Add").click()
    expect(m_dlg).to_be_hidden()

    # Expand DARK resource: verify VIG attribute, Dark pool +/- spend, River/VR, and "River" filter.
    dk_exp = feat_card.locator(".q-expansion-item", has_text="Dark Conduit (Dark)").first
    dk_exp.locator(".q-expansion-item__container > .q-item").first.click()
    dk_content = dk_exp.locator(".q-expansion-item__content").first
    expect(dk_content).to_be_visible()
    expect(dk_content).to_contain_text("Attribute: VIG")
    expect(dk_content).to_contain_text("Dark: 10 / 10")
    expect(dk_content).to_contain_text("River:")
    expect(dk_content).to_contain_text("VR: 2")

    dark_row = dk_content.locator("div.row", has_text="Dark: 10 / 10").first
    click_and_wait_refresh(authed_page, icon_button(dark_row, "remove").first)
    expect(dk_content).to_be_visible()
    expect(dk_content).to_contain_text("Dark: 9 / 10")

    # DARK relabels the "Prepared" spell filter to "River".
    expect(feat_card.locator(".q-checkbox", has_text="River").first).to_be_visible()
    # Magus has Mastery off by default -> no Masteries counter in Equipment.
    expect(eq_card.get_by_text(re.compile(r"^Masteries \d+ / \d+$"))).to_have_count(0)

    # Abilities -> Add from Catalog (UM5 Martial Manual Ladders/Archetypes/Feats/Backgrounds)
    feat_card.get_by_role("tab", name="Abilities", exact=True).click()
    feat_card.get_by_role("button", name="Add from Catalog").click()
    cat_dlg = active_dialog(authed_page)
    expect(cat_dlg.get_by_text(re.compile(r"Showing \d+ of \d+ options"))).to_be_visible(timeout=10000)
    cat_dlg.get_by_placeholder("Search feats, heritages, cultures, backgrounds, archetypes, ladders…").fill("Born Leader")
    expect(cat_dlg.get_by_text("Born Leader").first).to_be_visible(timeout=10000)
    cat_dlg.locator("div.row", has_text="Born Leader").first.get_by_role("button", name="Add").click()
    expect(cat_dlg).to_be_hidden()
    expect(feat_card.get_by_role("tab", name="Ladder", exact=True)).to_be_visible()
    expect(feat_card.get_by_text("Born Leader").first).to_be_visible()

    # Edit Character modal: pick Background and Archetype from the catalog dropdown pickers
    top_bar = authed_page.locator("div.sticky").first
    icon_button(top_bar, "edit").first.click()
    ed_dlg = active_dialog(authed_page)
    expect(ed_dlg.get_by_text("Edit Character")).to_be_visible()

    # Pick "Affluent" Background from dropdown
    bg_field = ed_dlg.locator(".q-field", has=authed_page.locator(".q-field__label", has_text=re.compile(r"^Background$"))).first
    icon_button(bg_field, "arrow_drop_down").first.click()
    authed_page.locator(".q-menu").last.get_by_text("Affluent", exact=True).click()

    # Pick "Animal Handler" Archetype from dropdown
    arch_field = ed_dlg.locator(".q-field", has=authed_page.locator(".q-field__label", has_text=re.compile(r"^Archetype$"))).first
    icon_button(arch_field, "arrow_drop_down").first.click()
    authed_page.locator(".q-menu").last.get_by_text("Animal Handler", exact=True).click()

    click_and_wait_refresh(authed_page, ed_dlg.get_by_role("button", name="Save"))
    expect(authed_page.get_by_text("Animal Handler").first).to_be_visible()
    expect(authed_page.get_by_text("Affluent").first).to_be_visible()


def test_um5_import_armoury_and_freediver_examples(
    authed_page: Page, e2e_server: dict[str, str]
) -> None:
    """Import both Level 5 UM5 example characters and verify all 4 UM5 permutations:
    1. Grounder + Weapon Mastery ON -> 'Magic & Hacking' tab + 'Masteries 2 / 4' + Vex badge.
    2. Freediver + Weapon Mastery OFF -> 'Hacking' tab + no Masteries counter.
    3. Toggling Vigor + Weapon Mastery ON in Edit Character on Freediver -> flips tab to
       'Magic & Hacking' (mixed/multiclass permutation) and reveals 'Masteries 0 / 0'.
    (Permutation 4 — Magus/Vigor only + Mastery OFF — is asserted in test_um5_magus_vigor_lock_and_dark_magic.)
    """
    # 1. Import Marcus Hale (UM5 Armoury Grounder, weapon_mastery_enabled=True)
    authed_page.goto(f"{e2e_server['base_url']}/characters")
    expect(authed_page.get_by_text("My Characters")).to_be_visible()
    authed_page.get_by_role("button", name="Import", exact=True).click()
    imp_dlg = active_dialog(authed_page)
    imp_dlg.locator("input[type='file']").set_input_files(
        str(REPO_ROOT / "examples" / "Marcus Hale (UM5 Armoury).json")
    )
    expect(imp_dlg).to_be_hidden(timeout=10000)

    table = authed_page.locator("table").first
    expect(table.get_by_text("Marcus Hale").first).to_be_visible()
    table.locator("tbody tr", has_text="Marcus Hale").first.click()
    expect(authed_page).to_have_url(re.compile(r"/character/[0-9a-f-]+"))
    expect(authed_page.get_by_text("Marcus Hale").first).to_be_visible()

    top_bar = authed_page.locator("div.sticky").first
    expect(top_bar.locator(".items-center", has_text="AC").get_by_text("19", exact=True)).to_be_visible()

    # General UM5 class (Grounder) uses the umbrella "Magic & Hacking" tab label.
    m_feat_card = sheet_card(authed_page, "Abilities, Magic, Hacking & Features")
    expect(m_feat_card.get_by_role("tab", name="Magic & Hacking", exact=True)).to_be_visible()

    # Weapon Mastery is enabled on Marcus (L5 Grounder default cap = 4; HK433 + Glock 19 mastered = 2).
    eq_card = sheet_card(authed_page, "Equipment")
    expect(eq_card.get_by_text("Masteries 2 / 4")).to_be_visible()
    expect(eq_card.get_by_text("Heckler & Koch HK433", exact=True)).to_be_visible()
    expect(eq_card.get_by_text("Mastery: Vex", exact=True).first).to_be_visible()
    expect(eq_card.get_by_text("(Uncommon) ZIG-9 Light Frame (Modular)", exact=True)).to_be_visible()
    # Expand the Modular Weapon row to verify the populated Markdown template renders
    eq_card.get_by_text("(Uncommon) ZIG-9 Light Frame (Modular)", exact=True).click()
    expect(eq_card.get_by_text("Modular Weapon Build").first).to_be_visible()

    # Jump to linked Polaris RZR XP 1000 Vehicle Stat Block
    eq_card.get_by_role("tab", name="Items", exact=True).click()
    expect(eq_card.get_by_text("Polaris RZR XP 1000", exact=True)).to_be_visible()
    eq_card.get_by_role("button", name="Stat Block").last.click()
    expect(authed_page.get_by_text("Security Floater").first).to_be_visible()
    expect(authed_page.get_by_text("Polaris RZR XP 1000").first).to_be_visible()

    # 2. Import Nadia Chen (UM5 Freediver, weapon_mastery_enabled=False, vigor_enabled=False)
    authed_page.goto(f"{e2e_server['base_url']}/characters")
    expect(authed_page.get_by_text("My Characters")).to_be_visible()
    authed_page.get_by_role("button", name="Import", exact=True).click()
    imp_dlg2 = active_dialog(authed_page)
    imp_dlg2.locator("input[type='file']").set_input_files(
        str(REPO_ROOT / "examples" / "Nadia Chen (UM5 Freediver).json")
    )
    expect(imp_dlg2).to_be_hidden(timeout=10000)

    table2 = authed_page.locator("table").first
    expect(table2.get_by_text("Nadia Chen").first).to_be_visible()
    table2.locator("tbody tr", has_text="Nadia Chen").first.click()
    expect(authed_page).to_have_url(re.compile(r"/character/[0-9a-f-]+"))
    expect(authed_page.get_by_text("Nadia Chen").first).to_be_visible()

    top_bar2 = authed_page.locator("div.sticky").first
    expect(top_bar2.locator(".items-center", has_text="AC").get_by_text("16", exact=True)).to_be_visible()

    # Freediver uses the uniform UM5 "Magic & Hacking" tab with native Dive/Program controls inside,
    # and hides Masteries when weapon_mastery_enabled=False.
    n_eq_card = sheet_card(authed_page, "Equipment")
    expect(n_eq_card.get_by_text(re.compile(r"^Masteries \d+ / \d+$"))).to_have_count(0)

    feat_card = sheet_card(authed_page, "Abilities, Magic, Hacking & Features")
    feat_card.get_by_role("tab", name="Magic & Hacking", exact=True).click()
    expect(feat_card.get_by_text("Dive Slots (Slots / Level)")).to_be_visible()
    expect(feat_card.get_by_text("Attack Blocker", exact=True)).to_be_visible()
    expect(feat_card.get_by_text("Worm (Program)", exact=True)).to_be_visible()
    expect(feat_card.get_by_role("button", name="Add Hacking Resource")).to_be_visible()

    authed_page.get_by_role("tab", name="Allies & Stat Blocks", exact=True).click()
    expect(authed_page.get_by_text("Buzz-Bot").first).to_be_visible()

    # 3. Live toggle permutation: open Edit Character on Nadia, opt into Vigor + 2024 Weapon Mastery
    authed_page.get_by_role("tab", name="Character", exact=True).click()
    icon_button(top_bar2, "edit").first.click()
    edit_dlg = active_dialog(authed_page)
    edit_dlg.locator(".q-checkbox", has_text="Include Vigor").first.click()
    edit_dlg.locator(".q-checkbox", has_text="Use 2024 Weapon Mastery").first.click()
    click_and_wait_refresh(authed_page, edit_dlg.get_by_role("button", name="Save"))

    # Toggling Vigor + Mastery ON reveals VIG in Abilities & Masteries 0 / 0 in Equipment,
    # and switches Freediver's inner button back to Add Magic Resource while keeping Magic & Hacking tab.
    mixed_card = sheet_card(authed_page, "Abilities, Magic, Hacking & Features")
    expect(mixed_card.get_by_role("tab", name="Magic & Hacking", exact=True)).to_be_visible()
    expect(sheet_card(authed_page, "Equipment").get_by_text("Masteries 0 / 0")).to_be_visible()
    expect(sheet_card(authed_page, "Abilities & Saves").get_by_text("VIG", exact=True).first).to_be_visible()

    # 4. Adding a Cybernetic/SEED from Equipment -> Items -> Add from Library with
    # "Also add to Abilities (Cybernetic)" seeds both Equipment and Abilities -> Cybernetic.
    n_eq = sheet_card(authed_page, "Equipment")
    n_eq.get_by_role("tab", name="Items", exact=True).click()
    i_panel = n_eq.locator(".q-tab-panel", has_text="SEED — Model Baal-002").first
    expect(i_panel).to_be_visible()
    i_panel.get_by_role("button", name="Add from Library").click()
    lib_dlg = active_dialog(authed_page)
    select_quasar_option(authed_page, lib_dlg, "Choose item", "SEED — Model Alpha", filterable=True)
    cyber_box = lib_dlg.locator(".q-checkbox", has_text="Also add to Abilities (Cybernetic)").first
    expect(cyber_box).to_be_visible()
    cyber_box.click()
    click_and_wait_refresh(authed_page, lib_dlg.get_by_role("button", name="Add", exact=True))

    expect(sheet_card(authed_page, "Equipment").get_by_text("SEED — Model Alpha", exact=True)).to_be_visible()
    ab_feat = sheet_card(authed_page, "Abilities, Magic, Hacking & Features")
    ab_feat.get_by_role("tab", name="Abilities", exact=True).click()
    ab_feat.get_by_role("tab", name="Cybernetic", exact=True).click()
    seed_exp = ab_feat.locator(".q-expansion-item", has_text="SEED — Model Alpha").first
    expect(seed_exp).to_be_visible()
    seed_exp.locator(".q-expansion-item__container > .q-item").first.click()
    seed_content = seed_exp.locator(".q-expansion-item__content").first
    expect(seed_content.locator("strong", has_text="Max Neural Implants:")).to_be_visible()
    assert "**" not in seed_content.inner_text()


def test_voidrunner_cyberware_ability_seeding(
    authed_page: Page, e2e_server: dict[str, str]
) -> None:
    """Voidrunner Equipment -> Items -> Add from Library offers opt-in
    'Also add to Abilities (Cyberware)' for Cyberware items and renders Markdown."""
    authed_page.goto(f"{e2e_server['base_url']}/sheet/new")
    authed_page.locator(".q-card", has_text="Voidrunner").first.click()
    dlg = active_dialog(authed_page)
    fill_field(dlg, "Name", "Nova Vance")
    dlg.get_by_role("button", name="Create").click()
    expect(authed_page).to_have_url(re.compile(r"/character/[0-9a-f-]+"))

    eq_card = sheet_card(authed_page, "Equipment")
    eq_card.get_by_role("tab", name="Items", exact=True).click()
    i_panel = eq_card.locator(".q-tab-panel", has_text="No equipment carried.").first
    expect(i_panel).to_be_visible()
    i_panel.get_by_role("button", name="Add from Library").click()
    lib_dlg = active_dialog(authed_page)
    select_quasar_option(authed_page, lib_dlg, "Choose item", "Adhesion pads", filterable=True)
    cw_box = lib_dlg.locator(".q-checkbox", has_text="Also add to Abilities (Cyberware)").first
    expect(cw_box).to_be_visible()
    expect(cw_box).to_have_attribute("aria-checked", "false")
    cw_box.click()
    click_and_wait_refresh(authed_page, lib_dlg.get_by_role("button", name="Add", exact=True))

    expect(sheet_card(authed_page, "Equipment").get_by_text("Adhesion pads", exact=True)).to_be_visible()
    feat_card = sheet_card(authed_page, "Abilities, Magic & Features")
    feat_card.get_by_role("tab", name="Cyberware", exact=True).click()
    cw_exp = feat_card.locator(".q-expansion-item", has_text="Adhesion pads").first
    expect(cw_exp).to_be_visible()
    cw_exp.locator(".q-expansion-item__container > .q-item").first.click()
    cw_content = cw_exp.locator(".q-expansion-item__content").first
    expect(cw_content.locator("em", has_text="Cyberware Note:")).to_be_visible()
