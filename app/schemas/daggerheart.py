"""
AI Helper Docstring
Purpose: Pydantic v2 schema for Daggerheart (Core + Hope & Fear / SRD 2.0) character sheets (`DaggerheartCharacter`) and its composable sub-models (Weapons, Armor, Abstract Gold [Coins/Handfuls/Bags/Chests], Experiences, Conditions, Inventory, Companion), plus canonical constants for all 13 classes (9 Core + 4 Hope & Fear), 10 domains (incl. Dread), 24 ancestries, 15 communities, and 6 Transformations.
Interactions:
- `app.schemas.registry.parse_character`: dispatches `SheetStyle.DAGGERHEART` blobs here.
- `app.builders.daggerheart.DaggerheartBuilder`: computes Tier (1-4), Evasion, Armor Score (cap 12), Major/Severe Damage Thresholds, Proficiency-scaled weapon damage dice, Hope cap (6 - Scars), and Gold summaries.
- `app.services.character_seeding`: constructs initial blank `DaggerheartCharacter` dicts & starter Identity/Subclass cards.
- `app.services.character_mechanics`: applies official Short Rest / Long Rest downtime moves and abstract Gold rollover math.
"""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from app.rule_systems import SheetStyle


# Official 6 Character Traits and their sheet action keywords (SRD p.3).
DAGGERHEART_TRAITS: tuple[tuple[str, str, str], ...] = (
    ("agility", "Agility", "Sprint • Leap • Maneuver"),
    ("strength", "Strength", "Lift • Smash • Grapple"),
    ("finesse", "Finesse", "Control • Hide • Tinker"),
    ("instinct", "Instinct", "Perceive • Sense • Navigate"),
    ("presence", "Presence", "Charm • Perform • Deceive"),
    ("knowledge", "Knowledge", "Recall • Analyze • Comprehend"),
)

# All 10 official Domains (9 Core + Hope & Fear's Dread) with signature hex accents.
DAGGERHEART_DOMAINS: dict[str, str] = {
    "Arcana": "#7C3AED",
    "Blade": "#DC2626",
    "Bone": "#94A3B8",
    "Codex": "#2563EB",
    "Dread": "#9F1239",
    "Grace": "#EC4899",
    "Midnight": "#312E81",
    "Sage": "#15803D",
    "Splendor": "#D97706",
    "Valor": "#EA580C",
}

DAGGERHEART_CONDITIONS: tuple[str, ...] = (
    "Hidden",
    "Restrained",
    "Vulnerable",
)

DAGGERHEART_RANGES: tuple[str, ...] = (
    "Melee",
    "Very Close",
    "Close",
    "Far",
    "Very Far",
)

DAGGERHEART_ANCESTRIES: tuple[str, ...] = (
    # Core (18)
    "Clank",
    "Drakona",
    "Dwarf",
    "Elf",
    "Faerie",
    "Faun",
    "Firbolg",
    "Fungril",
    "Galapa",
    "Giant",
    "Goblin",
    "Halfling",
    "Human",
    "Infernis",
    "Katari",
    "Orc",
    "Ribbet",
    "Simiah",
    # Hope & Fear (6)
    "Aetheris",
    "Earthkin",
    "Emberkin",
    "Skykin",
    "Tidekin",
    "Gnome",
)

DAGGERHEART_COMMUNITIES: tuple[str, ...] = (
    # Core (9)
    "Highborne",
    "Loreborne",
    "Orderborne",
    "Ridgeborne",
    "Seaborne",
    "Slyborne",
    "Underborne",
    "Wanderborne",
    "Wildborne",
    # Hope & Fear (6)
    "Duneborne",
    "Freeborne",
    "Frostborne",
    "Hearthborne",
    "Reborne",
    "Warborne",
)

DAGGERHEART_TRANSFORMATIONS: tuple[str, ...] = (
    "Demigod",
    "Ghost",
    "Reanimated",
    "Shapeshifter",
    "Vampire",
    "Werewolf",
)

