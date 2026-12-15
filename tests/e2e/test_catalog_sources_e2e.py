"""Playwright E2E test for Multi-System & Source-Book catalog pickers:
1. Combat Tracker: A5e encounter mixing A5e MM2 Heroic/Horde monsters + D&D 2024 SRD 5.2 monsters.
2. Character Sheet: A5e sheet picking maneuvers filtered by Source Book (GPG Annual 2025 / MoAR Complete / Martial Artistry).
"""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect


def test_cross_system_combat_picker_and_source_book_filtering(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    page = authed_page
    base = e2e_server["base_url"]

    js_errors: list[str] = []
    page.on("pageerror", lambda err: js_errors.append(str(err)))

    # 1. Create a Level Up: Advanced 5e combat encounter
    page.goto(f"{base}/combat")
    page.get_by_role("button", name="New Encounter").first.click()
    expect(page.get_by_text("New Combat Encounter")).to_be_visible()

    page.get_by_label("Encounter Name").fill("Cross-System Skirmish")
    page.get_by_label("Rule System").click()
    page.get_by_role("option", name="Level Up: Advanced 5e").click()
    page.get_by_role("button", name="Create").click()

    expect(page).to_have_url(re.compile(r"/combat/[0-9a-f-]+"))
    expect(page.get_by_text("Cross-System Skirmish")).to_be_visible()

    # 2. Open Catalog Picker: default is A5e (all source books). Filter to A5e MM2 and add a Horde monster!
    page.get_by_role("button", name="Add from Catalog / Stat Blocks").click()
    expect(page.get_by_text("Add from Creature Catalog & System Stat Blocks")).to_be_visible()

    page.get_by_label("Source Book").click()
    page.get_by_role("option", name="A5e MM2", exact=True).click()

    picker_input = page.get_by_label("Choose creature / stat block")
    picker_input.click()
    picker_input.fill("Host Angel")
    page.get_by_role("option", name=re.compile(r"A5e MM2.*Host Angel")).first.click()
    page.get_by_role("button", name="Add to Encounter").click()
    expect(page.get_by_text("Host Angel").first).to_be_visible()

    # 3. Re-open Catalog Picker, add D&D 5e (2024) to Rule Systems, and pick an SRD 5.2 creature!
    page.get_by_role("button", name="Add from Catalog / Stat Blocks").click()
    expect(page.get_by_text("Add from Creature Catalog & System Stat Blocks")).to_be_visible()

    page.get_by_label("Rule Systems").click()
    page.get_by_role("option", name="5e '24").click()
    page.keyboard.press("Escape")

    page.get_by_label("Source Book").click()
    page.get_by_role("option", name="SRD 5.2", exact=True).click()

    picker_input = page.get_by_label("Choose creature / stat block")
    picker_input.click()
    picker_input.fill("Allosaurus")
    page.get_by_role("option", name=re.compile(r"SRD 5\.2.*Allosaurus")).first.click()
    page.get_by_role("button", name="Add to Encounter").click()
    expect(page.get_by_text("Allosaurus").first).to_be_visible()

    assert js_errors == [], f"Unexpected browser JS errors: {js_errors}"


def test_um5_combat_picker_traits_and_minion(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    page = authed_page
    base = e2e_server["base_url"]

    js_errors: list[str] = []
    page.on("pageerror", lambda err: js_errors.append(str(err)))

    # 1. Create an Ultramodern 5e encounter
    page.goto(f"{base}/combat")
    page.get_by_role("button", name="New Encounter").first.click()
    expect(page.get_by_text("New Combat Encounter")).to_be_visible()

    page.get_by_label("Encounter Name").fill("UM5 Warehouse Raid")
    page.get_by_label("Rule System").click()
    page.get_by_role("option", name="Ultramodern 5e").click()
    page.get_by_role("button", name="Create").click()

    expect(page).to_have_url(re.compile(r"/combat/[0-9a-f-]+"))
    expect(page.get_by_text("UM5 Warehouse Raid")).to_be_visible()

    # 2. Open Catalog Picker, pick Basic Combatant, toggle Minion & attach Juggernaut trait
    page.get_by_role("button", name="Add from Catalog / Stat Blocks").click()
    expect(page.get_by_text("Add from Creature Catalog & System Stat Blocks")).to_be_visible()

    picker_input = page.get_by_label("Choose creature / stat block")
    picker_input.click()
    picker_input.fill("Basic Combatant")
    page.get_by_role("option", name=re.compile(r"UM5 Xenobestiary.*Basic Combatant")).first.click()

    # Listed minion stats appear in the Minion / Scaling selector
    page.get_by_label("Minion / Scaling").click()
    page.get_by_role("option", name=re.compile(r"UM5 Minion \(listed: AC 14, HP 5\)")).click()

    traits_input = page.get_by_label("Attach Templates / Traits (optional)")
    traits_input.click()
    traits_input.fill("Juggernaut")
    page.get_by_role("option", name=re.compile(r"Adversary Trait.*Juggernaut")).first.click()
    page.keyboard.press("Escape")

    # Verify live auto-updated preview fields
    expect(page.get_by_label("Display Name")).to_have_value("Juggernaut Basic Combatant (Minion)")
    expect(page.get_by_label("AC", exact=True)).to_have_value("16")
    expect(page.get_by_label("HP", exact=True)).to_have_value("5")

    page.get_by_role("button", name="Add to Encounter").click()
    expect(page.get_by_text("Juggernaut Basic Combatant (Minion)").first).to_be_visible()

    assert js_errors == [], f"Unexpected browser JS errors: {js_errors}"


def test_dnd2024_combat_picker_1hp_minion_and_half_dragon_template(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    page = authed_page
    base = e2e_server["base_url"]

    js_errors: list[str] = []
    page.on("pageerror", lambda err: js_errors.append(str(err)))

    # 1. Create a D&D 5e (2024) encounter
    page.goto(f"{base}/combat")
    page.get_by_role("button", name="New Encounter").first.click()
    expect(page.get_by_text("New Combat Encounter")).to_be_visible()

    page.get_by_label("Encounter Name").fill("Redscale Citadel Gate")
    page.get_by_label("Rule System").click()
    page.get_by_role("option", name="Dungeons & Dragons 5e (2024)").click()
    page.get_by_role("button", name="Create").click()

    expect(page).to_have_url(re.compile(r"/combat/[0-9a-f-]+"))
    expect(page.get_by_text("Redscale Citadel Gate")).to_be_visible()

    # 2. Pick Warrior Veteran (SRD 5.2), apply 1-HP Minion + Half-Dragon (Brass, Gold, or Red) template
    page.get_by_role("button", name="Add from Catalog / Stat Blocks").click()
    expect(page.get_by_text("Add from Creature Catalog & System Stat Blocks")).to_be_visible()

    picker_input = page.get_by_label("Choose creature / stat block")
    picker_input.click()
    picker_input.fill("Warrior Veteran")
    page.get_by_role("option", name=re.compile(r"SRD 5\.2.*Warrior Veteran")).first.click()

    page.get_by_label("Minion / Scaling").click()
    page.get_by_role("option", name=re.compile(r"1-HP Minion")).click()

    traits_input = page.get_by_label("Attach Templates / Traits (optional)")
    traits_input.click()
    traits_input.fill("Red")
    page.get_by_role("option", name=re.compile(r"SRD 5\.1 Template.*Red")).first.click()
    page.keyboard.press("Escape")

    # Also switch Template Source to UM5 to prove cross-system template mixing on a D&D monster!
    page.get_by_label("Template Source").click()
    page.get_by_role("option", name=re.compile(r"UM5 \(129\)")).click()
    traits_input.click()
    traits_input.fill("Juggernaut")
    page.get_by_role("option", name=re.compile(r"Adversary Trait.*Juggernaut")).first.click()
    page.keyboard.press("Escape")

    expect(page.get_by_label("Display Name")).to_have_value("Half-Dragon Warrior Veteran (Minion)")
    expect(page.get_by_label("AC", exact=True)).to_have_value("19")
    expect(page.get_by_label("HP", exact=True)).to_have_value("1")
    expect(page.get_by_label("Resistances")).to_have_value("fire")

    page.get_by_role("button", name="Add to Encounter").click()
    expect(page.get_by_text("Half-Dragon Warrior Veteran (Minion)").first).to_be_visible()

    assert js_errors == [], f"Unexpected browser JS errors: {js_errors}"


def test_a5e_combat_picker_elite_scaling_and_skeleton_template(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    page = authed_page
    base = e2e_server["base_url"]

    js_errors: list[str] = []
    page.on("pageerror", lambda err: js_errors.append(str(err)))

    # 1. Create a Level Up: Advanced 5e encounter
    page.goto(f"{base}/combat")
    page.get_by_role("button", name="New Encounter").first.click()
    expect(page.get_by_text("New Combat Encounter")).to_be_visible()

    page.get_by_label("Encounter Name").fill("Crypt of the Skeletal Owlbear")
    page.get_by_label("Rule System").click()
    page.get_by_role("option", name="Level Up: Advanced 5e").click()
    page.get_by_role("button", name="Create").click()

    expect(page).to_have_url(re.compile(r"/combat/[0-9a-f-]+"))
    expect(page.get_by_text("Crypt of the Skeletal Owlbear")).to_be_visible()

    # 2. Pick Owlbear (A5e MM), apply A5e Elite scaling + Skeleton template
    page.get_by_role("button", name="Add from Catalog / Stat Blocks").click()
    expect(page.get_by_text("Add from Creature Catalog & System Stat Blocks")).to_be_visible()

    picker_input = page.get_by_label("Choose creature / stat block")
    picker_input.click()
    picker_input.fill("Owlbear")
    page.get_by_role("option", name=re.compile(r"A5e MM\] Owlbear$")).first.click()
    expect(page.get_by_label("Display Name")).to_have_value("Owlbear")

    base_hp = int(page.get_by_label("HP", exact=True).input_value())
    assert base_hp > 20

    page.get_by_label("Minion / Scaling").click()
    page.get_by_role("option", name=re.compile(r"A5e Elite")).click()

    traits_input = page.get_by_label("Attach Templates / Traits (optional)")
    traits_input.click()
    traits_input.fill("Skeleton")
    page.get_by_role("option", name=re.compile(r"A5e Template.*Skeleton")).first.click()
    page.keyboard.press("Escape")

    expect(page.get_by_label("Display Name")).to_have_value("Skeletal Owlbear (Elite)")
    expect(page.get_by_label("HP", exact=True)).to_have_value(str(base_hp * 2))
    expect(page.get_by_label("Vulnerabilities")).to_have_value("bludgeoning")
    expect(page.get_by_label("Immunities", exact=True)).to_have_value("poison")

    page.get_by_role("button", name="Add to Encounter").click()
    expect(page.get_by_text("Skeletal Owlbear (Elite)").first).to_be_visible()

    assert js_errors == [], f"Unexpected browser JS errors: {js_errors}"


def test_creature_catalog_clone_from_library_with_scaling_and_templates(
    authed_page: Page,
    e2e_server: dict[str, str],
) -> None:
    """Seed a Kobold Press monster into /creatures with A5e Elite scaling + cross-system Skeleton template baked in."""
    page = authed_page
    base = e2e_server["base_url"]

    js_errors: list[str] = []
    page.on("pageerror", lambda err: js_errors.append(str(err)))

    page.goto(f"{base}/creatures")
    expect(page.get_by_role("button", name="Clone from Library")).to_be_visible()
    page.get_by_role("button", name="Clone from Library").click()
    expect(page.get_by_text("Seed Creature from System Library")).to_be_visible()

    # Filter Source Book to Kobold Press: Tome of Beasts and pick Shadow Fey Duelist
    page.get_by_label("Source Book").click()
    page.get_by_role("option", name="Kobold Press: Tome of Beasts", exact=True).click()

    picker_in = page.get_by_label("Choose monster / stat block")
    picker_in.click()
    picker_in.fill("Shadow Fey Duelist")
    page.get_by_role("option", name=re.compile(r"Kobold Press: Tome of Beasts.*Shadow Fey Duelist")).first.click()

    # Apply A5e Elite scaling + cross-system A5e Skeleton template
    page.get_by_label("Minion / Scaling").click()
    page.get_by_role("option", name=re.compile(r"A5e Elite")).click()

    page.get_by_label("Template Source").click()
    page.get_by_role("option", name=re.compile(r"^A5e \(14\)")).click()

    tpl_in = page.get_by_label("Attach Templates / Traits (optional)")
    tpl_in.click()
    tpl_in.fill("Skeleton")
    page.get_by_role("option", name=re.compile(r"A5e Template.*Skeleton")).first.click()
    page.keyboard.press("Escape")

    expect(page.get_by_text(re.compile(r"Preview: Skeletal Shadow Fey Duelist \(Elite\)"))).to_be_visible()
    page.get_by_role("button", name="Load into Editor").click()

    # Verify New Creature editor opened with baked metadata + Markdown body
    expect(page.get_by_label("Name*")).to_have_value("Skeletal Shadow Fey Duelist (Elite)")
    expect(page.get_by_label("Challenge Rating")).to_have_value("6")
    body_val = page.get_by_label("Body (Markdown)").input_value()
    assert "> ## Skeletal Shadow Fey Duelist (Elite)" in body_val
    assert "**Hit Points** 234" in body_val
    assert "A5e Elite Monster (MM1)" in body_val
    assert "Applied Traits / Templates" in body_val

    # Save to Creature Catalog and verify it appears and expands cleanly
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Skeletal Shadow Fey Duelist (Elite)").first).to_be_visible()
    page.get_by_text("Skeletal Shadow Fey Duelist (Elite)").first.click()
    expect(page.get_by_text("A5e Elite Monster (MM1)")).to_be_visible()
    expect(page.get_by_text("Applied Traits / Templates")).to_be_visible()

    assert js_errors == [], f"Unexpected browser JS errors: {js_errors}"

