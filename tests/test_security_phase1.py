"""Phase 1 security, ReDoS, Markdown sanitization, and character-service regression tests."""

from __future__ import annotations

import time
import pytest

from app.models.char_sheet import GlobalClass
from app.rule_systems import SheetStyle
from app.schemas.ally import AllyCreate
from app.schemas.char_sheet_global import CustomItemInput
from app.schemas.char_sheet_specific import CharacterClassEntry
from app.schemas.creature import CreatureCreate
from app.schemas.note import NoteCreate
from app.services.character_service import (
    CharacterServiceError,
    MAX_IMPORT_ALLIES,
    create_character,
    import_character,
    update_character,
)
from app.services.creature_parser import parse_stat_block
from app.services.inventory_helpers import parse_ammo_bundle
from app.services.markdown_sanitize import sanitize_markdown_html
from app.ui.components.sheet_anarchy.skills import _parse_canonical_specs
from app.user_context import UserContext


# ---------------------------------------------------------------------------
# 1. ReDoS / Linear-Time Regex Guarantees
# ---------------------------------------------------------------------------

def test_regexes_stay_linear_on_pathological_inputs():
    t0 = time.perf_counter()
    parse_stat_block("*" * 20_000 + "X")
    assert (time.perf_counter() - t0) < 0.2

    t0 = time.perf_counter()
    parse_ammo_bundle("Arrows (" + " " * 10_000 + "x)", "Ammunition")
    parse_ammo_bundle(" " * 10_000 + "Arrows (x", "Ammunition")
    assert (time.perf_counter() - t0) < 0.2

    t0 = time.perf_counter()
    _parse_canonical_specs("a" + " " * 10_000 + "(")
    assert (time.perf_counter() - t0) < 0.2


def test_parse_canonical_specs_still_parses_normal_entries():
    assert _parse_canonical_specs("climbing (+STR), parkour (+AGI/STR), stealth") == [
        ("climbing", "STR"),
        ("parkour", "AGI"),
        ("stealth", ""),
    ]


# ---------------------------------------------------------------------------
# 2. Server-Side Markdown Sanitization (nh3)
# ---------------------------------------------------------------------------

def test_markdown_sanitizer_blocks_xss_ui_redressing_and_beacons():
    malicious = (
        '<script>alert(1)</script>'
        '<style>body{display:none}</style>'
        '<div class="fixed inset-0 z-50 bg-black">'
        '<form action="https://evil.example"><input name="pw"><button>Login</button></form>'
        '</div>'
        '<img src="https://tracker.example/pixel.png" onerror="alert(2)">'
        '<a href="javascript:alert(3)" class="btn" style="color:red">Click</a>'
        '<p class="phish" style="position:fixed">Safe text</p>'
    )
    cleaned = sanitize_markdown_html(malicious)
    for forbidden in ("<script", "alert(1)", "<style", "<form", "<input", "<button", "<img", "javascript:", "fixed inset-0", "position:fixed", "onerror"):
        assert forbidden not in cleaned
    assert "Safe text" in cleaned


def test_markdown_sanitizer_preserves_standard_markdown_formatting():
    html = (
        '<h2>Goblin</h2>'
        '<p><strong>Armor Class</strong> <em>15</em></p>'
        '<blockquote><p>Line 1<br>Line 2</p></blockquote>'
        '<table><thead><tr><th align="center">STR</th></tr></thead>'
        '<tbody><tr><td align="center">8</td></tr></tbody></table>'
        '<ul><li><code>1d6</code> slashing</li></ul>'
        '<a href="https://example.com" title="SRD">Link</a>'
    )
    cleaned = sanitize_markdown_html(html)
    for expected in ("<h2>Goblin</h2>", "<strong>Armor Class</strong>", "<em>15</em>", "<table>", "<code>1d6</code>", 'href="https://example.com"', 'rel="noopener noreferrer"'):
        assert expected in cleaned


