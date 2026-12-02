"""Phase 3 regression tests: stable UUIDs on sheet entries and ID-based mutations."""

from __future__ import annotations

from pathlib import Path
import re

import pytest

from app.builders.a5e import A5eBuilder
from app.rule_systems import SheetStyle
from app.schemas.char_sheet_global import MagicType
from app.schemas.char_sheet_specific import (
    AbilityTracker,
    Character,
    CharacterAbilityEntry,
    CharacterAction,
    CharacterClassEntry,
    CharacterCombatManeuver,
    CharacterSpell,
    MagicResource,
)
from app.services.character_service import create_character, update_character
from app.user_context import UserContext


def test_five_sheet_models_generate_unique_ids():
    """Each of the 5 sheet entry schemas auto-generates distinct UUIDs even for duplicate names."""
    a1, a2 = CharacterAbilityEntry(name="Second Wind"), CharacterAbilityEntry(name="Second Wind")
    assert a1.id and a2.id and a1.id != a2.id

    s1, s2 = CharacterSpell(name="Fireball", level=3), CharacterSpell(name="Fireball", level=3)
    assert s1.id and s2.id and s1.id != s2.id

    r1, r2 = MagicResource(name="Slots"), MagicResource(name="Slots")
    assert r1.id and r2.id and r1.id != r2.id

    m1, m2 = CharacterCombatManeuver(name="Parry"), CharacterCombatManeuver(name="Parry")
    assert m1.id and m2.id and m1.id != m2.id

    act1, act2 = CharacterAction(name="Longsword"), CharacterAction(name="Longsword")
    assert act1.id and act2.id and act1.id != act2.id


def test_builder_view_data_exposes_distinct_ids_for_duplicate_names():
    """Builder view-model emits stable, distinct `id`s on duplicate-named entries."""
    char = Character(
        owner_id="u1",
        style=SheetStyle.A5E,
        name="Aldric",
        race={"ancestry": "Human", "culture": "Imperial", "lineage": None},
        background="Soldier",
        prof_bonus=2,
        ac={"base": 14, "misc": 0},
        initiative={"base": 0, "misc": 0},
        inspiration=False,
        conditions=[],
        speed=30,
        size="Medium",
        proficiency={"weapon": [], "armor": [], "language": [], "instrument": [], "tool": [], "game": []},
        abilities=[
            CharacterAbilityEntry(name="Rage", source="Class", tracker=AbilityTracker(current=2, maximum=2)),
            CharacterAbilityEntry(name="Rage", source="Class", tracker=AbilityTracker(current=1, maximum=2)),
        ],
        magic_resources=[
            MagicResource(name="Arcane", magic_type=MagicType.PERLEVEL, current=[2], maximum=[2]),
            MagicResource(name="Arcane", magic_type=MagicType.POINTS, current=[4], maximum=[4]),
        ],
        spells=[
            CharacterSpell(name="Shield", level=1, resource_name="Arcane"),
            CharacterSpell(name="Shield", level=1, resource_name="Arcane"),
        ],
        combat_maneuvers=[
            CharacterCombatManeuver(name="Riposte", degree=1),
            CharacterCombatManeuver(name="Riposte", degree=1),
        ],
        actions=[
            CharacterAction(name="Dagger", damage="1d4 piercing"),
            CharacterAction(name="Dagger", damage="1d4 piercing"),
        ],
    )

    vd = A5eBuilder(char).build()

    feat_ids = [f["id"] for f in vd["features"]]
    assert len(feat_ids) == 2 and len(set(feat_ids)) == 2

    res_ids = [r["id"] for r in vd["magic"]["resources"]]
    assert len(res_ids) == 2 and len(set(res_ids)) == 2

    spell_ids = [s["id"] for s in vd["magic"]["spells"]]
    assert len(spell_ids) == 2 and len(set(spell_ids)) == 2

    man_ids = [m["id"] for m in vd["combat_maneuvers"]["maneuvers"]]
    assert len(man_ids) == 2 and len(set(man_ids)) == 2

    act_ids = [a["id"] for a in vd["actions"]]
    assert len(act_ids) == 2 and len(set(act_ids)) == 2


@pytest.mark.asyncio
async def test_legacy_entries_without_id_backfill_and_persist_stable_ids(db_session, test_user):
    """Legacy JSON payloads missing `id` get unique UUIDs persisted on save and keep them on subsequent saves."""
    ctx = UserContext.from_user(test_user)
    rec = await create_character(
        db_session,
        "Lyra",
        SheetStyle.A5E,
        ctx,
        classes=[CharacterClassEntry(name="Fighter", level=1)],
    )

    # Save duplicate-named entries with NO `id` field (simulating legacy pre-Phase-3 data).
    after = await update_character(
        db_session,
        rec.id,
        {
            "abilities": [
                {"name": "Blessing", "source": "Class", "description": "First"},
                {"name": "Blessing", "source": "Class", "description": "Second"},
            ],
            "spells": [
                {"name": "Light", "level": 0, "description": "Cantrip A"},
                {"name": "Light", "level": 0, "description": "Cantrip B"},
            ],
            "magic_resources": [
                {"name": "Pool", "magic_type": "Spell Points", "current": [3], "maximum": [3]},
                {"name": "Pool", "magic_type": "Spell Points", "current": [5], "maximum": [5]},
            ],
            "combat_maneuvers": [
                {"name": "Feint", "degree": 1},
                {"name": "Feint", "degree": 1},
            ],
            "actions": [
                {"name": "Strike", "damage": "1d8"},
                {"name": "Strike", "damage": "1d6"},
            ],
        },
        ctx,
    )

    data = after.character_data
    for key in ("abilities", "spells", "magic_resources", "combat_maneuvers", "actions"):
        ids = [entry["id"] for entry in data[key]]
        assert len(ids) == 2
        assert all(isinstance(i, str) and len(i) >= 32 for i in ids)
        assert ids[0] != ids[1]

    # Deleting only the FIRST duplicate by ID keeps the second untouched with its original ID.
    second_ability_id = data["abilities"][1]["id"]
    after_delete = await update_character(
        db_session,
        rec.id,
        {"abilities": [a for a in data["abilities"] if a["id"] != data["abilities"][0]["id"]]},
        ctx,
    )
    remaining = after_delete.character_data["abilities"]
    assert len(remaining) == 1
    assert remaining[0]["id"] == second_ability_id
    assert remaining[0]["description"] == "Second"


def test_sheet_components_avoid_name_based_deletes_and_index_pops():
    """Guardrail: refactored sheet modules must not revert to `.name !=` deletes or `.pop(idx)` mutations."""
    root = Path(__file__).resolve().parent.parent / "app" / "ui" / "components"
    targets = [
        root / "sheet" / "features_abilities.py",
        root / "sheet" / "features_magic.py",
        root / "sheet" / "features_maneuvers.py",
        root / "sheet" / "actions.py",
        root / "sheet_anarchy" / "weapons_spells.py",
        root / "sheet_anarchy" / "shadow_amps.py",
        root / "sheet_anarchy" / "wounds.py",
    ]
    bad_patterns = (
        re.compile(r"\.name\s*!=\s*"),
        re.compile(r"\.pop\(\s*idx\s*\)"),
    )
    hits: list[tuple[str, str]] = []
    for path in targets:
        text = path.read_text(encoding="utf-8")
        for pat in bad_patterns:
            for m in pat.finditer(text):
                hits.append((path.name, m.group(0)))

    assert hits == [], f"Found forbidden name-delete or positional-pop patterns: {hits}"