DAGGERHEART_CLASS_DIE_OPTIONS: tuple[str, ...] = ("d4", "d6", "d8", "d10", "d12", "d20")

DAGGERHEART_COMPANION_DICE: tuple[str, ...] = ("d6", "d8", "d10", "d12")

DAGGERHEART_BACKGROUND_TEMPLATE: str = (
    "- **Origin & Calling:** *What set you on this path?*\n"
    "- **Defining Moment:** *What event, oath, or scar still shapes your choices?*\n"
    "- **Ties & Regrets:** *Who or what did you leave behind?*"
)

DAGGERHEART_CONNECTIONS_TEMPLATE: str = (
    "- **[Party Member]:** *How did you meet, or what do you trust them with?*\n"
    "- **[Party Member]:** *What secret, debt, or shared history binds you together?*"
)

DAGGERHEART_BIOGRAPHY_TEMPLATE: str = (
    "**Clothes:** *Signature outfit or travel gear*  \n"
    "**Eyes & Hair:** *Distinctive color or look*  \n"
    "**Build & Features:** *Height, posture, scars, horns, or trinkets*  \n"
    "**Attitude:** *First impression at the table*\n\n"
    "---\n\n"
    "*Short character bio, goals, and personality notes.*"
)

DAGGERHEART_COMPANION_EXAMPLE_EXPERIENCES: tuple[str, ...] = (
    "Bold Distraction",
    "Expert Climber",
    "Fetch",
    "Friendly",
    "Guardian of the Forest",
    "Horrifying",
    "Intimidating",
    "Loyal Until the End",
    "Navigation",
    "Nimble",
    "Nobody Left Behind",
    "On High Alert",
    "Protective",
    "Royal Companion",
    "Scout",
    "Service Animal",
    "Trusted Mount",
    "Vigilant",
    "We Always Find Them",
    "You Can't Hit What You Can't Find",
)

# Official Beastbound Ranger Companion Sheet training options & box counts.
DAGGERHEART_COMPANION_TRAINING_SPECS: tuple[dict[str, object], ...] = (
    {
        "key": "intelligent",
        "label": "Intelligent",
        "max_boxes": 3,
        "summary": "+1 to a Companion Experience",
        "rule": "Your companion gains a permanent +1 bonus to a Companion Experience of your choice.",
    },
    {
        "key": "light_in_the_dark",
        "label": "Light in the Dark",
        "max_boxes": 1,
        "summary": "+1 Hope slot for you",
        "rule": "Use this as an additional Hope slot your character can mark.",
    },
    {
        "key": "creature_comfort",
        "label": "Creature Comfort",
        "max_boxes": 1,
        "summary": "1/rest: +1 Hope or both clear 1 Stress",
        "rule": "Once per rest, when you take time during a quiet moment to give your companion love and attention, you can gain a Hope or you can both clear a Stress.",
    },
    {
        "key": "armored",
        "label": "Armored",
        "max_boxes": 1,
        "summary": "Mark your Armor Slot instead of companion Stress",
        "rule": "When your companion takes damage, you can mark one of your Armor Slots instead of marking one of their Stress.",
    },
    {
        "key": "vicious",
        "label": "Vicious",
        "max_boxes": 3,
        "summary": "Step up Damage Die or Range",
        "rule": "Increase your companion's damage dice or range by one step (d6 to d8, Melee to Very Close, Close to Far, etc.).",
    },
    {
        "key": "resilient",
        "label": "Resilient",
        "max_boxes": 3,
        "summary": "+1 Companion Stress slot",
        "rule": "Your companion gains an additional Stress slot.",
    },
    {
        "key": "bonded",
        "label": "Bonded",
        "max_boxes": 1,
        "summary": "At last HP, roll unmarked Stress d6s (6 clears 1 HP)",
        "rule": "When you mark your last Hit Point, your companion rushes to your side to comfort you. Roll a number of d6s equal to the unmarked Stress slots they have and mark them. If any roll a 6, your companion helps you up. Clear your last Hit Point and return to the scene.",
    },
    {
        "key": "aware",
        "label": "Aware",
        "max_boxes": 3,
        "summary": "+2 Companion Evasion",
        "rule": "Your companion gains a permanent +2 bonus to their Evasion.",
    },
)