def test_markdown_extras_middle_word_em_strike_cuddled_lists_and_link_patterns():
    from nicegui.elements.markdown import _freeze, prepare_content

    from app.ui.components.sheet.helpers import (
        DEFAULT_MARKDOWN_EXTRAS,
        PLAIN_MARKDOWN_EXTRAS,
    )

    # Dict-valued extras must remain hashable for NiceGUI 4.2's LRU cache.
    default_frozen = _freeze(DEFAULT_MARKDOWN_EXTRAS)
    plain_frozen = _freeze(PLAIN_MARKDOWN_EXTRAS)

    md = (
        "Identifier: foo_bar_baz, *italic*, _also italic_, ~~slain goblin~~.\n"
        "Bare: https://example.com/foo_bar.\n"
        "Parens: (see https://example.com/guide).\n"
        "Wiki: https://en.wikipedia.org/wiki/Dungeons_%26_Dragons_(5th_edition).\n"
        "Existing: [SRD](https://example.com/srd) and <a href=\"https://example.com/raw\">raw</a>.\n"
        "Code: `https://example.com/code` and javascript:alert(1)\n"
        "Loot:\n"
        "- Torch\n"
        "- Rope\n"
    )
    rendered = sanitize_markdown_html(prepare_content(md, default_frozen))
    assert "foo_bar_baz" in rendered
    assert "<em>bar</em>" not in rendered
    assert "<em>italic</em>" in rendered
    assert "<em>also italic</em>" in rendered
    assert "<s>slain goblin</s>" in rendered
    assert '<a href="https://example.com/foo_bar" rel="noopener noreferrer">https://example.com/foo_bar</a>.' in rendered
    assert '(see <a href="https://example.com/guide" rel="noopener noreferrer">https://example.com/guide</a>).' in rendered
    assert 'href="https://en.wikipedia.org/wiki/Dungeons_%26_Dragons_(5th_edition)"' in rendered
    assert '<a href="https://example.com/srd" rel="noopener noreferrer">SRD</a>' in rendered
    assert '<a href="https://example.com/raw" rel="noopener noreferrer">raw</a>' in rendered
    assert "<code>https://example.com/code</code>" in rendered
    assert 'href="javascript:' not in rendered
    assert "<ul>" in rendered and "<li>Torch</li>" in rendered and "<li>Rope</li>" in rendered

    plain = sanitize_markdown_html(
        prepare_content("**Line 1:** a\n**Line 2:** https://example.com/x\nItems:\n- ~~Old~~", plain_frozen)
    )
    assert "<br>" in plain
    assert 'href="https://example.com/x"' in plain
    assert "<s>Old</s>" in plain
    assert "<li><s>Old</s></li>" in plain


# ---------------------------------------------------------------------------
# 3. Input Max-Length Bounds
# ---------------------------------------------------------------------------

def test_schema_max_length_bounds():
    with pytest.raises(Exception):
        CreatureCreate(name="Big", body_md="x" * 200_001)
    with pytest.raises(Exception):
        AllyCreate(name="Big", ally_type="Pet", body_md="x" * 200_001)
    with pytest.raises(Exception):
        NoteCreate(title="Big", body_md="x" * 200_001)
    with pytest.raises(Exception):
        CustomItemInput(name="x" * 201)


