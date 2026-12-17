"""
AI Helper Docstring
Purpose: Unit tests for the homebrewery-style stat-block parser. Covers the seed template, a real-world A5e-flavoured ally body (Freki) from `examples/Torak Vermil.json`, the canonical SRD italic-line format, double-asterisk (bold) variants from third-party homebrewery books, malformed input, and the edge cases the smoke test against the "Terror Unto Madness" book exposed (slash-separated compound types, plural type tokens).
Interactions:
- Targets `app.services.creature_parser.parse_stat_block`.
"""

from app.services.creature_parser import parse_stat_block


# A canonical SRD-flavoured stat block heading + italic line + CR.
SRD_LIKE = """\
___
> ## Goblin
> *Small humanoid (goblinoid), neutral evil*
> ___
> *Armor Class* 15 (leather armor, shield)
> *Hit Points* 7 (2d6)
> *Speed* 30 ft.
> ___
> *Challenge* 1/4 (50 XP)
> ___
"""

# Style the "Terror Unto Madness" book uses — bullet-list fields with
# **bold** field names, italic size/type line directly under the heading,
# slash-separated compound types in some entries.
BOOK_STYLE_BOLD = """\
> ## Aboleth Hatchling
>*Tiny aberration, lawful evil*
> ___
> - **Armor Class** 14
> - **Hit Points** 7 (1d10 + 1)
> - **Speed** 10 ft., swim 40 ft.
> ___
> - **Challenge** 1/2 (100 XP)
"""

BOOK_STYLE_COMPOUND = """\
> ## Doomsphere
>*Large aberration/undead, neutral evil*
> ___
> - **Armor Class** 12 (Natural Armor)
> - **Challenge** 9 (5,000 XP)
"""

BOOK_STYLE_PLURAL_SWARM = """\
> ## Swarm of Cranium Rats
>*Medium swarm of tiny aberrations, lawful evil*
> ___
> - **Challenge** 5 (1,800 XP)
"""

A5E_FLAVOURED = """\
___
> ## Mastif Companion
> *Heroic Medium Beast*
> ___
> *Challenge* 1/8 (25 XP) &emsp; *Heroic Level* 1
"""


def test_srd_format():
    out = parse_stat_block(SRD_LIKE)
    assert out["name"] == "Goblin"
    assert out["size"] == "Small"
    assert out["creature_type"] == "Humanoid"
    assert out["challenge_rating"] == "1/4"


def test_book_style_bold():
    """Homebrewery books that bold the field names should still parse."""
    out = parse_stat_block(BOOK_STYLE_BOLD)
    assert out["name"] == "Aboleth Hatchling"
    assert out["size"] == "Tiny"
    assert out["creature_type"] == "Aberration"
    assert out["challenge_rating"] == "1/2"


def test_compound_type_slash():
    """`aberration/undead` must resolve to two canonical types (order preserved)."""
    out = parse_stat_block(BOOK_STYLE_COMPOUND)
    assert out["name"] == "Doomsphere"
    assert out["size"] == "Large"
    assert out["creature_type"] == "Aberration, Undead"
    assert out["challenge_rating"] == "9"


def test_plural_type_token():
    """`tiny aberrations` (plural) should still match Aberration."""
    out = parse_stat_block(BOOK_STYLE_PLURAL_SWARM)
    # `swarm` is not a canonical token → dropped. Size is `Medium` (the first
    # canonical size token); `tiny` is dropped because we already locked size.
    assert out["size"] == "Medium"
    assert out["creature_type"] == "Aberration"


def test_a5e_heroic_prefix_freki():
    """`*Heroic Medium Beast*` — "Heroic" is not canonical and gets dropped;
    Medium + Beast win."""
    out = parse_stat_block(A5E_FLAVOURED)
    assert out["name"] == "Mastif Companion"
    assert out["size"] == "Medium"
    assert out["creature_type"] == "Beast"
    assert out["challenge_rating"] == "1/8"


def test_empty_input():
    assert parse_stat_block("") == {}
    assert parse_stat_block("   ") == {}


def test_garbage_input_no_crash():
    """No heading, no italic line, no Challenge → empty dict, no exception."""
    assert parse_stat_block("just a paragraph of text") == {}


def test_size_locks_after_first_match():
    """Once a canonical size is found, additional size words are ignored —
    avoids `Medium swarm of tiny aberrations` overwriting Medium with Tiny."""
    out = parse_stat_block(BOOK_STYLE_PLURAL_SWARM)
    assert out["size"] == "Medium"


def test_returns_only_found_fields():
    """An italic line with neither size nor type yields empty fields rather
    than missing keys — caller knows to leave the row untouched."""
    body = "## Mystery\n*Some flavourful description*\n*Challenge* 5"
    out = parse_stat_block(body)
    assert out == {"name": "Mystery", "challenge_rating": "5"}


def test_role_detection_and_ambiguous_minion_hint():
    from app.services.creature_parser import detect_ambiguous_minion_hint

    # Unambiguous Flee, Mortals! `CR 1/4 Minion` -> minion_mcdm, not ambiguous.
    fm_md = "> ## Goblin Lackey\n> *Small Humanoid*\n> **CR** 1/4 Minion (10 XP)\n"
    parsed_fm = parse_stat_block(fm_md)
    assert parsed_fm["challenge_rating"] == "1/4"
    assert parsed_fm["monster_role"] == "minion_mcdm"
    assert detect_ambiguous_minion_hint(fm_md) is False

    # Unambiguous DonjonDocs 1-HP / UM5 / UM5 Drone scaling notes.
    one_hp_md = "> ## Guard (Minion)\n> ***Minion (1-HP Mode).*** AC 16, HP 1"
    assert parse_stat_block(one_hp_md)["monster_role"] == "minion_1hp"
    assert detect_ambiguous_minion_hint(one_hp_md) is False

    drone_md = "> ## Drone Trooper (Minion)\n> ***Minion Mode Active (UM5 Drone).*** AC 14, HP 5"
    assert parse_stat_block(drone_md)["monster_role"] == "minion_um5_drone"
    assert detect_ambiguous_minion_hint(drone_md) is False

    # Ambiguous generic minion text (e.g. heading/trait mentions Minion without a specific system tag) -> prompts user!
    generic_md = "> ## Skeleton Minion\n> *Medium Undead*\n> **HP** 1\n> **Challenge** 1/4\n> ***Minion.*** Dies on any hit."
    assert "monster_role" not in parse_stat_block(generic_md)
    assert detect_ambiguous_minion_hint(generic_md) is True

    # Plain non-minion block mentioning "minions" only in lore does NOT false-trigger.
    lore_md = "> ## Necromancer\n> *Medium Humanoid*\n> **Challenge** 5\n> Commands undead minions in battle."
    assert detect_ambiguous_minion_hint(lore_md) is False
