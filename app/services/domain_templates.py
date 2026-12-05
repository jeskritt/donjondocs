"""
AI Helper Docstring
Purpose: Pure starter templates for the Domains Tracker — both full Domain sheet seeds (D&D 2024 Bastion, Level Up A5e Stronghold, Organic Towns Settlement, Custom Domain) and quick-add Markdown card templates. Uses clean, original generic wording with no copyrighted sourcebook prose.
Interactions:
- `app.schemas.domain`: constructs validated `DomainStatPill` and `DomainCardCreate` models.
- `app.services.domain_service.create_domain`: applies starter stats & cards when `seed_template=True`.
- `app.ui.components.domains.card_dialog`: reads `CARD_TEMPLATES` for the quick-add template picker.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.domain import DomainCardCreate, DomainStatPill, DomainType


@dataclass(frozen=True)
class DomainStarterTemplate:
    """Seed header stats, summary skeleton, and starter cards for a Domain type."""

    domain_type: DomainType
    label: str
    description: str
    summary_md: str
    header_stats: tuple[dict, ...]
    starter_cards: tuple[dict, ...]


@dataclass(frozen=True)
class CardTemplate:
    """Quick-add card preset used in the Add Card dialog."""

    key: str
    label: str
    domain_hint: str
    category: str
    level: str
    cost: str
    upkeep: str
    body_md: str


DOMAIN_TEMPLATES: dict[str, DomainStarterTemplate] = {
    "bastion": DomainStarterTemplate(
        domain_type="bastion",
        label="D&D 2024 Bastion",
        description="Track character level, defenders, treasury, bastion turns, and basic/special facilities.",
        summary_md=(
            "### Bastion Overview\n"
            "- **Bastion Turn Schedule:** Every 7 in-game days\n"
            "- **Current Orders / Goals:** *(Add active orders, rumors, or bastion events)*\n"
        ),
        header_stats=(
            {"label": "Bastion Level", "value": 5, "kind": "counter", "unit": ""},
            {"label": "Defenders", "value": 0, "kind": "counter", "unit": ""},
            {"label": "Special Facilities", "value": "2 / 2", "kind": "text", "unit": ""},
            {"label": "Treasury", "value": 0, "kind": "counter", "unit": "gp"},
            {"label": "Bastion Turn", "value": 1, "kind": "counter", "unit": ""},
        ),
        starter_cards=(
            {
                "title": "Living Quarters",
                "category": "Basic Facility",
                "level": "Basic",
                "cost": "1,000 gp",
                "upkeep": "",
                "quantity": 1,
                "status": "active",
                "body_md": (
                    "**Space:** Roomy (16 squares)\n"
                    "**Furnishings:** Beds, hearth, secure storage\n\n"
                    "Comfortable living space for the Bastion's owners and guests."
                ),
            },
            {
                "title": "Workshop / Study",
                "category": "Special Facility",
                "level": "Level 5",
                "cost": "500 gp",
                "upkeep": "1 Hireling",
                "quantity": 1,
                "status": "active",
                "body_md": (
                    "**Space:** Roomy | **Order:** Craft / Research\n"
                    "**Hirelings:** 1 skilled artisan or researcher\n\n"
                    "- **Benefit:** *(Record facility charm, crafting options, or research bonus)*\n"
                    "- **Current Project:** *(Track days / progress here)*"
                ),
            },
        ),
    ),
    "stronghold": DomainStarterTemplate(
        domain_type="stronghold",
        label="Level Up A5e Stronghold",
        description="Track stronghold grade, value, monthly upkeep, garrison, structures, upgrades, and followers.",
        summary_md=(
            "### Stronghold Charter & Notes\n"
            "- **Quality / Grade Notes:** *(Record defensive traits, renown, and local holdings)*\n"
            "- **Current Projects:** *(Track construction timelines or political obligations)*\n"
        ),
        header_stats=(
            {"label": "Grade", "value": 1, "kind": "counter", "unit": ""},
            {"label": "Type", "value": "Keep", "kind": "text", "unit": ""},
            {"label": "Value", "value": 5000, "kind": "counter", "unit": "gp"},
            {"label": "Monthly Upkeep", "value": 100, "kind": "counter", "unit": "gp"},
            {"label": "Garrison", "value": 10, "kind": "counter", "unit": ""},
            {"label": "Treasury", "value": 0, "kind": "counter", "unit": "gp"},
        ),
        starter_cards=(
            {
                "title": "Main Keep / Core Structure",
                "category": "Structure",
                "level": "Grade 1",
                "cost": "5,000 gp",
                "upkeep": "100 gp/mo",
                "quantity": 1,
                "status": "active",
                "body_md": (
                    "**Defenses:** Stone walls, gatehouse, watch post\n\n"
                    "- **Stronghold Benefit:** *(Record rest perks, training bonuses, or territory control)*\n"
                    "- **Notes:** *(Add rooms, secret passages, or notable landmarks)*"
                ),
            },
            {
                "title": "Armory & Training Yard",
                "category": "Upgrade",
                "level": "Grade 1",
                "cost": "1,000 gp",
                "upkeep": "25 gp/mo",
                "quantity": 1,
                "status": "planned",
                "body_md": (
                    "**Prerequisites:** Main Structure\n\n"
                    "- **Benefit:** *(Record garrison equipment, drills, or tactical benefits)*"
                ),
            },
            {
                "title": "Stronghold Steward",
                "category": "Follower",
                "level": "Tier 1",
                "cost": "",
                "upkeep": "30 gp/mo",
                "quantity": 1,
                "status": "active",
                "body_md": (
                    "**Role:** Day-to-day administration & supply management\n"
                    "**Loyalty:** Steadfast\n\n"
                    "- **Skills & Services:** Oversees upkeep, hires staff, manages local messages."
                ),
            },
        ),
    ),
    "town": DomainStarterTemplate(
        domain_type="town",
        label="Organic Towns Settlement",
        description="Track population, monthly SP, food/water/housing, morale/crime/defense/trade, resources, and buildings.",
        summary_md=(
            "### Settlement Chronicle\n"
            "- **Government / Leadership:** *(Feudalism, Council, Guild Charter, etc.)*\n"
            "- **Key Exports / Imports:** *(Note primary trade goods)*\n"
            "- **Recent Monthly Events:** *(Log settlement turns, gossip, and hooks)*\n"
        ),
        header_stats=(
            {"label": "Population", "value": 250, "kind": "counter", "unit": ""},
            {"label": "Growth", "value": "3%", "kind": "text", "unit": ""},
            {"label": "Monthly SP", "value": 25, "kind": "counter", "unit": "SP"},
            {"label": "Food", "value": 300, "kind": "counter", "unit": ""},
            {"label": "Water", "value": 300, "kind": "counter", "unit": ""},
            {"label": "Housing", "value": 260, "kind": "counter", "unit": ""},
            {"label": "Morale", "value": 1, "kind": "counter", "unit": ""},
            {"label": "Crime", "value": 0, "kind": "counter", "unit": ""},
            {"label": "Defense", "value": 0, "kind": "counter", "unit": ""},
            {"label": "Trade", "value": 0, "kind": "counter", "unit": ""},
            {"label": "Lumber", "value": "Adequate", "kind": "text", "unit": ""},
            {"label": "Stone", "value": "Adequate", "kind": "text", "unit": ""},
            {"label": "Metal", "value": "Adequate", "kind": "text", "unit": ""},
        ),
        starter_cards=(
            {
                "title": "Houses",
                "category": "Building",
                "level": "Level I",
                "cost": "3 SP / 1 mo",
                "upkeep": "",
                "quantity": 10,
                "status": "active",
                "body_md": (
                    "**Resources:** Lumber\n"
                    "**Prerequisites:** None\n\n"
                    "- **Benefit:** Provides housing capacity for residents (adjust quantity as you expand)."
                ),
            },
            {
                "title": "Well",
                "category": "Building",
                "level": "Level I",
                "cost": "5 SP / 1 mo",
                "upkeep": "",
                "quantity": 1,
                "status": "active",
                "body_md": (
                    "**Resources:** Stone\n"
                    "**Prerequisites:** None\n\n"
                    "- **Benefit:** Supplies clean drinking water for the settlement."
                ),
            },
            {
                "title": "Town Hall",
                "category": "Building",
                "level": "Level I",
                "cost": "15 SP / 2 mo",
                "upkeep": "2 SP/mo",
                "quantity": 1,
                "status": "active",
                "body_md": (
                    "**Resources:** Lumber, Stone\n"
                    "**Prerequisites:** None\n\n"
                    "- **Benefit:** Central seat of administration; unlocks civic actions and upgrades.\n"
                    "- **Event Notes:** *(Track d6 / d12 / d20 building events here)*"
                ),
            },
        ),
    ),
    "custom": DomainStarterTemplate(
        domain_type="custom",
        label="Custom Domain",
        description="A flexible blank tracker for any base, airship HQ, guildhall, outpost, or homebrew domain.",
        summary_md="",
        header_stats=(
            {"label": "Tier / Size", "value": "", "kind": "text", "unit": ""},
            {"label": "Treasury", "value": 0, "kind": "counter", "unit": ""},
            {"label": "Upkeep", "value": "", "kind": "text", "unit": ""},
        ),
        starter_cards=(),
    ),
}


CARD_TEMPLATES: tuple[CardTemplate, ...] = (
    CardTemplate(
        key="blank",
        label="Blank Card",
        domain_hint="any",
        category="",
        level="",
        cost="",
        upkeep="",
        body_md="",
    ),
    CardTemplate(
        key="bastion_special",
        label="Bastion Special Facility",
        domain_hint="bastion",
        category="Special Facility",
        level="Level 5",
        cost="500 gp",
        upkeep="1 Hireling",
        body_md=(
            "**Space:** Roomy | **Order:** Craft / Empower / Research / Trade\n"
            "**Prerequisite:** *(Class feature, proficiency, or none)*\n"
            "**Hirelings:** 1\n\n"
            "- **Facility Benefit:** *(Describe perks, charms, or crafted items)*\n"
            "- **Active Order Notes:** *(Track current turn progress)*"
        ),
    ),
    CardTemplate(
        key="bastion_basic",
        label="Bastion Basic Facility",
        domain_hint="bastion",
        category="Basic Facility",
        level="Basic",
        cost="1,000 gp",
        upkeep="",
        body_md=(
            "**Space:** Roomy (16 squares)\n"
            "**Build Time:** 45 days\n\n"
            "- **Details:** *(Describe room layout, furnishings, or flavor)*"
        ),
    ),
    CardTemplate(
        key="a5e_upgrade",
        label="A5e Stronghold Upgrade",
        domain_hint="stronghold",
        category="Upgrade",
        level="Grade 1",
        cost="1,000 gp",
        upkeep="25 gp/mo",
        body_md=(
            "**Prerequisites:** *(Required structure or grade)*\n"
            "**Construction Time:** *(Weeks / months)*\n\n"
            "- **Benefit:** *(Record mechanical perks or stronghold actions)*"
        ),
    ),
    CardTemplate(
        key="a5e_follower",
        label="A5e Follower / Retainer",
        domain_hint="stronghold",
        category="Follower",
        level="Tier 1",
        cost="",
        upkeep="30 gp/mo",
        body_md=(
            "**Role:** *(Steward, Guard Captain, Sage, Artisan, etc.)*\n"
            "**Loyalty:** Steadfast\n\n"
            "- **Traits & Services:** *(Skills, languages, or downtime tasks performed)*"
        ),
    ),
    CardTemplate(
        key="town_building",
        label="Organic Towns Building",
        domain_hint="town",
        category="Building",
        level="Level I",
        cost="10 SP / 1 mo",
        upkeep="1 SP/mo",
        body_md=(
            "**Resources:** Lumber / Stone / Metal\n"
            "**Prerequisites:** *(Required buildings or settlement size)*\n\n"
            "- **Benefits:** *(Food, Water, Housing, SP, Morale, Crime, Defense, Trade)*\n"
            "- **Key NPCs & Events:** *(Record shopkeepers or monthly table rolls)*"
        ),
    ),
    CardTemplate(
        key="town_unit",
        label="Military Unit / Ship",
        domain_hint="town",
        category="Military Unit",
        level="Standard",
        cost="50 SP",
        upkeep="5 SP/mo",
        body_md=(
            "**Requirement:** *(Barracks / Dry Docks / Guardhouse)*\n"
            "**Defense Value:** 0 | **Attack Value:** 0\n\n"
            "- **Deployment / Notes:** *(Stationed location, commander, readiness)*"
        ),
    ),
    CardTemplate(
        key="faction_note",
        label="Faction / Guild / Note",
        domain_hint="any",
        category="Faction",
        level="",
        cost="",
        upkeep="",
        body_md=(
            "**Leadership:** *(Key figure or council)*\n"
            "**Disposition:** Neutral\n\n"
            "- **Goals & Influence:** *(What they want and what they control)*\n"
            "- **Hooks:** *(Current tensions or favors owed)*"
        ),
    ),
)

CARD_TEMPLATE_MAP: dict[str, CardTemplate] = {t.key: t for t in CARD_TEMPLATES}


def get_domain_template(domain_type: str) -> DomainStarterTemplate:
    """Return the starter template for `domain_type`, defaulting to `custom`."""
    return DOMAIN_TEMPLATES.get(domain_type, DOMAIN_TEMPLATES["custom"])


def build_starter_stats(domain_type: str) -> list[DomainStatPill]:
    """Instantiate fresh `DomainStatPill` items (with new UUIDs) for `domain_type`."""
    tpl = get_domain_template(domain_type)
    return [DomainStatPill.model_validate(item) for item in tpl.header_stats]


def build_starter_cards(domain_type: str) -> list[DomainCardCreate]:
    """Instantiate fresh `DomainCardCreate` models for `domain_type`."""
    tpl = get_domain_template(domain_type)
    return [DomainCardCreate.model_validate(item) for item in tpl.starter_cards]
