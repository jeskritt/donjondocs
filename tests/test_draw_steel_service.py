"""Integration tests for Draw Steel hero creation, combat/respite mechanics, export v8, backup v8, and REST routes."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.cards import CharacterCard, GlobalCard
from app.rule_systems import SheetStyle
from app.schemas.cards import CharacterCardCreate, GlobalCardCreate
from app.services.backup_service import BACKUP_VERSION, RestoreMode, create_backup, restore_backup
from app.services.card_service import create_character_card, create_global_card, list_character_cards
from app.services.character_io import EXPORT_VERSION
from app.services.character_service import (
    create_character,
    export_character,
    import_character,
    rest_character,
)
from app.user_context import UserContext


@pytest.mark.asyncio
async def test_draw_steel_creation_with_kit_and_mechanics_lifecycle(db_session, test_user):
    user = UserContext.from_user(test_user)

    # Seed a Kit and its Signature Ability into global_cards
    db_session.add_all(
        [
            GlobalCard(
                source=SheetStyle.DRAW_STEEL.value,
                card_type="kit",
                subtype="Magic",
                category="Kit",
                title="Arcane Archer",
                meta={
                    "kit_type": "Magic",
                    "equipment_text": "No armor, bow",
                    "speed_bonus": 1,
                    "disengage_bonus": 1,
                    "ranged_damage_bonus": "+2/+2/+2",
                    "ranged_distance_bonus": 10,
                    "signature_ability_title": "Exploding Arrow",
                },
                body_md="Exploding magical arrows.",
                owner_id=None,
            ),
            GlobalCard(
                source=SheetStyle.DRAW_STEEL.value,
                card_type="ability",
                subtype="Main Action",
                category="Kit: Arcane Archer",
                title="Exploding Arrow",
                level=1,
                cost="Signature",
                tags=["Magic", "Ranged", "Strike", "Weapon"],
                meta={"action_type": "Main Action", "distance": "Ranged 15", "target": "One creature"},
                body_md="Splash fire damage.",
                owner_id=None,
            ),
        ]
    )
    await db_session.commit()

    hero = await create_character(
        db_session,
        "Aelar",
        SheetStyle.DRAW_STEEL,
        user,
        hero_class="Shadow",
        subclass="Black Ash",
        ancestry="High Elf",
        level=2,
        kit_name="Arcane Archer",
    )
    assert hero.style == SheetStyle.DRAW_STEEL
    # Shadow starts 18 + 6*(2-1) = 24 base stamina
    assert hero.character_data["stamina_max"] == 24
    assert hero.character_data["heroic_resource_name"] == "Insight"
    assert len(hero.character_data["modifiers"]) == 1
    assert hero.character_data["modifiers"][0]["name"] == "Arcane Archer"

    # Starter pinned cards include Melee Free Strike, Ranged Free Strike, AND Exploding Arrow!
    cards = await list_character_cards(db_session, hero.id, user)
    assert {c.title for c in cards} == {"Melee Free Strike", "Ranged Free Strike", "Exploding Arrow"}

    # Simulate combat: gain 2 victories, start combat -> Insight = 2, take damage, catch breath, end combat, respite
    hero.character_data = {**hero.character_data, "victories": 2, "stamina_current": 10, "surges": 3}
    await db_session.commit()

    after_start = await rest_character(db_session, hero.id, "start_combat", {}, user)
    assert after_start.character_data["heroic_resource_current"] == 2

    after_cb = await rest_character(db_session, hero.id, "catch_breath", {}, user)
    # Recovery Value = 24 // 3 = 8 -> 10 + 8 = 18; Recoveries 8 -> 7
    assert after_cb.character_data["stamina_current"] == 18
    assert after_cb.character_data["recoveries_current"] == 7

    after_end = await rest_character(db_session, hero.id, "end_combat", {"add_victory": True}, user)
    assert after_end.character_data["heroic_resource_current"] == 0
    assert after_end.character_data["surges"] == 0
    assert after_end.character_data["victories"] == 3

    after_respite = await rest_character(db_session, hero.id, "respite", {}, user)
    assert after_respite.character_data["stamina_current"] == 24
    assert after_respite.character_data["recoveries_current"] == 8
    assert after_respite.character_data["victories"] == 0
    assert after_respite.character_data["xp"] == 3


@pytest.mark.asyncio
async def test_draw_steel_export_import_v8_round_trip(db_session, test_user):
    user = UserContext.from_user(test_user)
    hero = await create_character(db_session, "Korrak", SheetStyle.DRAW_STEEL, user, hero_class="Fury")
    await create_character_card(
        db_session,
        hero.id,
        CharacterCardCreate(
            card_type="title",
            subtype="1st Echelon",
            category="1st Echelon",
            title="Slayer of the Tomb",
            body_md="Awarded after Delian Tomb.",
            zone="deck",
        ),
        user,
    )

    exported = await export_character(db_session, hero.id, user)
    assert exported["version"] == EXPORT_VERSION == 8
    assert exported["style"] == SheetStyle.DRAW_STEEL.value
    assert len(exported["cards"]) == 3  # 2 free strikes + custom title

    reimported = await import_character(
        db_session,
        "Korrak Copy",
        SheetStyle.DRAW_STEEL,
        exported["character_data"],
        user,
        version=exported["version"],
        allies=exported["allies"],
        notes=exported["notes"],
        cards=exported["cards"],
    )
    assert reimported.id != hero.id
    re_cards = await list_character_cards(db_session, reimported.id, user)
    assert len(re_cards) == 3
    assert any(c.title == "Slayer of the Tomb" for c in re_cards)


@pytest.mark.asyncio
async def test_backup_v8_round_trip_with_character_cards_and_custom_global_cards(
    db_session, test_user, tmp_path
):
    from sqlalchemy.ext.asyncio import create_async_engine
    from app.database import Base

    assert BACKUP_VERSION == 8
    user = UserContext.from_user(test_user)

    # Seed one official card (excluded from backup) and one custom DM card (included)
    db_session.add(
        GlobalCard(
            source=SheetStyle.DRAW_STEEL.value,
            card_type="perk",
            title="Official Seeded Perk",
            owner_id=None,
        )
    )
    await db_session.commit()

    await create_global_card(
        db_session,
        user,
        GlobalCardCreate(
            source=SheetStyle.DRAW_STEEL.value,
            card_type="treasure",
            subtype="Trinket",
            title="Amulet of the Director",
            body_md="Custom treasure.",
            is_public=True,
        ),
    )
    hero = await create_character(db_session, "Backup Hero", SheetStyle.DRAW_STEEL, user)
    assert hero.id

    env = await create_backup(db_session)
    assert env.backup_version == 8
    assert len(env.character_addons["character_cards"]) == 2
    assert len(env.user_globals["global_cards"]) == 1
    assert env.user_globals["global_cards"][0]["title"] == "Amulet of the Director"

    # Restore into a fresh DB and verify rows exist
    target_engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with target_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(target_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as target:
        report = await restore_backup(target, env, mode=RestoreMode.MERGE)
        assert report.character_addons_inserted == 2
        assert report.user_globals_inserted == 1
        restored_cards = (await target.execute(select(CharacterCard))).scalars().all()
        assert len(restored_cards) == 2
        restored_globals = (await target.execute(select(GlobalCard))).scalars().all()
        assert len(restored_globals) == 1
        assert restored_globals[0].title == "Amulet of the Director"
    await target_engine.dispose()
