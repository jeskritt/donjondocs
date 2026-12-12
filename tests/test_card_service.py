"""Unit & integration tests for the modular Card System (`card_service` + `/api/cards` + `/api/characters/{id}/cards`)."""

from __future__ import annotations

import pytest

from app.models.cards import GlobalCard
from app.rule_systems import SheetStyle, SystemFamily
from app.schemas.card_systems import CardSystemConfig, CardTypeSpec, CardZoneSpec, CARD_SYSTEM_CONFIGS
from app.schemas.cards import (
    CharacterCardCreate,
    CharacterCardUpdate,
    GlobalCardCreate,
    GlobalCardUpdate,
)
from app.services._errors import CardServiceError
from app.services.card_service import (
    add_card_from_catalog,
    create_character_card,
    create_global_card,
    delete_character_card,
    delete_global_card,
    duplicate_global_card,
    export_custom_card_pack,
    import_custom_card_pack,
    list_character_cards,
    list_global_cards,
    reorder_character_cards,
    reset_respite_card_uses,
    update_character_card,
    update_global_card,
)
from app.services.character_service import create_character
from app.user_context import UserContext


@pytest.mark.asyncio
async def test_global_card_rbac_public_dm_sharing_and_pack_io(db_session, test_user, create_test_user):
    dm = UserContext.from_user(test_user)
    player_row = await create_test_user(username="player1", email="player1@test.com")
    player = UserContext.from_user(player_row)

    # Seed one official read-only card
    official = GlobalCard(
        source=SheetStyle.DRAW_STEEL.value,
        card_type="ability",
        subtype="Main Action",
        category="Censor",
        title="Judgment",
        level=1,
        cost="Signature",
        tags=["Magic"],
        meta={"action_type": "Main Action"},
        body_md="Mark a foe.",
        reference="Draw Steel: Heroes",
        owner_id=None,
        is_public=False,
    )
    db_session.add(official)
    await db_session.commit()

    # Official card is visible to everyone, read-only, and duplicatable
    with pytest.raises(CardServiceError) as exc:
        await update_global_card(db_session, official.id, GlobalCardUpdate(title="Hacked"), dm)
    assert exc.value.status_code == 403

    cloned = await duplicate_global_card(db_session, official.id, dm, is_public=False)
    assert cloned.owner_id == dm.id
    assert "(Custom)" in cloned.title

    # DM creates a public adventure magic treasure and a private draft title
    pub_treasure = await create_global_card(
        db_session,
        dm,
        GlobalCardCreate(
            source=SheetStyle.DRAW_STEEL.value,
            card_type="treasure",
            subtype="Leveled Treasure",
            category="1st Echelon",
            title="Sunblade of Delian Tomb",
            level=1,
            tags=["Magic", "Weapon"],
            body_md="Deals +2 holy damage to undead.",
            reference="Delian Tomb",
            is_public=True,
        ),
    )
    priv_title = await create_global_card(
        db_session,
        dm,
        GlobalCardCreate(
            source=SheetStyle.DRAW_STEEL.value,
            card_type="title",
            subtype="1st Echelon",
            category="1st Echelon",
            title="Secret Guildmaster",
            body_md="DM eyes only.",
            is_public=False,
        ),
    )

    # Player sees official + public DM card, NOT private DM card
    player_visible = await list_global_cards(db_session, player, source=SheetStyle.DRAW_STEEL.value)
    vis_ids = {c.id for c in player_visible}
    assert official.id in vis_ids
    assert pub_treasure.id in vis_ids
    assert priv_title.id not in vis_ids

    # Player cannot edit or delete DM's public card
    with pytest.raises(CardServiceError) as exc2:
        await delete_global_card(db_session, pub_treasure.id, player)
    assert exc2.value.status_code == 403

    # Export & Import custom card pack
    pack = await export_custom_card_pack(db_session, dm, source=SheetStyle.DRAW_STEEL.value)
    assert len(pack["cards"]) == 3  # cloned + pub_treasure + priv_title
    imported = await import_custom_card_pack(db_session, pack, player, default_public=False)
    assert len(imported) == 3
    assert all(c.owner_id == player.id and c.is_public is False for c in imported)