# ---------------------------------------------------------------------------
# 4. Hit Dice +/- Must NOT Wipe Custom Saving Throws or Proficiencies
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_hit_dice_update_preserves_custom_saves_and_proficiencies(db_session, test_user):
    ctx = UserContext.from_user(test_user)
    db_session.add(
        GlobalClass(
            name="Fighter",
            source=SheetStyle.DND5E.value,
            hit_dice="d10",
            primary_ability="STR",
            saving_throws="Strength, Constitution",
            proficiencies="All armor, shields, martial weapons",
        )
    )
    await db_session.flush()

    char = await create_character(
        db_session,
        "Torin",
        SheetStyle.DND5E,
        ctx,
        classes=[CharacterClassEntry(name="Fighter", level=5)],
    )

    # Player adds custom Resilient (WIS) save proficiency, +1 Ring of Protection misc on DEX,
    # and an extra Firearms weapon proficiency.
    custom_saves = [dict(s) for s in char.character_data["saving_throws"]]
    for s in custom_saves:
        if s["attribute"] == "WIS":
            s["proficiency"] = 2
        if s["attribute"] == "DEX":
            s["misc"] = 1
    custom_profs = dict(char.character_data["proficiency"])
    custom_profs["weapon"] = list(custom_profs["weapon"]) + ["Firearms"]

    await update_character(
        db_session,
        char.id,
        {"saving_throws": custom_saves, "proficiency": custom_profs},
        ctx,
    )

    # Simulate clicking Hit Dice '-' on the HP card (sends {"classes": ...} with same primary class)
    classes_updated = [dict(c) for c in char.character_data["classes"]]
    classes_updated[0]["hit_dice_current"] = 4
    after = await update_character(
        db_session,
        char.id,
        {"classes": classes_updated},
        ctx,
    )

    assert after.character_data["classes"][0]["hit_dice_current"] == 4
    saves_after = {s["attribute"]: s for s in after.character_data["saving_throws"]}
    assert saves_after["WIS"]["proficiency"] == 2
    assert saves_after["DEX"]["misc"] == 1
    assert "Firearms" in after.character_data["proficiency"]["weapon"]


# ---------------------------------------------------------------------------
# 5. update_character & import_character Hardening
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_update_character_blocks_immutable_keys_and_invalid_payloads(
    db_session, test_user
):
    ctx = UserContext.from_user(test_user)
    sample_character = await create_character(
        db_session, "Aria", SheetStyle.DND5E, ctx, classes=[CharacterClassEntry(name="Fighter", level=1)]
    )
    orig_owner = sample_character.owner_id
    orig_style = sample_character.style.value
    orig_prof = sample_character.character_data["prof_bonus"]

    updated = await update_character(
        db_session,
        sample_character.id,
        {
            "owner_id": "attacker-id",
            "style": SheetStyle.SHADOWDARK.value,
            "prof_bonus": 99,
            "hp_current": 12,
        },
        ctx,
    )
    assert updated.character_data["owner_id"] == str(orig_owner)
    assert updated.character_data["style"] == orig_style
    assert updated.character_data["prof_bonus"] == orig_prof
    assert updated.character_data["hp_current"] == 12

    # Invalid schema types are rejected instead of corrupting the DB row
    with pytest.raises(CharacterServiceError):
        await update_character(
            db_session,
            sample_character.id,
            {"hp_current": "not-an-int"},
            ctx,
        )

    # Oversized name rejected
    with pytest.raises(CharacterServiceError):
        await update_character(
            db_session,
            sample_character.id,
            {"name": "A" * 101},
            ctx,
        )


@pytest.mark.asyncio
async def test_import_character_persists_uuids_strips_extras_and_rejects_bool_version(
    db_session, test_user
):
    ctx = UserContext.from_user(test_user)
    sample_character = await create_character(
        db_session, "Seed", SheetStyle.DND5E, ctx, classes=[CharacterClassEntry(name="Fighter", level=1)]
    )
    raw_data = dict(sample_character.character_data)
    raw_data["unexpected_extra_key"] = "should-be-stripped"
    raw_data["inventory"] = [
        {"item_type": "item", "name": "Legacy Rope", "quantity": 1},
    ]

    # bool version must be rejected
    with pytest.raises(CharacterServiceError):
        await import_character(
            db_session, "BadVer", SheetStyle.DND5E, dict(raw_data), ctx, version=True  # type: ignore[arg-type]
        )

    # Excessive allies count must be rejected
    with pytest.raises(CharacterServiceError):
        await import_character(
            db_session,
            "TooMany",
            SheetStyle.DND5E,
            dict(raw_data),
            ctx,
            allies=[{"name": f"A{i}", "ally_type": "Pet"} for i in range(MAX_IMPORT_ALLIES + 1)],
        )

    rec = await import_character(
        db_session, "CleanImport", SheetStyle.DND5E, dict(raw_data), ctx
    )
    assert "unexpected_extra_key" not in rec.character_data
    assert rec.character_data["inventory"][0].get("id")
