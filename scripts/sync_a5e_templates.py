"""Generate data/a5e/monster_templates.json from official Level Up: A5e templates.

Covers all 14 official templates from Monstrous Menagerie I (p. 525) & II (p. 310),
3 planar templates from Planestrider's Journal (Shadow Creature, Fiendish, Celestial),
and 2 adventure templates from To Save A Kingdom (Fogborn, Fiendbloom) — 19 total,
with structured mechanical metadata for automatic Combat Tracker preview and stat-block attachment.
"""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = REPO_ROOT / "data" / "a5e" / "monster_templates.json"
STYLE_A5E = "Level Up: Advanced 5e"


def build_a5e_templates() -> list[dict]:
    items = [
        # --- Monstrous Menagerie I (7 Templates) ---
        {
            "name": "Dragon Lich",
            "reference": "A5e MM (Templates)",
            "description": "A5e MM Template: Turns an adult or older spellcasting dragon into an Undead (dragon) with half-necrotic breath, necrotic/poison immunity, Rejuvenation, and Turn Resistance.",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any adult or older dragon with spellcasting ability may become a dragon lich. It retains all statistics of the original dragon except as noted below.\n\n"
                    "**Type.** Undead (dragon).\n\n"
                    "**Breath Weapon.** Half of its breath weapon damage is the original damage type and half is necrotic damage.\n\n"
                    "**Expanded Spell List.** Can cast *animate dead* (no material components) 3/day. An ancient or older dragon can also cast *create undead* (no material components) 3/day.\n\n"
                    "**Immunities.** Immune to necrotic and poison damage; immune to charmed, fatigued, frightened, paralyzed, and poisoned.\n\n"
                    "**Legendary Resistance (3/Day, Replaces Base).** When the dragon fails a saving throw, it can choose to succeed instead. When it does, it loses Undead Telepathy and undead creatures under its control are incapacitated until the end of its next turn.\n\n"
                    "**Rejuvenation.** If it has a soul vessel, a destroyed dragon lich gains a new body in 1d10 days within 10 feet of the soul vessel, regaining all hit points.\n\n"
                    "**Turn Resistance.** Advantage on saving throws against any effect that turns undead.\n\n"
                    "**Undead Nature & Telepathy.** Requires no air, sustenance, or sleep; communicates telepathically with undead within 120 feet."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "necrotic, poison",
                    "condition_immunities": "charmed, fatigued, frightened, paralyzed, poisoned",
                    "prefix_name": "Dragon Lich",
                },
            },
        },
        {
            "name": "Half-Dragon (A5e)",
            "reference": "A5e MM (Templates)",
            "description": "A5e MM Template: Grants blindsight 10 ft., darkvision 60 ft., Draconic, breath weapon resistance, matching-CR dragon breath weapon, and 60 ft. fly speed at CR 9+.",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "A beast, humanoid, giant, or monstrosity can become a half-dragon. It keeps its statistics, except as follows.\n\n"
                    "**Languages.** If it knows languages, it speaks Draconic in addition to the ones it knows.\n\n"
                    "**Senses.** Gains blindsight 10 feet and darkvision 60 feet.\n\n"
                    "**Resistances.** Gains resistance to a damage type dealt by the breath weapon of its dragon half.\n\n"
                    "**Breath Weapon.** Uses the Breath Weapon attack of the oldest dragon of its type whose CR is equal to or lower than the half-dragon's CR (minimum wyrmling).\n\n"
                    "**Wings.** If the half-dragon's CR is 9 or higher, it gains wings and a fly speed of 60 feet."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Half-Dragon",
                },
            },
        },
        {
            "name": "Merfolk",
            "reference": "A5e MM (Templates)",
            "description": "A5e MM Template: Converts any NPC into an Amphibious merfolk with Speed 10 ft., swim 40 ft., darkvision 30 ft., and bonus-action Trident attack at CR 2+.",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any NPC can be a merfolk. A merfolk NPC retains all its statistics except as noted below.\n\n"
                    "**Speed.** Speed 10 feet, swim 40 feet.\n\n"
                    "**Senses.** Gains darkvision 30 feet.\n\n"
                    "**Languages.** Speaks Aquan and Common.\n\n"
                    "**Amphibious.** Can breathe air and water.\n\n"
                    "**Bonus Action — Trident (CR 2+ Only).** While wielding a trident, the merfolk can make a trident attack as a bonus action."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Merfolk",
                },
            },
        },
        {
            "name": "Sahuagin",
            "reference": "A5e MM (Templates)",
            "description": "A5e MM Template: Converts any NPC into a sahuagin with swim 40 ft., darkvision 120 ft., Blood Frenzy, Shark Telepathy, Claw action, and Bite bonus action.",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any NPC can be a sahuagin. A sahuagin NPC retains all its statistics except as noted below.\n\n"
                    "**Speed & Senses.** Gains swim speed 40 feet and darkvision 120 feet. Speaks Sahuagin.\n\n"
                    "**Blood Frenzy.** Advantage on melee attack rolls against creatures that don't have all their hit points.\n\n"
                    "**Limited Amphibiousness.** Can breathe air and water; when breathing air, must immerse itself in water once every 4 hours or begin to suffocate.\n\n"
                    "**Shark Telepathy.** Can command any shark within 120 feet using magical telepathy.\n\n"
                    "**Action — Claw.** *Melee Weapon Attack:* PB + STR to hit, reach 5 ft., one target. *Hit:* 1d8 + STR slashing damage.\n\n"
                    "**Bonus Action — Bite.** *Melee Weapon Attack:* PB + STR to hit, reach 5 ft., one target. *Hit:* 1d4 + STR piercing damage."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Sahuagin",
                },
            },
        },
        {
            "name": "Skeleton",
            "reference": "A5e MM (Templates)",
            "description": "A5e MM Template: Animates any boned beast, giant, humanoid, or monstrosity as Undead with bludgeoning vulnerability, poison/fatigue immunity, and darkvision 60 ft.",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any beast, giant, humanoid, or monstrosity that has bones can be animated as a skeleton. It retains all its statistics except as noted below.\n\n"
                    "**Type.** Undead. Does not require air, sustenance, or sleep.\n\n"
                    "**Ability Scores.** Mental scores reduced to (unless already lower): INT 6 (-2), WIS 8 (-1), CHA 5 (-3). Loses all skills.\n\n"
                    "**Defenses.** Gains vulnerability to bludgeoning damage, and immunity to poison damage, fatigue, and the poisoned condition.\n\n"
                    "**Senses & Languages.** Gains darkvision 60 feet. Understands the languages it knew in life but can't speak or take any action requiring speech or vocalization.\n\n"
                    "**Traits & Magic.** Loses all traits, spellcasting abilities, and actions that create magical effects."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "bludgeoning",
                    "resistances": "",
                    "immunities": "poison",
                    "condition_immunities": "fatigue, poisoned",
                    "prefix_name": "Skeletal",
                },
            },
        },
        {
            "name": "Zombie",
            "reference": "A5e MM (Templates)",
            "description": "A5e MM Template: Raises any beast, dragon, giant, humanoid, or monstrosity as Undead with poison/fatigue immunity, Undead Fortitude (1/Day), and Grab/Bite attacks.",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any beast, dragon, giant, humanoid, or monstrosity can be raised as a zombie. It retains all its stats except as noted below.\n\n"
                    "**Type.** Undead. Does not require air, sustenance, or sleep.\n\n"
                    "**Ability Scores & Speed.** Ability scores reduced to (unless lower): DEX 6 (-2), INT 3 (-4), WIS 8 (-1), CHA 4 (-3). Speed reduced by 10 ft. (or to 30 ft., whichever is lower). Loses all skill and saving throw proficiencies.\n\n"
                    "**Defenses & Senses.** Gains immunity to poison damage, fatigue, and the poisoned condition, plus darkvision 60 feet. Understands languages known in life but can't speak.\n\n"
                    "**Traits.** Loses all traits, spellcasting, magical actions, bonus actions, and legendary actions, and gains **Undead Fortitude (1/Day)** (when reduced to 0 HP by non-radiant, non-critical damage, drops to 1 HP, falls prone, and is stunned until the end of its next turn).\n\n"
                    "**Actions.** Gains *Grab* (STR-based, 1d6 bludgeoning +1d6 per size above Medium, grapples at Maneuver DC) and *Bite* (1d10 piercing +1d10 per size above Medium vs grappled target, heals damage dealt). Optional traits: *Infectious Bite*, *Vile Discharge*, or *Vigor Mortis*."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "poison",
                    "condition_immunities": "fatigue, poisoned",
                    "prefix_name": "Zombie",
                },
            },
        },
        {
            "name": "Squad (5–10 Creatures)",
            "reference": "A5e MM (Templates)",
            "description": "A5e MM Template: Combines 5–10 identical CR ≤ 3 creatures into one Squad with 5× HP, CR = (old CR × 4) + 2, 5× damage (halved when bloodied), Area Vulnerability, and Squad Dispersal.",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Treats a group of 5 to 10 identical creatures (best for CR 3 or lower, Small or larger) as a single stat block.\n\n"
                    "**Size & Type.** Size increases by one category (Small becomes Large). Type becomes 'group of [size and type]'.\n\n"
                    "**CR & HP.** New CR = (old CR × 4) + 2, rounded up (update proficiency bonus accordingly). Hit points, bloodied threshold, and hit dice are multiplied by 5.\n\n"
                    "**Area Vulnerability.** Takes double damage from any effect that targets an area.\n\n"
                    "**Squad.** When subjected to a single-target spell, attack, or effect, it takes any damage but ignores other effects. Can share space with Medium or smaller creatures/objects and move through any opening large enough for one base creature without squeezing.\n\n"
                    "**Squad Dispersal.** When reduced to 0 hit points, breaks into 2 (1d4) bloodied base creatures.\n\n"
                    "**Damage & Healing.** Any damaging or healing action/trait deals or restores 5× normal (halved while bloodied)."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 5,
                    "cr_formula": "squad",
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Squad of",
                },
            },
        },
        # --- Monstrous Menagerie II (7 Templates) ---
        {
            "name": "Carcine",
            "reference": "A5e MM2 (Templates)",
            "description": "A5e MM2 Template: Assimilates any corporeal creature into an armored crabfolk (+2 AC, +1 CR, +1 melee damage die, Amphibious, swim 30 ft., darkvision 60 ft.).",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any creature with a physical body can be turned into a carcine. It retains all its statistics except as noted below.\n\n"
                    "**Chitin & Deadly.** Armor Class increases by +2 (loses any fly speed). Challenge Rating increases by +1.\n\n"
                    "**Massive Strength.** Melee weapon attacks deal one additional die of damage.\n\n"
                    "**Amphibious, Speed & Senses.** Can breathe air and water, gains swim speed 30 feet, darkvision 60 feet, and learns the Carcine language if it knows at least one language.\n\n"
                    "**Pheromones.** Aware of the presence and approximate health of any carcine within 120 feet."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 2,
                    "cr_delta": 1,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Carcine",
                },
            },
        },
        {
            "name": "Polychromatic Dragon",
            "reference": "A5e MM2 (Templates)",
            "description": "A5e MM2 Template: Merges two dragons into an Elite two-headed dragon (2× HP, Elite Monster = 2× encounter CR, Elite Recovery, Secondary Breath Weapon legendary action).",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Choose a base dragon and a secondary dragon of the same age category and equal or lesser CR.\n\n"
                    "**Hit Points & Elite Status.** Has twice the base dragon's hit points and becomes an **Elite** monster (equivalent to two monsters of its CR).\n\n"
                    "**Combined Statistics.** Gains the damage resistances, damage immunities, condition immunities, and best special senses of both dragons (loses Change Shape if any).\n\n"
                    "**Legendary Action — Elite Recovery (Bloodied Only).** Ends one negative effect currently affecting it, even while unconscious or incapacitated (so long as it has at least 1 HP).\n\n"
                    "**Legendary Action — Secondary Breath Weapon (Costs 3 Actions, Recharge 5–6).** Uses the secondary dragon's breath weapon on its own independent recharge."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 2,
                    "set_monster_role": "elite",
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Polychromatic",
                },
            },
        },
        {
            "name": "Runic Guardian",
            "reference": "A5e MM2 (Templates)",
            "description": "A5e MM2 Template: Upgrades a construct/guardian into an Elite fighting puzzle (2× encounter CR) with a Runic Ward reducing all damage by 2 × CR while any of 3 runes stays active.",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any guardian/construct can become a runic guardian. It retains its statistics except as follows.\n\n"
                    "**Challenge Rating (Elite).** Becomes an **Elite** monster (equivalent to two monsters of its CR, worth twice as much XP; HP is unchanged because nullifying runes serves as the puzzle phase).\n\n"
                    "**Runic Ward.** Marked by three glowing runes, each nullified by a specific puzzle action (e.g., targeted AC attack, Performance check vs Maneuver DC, or elemental spell). Whenever the guardian fails a saving throw, it can nullify one rune to succeed instead. While at least one rune remains active, **all damage taken is reduced by 2 × CR**. Nullified runes reactivate after 24 hours if the guardian has at least 1 HP."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "set_monster_role": "elite",
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Runic",
                },
            },
        },
        {
            "name": "Reborn God Avatar",
            "reference": "A5e MM2 (Templates)",
            "description": "A5e MM2 Template: Scales an Elite Reborn God down to a Standard non-elite earthly avatar (half XP, 1× CR, dies immediately when bloodied).",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Creates an earthly avatar with half the power of an Elite Reborn God (e.g., Gloriana, Morius, or Rhiz'Quethar).\n\n"
                    "**Lesser Power.** The avatar is no longer an Elite monster: its XP value is halved and it counts as one standard monster of its CR instead of two.\n\n"
                    "**Bloodied Dissolution.** When the avatar becomes bloodied (reaches half HP), it instantly dies.\n\n"
                    "**Divided Self.** Controlled by its god, who shares its senses, but cannot enter the god's domain and damage/effects on the avatar do not affect the god."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "set_monster_role": "standard",
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Avatar of",
                },
            },
        },
        {
            "name": "Infested (The Skar)",
            "reference": "A5e MM2 (Templates)",
            "description": "A5e MM2 Template: Corrupts any non-undead, non-construct into an Aberration with climb speed, darkvision 60 ft., resistance to nonmagical non-silvered weapons, and Infectious Skarring.",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any non-undead, non-construct creature can be infested by the Skar. It retains all its statistics except as noted below.\n\n"
                    "**Type, Speed & Senses.** Type changes to Aberration; gains a climb speed equal to its Speed and darkvision 60 feet.\n\n"
                    "**Damage Resistances.** Resistance to damage from nonmagical, non-silvered weapons.\n\n"
                    "**Infectious.** Whenever it damages a creature with a melee attack, the target is exposed to the skarring (CON save DC 10 + attacker's CON mod; 3 hourly failures turn the target Infested).\n\n"
                    "**Silent Spread.** Advantage on Deception checks made to hide its diseased nature.\n\n"
                    "**Skarred Path.** Makes a DC 13 Wisdom save after each long rest; after 3 total failures, transforms into a skateskar (Tiny), skarred (Small–Large), or skarred behemoth (Huge+)."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "nonmagical, non-silvered weapons",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Infested",
                },
            },
        },
        {
            "name": "Intelligent Arachnid",
            "reference": "A5e MM2 (Templates)",
            "description": "A5e MM2 Template: Awakens any spider to sentience (INT ≥ 10, Common + 2 languages, Planar Telepathy, 1/day contact other plane without a saving throw).",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any spider creature can awaken with unusual intelligence, gaining the following changes.\n\n"
                    "**Intelligence & Languages.** Intelligence is at least 10. Can speak Common and two other languages.\n\n"
                    "**Planar Telepathy.** Connected psychically to a distributed web of intelligent arachnids regardless of plane or distance. By tapping into this network, it can cast *contact other plane* 1/day without needing to make an Intelligence saving throw."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Intelligent",
                },
            },
        },
        {
            "name": "Drowner (Zombie)",
            "reference": "A5e MM2 (Templates)",
            "description": "A5e MM2 Template: Converts any zombie into an aquatic Drowner with a swim speed equal to its Speed and the underwater suffocating Siren's Dirge action.",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any zombie can be made into a drowner.\n\n"
                    "**Speed.** Gains a swim speed equal to its Speed.\n\n"
                    "**Action — Siren's Dirge.** Emits a terrible wail audible only underwater. One creature within 10 feet that can hear it must succeed on a Constitution saving throw (DC = 8 + PB + CON mod) or lose its breath and immediately begin suffocating if it needs to breathe air."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Drowner",
                },
            },
        },
        # --- Planestrider's Journal (3 Templates) ---
        {
            "name": "Shadow Creature (A5e)",
            "reference": "A5e Planestrider (Templates)",
            "description": "A5e Planestrider Template: Converts any non-undead creature into an Undead shadow echo (+1 CR, darkvision 120 ft., Stealth, radiant vulnerability, necrotic/poison/fatigue immunity, Amorphous, Shadow Sneak, Sunlight Weakness).",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any non-undead creature can be mimicked by animated shadows. A shadow creature retains all its statistics except as noted below.\n\n"
                    "**Type.** Undead. Does not require air, sustenance, or sleep.\n\n"
                    "**Challenge Rating.** Increases by 1 (recalculate proficiency bonus if necessary).\n\n"
                    "**Skills.** Gains proficiency in Stealth.\n\n"
                    "**Vulnerability.** Vulnerable to radiant damage.\n\n"
                    "**Immunities.** Immune to necrotic and poison damage, and to the fatigued and poisoned conditions.\n\n"
                    "**Senses.** Gains darkvision 120 feet.\n\n"
                    "**Amorphous.** Can pass through an opening as narrow as 1 inch wide without squeezing.\n\n"
                    "**Shadow Sneak.** Can take the Hide action even while obscured only by dim light or darkness.\n\n"
                    "**Sunlight Weakness.** While in sunlight, has disadvantage on attack rolls, ability checks, and saving throws."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 1,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "radiant",
                    "resistances": "",
                    "immunities": "necrotic, poison",
                    "condition_immunities": "fatigued, poisoned",
                    "prefix_name": "Shadow",
                },
            },
        },
        {
            "name": "Fiendish (A5e)",
            "reference": "A5e Planestrider (Templates)",
            "description": "A5e Planestrider Template: Converts any non-fiend into a Fiend (+1 CR, cold & nonmagical weapon resistance, fire/poison/poisoned immunity, darkvision 60/120 ft., Infernal, Evil aura, Magic Resistance).",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any non-fiend creature can have the fiendish template. It retains all its statistics except as noted below.\n\n"
                    "**Type.** Fiend.\n\n"
                    "**Challenge Rating.** Increases by 1 (recalculate proficiency bonus if necessary).\n\n"
                    "**Resistances.** Resistant to cold damage and damage from nonmagical weapons.\n\n"
                    "**Immunities.** Immune to fire and poison damage, and to the poisoned condition.\n\n"
                    "**Senses.** Gains darkvision 60 feet (or increases existing darkvision to 120 feet).\n\n"
                    "**Languages.** If capable of language, understands, speaks, reads, writes, and signs Infernal.\n\n"
                    "**Evil.** Radiates an Evil aura.\n\n"
                    "**Magic Resistance.** Advantage on saving throws against spells and magical effects."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 1,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "cold; damage from nonmagical weapons",
                    "immunities": "fire, poison",
                    "condition_immunities": "poisoned",
                    "prefix_name": "Fiendish",
                },
            },
        },
        {
            "name": "Celestial (A5e)",
            "reference": "A5e Planestrider (Templates)",
            "description": "A5e Planestrider Template: Converts any non-celestial into a Celestial (+2 CR, +20 ft. Speed, nonmagical weapon resistance, poison/radiant/poisoned immunity, Angelic Weapons +3d6 radiant, Good aura, Magic Resistance).",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any non-celestial creature can have the celestial template. It retains all its statistics except as noted below.\n\n"
                    "**Type.** Celestial.\n\n"
                    "**Challenge Rating.** Increases by 2 (recalculate proficiency bonus if necessary).\n\n"
                    "**Speed.** Speed increases by 20 feet.\n\n"
                    "**Resistances.** Resistant to damage from nonmagical weapons.\n\n"
                    "**Immunities.** Immune to poison and radiant damage, and to the poisoned condition.\n\n"
                    "**Senses.** Gains darkvision 60 feet (or increases existing darkvision to 120 feet).\n\n"
                    "**Languages.** If capable of language, understands, speaks, reads, writes, and signs Celestial.\n\n"
                    "**Angelic Weapons.** Weapon attacks are magical and deal an extra 10 (3d6) radiant damage on a hit.\n\n"
                    "**Good.** Radiates a Good aura.\n\n"
                    "**Magic Resistance.** Advantage on saving throws against spells and other magical effects."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 2,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "damage from nonmagical weapons",
                    "immunities": "poison, radiant",
                    "condition_immunities": "poisoned",
                    "prefix_name": "Celestial",
                },
            },
        },
        # --- To Save A Kingdom (2 Templates) ---
        {
            "name": "Fogborn",
            "reference": "A5e To Save A Kingdom (Templates)",
            "description": "A5e To Save A Kingdom Template: Grants any undead Fogwalk (ignores difficult/damaging terrain, leaves lightly obscured fog) and Water Walker (swim speed equal to Speed and walks on water).",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any undead can become a fogborn. It retains all its statistics and gains the following traits.\n\n"
                    "**Fogwalk.** Ignores difficult terrain and damaging effects from terrain as long as its movement takes it in a direct horizontal path and ends in an unoccupied space able to support it. When it enters or leaves a square, that area becomes lightly obscured by fog until the start of the fogborn's next turn.\n\n"
                    "**Water Walker.** Gains a swim speed equal to its Speed, and can move across water as if it were solid ground."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Fogborn",
                },
            },
        },
        {
            "name": "Fiendbloom",
            "reference": "A5e To Save A Kingdom (Templates)",
            "description": "A5e To Save A Kingdom Template: Symbiotic fiendish flora template (Doubletyped Fiend/Plant, fire resistance, Dreaded Winter cold slow, and Hellspore Seeding 30-ft. death burst).",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Any creature can form a parasitic relationship with fiendbloom and gain the fiendbloom template. It retains all its statistics except as noted below.\n\n"
                    "**Doubletyped.** For the purposes of features, spells, and traits, its type becomes both fiend and plant.\n\n"
                    "**Dreaded Winter.** Loses any resistance or immunity to cold damage. When it takes cold damage equal to or greater than its proficiency bonus, its Speed is reduced by 10 feet until the end of its next turn.\n\n"
                    "**Fiendbloom Fireward.** Gains resistance to fire damage (and loses fire vulnerability if it had it).\n\n"
                    "**Hellspore Seeding.** When the fiendbloom creature dies, it explodes with hellspores in a 30-foot radius. Each creature in the area makes a Constitution saving throw against the creature's maneuver DC or becomes infected with hellspore blight."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "fire",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Fiendbloom",
                },
            },
        },
        # --- Martial Artistry: A Compendium of Combat (2 Templates, pp. 122-123) ---
        {
            "name": "Minion (Martial Artistry)",
            "reference": "Martial Artistry (Templates)",
            "description": "Martial Artistry Template (CR 1-20): 1-hit battlefield minion (20% XP CR 1-4 / 10% XP CR 5-20), Evasive saving throws, single action or bonus action (no Multiattack), damage adds half CR instead of ability mod.",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Can be applied to any creature with CR 1–20. Retains base statistics except as noted below.\n\n"
                    "**Creature Type.** Gains the Minion subtype.\n\n"
                    "**Easily Defeated.** Immediately defeated if it takes damage from any source (killed, plays dead, or flees). *Minion Swarm option:* Large swarm takes 2 hits, Huge swarm takes 3 hits (or defeated immediately if entirely inside an instantaneous damaging AoE).\n\n"
                    "**Evasive.** Takes no damage on a failed saving throw against a save-for-half effect; instead, all minions in the battle gain a stacking level of fatigue.\n\n"
                    "**Actions.** May move normally and take either an action OR a bonus action (not both). No Multiattack, Extra Attack, legendary actions, passive damaging traits, or reactions other than opportunity attacks. Attack-triggered saving throws apply only on a natural 20.\n\n"
                    "**Damage.** Weapon/natural attack hits add half CR (rounded down) instead of an ability modifier.\n\n"
                    "**XP & Encounter Building.** Grants 20% normal XP (CR 1–4) or 10% normal XP (CR 5–20). Combat maneuvers targeting a minion may target +1 additional minion per degree."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Minion",
                },
            },
        },
        {
            "name": "Grunt (Martial Artistry)",
            "reference": "Martial Artistry (Templates)",
            "description": "Martial Artistry Template (CR 1-20): Tougher damage-threshold minion with HP = 8 + Con + CR; defeated only if dealt its full HP in one turn (resets to full otherwise), 40% XP (CR 1-4) or 20% XP (CR 5-20).",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": (
                    "Can be applied to any creature with CR 1–20. Tougher streamlined minion that cannot be dispatched as easily as a 1-hit minion.\n\n"
                    "**Creature Type.** Gains the Minion subtype.\n\n"
                    "**Hit Points & Damage Threshold.** HP equals `8 + Constitution score + CR`. Its HP acts as a single-turn damage threshold: if dealt at least that much damage in one turn, it is defeated; otherwise its HP resets to full at the end of the current turn.\n\n"
                    "**Actions.** May move normally and take an action (no Multiattack, Extra Attack, legendary actions, passive damaging traits, or reactions other than opportunity attacks). Attack-triggered saving throws apply only on a natural 20.\n\n"
                    "**XP & Encounter Building.** Grants 40% normal XP (CR 1–4) or 20% normal XP (CR 5–20)."
                ),
                "template_meta": {
                    "category": "A5e Template",
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Grunt",
                },
            },
        },
    ]

    # Copy stat_block_md into template_meta.body_md for uniform rendering
    for it in items:
        it["features"]["template_meta"]["body_md"] = it["features"]["stat_block_md"]
    return items


def main() -> None:
    items = build_a5e_templates()
    payload = {"style": STYLE_A5E, "kind": "abilities", "items": items}
    OUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_PATH.relative_to(REPO_ROOT)}: {len(items)} templates")


if __name__ == "__main__":
    main()
