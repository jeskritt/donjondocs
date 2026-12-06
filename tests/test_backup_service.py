"""
Tests for app.services.backup_service.

Covers:
- Round-trip: source DB → envelope → fresh target DB matches the source.
- Excludes CSV-style globals (rows where owner_id IS NULL).
- Dry-run: validation + counts succeed but the target DB is unchanged.
- Merge mode preserves untouched rows in the target.
- Replace mode wipes the target and loads only what's in the envelope.
- Alembic revision mismatch rejects without --force.
- Invalid character_data aborts the whole restore (no partial writes).
"""

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base
from app.models import char_sheet as global_models
from app.models.character import CharacterRecord
from app.models.character_addons import CharacterAlly, CharacterNote
from app.models.creature import Creature
from app.models.user import User
from app.schemas.ally import AllyCreate
from app.schemas.char_sheet_global import SheetStyle
from app.schemas.char_sheet_specific import CharacterClassEntry
from app.schemas.creature import CreatureCreate
from app.schemas.note import NoteCreate
from app.security import hash_password
from app.services.ally_service import create_ally
from app.services.backup_service import (
    BackupServiceError,
    RestoreMode,
    create_backup,
    restore_backup,
)
from app.services.character_service import create_character
from app.services.creature_service import create_creature
from app.services.note_service import create_note
from app.user_roles import UserRole


def _default_classes() -> list[CharacterClassEntry]:
    return [CharacterClassEntry(name="Fighter", level=1)]


@pytest_asyncio.fixture
async def seed_user(db_session) -> User:
    """A standard user that owns characters and custom globals in the source DB."""
    user = User(
        username="backup_owner",
        email="owner@test.com",
        hashed_password=hash_password("Pass123!"),
        role=UserRole.STANDARD,
    )
    db_session.add(user)
    await db_session.flush()
    await db_session.refresh(user)
    return user


@pytest_asyncio.fixture
async def seed_character(db_session, seed_user) -> CharacterRecord:
    return await create_character(
        db_session, "Tharivol", SheetStyle.DND5E, seed_user,
        classes=_default_classes(),
    )


@pytest_asyncio.fixture
async def seed_custom_item(db_session, seed_user) -> global_models.GlobalItem:
    """A user-owned global row — must appear in the backup."""
    item = global_models.GlobalItem(
        name="Sunblade of Tharivol",
        source="homebrew",
        owner_id=seed_user.id,
    )
    db_session.add(item)
    await db_session.flush()
    await db_session.refresh(item)
    return item


@pytest_asyncio.fixture
async def seed_creature(db_session, seed_user) -> Creature:
    """A user-owned creature — must appear in the backup (BACKUP_VERSION 3).

    Shipped public with a 2-column layout so restore can assert those
    columns survive verbatim (backup/restore must not reset is_public the
    way import/copy do).
    """
    return await create_creature(
        db_session, seed_user,
        CreatureCreate(
            name="Ancient Red Dragon", body_md="**AC** 22",
            creature_type="Dragon", size="Gargantuan", challenge_rating="24",
            is_public=True, columns=2,
        ),
    )


@pytest_asyncio.fixture
async def seed_csv_item(db_session) -> global_models.GlobalItem:
    """A bulk-rule global row (owner_id IS NULL) — must NOT appear in the backup."""
    item = global_models.GlobalItem(
        name="Longsword",
        source="SRD",
        owner_id=None,
    )
    db_session.add(item)
    await db_session.flush()
    await db_session.refresh(item)
    return item


