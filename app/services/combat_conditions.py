"""System-aware condition lists and mechanical capability helpers for Combat Tracker."""

from __future__ import annotations

from app.rule_systems import SheetStyle, SystemFamily, system_family_for

CORE_5E_CONDITIONS: tuple[str, ...] = (
    "Blinded",
    "Charmed",
    "Deafened",
    "Exhaustion",
    "Frightened",
    "Grappled",
    "Incapacitated",
    "Invisible",
    "Paralyzed",
    "Petrified",
    "Poisoned",
    "Prone",
    "Restrained",
    "Stunned",
    "Unconscious",
)

A5E_EXTRA_CONDITIONS: tuple[str, ...] = (
    "Confused",
    "Doomed",
    "Encumbered",
    "Fatigue",
    "Rattled",
    "Slowed",
    "Strife",
)

CYBER_5E_EXTRA_CONDITIONS: tuple[str, ...] = (
    "Bleeding",
    "Glitching / Hacked",
    "Staggered",
    "Toxic / Overheated",
)

SRA2_CONDITIONS: tuple[str, ...] = (
    "Astral / Dual-Natured",
    "Biofeedback",
    "Blinded",
    "Dazed / Stunned",
    "Deafened",
    "On Fire / Acid",
    "Pinned / Grappled",
    "Prone",
    "Suppressed",
    "Sustaining",
)

DRAW_STEEL_CONDITIONS: tuple[str, ...] = (
    "Bleeding",
    "Dazed",
    "Frightened",
    "Grabbed",
    "Prone",
    "Restrained",
    "Slowed",
    "Surprised",
    "Taunted",
    "Weakened",
)

DAGGERHEART_COMBAT_CONDITIONS: tuple[str, ...] = (
    "Hidden",
    "Restrained",
    "Vulnerable",
    "Cloaked",
    "Enraged",
    "Frightened",
    "Intimidated",
    "Poisoned",
    "Stunned",
    "Taunted",
    "Unstuck",
)

_STYLE_CONDITIONS: dict[SheetStyle, tuple[str, ...]] = {
    SheetStyle.DND5E: CORE_5E_CONDITIONS,
    SheetStyle.DND5E_2024: CORE_5E_CONDITIONS,
    SheetStyle.SHADOWDARK: CORE_5E_CONDITIONS,
    SheetStyle.UM5: CORE_5E_CONDITIONS,
    SheetStyle.A5E: tuple(sorted(CORE_5E_CONDITIONS + A5E_EXTRA_CONDITIONS)),
    SheetStyle.VOIDRUNNER: tuple(sorted(CORE_5E_CONDITIONS + A5E_EXTRA_CONDITIONS)),
    SheetStyle.GENEFUNK: tuple(sorted(CORE_5E_CONDITIONS + CYBER_5E_EXTRA_CONDITIONS)),
    SheetStyle.CARBON: tuple(sorted(CORE_5E_CONDITIONS + CYBER_5E_EXTRA_CONDITIONS)),
    SheetStyle.SHADOWRUN_ANARCHY_2: SRA2_CONDITIONS,
    SheetStyle.DRAW_STEEL: DRAW_STEEL_CONDITIONS,
    SheetStyle.DAGGERHEART: DAGGERHEART_COMBAT_CONDITIONS,
}

_DR_DEFAULT_STYLES: frozenset[SheetStyle] = frozenset({
    SheetStyle.GENEFUNK,
    SheetStyle.CARBON,
})


def resolve_style(style_or_str: SheetStyle | str | None) -> SheetStyle:
    """Resolve a `SheetStyle` enum or string value safely (defaulting to DND5E)."""
    if isinstance(style_or_str, SheetStyle):
        return style_or_str
    if isinstance(style_or_str, str):
        for s in SheetStyle:
            if s.value == style_or_str or s.name == style_or_str:
                return s
    return SheetStyle.DND5E


def is_sra2_style(style_or_str: SheetStyle | str | None) -> bool:
    """Return True if the encounter uses Shadowrun: Anarchy 2.0 wound/damage rules."""
    return system_family_for(resolve_style(style_or_str)) == SystemFamily.SHADOWRUN_ANARCHY_2


def is_draw_steel_style(style_or_str: SheetStyle | str | None) -> bool:
    """Return True if the encounter uses Draw Steel alternating-initiative & Stamina rules."""
    return system_family_for(resolve_style(style_or_str)) == SystemFamily.DRAW_STEEL


def is_daggerheart_style(style_or_str: SheetStyle | str | None) -> bool:
    """Return True if the encounter uses Daggerheart Spotlight, Fear Pool, and Battle Points rules."""
    return system_family_for(resolve_style(style_or_str)) == SystemFamily.DAGGERHEART


def show_dr_by_default(style_or_str: SheetStyle | str | None) -> bool:
    """Return True for systems where Damage Reduction is a first-class combat stat."""
    return resolve_style(style_or_str) in _DR_DEFAULT_STYLES


def conditions_for_style(style_or_str: SheetStyle | str | None) -> tuple[str, ...]:
    """Return the canonical toggle-button condition list for `style_or_str`."""
    style = resolve_style(style_or_str)
    return _STYLE_CONDITIONS.get(style, CORE_5E_CONDITIONS)
