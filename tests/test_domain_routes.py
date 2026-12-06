"""REST API tests for `/api/domains` endpoints, 4-tier RBAC, 409 OCC, and export/import."""

from __future__ import annotations

import json

import pytest

from tests.conftest import auth_cookies


@pytest.mark.asyncio
async def test_domain_rest_crud_sharing_occ_and_export_import(
    client, db_session, create_test_user
):
    alice = await create_test_user(username="api_alice", email="api_alice@test.com")
    bob = await create_test_user(username="api_bob", email="api_bob@test.com")
    await db_session.commit()

    alice_c = auth_cookies(alice)
    bob_c = auth_cookies(bob)

    # Create an Organic Town domain
    res = await client.post(
        "/api/domains",
        json={"name": "Cronas", "domain_type": "town", "location": "Winter Lake"},
        cookies=alice_c,
    )
    assert res.status_code == 201
    dom = res.json()
    dom_id = dom["id"]
    assert dom["version"] == 1
    assert dom["my_permission"] == "owner"
    assert len(dom["cards"]) >= 3

    # Bob cannot access private domain
    res = await client.get(f"/api/domains/{dom_id}", cookies=bob_c)
    assert res.status_code == 403

    # Alice invites Bob as editor
    res = await client.put(
        f"/api/domains/{dom_id}/shares",
        json={"username": "api_bob", "permission": "edit"},
        cookies=alice_c,
    )
    assert res.status_code == 200
    assert res.json()["permission"] == "edit"

    # Bob lists visible domains and sees Cronas with edit permission
    res = await client.get("/api/domains", cookies=bob_c)
    assert res.status_code == 200
    assert len(res.json()) == 1
    assert res.json()[0]["my_permission"] == "edit"

    # Bob adds a card
    res = await client.post(
        f"/api/domains/{dom_id}/cards",
        json={
            "title": "Mage Tower",
            "category": "Building",
            "level": "Level II",
            "cost": "45 SP / 3 mo",
            "body_md": "Home of The Cipher.",
        },
        cookies=bob_c,
    )
    assert res.status_code == 201
    card = res.json()
    assert card["version"] == 1

    # Alice updates the card to v2; Bob's stale v1 patch returns 409 with `latest`
    res = await client.patch(
        f"/api/domains/{dom_id}/cards/{card['id']}",
        json={"expected_version": 1, "body_md": "Alice updated notes."},
        cookies=alice_c,
    )
    assert res.status_code == 200
    assert res.json()["version"] == 2

    res = await client.patch(
        f"/api/domains/{dom_id}/cards/{card['id']}",
        json={"expected_version": 1, "body_md": "Bob stale edit."},
        cookies=bob_c,
    )
    assert res.status_code == 409
    body = res.json()
    assert "latest" in body
    assert body["latest"]["version"] == 2
    assert body["latest"]["updated_by_username"] == "api_alice"

    # Adjust a counter stat pill via POST /stats/{stat_id}/adjust
    pop_stat = next(s for s in dom["header_stats"] if s["label"] == "Population")
    res = await client.post(
        f"/api/domains/{dom_id}/stats/{pop_stat['id']}/adjust",
        json={"delta": 50},
        cookies=bob_c,
    )
    assert res.status_code == 200
    updated_pop = next(s for s in res.json()["header_stats"] if s["id"] == pop_stat["id"])
    assert updated_pop["value"] == 300

    # Export & import as Bob
    res = await client.get(f"/api/domains/{dom_id}/export", cookies=bob_c)
    assert res.status_code == 200
    assert "attachment" in res.headers.get("content-disposition", "")
    exported_bytes = res.content

    res = await client.post(
        "/api/domains/import",
        files={"file": ("Cronas.domain.json", exported_bytes, "application/json")},
        cookies=bob_c,
    )
    assert res.status_code == 201
    imported = res.json()
    assert imported["owner_id"] == bob.id
    assert imported["visibility"] == "private"
    assert len(imported["cards"]) == len(dom["cards"]) + 1

    # Reorder cards
    card_ids = [c["id"] for c in reversed(imported["cards"])]
    res = await client.put(
        f"/api/domains/{imported['id']}/cards/reorder",
        json={"card_ids": card_ids},
        cookies=bob_c,
    )
    assert res.status_code == 200
    assert [c["id"] for c in res.json()] == card_ids

    # Card group CRUD + cross-group move via REST
    res = await client.post(
        f"/api/domains/{imported['id']}/groups",
        json={"name": "Units (Warfare)", "icon": "military_tech"},
        cookies=bob_c,
    )
    assert res.status_code == 201
    war_grp = res.json()

    res = await client.patch(
        f"/api/domains/{imported['id']}/groups/{war_grp['id']}",
        json={"name": "Warfare Units"},
        cookies=bob_c,
    )
    assert res.status_code == 200
    assert res.json()["name"] == "Warfare Units"

    res = await client.put(
        f"/api/domains/{imported['id']}/cards/move",
        json={
            "card_id": card_ids[0],
            "target_group_id": war_grp["id"],
            "target_card_ids": [card_ids[0]],
        },
        cookies=bob_c,
    )
    assert res.status_code == 200
    assert res.json()[0]["group_id"] == war_grp["id"]

    res = await client.delete(
        f"/api/domains/{imported['id']}/groups/{war_grp['id']}",
        cookies=bob_c,
    )
    assert res.status_code == 204

    # Bob cannot delete Alice's domain, Alice can
    res = await client.delete(f"/api/domains/{dom_id}", cookies=bob_c)
    assert res.status_code == 403
    res = await client.delete(f"/api/domains/{dom_id}", cookies=alice_c)
    assert res.status_code == 204