@pytest.mark.asyncio
async def test_character_deck_crud_copy_from_catalog_reorder_and_respite_uses(db_session, test_user):
    user = UserContext.from_user(test_user)
    hero = await create_character(
        db_session,
        "Valkyrie",
        SheetStyle.DRAW_STEEL,
        user,
        hero_class="Fury",
        ancestry="Dwarf",
    )

    # Starter cards seeded (Melee + Ranged Free Strikes pinned)
    starter = await list_character_cards(db_session, hero.id, user)
    assert len(starter) == 2
    assert {c.title for c in starter} == {"Melee Free Strike", "Ranged Free Strike"}
    assert all(c.zone == "pinned" for c in starter)

    # Add consumable treasure from catalog -> auto-seeds uses 1/1
    potion = await create_global_card(
        db_session,
        user,
        GlobalCardCreate(
            source=SheetStyle.DRAW_STEEL.value,
            card_type="treasure",
            subtype="Consumable",
            category="1st Echelon",
            title="Healing Potion",
            level=1,
            body_md="Regain a Recovery.",
            is_public=False,
        ),
    )
    copied_potion = await add_card_from_catalog(db_session, hero.id, potion.id, user)
    assert copied_potion.uses_current == 1
    assert copied_potion.uses_max == 1
    assert copied_potion.is_custom is False

    # Create a custom per-respite ability and also save to library publicly
    custom_ab = await create_character_card(
        db_session,
        hero.id,
        CharacterCardCreate(
            card_type="ability",
            subtype="Maneuver",
            category="Homebrew",
            title="Battle Roar",
            cost="3 Ferocity",
            body_md="Allies gain +1 Surge.",
            zone="pinned",
            uses_current=0,
            uses_max=1,
        ),
        user,
        save_to_library=True,
        library_is_public=True,
        library_reference="Campaign Rewards",
    )
    assert custom_ab.source_card_id is not None

    # Spend the potion too
    await update_character_card(db_session, copied_potion.id, CharacterCardUpdate(uses_current=0), user)

    # Respite refills non-consumable tracked uses (Battle Roar) but NOT consumables (Healing Potion)
    refilled = await reset_respite_card_uses(db_session, hero.id, user)
    assert refilled == 1
    deck = {c.id: c for c in await list_character_cards(db_session, hero.id, user)}
    assert deck[custom_ab.id].uses_current == 1
    assert deck[copied_potion.id].uses_current == 0

    # Reorder deck
    new_order = [custom_ab.id, copied_potion.id, starter[1].id, starter[0].id]
    reordered = await reorder_character_cards(db_session, hero.id, new_order, user)
    assert [c.id for c in reordered] == new_order

    # Delete a card
    await delete_character_card(db_session, copied_potion.id, user)
    assert len(await list_character_cards(db_session, hero.id, user)) == 3


@pytest.mark.asyncio
async def test_zone_max_cap_enforcement_for_future_daggerheart_loadout(db_session, test_user, monkeypatch):
    """Verify CardZoneSpec.max_cards blocks exceeding a zone cap (e.g. Daggerheart 5-card Loadout)."""
    user = UserContext.from_user(test_user)
    hero = await create_character(db_session, "Capped Hero", SheetStyle.DRAW_STEEL, user)

    capped_cfg = CardSystemConfig(
        family=SystemFamily.DRAW_STEEL,
        style=SheetStyle.DRAW_STEEL,
        tab_label="Cards",
        pinned_strip_title="Loadout",
        pinned_zone_key="pinned",
        card_types=(CardTypeSpec(key="ability", label="Ability", icon="bolt", color="#E11D48"),),
        zones=(
            CardZoneSpec(key="pinned", label="Loadout", icon="push_pin", max_cards=2),
            CardZoneSpec(key="deck", label="Vault", icon="style", max_cards=None),
        ),
        subtype_options=(),
    )
    monkeypatch.setitem(CARD_SYSTEM_CONFIGS, SystemFamily.DRAW_STEEL, capped_cfg)

    # Hero already has 2 starter pinned cards -> adding a 3rd to "pinned" must raise 400
    with pytest.raises(CardServiceError) as exc:
        await create_character_card(
            db_session,
            hero.id,
            CharacterCardCreate(card_type="ability", title="Overflow Card", zone="pinned"),
            user,
        )
    assert exc.value.status_code == 400
    assert "full" in exc.value.message.lower()

    # Adding to "deck" (uncapped Vault) succeeds
    vault_card = await create_character_card(
        db_session,
        hero.id,
        CharacterCardCreate(card_type="ability", title="Vaulted Card", zone="deck"),
        user,
    )
    assert vault_card.zone == "deck"


@pytest.mark.asyncio
async def test_card_rest_routes_end_to_end(client, db_session, test_user):
    """Exercise `/api/cards`, `/api/characters/{id}/cards`, and `/api/character-cards/{id}` over HTTP."""
    from tests.conftest import auth_cookies

    user = UserContext.from_user(test_user)
    hero = await create_character(db_session, "API Hero", SheetStyle.DRAW_STEEL, user)

    client.cookies = auth_cookies(test_user)
    r_create = await client.post(
        "/api/cards/",
        json={
            "source": SheetStyle.DRAW_STEEL.value,
            "card_type": "treasure",
            "subtype": "Trinket",
            "category": "1st Echelon",
            "title": "Ring of Steel",
            "body_md": "+1 Stability.",
            "is_public": True,
        },
    )
    assert r_create.status_code == 201, r_create.text
    gcard_id = r_create.json()["id"]

    r_list = await client.get("/api/cards/", params={"source": SheetStyle.DRAW_STEEL.value})
    assert r_list.status_code == 200
    assert any(c["id"] == gcard_id for c in r_list.json())

    r_add = await client.post(f"/api/characters/{hero.id}/cards/from-catalog/{gcard_id}?zone=pinned")
    assert r_add.status_code == 201, r_add.text
    ccard_id = r_add.json()["id"]
    assert r_add.json()["zone"] == "pinned"

    r_patch = await client.patch(f"/api/character-cards/{ccard_id}", json={"zone": "deck"})
    assert r_patch.status_code == 200
    assert r_patch.json()["zone"] == "deck"

    r_rest = await client.post(f"/api/characters/{hero.id}/rest", json={"kind": "respite", "options": {}})
    assert r_rest.status_code == 200
    assert "stamina_current" in r_rest.json()

    r_del = await client.delete(f"/api/character-cards/{ccard_id}")
    assert r_del.status_code == 204

