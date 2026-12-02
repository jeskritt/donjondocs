"""Phase 2 regression tests: layer boundaries, inventory helpers, creature owner map, and identity update service."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.models.char_sheet import GlobalClass, GlobalSkill
from app.rule_systems import SheetStyle
from app.schemas.char_sheet_specific import CharacterClassEntry
from app.schemas.creature import CreatureCreate
from app.services._errors import CharacterServiceError
from app.services.character_service import create_character, update_character_identity
from app.services.creature_service import create_creature, get_owner_username_map
from app.services.inventory_helpers import (
    WEAPON_MASTERY_DESCRIPTIONS,
    extract_weapon_mastery,
    is_upgrade_row,
    parse_armor_stats,
    parse_upgrade_meta,
    strip_mastery_from_notes,
)
from app.user_context import UserContext


# ---------------------------------------------------------------------------
# 1. Architectural import-boundary checks
# ---------------------------------------------------------------------------


def test_ui_layer_has_no_cli_sqlalchemy_or_private_service_imports():
    """`app/ui/` must not import `app.cli`, `sqlalchemy`, or private `app.services._*` symbols."""
    ui_root = Path(__file__).resolve().parent.parent / "app" / "ui"
    violations: list[tuple[str, str]] = []

    for py_file in sorted(ui_root.rglob("*.py")):
        rel = str(py_file.relative_to(ui_root.parent.parent))
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("app.cli") or alias.name.startswith("sqlalchemy"):
                        violations.append((rel, alias.name))
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod.startswith("app.cli") or mod.startswith("sqlalchemy"):
                    names = ", ".join(a.name for a in node.names)
                    violations.append((rel, f"{mod}: {names}"))
                if mod.startswith("app.services"):
                    for alias in node.names:
                        if alias.name.startswith("_"):
                            violations.append((rel, f"{mod}.{alias.name}"))

    assert violations == [], f"Layer boundary violations in app/ui/: {violations}"


def test_equipment_module_slimmed_and_reexports_mastery_descriptions():
    """`equipment.py` stays modular (<900 lines, down from ~2000) and preserves WEAPON_MASTERY_DESCRIPTIONS export."""
    from app.ui.components.sheet import equipment as eq_mod

    eq_path = Path(eq_mod.__file__)
    line_count = len(eq_path.read_text(encoding="utf-8").splitlines())
    assert line_count < 900, f"Expected slim equipment.py (<900 lines), got {line_count}"
    assert eq_mod.WEAPON_MASTERY_DESCRIPTIONS is WEAPON_MASTERY_DESCRIPTIONS


# ---------------------------------------------------------------------------
# 2. Inventory & metadata helpers moved into app/services/inventory_helpers.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "armor_type, ac_str, max_dex, expected",
    [
        ("Light", "11 + Dex modifier", None, (11, None, False)),
        ("Light", "11", "Unlimited", (11, None, False)),
        ("Medium", "14", "2", (14, 2, False)),
        ("Heavy", "18", "0", (18, 0, False)),
        ("Shield", "+2", None, (2, None, True)),
        ("Medium", "13", "3", (13, 3, False)),
    ],
)
def test_parse_armor_stats(armor_type, ac_str, max_dex, expected):
    assert parse_armor_stats(armor_type, ac_str, max_dex) == expected


def test_extract_and_strip_weapon_mastery():
    assert extract_weapon_mastery("Versatile (1d10) | Mastery: Sap") == "Sap"
    assert extract_weapon_mastery("Heavy, Two-Handed", explicit="Cleave") == "Cleave"
    assert extract_weapon_mastery("Finesse, Light") is None
    assert strip_mastery_from_notes("Versatile (1d10) | Mastery: Sap") == "Versatile (1d10)"
    assert strip_mastery_from_notes("Mastery: Vex") == ""


def test_upgrade_row_detection_and_meta_parsing():
    gf_row = SimpleNamespace(
        type="Cybernetic Upgrade",
        effects='{"summary": "Boosts speed", "category": "Cybernetic", "brand": "Apollo", "counts_toward_cap": false, "damage_reduction": 2}',
    )
    assert is_upgrade_row(gf_row) is True
    gf_meta = parse_upgrade_meta(gf_row)
    assert gf_meta["summary"] == "Boosts speed"
    assert gf_meta["category"] == "Cybernetic"
    assert gf_meta["brand"] == "Apollo"
    assert gf_meta["counts_toward_cap"] is False
    assert gf_meta["damage_reduction"] == 2

    c2185_row = SimpleNamespace(
        type="Tier 2 Augmentation",
        effects='{"summary": "Subdermal plating", "category": "Skin", "tier": 2, "damage_reduction": 3, "stacks_dr": true}',
    )
    assert is_upgrade_row(c2185_row) is True
    c_meta = parse_upgrade_meta(c2185_row)
    assert c_meta["tier"] == 2
    assert c_meta["blood_toxicity"] == 2  # inferred from CARBON_BLOOD_TOX_BY_TIER
    assert c_meta["stacks_dr"] is True

    plain_row = SimpleNamespace(type="Adventuring Gear", effects="Lights 20 ft.")
    assert is_upgrade_row(plain_row) is False


# ---------------------------------------------------------------------------
# 3. Creature service owner username batch helper
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_owner_username_map(db_session, test_user):
    ctx = UserContext.from_user(test_user)
    assert await get_owner_username_map(db_session, []) == {}

    c1 = await create_creature(
        db_session,
        ctx,
        CreatureCreate(name="Goblin Scout", body_md="**AC** 15", is_public=True),
    )
    c2 = await create_creature(
        db_session,
        ctx,
        CreatureCreate(name="Goblin Boss", body_md="**AC** 17", is_public=False),
    )
    owner_map = await get_owner_username_map(db_session, [c1, c2])
    assert owner_map == {test_user.id: test_user.username}


# ---------------------------------------------------------------------------
# 4. Character identity service (`update_character_identity`)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_character_identity_vigor_toggle_and_class_change(db_session, test_user):
    ctx = UserContext.from_user(test_user)

    # Seed UM5 classes and a Vigor skill so update_character_identity exercises DB lookups.
    db_session.add_all([
        GlobalClass(
            name="Commando",
            source=SheetStyle.UM5.value,
            hit_dice="1d10",
            primary_ability="STR",
            saving_throws="STR, CON",
            proficiencies="Armor: Light, Medium | Weapons: Simple, Martial",
        ),
        GlobalClass(
            name="Magus",
            source=SheetStyle.UM5.value,
            hit_dice="1d6",
            primary_ability="VIG",
            saving_throws="INT, VIG",
            proficiencies="Armor: Light | Weapons: Simple",
        ),
        GlobalSkill(
            name="Arcane Resonance",
            source=SheetStyle.UM5.value,
            attribute="Vigor",
            example_uses="Channeling Vigor",
        ),
    ])
    await db_session.commit()

    rec = await create_character(
        db_session,
        "Vex",
        SheetStyle.UM5,
        ctx,
        classes=[CharacterClassEntry(name="Commando", level=3)],
    )

    # Add a custom DEX save proficiency (2 = proficient) + STR misc bonus directly before identity update.
    data = dict(rec.character_data)
    for sv in data["saving_throws"]:
        if sv["attribute"] == "DEX":
            sv["proficiency"] = 2
        if sv["attribute"] == "STR":
            sv["misc"] = 2
    rec.character_data = data
    await db_session.commit()

    # Toggle Vigor ON without changing primary class -> keeps custom DEX prof & STR misc, adds VIG save + VIG skill.
    updated = await update_character_identity(
        db_session,
        rec.id,
        {
            "name": "Vex Prime",
            "ancestry": "Human",
            "culture": "Metro",
            "background": "Mercenary",
            "classes": [{"name": "Commando", "level": 4, "subclass": "Tactician"}],
            "vigor_enabled": True,
            "weapon_mastery_enabled": True,
        },
        ctx,
    )
    assert updated.name == "Vex Prime"
    cdata = updated.character_data
    assert cdata["vigor_enabled"] is True
    assert cdata["weapon_mastery_enabled"] is True
    assert cdata["level"] == 4
    saves_by_attr = {s["attribute"]: s for s in cdata["saving_throws"]}
    assert "VIG" in saves_by_attr
    assert saves_by_attr["DEX"]["proficiency"] == 2
    assert saves_by_attr["STR"]["misc"] == 2
    skill_names = {sk["name"] for sk in cdata["skills"]}
    assert "Arcane Resonance" in skill_names

    # Switch primary class to Magus with vigor_enabled=False -> Magus forces Vigor ON and re-seeds saves while keeping STR misc.
    updated2 = await update_character_identity(
        db_session,
        rec.id,
        {
            "name": "Vex Prime",
            "ancestry": "Human",
            "culture": "Metro",
            "background": "Mercenary",
            "classes": [{"name": "Magus", "level": 4}],
            "vigor_enabled": False,
            "weapon_mastery_enabled": False,
        },
        ctx,
    )
    cdata2 = updated2.character_data
    assert cdata2["vigor_enabled"] is True
    saves2 = {s["attribute"]: s for s in cdata2["saving_throws"]}
    assert saves2["INT"]["proficiency"] == 2
    assert saves2["VIG"]["proficiency"] == 2
    assert saves2["STR"]["misc"] == 2

    # Empty classes list raises 400.
    with pytest.raises(CharacterServiceError) as exc_info:
        await update_character_identity(
            db_session,
            rec.id,
            {"name": "Vex", "classes": []},
            ctx,
        )
    assert exc_info.value.status_code == 400