# Canonical baselines for all 13 Daggerheart classes (9 Core SRD + 4 Hope & Fear).
DAGGERHEART_CLASS_DEFAULTS: dict[str, dict[str, object]] = {
    "Bard": {
        "expansion": "Core",
        "domains": ("Grace", "Codex"),
        "starting_evasion": 10,
        "starting_hp": 5,
        "subclasses": ("Troubadour", "Wordsmith"),
        "spellcast_by_subclass": {"Troubadour": "Presence", "Wordsmith": "Presence"},
        "recommended_traits": {"agility": 0, "strength": -1, "finesse": 1, "instinct": 0, "presence": 2, "knowledge": 1},
        "hope_feature_name": "Make a Scene",
        "hope_feature_md": "Spend 3 Hope to temporarily Distract a target within Close range, giving them a −2 penalty to their Difficulty.",
        "class_feature_md": "**Rally:** Once per session, describe how you rally the party and give yourself and each of your allies a Rally Die (d6 at Level 1, d8 at Level 5). A PC can spend their Rally Die to roll it and add the result to an action roll, reaction roll, damage roll, or to clear that many Stress.",
        "class_resource_name": "Rally Die",
        "class_resource_max": 1,
        "class_resource_die_label": "",
        "class_resource_die": "d6",
        "class_resource_die_hint": "Rally Die starts at d6 (d8 at Level 5, d10 with Wordsmith Mastery).",
    },
    "Druid": {
        "expansion": "Core",
        "domains": ("Sage", "Arcana"),
        "starting_evasion": 10,
        "starting_hp": 6,
        "subclasses": ("Warden of the Elements", "Warden of Renewal"),
        "spellcast_by_subclass": {"Warden of the Elements": "Instinct", "Warden of Renewal": "Instinct"},
        "recommended_traits": {"agility": 1, "strength": 0, "finesse": 1, "instinct": 2, "presence": -1, "knowledge": 0},
        "hope_feature_name": "Evolution",
        "hope_feature_md": "Spend 3 Hope to transform into a Beastform without marking a Stress. When you do, choose one trait to raise by +1 until you drop out of that Beastform.",
        "class_feature_md": "**Beastform:** Mark a Stress to magically transform into a creature of your tier or lower from the Beastform list. While transformed, you can't use weapons or cast spells from domain cards, but you gain the form's features, attack, and Evasion bonus.\n\n**Wildtouch:** You can perform harmless, subtle effects that involve nature—such as causing a flower to rapidly grow, summoning a slight gust of wind, or starting a campfire—at will.",
        "class_resource_name": "",
        "class_resource_max": 0,
    },
    "Guardian": {
        "expansion": "Core",
        "domains": ("Valor", "Blade"),
        "starting_evasion": 9,
        "starting_hp": 7,
        "subclasses": ("Stalwart", "Vengeance"),
        "spellcast_by_subclass": {"Stalwart": "", "Vengeance": ""},
        "recommended_traits": {"agility": 1, "strength": 2, "finesse": -1, "instinct": 0, "presence": 1, "knowledge": 0},
        "hope_feature_name": "Frontline Tank",
        "hope_feature_md": "Spend 3 Hope to clear 2 Armor Slots.",
        "class_feature_md": "**Unstoppable:** Once per long rest, you can become Unstoppable. Gain an Unstoppable Die (d4 at Level 1, d6 at Level 5) set to 1; increase it by 1 whenever you deal 1+ HP damage. While Unstoppable, reduce physical damage severity by 1 threshold, add the die's value to damage rolls, and you can't be Restrained or Vulnerable.",
        "class_resource_name": "Unstoppable Die",
        "class_resource_max": 6,
        "class_resource_die_label": "",
        "class_resource_die": "d4",
        "class_resource_die_hint": "Unstoppable Die starts at d4 (d6 at Level 5).",
    },
    "Ranger": {
        "expansion": "Core",
        "domains": ("Bone", "Sage"),
        "starting_evasion": 12,
        "starting_hp": 6,
        "subclasses": ("Beastbound", "Wayfinder"),
        "spellcast_by_subclass": {"Beastbound": "Agility", "Wayfinder": "Agility"},
        "recommended_traits": {"agility": 2, "strength": 0, "finesse": 1, "instinct": 1, "presence": -1, "knowledge": 0},
        "hope_feature_name": "Hold Them Off",
        "hope_feature_md": "Spend 3 Hope when you succeed on an attack with a weapon to use that same roll against two additional adversaries within range of the attack.",
        "class_feature_md": "**Ranger's Focus:** Spend a Hope and make an attack against a target. On a success, deal normal damage and temporarily make the attack's target your Focus. Until this feature ends, you know precisely what direction they are in, they must mark a Stress when you deal damage to them, and if you fail an attack against them you can end your Ranger's Focus to reroll your Duality Dice.",
        "class_resource_name": "",
        "class_resource_max": 0,
    },
    "Rogue": {
        "expansion": "Core",
        "domains": ("Midnight", "Grace"),
        "starting_evasion": 12,
        "starting_hp": 6,
        "subclasses": ("Nightwalker", "Syndicate"),
        "spellcast_by_subclass": {"Nightwalker": "Finesse", "Syndicate": "Finesse"},
        "recommended_traits": {"agility": 1, "strength": -1, "finesse": 2, "instinct": 0, "presence": 1, "knowledge": 0},
        "hope_feature_name": "Rogue's Dodge",
        "hope_feature_md": "Spend 3 Hope to gain a +2 bonus to your Evasion until the next time an attack succeeds against you. Otherwise, this bonus lasts until your next rest.",
        "class_feature_md": "**Cloaked:** Any time you would be Hidden, you are instead Cloaked. While Cloaked you remain unseen if you are stationary when an adversary moves to where they would normally see you.\n\n**Sneak Attack:** When you succeed on an attack while Cloaked or while an ally is within Melee range of your target, add a number of d6s equal to your tier to your damage roll.",
        "class_resource_name": "",
        "class_resource_max": 0,
    },
    "Seraph": {
        "expansion": "Core",
        "domains": ("Splendor", "Valor"),
        "starting_evasion": 9,
        "starting_hp": 7,
        "subclasses": ("Divine Wielder", "Winged Sentinel"),
        "spellcast_by_subclass": {"Divine Wielder": "Strength", "Winged Sentinel": "Strength"},
        "recommended_traits": {"agility": 0, "strength": 2, "finesse": 0, "instinct": 1, "presence": 1, "knowledge": -1},
        "hope_feature_name": "Life Support",
        "hope_feature_md": "Spend 3 Hope to clear a Hit Point on an ally within Close range.",
        "class_feature_md": "**Prayer Dice:** At the beginning of each session, roll a number of d4s equal to your subclass's Spellcast trait and place them on your character sheet. You can spend any number of Prayer Dice to aid yourself or an ally within Far range—reduce incoming damage, add to a roll's result after rolling, or gain Hope equal to the result.",
        "class_resource_name": "Prayer Dice",
        "class_resource_max": 6,
        "class_resource_die_label": "",
        "class_resource_die": "d4",
        "class_resource_die_hint": "Roll d4s equal to your Spellcast trait at the start of each session.",
    },
    "Sorcerer": {
        "expansion": "Core",
        "domains": ("Arcana", "Midnight"),
        "starting_evasion": 10,
        "starting_hp": 6,
        "subclasses": ("Elemental Origin", "Primal Origin"),
        "spellcast_by_subclass": {"Elemental Origin": "Instinct", "Primal Origin": "Instinct"},
        "recommended_traits": {"agility": 0, "strength": -1, "finesse": 1, "instinct": 2, "presence": 1, "knowledge": 0},
        "hope_feature_name": "Volatile Magic",
        "hope_feature_md": "Spend 3 Hope to reroll any number of your damage dice on an attack that deals magic damage.",
        "class_feature_md": "**Arcane Sense:** You can sense the presence of magical people and objects within Close range.\n\n**Minor Illusion:** Make a Spellcast Roll (10) to create a minor visual illusion no larger than yourself within Close range.\n\n**Channel Raw Power:** Once per long rest, place a domain card from your loadout into your vault to either gain Hope equal to its level or enhance a spell's damage by twice the card's level.",
        "class_resource_name": "",
        "class_resource_max": 0,
    },
    "Warrior": {
        "expansion": "Core",
        "domains": ("Blade", "Bone"),
        "starting_evasion": 11,
        "starting_hp": 6,
        "subclasses": ("Call of the Brave", "Call of the Slayer"),
        "spellcast_by_subclass": {"Call of the Brave": "", "Call of the Slayer": ""},
        "recommended_traits": {"agility": 2, "strength": 1, "finesse": 0, "instinct": 1, "presence": -1, "knowledge": 0},
        "hope_feature_name": "No Mercy",
        "hope_feature_md": "Spend 3 Hope to gain a +1 bonus to your attack rolls until your next rest.",
        "class_feature_md": "**Attack of Opportunity:** If an adversary within Melee range attempts to leave that range, make a reaction roll using a trait of your choice against their Difficulty. Choose 1 effect on a success (or 2 on a critical): stop them from moving, deal primary weapon damage, or move with them.\n\n**Combat Training:** You ignore burden when equipping weapons. When you deal physical damage, gain a bonus to your damage roll equal to your level.",
        "class_resource_name": "",
        "class_resource_max": 0,
    },
    "Wizard": {
        "expansion": "Core",
        "domains": ("Codex", "Splendor"),
        "starting_evasion": 11,
        "starting_hp": 5,
        "subclasses": ("School of Knowledge", "School of War"),
        "spellcast_by_subclass": {"School of Knowledge": "Knowledge", "School of War": "Knowledge"},
        "recommended_traits": {"agility": -1, "strength": 0, "finesse": 0, "instinct": 1, "presence": 1, "knowledge": 2},
        "hope_feature_name": "Not This Time",
        "hope_feature_md": "Spend 3 Hope to force an adversary within Far range to reroll an attack or damage roll.",
        "class_feature_md": "**Prestidigitation:** You can perform harmless, subtle magical effects at will (change an object's color, create a smell, light a candle, float a small object, illuminate a room, or repair a small object).\n\n**Strange Patterns:** Choose a number between 1 and 12. When you roll that number on a Duality Die, gain a Hope or clear a Stress. You can change this number on a long rest.",
        "class_resource_name": "Strange Pattern #",
        "class_resource_max": 12,
    },
    "Assassin": {
        "expansion": "Hope & Fear",
        "domains": ("Blade", "Midnight"),
        "starting_evasion": 12,
        "starting_hp": 5,
        "subclasses": ("Executioners Guild", "Poisoners Guild"),
        "spellcast_by_subclass": {"Executioners Guild": "Agility", "Poisoners Guild": "Knowledge"},
        "recommended_traits": {"agility": 2, "strength": -1, "finesse": 1, "instinct": 0, "presence": 0, "knowledge": 1},
        "hope_feature_name": "Deadly Determination",
        "hope_feature_md": "Spend 3 Hope to clear 2 Stress.",
        "class_feature_md": "**Marked for Death:** On a successful weapon attack, you can mark a Stress to make the target Marked for Death. When you deal damage to a target you've Marked for Death, add a number of d4s equal to your tier to the damage roll. Only one adversary can be Marked for Death at a time.\n\n**Get In & Get Out:** Spend a Hope to ask the GM for a quick or inconspicuous way into or out of a place you can see. The next roll you make that acts on this information has advantage.",
        "class_resource_name": "",
        "class_resource_max": 0,
    },
    "Brawler": {
        "expansion": "Hope & Fear",
        "domains": ("Valor", "Bone"),
        "starting_evasion": 10,
        "starting_hp": 6,
        "subclasses": ("Juggernaut", "Martial Artist"),
        "spellcast_by_subclass": {"Juggernaut": "", "Martial Artist": ""},
        "recommended_traits": {"agility": 1, "strength": 1, "finesse": 0, "instinct": 2, "presence": 0, "knowledge": -1},
        "hope_feature_name": "Square Up",
        "hope_feature_md": "Spend 3 Hope to intimidate a target within Close range, making them temporarily Vulnerable.",
        "class_feature_md": "**I Am the Weapon:** While you have no other Active Weapons equipped, you wield **Brawler's Strike** (any trait, Melee, `d8+d6 phy` using your Proficiency for both dice) and gain a **+1 bonus to your Evasion**.\n\n**Combo Strike:** After rolling damage on a successful Melee weapon attack, mark a Stress to start a combo strike—roll your Combo Die and keep rolling until a result is lower than the roll before it, adding the total as extra damage.",
        "class_resource_name": "",
        "class_resource_max": 0,
        "class_resource_die_label": "Combo Die",
        "class_resource_die": "d4",
        "class_resource_die_hint": "Combo Die starts at d4; once per tier you can increase it by one step (d4 → d6 → d8 → d10).",
    },
    "Warlock": {
        "expansion": "Hope & Fear",
        "domains": ("Dread", "Grace"),
        "starting_evasion": 11,
        "starting_hp": 5,
        "subclasses": ("Pact of the Endless", "Pact of the Wrathful"),
        "spellcast_by_subclass": {"Pact of the Endless": "Presence", "Pact of the Wrathful": "Presence"},
        "recommended_traits": {"agility": 1, "strength": -1, "finesse": 0, "instinct": 1, "presence": 2, "knowledge": 0},
        "hope_feature_name": "Patron's Boon",
        "hope_feature_md": "When you fail a roll, you can spend 3 Hope to reroll with advantage.",
        "class_feature_md": "**Patron's Pact:** You have committed yourself to a supernatural entity in exchange for power. Before making an action roll related to your patron's sphere of influence, spend a **Favor** to roll your **Patron Die** (d6, d8 at Level 5) and add it to the total.\n\n**Favor:** Start with 3 Favor (max 6). Use a downtime move to show tribute to gain Favor equal to your Spellcast trait, or gain a Favor instead of a Hope on a successful action roll with Hope.",
        "class_resource_name": "Favor",
        "class_resource_start": 3,
        "class_resource_max": 6,
        "class_resource_die_label": "Patron Die",
        "class_resource_die": "d6",
        "class_resource_die_hint": "Patron Die starts at d6 and increases to d8 at Level 5.",
    },
    "Witch": {
        "expansion": "Hope & Fear",
        "domains": ("Sage", "Dread"),
        "starting_evasion": 10,
        "starting_hp": 6,
        "subclasses": ("Hedge", "Moon"),
        "spellcast_by_subclass": {"Hedge": "Knowledge", "Moon": "Instinct"},
        "recommended_traits": {"agility": 0, "strength": -1, "finesse": 0, "instinct": 2, "presence": 1, "knowledge": 1},
        "hope_feature_name": "Witch's Charm",
        "hope_feature_md": "When you or an ally within Far range fails an action roll, you can spend 3 Hope to change it into a success with Fear instead.",
        "class_feature_md": "**Hex:** Mark a Stress to temporarily Hex a target within Far range. While Hexed, they take a penalty to damage rolls and Difficulty equal to your tier (max targets equal to your Spellcast trait).\n\n**Commune:** Once per long rest during a moment of calm, ask a spirit or otherworldly being a question and roll a number of d6s equal to your Spellcast trait (1–3 sensation, 4–5 vision/sound, 6 psychic scene).",
        "class_resource_name": "",
        "class_resource_max": 0,
    },
}