@pytest_asyncio.fixture
async def target_engine():
    """Independent in-memory engine that plays the role of a restore target."""
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def target_session(target_engine) -> AsyncSession:
    factory = async_sessionmaker(target_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session


async def _new_session(engine) -> AsyncSession:
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return factory()


@pytest.mark.asyncio
async def test_backup_round_trip(
    db_session, target_engine,
    seed_user, seed_character, seed_custom_item, seed_csv_item, seed_creature,
):
    """End-to-end: source → envelope → target. Rows match; CSV globals excluded.
    Also seeds allies + notes so addon round-trip is covered, and a creature so
    the BACKUP_VERSION 3 creature bucket is covered.
    """
    # Add per-character addons so the round-trip exercises BACKUP_VERSION 2.
    seeded_ally = await create_ally(
        db_session, seed_character.id,
        AllyCreate(name="Goblin", ally_type="Stat Block", body_md="**HP** 7"),
        seed_user,
    )
    seeded_note = await create_note(
        db_session, seed_character.id,
        NoteCreate(title="Plot Hook", body_md="Find the **artifact**."),
        seed_user,
    )

    # Source side: db_session is already populated by fixtures.
    await db_session.commit()
    envelope = await create_backup(db_session)

    # Sanity: CSV-style global must not be in the envelope.
    backed_items = envelope.user_globals["global_item"]
    assert all(row["owner_id"] is not None for row in backed_items)
    assert any(row["name"] == "Sunblade of Tharivol" for row in backed_items)
    assert not any(row["name"] == "Longsword" for row in backed_items)

    # Sanity: addon buckets present and populated.
    assert envelope.backup_version == 7
    assert len(envelope.character_addons["character_allies"]) == 1
    assert len(envelope.character_addons["character_notes"]) == 1

    # Sanity: creature bucket present and populated.
    assert len(envelope.creatures) == 1
    assert envelope.creatures[0]["name"] == "Ancient Red Dragon"

    # Restore into the empty target engine.
    factory = async_sessionmaker(target_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as target:
        report = await restore_backup(target, envelope, mode=RestoreMode.MERGE)
        assert report.users_inserted == 1
        assert report.characters_inserted == 1
        assert report.user_globals_inserted == 1
        assert report.character_addons_inserted == 2  # 1 ally + 1 note
        assert report.creatures_inserted == 1

    # Verify in a fresh session so we read committed state.
    async with factory() as verify:
        users = (await verify.execute(select(User))).scalars().all()
        chars = (await verify.execute(select(CharacterRecord))).scalars().all()
        items = (await verify.execute(select(global_models.GlobalItem))).scalars().all()
        allies = (await verify.execute(select(CharacterAlly))).scalars().all()
        notes = (await verify.execute(select(CharacterNote))).scalars().all()
        creatures = (await verify.execute(select(Creature))).scalars().all()

    assert {u.id for u in users} == {seed_user.id}
    assert users[0].email == seed_user.email
    assert users[0].hashed_password == seed_user.hashed_password
    assert {c.id for c in chars} == {seed_character.id}
    assert chars[0].name == "Tharivol"
    assert chars[0].character_data["name"] == "Tharivol"
    assert {i.id for i in items} == {seed_custom_item.id}
    # Addons keep their original ids on restore (upsert by PK), so we can
    # round-trip a backup file without invalidating links/references.
    assert {a.id for a in allies} == {seeded_ally.id}
    assert allies[0].body_md == "**HP** 7"
    assert {n.id for n in notes} == {seeded_note.id}
    assert notes[0].body_md == "Find the **artifact**."
    # Creature round-trips with its id and is_public/columns preserved verbatim
    # (backup/restore is a faithful snapshot, unlike import/copy which reset
    # is_public to False).
    assert {c.id for c in creatures} == {seed_creature.id}
    assert creatures[0].is_public is True
    assert creatures[0].columns == 2


@pytest.mark.asyncio
async def test_v1_backup_envelope_loads_with_empty_addons(
    db_session, target_engine, seed_user, seed_character,
):
    """A backup file produced by the v1 codebase (no `character_addons`
    key) must restore cleanly — the field defaults to an empty dict."""
    await db_session.commit()
    envelope = await create_backup(db_session)
    # Simulate a v1 backup by stripping the v2-only buckets and re-shaping.
    envelope.backup_version = 1
    envelope.character_addons = {}

    factory = async_sessionmaker(target_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as target:
        report = await restore_backup(target, envelope, mode=RestoreMode.MERGE)
        assert report.character_addons_inserted == 0

    async with factory() as verify:
        allies = (await verify.execute(select(CharacterAlly))).scalars().all()
    assert allies == []


@pytest.mark.asyncio
async def test_pre_v3_backup_envelope_loads_with_empty_creatures(
    db_session, target_engine, seed_user, seed_character, seed_creature,
):
    """A pre-v3 backup file (no `creatures` key) must restore cleanly — the
    field defaults to an empty list, so no creatures are inserted."""
    await db_session.commit()
    envelope = await create_backup(db_session)
    # Simulate a pre-v3 backup by stripping the v3-only creature bucket.
    envelope.backup_version = 2
    envelope.creatures = []

    factory = async_sessionmaker(target_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as target:
        report = await restore_backup(target, envelope, mode=RestoreMode.MERGE)
        assert report.creatures_inserted == 0

    async with factory() as verify:
        creatures = (await verify.execute(select(Creature))).scalars().all()
    assert creatures == []


@pytest.mark.asyncio
async def test_restore_dry_run_does_not_write(
    db_session, target_engine, seed_user, seed_character,
):
    """--dry-run validates and counts but rolls back, so the target stays empty."""
    await db_session.commit()
    envelope = await create_backup(db_session)

    factory = async_sessionmaker(target_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as target:
        report = await restore_backup(target, envelope, mode=RestoreMode.MERGE, dry_run=True)
        # Counts reflect what *would* have happened.
        assert report.users_inserted == 1
        assert report.characters_inserted == 1

    async with factory() as verify:
        users = (await verify.execute(select(User))).scalars().all()
        chars = (await verify.execute(select(CharacterRecord))).scalars().all()

    assert users == []
    assert chars == []


@pytest.mark.asyncio
async def test_restore_merge_preserves_untouched_rows(
    db_session, target_engine, seed_user, seed_character,
):
    """Merge mode must not delete rows in the target that aren't in the envelope."""
    await db_session.commit()
    envelope = await create_backup(db_session)

    factory = async_sessionmaker(target_engine, class_=AsyncSession, expire_on_commit=False)

    # Pre-seed the target with an unrelated user that the envelope does NOT contain.
    async with factory() as target:
        existing = User(
            username="prior",
            email="prior@test.com",
            hashed_password=hash_password("Other123!"),
            role=UserRole.STANDARD,
        )
        target.add(existing)
        await target.commit()
        prior_id = existing.id

    async with factory() as target:
        await restore_backup(target, envelope, mode=RestoreMode.MERGE)

    async with factory() as verify:
        users = (await verify.execute(select(User))).scalars().all()

    user_ids = {u.id for u in users}
    assert prior_id in user_ids
    assert seed_user.id in user_ids


@pytest.mark.asyncio
async def test_restore_replace_wipes_and_loads(
    db_session, target_engine, seed_user, seed_character, seed_creature,
):
    """Replace mode wipes user-data tables (including creatures) before loading."""
    await db_session.commit()
    envelope = await create_backup(db_session)

    factory = async_sessionmaker(target_engine, class_=AsyncSession, expire_on_commit=False)

    async with factory() as target:
        existing = User(
            username="prior",
            email="prior@test.com",
            hashed_password=hash_password("Other123!"),
            role=UserRole.STANDARD,
        )
        target.add(existing)
        await target.flush()
        # A creature owned by the prior user must be wiped by REPLACE.
        target.add(Creature(owner_id=existing.id, name="Stale Goblin"))
        await target.commit()

    async with factory() as target:
        report = await restore_backup(target, envelope, mode=RestoreMode.REPLACE)
        assert report.creatures_inserted == 1

    async with factory() as verify:
        users = (await verify.execute(select(User))).scalars().all()
        creatures = (await verify.execute(select(Creature))).scalars().all()

    assert {u.id for u in users} == {seed_user.id}
    # Only the envelope's creature survives; the prior user's is gone.
    assert {c.id for c in creatures} == {seed_creature.id}


@pytest.mark.asyncio
async def test_restore_rejects_alembic_mismatch(
    db_session, target_engine, seed_user, seed_character,
):
    """Without --force, a mismatched alembic_revision must abort the restore."""
    await db_session.commit()
    envelope = await create_backup(db_session)
    # Both DBs are unstamped (None). Forge a non-None backup rev to trigger mismatch.
    envelope.alembic_revision = "deadbeef00"

    factory = async_sessionmaker(target_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as target:
        with pytest.raises(BackupServiceError, match="Alembic revision mismatch"):
            await restore_backup(target, envelope, mode=RestoreMode.MERGE)

    # And --force lets it through.
    async with factory() as target:
        report = await restore_backup(target, envelope, mode=RestoreMode.MERGE, force=True)
        assert report.users_inserted == 1


@pytest.mark.asyncio
async def test_restore_rejects_invalid_character_data(
    db_session, target_engine, seed_user, seed_character,
):
    """A corrupt character_data blob aborts the whole restore — no partial writes."""
    await db_session.commit()
    envelope = await create_backup(db_session)
    # Wipe the blob so the Character schema rejects it.
    envelope.characters[0]["character_data"] = {"this": "is not a character"}

    factory = async_sessionmaker(target_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as target:
        with pytest.raises(BackupServiceError, match="Invalid character_data"):
            await restore_backup(target, envelope, mode=RestoreMode.MERGE)

    # Pre-validation runs before any writes, so target stays empty.
    async with factory() as verify:
        users = (await verify.execute(select(User))).scalars().all()
        chars = (await verify.execute(select(CharacterRecord))).scalars().all()
    assert users == []
    assert chars == []


@pytest.mark.asyncio
async def test_restore_rejects_invalid_combat_encounter_state(
    db_session, target_engine, seed_user,
):
    """A corrupt combat encounter state_data blob aborts restore with zero partial writes."""
    from app.models.combat import CombatEncounter
    from app.schemas.combat import EncounterCreate
    from app.services.combat_service import create_encounter
    from app.user_context import UserContext

    await create_encounter(
        db_session,
        UserContext.from_user(seed_user),
        EncounterCreate(name="Ambush"),
    )
    envelope = await create_backup(db_session)
    assert len(envelope.combat_encounters) == 1
    envelope.combat_encounters[0]["state_data"] = {"mode": "not-a-valid-mode", "round": -5}

    factory = async_sessionmaker(target_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as target:
        with pytest.raises(BackupServiceError, match="Invalid combat encounter state_data"):
            await restore_backup(target, envelope, mode=RestoreMode.MERGE)

    async with factory() as verify:
        users = (await verify.execute(select(User))).scalars().all()
        encounters = (await verify.execute(select(CombatEncounter))).scalars().all()
    assert users == []
    assert encounters == []


@pytest.mark.asyncio
async def test_pre_v5_backup_envelope_loads_with_empty_combat(
    db_session, target_engine, seed_user,
):
    """A v3/v4 backup envelope lacking combat buckets still restores cleanly."""
    from app.services.backup_service import BackupEnvelope

    await db_session.commit()
    full = await create_backup(db_session)
    raw = full.model_dump()
    raw["backup_version"] = 3
    raw.pop("combat_encounter_groups", None)
    raw.pop("combat_encounters", None)
    envelope = BackupEnvelope.model_validate(raw)
    assert envelope.combat_encounter_groups == []
    assert envelope.combat_encounters == []

    factory = async_sessionmaker(target_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as target:
        report = await restore_backup(target, envelope, mode=RestoreMode.MERGE)
        assert report.users_inserted == 1
        assert report.combat_encounter_groups_inserted == 0
        assert report.combat_encounters_inserted == 0


@pytest.mark.asyncio
async def test_backup_and_restore_domains_round_trip(
    db_session, target_engine, seed_user, create_test_user
):
    """BACKUP_VERSION 7 snapshots and restores domains, domain_card_groups, domain_cards, and domain_shares."""
    from app.models.domain import DomainCard, DomainCardGroup, DomainShare, DomainSheet
    from app.schemas.domain import DomainCreate, DomainShareUpsert
    from app.services.backup_service import BACKUP_VERSION, BackupEnvelope
    from app.services.domain_service import create_domain, upsert_domain_share
    from app.user_context import UserContext

    assert BACKUP_VERSION == 7
    collab = await create_test_user(username="dom_collab", email="dom_collab@test.com")
    owner_ctx = UserContext.from_user(seed_user)

    dom = await create_domain(
        db_session,
        owner_ctx,
        DomainCreate(
            name="Pinecaller Keep",
            domain_type="mcdm_kingdom",
            location="Foolshope",
            visibility="public_view",
        ),
    )
    await upsert_domain_share(
        db_session,
        dom.id,
        DomainShareUpsert(username="dom_collab", permission="edit"),
        owner_ctx,
    )

    envelope = await create_backup(db_session)
    assert envelope.backup_version == 7
    assert len(envelope.domains) == 1
    assert len(envelope.domain_card_groups) == len(dom.groups)
    assert len(envelope.domain_cards) == len(dom.cards)
    assert len(envelope.domain_shares) == 1

    factory = async_sessionmaker(target_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as target:
        report = await restore_backup(target, envelope, mode=RestoreMode.MERGE)
        assert report.domains_inserted == 1
        assert report.domain_card_groups_inserted == len(dom.groups)
        assert report.domain_cards_inserted == len(dom.cards)
        assert report.domain_shares_inserted == 1

    # REPLACE mode wipes and restores cleanly without FK errors.
    async with factory() as target:
        report2 = await restore_backup(target, envelope, mode=RestoreMode.REPLACE)
        assert report2.domains_inserted == 1
        assert report2.domain_card_groups_inserted == len(dom.groups)
        assert report2.domain_cards_inserted == len(dom.cards)
        assert report2.domain_shares_inserted == 1

    async with factory() as verify:
        doms = (await verify.execute(select(DomainSheet))).scalars().all()
        grps = (await verify.execute(select(DomainCardGroup))).scalars().all()
        cards = (await verify.execute(select(DomainCard))).scalars().all()
        shares = (await verify.execute(select(DomainShare))).scalars().all()
    assert len(doms) == 1 and doms[0].visibility == "public_view"
    assert len(grps) == len(dom.groups)
    assert len(cards) == len(dom.cards)
    assert len(shares) == 1 and shares[0].permission == "edit"

    # Backward compatibility: v6 envelope lacking domain_card_groups still restores cleanly.
    raw_v6 = envelope.model_dump()
    raw_v6["backup_version"] = 6
    raw_v6.pop("domain_card_groups", None)
    v6_env = BackupEnvelope.model_validate(raw_v6)
    assert v6_env.domain_card_groups == []

