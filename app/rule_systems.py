"""Rule system identifiers and declarative metadata shared across models, schemas, services, and UI.

This module is a dependency-free leaf so ORM models (`app.models`), Pydantic
schemas (`app.schemas`), seeding (`app.services`), builders (`app.builders`),
and UI pages can all read a single authoritative registry without circular imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import enum


class SheetStyle(str, enum.Enum):
    """The style of the character sheet."""

    DND5E = "Dungeons & Dragons 5e"
    DND5E_2024 = "Dungeons & Dragons 5e (2024)"
    A5E = "Level Up: Advanced 5e"
    UM5 = "Ultramodern 5e"
    VOIDRUNNER = "Voidrunner"
    SHADOWDARK = "Shadowdark RPG"
    SHADOWRUN_ANARCHY_2 = "Shadowrun: Anarchy 2.0"
    GENEFUNK = "GeneFunk 2090"
    CARBON = "Carbon 2185"
    DRAW_STEEL = "Draw Steel"
    DAGGERHEART = "Daggerheart"


class SystemFamily(str, enum.Enum):
    """High-level mechanical family governing schema, builder, and UI dispatch.

    All 5e-derived systems share `Character` / `BaseSheetBuilder` / the 5e
    sheet card layout. Non-5e systems (starting with Shadowrun: Anarchy 2.0)
    get their own dedicated schema, builder, seeding, and UI card package.
    """

    DND5E = "5e"
    SHADOWRUN_ANARCHY_2 = "sra2"
    DRAW_STEEL = "draw_steel"
    DAGGERHEART = "daggerheart"


@dataclass(frozen=True)
class SystemSpec:
    """Declarative per-system metadata driving sheet creation, editor labels, and seeding."""

    style: SheetStyle
    family: SystemFamily
    card_title: str
    card_description: str
    card_icon: str
    card_color: str
    creator_visible: bool = True
    origin_label: str = "Ancestry / Race"
    suborigin_label: str = "Culture / Subrace"
    default_ancestry: str = "Human"
    default_background: str = "Peasant"
    default_speed: int = 30
    default_currency: tuple[tuple[str, int], ...] = (
        ("CP", 0),
        ("SP", 0),
        ("EP", 0),
        ("GP", 0),
        ("PP", 0),
    )
    edition_options: tuple[tuple[str, SheetStyle], ...] = ()
    default_edition: SheetStyle | None = None
    dialog_title_override: str | None = None


SYSTEM_SPECS: dict[SheetStyle, SystemSpec] = {
    SheetStyle.DND5E: SystemSpec(
        style=SheetStyle.DND5E,
        family=SystemFamily.DND5E,
        card_title="Dungeons & Dragons 5e",
        card_description="2024 (SRD 5.2) or classic 2014 (SRD 5.1) core rules. Standard abilities, skills, and magic.",
        card_icon="auto_awesome",
        card_color="#EF4444",
        edition_options=(
            ("2024 Rules (SRD 5.2)", SheetStyle.DND5E_2024),
            ("2014 Rules (SRD 5.1)", SheetStyle.DND5E),
        ),
        default_edition=SheetStyle.DND5E_2024,
        dialog_title_override="New Dungeons & Dragons 5e Character",
    ),
    SheetStyle.DND5E_2024: SystemSpec(
        style=SheetStyle.DND5E_2024,
        family=SystemFamily.DND5E,
        card_title="Dungeons & Dragons 5e (2024)",
        card_description="2024 rules (SRD 5.2) with Species and Weapon Mastery.",
        card_icon="auto_awesome",
        card_color="#EF4444",
        creator_visible=False,
        origin_label="Species",
        suborigin_label="Lineage / Subspecies",
    ),
    SheetStyle.A5E: SystemSpec(
        style=SheetStyle.A5E,
        family=SystemFamily.DND5E,
        card_title="Level Up: Advanced 5e",
        card_description="A deeper, more tactical ruleset avoiding alignments and enhancing combat maneuvers.",
        card_icon="account_tree",
        card_color="#F59E0B",
    ),
    SheetStyle.SHADOWDARK: SystemSpec(
        style=SheetStyle.SHADOWDARK,
        family=SystemFamily.DND5E,
        card_title="Shadowdark RPG",
        card_description="Old-school renaissance (OSR). Minimalist attributes, torches, and swift combat.",
        card_icon="nights_stay",
        card_color="#A855F7",
        default_currency=(("GP", 0),),
    ),
    SheetStyle.UM5: SystemSpec(
        style=SheetStyle.UM5,
        family=SystemFamily.DND5E,
        card_title="Ultramodern5",
        card_description="Sci-fi/modern expansion of 5e. Modern classes, dollar-priced gear, optional Vigor magic.",
        card_icon="rocket_launch",
        card_color="#22D3EE",
        default_currency=(("$", 0),),
    ),
    SheetStyle.VOIDRUNNER: SystemSpec(
        style=SheetStyle.VOIDRUNNER,
        family=SystemFamily.DND5E,
        card_title="Voidrunner",
        card_description="Sci-fi expansion of Level Up: A5e. Psionic classes, credits, and futuristic gear atop A5e's Strife & combat maneuvers.",
        card_icon="satellite_alt",
        card_color="#34D399",
        default_currency=(("cr", 0),),
    ),
    SheetStyle.GENEFUNK: SystemSpec(
        style=SheetStyle.GENEFUNK,
        family=SystemFamily.DND5E,
        card_title="GeneFunk 2090",
        card_description="Biopunk/cyberpunk 5e. Genomes, Satoshi (シ), Damage Reduction, Bioware/Cybernetic/Daemon upgrades, and Hacking.",
        card_icon="biotech",
        card_color="#84CC16",
        origin_label="Genome",
        suborigin_label="Sub-Genome / Lineage",
        default_ancestry="Unmodified",
        default_background="Technician",
        default_speed=9,
        default_currency=(("シ", 0),),
    ),
    SheetStyle.CARBON: SystemSpec(
        style=SheetStyle.CARBON,
        family=SystemFamily.DND5E,
        card_title="Carbon 2185",
        card_description="Cyberpunk 5e OGL. TEC & PEO abilities, Fortitude/Reflex/Mind saves, Augmentations & Blood Toxicity, Exploits, and Wonlongs (₩).",
        card_icon="terminal",
        card_color="#F97316",
        origin_label="Origin",
        suborigin_label="Sub-Origin / Notes",
        default_ancestry="Regular Joe",
        default_background="Criminal",
        default_currency=(("₩", 0),),
    ),
    SheetStyle.SHADOWRUN_ANARCHY_2: SystemSpec(
        style=SheetStyle.SHADOWRUN_ANARCHY_2,
        family=SystemFamily.SHADOWRUN_ANARCHY_2,
        card_title="Shadowrun: Anarchy 2.0",
        card_description="Narrative cyberpunk-fantasy d6 dice pools. Metatypes, Shadow Amps, Essence, and Condition Monitors.",
        card_icon="memory",
        card_color="#EC4899",
        default_currency=(("¥", 0),),
    ),
    SheetStyle.DRAW_STEEL: SystemSpec(
        style=SheetStyle.DRAW_STEEL,
        family=SystemFamily.DRAW_STEEL,
        card_title="Draw Steel",
        card_description="Tactical heroic fantasy. 2d10 Power Rolls, Stamina & Recoveries, Heroic Resources, Kits, and Ability Cards.",
        card_icon="shield",
        card_color="#E11D48",
        origin_label="Ancestry",
        suborigin_label="Culture",
        default_ancestry="Human",
        default_background="Soldier",
        default_speed=5,
        default_currency=(("Wealth", 1),),
    ),
    SheetStyle.DAGGERHEART: SystemSpec(
        style=SheetStyle.DAGGERHEART,
        family=SystemFamily.DAGGERHEART,
        card_title="Daggerheart",
        card_description="Heroic narrative fantasy (Core + Hope & Fear). Duality Dice, 10 Domains, Loadout/Vault Cards, Evasion & Damage Thresholds.",
        card_icon="style",
        card_color="#A855F7",
        origin_label="Ancestry",
        suborigin_label="Community",
        default_ancestry="Human",
        default_background="Wanderborne",
        default_speed=30,
        default_currency=(("Handfuls", 1), ("Bags", 0), ("Chests", 0)),
    ),
}

CREATOR_SYSTEM_SPECS: tuple[SystemSpec, ...] = tuple(
    spec for spec in SYSTEM_SPECS.values() if spec.creator_visible
)


def system_spec_for(style: SheetStyle) -> SystemSpec:
    """Return the declarative ``SystemSpec`` for a given ``SheetStyle``."""
    return SYSTEM_SPECS[style]


def system_family_for(style: SheetStyle) -> SystemFamily:
    """Return the mechanical system family for a given `SheetStyle`."""
    return SYSTEM_SPECS[style].family


# 5e-derived systems that share compatible AC/HP/CR/Spell/Equipment mechanics
# and can cross-browse each other's seeded catalogs in pickers.
FIVE_E_CATALOG_STYLES: tuple[SheetStyle, ...] = (
    SheetStyle.DND5E_2024,
    SheetStyle.DND5E,
    SheetStyle.A5E,
    SheetStyle.VOIDRUNNER,
    SheetStyle.UM5,
    SheetStyle.GENEFUNK,
    SheetStyle.CARBON,
)

# Systems that share Level Up: A5e's Exertion & Combat Maneuver framework.
A5E_MANEUVER_STYLES: tuple[SheetStyle, ...] = (
    SheetStyle.A5E,
    SheetStyle.VOIDRUNNER,
)


def is_a5e_style(style: SheetStyle | str | None) -> bool:
    """Return True if `style` uses the Level Up: A5e family (A5e or Voidrunner)."""
    if isinstance(style, SheetStyle):
        return style in A5E_MANEUVER_STYLES
    raw = str(style or "").strip()
    return any(s.value == raw for s in A5E_MANEUVER_STYLES)

SYSTEM_SHORT_LABELS: dict[SheetStyle, str] = {
    SheetStyle.DND5E_2024: "5e '24",
    SheetStyle.DND5E: "5e '14",
    SheetStyle.A5E: "A5e",
    SheetStyle.VOIDRUNNER: "Voidrunner",
    SheetStyle.UM5: "UM5",
    SheetStyle.GENEFUNK: "GeneFunk",
    SheetStyle.CARBON: "Carbon 2185",
    SheetStyle.SHADOWDARK: "Shadowdark",
    SheetStyle.SHADOWRUN_ANARCHY_2: "SRA2",
    SheetStyle.DRAW_STEEL: "Draw Steel",
    SheetStyle.DAGGERHEART: "Daggerheart",
}


def short_label_for_style(style_or_str: SheetStyle | str | None) -> str:
    """Return a concise UI badge/label for a rule system."""
    if isinstance(style_or_str, SheetStyle):
        return SYSTEM_SHORT_LABELS.get(style_or_str, style_or_str.value)
    raw = str(style_or_str or "").strip()
    for st, lbl in SYSTEM_SHORT_LABELS.items():
        if st.value == raw:
            return lbl
    return raw


def compatible_catalog_styles(
    style: SheetStyle,
    kind: str = "general",
) -> tuple[SheetStyle, ...]:
    """Return compatible rule systems for cross-system catalog browsing, with `style` first.

    - `combat_maneuvers`: A5e and Voidrunner cross-share maneuvers.
    - All other kinds for 5e-family systems: all 7 5e-compatible systems.
    - Non-5e systems (Shadowdark, SRA2, Draw Steel, Daggerheart): single-system only.
    """
    if kind == "combat_maneuvers":
        if style in A5E_MANEUVER_STYLES:
            return (style, *(s for s in A5E_MANEUVER_STYLES if s != style))
        return (style,)
    if style in FIVE_E_CATALOG_STYLES:
        return (style, *(s for s in FIVE_E_CATALOG_STYLES if s != style))
    return (style,)
