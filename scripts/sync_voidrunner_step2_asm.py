"""Step 2 Voidrunner sync: Alpha Star Magazine Issues #1 & #2.

Updates/creates:
- data/voidrunner/destinies.json: adds Survival & Ascendance (Alpha Star Magazine #1)
- data/voidrunner/monsters.json: adds missing Vending Machine (CR 1/4, Alpha Star Magazine #2)
- data/voidrunner/armor.json: adds Borian Overalls (Alpha Star Magazine #2)
- data/voidrunner/equipment_alpha_star.json: 60 official items across Alpha Star Magazine #1
  (22 Tech of Ill-Repute items & black-market cyberware) and Alpha Star Magazine #2
  (19 Advanced Armory Weapon Augments, 6 Explosives, 13 Borian Equipment items)
"""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_VR = REPO_ROOT / "data" / "voidrunner"

STYLE_VR = "Voidrunner"
REF_ASM1 = "Alpha Star Magazine #1"
REF_ASM2 = "Alpha Star Magazine #2"


def sync_destinies() -> int:
    p = OUT_VR / "destinies.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    items: list[dict] = list(d.get("items", []))
    existing = {x["name"].strip().lower() for x in items}

    new_destinies = [
        {
            "name": "Survival",
            "description": (
                "The universe doesn't care if you live or die. Survival is the frantic, moment-to-moment "
                "process of keeping the jaws from snapping — always just one more day, one more breath "
                "until the pressure passes."
            ),
            "src_inspiration": (
                "Scraping By. You find opportunity in desperation and possess a knack for navigating "
                "immediate peril. You gain inspiration whenever you succeed on a saving throw."
            ),
            "inspiration_feat": (
                "Keep Moving. You can spend your inspiration to take the Dash or Disengage action as a "
                "bonus action on your turn. Additionally, for the next hour, your Speed increases by 10 feet."
            ),
            "fullfillment": (
                "Found Freedom. You've walked through the storm and made it to the other side. You ignore "
                "the penalties of the 1st level of fatigue and the 1st level of strife. Additionally, you have "
                "advantage on all Insight checks."
            ),
            "reference": REF_ASM1,
        },
        {
            "name": "Ascendance",
            "description": (
                "The universe isn't just a place to endure; it's a hunting ground — a stage waiting for a "
                "star. It offers power, wealth, and influence to those bold, cunning, or ruthless enough to seize it."
            ),
            "src_inspiration": (
                "Momentum. You feed on the tangible proof of your rising dominance. You gain inspiration "
                "whenever you succeed on a Charisma check."
            ),
            "inspiration_feat": (
                "Press the Advantage. When you cause a creature to make a saving throw, you can spend your "
                "inspiration as a reaction to impose disadvantage on that saving throw."
            ),
            "fullfillment": (
                "Apex Predator. You gain expertise in Intimidation and Persuasion checks. Additionally, when "
                "a creature makes an Insight check to discern your intentions, the creature makes the check "
                "with disadvantage."
            ),
            "reference": REF_ASM1,
        },
    ]

    added = 0
    for nd in new_destinies:
        if nd["name"].lower() not in existing:
            items.append(nd)
            existing.add(nd["name"].lower())
            added += 1

    p.write_text(
        json.dumps({"style": STYLE_VR, "kind": "destinies", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {p.relative_to(REPO_ROOT)}: {len(items)} destinies (+{added})")
    return len(items)


def sync_monsters() -> int:
    p = OUT_VR / "monsters.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    items: list[dict] = list(d.get("items", []))
    existing = {(x["name"].strip().lower(), (x.get("reference") or "").strip().lower()) for x in items}

    vending = {
        "name": "Vending Machine",
        "description": "Medium Construct (CR 1/4) — AC 10, HP 37, Speed 0 ft.",
        "features": {
            "stat_block_only": True,
            "ally_type": "Monster",
            "cr": "1/4",
            "a5e_monster": {
                "cr": "1/4",
                "monster_role": "standard",
                "legendary": False,
            },
            "stat_block_md": (
                "___\n"
                "> ## Vending Machine\n"
                "> *Medium Construct (CR 1/4)*\n"
                "> ___\n"
                "> - **Armor Class** 10\n"
                "> - **Hit Points** 37 (5d8 + 15; bloodied 18)\n"
                "> - **Speed** 0 ft.\n"
                "> - **Initiative** Dex -5 (5), Insight -2 (8), Perception -2 (8)\n"
                "> ___\n"
                "> |STR|DEX|CON|INT|WIS|CHA|\n"
                "> |:---:|:---:|:---:|:---:|:---:|:---:|\n"
                "> |14 (+2)|1 (-5)|16 (+3)|6 (-2)|6 (-2)|6 (-2)|\n"
                "> ___\n"
                "> - **Saving Throws** Str +4, Dex -5, Con +5, Int -2, Wis -2, Cha -2\n"
                "> - **Damage Vulnerabilities** Lightning\n"
                "> - **Damage Resistances** Bludgeoning\n"
                "> - **Damage Immunities** Poison, Psychic\n"
                "> - **Senses** blindsight 40 ft., passive Perception 8\n"
                "> - **Languages** —\n"
                "> - **Challenge** 1/4 (50 XP)\n"
                "> ___\n"
                "> ### Actions\n"
                "> ***Multiattack.*** The vending machine attacks twice with its snack attack.\n"
                "> ***Snack Attack.*** *Ranged Weapon Attack:* +1 to hit, range 20/40 ft., one target. "
                "*Hit:* 3 (1d6) bludgeoning damage and the target must succeed on a DC 8 Wisdom saving throw "
                "(DC 12 if the target is raging) or must attack the vending machine on its next turn."
            ),
        },
        "reference": REF_ASM2,
    }

    added = 0
    k = (vending["name"].lower(), REF_ASM2.lower())
    if k not in existing:
        items.append(vending)
        added = 1

    p.write_text(
        json.dumps({"style": STYLE_VR, "kind": "abilities", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {p.relative_to(REPO_ROOT)}: {len(items)} monsters (+{added})")
    return len(items)


def sync_armor() -> int:
    p = OUT_VR / "armor.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    items: list[dict] = list(d.get("items", []))
    existing = {x["name"].strip().lower() for x in items}

    borian_overalls = {
        "name": "Borian Overalls",
        "type": "Light",
        "value": "250 cr",
        "armor_class": "11",
        "max_dex": "Unlimited",
        "strength_requirement": None,
        "disadvantage_on_stealth": None,
        "weight": "4 lbs.",
        "notes": "Integrated toolbelt & magboots; price ×10 off Boria",
        "description": (
            "A Borian's overalls are often their most prized possession. These overalls include an "
            "integrated Borian toolbelt, act as leather armor (AC 11 + Dex), and have a pair of "
            "magboots built in. Listed price is on Boria (multiply by 10 elsewhere)."
        ),
        "reference": REF_ASM2,
    }

    added = 0
    if borian_overalls["name"].lower() not in existing:
        items.append(borian_overalls)
        added = 1

    p.write_text(
        json.dumps({"style": STYLE_VR, "kind": "armor", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {p.relative_to(REPO_ROOT)}: {len(items)} armor (+{added})")
    return len(items)


def sync_equipment_alpha_star() -> int:
    items: list[dict] = []

    def add_item(
        name: str,
        itype: str,
        value: str,
        weight: str,
        desc: str,
        ref: str,
        *,
        equipable: bool = False,
        consumable: bool = False,
        attunable: bool = False,
        container: bool = False,
    ) -> None:
        items.append({
            "name": name,
            "type": itype,
            "value": value,
            "weight": weight,
            "effects": "",
            "description": desc,
            "is_container": container,
            "is_equipable": equipable,
            "is_consumable": consumable,
            "is_attunable": attunable,
            "reference": ref,
        })

    # -----------------------------------------------------------------------
    # Alpha Star Magazine #1 — Tech of Ill-Repute (22 items)
    # -----------------------------------------------------------------------
    add_item(
        "Hologram Cloak", "Specialist Clothing", "1,250 cr", "3 lbs.",
        "Displays a hologram over your body projecting the image of another creature of the same Size as you, granting an expertise die on disguise kit checks. The disguise automatically fails upon close inspection or physical interaction.",
        REF_ASM1, equipable=True,
    )
    add_item(
        "Sound Dampening Suit", "Specialist Clothing", "900 cr", "3 lbs.",
        "Matte-black full-body stealth suit with silent soles. Grants an expertise die on Stealth checks to move silently and on Sleight of Hand checks to manipulate or steal objects. Effects are nullified when worn under armor or other clothing.",
        REF_ASM1, equipable=True,
    )
    add_item(
        "Burner Communicator", "Communications", "75 cr", "—",
        "Untraceable personal communicator with hacking DC 20 and +4 to Wisdom saving throws against hacking tools checks. Cannot be traced electronically, stores no information, and erases recordings once listened to or sent.",
        REF_ASM1,
    )
    add_item(
        "Portable Data Scrambler", "Communications", "400 cr", "1 lb.",
        "Distorts and alters data recorded on a data wafer, personal communicator, or portable computing device (PCD). Grants an expertise die on hacking tools checks made to delete or otherwise disrupt data.",
        REF_ASM1,
    )
    add_item(
        "Adhesive Gloves", "Adventuring Gear", "300 cr", "—",
        "Palms and fingers coated with malleable adhesive. Grants advantage on ability checks made to climb and an expertise die on Sleight of Hand checks to pick pockets, but imposes disadvantage on delicate Dexterity checks (such as lockpicking or disabling traps) and prevents using thrown weapons.",
        REF_ASM1, equipable=True,
    )
    add_item(
        "Credit Skimmer", "Adventuring Gear", "50 cr", "—",
        "Small, lightweight device that anonymously withdraws funds from unsecured credsticks. Grants an expertise die on Sleight of Hand checks made to steal credits from electronic devices.",
        REF_ASM1,
    )
    add_item(
        "Holo Distractor", "Adventuring Gear", "1,000 cr", "5 lbs.",
        "Cube projecting a realistic audiovisual image of a creature or object within a 5-foot cube for up to 10 minutes (activated as an action or on a timer; cannot cause harm). Observers can recognize the hologram with a Perception check against the user's Engineering check result.",
        REF_ASM1,
    )
    add_item(
        "Voice Modulator", "Adventuring Gear", "150 cr", "3 lbs.",
        "Attaches to a microphone, recorder, or communications device to disguise the user's voice. Grants an expertise die on Deception checks based on voice.",
        REF_ASM1,
    )
    add_item(
        "Booster Fuel", "Consumable", "10 cr", "1 lb.",
        "Fuel canister supplying 1 charge for a Jump Pack or Rocket Boots.",
        REF_ASM1, consumable=True,
    )
    add_item(
        "Jump Pack", "Jetpack", "500 cr", "40 lbs.",
        "Use a bonus action to expend 1 charge of booster fuel (holds 3 charges; 1 minute per charge to refuel) to increase your vertical and horizontal jump distances by 25 feet. Opportunity attacks against you have disadvantage while jumping, and you have disadvantage on Acrobatics checks to maneuver airborne.",
        REF_ASM1, equipable=True,
    )
    add_item(
        "Rocket Boots", "Jetpack", "750 cr", "30 lbs.",
        "Use a bonus action to expend 1 charge of booster fuel (holds 1 charge; 1 minute to refuel). Until the start of your next turn, you must move in a straight line and your Speed is multiplied by 4 (or by 3 if encumbered or wearing heavy armor).",
        REF_ASM1, equipable=True,
    )
    add_item(
        "Denial of Service Patch", "Synthetic Disruption", "100 cr", "1 lb.",
        "Applies to up to 3 pieces of caster ammunition (active 1 minute or until hit/miss). When a construct takes damage from patched ammunition, it must make a DC 15 Constitution saving throw or be stunned until the end of its next turn.",
        REF_ASM1, consumable=True,
    )
    add_item(
        "EMP Patch (Basic)", "Synthetic Disruption", "25 cr", "1 lb.",
        "Applies to up to 3 pieces of caster ammunition (active 1 minute or until hit). When a construct takes damage from the ammunition, it makes a DC 12 Constitution saving throw or takes 2d4 lightning damage and is rattled until the end of your next turn.",
        REF_ASM1, consumable=True,
    )
    add_item(
        "EMP Patch (Advanced)", "Synthetic Disruption", "50 cr", "1 lb.",
        "Applies to up to 3 pieces of caster ammunition (active 1 minute or until hit). When a construct takes damage from the ammunition, it makes a DC 13 Constitution saving throw or takes 2d6 lightning damage and is rattled until the end of your next turn.",
        REF_ASM1, consumable=True,
    )
    add_item(
        "EMP Patch (Potent)", "Synthetic Disruption", "100 cr", "1 lb.",
        "Applies to up to 3 pieces of caster ammunition (active 1 minute or until hit). When a construct takes damage from the ammunition, it makes a DC 14 Constitution saving throw or takes 2d8 lightning damage and is rattled until the end of your next turn.",
        REF_ASM1, consumable=True,
    )
    add_item(
        "Restraining Bolt", "Synthetic Disruption", "20 cr", "1 lb.",
        "Use the grapple basic combat maneuver against a construct while holding a restraining bolt. On a success, the construct becomes restrained for 1 minute, until it takes damage, or until an action is used to remove the bolt.",
        REF_ASM1, consumable=True,
    )
    add_item(
        "Blackglass Retina", "Cyberware", "1,500 cr", "—",
        "Cybernetic eye overlaying visual feeds with entry codes, heat maps, and biometric profiles. Grants advantage on Investigation checks involving digital or augmented environments. Unstable: after rolling a natural 1 on any Investigation check, residual ghost data imposes disadvantage on Perception checks for 1 hour.\n\n**Hacking:** Displays false information (nonexistent enemies, wrong keypads, false threat markers) for 1 hour.",
        REF_ASM1, equipable=True,
    )
    add_item(
        "Blackthread Limb", "Cyberware", "3,000 cr", "—",
        "Hyperflex-fiber replacement limb with retractable lockpicks, syringes, or data prongs. Appears normal under most scanners; grants advantage on Sleight of Hand checks or lets you deliver a concealed item (such as a data spike or toxin) unnoticed.\n\n**Hacking:** Limb twitches erratically; disadvantage on Dexterity or Strength checks for 1 minute.",
        REF_ASM1, equipable=True,
    )
    add_item(
        "Cognition Helm", "Cyberware", "1,000 cr", "—",
        "Helmet allowing the wearer to experience sight, sound, and smell recorded on an external Neural Syphon. While using the helm, the wearer is Blinded and Deafened.",
        REF_ASM1, equipable=True,
    )
    add_item(
        "Neural Syphon", "Cyberware", "500 cr", "—",
        "External temple reader that records up to 10 minutes of a target's memories, emotions, and experiences from the last 24 hours (viewed via a Cognition Helm). Willing targets succeed automatically; unwilling targets make a DC 15 Wisdom save (immune for 24 hours on success). Accessing memories up to 1 week old grants unwilling targets advantage on the save, and rolling a natural 1 deals 3d6 psychic damage.\n\n**Hacking:** Records a confusing mess of random images and sounds.",
        REF_ASM1,
    )
    add_item(
        "Face Scrambler", "Cyberware", "1,000 cr", "—",
        "Holographic headband that distorts your face to defeat automated recognition. Perception checks made by constructs or technology to identify you have disadvantage.\n\n**Hacking:** Renders the wearer completely unrecognizable (unknown to wearer unless shown), imposing disadvantage on Charisma checks where the wearer's face is visible.",
        REF_ASM1, equipable=True,
    )
    add_item(
        "Ghost Spike", "Cyberware", "750 cr", "—",
        "Slim neural implant that suppresses detectable brain activity and masks psychic signatures for up to 1 hour. While active, psionic attempts to read your thoughts or detect your consciousness automatically fail. After each use, roll a d20: on a 1, malfunctions and deals 2d6 psychic damage.\n\n**Hacking:** Inflicts the amnesiac condition for 1 hour.",
        REF_ASM1, equipable=True,
    )

    # -----------------------------------------------------------------------
    # Alpha Star Magazine #2 — Advanced Armory Requisition: 19 Weapon Augments + 6 Explosives
    # -----------------------------------------------------------------------
    asm2_augments = [
        ("Weapon Augment: Experimental (+1)", "500 cr", "Any", False, "Grants a +1 bonus to attack and damage rolls made with the weapon."),
        ("Weapon Augment: Prototype (+2)", "3,500 cr", "Any", False, "Grants a +2 bonus to attack and damage rolls made with the weapon."),
        ("Weapon Augment: Enhanced (+3)", "8,000 cr", "Any", False, "Grants a +3 bonus to attack and damage rolls made with the weapon."),
        ("Weapon Augment: Displacement", "3,250 cr", "Energy crossbow", True, "3 charges (regains 1 after a long rest). Replace one attack and expend 1 charge to fire the weapon and teleport to a point you can see within the weapon's range."),
        ("Weapon Augment: Electrified", "1,500 cr", "Netcaster", False, "When you restrain a creature with this weapon, use a bonus action to electrify it: DC 15 Constitution save or take 2d8 lightning damage (half on success)."),
        ("Weapon Augment: Energy (Antimatter)", "150 cr", "Melee weapons, firearms", False, "Deals necrotic damage instead of normal weapon damage. A creature damaged by this weapon cannot benefit from healing for 1 minute."),
        ("Weapon Augment: Energy (Cryo)", "125 cr", "Melee weapons, firearms", False, "Deals cold damage instead of normal weapon damage and reduces the target's movement by 5 feet on a hit. Normal and maximum range of cryo firearms are halved."),
        ("Weapon Augment: Energy (Gravity)", "50 cr", "Melee weapons, firearms", False, "Deals bludgeoning damage instead of normal weapon damage and ignores resistance to bludgeoning damage."),
        ("Weapon Augment: Energy (Radiation)", "100 cr", "Melee weapons, firearms", False, "Deals an additional 1d6 poison damage. On a critical hit, the 30-foot area around the target becomes Irradiated."),
        ("Weapon Augment: Energy (Solar)", "150 cr", "Melee weapons, firearms", False, "Deals radiant damage instead of normal weapon damage and ignores one level of cover (three-quarters becomes half; half becomes no cover)."),
        ("Weapon Augment: Ensnaring", "750 cr", "Mono-whip", False, "You can use this weapon to perform the grapple basic maneuver on a creature within 15 feet."),
        ("Weapon Augment: Grappling", "1,650 cr", "Longspear", False, "3 charges (regains 1 after a long rest). Use an action to fire the detachable spear tip at a creature or object: DC = your maneuver DC Dexterity save or move the target up to 30 ft. toward you, or pull yourself up to 30 ft. toward it."),
        ("Weapon Augment: Gravitic", "450 cr", "Gauntlets, bracers", True, "7 charges (regains 1d4 after a long rest). On a hit, expend 1 charge to force a Strength save (DC = maneuver DC) or push the creature up to 10 feet away."),
        ("Weapon Augment: Homing", "1,250 cr", "Bio-chakram", True, "3 charges (regains 1d4 after a long rest). On a hit, expend 1 charge as a reaction to recall the weapon along the same path, making an additional attack roll against the same creature dealing weapon damage without modifiers on a hit."),
        ("Weapon Augment: Multi-Targeting", "2,750 cr", "Rifles (burst property)", True, "Only weapons with the burst property may take this augment. When using burst fire, select targets within a 30-foot cube within the weapon's range."),
        ("Weapon Augment: Pulsar", "600 cr", "Pistols", True, "3 charges (regains 1 after a long rest; replaces normal ammo). As an action, ignite an explosion of light: each creature within 30 feet makes a Constitution save (DC = maneuver DC), taking 3d10 radiant damage on a failure or half on a success."),
        ("Weapon Augment: Rocket", "975 cr", "Heavy melee weapons", True, "3 charges (regains 1 after a long rest). When attacking with at least 15 feet of space, expend 1 charge to move up to 60 feet in a straight line until colliding with a target, gaining an expertise die on the attack roll."),
        ("Weapon Augment: Smart Targeting", "100 cr", "Melee weapons, firearms", True, "Extends the expertise die benefit of tracer ammunition to all attacks you make against the same target for 1 minute."),
        ("Weapon Augment: Supersonic", "475 cr", "Cannons, shotguns, heavy melee weapons", True, "Deals thunder damage instead of regular damage. 3 charges (regains 1 after a long rest). On a weapon attack, expend 1 charge to unleash a 15-foot-cone supersonic blast: you and creatures in the cone make a Strength save (DC = maneuver DC) or you are pushed 15 ft. backward and creatures in the cone are pushed 30 ft. forward."),
    ]
    for nm, cost, app, att, body in asm2_augments:
        add_item(
            nm, "Weapon Augment", cost, "—",
            f"**Applicable Weapons:** {app}" + (" *(Requires Attunement)*" if att else "") + f"\n\n{body}",
            REF_ASM2, attunable=att,
        )

    asm2_explosives = [
        ("Corrosive Grenade", "100 cr", "1/2 lb.", "10 ft. radius. Each creature within 10 feet makes a Dexterity save (DC = maneuver DC), taking 1d8 acid damage on a failure or half on a success."),
        ("Cryogenic Grenade", "40 cr", "1/2 lb.", "10 ft. radius. Ground within 10 feet becomes difficult terrain for 1 minute, and creatures in the area make a Dexterity save (DC = maneuver DC) or have their movement speed halved until the start of your next turn."),
        ("Gravity Grenade", "120 cr", "1/2 lb.", "10 ft. radius. Each Medium or smaller creature makes a Strength save (DC = maneuver DC) or takes 1d8 bludgeoning damage and is pulled 10 ft. toward the center (+1d4 bludgeoning if creatures collide). Scales with gravity (Zero-G: Huge or smaller, no damage; Low-G: Large or smaller, half/0 dmg; High-G: Small or smaller, double/normal dmg)."),
        ("Infrasonic Grenade", "100 cr", "1/2 lb.", "10 ft. radius. Each creature makes a Wisdom save (DC = maneuver DC) or is slowed for 1 minute (repeat save at end of each turn)."),
        ("Psionic Disruption Grenade", "100 cr", "1/2 lb.", "10 ft. radius. Each creature makes a Wisdom save (DC = maneuver DC), taking 1d8 psychic damage on a failure (half on success). Creatures able to manifest psionic powers also make a manifesting ability save (DC = maneuver DC) or become enervated until the end of your next turn."),
        ("Radiation Grenade", "80 cr", "1/2 lb.", "10 ft. radius. Each creature makes a Constitution save (DC = maneuver DC), taking 1d8 poison damage on a failure (half on success). The 10-foot radius becomes Irradiated for 1 minute."),
    ]
    for nm, cost, wt, desc in asm2_explosives:
        add_item(nm, "Explosive", cost, wt, desc, REF_ASM2, consumable=True)

    # -----------------------------------------------------------------------
    # Alpha Star Magazine #2 — The Moons of Boria: Borian Equipment (13 items; Borian Overalls in armor.json)
    # -----------------------------------------------------------------------
    borian_gear = [
        ("Anti-Sonic Grenade", "Explosive", "500 cr", "1 lb.", True, False, "Explodes to dampen sound and create utter silence in a 30-foot diameter area for 1 minute; all sonic weapons cease to function in the area. (Price on Boria; ×10 elsewhere.)"),
        ("Astrogation Bolt", "Starship Upgrade", "100 cr", "1 lb.", False, False, "Attached to a starship's control computer (takes 1 hour) to increase the ship's FTL speed by one factor. (Price on Boria; ×10 elsewhere.)"),
        ("Borian Hardhat", "Specialist Clothing", "20 cr", "1 lb.", False, True, "Duranium hardhat shaped for Borians only. Grants +1 AC and an expertise die on saving throws against being stunned or rattled, while reducing passive Perception by 2. (Price on Boria; ×10 elsewhere.)"),
        ("Earthed Boots", "Specialist Clothing", "20 cr", "3 lbs.", False, True, "Industrial grounding boots that grant resistance to lightning/electricity damage. (Price on Boria; ×10 elsewhere.)"),
        ("Hyperspanner", "Tool", "30 cr", "2 lbs.", False, False, "All-purpose Borian tool functioning as a high-quality engineer's toolkit that can be used at a range of 5 feet. (Price on Boria; ×10 elsewhere.)"),
        ("Magnetic Bracers", "Adventuring Gear", "90 cr", "2 lbs.", False, True, "Pair of wrist-worn devices (both must be worn) allowing the wearer to manipulate metallic objects up to 30 feet away as though standing right next to them. (Price on Boria; ×10 elsewhere.)"),
        ("Miniature Power Source", "Consumable", "1,000 cr", "2 lbs.", True, False, "Antimatter power cell inside a durasteel sphere providing emergency power to everything within 30 feet for 1 hour, after which it is drained and useless. (Price on Boria; ×10 elsewhere.)"),
        ("Nanotech Patch", "Consumable", "25 cr", "1 lb.", True, False, "Applied as an action to a construct (robot or android) to restore 1d6 hit points (usable once per day per creature). (Price on Boria; ×10 elsewhere.)"),
        ("Remote Control (Borian)", "Communications", "60 cr", "1 lb.", False, True, "Wrist-mounted screen allowing the wearer to remotely access computer systems up to 30 feet away as though adjacent. (Price on Boria; ×10 elsewhere.)"),
        ("Seismic Pulsar", "Adventuring Gear", "200 cr", "2 lbs.", False, False, "Ground-placed device emitting sonic pulses that turn the area within 30 feet into difficult terrain for 1 minute. (Price on Boria; ×10 elsewhere.)"),
        ("Toolbelt (Borian)", "Tool", "35 cr", "0 lb.", False, True, "Expertly weight-distributed high-quality engineer's kit that weighs effectively nothing. (Price on Boria; ×10 elsewhere.)"),
        ("Universal Sealant", "Consumable", "20 cr", "1 lb.", True, False, "Hardening foam canister that seals a door or container up to 5 feet across, locking it with AC 19 and 50 hit points. Single use. (Price on Boria; ×10 elsewhere.)"),
        ("Workgoggles (Borian)", "Specialist Clothing", "90 cr", "1 lb.", False, True, "Grants immunity to the blinded condition, clear vision through smoke and gaseous concealment, and superior darksight. (Price on Boria; ×10 elsewhere.)"),
    ]
    for nm, tp, cost, wt, cons, eqp, desc in borian_gear:
        add_item(nm, tp, cost, wt, desc, REF_ASM2, consumable=cons, equipable=eqp)

    items.sort(key=lambda x: (x["reference"], x["type"], x["name"].lower()))
    out_p = OUT_VR / "equipment_alpha_star.json"
    out_p.write_text(
        json.dumps({"style": STYLE_VR, "kind": "equipment", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_p.relative_to(REPO_ROOT)}: {len(items)} Alpha Star Magazine #1 & #2 items")
    return len(items)


def main() -> None:
    sync_destinies()
    sync_monsters()
    sync_armor()
    sync_equipment_alpha_star()


if __name__ == "__main__":
    main()