# ---------------------------------------------------------------------------
# Sub-models
# ---------------------------------------------------------------------------


class DaggerheartExperience(BaseModel):
    """A narrative Experience phrase adding its modifier when the player spends 1 Hope."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str = ""
    modifier: int = Field(default=2, ge=-5, le=20)


class DaggerheartWeapon(BaseModel):
    """An active (Primary/Secondary) or Inventory weapon in Daggerheart."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    category: Literal["Primary", "Secondary"] = "Primary"
    tier: int = Field(default=1, ge=1, le=4)
    trait: str = "Agility"
    range: str = "Melee"
    damage: str = "d8 phy"
    burden: str = "One-Handed"
    feature: str = ""
    is_custom: bool = False


class DaggerheartArmor(BaseModel):
    """The character's single equipped Active Armor (Daggerheart SRD p.29)."""

    name: str = ""
    tier: int = Field(default=1, ge=1, le=4)
    base_major: int = Field(default=5, ge=0, le=99)
    base_severe: int = Field(default=11, ge=0, le=99)
    base_armor_score: int = Field(default=3, ge=0, le=12)
    feature: str = ""
    is_custom: bool = False


class DaggerheartGold(BaseModel):
    """Abstract Daggerheart wealth: 10 Coins = 1 Handful, 10 Handfuls = 1 Bag, 10 Bags = 1 Chest.

    By default Coins are hidden (optional rule, SRD p.32). Up to 9 Handfuls, 9 Bags,
    and 1 Chest are carried on the sheet (higher Chest counts permitted for stored wealth).
    """

    coins: int = Field(default=0, ge=0, le=99)
    handfuls: int = Field(default=1, ge=0, le=99)
    bags: int = Field(default=0, ge=0, le=99)
    chests: int = Field(default=0, ge=0, le=99)
    use_coins: bool = False


