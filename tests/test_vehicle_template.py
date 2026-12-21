"""
AI Helper Docstring
Purpose: Guard the cross-system Vehicle/Mech stat-block template — that it exists,
that the tolerant `parse_stat_block` extracts name/size/type from it (so "Update
from stat block" works on vehicles), that "Vehicle" is a recognised creature type,
and that the Allies per-type template map resolves Vehicle → the vehicle template
while Pet/Companion/Wildshape keep the monster template and non-seedable types
return None.
Interactions:
- `app.services.creature_parser.parse_stat_block`
- `app.schemas.char_sheet_global.CREATURE_TYPES`
- `app.ui.components.sheet.allies.{TYPE_TEMPLATES, _read_stat_block_template}`
"""

from pathlib import Path

from app.services.creature_parser import parse_stat_block
from app.schemas.char_sheet_global import CREATURE_TYPES, SheetStyle
from app.ui.components.sheet.allies import (
    TYPE_TEMPLATES,
    _read_stat_block_template,
    ally_type_options,
)

_SHEET_DIR = Path(__file__).resolve().parent.parent / "app" / "ui" / "components" / "sheet"
_VEHICLE_TPL = _SHEET_DIR / "vehicle_stat_block_template.md"
_MONSTER_TPL = _SHEET_DIR / "stat_block_template.md"


def test_template_files_exist():
    assert _VEHICLE_TPL.is_file()
    assert _MONSTER_TPL.is_file()


def test_vehicle_type_is_recognised():
    assert "Vehicle" in CREATURE_TYPES


def test_vehicle_template_parses():
    """The vehicle template follows the `> ## Name` / `> *Size, Type*` conventions,
    so the metadata parser lifts name/size/type for free (no Challenge line)."""
    parsed = parse_stat_block(_VEHICLE_TPL.read_text(encoding="utf-8"))
    assert parsed.get("name")                     # a heading name was found
    assert parsed.get("size") in {"Gargantuan", "Huge", "Large"}
    assert parsed.get("creature_type") == "Vehicle"
    assert "challenge_rating" not in parsed       # vehicles carry no CR


def test_ally_type_template_map():
    # Vehicle resolves to its own template; the animal types share the monster one.
    assert TYPE_TEMPLATES["Vehicle"] == "vehicle_stat_block_template.md"
    for t in ("Pet", "Companion", "Wildshape"):
        assert TYPE_TEMPLATES[t] == "stat_block_template.md"


def test_read_stat_block_template_by_type():
    vehicle = _read_stat_block_template("Vehicle")
    monster = _read_stat_block_template("Pet")
    assert vehicle == _VEHICLE_TPL.read_text(encoding="utf-8")
    assert monster == _MONSTER_TPL.read_text(encoding="utf-8")
    assert vehicle != monster
    # Non-seedable / unknown types don't seed anything.
    assert _read_stat_block_template("Contact") is None
    assert _read_stat_block_template("") is None


def test_vehicle_hidden_only_for_shadowdark():
    # Every vehicle-capable system offers the Vehicle ally type…
    for style in (SheetStyle.DND5E, SheetStyle.A5E, SheetStyle.UM5,
                  SheetStyle.VOIDRUNNER, None):
        assert "Vehicle" in ally_type_options(style)
    # …but Shadowdark drops it from the hints (still free text, just not suggested).
    sd = ally_type_options(SheetStyle.SHADOWDARK)
    assert "Vehicle" not in sd
    assert "Pet" in sd and "Companion" in sd   # the rest are unaffected


def test_all_rule_systems_resolve_appropriate_ally_templates():
    """Every SheetStyle must seed system-appropriate Ally templates and never leak 5e stat blocks to non-5e systems."""
    from app.ui.components.sheet.allies import DAGGERHEART_TYPE_TEMPLATES, SRA2_TYPE_TEMPLATES
    from app.ui.pages.creatures import _TEMPLATES, _read_template

    dnd_5e_tpl = _MONSTER_TPL.read_text(encoding="utf-8")

    # Standard 5e / 2024 / UM5
    for style in (SheetStyle.DND5E, SheetStyle.DND5E_2024, SheetStyle.UM5):
        assert _read_stat_block_template("Companion", style=style) == dnd_5e_tpl
        assert _read_stat_block_template("Vehicle", style=style) == _VEHICLE_TPL.read_text(encoding="utf-8")

    # A5e / Voidrunner
    a5e_tpl = (_SHEET_DIR / "a5e_stat_block_template.md").read_text(encoding="utf-8")
    for style in (SheetStyle.A5E, SheetStyle.VOIDRUNNER):
        assert _read_stat_block_template("Companion", style=style) == a5e_tpl

    # GeneFunk / Carbon 2185
    cp_tpl = (_SHEET_DIR / "cyberpunk_stat_block_template.md").read_text(encoding="utf-8")
    for style in (SheetStyle.GENEFUNK, SheetStyle.CARBON):
        assert _read_stat_block_template("Companion", style=style) == cp_tpl

    # Shadowdark
    sd_tpl = (_SHEET_DIR / "shadowdark_stat_block_template.md").read_text(encoding="utf-8")
    assert _read_stat_block_template("Companion", style=SheetStyle.SHADOWDARK) == sd_tpl
    assert _read_stat_block_template("Companion", style=SheetStyle.SHADOWDARK) != dnd_5e_tpl

    # Shadowrun: Anarchy 2.0
    for ally_type in SRA2_TYPE_TEMPLATES:
        tpl = _read_stat_block_template(ally_type, style=SheetStyle.SHADOWRUN_ANARCHY_2)
        assert tpl and tpl != dnd_5e_tpl
    assert _read_stat_block_template("User Defined", style=SheetStyle.SHADOWRUN_ANARCHY_2) is None

    # Draw Steel
    ds_tpl = (_SHEET_DIR / "draw_steel_stat_block_template.md").read_text(encoding="utf-8")
    for ally_type in ("Retainer", "Minion", "Companion", "Mount"):
        assert _read_stat_block_template(ally_type, style=SheetStyle.DRAW_STEEL) == ds_tpl
        assert _read_stat_block_template(ally_type, style=SheetStyle.DRAW_STEEL) != dnd_5e_tpl
    assert _read_stat_block_template("Contact", style=SheetStyle.DRAW_STEEL) is None

    # Daggerheart
    for ally_type in DAGGERHEART_TYPE_TEMPLATES:
        tpl = _read_stat_block_template(ally_type, style=SheetStyle.DAGGERHEART)
        assert tpl and tpl != dnd_5e_tpl
    dh_comp = _read_stat_block_template("Companion", style=SheetStyle.DAGGERHEART)
    dh_patron = _read_stat_block_template("Patron", style=SheetStyle.DAGGERHEART)
    dh_contact = _read_stat_block_template("Contact", style=SheetStyle.DAGGERHEART)
    assert "Evasion" in dh_comp and "Stress" in dh_comp and "Experiences" in dh_comp
    assert "Spheres of Influence" in dh_patron and "Favor" in dh_patron
    assert "Relationship / Fact" in dh_contact
    assert _read_stat_block_template("User Defined", style=SheetStyle.DAGGERHEART) is None

    # Creature Catalog templates include every registered kind (including Draw Steel)
    assert "draw steel creature" in _TEMPLATES
    for kind in _TEMPLATES:
        assert _read_template(kind).strip()
