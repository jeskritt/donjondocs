"""
AI Helper Docstring
Purpose: Pure starter templates for the Domains Tracker — full Domain sheet seeds (D&D 2024 Bastion, Level Up A5e Stronghold, Organic Towns Settlement, MCDM Strongholds & Followers, MCDM Kingdoms & Warfare, Custom Domain) with starter card groups + starter cards, plus quick-add Markdown card templates. Uses clean, original generic wording with no copyrighted sourcebook prose.
Interactions:
- `app.schemas.domain`: constructs validated `DomainStatPill`, `DomainCardGroupCreate`, and `DomainCardCreate` models.
- `app.services.domain_service.create_domain`: applies starter stats, starter card groups, and starter cards when `seed_template=True`.
- `app.ui.components.domains.card_dialog`: reads `CARD_TEMPLATES` for the quick-add template picker.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.domain import (
    DomainCardCreate,
    DomainCardGroupCreate,
    DomainStatPill,
    DomainType,
)


@dataclass(frozen=True)
class DomainStarterTemplate:
    """Seed header stats, summary skeleton, starter card groups, and starter cards."""

    domain_type: DomainType
    label: str
    description: str
    summary_md: str
    header_stats: tuple[dict, ...]
    starter_groups: tuple[dict, ...]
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
        starter_groups=(
            {"name": "Basic Facilities", "icon": "apartment"},
            {"name": "Special Facilities", "icon": "auto_awesome"},
            {"name": "Defenders & Hirelings", "icon": "shield"},
        ),
        starter_cards=(
            {
                "group": "Basic Facilities",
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
                "group": "Special Facilities",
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
        starter_groups=(
            {"name": "Structures & Upgrades", "icon": "fort"},
            {"name": "Followers & Garrison", "icon": "groups"},
        ),
        starter_cards=(
            {
                "group": "Structures & Upgrades",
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
                "group": "Structures & Upgrades",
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
                "group": "Followers & Garrison",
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
        starter_groups=(
            {"name": "Buildings", "icon": "location_city"},
            {"name": "Units & Ships", "icon": "military_tech"},
            {"name": "Factions & Events", "icon": "handshake"},
        ),
        starter_cards=(
            {
                "group": "Buildings",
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
                "group": "Buildings",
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
                "group": "Buildings",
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
    "mcdm_stronghold": DomainStarterTemplate(
        domain_type="mcdm_stronghold",
        label="MCDM: Strongholds & Followers",
        description="Track Keep, Tower, Temple, Establishment, or Castle stats (Level 1–5, Size Die, Toughness), Retainers, Artisans, and Warfare Units.",
        summary_md=(
            "### Stronghold Overview (S&F)\n"
            "- **Demesne Effects:** *(List regional effects felt across your territory)*\n"
            "- **Stronghold Actions:** *(List Initiative 20 actions usable while defending your stronghold)*\n"
            "- **Class Feature Improvement & Extended Rest:** *(Record your regent's upgraded feature & uses)*\n"
        ),
        header_stats=(
            {"label": "Stronghold Type", "value": "Keep", "kind": "text", "unit": ""},
            {"label": "Level", "value": 1, "kind": "counter", "unit": ""},
            {"label": "Size Die", "value": "d6", "kind": "text", "unit": ""},
            {"label": "Toughness", "value": 22, "kind": "counter", "unit": ""},
            {"label": "Fortification", "value": "+2 Morale", "kind": "text", "unit": ""},
            {"label": "Treasury", "value": 0, "kind": "counter", "unit": "gp"},
            {"label": "Concordance / Rumors", "value": 0, "kind": "counter", "unit": ""},
        ),
        starter_groups=(
            {"name": "Stronghold & Upgrades", "icon": "fort"},
            {"name": "Followers & Retainers", "icon": "groups"},
            {"name": "Units (Warfare)", "icon": "military_tech"},
        ),
        starter_cards=(
            {
                "group": "Stronghold & Upgrades",
                "title": "Core Stronghold (Keep / Tower / Temple / Establishment)",
                "category": "Stronghold",
                "level": "Level 1",
                "cost": "10,000 gp / 150 days",
                "upkeep": "",
                "quantity": 1,
                "status": "active",
                "body_md": (
                    "**Function:** Martial Keep *(or Tower / Temple / Establishment / Castle Wing)*\n"
                    "**Next Upgrade:** Level 2 — 5,000 gp / 50 days\n\n"
                    "- **Core Benefit:** Raise units, train garrison, and claim your Extended Rest stronghold perk.\n"
                    "- **Notes:** *(Record castle wing surcharge or custom features here)*"
                ),
            },
            {
                "group": "Followers & Retainers",
                "title": "Lieutenant / Retainer",
                "category": "Retainer",
                "level": "Level 3",
                "cost": "",
                "upkeep": "",
                "quantity": 1,
                "status": "active",
                "body_md": (
                    "**Role:** Lieutenant (runs demesne actions while regent is away)\n"
                    "**Primary Ability:** STR | **Saves:** STR, CON | **Armor:** Medium\n"
                    "**Health Levels:** 3 / 3\n\n"
                    "- **Signature Attack:** *(Weapon or cantrip attack)*\n"
                    "- **Special Actions:** *(3rd / 5th / 7th level abilities)*"
                ),
            },
            {
                "group": "Followers & Retainers",
                "title": "Artisan Shop",
                "category": "Artisan",
                "level": "Shop Lv 1",
                "cost": "1,000 gp",
                "upkeep": "",
                "quantity": 1,
                "status": "active",
                "body_md": (
                    "**Craft:** Blacksmith / Mason / Alchemist / Sage\n\n"
                    "- **Benefit:** *(Bonus to unit gear, armor crafting, potions, or research)*\n"
                    "- **Shop Upgrade Progress:** *(Track Shop Levels 1–5)*"
                ),
            },
            {
                "group": "Units (Warfare)",
                "title": "Garrison Infantry",
                "category": "Infantry",
                "level": "Tier I",
                "cost": "Upkeep / Muster",
                "upkeep": "50 gp/season",
                "quantity": 1,
                "status": "active",
                "body_md": (
                    "**Ancestry:** Human | **Experience:** Regular | **Equipment:** Medium | **Type:** Infantry\n\n"
                    "| ATK | DEF | POW | TOU | MOR | COM |\n"
                    "|:---:|:---:|:---:|:---:|:---:|:---:|\n"
                    "| +3 | 12 | +3 | 12 | +1 | +0 |\n\n"
                    "**Size / Casualty Die:** 1d6 (6/6) | **Attacks:** 1 | **Damage:** 1\n"
                    "**Traits:** *(Add ancestry & martial traits here)*"
                ),
            },
        ),
    ),
    "mcdm_kingdom": DomainStarterTemplate(
        domain_type="mcdm_kingdom",
        label="MCDM: Kingdoms & Warfare",
        description="Full K&W Organization & Domain sheet: Size, Power Die, Dev Points, 4 Domain Skills, 3 Defenses, Officers/Titles, Domain Powers, and Warfare Units.",
        summary_md=(
            "### Organization & Intrigue Chronicle (K&W)\n"
            "- **Specialization:** *(Note your organization specialization & headquarters)*\n"
            "- **Active Intrigue & Rival Realms:** *(Track enemy domains, attitudes, and ongoing intrigue turns)*\n"
            "- **Defense Levels:** *(Note current Communications / Resolve / Resources levels & bonuses)*\n"
        ),
        header_stats=(
            {"label": "Organization", "value": "Noble Court", "kind": "text", "unit": ""},
            {"label": "Size", "value": 1, "kind": "counter", "unit": ""},
            {"label": "Power Die", "value": "d4", "kind": "text", "unit": ""},
            {"label": "Dev Points", "value": 8, "kind": "counter", "unit": ""},
            {"label": "Diplomacy", "value": 0, "kind": "counter", "unit": ""},
            {"label": "Espionage", "value": 0, "kind": "counter", "unit": ""},
            {"label": "Lore", "value": 0, "kind": "counter", "unit": ""},
            {"label": "Operations", "value": 0, "kind": "counter", "unit": ""},
            {"label": "Communications", "value": 12, "kind": "counter", "unit": ""},
            {"label": "Resolve", "value": 12, "kind": "counter", "unit": ""},
            {"label": "Resources", "value": 12, "kind": "counter", "unit": ""},
            {"label": "Treasury", "value": 0, "kind": "counter", "unit": "gp"},
        ),
        starter_groups=(
            {"name": "Officers & Titles", "icon": "workspace_premium"},
            {"name": "Domain Powers & Features", "icon": "bolt"},
            {"name": "Strongholds & Upgrades", "icon": "fort"},
            {"name": "Units (Warfare)", "icon": "military_tech"},
        ),
        starter_cards=(
            {
                "group": "Officers & Titles",
                "title": "Regent / Commander",
                "category": "Officer Title",
                "level": "Officer",
                "cost": "",
                "upkeep": "",
                "quantity": 1,
                "status": "active",
                "body_md": (
                    "**Held By:** *(PC Name)*\n"
                    "**Unit Command Limit:** Proficiency Bonus\n\n"
                    "- **Title Features & Proficiencies:** *(Record organization title perks here)*"
                ),
            },
            {
                "group": "Domain Powers & Features",
                "title": "Organization Domain Power",
                "category": "Domain Power",
                "level": "Size 1",
                "cost": "1 Power Die",
                "upkeep": "",
                "quantity": 1,
                "status": "active",
                "body_md": (
                    "**Trigger / Cost:** Spend from the party's Power Die pool during combat\n\n"
                    "- **Effect:** *(Describe combat domain power or intrigue feature)*"
                ),
            },
            {
                "group": "Strongholds & Upgrades",
                "title": "Organization Headquarters",
                "category": "Headquarters",
                "level": "Size 1",
                "cost": "",
                "upkeep": "",
                "quantity": 1,
                "status": "active",
                "body_md": (
                    "**Structure:** Keep / Guildhall / Estate / Tavern\n\n"
                    "- **Defensive Features & Upgrades:** *(Track fortifications, agents, and holdings)*"
                ),
            },
            {
                "group": "Units (Warfare)",
                "title": "Regular Heavy Infantry",
                "category": "Infantry",
                "level": "Tier II",
                "cost": "Muster (Operations)",
                "upkeep": "",
                "quantity": 1,
                "status": "active",
                "body_md": (
                    "**Ancestry:** Human | **Experience:** Regular | **Equipment:** Heavy | **Type:** Infantry\n\n"
                    "| ATK | DEF | POW | TOU | MOR | COM |\n"
                    "|:---:|:---:|:---:|:---:|:---:|:---:|\n"
                    "| +4 | 14 | +5 | 15 | +2 | +1 |\n\n"
                    "**Size / Casualty Die:** 1d6 (6/6) | **Attacks:** 1 | **Damage:** 1\n"
                    "**Traits:** *(Up to 4 unit traits, e.g. Stalwart, Shield Wall, Charge)*"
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
        starter_groups=(),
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
        key="mcdm_warfare_unit",
        label="MCDM Warfare Unit Card (S&F / K&W)",
        domain_hint="mcdm_kingdom",
        category="Infantry",
        level="Tier II",
        cost="Muster",
        upkeep="",
        body_md=(
            "**Ancestry:** Human | **Experience:** Regular | **Equipment:** Medium | **Type:** Infantry\n\n"
            "| ATK | DEF | POW | TOU | MOR | COM |\n"
            "|:---:|:---:|:---:|:---:|:---:|:---:|\n"
            "| +4 | 13 | +4 | 14 | +1 | +1 |\n\n"
            "**Size / Casualty Die:** 1d6 (6/6) | **Attacks:** 1 | **Damage:** 1\n"
            "**Commander:** *(Officer Name)*\n"
            "**Traits:** *(List unit traits & special battle maneuvers)*"
        ),
    ),
    CardTemplate(
        key="mcdm_stronghold_feature",
        label="MCDM Stronghold / Castle Wing (S&F)",
        domain_hint="mcdm_stronghold",
        category="Stronghold",
        level="Level 1",
        cost="8,000 gp / 120 days",
        upkeep="",
        body_md=(
            "**Type:** Keep / Tower / Temple / Establishment\n"
            "**Size Die:** d6 | **Toughness:** 22 | **Fortification:** +1 Morale/level\n\n"
            "- **Demesne Effect:** *(Regional effect)*\n"
            "- **Stronghold Action (Init 20):** *(Lair-style defense action)*\n"
            "- **Extended Rest Perk:** *(Class feature improvement)*"
        ),
    ),
    CardTemplate(
        key="mcdm_retainer",
        label="MCDM Retainer / Lieutenant (S&F)",
        domain_hint="mcdm_stronghold",
        category="Retainer",
        level="Level 3",
        cost="",
        upkeep="",
        body_md=(
            "**Role:** Lieutenant / Troubleshooter\n"
            "**Primary Ability:** *(STR/DEX/INT/WIS/CHA)* | **Saves:** *(Two saves)* | **Armor:** Medium\n"
            "**Health Levels:** 3 / 3\n\n"
            "- **Signature Attack:** *(Attack & damage)*\n"
            "- **Special Actions:** *(3rd / 5th / 7th level actions)*"
        ),
    ),
    CardTemplate(
        key="mcdm_artisan",
        label="MCDM Artisan / Shop (S&F)",
        domain_hint="mcdm_stronghold",
        category="Artisan",
        level="Shop Lv 1",
        cost="1,000 gp",
        upkeep="",
        body_md=(
            "**Specialty:** *(Blacksmith, Carpenter, Mason, Alchemist, Sage, Tailor, etc.)*\n\n"
            "- **Benefit:** *(Stronghold discount, gear upgrade, or crafting bonus)*\n"
            "- **Upgrade Path:** Shop Level 1 → 5"
        ),
    ),
    CardTemplate(
        key="mcdm_officer_title",
        label="K&W Officer Title",
        domain_hint="mcdm_kingdom",
        category="Officer Title",
        level="Officer",
        cost="",
        upkeep="",
        body_md=(
            "**Assigned PC:** *(Character Name)*\n"
            "**Max Units Commanded:** Proficiency Bonus\n\n"
            "- **Title Features:** *(Abilities granted while holding this title)*\n"
            "- **Proficiencies:** *(Skill/tool proficiencies)*"
        ),
    ),
    CardTemplate(
        key="mcdm_domain_power",
        label="K&W Domain Power / Intrigue Action",
        domain_hint="mcdm_kingdom",
        category="Domain Power",
        level="Size 1",
        cost="1 Power Die",
        upkeep="",
        body_md=(
            "**Type:** Combat Power / Domain Feature / Intrigue Test\n"
            "**Skill / Defense:** *(Diplomacy / Espionage / Lore / Operations vs Communications / Resolve / Resources)*\n\n"
            "- **Effect:** *(Describe combat effect or intrigue outcome)*"
        ),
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


def build_starter_groups(domain_type: str) -> list[DomainCardGroupCreate]:
    """Instantiate fresh `DomainCardGroupCreate` models for `domain_type`."""
    tpl = get_domain_template(domain_type)
    return [DomainCardGroupCreate.model_validate(g) for g in tpl.starter_groups]


def build_starter_cards(domain_type: str) -> list[tuple[DomainCardCreate, str | None]]:
    """Instantiate `(DomainCardCreate, group_name)` pairs for `domain_type`."""
    tpl = get_domain_template(domain_type)
    out: list[tuple[DomainCardCreate, str | None]] = []
    for item in tpl.starter_cards:
        group_name = item.get("group")
        card_data = {k: v for k, v in item.items() if k != "group"}
        out.append((DomainCardCreate.model_validate(card_data), group_name))
    return out
