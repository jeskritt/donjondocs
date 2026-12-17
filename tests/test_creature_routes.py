"""
AI Helper Docstring
Purpose: Integration tests for the Creature REST routes. Exercises auth + serialization end-to-end: list visibility, owner-only edit/delete, the copy-and-reset-public contract, parse endpoint result shape, and the import-resets-public guarantee.
Interactions:
- Targets routes registered at `/api/creatures` by `app.api.creature_routes`.
- Uses the conftest `client` and `auth_cookies` helpers. Auth is applied via
  `client.cookies = auth_cookies(user)` (the suite-wide pattern) rather than a
  per-request `cookies=` kwarg, which httpx 0.28 deprecates. Reassigning the
  jar before a request also covers tests that switch identity mid-test.
"""

import io
import json

import pytest
from httpx import AsyncClient

from tests.conftest import auth_cookies


@pytest.mark.asyncio
async def test_create_then_list(client: AsyncClient, test_user):
    client.cookies = auth_cookies(test_user)
    r = await client.post(
        "/api/creatures",
        json={"name": "Goblin", "creature_type": "Humanoid", "size": "Small"},
    )
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["name"] == "Goblin"
    assert created["owner_id"] == test_user.id
    assert created["owner_username"] == test_user.username

    r = await client.get("/api/creatures")
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 1
    assert rows[0]["id"] == created["id"]


@pytest.mark.asyncio
async def test_list_omits_other_users_private(
    client: AsyncClient, test_user, create_test_user
):
    other = await create_test_user(username="other", email="o@t.com")
    client.cookies = auth_cookies(other)
    await client.post(
        "/api/creatures",
        json={"name": "Hidden"},
    )
    client.cookies = auth_cookies(test_user)
    r = await client.get("/api/creatures")
    assert r.json() == []


@pytest.mark.asyncio
async def test_public_creature_visible_to_other(
    client: AsyncClient, test_user, create_test_user
):
    other = await create_test_user(username="other", email="o@t.com")
    client.cookies = auth_cookies(other)
    created = (await client.post(
        "/api/creatures",
        json={"name": "Shared", "is_public": True},
    )).json()
    client.cookies = auth_cookies(test_user)
    r = await client.get("/api/creatures")
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 1
    assert rows[0]["id"] == created["id"]
    assert rows[0]["owner_username"] == "other"


