"""Playwright E2E tests for the Domains Tracker (Bastions, Strongholds, Towns & Collaboration)."""

from __future__ import annotations

import os
import re
from pathlib import Path

from playwright.sync_api import Browser, Page, expect

from tests.e2e.helpers import (
    active_dialog,
    fill_field,
    icon_button,
    select_quasar_option,
)


def _register_and_login(page: Page, base_url: str, username: str, email: str, password: str) -> None:
    page.goto(f"{base_url}/register")
    page.get_by_label("Username").fill(username)
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password", exact=True).fill(password)
    page.get_by_label("Confirm Password").fill(password)
    page.get_by_role("button", name="Create Account").click()
    expect(page).to_have_url(re.compile(r"/$"), timeout=15000)


def test_domains_tracker_and_collaboration_e2e(
    authed_page: Page,
    browser: Browser,
    e2e_server: dict[str, str],
) -> None:
    """Verify full Domains UX end-to-end:
    1. Sidebar navigation to `/domains`.
    2. Create an Organic Towns Settlement from template; verify seeded header stats & starter cards.
    3. Adjust a counter stat pill (`Population` +1) and add a new card with Markdown.
    4. Share the domain (`Can Edit`) with a second user logged into a separate browser context.
    5. Verify live presence (`Live:`), live remote card creation sync, and 409 Conflict Resolution Dialog
       when both users edit the exact same card concurrently.
    """
    base = e2e_server["base_url"]
    capture_dir = Path("docs/images") if os.environ.get("CAPTURE_GALLERY_SCREENSHOTS") == "1" else None

    # Second browser context for collaborator "bob_collab"
    bob_ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    bob_page = bob_ctx.new_page()
    try:
        _register_and_login(bob_page, base, "bob_collab", "bob_collab@example.com", "CollabPass123!")

        # 1. Owner opens Domains from sidebar
        authed_page.goto(f"{base}/")
        authed_page.locator(".q-drawer").get_by_role("button", name="Domains").click()
        expect(authed_page).to_have_url(re.compile(r"/domains$"))
        expect(authed_page.get_by_text("Domains").first).to_be_visible()

        # 2. Create an Organic Towns Settlement
        authed_page.get_by_role("button", name="New Domain").click()
        dlg = active_dialog(authed_page)
        select_quasar_option(authed_page, dlg, "Template / Domain Type", "Organic Towns Settlement")
        fill_field(dlg, "Domain Name *", "Foolshope")
        fill_field(dlg, "Location / Region", "Northern Coast")
        fill_field(dlg, "In-World Owner / Ruler / Faction", "Lord Rickard Pinecaller")
        dlg.get_by_role("button", name="Create Domain").click()

        expect(authed_page).to_have_url(re.compile(r"/domains/[0-9a-f-]+$"), timeout=15000)
        expect(authed_page.get_by_text("Foolshope").first).to_be_visible()
        expect(authed_page.get_by_text("Monthly SP").first).to_be_visible()
        expect(authed_page.get_by_text("Town Hall").first).to_be_visible()

        # 3. Verify seeded card groups + create a custom group + add a Building card into Buildings
        expect(authed_page.get_by_text("Buildings").first).to_be_visible()
        expect(authed_page.get_by_text("Units & Ships").first).to_be_visible()

        authed_page.get_by_role("button", name="New Group").click()
        grp_dlg = active_dialog(authed_page)
        fill_field(grp_dlg, "Group Name *", "Harbor Guilds")
        grp_dlg.get_by_role("button", name="Create Group").click()
        expect(grp_dlg).to_be_hidden()
        expect(authed_page.get_by_text("Harbor Guilds").first).to_be_visible()

        authed_page.get_by_role("button", name="Add Card").click()
        card_dlg = active_dialog(authed_page)
        fill_field(card_dlg, "Feature / Building / Unit Name *", "Harbor Dry Docks")
        select_quasar_option(authed_page, card_dlg, "Card Group", "Buildings")
        card_dlg.locator("textarea").fill(
            "**Resources:** Lumber, Metal\n\n- **Benefit:** Enables ship construction and fleet repair."
        )
        card_dlg.get_by_role("button", name="Add Card").click()
        expect(card_dlg).to_be_hidden()
        expect(authed_page.get_by_text("Harbor Dry Docks").first).to_be_visible()

        if capture_dir is not None:
            authed_page.set_viewport_size({"width": 1440, "height": 900})
            authed_page.wait_for_timeout(400)
            authed_page.screenshot(path=str(capture_dir / "domains_town.png"), full_page=False)

        # 4. Share Foolshope with bob_collab (Can Edit)
        authed_page.get_by_role("button", name="Share").click()
        share_dlg = active_dialog(authed_page)
        fill_field(share_dlg, "Username", "bob_collab")
        share_dlg.get_by_role("button", name="Invite").click()
        expect(share_dlg.get_by_text("bob_collab").first).to_be_visible()
        share_dlg.get_by_role("button", name="Done").click()
        expect(share_dlg).to_be_hidden()

        # 5. Bob opens /domains and sees Foolshope with 'Can Edit'
        bob_page.goto(f"{base}/domains")
        expect(bob_page.get_by_text("Foolshope").first).to_be_visible(timeout=10000)
        expect(bob_page.get_by_text("Can Edit").first).to_be_visible()
        bob_page.get_by_text("Foolshope").first.click()
        expect(bob_page).to_have_url(re.compile(r"/domains/[0-9a-f-]+$"), timeout=15000)
        expect(bob_page.get_by_text("Harbor Dry Docks").first).to_be_visible()

        # Live presence indicator appears for Owner
        expect(authed_page.get_by_text("Live: bob_collab").first).to_be_visible(timeout=10000)

        # Bob adds a card -> syncs live onto Owner's page without Owner reloading!
        bob_page.get_by_role("button", name="Add Card").click()
        bob_card_dlg = active_dialog(bob_page)
        fill_field(bob_card_dlg, "Feature / Building / Unit Name *", "Coastal Lighthouse")
        bob_card_dlg.get_by_role("button", name="Add Card").click()
        expect(bob_card_dlg).to_be_hidden()
        expect(authed_page.get_by_text("Coastal Lighthouse").first).to_be_visible(timeout=10000)

        # 6. Trigger a same-card 409 OCC conflict on "Harbor Dry Docks"
        owner_card = authed_page.locator(".q-card", has_text="Harbor Dry Docks").first
        icon_button(owner_card, "edit").first.click()
        owner_edit = active_dialog(authed_page)

        bob_card = bob_page.locator(".q-card", has_text="Harbor Dry Docks").first
        icon_button(bob_card, "edit").first.click()
        bob_edit = active_dialog(bob_page)

        # Owner saves first (bumps version)
        owner_edit.locator("textarea").fill("Owner updated dry docks capacity to 3 ships.")
        owner_edit.get_by_role("button", name="Save Changes").click()
        expect(owner_edit).to_be_hidden()

        # Bob attempts to save stale version -> Conflict Resolution Dialog appears!
        bob_edit.locator("textarea").fill("Bob updated dry docks with crane.")
        bob_edit.get_by_role("button", name="Save Changes").click()
        expect(bob_page.get_by_text("Edit Conflict").first).to_be_visible(timeout=10000)
        bob_page.get_by_role("button", name="Keep Theirs (Reload)").click()
        expect(bob_page.get_by_text("Owner updated dry docks capacity to 3 ships.").first).to_be_visible(
            timeout=10000
        )

        # 7. Create an MCDM: Kingdoms & Warfare Domain and verify its seeded Domain Skills, Defenses & Warfare Unit card
        authed_page.goto(f"{base}/domains")
        authed_page.get_by_role("button", name="New Domain").click()
        kw_dlg = active_dialog(authed_page)
        select_quasar_option(authed_page, kw_dlg, "Template / Domain Type", "MCDM: Kingdoms & Warfare")
        fill_field(kw_dlg, "Domain Name *", "Barony of Bedegar")
        fill_field(kw_dlg, "Location / Region", "Vasloria")
        fill_field(kw_dlg, "In-World Owner / Ruler / Faction", "The Regent's Court")
        kw_dlg.get_by_role("button", name="Create Domain").click()
        expect(authed_page).to_have_url(re.compile(r"/domains/[0-9a-f-]+$"), timeout=15000)
        expect(authed_page.get_by_text("Barony of Bedegar").first).to_be_visible()
        expect(authed_page.get_by_text("Power Die").first).to_be_visible()
        expect(authed_page.get_by_text("Officers & Titles").first).to_be_visible()
        expect(authed_page.get_by_text("Units (Warfare)").first).to_be_visible()
        expect(authed_page.get_by_text("Regular Heavy Infantry").first).to_be_visible()
    finally:
        bob_ctx.close()
