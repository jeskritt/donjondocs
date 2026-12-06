"""Unit and integration tests for the Domains Tracker service, templates, I/O, and live sync hub."""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.domain import (
    DomainCardCreate,
    DomainCardGroupCreate,
    DomainCardGroupUpdate,
    DomainCardUpdate,
    DomainCreate,
    DomainShareUpsert,
    DomainStatPill,
    DomainUpdate,
)
from app.services.domain_io import export_domain_filename
from app.services.domain_service import (
    DomainConflictError,
    DomainServiceError,
    adjust_domain_stat,
    copy_domain,
    create_domain,
    create_domain_card,
    create_domain_group,
    delete_domain,
    delete_domain_card,
    delete_domain_group,
    export_domain,
    get_domain_detail,
    import_domain,
    list_domain_shares,
    list_domains_visible_to,
    move_domain_card,
    remove_domain_share,
    reorder_domain_cards,
    reorder_domain_groups,
    set_domain_visibility,
    update_domain_card,
    update_domain_group,
    update_domain_header,
    upsert_domain_share,
)
from app.services.markdown_sanitize import sanitize_markdown_html
from app.ui.domain_sync import DomainSyncHub
from app.user_context import UserContext
from app.user_roles import UserRole


@pytest.mark.asyncio
async def test_template_seeding_for_all_domain_types(db_session: AsyncSession, test_user):
    u = UserContext.from_user(test_user)

    bastion = await create_domain(
        db_session,
        u,
        DomainCreate(name="Highspire", domain_type="bastion", location="Waterdeep"),
    )
    assert bastion.domain_type == "bastion"
    assert any(s.label == "Defenders" and s.kind == "counter" for s in bastion.header_stats)
    assert len(bastion.cards) >= 2

    stronghold = await create_domain(
        db_session,
        u,
        DomainCreate(name="Ironhold Keep", domain_type="stronghold"),
    )
    assert any(s.label == "Grade" for s in stronghold.header_stats)
    assert any(c.category == "Follower" for c in stronghold.cards)

    town = await create_domain(
        db_session,
        u,
        DomainCreate(name="Foolshope", domain_type="town", location="Northern Coast"),
    )
    stat_labels = {s.label for s in town.header_stats}
    assert {"Population", "Monthly SP", "Morale", "Crime", "Defense", "Trade", "Lumber"}.issubset(
        stat_labels
    )
    assert any(c.title == "Houses" and c.quantity == 10 for c in town.cards)

    blank = await create_domain(
        db_session,
        u,
        DomainCreate(name="Blank Outpost", domain_type="town", seed_template=False),
    )
    assert blank.header_stats == []
    assert blank.groups == []
    assert blank.cards == []

    # MCDM: Strongholds & Followers
    sf = await create_domain(
        db_session,
        u,
        DomainCreate(name="Castle Rend", domain_type="mcdm_stronghold", location="Bedegar"),
    )
    sf_stats = {s.label for s in sf.header_stats}
    assert {"Stronghold Type", "Level", "Size Die", "Toughness", "Fortification"}.issubset(sf_stats)
    sf_groups = {g.name for g in sf.groups}
    assert {"Stronghold & Upgrades", "Followers & Retainers", "Units (Warfare)"} == sf_groups
    assert all(c.group_id is not None for c in sf.cards)

    # MCDM: Kingdoms & Warfare
    kw = await create_domain(
        db_session,
        u,
        DomainCreate(name="Barony of Bedegar", domain_type="mcdm_kingdom", location="Vasloria"),
    )
    kw_stats = {s.label for s in kw.header_stats}
    assert {
        "Organization",
        "Size",
        "Power Die",
        "Dev Points",
        "Diplomacy",
        "Espionage",
        "Lore",
        "Operations",
        "Communications",
        "Resolve",
        "Resources",
    }.issubset(kw_stats)
    kw_groups = {g.name for g in kw.groups}
    assert {
        "Officers & Titles",
        "Domain Powers & Features",
        "Strongholds & Upgrades",
        "Units (Warfare)",
    } == kw_groups
    assert any("ATK" in c.body_md and "TOU" in c.body_md for c in kw.cards)