class DaggerheartCondition(BaseModel):
    """An active condition (Hidden, Restrained, Vulnerable, or custom/special)."""

    name: str
    is_temporary: bool = True
    note: str = ""


class DaggerheartInventoryEntry(BaseModel):
    """A loot item, consumable, or class item in the character's pack."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    kind: Literal["Item", "Consumable", "Class Item"] = "Item"
    quantity: int = Field(default=1, ge=0, le=999)
    description: str = ""
    is_custom: bool = False


class DaggerheartCompanionTraining(BaseModel):
    """Official Beastbound Ranger Companion Training checkboxes and reversible choice history."""

    intelligent: int = Field(default=0, ge=0, le=3)
    light_in_the_dark: bool = False
    creature_comfort: bool = False
    armored: bool = False
    vicious: int = Field(default=0, ge=0, le=3)
    resilient: int = Field(default=0, ge=0, le=3)
    bonded: bool = False
    aware: int = Field(default=0, ge=0, le=3)
    intelligent_choices: list[str] = Field(default_factory=list)
    vicious_choices: list[Literal["die", "range"]] = Field(default_factory=list)


class DaggerheartCompanion(BaseModel):
    """Optional Beastbound Ranger Companion tracker."""

    enabled: bool = False
    name: str = ""
    species: str = ""
    evasion: int = Field(default=10, ge=0, le=40)
    stress_marked: int = Field(default=0, ge=0, le=20)
    stress_max: int = Field(default=3, ge=1, le=20)
    attack_name: str = ""
    attack_range: str = "Melee"
    damage_die: str = "d6"
    experiences: list[DaggerheartExperience] = Field(default_factory=list)
    training: DaggerheartCompanionTraining = Field(default_factory=DaggerheartCompanionTraining)


class DaggerheartCharacter(BaseModel):
    """Source-of-truth schema for a Daggerheart (Core + Hope & Fear) character."""

    name: str = Field(..., min_length=1, max_length=100)
    style: SheetStyle = SheetStyle.DAGGERHEART
    owner_id: str | None = None

    # Identity & Heritage
    pronouns: str = ""
    ancestry: str = "Human"
    mixed_ancestry: str = ""  # Optional second ancestry for Mixed Ancestry rules
    community: str = "Wanderborne"
    transformation: str = ""  # Optional Hope & Fear Transformation
    hero_class: str = "Bard"
    subclass: str = "Troubadour"
    domains: list[str] = Field(default_factory=lambda: ["Grace", "Codex"])
    spellcast_trait: str = "Presence"
    level: int = Field(default=1, ge=1, le=10)

    # Optional Multiclass (unlocked at Level 5+)
    multiclass_class: str = ""
    multiclass_subclass: str = ""
    multiclass_domain: str = ""

    # 6 Core Traits (starting array typically +2, +1, +1, 0, 0, -1)
    agility: int = Field(default=0, ge=-5, le=15)
    strength: int = Field(default=0, ge=-5, le=15)
    finesse: int = Field(default=0, ge=-5, le=15)
    instinct: int = Field(default=0, ge=-5, le=15)
    presence: int = Field(default=0, ge=-5, le=15)
    knowledge: int = Field(default=0, ge=-5, le=15)
    # Traits marked during current Tier advancement (cleared at Levels 5 & 8)
    marked_traits: list[str] = Field(default_factory=list)

    # Defenses & Vitals (official upward marking: 0 = unharmed, max = incapacitated/vulnerable)
    evasion_base: int = Field(default=10, ge=0, le=40)
    evasion_bonus: int = Field(default=0, ge=-10, le=20)
    hp_marked: int = Field(default=0, ge=0, le=30)
    hp_max: int = Field(default=6, ge=1, le=30)
    stress_marked: int = Field(default=0, ge=0, le=30)
    stress_max: int = Field(default=6, ge=1, le=30)
    armor_slots_marked: int = Field(default=0, ge=0, le=12)
    armor_score_bonus: int = Field(default=0, ge=-12, le=12)
    major_threshold_bonus: int = Field(default=0, ge=-20, le=50)
    severe_threshold_bonus: int = Field(default=0, ge=-20, le=50)

    # Hope & Scars (max Hope = 6 [+ 1 with Light in the Dark] - scars; starts at 2 Hope)
    hope_current: int = Field(default=2, ge=0, le=7)
    scars: int = Field(default=0, ge=0, le=6)
    proficiency: int = Field(default=1, ge=1, le=6)

    # Class Features & Optional Class Resource (Rally Die, Prayer Dice, Favor, Focus, etc.)
    hope_feature_name: str = ""
    hope_feature_md: str = ""
    class_feature_md: str = ""
    class_resource_name: str = ""
    class_resource_current: int = Field(default=0, ge=0, le=99)
    class_resource_max: int = Field(default=0, ge=0, le=99)
    class_resource_die_label: str = ""
    class_resource_die: str = ""
    active_beastform: str = ""
    active_stance: str = ""
    known_stances: list[str] = Field(default_factory=list)
    patron_name: str = ""
    patron_sphere: str = ""

    # Active & Inventory Equipment + Abstract Gold
    primary_weapon: DaggerheartWeapon | None = None
    secondary_weapon: DaggerheartWeapon | None = None
    inventory_weapons: list[DaggerheartWeapon] = Field(default_factory=list)
    active_armor: DaggerheartArmor | None = None
    gold: DaggerheartGold = Field(default_factory=DaggerheartGold)
    inventory: list[DaggerheartInventoryEntry] = Field(default_factory=list)

    # Experiences, Conditions, Companion & Narrative
    experiences: list[DaggerheartExperience] = Field(default_factory=list)
    conditions: list[DaggerheartCondition] = Field(default_factory=list)
    companion: DaggerheartCompanion = Field(default_factory=DaggerheartCompanion)
    short_rests_since_long: int = Field(default=0, ge=0, le=10)
    background_md: str = ""
    connections_md: str = ""
    biography_md: str = ""