@pytest.mark.asyncio
async def test_non_owner_cannot_edit(
    client: AsyncClient, test_user, create_test_user
):
    other = await create_test_user(username="other", email="o@t.com")
    client.cookies = auth_cookies(other)
    created = (await client.post(
        "/api/creatures",
        json={"name": "Pub", "is_public": True},
    )).json()
    client.cookies = auth_cookies(test_user)
    r = await client.patch(
        f"/api/creatures/{created['id']}",
        json={"name": "Hacked"},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_copy_resets_public_and_owner(
    client: AsyncClient, test_user, create_test_user
):
    other = await create_test_user(username="other", email="o@t.com")
    client.cookies = auth_cookies(other)
    src = (await client.post(
        "/api/creatures",
        json={"name": "Source", "is_public": True, "creature_type": "Beast"},
    )).json()
    client.cookies = auth_cookies(test_user)
    r = await client.post(
        f"/api/creatures/{src['id']}/copy",
    )
    assert r.status_code == 201
    copy = r.json()
    assert copy["owner_id"] == test_user.id
    assert copy["is_public"] is False
    assert copy["creature_type"] == "Beast"
    assert copy["id"] != src["id"]


@pytest.mark.asyncio
async def test_parse_endpoint(client: AsyncClient, test_user):
    client.cookies = auth_cookies(test_user)
    body = (
        "___\n> ## Goblin\n> *Small humanoid, neutral evil*\n> ___\n"
        "> *Challenge* 1/4 (50 XP)\n"
    )
    created = (await client.post(
        "/api/creatures",
        json={"name": "Goblin", "body_md": body},
    )).json()
    r = await client.post(
        f"/api/creatures/{created['id']}/parse",
    )
    assert r.status_code == 200
    parsed = r.json()
    assert parsed["size"] == "Small"
    assert parsed["creature_type"] == "Humanoid"
    assert parsed["challenge_rating"] == "1/4"


@pytest.mark.asyncio
async def test_export_then_import_resets_public(client: AsyncClient, test_user):
    """Export a public creature, then import — the import must reset
    is_public to False so the importer opts into sharing explicitly."""
    client.cookies = auth_cookies(test_user)
    created = (await client.post(
        "/api/creatures",
        json={"name": "PublicMonster", "is_public": True},
    )).json()

    r = await client.get(
        f"/api/creatures/{created['id']}/export",
    )
    assert r.status_code == 200
    envelope = json.loads(r.content)
    # Envelope shape sanity
    assert envelope["version"] >= 1
    assert envelope["creature_data"]["name"] == "PublicMonster"

    # Hand-craft the import: the envelope's creature_data may say is_public=true
    # but the importer must zero it.
    envelope["creature_data"]["is_public"] = True
    raw = json.dumps(envelope).encode()
    files = {"file": ("creature.json", io.BytesIO(raw), "application/json")}
    r = await client.post(
        "/api/creatures/import",
        files=files,
    )
    assert r.status_code == 201, r.text
    imported = r.json()
    assert imported["is_public"] is False
    assert imported["name"] == "PublicMonster"


@pytest.mark.asyncio
async def test_filter_by_type_substring(client: AsyncClient, test_user):
    """The list endpoint accepts q/type/size narrowing params."""
    client.cookies = auth_cookies(test_user)
    await client.post(
        "/api/creatures",
        json={"name": "A1", "creature_type": "Beast"},
    )
    await client.post(
        "/api/creatures",
        json={"name": "B1", "creature_type": "Undead"},
    )
    r = await client.get(
        "/api/creatures",
        params={"type": "Undead"},
    )
    rows = r.json()
    assert len(rows) == 1
    assert rows[0]["name"] == "B1"


@pytest.mark.asyncio
async def test_creature_monster_role_crud_copy_export_import_and_combat_preset(
    client: AsyncClient, db_session, test_user
):
    """Explicit `monster_role` persists across create/patch/copy/export/import and flows into Combat Picker presets."""
    from app.rule_systems import SheetStyle
    from app.services.stat_block_library import list_ally_presets
    from app.user_context import UserContext

    client.cookies = auth_cookies(test_user)

    # Create with explicit MCDM Minion role even though body_md has zero minion text!
    r_create = await client.post(
        "/api/creatures",
        json={
            "name": "Kobold Tiro",
            "creature_type": "Humanoid",
            "size": "Small",
            "challenge_rating": "1/8",
            "monster_role": "minion_mcdm",
            "body_md": "> ## Kobold Tiro\n> **AC** 12\n> **HP** 5\n",
        },
    )
    assert r_create.status_code == 201, r_create.text
    created = r_create.json()
    assert created["monster_role"] == "minion_mcdm"

    # Combat Tracker / Allies preset carries extra_meta["monster_role"] directly.
    presets = await list_ally_presets(db_session, SheetStyle.DND5E, UserContext.from_user(test_user))
    match = next(p for p in presets if p.creature_id == created["id"])
    assert match.extra_meta == {"monster_role": "minion_mcdm"}
    assert "MCDM Minion" in match.label

    # Copy preserves monster_role.
    r_copy = await client.post(f"/api/creatures/{created['id']}/copy")
    assert r_copy.status_code == 201
    assert r_copy.json()["monster_role"] == "minion_mcdm"

    # Patch updates monster_role.
    r_patch = await client.patch(
        f"/api/creatures/{created['id']}",
        json={"monster_role": "minion_um5_drone"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["monster_role"] == "minion_um5_drone"

    # Export -> import preserves monster_role, and legacy v1 import defaults to "standard".
    r_exp = await client.get(f"/api/creatures/{created['id']}/export")
    assert r_exp.status_code == 200
    env = json.loads(r_exp.content)
    assert env["creature_data"]["monster_role"] == "minion_um5_drone"

    r_imp = await client.post(
        "/api/creatures/import",
        files={"file": ("c.json", io.BytesIO(r_exp.content), "application/json")},
    )
    assert r_imp.status_code == 201
    assert r_imp.json()["monster_role"] == "minion_um5_drone"

    v1_env = json.dumps({"version": 1, "creature_data": {"name": "Old V1", "body_md": ""}}).encode()
    r_v1 = await client.post(
        "/api/creatures/import",
        files={"file": ("v1.json", io.BytesIO(v1_env), "application/json")},
    )
    assert r_v1.status_code == 201
    assert r_v1.json()["monster_role"] == "standard"