@pytest.mark.asyncio
async def test_card_groups_crud_cross_move_copy_and_export_v2(
    db_session: AsyncSession, create_test_user
):
    alice = UserContext.from_user(
        await create_test_user(username="grp_alice", email="grp_alice@example.com")
    )
    bob = UserContext.from_user(
        await create_test_user(username="grp_bob", email="grp_bob@example.com")
    )

    dom = await create_domain(
        db_session,
        alice,
        DomainCreate(name="Castle Rend", domain_type="mcdm_stronghold", visibility="public_view"),
    )
    # Create a custom card group, rename it, reorder groups, and move a card across groups
    custom_grp = await create_domain_group(
        db_session,
        dom.id,
        DomainCardGroupCreate(name="Siege Engines", icon="military_tech"),
        alice,
    )
    renamed = await update_domain_group(
        db_session,
        dom.id,
        custom_grp.id,
        DomainCardGroupUpdate(name="Siege & Naval"),
        alice,
    )
    assert renamed.name == "Siege & Naval"

    new_order = [custom_grp.id] + [g.id for g in dom.groups]
    reordered_grps = await reorder_domain_groups(db_session, dom.id, new_order, alice)
    assert reordered_grps[0].id == custom_grp.id

    unit_card = next(c for c in dom.cards if c.title == "Garrison Infantry")
    orig_ver = unit_card.version
    moved_members = await move_domain_card(
        db_session, dom.id, unit_card.id, custom_grp.id, [unit_card.id], alice
    )
    assert len(moved_members) == 1
    assert moved_members[0].group_id == custom_grp.id
    assert moved_members[0].version == orig_ver  # moving groups does not bump content version

    # Copy preserves groups and card assignments
    copied = await copy_domain(db_session, dom.id, bob)
    copied_grp_names = {g.id: g.name for g in copied.groups}
    assert "Siege & Naval" in copied_grp_names.values()
    copied_unit = next(c for c in copied.cards if c.title == "Garrison Infantry")
    assert copied_grp_names[copied_unit.group_id] == "Siege & Naval"

    # Export v2 & import preserves groups and card assignments
    env = await export_domain(db_session, dom.id, alice)
    assert env["version"] == 2
    assert any(g["name"] == "Siege & Naval" for g in env["groups"])
    imported = await import_domain(db_session, env, bob)
    imp_grp_names = {g.id: g.name for g in imported.groups}
    imp_unit = next(c for c in imported.cards if c.title == "Garrison Infantry")
    assert imp_grp_names[imp_unit.group_id] == "Siege & Naval"

    # Deleting a group keeps its cards and moves them to Ungrouped (`group_id=None`)
    await delete_domain_group(db_session, dom.id, custom_grp.id, alice)
    refreshed = await get_domain_detail(db_session, dom.id, alice)
    refreshed_unit = next(c for c in refreshed.cards if c.id == unit_card.id)
    assert refreshed_unit.group_id is None


