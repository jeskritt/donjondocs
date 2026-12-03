"""Unit & integration tests for DebouncedSaver and single-query fast save paths."""

from __future__ import annotations

import asyncio

import pytest

from app.models.user import User
from app.rule_systems import SheetStyle
from app.schemas.char_sheet_specific import CharacterClassEntry
from app.schemas.combat import CombatEncounterState, Combatant, EncounterCreate
from app.security import hash_password
from app.services.character_service import (
    CharacterServiceError,
    create_character,
    get_character,
    merge_character_updates_local,
    save_character_data_fast,
)
from app.services.combat_service import (
    CombatServiceError,
    create_encounter,
    get_encounter,
    save_encounter_state_fast,
)
from app.ui.debounced_saver import (
    DebouncedSaver,
    flush_pending_prefix,
    flush_pending_saver,
)
from app.user_context import UserContext
from app.user_roles import UserRole


@pytest.mark.asyncio
async def test_debounced_saver_coalesces_rapid_edits_and_flushes_on_barrier():
    writes: list[int] = []
    statuses: list[str] = []

    async def persist(val: int) -> None:
        await asyncio.sleep(0.02)
        writes.append(val)

    saver = DebouncedSaver(
        key="combat:test-1",
        persist_fn=persist,
        debounce_seconds=0.15,
        max_wait_seconds=1.0,
        on_status=lambda s, _err: statuses.append(s),
    )
    try:
        # 5 rapid clicks should coalesce into ONE single write of value 5.
        for i in range(1, 6):
            saver.schedule(i)
        assert saver.is_dirty
        assert writes == []

        # Calling the reload barrier flushes immediately before the debounce timer fires.
        await flush_pending_saver("combat:test-1")
        assert writes == [5]
        assert not saver.is_dirty
        assert saver.status == "saved"
    finally:
        saver.dispose()


@pytest.mark.asyncio
async def test_debounced_saver_recovers_from_transient_error_on_retry():
    attempts = 0
    saved: list[str] = []

    async def flaky_persist(val: str) -> None:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("transient network drop")
        saved.append(val)

    errors: list[str | None] = []
    saver = DebouncedSaver(
        key="char:flaky",
        persist_fn=flaky_persist,
        debounce_seconds=0.05,
        on_status=lambda s, err: errors.append(err) if s == "error" else None,
    )
    try:
        saver.schedule("v1")
        ok = await saver.flush_now()
        assert not ok
        assert saver.is_dirty
        assert saver.status == "error"
        assert errors and "transient network drop" in (errors[-1] or "")

        # Retry succeeds cleanly and clears dirty flag.
        ok_retry = await saver.flush_now()
        assert ok_retry
        assert not saver.is_dirty
        assert saver.status == "saved"
        assert saved == ["v1"]
    finally:
        saver.dispose()


@pytest.mark.asyncio
async def test_debounced_saver_prefix_flush():
    seen: list[str] = []

    async def persist(val: str) -> None:
        seen.append(val)

    s1 = DebouncedSaver(key="combat:a", persist_fn=persist, debounce_seconds=5.0)
    s2 = DebouncedSaver(key="combat:b", persist_fn=persist, debounce_seconds=5.0)
    try:
        s1.schedule("A")
        s2.schedule("B")
        await flush_pending_prefix("combat:")
        assert set(seen) == {"A", "B"}
    finally:
        s1.dispose()
        s2.dispose()


@pytest.mark.asyncio
async def test_save_encounter_state_fast_rbac_and_persistence(db_session):
    gm = User(
        id="fast-gm-1",
        username="fast_gm",
        email="fast_gm@example.com",
        hashed_password=hash_password("Pass123!"),
        role=UserRole.STANDARD,
    )
    other = User(
        id="fast-gm-2",
        username="other_gm",
        email="other_gm@example.com",
        hashed_password=hash_password("Pass123!"),
        role=UserRole.STANDARD,
    )
    db_session.add_all([gm, other])
    await db_session.commit()

    gm_ctx = UserContext.from_user(gm)
    other_ctx = UserContext.from_user(other)
    enc = await create_encounter(db_session, gm_ctx, EncounterCreate(name="Fast Fight"))

    new_state = CombatEncounterState(
        mode="play",
        round=3,
        combatants=[Combatant(name="Wolf", hp_max=11, hp_current=5, ac=13)],
    )
    await save_encounter_state_fast(db_session, enc.id, gm_ctx, new_state)

    loaded = await get_encounter(db_session, enc.id, gm_ctx)
    loaded_state = CombatEncounterState.model_validate(loaded.state_data)
    assert loaded_state.round == 3
    assert loaded_state.combatants[0].hp_current == 5

    # Non-owner is blocked with 403; missing ID raises 404.
    with pytest.raises(CombatServiceError) as exc_403:
        await save_encounter_state_fast(db_session, enc.id, other_ctx, new_state)
    assert exc_403.value.status_code == 403

    with pytest.raises(CombatServiceError) as exc_404:
        await save_encounter_state_fast(db_session, "nonexistent-id", gm_ctx, new_state)
    assert exc_404.value.status_code == 404


@pytest.mark.asyncio
async def test_save_character_data_fast_and_local_merge_rbac(db_session):
    owner = User(
        id="fast-char-u1",
        username="char_owner",
        email="char_owner@example.com",
        hashed_password=hash_password("Pass123!"),
        role=UserRole.STANDARD,
    )
    intruder = User(
        id="fast-char-u2",
        username="char_intruder",
        email="char_intruder@example.com",
        hashed_password=hash_password("Pass123!"),
        role=UserRole.STANDARD,
    )
    db_session.add_all([owner, intruder])
    await db_session.commit()

    owner_ctx = UserContext.from_user(owner)
    intruder_ctx = UserContext.from_user(intruder)
    rec = await create_character(
        db_session,
        "Fast Hero",
        SheetStyle.DND5E,
        owner,
        classes=[CharacterClassEntry(name="Fighter", level=2)],
    )

    parsed, new_name = merge_character_updates_local(
        rec.character_data,
        rec.style,
        str(rec.owner_id),
        {"hp_current": 7, "owner_id": "hijack"},
    )
    assert new_name is None
    assert parsed.hp_current == 7
    assert str(parsed.owner_id) == str(owner.id)

    await save_character_data_fast(
        db_session,
        rec.id,
        owner_ctx,
        style=rec.style,
        character_data=parsed.model_dump(mode="json"),
    )
    fresh = await get_character(db_session, rec.id, owner_ctx)
    assert fresh.character_data["hp_current"] == 7

    with pytest.raises(CharacterServiceError) as exc_403:
        await save_character_data_fast(
            db_session,
            rec.id,
            intruder_ctx,
            style=rec.style,
            character_data=parsed.model_dump(mode="json"),
        )
    assert exc_403.value.status_code == 403
