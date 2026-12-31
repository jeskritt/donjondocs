"""
AI Helper Docstring
Purpose: Pure static CC-BY 4.0 reference data for the 5e Monster Forge, sourced from *The Lazy GM's 5e Monster Builder Resource Document* (Teos Abadía, Scott Fitzgerald Gray, and Michael E. Shea; Creative Commons Attribution 4.0 International License). Provides the exact CR 0–30 benchmark table, 7 General-Use Combat Stat Block starters, 8 Tactical Roles, 14 Creature Type Templates, ~45 parameterized CR-scaling Monster Powers, 5e Spell Slot progression tables, and canonical 5e dropdown vocabularies.
Interactions:
- `app.services.monster_forge_engine`: consumes all tables for CR scaling, budget evaluation, and power resolution.
- `app.ui.components.monster_forge.*`: renders pickers, tooltips, and reference tables.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.schemas.monster_forge import AbilityKey, FeatureSection, TacticalRole

CC_BY_ATTRIBUTION_TEXT = (
    "Includes material from the Lazy GM's 5e Monster Builder Resource Document "
    "by Teos Abadía, Scott Fitzgerald Gray, and Michael E. Shea (SlyFlourish.com), "
    "licensed under CC-BY 4.0."
)


@dataclass(frozen=True)
class CrBenchmark:
    """One row of the Forge of Foes 'Monster Statistics by Challenge Rating' table."""

    cr: str
    cr_float: float
    xp: int
    prof_bonus: int          # Standard 5e Proficiency Bonus (+2..+9)
    equiv_char_level: str    # Equivalent single character level for a hard fight
    ac_dc: int               # Baseline Armor Class & Saving Throw DC
    hp: int                  # Baseline average Hit Points
    hp_low: int              # Suggested lower HP bound (~75%)
    hp_high: int             # Suggested upper HP bound (~125%)
    proficient_bonus: int    # FoF Proficient Ability / Attack Bonus (ability + PB)
    dpr: int                 # Target Damage per Round
    attacks: int             # Typical number of attacks per round
    dmg_per_attack: int      # Target average damage per attack
    dmg_dice_example: str    # Example dice equation
    example_monsters: str    # Example 5e monsters at this CR


# Exact rows from Forge of Foes p. 6 / Lazy GM's 5e Monster Builder Resource Document (CC-BY 4.0)
FORGE_OF_FOES_CR_ROWS: tuple[CrBenchmark, ...] = (
    CrBenchmark("0",   0.0,   10,     2, "< 1",  10,   3,   2,   4,  2,   2, 1,  2, "1d4",      "Commoner, rat, spider"),
    CrBenchmark("1/8", 0.125, 25,     2, "< 1",  11,   9,   7,  11,  3,   3, 1,  4, "1d6 + 1",  "Bandit, cultist, giant rat"),
    CrBenchmark("1/4", 0.25,  50,     2, "1",    11,  13,  10,  16,  3,   5, 1,  5, "1d6 + 2",  "Acolyte, skeleton, wolf"),
    CrBenchmark("1/2", 0.5,   100,    2, "2",    12,  22,  17,  28,  4,   8, 2,  4, "1d4 + 2",  "Black bear, scout, shadow"),
    CrBenchmark("1",   1.0,   200,    2, "3",    12,  33,  25,  41,  5,  12, 2,  6, "1d8 + 2",  "Dire wolf, specter, spy"),
    CrBenchmark("2",   2.0,   450,    2, "5",    13,  45,  34,  56,  5,  17, 2,  9, "2d6 + 2",  "Ghast, ogre, priest"),
    CrBenchmark("3",   3.0,   700,    2, "7",    13,  65,  49,  81,  5,  23, 2, 12, "2d8 + 3",  "Knight, mummy, werewolf"),
    CrBenchmark("4",   4.0,   1100,   2, "9",    14,  84,  64, 106,  6,  28, 2, 14, "3d8 + 1",  "Ettin, ghost"),
    CrBenchmark("5",   5.0,   1800,   3, "10",   15,  95,  71, 119,  7,  35, 3, 12, "3d6 + 2",  "Elemental, gladiator, vampire spawn"),
    CrBenchmark("6",   6.0,   2300,   3, "11",   15, 112,  84, 140,  7,  41, 3, 14, "3d6 + 4",  "Mage, medusa, wyvern"),
    CrBenchmark("7",   7.0,   2900,   3, "12",   15, 130,  98, 162,  7,  47, 3, 16, "3d8 + 3",  "Stone giant, young black dragon"),
    CrBenchmark("8",   8.0,   3900,   3, "13",   15, 136, 102, 170,  7,  53, 3, 18, "3d10 + 2", "Assassin, frost giant"),
    CrBenchmark("9",   9.0,   5000,   4, "15",   16, 145, 109, 181,  8,  59, 3, 22, "3d12 + 3", "Bone devil, fire giant, young blue dragon"),
    CrBenchmark("10",  10.0,  5900,   4, "16",   17, 155, 116, 194,  9,  65, 4, 16, "3d8 + 3",  "Stone golem, young red dragon"),
    CrBenchmark("11",  11.0,  7200,   4, "17",   17, 165, 124, 206,  9,  71, 4, 18, "3d10 + 2", "Djinni, efreeti, horned devil"),
    CrBenchmark("12",  12.0,  8400,   4, "18",   17, 175, 131, 219,  9,  77, 4, 19, "3d10 + 3", "Archmage, erinyes"),
    CrBenchmark("13",  13.0,  10000,  5, "19",   18, 184, 138, 230, 10,  83, 4, 21, "4d8 + 3",  "Adult white dragon, storm giant, vampire"),
    CrBenchmark("14",  14.0,  11500,  5, "20",   19, 196, 147, 245, 11,  89, 4, 22, "4d10",     "Adult black dragon, ice devil"),
    CrBenchmark("15",  15.0,  13000,  5, "> 20", 19, 210, 158, 263, 11,  95, 5, 19, "3d10 + 3", "Adult green dragon, mummy lord, purple worm"),
    CrBenchmark("16",  16.0,  15000,  5, "> 20", 19, 229, 172, 286, 11, 101, 5, 21, "4d8 + 3",  "Adult blue dragon, iron golem, marilith"),
    CrBenchmark("17",  17.0,  18000,  6, "> 20", 20, 246, 185, 308, 12, 107, 5, 22, "3d12 + 3", "Adult red dragon"),
    CrBenchmark("18",  18.0,  20000,  6, "> 20", 21, 266, 200, 333, 13, 113, 5, 23, "4d10 + 1", "Demilich"),
    CrBenchmark("19",  19.0,  22000,  6, "> 20", 21, 285, 214, 356, 13, 119, 5, 24, "4d10 + 2", "Balor"),
    CrBenchmark("20",  20.0,  25000,  6, "> 20", 21, 300, 225, 375, 13, 132, 5, 26, "4d12",     "Ancient white dragon, pit fiend"),
    CrBenchmark("21",  21.0,  33000,  7, "> 20", 22, 325, 244, 406, 14, 150, 5, 30, "4d12 + 4", "Ancient black dragon, lich, solar"),
    CrBenchmark("22",  22.0,  41000,  7, "> 20", 23, 350, 263, 438, 15, 168, 5, 34, "4d12 + 8", "Ancient green dragon"),
    CrBenchmark("23",  23.0,  50000,  7, "> 20", 23, 375, 281, 469, 15, 186, 5, 37, "6d10 + 4", "Ancient blue dragon, kraken"),
    CrBenchmark("24",  24.0,  62000,  7, "> 20", 23, 400, 300, 500, 15, 204, 5, 41, "6d10 + 8", "Ancient red dragon"),
    CrBenchmark("25",  25.0,  75000,  8, "> 20", 24, 430, 323, 538, 16, 222, 5, 44, "6d10 + 11", "Archdevil / Demon Lord tier"),
    CrBenchmark("26",  26.0,  90000,  8, "> 20", 25, 460, 345, 575, 17, 240, 5, 48, "6d10 + 15", "Epic boss tier"),
    CrBenchmark("27",  27.0,  105000, 8, "> 20", 25, 490, 368, 613, 17, 258, 5, 52, "6d10 + 19", "Epic boss tier"),
    CrBenchmark("28",  28.0,  120000, 8, "> 20", 25, 540, 405, 675, 17, 276, 5, 55, "6d10 + 22", "Mythic boss tier"),
    CrBenchmark("29",  29.0,  135000, 9, "> 20", 26, 600, 450, 750, 18, 294, 5, 59, "6d10 + 26", "Mythic boss tier"),
    CrBenchmark("30",  30.0,  155000, 9, "> 20", 27, 666, 500, 833, 19, 312, 5, 62, "6d10 + 29", "Tarrasque"),
)

FORGE_OF_FOES_CR_TABLE: dict[str, CrBenchmark] = {row.cr: row for row in FORGE_OF_FOES_CR_ROWS}
CR_ORDER: tuple[str, ...] = tuple(row.cr for row in FORGE_OF_FOES_CR_ROWS)


# ---------------------------------------------------------------------------
# Tactical Roles (Forge of Foes pp. 22-26)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TacticalRoleSpec:
    key: TacticalRole
    label: str
    short_summary: str
    ac_delta: int = 0
    hp_pct: int = 100
    atk_delta: int = 0
    dmg_pct: int = 100
    dc_delta: int = 0
    speed_delta: int = 0
    save_bonus: int = 0
    recommended_primary: AbilityKey = "str"
    ability_priority: tuple[AbilityKey, ...] = ("str", "con", "dex", "wis", "cha", "int")
    recommended_saves: tuple[AbilityKey, ...] = ("str", "con")
    grant_stealth_expertise: bool = False
    recommended_power_ids: tuple[str, ...] = ()


TACTICAL_ROLE_SPECS: dict[TacticalRole, TacticalRoleSpec] = {
    "standard": TacticalRoleSpec(
        key="standard",
        label="Standard",
        short_summary="Balanced baseline stats straight from the Forge of Foes CR table.",
        recommended_primary="str",
        ability_priority=("str", "con", "dex", "wis", "cha", "int"),
        recommended_saves=("str", "con"),
    ),
    "ambusher": TacticalRoleSpec(
        key="ambusher",
        label="Ambusher",
        short_summary="DEX/WIS focus, HP −20%, Stealth expertise; strikes from hiding and slips away.",
        hp_pct=80,
        recommended_primary="dex",
        ability_priority=("dex", "wis", "con", "int", "cha", "str"),
        recommended_saves=("dex", "wis"),
        grant_stealth_expertise=True,
        recommended_power_ids=("elusive", "duck_and_cover", "shadowy_movement", "distracting_attack", "vanish", "sneaky"),
    ),
    "artillery": TacticalRoleSpec(
        key="artillery",
        label="Artillery",
        short_summary="DEX/WIS focus, Attack +2, HP −20%; accurate long-range pressure that drops fast if cornered.",
        hp_pct=80,
        atk_delta=2,
        recommended_primary="dex",
        ability_priority=("dex", "wis", "int", "con", "cha", "str"),
        recommended_saves=("dex", "int"),
        recommended_power_ids=("ricochet", "quick_step", "mark_the_target", "pinning_shot", "arcane_blast"),
    ),
    "bruiser": TacticalRoleSpec(
        key="bruiser",
        label="Bruiser",
        short_summary="STR/CON focus, AC −2, DPR +25%; hits brutally hard in melee while easier to strike back.",
        ac_delta=-2,
        dmg_pct=125,
        recommended_primary="str",
        ability_priority=("str", "con", "dex", "wis", "int", "cha"),
        recommended_saves=("str", "con"),
        recommended_power_ids=("offense_over_defense", "opportunist", "goes_down_fighting", "frenzy", "lethal"),
    ),
    "controller": TacticalRoleSpec(
        key="controller",
        label="Controller",
        short_summary="INT/WIS focus, Save DC +2, DPR −15%; reshapes the battlefield with conditions and hazards.",
        dmg_pct=85,
        dc_delta=2,
        recommended_primary="int",
        ability_priority=("int", "wis", "con", "dex", "cha", "str"),
        recommended_saves=("int", "wis"),
        recommended_power_ids=("controlling_attacks", "controlling_spells", "telekinetic_grasp", "displace_enemies", "repulsion"),
    ),
    "defender": TacticalRoleSpec(
        key="defender",
        label="Defender",
        short_summary="CON/STR focus, AC +3, HP +30%, Saves +2, Attack −2; anchors the front line and protects allies.",
        ac_delta=3,
        hp_pct=130,
        atk_delta=-2,
        save_bonus=2,
        recommended_primary="str",
        ability_priority=("con", "str", "wis", "dex", "cha", "int"),
        recommended_saves=("str", "con", "wis"),
        recommended_power_ids=("stick_with_me", "blocker", "defender_reaction", "challenge_foe", "sentinel"),
    ),
    "leader": TacticalRoleSpec(
        key="leader",
        label="Leader",
        short_summary="CHA/WIS focus, HP −20%; commands, heals, and empowers nearby allies.",
        hp_pct=80,
        recommended_primary="cha",
        ability_priority=("cha", "wis", "con", "str", "dex", "int"),
        recommended_saves=("wis", "cha"),
        recommended_power_ids=("shout_orders", "heal_ally", "lead_by_example", "commander", "reposition", "inspire_troops"),
    ),
    "skirmisher": TacticalRoleSpec(
        key="skirmisher",
        label="Skirmisher",
        short_summary="DEX/CON focus, Speed +20 ft., AC −2; darts in and out of melee with high mobility.",
        ac_delta=-2,
        speed_delta=20,
        recommended_primary="dex",
        ability_priority=("dex", "con", "wis", "str", "cha", "int"),
        recommended_saves=("dex", "con"),
        recommended_power_ids=("nimble", "careful_steps", "knock_back", "hit_and_run", "nimble_reaction"),
    ),
}


# ---------------------------------------------------------------------------
# General-Use Combat Stat Block Starters (Forge of Foes pp. 13-14, CC-BY 4.0)
# ---------------------------------------------------------------------------

GENERAL_USE_STARTERS: dict[str, dict[str, Any]] = {
    "minion": {
        "label": "Minion (CR 1/8)",
        "summary": "Bandits, cultists, skeletons, giant rats — 1v1 vs L1 or swarms at L4+.",
        "name": "Minion",
        "size": "Medium",
        "creature_type": "Humanoid",
        "cr": "1/8",
        "primary_ability": "dex",
        "scores": {"str": 10, "dex": 12, "con": 10, "int": 10, "wis": 12, "cha": 10},
        "ac_source": "",
        "saves": [],
        "skills": {},
        "tactical_role": "standard",
        "attack": {"name": "Attack", "kind": "melee_or_ranged", "base_damage_dice": "1d6", "damage_type": "piercing"},
    },
    "soldier": {
        "label": "Soldier (CR 1/2)",
        "summary": "Guards, trained mercenaries, armed undead — Boss at L1, troops at L4–6+.",
        "name": "Soldier",
        "size": "Medium",
        "creature_type": "Humanoid",
        "cr": "1/2",
        "primary_ability": "str",
        "scores": {"str": 14, "dex": 12, "con": 12, "int": 10, "wis": 10, "cha": 10},
        "ac_source": "leather armor or natural armor",
        "saves": [],
        "skills": {},
        "tactical_role": "standard",
        "attack": {"name": "Weapon Strike", "kind": "melee_or_ranged", "base_damage_dice": "1d12", "damage_type": "slashing"},
    },
    "brute": {
        "label": "Brute (CR 2)",
        "summary": "Veterans, bodyguards, ogres, lesser fiends — Boss at L2, troops at L5–10.",
        "name": "Brute",
        "size": "Medium",
        "creature_type": "Humanoid",
        "cr": "2",
        "primary_ability": "str",
        "scores": {"str": 16, "dex": 12, "con": 14, "int": 10, "wis": 10, "cha": 8},
        "ac_source": "studded leather or natural armor",
        "saves": ["con"],
        "skills": {"Athletics": "prof"},
        "tactical_role": "bruiser",
        "attack": {"name": "Heavy Strike", "kind": "melee_or_ranged", "base_damage_dice": "1d12", "damage_type": "bludgeoning"},
    },
    "specialist": {
        "label": "Specialist (CR 4)",
        "summary": "Spies, assassins, hunters, elite scouts — Boss at L4, elite at L5.",
        "name": "Specialist",
        "size": "Medium",
        "creature_type": "Humanoid",
        "cr": "4",
        "primary_ability": "dex",
        "scores": {"str": 12, "dex": 18, "con": 14, "int": 10, "wis": 14, "cha": 12},
        "ac_source": "",
        "saves": ["dex", "wis"],
        "skills": {"Acrobatics": "prof", "Perception": "prof", "Stealth": "prof"},
        "tactical_role": "skirmisher",
        "attack": {"name": "Precision Strike", "kind": "melee_or_ranged", "base_damage_dice": "1d6", "damage_type": "piercing"},
    },
    "myrmidon": {
        "label": "Myrmidon (CR 7)",
        "summary": "High priests, war mages, elite fiends — Boss at L5, elite at L7.",
        "name": "Myrmidon",
        "size": "Medium",
        "creature_type": "Humanoid",
        "cr": "7",
        "primary_ability": "int",
        "scores": {"str": 10, "dex": 14, "con": 14, "int": 18, "wis": 14, "cha": 10},
        "ac_source": "chain shirt or natural armor",
        "saves": ["dex", "wis"],
        "skills": {"Perception": "prof"},
        "tactical_role": "artillery",
        "attack": {"name": "Arcane Strike", "kind": "ranged_spell", "base_damage_dice": "1d8", "damage_type": "force"},
    },
    "sentinel": {
        "label": "Sentinel (CR 11)",
        "summary": "Guardian constructs, greater fiends, outer planar champions — Boss at L7.",
        "name": "Sentinel",
        "size": "Large",
        "creature_type": "Construct",
        "cr": "11",
        "primary_ability": "str",
        "scores": {"str": 20, "dex": 16, "con": 16, "int": 10, "wis": 14, "cha": 10},
        "ac_source": "natural armor or magical protection",
        "saves": ["str", "dex"],
        "skills": {"Perception": "prof"},
        "tactical_role": "defender",
        "attack": {"name": "Glaive Slam", "kind": "melee_or_ranged", "base_damage_dice": "1d8", "damage_type": "slashing"},
    },
    "champion": {
        "label": "Champion (CR 15)",
        "summary": "Greater demons, vampires, liches, planar lords — Boss at L11, legendary-ready.",
        "name": "Champion",
        "size": "Large",
        "creature_type": "Fiend",
        "cr": "15",
        "primary_ability": "cha",
        "scores": {"str": 10, "dex": 12, "con": 18, "int": 12, "wis": 16, "cha": 22},
        "ac_source": "natural armor or magical protection",
        "saves": ["wis", "cha"],
        "skills": {"Perception": "prof"},
        "tactical_role": "leader",
        "is_legendary": True,
        "attack": {"name": "Sovereign Blast", "kind": "melee_or_ranged", "base_damage_dice": "1d8", "damage_type": "necrotic"},
    },
}


# ---------------------------------------------------------------------------
# Creature Type Templates (Forge of Foes pp. 7-11)
# ---------------------------------------------------------------------------

CREATURE_TYPE_TEMPLATES: dict[str, dict[str, Any]] = {
    "Aberration": {
        "senses": {"darkvision": 120},
        "languages": ["Deep Speech"],
        "telepathy_ft": 120,
        "resistances": [],
        "immunities": [],
        "condition_immunities": [],
        "primary_ability": "int",
        "saves": ["int", "wis"],
        "recommended_powers": ["grasping_tentacles", "dominating_gaze", "erase_memory", "displace_enemies"],
        "guidance": "High INT/WIS/CHA, darkvision 60–120 ft., Deep Speech or telepathy; weird control, mind-affecting saves, or grasping tentacles.",
    },
    "Beast": {
        "senses": {"darkvision": 60},
        "languages": [],
        "telepathy_ft": 0,
        "resistances": [],
        "immunities": [],
        "condition_immunities": [],
        "primary_ability": "str",
        "saves": ["str", "dex"],
        "recommended_powers": ["hit_and_run", "empowered_by_carnage", "pack_tactics", "retaliation"],
        "guidance": "Physical STR/DEX/CON focus, low INT/CHA, no languages; keen senses, pack tactics, pounce/charge, or natural climb/swim/fly speeds.",
    },
    "Celestial": {
        "senses": {"darkvision": 120},
        "languages": ["all"],
        "telepathy_ft": 120,
        "resistances": ["radiant", "bludgeoning, piercing, and slashing from nonmagical attacks"],
        "immunities": [],
        "condition_immunities": ["charmed", "exhaustion", "frightened"],
        "primary_ability": "cha",
        "saves": ["wis", "cha"],
        "recommended_powers": ["winged", "mirrored_judgment", "magic_resistance"],
        "guidance": "Radiant resistance, charmed/frightened/exhaustion immunity, darkvision/truesight 120 ft., telepathy, and flight or protective reactions.",
    },
    "Construct": {
        "senses": {"blindsight": 60, "darkvision": 60},
        "languages": ["understands the languages of its creator but can't speak"],
        "telepathy_ft": 0,
        "resistances": [],
        "immunities": ["poison", "psychic"],
        "condition_immunities": ["blinded", "charmed", "deafened", "exhaustion", "frightened", "paralyzed", "petrified", "poisoned"],
        "primary_ability": "str",
        "saves": ["str", "con"],
        "recommended_powers": ["armor_plating", "sentinel", "improved_critical_range", "erratic_gears"],
        "guidance": "High STR/CON, poison & psychic immunity, broad condition immunities, blindsight/darkvision 60 ft.; understands creator but rarely speaks.",
    },
    "Dragon": {
        "senses": {"blindsight": 60, "darkvision": 120},
        "languages": ["Common", "Draconic"],
        "telepathy_ft": 0,
        "resistances": [],
        "immunities": ["fire"],
        "condition_immunities": [],
        "primary_ability": "str",
        "saves": ["dex", "con", "wis", "cha"],
        "recommended_powers": ["dragons_breath", "dragons_gaze", "draconic_retaliation", "flaming_weapon"],
        "guidance": "Broad save proficiencies, blindsight + darkvision, elemental immunity, flight, recharge breath weapon, and bloodied retaliation.",
    },
    "Elemental": {
        "senses": {"darkvision": 60},
        "languages": ["Primordial"],
        "telepathy_ft": 0,
        "resistances": ["bludgeoning, piercing, and slashing from nonmagical attacks"],
        "immunities": ["fire", "poison"],
        "condition_immunities": ["exhaustion", "grappled", "paralyzed", "petrified", "poisoned", "prone", "restrained", "unconscious"],
        "primary_ability": "str",
        "saves": ["con"],
        "recommended_powers": ["elemental_attacks", "elemental_aura", "elemental_shroud", "elemental_seepage"],
        "guidance": "Strong physical scores, matching elemental resistance/immunity, poison & condition immunities, darkvision 60 ft., and elemental attacks or aura.",
    },
    "Fey": {
        "senses": {"darkvision": 60},
        "languages": ["Common", "Elvish", "Sylvan"],
        "telepathy_ft": 0,
        "resistances": [],
        "immunities": [],
        "condition_immunities": [],
        "primary_ability": "cha",
        "saves": ["dex", "cha"],
        "recommended_powers": ["teleporting_step", "beguiling_aura", "words_of_treachery", "charming_words"],
        "guidance": "Agile DEX/CHA focus, Sylvan/Elvish, darkvision 60 ft.; teleportation, illusions, charm/beguiling riders, and slippery movement.",
    },
    "Fiend": {
        "senses": {"darkvision": 120},
        "languages": ["Infernal", "Abyssal"],
        "telepathy_ft": 120,
        "resistances": ["cold", "fire", "lightning", "bludgeoning, piercing, and slashing from nonmagical attacks"],
        "immunities": ["poison"],
        "condition_immunities": ["poisoned"],
        "primary_ability": "str",
        "saves": ["str", "con", "cha"],
        "recommended_powers": ["empowered_by_death", "relish_your_failure", "magic_resistance", "delights_in_suffering"],
        "guidance": "Cold/fire/lightning resistance, poison immunity, darkvision 120 ft., telepathy; thrives on magic resistance and punishing failed saves or fallen foes.",
    },
    "Giant": {
        "senses": {},
        "languages": ["Common", "Giant"],
        "telepathy_ft": 0,
        "resistances": [],
        "immunities": [],
        "condition_immunities": [],
        "primary_ability": "str",
        "saves": ["str", "con"],
        "recommended_powers": ["forceful_blow", "shove_allies", "earthshaking_demise"],
        "guidance": "Massive STR/CON with lower DEX; sweeping knockbacks, thrown boulders, and heavy melee pressure.",
    },
    "Humanoid": {
        "senses": {},
        "languages": ["Common"],
        "telepathy_ft": 0,
        "resistances": [],
        "immunities": [],
        "condition_immunities": [],
        "primary_ability": "str",
        "saves": ["str", "con"],
        "recommended_powers": ["parry_and_riposte", "pack_tactics", "not_dead_yet", "reposition"],
        "guidance": "Flexible stats driven by role, gear, and ancestry; pull real weapons/armor and pick 1–2 tactical powers that define their fighting style.",
    },
    "Monstrosity": {
        "senses": {"darkvision": 60},
        "languages": [],
        "telepathy_ft": 0,
        "resistances": [],
        "immunities": [],
        "condition_immunities": [],
        "primary_ability": "str",
        "saves": ["str", "con"],
        "recommended_powers": ["devour_ally", "lingering_wound", "retaliation", "frenzy"],
        "guidance": "High CON + STR or DEX, low INT/CHA, rarely speaks; distinct mobility (climb/burrow/swim) and one memorable predatory gimmick.",
    },
    "Ooze": {
        "senses": {"blindsight": 60},
        "languages": [],
        "telepathy_ft": 0,
        "resistances": [],
        "immunities": [],
        "condition_immunities": ["blinded", "charmed", "deafened", "exhaustion", "frightened", "prone"],
        "primary_ability": "con",
        "saves": ["con"],
        "recommended_powers": ["malleable_form", "oozing_passage", "elongating_limbs", "adhesive_skin"],
        "guidance": "High CON, blindsight 60 ft., immune to blinded/charmed/prone/frightened; amorphous movement, acid/corrosive touch, or splitting.",
    },
    "Plant": {
        "senses": {"blindsight": 30},
        "languages": [],
        "telepathy_ft": 0,
        "resistances": ["bludgeoning", "piercing"],
        "immunities": [],
        "condition_immunities": ["blinded", "deafened", "exhaustion"],
        "primary_ability": "str",
        "saves": ["con"],
        "recommended_powers": ["poison_thorns", "grasping_roots", "poisonous_demise"],
        "guidance": "Low mental scores & slow speed (5–20 ft.), blindsight/darkvision, physical or elemental resistances; ambush roots, spores, or poison riders.",
    },
    "Undead": {
        "senses": {"darkvision": 60},
        "languages": ["understands all languages it knew in life but can't speak"],
        "telepathy_ft": 0,
        "resistances": [],
        "immunities": ["poison"],
        "condition_immunities": ["exhaustion", "poisoned"],
        "primary_ability": "con",
        "saves": ["con", "wis"],
        "recommended_powers": ["undead_resilience", "stench_of_death", "aura_of_demise", "withering_blow"],
        "guidance": "Poison & exhaustion immunity, darkvision 60 ft., no need to eat/breathe; necrotic riders, life drain, or refusing to stay down.",
    },
}


# ---------------------------------------------------------------------------
# Parameterized Forge of Foes Powers Catalog (CC-BY 4.0)
# Placeholders resolved live by CR: {cr}, {half_cr}, {2cr}, {3cr}, {4cr},
# {2_plus_cr}, {4_plus_cr}, {5_plus_cr}, {5_plus_half_cr}, {dpr}, {aoe_dmg},
# {dc_9}, {dc_10}, {dc_11}, {dc_12}, {dc_13}, {ac_dc}, {element}, {aura_dmg}
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ForgePowerSpec:
    id: str
    name: str
    section: FeatureSection
    category: str           # Common | Role | Type | Legendary | Lair
    theme: str              # e.g. Common, Bruiser, Defender, Dragon, Undead, Solo...
    recharge: str
    text_template: str
    supports_element: bool = False


FORGE_POWER_CATALOG: tuple[ForgePowerSpec, ...] = (
    # --- Common Monster Powers ---
    ForgePowerSpec(
        "damaging_aura", "Damaging Aura", "trait", "Common", "Common", "",
        "Any creature that moves within 10 feet of this creature for the first time on a turn or starts its turn there takes {cr} {element} damage.",
        supports_element=True,
    ),
    ForgePowerSpec(
        "damaging_weapon", "Damaging Weapon", "trait", "Common", "Common", "",
        "This creature's melee weapon attacks deal an extra {cr} {element} damage on a hit.",
        supports_element=True,
    ),
    ForgePowerSpec(
        "defender_reaction", "Defender", "reaction", "Common", "Defender", "",
        "When an ally within 5 feet of this creature is targeted by an attack or spell, this creature can make itself the intended target of the attack.",
    ),
    ForgePowerSpec(
        "delights_in_suffering", "Delights in Suffering", "trait", "Common", "Common", "",
        "When attacking a target whose current hit points are below half its hit point maximum, this creature has advantage on attack rolls and deals an extra {cr} damage on a hit.",
    ),
    ForgePowerSpec(
        "frenzy", "Frenzy", "trait", "Common", "Bruiser", "",
        "At the start of its turn, this creature can gain advantage on all melee weapon attack rolls made during this turn, but attack rolls against it have advantage until the start of its next turn.",
    ),
    ForgePowerSpec(
        "goes_down_fighting", "Goes Down Fighting", "reaction", "Common", "Bruiser", "",
        "When this creature is reduced to 0 hit points, it can immediately make one melee or ranged weapon attack before falling unconscious.",
    ),
    ForgePowerSpec(
        "lethal", "Lethal", "trait", "Common", "Bruiser", "",
        "This creature has a +{cr} bonus to damage rolls and scores a critical hit on an unmodified attack roll of 18–20.",
    ),
    ForgePowerSpec(
        "mark_the_target", "Mark the Target", "trait", "Common", "Artillery", "Recharge 3–6",
        "When this creature hits a target with a ranged attack, allies of this creature that can see the target have advantage on attack rolls against the target until the start of this creature's next turn.",
    ),
    ForgePowerSpec(
        "not_dead_yet", "Not Dead Yet", "trait", "Common", "Common", "1/Day",
        "When this creature is reduced to 0 hit points, it drops prone and is indistinguishable from a dead creature. At the start of its next turn, it stands up without using movement, regains {2cr} hit points, and takes its turn normally.",
    ),
    ForgePowerSpec(
        "parry_and_riposte", "Parry and Riposte", "reaction", "Common", "Warrior", "Recharge 6",
        "This creature adds +3 to its AC against one melee attack that would hit it. If the attack misses, this creature can immediately make one weapon attack against the attacker.",
    ),
    ForgePowerSpec(
        "quick_recovery", "Quick Recovery", "trait", "Common", "Solo", "",
        "At the start of its turn, this creature can attempt a saving throw against any effect on it that can be ended by a successful saving throw.",
    ),
    ForgePowerSpec(
        "refuse_to_surrender", "Refuse to Surrender", "trait", "Common", "Common", "",
        "While this creature's current hit points are below half its hit point maximum, it deals an extra {cr} damage with each of its attacks.",
    ),
    ForgePowerSpec(
        "reposition", "Reposition", "bonus_action", "Common", "Leader", "1/Day",
        "Each ally within 60 feet of this creature that can see and hear it can immediately move up to its speed without provoking opportunity attacks.",
    ),
    ForgePowerSpec(
        "sneaky", "Sneaky", "trait", "Common", "Ambusher", "",
        "This creature has advantage on Dexterity (Stealth) checks.",
    ),
    ForgePowerSpec(
        "spell_fuel", "Spell Fuel", "reaction", "Common", "Magic", "",
        "When a creature this creature can see (including itself) succeeds or fails on a saving throw against a spell or magical effect, this creature can expend a spell slot or daily spell use to force the target to reroll the saving throw.",
    ),
    ForgePowerSpec(
        "telekinetic_grasp", "Telekinetic Grasp", "action", "Common", "Controller", "",
        "One creature this creature can see within 100 feet weighing less than 400 pounds must succeed on a DC {dc_11} Strength saving throw or be pulled up to 80 feet directly toward this creature.",
    ),
    ForgePowerSpec(
        "vanish", "Vanish", "bonus_action", "Common", "Ambusher", "",
        "This creature takes the Disengage action and, if it has cover or obscurement, immediately takes the Hide action as part of the same bonus action.",
    ),
    # --- Role Powers ---
    ForgePowerSpec(
        "distracting_attack", "Distracting Attack", "trait", "Role", "Ambusher", "",
        "When this creature hits with an attack, it can become invisible until the start of its next turn.",
    ),
    ForgePowerSpec(
        "shadowy_movement", "Shadowy Movement", "trait", "Role", "Ambusher", "",
        "This creature can attempt to hide in dim light or lightly obscured terrain, and can make a Dexterity (Stealth) check to hide as part of its movement.",
    ),
    ForgePowerSpec(
        "elusive", "Elusive", "bonus_action", "Role", "Ambusher", "",
        "This creature takes the Dash, Disengage, or Hide action.",
    ),
    ForgePowerSpec(
        "duck_and_cover", "Duck and Cover", "trait", "Role", "Ambusher", "",
        "When this creature hits a target with an attack and has advantage on the attack roll, it deals an extra {2_plus_cr} damage.",
    ),
    ForgePowerSpec(
        "ricochet", "Ricochet", "reaction", "Role", "Artillery", "",
        "When this creature misses with a ranged attack, it can immediately reroll that attack.",
    ),
    ForgePowerSpec(
        "quick_step", "Quick Step", "reaction", "Role", "Artillery", "",
        "When this creature would make a ranged attack, it can first move 5 feet without provoking opportunity attacks.",
    ),
    ForgePowerSpec(
        "opportunist", "Opportunist", "trait", "Role", "Bruiser", "",
        "This creature can make an opportunity attack when any creature moves within its reach, even if that movement would not normally provoke an opportunity attack.",
    ),
    ForgePowerSpec(
        "offense_over_defense", "Offense over Defense", "bonus_action", "Role", "Bruiser", "",
        "Until the end of its turn, this creature deals an extra {cr} damage on attacks, but reduces its AC by 2 until the start of its next turn.",
    ),
    ForgePowerSpec(
        "controlling_attacks", "Controlling Attacks", "trait", "Role", "Controller", "",
        "When this creature hits a target with an attack, the target is subjected to a thematic condition (such as grappled, prone, or restrained) until the end of the target's next turn.",
    ),
    ForgePowerSpec(
        "stick_with_me", "Stick with Me", "trait", "Role", "Defender", "",
        "When this creature hits a target with an attack, the target has disadvantage on attack rolls against any creature other than this one until the end of the target's next turn.",
    ),
    ForgePowerSpec(
        "blocker", "Blocker", "trait", "Role", "Defender", "",
        "Any creature starting its turn within 5 feet of this creature has its speed halved until the end of that turn.",
    ),
    ForgePowerSpec(
        "shout_orders", "Shout Orders", "bonus_action", "Role", "Leader", "Recharge 4–6",
        "Up to six allies that can see and hear this creature can immediately move up to their speed or take an action.",
    ),
    ForgePowerSpec(
        "heal_ally", "Heal Ally", "bonus_action", "Role", "Leader", "",
        "One ally this creature can see and hear within 50 feet regains hit points equal to 25 percent of its hit point maximum.",
    ),
    ForgePowerSpec(
        "lead_by_example", "Lead by Example", "trait", "Role", "Leader", "",
        "When this creature hits a target with an attack, any ally that can see the target has advantage on attack rolls against the target until the start of this creature's next turn.",
    ),
    ForgePowerSpec(
        "nimble", "Nimble", "trait", "Role", "Skirmisher", "",
        "This creature ignores difficult terrain.",
    ),
    ForgePowerSpec(
        "careful_steps", "Careful Steps", "bonus_action", "Role", "Skirmisher", "",
        "This creature's movement does not provoke opportunity attacks until the end of its turn.",
    ),
    ForgePowerSpec(
        "knock_back", "Knock Back", "trait", "Role", "Skirmisher", "",
        "When this creature hits a target with an attack, it can push the target 5 feet away. If this creature is CR 4 or higher, the target must also succeed on a DC {dc_10} Strength saving throw or be knocked prone.",
    ),
    # --- Type & Theme Powers ---
    ForgePowerSpec(
        "grasping_tentacles", "Grasping Tentacles", "reaction", "Type", "Aberration", "",
        "When this creature hits with an attack, it sprouts a tentacle that grapples (escape DC {dc_11}) and restrains the target.",
    ),
    ForgePowerSpec(
        "dominating_gaze", "Dominating Gaze", "action", "Type", "Aberration", "Recharge 4–6",
        "One creature this creature can see within 60 feet must succeed on a DC {dc_12} Charisma saving throw or immediately make its most effective weapon or cantrip attack against another target chosen by this creature.",
    ),
    ForgePowerSpec(
        "hit_and_run", "Hit and Run", "action", "Type", "Beast", "",
        "This creature takes one of its other actions, then moves up to 30 feet without provoking opportunity attacks and can make a Dexterity (Stealth) check to hide if it ends in cover or obscurement.",
    ),
    ForgePowerSpec(
        "empowered_by_carnage", "Empowered by Carnage", "reaction", "Type", "Beast", "",
        "When this creature's melee attack reduces a target below half its hit point maximum or to 0 hit points, this creature can immediately move up to its speed and make another melee attack against a different target.",
    ),
    ForgePowerSpec(
        "winged", "Winged", "trait", "Type", "Celestial", "",
        "This creature has a flying speed equal to its best speed and can hover.",
    ),
    ForgePowerSpec(
        "mirrored_judgment", "Mirrored Judgment", "reaction", "Type", "Celestial", "",
        "When this creature is the sole target of an attack or spell, it can choose another valid target in range to also be targeted by the attack or spell.",
    ),
    ForgePowerSpec(
        "armor_plating", "Armor Plating", "trait", "Type", "Construct", "",
        "This creature has a +2 bonus to AC. Each time its hit points are reduced by one-quarter of its maximum, this bonus decreases by 1 (to a minimum penalty of −2).",
    ),
    ForgePowerSpec(
        "sentinel", "Sentinel", "trait", "Type", "Construct", "",
        "This creature can make opportunity attacks without using its reaction.",
    ),
    ForgePowerSpec(
        "dragons_breath", "Dragon's Breath", "action", "Type", "Dragon", "Recharge 5–6",
        "This creature exhales {element} energy in a 30-foot cone (Constitution save) or 60-foot line that is 5 feet wide (Dexterity save). Each creature in the area must make a DC {dc_12} saving throw, taking {4cr} {element} damage on a failed save, or half as much on a successful one.",
        supports_element=True,
    ),
    ForgePowerSpec(
        "dragons_gaze", "Dragon's Gaze", "bonus_action", "Type", "Dragon", "Recharge 6",
        "One creature within 60 feet must succeed on a DC {dc_13} Wisdom saving throw or become frightened. While frightened in this way, each time the target takes damage it takes an extra {half_cr} damage. The target can repeat the save at the end of each of its turns.",
    ),
    ForgePowerSpec(
        "draconic_retaliation", "Draconic Retaliation", "trait", "Type", "Dragon", "",
        "When this creature is reduced to half its hit points or fewer, it can immediately use its breath weapon or Multiattack action.",
    ),
    ForgePowerSpec(
        "elemental_aura", "Elemental Aura", "trait", "Type", "Elemental", "",
        "Any creature that moves within 10 feet of this creature for the first time on a turn or starts its turn there takes {aura_dmg} {element} damage.",
        supports_element=True,
    ),
    ForgePowerSpec(
        "elemental_shroud", "Elemental Shroud", "reaction", "Type", "Elemental", "1/Encounter",
        "When hit by a melee attack, this creature shrouds itself in {element} energy until the start of its next turn. Any creature that touches it or hits it with a melee attack within 5 feet (including the triggering attacker) takes {5_plus_cr} {element} damage.",
        supports_element=True,
    ),
    ForgePowerSpec(
        "teleporting_step", "Teleporting Step", "bonus_action", "Type", "Fey", "",
        "This creature teleports up to its walking speed to an unoccupied space it can see.",
    ),
    ForgePowerSpec(
        "beguiling_aura", "Beguiling Aura", "trait", "Type", "Fey", "",
        "An enemy that moves within 25 feet of this creature for the first time on a turn or starts its turn there must succeed on a DC {dc_10} Wisdom saving throw or be charmed by this creature until the end of its turn.",
    ),
    ForgePowerSpec(
        "empowered_by_death", "Empowered by Death", "trait", "Type", "Fiend", "",
        "When a creature within 30 feet of this creature dies, this creature regains {2cr} hit points.",
    ),
    ForgePowerSpec(
        "relish_your_failure", "Relish Your Failure", "trait", "Type", "Fiend", "",
        "When a creature within 50 feet fails a saving throw, this creature gains {half_cr} temporary hit points (or regains {half_cr} hit points if it already has temporary hit points).",
    ),
    ForgePowerSpec(
        "forceful_blow", "Forceful Blow", "reaction", "Type", "Giant", "Recharge 4–6",
        "When this creature hits a target with a weapon attack, roll 1d4 + 1; the target is pushed 5 times that many feet away.",
    ),
    ForgePowerSpec(
        "shove_allies", "Shove Allies", "action", "Type", "Giant", "",
        "This creature shoves any smaller allies within 5 feet, moving each up to 15 feet away. Each shoved ally can immediately make one melee weapon attack if a valid target is within reach.",
    ),
    ForgePowerSpec(
        "devour_ally", "Devour Ally", "bonus_action", "Type", "Monstrosity", "",
        "This creature swallows a smaller ally within 5 feet, reducing that ally to 0 hit points and regaining {3cr} hit points.",
    ),
    ForgePowerSpec(
        "lingering_wound", "Lingering Wound", "reaction", "Type", "Monstrosity", "Recharge 6",
        "When this creature deals damage with an attack, the target suffers a lingering wound, taking the same damage at the start of each of its turns until it succeeds on a DC 10 Constitution save at the end of its turn or receives a DC 10 Wisdom (Medicine) check.",
    ),
    ForgePowerSpec(
        "malleable_form", "Malleable Form", "trait", "Type", "Ooze", "",
        "This creature has advantage on checks to begin or escape a grapple and can move through a space as if two sizes smaller without squeezing.",
    ),
    ForgePowerSpec(
        "oozing_passage", "Oozing Passage", "trait", "Type", "Ooze", "",
        "This creature can move through the space of creatures of its size or smaller without provoking opportunity attacks; each such creature must succeed on a DC {dc_10} Strength save or be restrained until the end of its next turn.",
    ),
    ForgePowerSpec(
        "poison_thorns", "Poison Thorns", "bonus_action", "Type", "Plant", "Recharge 5–6",
        "The next time this creature hits with an attack, it deals extra poison damage equal to half the attack's damage and the target is poisoned until the end of its next turn.",
    ),
    ForgePowerSpec(
        "grasping_roots", "Grasping Roots", "trait", "Type", "Plant", "",
        "When a creature attempts to leave a space within 5 feet of this creature, it must succeed on a DC {dc_12} Strength saving throw or be restrained until the start of its next turn.",
    ),
    ForgePowerSpec(
        "undead_resilience", "Undead Resilience", "trait", "Type", "Undead", "",
        "If damage reduces this creature to 0 hit points, it makes a Constitution saving throw with a DC of 2 + the damage taken (unless the damage is radiant or from a critical hit). On a success, it drops to 1 hit point instead.",
    ),
    ForgePowerSpec(
        "stench_of_death", "Stench of Death", "trait", "Type", "Undead", "",
        "Any creature starting its turn within 10 feet of this creature must succeed on a DC {dc_10} Constitution saving throw or be poisoned until the start of its next turn. On a success, it is immune to this stench for 24 hours.",
    ),
    # --- Theme / Solo / Boss Powers ---
    ForgePowerSpec(
        "bloody_legendary_resistance", "Bloody Legendary Resistance", "trait", "Common", "Solo", "",
        "If this creature fails a saving throw, it can choose to succeed instead, taking {4_plus_cr} damage each time it uses this trait.",
    ),
    ForgePowerSpec(
        "magic_resistance", "Magic Resistance", "trait", "Common", "Solo", "",
        "This creature has advantage on saving throws against spells and other magical effects.",
    ),
    ForgePowerSpec(
        "pack_tactics", "Pack Tactics", "trait", "Common", "Warrior", "",
        "This creature has advantage on an attack roll against a target if at least one of this creature's allies is within 5 feet of the target and the ally isn't incapacitated.",
    ),
    ForgePowerSpec(
        "commander", "Commander", "trait", "Common", "Leader", "",
        "While this creature is at half its hit point maximum or above, each ally within 30 feet has a +2 bonus to attack and damage rolls.",
    ),
    ForgePowerSpec(
        "inspire_troops", "Inspire Troops", "reaction", "Common", "Leader", "",
        "When this creature succeeds on a saving throw or an attack roll against it misses, one ally that can see this creature gains {5_plus_half_cr} temporary hit points.",
    ),
    ForgePowerSpec(
        "careful_sorcery", "Careful Sorcery", "trait", "Common", "Magic", "",
        "When this creature casts a spell that forces creatures to make a saving throw, it can choose up to three of those creatures to be immune to the spell's effects.",
    ),
    ForgePowerSpec(
        "spell_shield", "Spell Shield", "reaction", "Common", "Magic", "",
        "When targeted by an attack, this creature can expend a spell slot or one daily spell use to add +4 to its AC until the start of its next turn.",
    ),
    ForgePowerSpec(
        "aura_of_demise", "Aura of Demise", "trait", "Common", "Undead", "",
        "Each enemy within 30 feet of this creature makes death saving throws with disadvantage.",
    ),
    ForgePowerSpec(
        "withering_blow", "Withering Blow", "bonus_action", "Common", "Undead", "Recharge 4–6",
        "The next time this creature hits with an attack, the target takes {5_plus_cr} necrotic damage at the start of each of its turns until it succeeds on a DC {dc_10} Constitution saving throw at the end of its turn or this creature dies.",
    ),
    ForgePowerSpec(
        "poisonous_demise", "Poisonous Demise", "trait", "Common", "Plant", "",
        "When reduced to 0 hit points, this creature releases a burst of {element} energy. Each creature within 30 feet must succeed on a DC {dc_10} Dexterity saving throw or take {2_plus_cr} {element} damage.",
        supports_element=True,
    ),
    ForgePowerSpec(
        "challenge_foe", "Challenge Foe", "bonus_action", "Common", "Defender", "Recharge 4–6",
        "The next time this creature hits a target, that target is challenged and has disadvantage on attack rolls against any creature other than this one until it succeeds on a DC {dc_10} Charisma save at the end of its turn.",
    ),
    ForgePowerSpec(
        "pinning_shot", "Pinning Shot", "trait", "Common", "Artillery", "",
        "When this creature hits with a ranged weapon attack, the target must succeed on a DC {dc_9} Strength saving throw or have its speed reduced to 0 until it succeeds on the save at the end of its turn.",
    ),
    ForgePowerSpec(
        "flaming_weapon", "Elemental Strike", "trait", "Common", "Dragon", "",
        "The first time on a turn this creature hits with a weapon attack, it deals an extra {4_plus_cr} {element} damage and the target smolders (vulnerability to {element} damage until it succeeds on a DC {dc_11} Constitution save at the end of its turn).",
        supports_element=True,
    ),
    ForgePowerSpec(
        "nimble_reaction", "Nimble Reaction", "reaction", "Common", "Skirmisher", "Recharge 4–6",
        "When this creature is the sole target of a melee attack, it can move up to its speed without provoking opportunity attacks; if it leaves the attacker's reach, the attack misses.",
    ),
    ForgePowerSpec(
        "retaliation", "Retaliation", "reaction", "Common", "Beast", "",
        "When hit by a creature it can see within reach, this creature can immediately make one opportunity attack against the attacker.",
    ),
    # --- Basic Legendary Actions (Forge of Foes p. 28) ---
    ForgePowerSpec(
        "leg_quick_movement", "Quick Movement", "legendary_action", "Legendary", "Legendary", "",
        "This creature moves up to its speed without provoking opportunity attacks.",
    ),
    ForgePowerSpec(
        "leg_attack", "Legendary Attack", "legendary_action", "Legendary", "Legendary", "",
        "This creature makes one melee or ranged attack.",
    ),
    ForgePowerSpec(
        "leg_blast", "Blast", "legendary_action", "Legendary", "Legendary", "Costs 2 Actions",
        "This creature targets up to three creatures in a 20-foot radius, 60-foot cone, or 100-foot line (5 feet wide). Each target must make a DC {dc_12} Dexterity saving throw, taking {4cr} {element} damage on a failed save, or half as much on a successful one.",
        supports_element=True,
    ),
    # --- Template Lair Actions (Forge of Foes p. 37) ---
    ForgePowerSpec(
        "lair_elemental_damage", "Elemental Surge", "lair_action", "Lair", "Lair", "",
        "A surge of {element} energy erupts at one creature this creature can see within 100 feet. The target must succeed on a DC {dc_10} Dexterity saving throw or take {2cr} {element} damage.",
        supports_element=True,
    ),
    ForgePowerSpec(
        "lair_falling_structure", "Collapsing Hazard", "lair_action", "Lair", "Lair", "",
        "Part of the ceiling, wall, or surrounding hazard collapses onto a creature within 100 feet. The target must succeed on a DC {dc_10} Dexterity save or take {cr} bludgeoning damage, be knocked prone, and be restrained (DC 10 Strength check as an action to escape).",
    ),
    ForgePowerSpec(
        "lair_telekinetic_grasp", "Lair Pull", "lair_action", "Lair", "Lair", "",
        "One creature in the lair weighing less than 400 pounds must succeed on a DC {dc_11} Strength saving throw or be pulled up to 40 feet directly toward a hazard or location chosen by this creature.",
    ),
)

FORGE_POWER_BY_ID: dict[str, ForgePowerSpec] = {p.id: p for p in FORGE_POWER_CATALOG}


# ---------------------------------------------------------------------------
# 5e Spell Slot Progression Tables & Caster Starter Packs
# ---------------------------------------------------------------------------

# Full caster slots by level (1..20) -> {spell_level_str: slot_count}
FULL_CASTER_SLOTS: dict[int, dict[str, int]] = {
    1:  {"1": 2},
    2:  {"1": 3},
    3:  {"1": 4, "2": 2},
    4:  {"1": 4, "2": 3},
    5:  {"1": 4, "2": 3, "3": 2},
    6:  {"1": 4, "2": 3, "3": 3},
    7:  {"1": 4, "2": 3, "3": 3, "4": 1},
    8:  {"1": 4, "2": 3, "3": 3, "4": 2},
    9:  {"1": 4, "2": 3, "3": 3, "4": 3, "5": 1},
    10: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 2},
    11: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 2, "6": 1},
    12: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 2, "6": 1},
    13: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 2, "6": 1, "7": 1},
    14: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 2, "6": 1, "7": 1},
    15: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 2, "6": 1, "7": 1, "8": 1},
    16: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 2, "6": 1, "7": 1, "8": 1},
    17: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 2, "6": 1, "7": 1, "8": 1, "9": 1},
    18: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 3, "6": 1, "7": 1, "8": 1, "9": 1},
    19: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 3, "6": 2, "7": 1, "8": 1, "9": 1},
    20: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 3, "6": 2, "7": 2, "8": 1, "9": 1},
}

# CR-Tiered Caster Starter Packs (SRD spell names — cleanly adapted by tier 1..4)
CASTER_STARTER_PACKS: dict[str, dict[str, Any]] = {
    "evoker": {
        "label": "Evoker Blaster",
        "ability": "int",
        "caster_class": "wizard",
        "tiers": {
            1: {"at_will": ["fire bolt", "mage hand", "prestidigitation"], "per_day_3": ["magic missile", "shield"], "per_day_2": ["burning hands"], "per_day_1": ["scorching ray"]},
            2: {"at_will": ["fire bolt", "mage hand", "ray of frost"], "per_day_3": ["magic missile", "shield", "misty step"], "per_day_2": ["fireball", "counterspell"], "per_day_1": ["ice storm", "wall of fire"]},
            3: {"at_will": ["fire bolt", "mage hand", "detect magic"], "per_day_3": ["shield", "counterspell", "fireball"], "per_day_2": ["cone of cold", "dimension door"], "per_day_1": ["chain lightning", "globe of invulnerability"]},
            4: {"at_will": ["fire bolt", "mage hand", "detect magic"], "per_day_3": ["counterspell", "fireball", "misty step"], "per_day_2": ["chain lightning", "wall of force"], "per_day_1": ["meteor swarm", "power word stun"]},
        },
    },
    "necromancer": {
        "label": "Necromancer",
        "ability": "int",
        "caster_class": "wizard",
        "tiers": {
            1: {"at_will": ["chill touch", "thaumaturgy"], "per_day_3": ["ray of sickness", "false life"], "per_day_2": ["blindness/deafness"], "per_day_1": ["animate dead"]},
            2: {"at_will": ["chill touch", "mage hand"], "per_day_3": ["false life", "blindness/deafness"], "per_day_2": ["vampiric touch", "animate dead"], "per_day_1": ["blight", "cloudkill"]},
            3: {"at_will": ["chill touch", "detect magic"], "per_day_3": ["blindness/deafness", "counterspell"], "per_day_2": ["blight", "circle of death"], "per_day_1": ["finger of death", "create undead"]},
            4: {"at_will": ["chill touch", "detect magic"], "per_day_3": ["counterspell", "blight"], "per_day_2": ["finger of death", "harm"], "per_day_1": ["power word kill", "disintegrate"]},
        },
    },
    "cleric": {
        "label": "Battle Cleric",
        "ability": "wis",
        "caster_class": "cleric",
        "tiers": {
            1: {"at_will": ["sacred flame", "guidance", "thaumaturgy"], "per_day_3": ["bless", "cure wounds"], "per_day_2": ["spiritual weapon"], "per_day_1": ["hold person"]},
            2: {"at_will": ["sacred flame", "thaumaturgy"], "per_day_3": ["cure wounds", "guiding bolt"], "per_day_2": ["spirit guardians", "dispel magic"], "per_day_1": ["flame strike", "banishment"]},
            3: {"at_will": ["sacred flame", "thaumaturgy"], "per_day_3": ["dispel magic", "spirit guardians"], "per_day_2": ["flame strike", "heal"], "per_day_1": ["fire storm", "harm"]},
            4: {"at_will": ["sacred flame", "thaumaturgy"], "per_day_3": ["dispel magic", "banishment"], "per_day_2": ["heal", "fire storm"], "per_day_1": ["earthquake", "mass heal"]},
        },
    },
    "enchanter": {
        "label": "Fey Enchanter",
        "ability": "cha",
        "caster_class": "bard",
        "tiers": {
            1: {"at_will": ["minor illusion", "vicious mockery"], "per_day_3": ["charm person", "faerie fire"], "per_day_2": ["mirror image"], "per_day_1": ["suggestion"]},
            2: {"at_will": ["minor illusion", "vicious mockery"], "per_day_3": ["misty step", "suggestion"], "per_day_2": ["hypnotic pattern", "greater invisibility"], "per_day_1": ["confusion", "dominate person"]},
            3: {"at_will": ["minor illusion", "detect thoughts"], "per_day_3": ["dimension door", "hypnotic pattern"], "per_day_2": ["dominate person", "hold monster"], "per_day_1": ["mass suggestion", "ottos irresistible dance"]},
            4: {"at_will": ["minor illusion", "invisibility"], "per_day_3": ["dimension door", "hold monster"], "per_day_2": ["mass suggestion", "feeblemind"], "per_day_1": ["dominate monster", "weird"]},
        },
    },
    "warlock": {
        "label": "Shadow Warlock",
        "ability": "cha",
        "caster_class": "warlock",
        "tiers": {
            1: {"at_will": ["eldritch blast", "minor illusion"], "per_day_3": ["hellish rebuke", "darkness"], "per_day_2": ["misty step"], "per_day_1": ["fear"]},
            2: {"at_will": ["eldritch blast", "mage hand"], "per_day_3": ["counterspell", "darkness", "misty step"], "per_day_2": ["hunger of hadar", "dimension door"], "per_day_1": ["synaptic static", "hold monster"]},
            3: {"at_will": ["eldritch blast", "invisibility"], "per_day_3": ["counterspell", "dimension door"], "per_day_2": ["hold monster", "circle of death"], "per_day_1": ["eyebite", "forcecage"]},
            4: {"at_will": ["eldritch blast", "invisibility"], "per_day_3": ["counterspell", "dimension door"], "per_day_2": ["forcecage", "finger of death"], "per_day_1": ["maddening darkness", "power word kill"]},
        },
    },
}


# ---------------------------------------------------------------------------
# Canonical 5e Dropdown Vocabularies
# ---------------------------------------------------------------------------

ABILITY_KEYS: tuple[AbilityKey, ...] = ("str", "dex", "con", "int", "wis", "cha")
ABILITY_LABELS: dict[AbilityKey, str] = {
    "str": "Strength",
    "dex": "Dexterity",
    "con": "Constitution",
    "int": "Intelligence",
    "wis": "Wisdom",
    "cha": "Charisma",
}

SIZE_HIT_DIE: dict[str, int] = {
    "Tiny": 4,
    "Small": 6,
    "Medium": 8,
    "Large": 10,
    "Huge": 12,
    "Gargantuan": 20,
}

ALIGNMENTS: tuple[str, ...] = (
    "unaligned",
    "any alignment",
    "any non-good alignment",
    "any evil alignment",
    "any chaotic alignment",
    "lawful good",
    "neutral good",
    "chaotic good",
    "lawful neutral",
    "neutral",
    "chaotic neutral",
    "lawful evil",
    "neutral evil",
    "chaotic evil",
)

DAMAGE_TYPES: tuple[str, ...] = (
    "acid",
    "bludgeoning",
    "cold",
    "fire",
    "force",
    "lightning",
    "necrotic",
    "piercing",
    "poison",
    "psychic",
    "radiant",
    "slashing",
    "thunder",
    "bludgeoning, piercing, and slashing from nonmagical attacks",
)

ELEMENTAL_DAMAGE_TYPES: tuple[str, ...] = (
    "acid",
    "cold",
    "fire",
    "force",
    "lightning",
    "necrotic",
    "poison",
    "psychic",
    "radiant",
    "thunder",
)

CONDITIONS: tuple[str, ...] = (
    "blinded",
    "charmed",
    "deafened",
    "exhaustion",
    "frightened",
    "grappled",
    "incapacitated",
    "paralyzed",
    "petrified",
    "poisoned",
    "prone",
    "restrained",
    "stunned",
    "unconscious",
)

COMMON_LANGUAGES: tuple[str, ...] = (
    "Common",
    "Abyssal",
    "Celestial",
    "Deep Speech",
    "Draconic",
    "Dwarvish",
    "Elvish",
    "Giant",
    "Gnomish",
    "Goblin",
    "Halfling",
    "Infernal",
    "Orc",
    "Primordial",
    "Sylvan",
    "Undercommon",
    "all",
    "understands Common but can't speak",
)

SKILLS_WITH_ABILITY: dict[str, AbilityKey] = {
    "Acrobatics": "dex",
    "Animal Handling": "wis",
    "Arcana": "int",
    "Athletics": "str",
    "Deception": "cha",
    "History": "int",
    "Insight": "wis",
    "Intimidation": "cha",
    "Investigation": "int",
    "Medicine": "wis",
    "Nature": "int",
    "Perception": "wis",
    "Performance": "cha",
    "Persuasion": "cha",
    "Religion": "int",
    "Sleight of Hand": "dex",
    "Stealth": "dex",
    "Survival": "wis",
}

# Dynamic formula chips shown in the Custom Power Composer
CUSTOM_FORMULA_CHIPS: tuple[tuple[str, str, str], ...] = (
    ("{ac_dc}", "FoF DC", "Baseline Save DC for this CR (+ DC offset)"),
    ("{dc_10}", "10+½CR", "DC = 10 + 1/2 CR"),
    ("{dc_12}", "12+½CR", "DC = 12 + 1/2 CR"),
    ("{cr}", "CR", "Flat damage or bonus equal to CR (min 1)"),
    ("{2cr}", "2×CR", "2 × CR damage or healing"),
    ("{4cr}", "4×CR", "4 × CR breath/blast damage"),
    ("{dpr}", "DPR", "Full single-target Damage per Round"),
    ("{aoe_dmg}", "½ DPR", "Half DPR (Forge of Foes AoE target damage)"),
)