@pytest.mark.asyncio
async def test_four_tier_permissions_and_rbac(
    db_session: AsyncSession, create_test_user, test_admin
):
    owner_u = await create_test_user(username="alice", email="alice@example.com")
    viewer_u = await create_test_user(username="bob", email="bob@example.com")
    editor_u = await create_test_user(username="carol", email="carol@example.com")
    stranger_u = await create_test_user(username="dave", email="dave@example.com")

    alice = UserContext.from_user(owner_u)
    bob = UserContext.from_user(viewer_u)
    carol = UserContext.from_user(editor_u)
    dave = UserContext.from_user(stranger_u)
    admin = UserContext.from_user(test_admin)

    dom = await create_domain(
        db_session, alice, DomainCreate(name="Secret Keep", domain_type="stronghold")
    )

    # 1. Private: invisible to others, accessible to owner & admin
    assert await list_domains_visible_to(db_session, dave) == []
    with pytest.raises(DomainServiceError) as exc_info:
        await get_domain_detail(db_session, dom.id, dave)
    assert exc_info.value.status_code == 403

    admin_view = await get_domain_detail(db_session, dom.id, admin)
    assert admin_view.my_permission == "owner"

    # 2. Invite Bob as viewer (case-insensitive username) and Carol as editor
    bob_share = await upsert_domain_share(
        db_session, dom.id, DomainShareUpsert(username="BOB", permission="view"), alice
    )
    assert bob_share.username == "bob"
    assert bob_share.permission == "view"

    await upsert_domain_share(
        db_session, dom.id, DomainShareUpsert(username="carol", permission="edit"), alice
    )

    # Viewer can see & copy, but cannot edit
    bob_list = await list_domains_visible_to(db_session, bob)
    assert [d.id for d in bob_list] == [dom.id]
    assert bob_list[0].my_permission == "view"

    bob_detail = await get_domain_detail(db_session, dom.id, bob)
    assert bob_detail.shares == []  # non-owners never see collaborator roster
    with pytest.raises(DomainServiceError) as exc_info:
        await create_domain_card(
            db_session, dom.id, DomainCardCreate(title="Sneaky"), bob
        )
    assert exc_info.value.status_code == 403

    # Editor can add/edit/reorder/delete cards and edit header, but cannot manage shares/visibility/delete domain
    carol_detail = await get_domain_detail(db_session, dom.id, carol)
    assert carol_detail.my_permission == "edit"
    added = await create_domain_card(
        db_session, dom.id, DomainCardCreate(title="Watchtower", category="Defense"), carol
    )
    assert added.updated_by_username == "carol"

    with pytest.raises(DomainServiceError) as exc_info:
        await set_domain_visibility(db_session, dom.id, "public_view", carol)
    assert exc_info.value.status_code == 403

    with pytest.raises(DomainServiceError) as exc_info:
        await list_domain_shares(db_session, dom.id, carol)
    assert exc_info.value.status_code == 403

    with pytest.raises(DomainServiceError) as exc_info:
        await delete_domain(db_session, dom.id, carol)
    assert exc_info.value.status_code == 403

    # 3. Viewable by All: Dave can now see & copy, still read-only
    await set_domain_visibility(db_session, dom.id, "public_view", alice)
    dave_list = await list_domains_visible_to(db_session, dave)
    assert [d.id for d in dave_list] == [dom.id]
    assert dave_list[0].my_permission == "view"

    copied = await copy_domain(db_session, dom.id, dave)
    assert copied.owner_id == dave.id
    assert copied.visibility == "private"
    assert copied.shares == []
    assert len(copied.cards) == len(carol_detail.cards) + 1

    # 4. Revoke Carol's share & switch back to private -> Carol loses access
    await remove_domain_share(db_session, dom.id, editor_u.id, alice)
    await set_domain_visibility(db_session, dom.id, "private", alice)
    with pytest.raises(DomainServiceError) as exc_info:
        await get_domain_detail(db_session, dom.id, carol)
    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_conflict_free_collaboration_and_occ(
    db_session: AsyncSession, create_test_user
):
    alice_row = await create_test_user(username="alice_occ", email="a_occ@example.com")
    bob_row = await create_test_user(username="bob_occ", email="b_occ@example.com")
    alice = UserContext.from_user(alice_row)
    bob = UserContext.from_user(bob_row)

    dom = await create_domain(
        db_session, alice, DomainCreate(name="Shared Bastion", domain_type="bastion")
    )
    await upsert_domain_share(
        db_session, dom.id, DomainShareUpsert(username="bob_occ", permission="edit"), alice
    )
    card_a, card_b = dom.cards[0], dom.cards[1]

    # Scenario 1: Alice edits card A while Bob edits card B -> zero conflict!
    upd_a = await update_domain_card(
        db_session,
        dom.id,
        card_a.id,
        DomainCardUpdate(expected_version=card_a.version, title="Grand Quarters"),
        alice,
    )
    upd_b = await update_domain_card(
        db_session,
        dom.id,
        card_b.id,
        DomainCardUpdate(expected_version=card_b.version, title="Arcane Forge"),
        bob,
    )
    assert upd_a.version == 2 and upd_a.title == "Grand Quarters"
    assert upd_b.version == 2 and upd_b.title == "Arcane Forge"

    # Scenario 2: Reordering cards does NOT bump content versions
    reordered = await reorder_domain_cards(db_session, dom.id, [card_b.id, card_a.id], alice)
    assert [c.id for c in reordered] == [card_b.id, card_a.id]
    assert reordered[0].version == 2

    # Scenario 3: Both Alice and Bob edit card A from v2 -> Bob gets 409 Conflict with Alice's latest
    alice_v3 = await update_domain_card(
        db_session,
        dom.id,
        card_a.id,
        DomainCardUpdate(expected_version=2, body_md="Alice added fireplace."),
        alice,
    )
    assert alice_v3.version == 3

    with pytest.raises(DomainConflictError) as conflict_exc:
        await update_domain_card(
            db_session,
            dom.id,
            card_a.id,
            DomainCardUpdate(expected_version=2, body_md="Bob added balcony."),
            bob,
        )
    assert conflict_exc.value.status_code == 409
    assert conflict_exc.value.latest["version"] == 3
    assert conflict_exc.value.latest["updated_by_username"] == "alice_occ"
    assert conflict_exc.value.latest["body_md"] == "Alice added fireplace."

    # Bob resolves by retrying with latest_version=3
    bob_v4 = await update_domain_card(
        db_session,
        dom.id,
        card_a.id,
        DomainCardUpdate(expected_version=3, body_md="Merged: fireplace + balcony."),
        bob,
    )
    assert bob_v4.version == 4

    # Scenario 4: Header OCC conflict + targeted stat counter adjustment
    hdr_v2 = await update_domain_header(
        db_session,
        dom.id,
        DomainUpdate(expected_version=dom.version, location="Neverwinter"),
        alice,
    )
    assert hdr_v2.version == 2

    with pytest.raises(DomainConflictError) as hdr_conflict:
        await update_domain_header(
            db_session,
            dom.id,
            DomainUpdate(expected_version=1, location="Luskan"),
            bob,
        )
    assert hdr_conflict.value.latest["location"] == "Neverwinter"

    defenders_pill = next(s for s in hdr_v2.header_stats if s.label == "Defenders")
    after_adj = await adjust_domain_stat(db_session, dom.id, defenders_pill.id, 3, bob)
    updated_pill = next(s for s in after_adj.header_stats if s.id == defenders_pill.id)
    assert updated_pill.value == 3


