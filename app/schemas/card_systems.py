"""
AI Helper Docstring
Purpose: Declarative per-system configuration for the modular Card System (`CardSystemConfig`, `CardTypeSpec`, `CardZoneSpec`). Allows any card-based TTRPG (Draw Steel today; Daggerheart, Crows, etc. in the future) to plug into the shared `global_cards` / `character_cards` tables, services, APIs, and UI components without duplicating plumbing.
Interactions:
- `app.rule_systems.{SheetStyle, SystemFamily, system_family_for}`: keys the registry.
- `app.services.card_service`: enforces zone caps (`CardZoneSpec.max_cards`) and default zones.
- `app.ui.components.cards.*` & `app.ui.pages.cards_library`: drives tabs, filters, badges, and per-system license footers.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.rule_systems import SheetStyle, SystemFamily, system_family_for


DRAW_STEEL_CREATOR_LICENSE_FOOTER = (
    "DonjonDocs is an independent product published under the DRAW STEEL Creator License "
    "and is not affiliated with MCDM Productions, LLC. DRAW STEEL © 2024 MCDM Productions, LLC."
)

DAGGERHEART_DPCGL_FOOTER = (
    "This product includes materials from the Daggerheart System Reference Document 2.0, "
    "© Critical Role, LLC. under the terms of the Darrington Press Community Gaming (DPCGL) License."
)


@dataclass(frozen=True)
class CardTypeSpec:
    """Visual and behavioral metadata for one card type within a game system."""

    key: str
    label: str
    icon: str
    color: str
    default_zone: str = "deck"
    track_uses: bool = False


@dataclass(frozen=True)
class CardZoneSpec:
    """A logical deck zone (e.g. Pinned/Hand vs Deck, or Daggerheart Loadout [max 5] vs Vault)."""

    key: str
    label: str
    icon: str
    max_cards: int | None = None


@dataclass(frozen=True)
class CardSystemConfig:
    """Declarative card system specification for one `SystemFamily`."""

    family: SystemFamily
    style: SheetStyle
    tab_label: str
    pinned_strip_title: str
    pinned_zone_key: str
    card_types: tuple[CardTypeSpec, ...]
    zones: tuple[CardZoneSpec, ...]
    subtype_options: tuple[str, ...]
    # Rendered ONLY on sheets/library views for this system (so future systems like
    # Daggerheart can supply their own attribution/license notice independently).
    license_footer: str | None = None

    def type_spec(self, key: str) -> CardTypeSpec | None:
        for spec in self.card_types:
            if spec.key == key:
                return spec
        return None

    def zone_spec(self, key: str) -> CardZoneSpec | None:
        for spec in self.zones:
            if spec.key == key:
                return spec
        return None

    def valid_zone_keys(self) -> tuple[str, ...]:
        return tuple(z.key for z in self.zones)


DRAW_STEEL_CARD_CONFIG = CardSystemConfig(
    family=SystemFamily.DRAW_STEEL,
    style=SheetStyle.DRAW_STEEL,
    tab_label="Cards & Abilities",
    pinned_strip_title="Pinned Combat Cards",
    pinned_zone_key="pinned",
    card_types=(
        CardTypeSpec(
            key="ability",
            label="Ability",
            icon="bolt",
            color="#E11D48",
            default_zone="deck",
            track_uses=False,
        ),
        CardTypeSpec(
            key="feature",
            label="Feature",
            icon="auto_awesome",
            color="#8B5CF6",
            default_zone="deck",
            track_uses=False,
        ),
        CardTypeSpec(
            key="ancestry_trait",
            label="Ancestry Trait",
            icon="diversity_3",
            color="#10B981",
            default_zone="deck",
            track_uses=False,
        ),
        CardTypeSpec(
            key="kit",
            label="Kit",
            icon="shield",
            color="#F59E0B",
            default_zone="deck",
            track_uses=False,
        ),
        CardTypeSpec(
            key="perk",
            label="Perk",
            icon="stars",
            color="#06B6D4",
            default_zone="deck",
            track_uses=False,
        ),
        CardTypeSpec(
            key="title",
            label="Title",
            icon="workspace_premium",
            color="#EAB308",
            default_zone="deck",
            track_uses=False,
        ),
        CardTypeSpec(
            key="complication",
            label="Complication",
            icon="warning",
            color="#F97316",
            default_zone="deck",
            track_uses=False,
        ),
        CardTypeSpec(
            key="treasure",
            label="Treasure",
            icon="diamond",
            color="#3B82F6",
            default_zone="deck",
            track_uses=True,
        ),
    ),
    zones=(
        CardZoneSpec(key="pinned", label="Pinned / Hand", icon="push_pin", max_cards=None),
        CardZoneSpec(key="deck", label="All Cards", icon="style", max_cards=None),
    ),
    subtype_options=(
        "Main Action",
        "Maneuver",
        "Triggered Action",
        "Free Triggered Action",
        "Free Maneuver",
        "Move Action",
        "No Action",
        "Passive",
        "Signature Trait",
        "Purchased Trait",
        "Perk",
        "Title",
        "Complication",
        "Martial",
        "Magic",
        "Psionic",
        "Weapon",
        "Armor",
        "Implement",
        "Consumable",
        "Trinket",
        "Leveled Treasure",
        "Artifact",
        "Other",
    ),
    license_footer=DRAW_STEEL_CREATOR_LICENSE_FOOTER,
)


DAGGERHEART_CARD_CONFIG = CardSystemConfig(
    family=SystemFamily.DAGGERHEART,
    style=SheetStyle.DAGGERHEART,
    tab_label="Cards & Loadout",
    pinned_strip_title="Active Loadout (Domain Cards)",
    pinned_zone_key="loadout",
    card_types=(
        CardTypeSpec(
            key="domain",
            label="Domain Card",
            icon="auto_awesome",
            color="#A855F7",
            default_zone="loadout",
            track_uses=True,
        ),
        CardTypeSpec(
            key="subclass",
            label="Subclass",
            icon="military_tech",
            color="#F59E0B",
            default_zone="active",
            track_uses=True,
        ),
        CardTypeSpec(
            key="ancestry",
            label="Ancestry",
            icon="diversity_3",
            color="#10B981",
            default_zone="active",
            track_uses=False,
        ),
        CardTypeSpec(
            key="community",
            label="Community",
            icon="groups",
            color="#06B6D4",
            default_zone="active",
            track_uses=False,
        ),
        CardTypeSpec(
            key="transformation",
            label="Transformation",
            icon="nights_stay",
            color="#BE123C",
            default_zone="active",
            track_uses=True,
        ),
        CardTypeSpec(
            key="beastform",
            label="Beastform",
            icon="pets",
            color="#15803D",
            default_zone="active",
            track_uses=False,
        ),
        CardTypeSpec(
            key="martial_stance",
            label="Martial Stance",
            icon="sports_martial_arts",
            color="#EA580C",
            default_zone="active",
            track_uses=False,
        ),
        CardTypeSpec(
            key="loot",
            label="Loot / Relic",
            icon="diamond",
            color="#3B82F6",
            default_zone="active",
            track_uses=True,
        ),
    ),
    zones=(
        CardZoneSpec(key="loadout", label="Loadout (Max 5)", icon="bolt", max_cards=5),
        CardZoneSpec(key="vault", label="Vault", icon="inventory_2", max_cards=None),
        CardZoneSpec(key="active", label="Heritage & Features", icon="badge", max_cards=None),
    ),
    subtype_options=(
        "Ability",
        "Spell",
        "Grimoire",
        "Foundation",
        "Specialization",
        "Mastery",
        "Ancestry",
        "Community",
        "Transformation",
        "Beastform",
        "Martial Stance",
        "Item",
        "Consumable",
    ),
    license_footer=DAGGERHEART_DPCGL_FOOTER,
)


CARD_SYSTEM_CONFIGS: dict[SystemFamily, CardSystemConfig] = {
    SystemFamily.DRAW_STEEL: DRAW_STEEL_CARD_CONFIG,
    SystemFamily.DAGGERHEART: DAGGERHEART_CARD_CONFIG,
}


def card_system_for(style: SheetStyle) -> CardSystemConfig | None:
    """Return the `CardSystemConfig` for `style`, or `None` if the system is not card-driven."""
    return CARD_SYSTEM_CONFIGS.get(system_family_for(style))


def card_system_for_source(source: str) -> CardSystemConfig | None:
    """Resolve `CardSystemConfig` from a stored `GlobalCard.source` string."""
    try:
        style = SheetStyle(source)
    except ValueError:
        return None
    return card_system_for(style)


def registered_card_systems() -> tuple[CardSystemConfig, ...]:
    """All currently registered card-based game systems (for `/cards` library filter)."""
    return tuple(CARD_SYSTEM_CONFIGS.values())