@pytest.mark.asyncio
async def test_export_import_sanitizes_and_resets_visibility(
    db_session: AsyncSession, create_test_user
):
    u1 = UserContext.from_user(await create_test_user(username="exporter", email="e@example.com"))
    u2 = UserContext.from_user(await create_test_user(username="importer", email="i@example.com"))

    dom = await create_domain(
        db_session,
        u1,
        DomainCreate(
            name="Foolshope / Port",
            domain_type="town",
            location="Coast",
            visibility="public_view",
        ),
    )
    envelope = await export_domain(db_session, dom.id, u1)
    assert envelope["version"] == 2
    assert "owner_id" not in envelope["domain"]
    assert "visibility" not in envelope["domain"]
    assert export_domain_filename(dom.name) == "Foolshope_Port.domain.json"

    imported = await import_domain(db_session, envelope, u2)
    assert imported.owner_id == u2.id
    assert imported.visibility == "private"
    assert len(imported.cards) == len(dom.cards)
    assert len(imported.header_stats) == len(dom.header_stats)

    # Verify XSS payloads in Markdown are stripped by server-side sanitizer
    dirty = '<script>alert(1)</script><form><input></form><img src=x onerror=alert(1)><p>Safe</p>'
    cleaned = sanitize_markdown_html(dirty)
    assert "<script" not in cleaned
    assert "<form" not in cleaned
    assert "<img" not in cleaned
    assert "Safe" in cleaned


@pytest.mark.asyncio
async def test_domain_sync_hub_presence_and_disconnect():
    hub = DomainSyncHub()

    class _FakeClient:
        def __init__(self, cid: str):
            self.id = cid
            self._cbs = []

        def on_disconnect(self, fn):
            self._cbs.append(fn)

        def disconnect(self):
            for fn in list(self._cbs):
                fn()

    c1 = _FakeClient("c1")
    c2 = _FakeClient("c2")

    async def _noop(ev, actor, payload):
        return None

    hub.subscribe("dom-1", c1, user_id="u1", username="alice", on_event=_noop)
    hub.subscribe("dom-1", c2, user_id="u2", username="bob", on_event=_noop)

    assert hub.get_viewers("dom-1", exclude_client_id="c1") == ["bob"]
    hub.set_editing_card("dom-1", "c1", "card-42")
    assert hub.get_card_editors("dom-1", exclude_client_id="c2") == {"card-42": ["alice"]}

    c1.disconnect()
    assert hub.get_viewers("dom-1", exclude_client_id="c2") == []
    assert hub.get_card_editors("dom-1", exclude_client_id="c2") == {}
