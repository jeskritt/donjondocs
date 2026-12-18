"""Step 2 Martial Artistry sync: Martial Artistry: A Compendium of Combat (Rachel Williamson / Steampunkette).

Updates/creates:
- data/a5e/classes.json: adds Champion, Gunslinger, Sentinel, Warcaster (Martial Artistry)
- data/a5e/spells.json & spells_moar.json: tags Warcaster onto matching Warcaster cantrips
- data/a5e/spells_martial_artistry.json: adds brand-new Warcaster cantrips not already in AG/MoAR
- data/a5e/weapons.json: adds 10 Melee Weapons (p. 108) + 4 Firearms Revamp weapons (p. 110)
- data/a5e/armor.json: adds 5 Armor & Mobility options (p. 111)
- data/a5e/magic_items_martial_artistry.json: adds 19 Magic Banners (pp. 115-118),
  5 Magic Musical Instruments (p. 119), and 6 Firearm Traits & Ammunition items (p. 110)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_A5E = REPO_ROOT / "data" / "a5e"

STYLE_A5E = "Level Up: Advanced 5e"
REF_MA = "Martial Artistry"


def _add_class_tag(classes_str: str, cls_name: str) -> str:
    parts = [p.strip() for p in (classes_str or "").split(",") if p.strip()]
    low = {p.lower().split("(")[0].strip() for p in parts}
    if cls_name.lower() not in low:
        parts.append(cls_name)
    return ", ".join(parts)


def sync_classes() -> int:
    p = OUT_A5E / "classes.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    items: list[dict] = list(d.get("items", []))
    existing = {x["name"].strip().lower() for x in items}

    new_classes = [
        {
            "name": "Champion",
            "hit_dice": "d10",
            "primary_ability": "Strength or Dexterity",
            "saving_throws": "Strength, Constitution",
            "proficiencies": "All armor, shields; simple weapons, martial melee weapons",
            "reference": REF_MA,
        },
        {
            "name": "Gunslinger",
            "hit_dice": "d8",
            "primary_ability": "Dexterity, Charisma",
            "saving_throws": "Dexterity, Charisma",
            "proficiencies": "Light armor; simple weapons, finesse weapons, firearms; tinker's tools",
            "reference": REF_MA,
        },
        {
            "name": "Sentinel",
            "hit_dice": "d8",
            "primary_ability": "Strength or Dexterity, Constitution",
            "saving_throws": "Constitution, Charisma",
            "proficiencies": "Light armor, medium armor, heavy armor, shields; simple weapons, martial weapons",
            "reference": REF_MA,
        },
        {
            "name": "Warcaster",
            "hit_dice": "d8",
            "primary_ability": "Intelligence or Charisma",
            "saving_throws": "Dexterity, Intelligence",
            "proficiencies": "Light armor; simple weapons; artisan's tools (one set)",
            "reference": REF_MA,
        },
    ]

    added = 0
    for c in new_classes:
        if c["name"].lower() not in existing:
            items.append(c)
            existing.add(c["name"].lower())
            added += 1

    items.sort(key=lambda x: x["name"].lower())
    p.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "classes", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {p.relative_to(REPO_ROOT)}: {len(items)} classes (+{added})")
    return len(items)


def sync_warcaster_spells() -> tuple[int, int]:
    # Full 18-cantrip Warcaster list from Martial Artistry pp. 62-65
    warcaster_all = {
        "acid splash", "altered strike", "arcing blow", "battering wind",
        "celestial burst", "chill touch", "cloud of spite", "fire bolt",
        "flare shot", "lightning lash", "ray of frost", "righteous strike",
        "shocking grasp", "shadow spike", "smoking weapon", "thunderstrike",
        "venomous sting", "withering attack",
    }

    # Tag Warcaster on every matching spell already in spells.json, spells_moar.json, spells_rare_ag.json
    existing_all_names: set[str] = set()
    tagged = 0
    for fn in ("spells.json", "spells_moar.json"):
        fp = OUT_A5E / fn
        data = json.loads(fp.read_text(encoding="utf-8"))
        for it in data["items"]:
            nm = it["name"].strip().lower()
            existing_all_names.add(nm)
            if nm in warcaster_all:
                orig = it.get("classes") or ""
                upd = _add_class_tag(orig, "Warcaster")
                if upd != orig:
                    it["classes"] = upd
                    tagged += 1
        fp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Also tag Warcaster on AG Rare variants of Warcaster cantrips
    rag_path = OUT_A5E / "spells_rare_ag.json"
    if rag_path.exists():
        rag_data = json.loads(rag_path.read_text(encoding="utf-8"))
        for it in rag_data["items"]:
            m_b = re.search(r"Rare\s+(?:Spell\s+)?Variant\s+of\s+\*([^*]+)\*", it.get("description") or "", re.I)
            if m_b and m_b.group(1).strip().lower() in warcaster_all:
                orig = it.get("classes") or ""
                upd = _add_class_tag(orig, "Warcaster")
                if upd != orig:
                    it["classes"] = upd
                    tagged += 1
        rag_path.write_text(json.dumps(rag_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Full definitions for all Warcaster cantrips from MA pp. 62-65 (we emit only those NOT already in AG/MoAR!)
    ma_cantrips_catalog = [
        {
            "name": "Altered Strike",
            "level": "0",
            "school": "Transmutation",
            "classes": "Warcaster",
            "casting_time": "1 action",
            "range": "Self",
            "components": "V, S, M (piece of the desired material)",
            "duration": "1 round",
            "ritual": False,
            "concentration": False,
            "rare": False,
            "description": (
                "**Classes:** Warcaster  \n"
                "**Spell Schools:** Transmutation (enhancement, transformation, unarmed, weaponry)  \n"
                "**Components:** V, S, M (piece of the desired material)\n\n"
                "You briefly transform your weapon or fist into another material and strike with it, making a melee "
                "weapon attack against a target within reach using your spellcasting ability for attack and damage rolls. "
                "The attack counts as bone, bronze, cold iron, steel, stone, or wood for overcoming nonmagical resistance "
                "and immunity. At 5th level, you can choose silver or mithral. At 11th level, you can choose adamantine "
                "(and make two attacks if you have Extra Attack). At 17th level, attacks with this spell deal +1d6 damage."
            ),
            "reference": REF_MA,
        },
        {
            "name": "Arcing Blow",
            "level": "0",
            "school": "Evocation",
            "classes": "Warcaster",
            "casting_time": "1 action",
            "range": "Self",
            "components": "V, S, M (a melee weapon)",
            "duration": "Instantaneous",
            "ritual": False,
            "concentration": False,
            "rare": False,
            "description": (
                "**Classes:** Warcaster  \n"
                "**Spell Schools:** Evocation (arcane, lightning, weaponry)  \n"
                "**Components:** V, S, M (a melee weapon)\n\n"
                "As part of the action to cast this spell, make a melee weapon attack. On a hit, electricity jolts the "
                "primary target and jumps to a secondary target within 5 feet, dealing lightning damage equal to your "
                "spellcasting ability modifier to each.\n\n"
                "**Cantrip Scaling:** At 5th level, both primary and secondary targets take +1d8 lightning damage. "
                "At 11th level, primary takes +2d8, you can chain to a 2nd secondary target, and jump range increases to 10 ft. "
                "At 17th level, primary takes +3d8, up to 3 secondary targets, and jump range increases to 15 ft."
            ),
            "reference": REF_MA,
        },
        {
            "name": "Battering Wind",
            "level": "0",
            "school": "Evocation",
            "classes": "Warcaster",
            "casting_time": "1 action",
            "range": "Short (30 feet)",
            "components": "V, S, M (a broken twig)",
            "duration": "Instantaneous",
            "ritual": False,
            "concentration": False,
            "rare": False,
            "description": (
                "**Classes:** Warcaster  \n"
                "**Spell Schools:** Evocation (air)  \n"
                "**Components:** V, S, M (a broken twig)  \n"
                "**Saving Throw:** Strength negates\n\n"
                "You unleash a jet of condensed air at one creature or object within range. On a failed Strength save, "
                "the target takes 1d6 bludgeoning damage and (if Large or smaller) is pushed 5 feet. "
                "Scales at 5th (2d6, 10 ft.), 11th (3d6, 15 ft.), and 17th level (4d6, 20 ft.)."
            ),
            "reference": REF_MA,
        },
        {
            "name": "Celestial Burst",
            "level": "0",
            "school": "Evocation",
            "classes": "Warcaster",
            "casting_time": "1 action",
            "range": "Medium (60 feet)",
            "components": "V, S",
            "duration": "1 round",
            "ritual": False,
            "concentration": False,
            "rare": False,
            "description": (
                "**Classes:** Warcaster  \n"
                "**Spell Schools:** Evocation (arcane, divine, radiant)  \n"
                "**Components:** V, S\n\n"
                "You shoot a comet of cosmic light at one creature or object within range. Make a ranged spell attack: "
                "on a hit, a creature takes 1d8 radiant damage (an object instead emits bright light out to 30 ft. until "
                "the end of your next turn). Damage scales to 2d8 (5th), 3d8 (11th), and 4d8 (17th)."
            ),
            "reference": REF_MA,
        },
        {
            "name": "Cloud of Spite",
            "level": "0",
            "school": "Evocation",
            "classes": "Warcaster",
            "casting_time": "1 action",
            "range": "Short (30 feet)",
            "components": "V, S, M (a chunk of lightning-struck wood)",
            "duration": "Concentration (1 minute)",
            "ritual": False,
            "concentration": True,
            "rare": False,
            "description": (
                "**Classes:** Warcaster  \n"
                "**Spell Schools:** Evocation (air)  \n"
                "**Components:** V, S, M (a chunk of lightning-struck wood)  \n"
                "**Saving Throw:** Dexterity negates\n\n"
                "Conjure an opaque Medium stormcloud in an unoccupied space within range (blocks line of sight, not movement; "
                "dispelled by strong wind, a magical weapon attack, or fire/thunder/force damage). Move it 5 × PB feet as a "
                "bonus action. On cast and as an action on subsequent turns, creatures within 5 feet make a Dexterity save or "
                "take 1d4 lightning damage (2d4 at 5th, 3d4 at 11th, 4d4 at 17th)."
            ),
            "reference": REF_MA,
        },
        {
            "name": "Flare Shot",
            "level": "0",
            "school": "Evocation",
            "classes": "Warcaster",
            "casting_time": "1 action",
            "range": "Medium (60 feet)",
            "components": "V, S, M (a ranged weapon)",
            "duration": "1 minute",
            "ritual": False,
            "concentration": False,
            "rare": False,
            "description": (
                "**Classes:** Warcaster  \n"
                "**Spell Schools:** Evocation (air)  \n"
                "**Components:** V, S, M (a ranged weapon)\n\n"
                "Make a ranged weapon attack as part of casting: on a hit, the target takes normal weapon damage and sheds "
                "bright light 20 ft. / dim light 40 ft. for 1 minute (or fire into the sky to descend slowly over 1 minute, "
                "shedding bright light 100 ft. / dim light 200 ft.). Only one flare effect active at a time. "
                "Deals +1d4 radiant damage on a hit at 5th level, +2d4 at 11th, and +3d4 at 17th."
            ),
            "reference": REF_MA,
        },
        {
            "name": "Righteous Strike",
            "level": "0",
            "school": "Evocation",
            "classes": "Warcaster",
            "casting_time": "1 action",
            "range": "Self",
            "components": "V, S, M (a melee weapon)",
            "duration": "Instantaneous",
            "ritual": False,
            "concentration": False,
            "rare": False,
            "description": (
                "**Classes:** Warcaster  \n"
                "**Spell Schools:** Evocation (divine, radiant)  \n"
                "**Components:** V, S, M (a melee weapon)\n\n"
                "Infuse your melee weapon with divine power and make a weapon attack as part of casting. On a hit, the "
                "target is rattled and takes 1 radiant damage (scales to 1d4 at 5th level, 2d4 at 11th, and 3d4 at 17th)."
            ),
            "reference": REF_MA,
        },
    ]

    new_spells = [sp for sp in ma_cantrips_catalog if sp["name"].lower() not in existing_all_names]
    out_p = OUT_A5E / "spells_martial_artistry.json"
    out_p.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "spells", "items": new_spells}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_p.relative_to(REPO_ROOT)}: {len(new_spells)} new Warcaster cantrips (Warcaster tagged on {tagged} existing spells)")
    return len(new_spells), tagged


def sync_weapons_and_armor() -> tuple[int, int]:
    wp_path = OUT_A5E / "weapons.json"
    wd = json.loads(wp_path.read_text(encoding="utf-8"))
    w_items: list[dict] = list(wd.get("items", []))
    w_existing = {(x["name"].strip().lower(), (x.get("reference") or "").strip().lower()) for x in w_items}

    ma_weapons = [
        # 10 New Melee Weapons (p. 108-109)
        ("Obsidian Dagger", "Simple Melee", "35 gp", "-", "1d4", "slashing", "2 lbs.", "Brutal, dual-wielding, simple",
         "Razor-sharp serrated obsidian blade. Brutal: on a critical hit, target bleeds for its Con mod each round for up to 5 rounds (DC 15 Medicine or magical healing stops it); critical failure damages the weapon."),
        ("Scalpel", "Simple Melee", "45 gp", "-", "1d4", "slashing", "3 lbs.", "Precision, dual-wielding, simple",
         "Surgical precision blade. Precision: roll the base weapon damage die twice and take the higher result."),
        ("Reinforced Cane", "Simple Melee", "5 gp", "-", "1d6", "bludgeoning", "5 lbs.", "Assistive, simple, versatile (1d8)",
         "Metal-girded mobility cane (always readied while used for mobility; advantage on maintenance checks). Optional free ice-foot deals piercing damage and grants advantage on saves against slipping on ice."),
        ("Nightwatch Cane", "Simple Melee", "100 gp", "40/100", "1d6", "bludgeoning/piercing", "5 lbs.", "Assistive, simple, loading, ranged (40/100), special",
         "Weaponized mobility cane concealing either a light pistol in the grip or a light rifle along the shaft (may be upgraded with a 6-shot revolving chamber)."),
        ("Double Crescent Axe", "Martial Melee", "45 gp", "-", "1d8", "slashing", "7 lbs.", "Dual-wielding, parrying, two-handed, versatile (2d6)",
         "Twin-crescent axe with multiple hand-holds along the spine (known as a mek'tar among the drek). Functions as a double weapon (1d8 per end) when gripped on both sides, or versatile 2d6 with both hands on one grip."),
        ("Dueling Saber", "Martial Melee", "100 gp", "-", "1d8", "slashing", "2 lbs.", "Defensive (medium), parrying, precision",
         "Slender, sharply curved sport-fighting blade. Precision: roll base weapon damage die twice and take the higher result."),
        ("Broadsword", "Martial Melee", "100 gp", "-", "2d4", "slashing", "5 lbs.", "Heavy, parrying",
         "Broad-bladed basket-hilted heavy sword balanced for both parrying and decisive cuts."),
        ("Machete", "Martial Melee", "100 gp", "-", "2d4", "slashing", "2 lbs.", "Breaker (brush/vines)",
         "Wide single-edged utility and combat blade that deals double damage to unattended brush and vines."),
        ("Moonblade", "Martial Melee", "100 gp", "-", "1d10", "slashing", "3 lbs.", "Assistive, parrying",
         "Ironwood (or steel) forearm-crutch mobility blade designed to be planted for support or swung in sweeping strikes; always readied while used for mobility."),
        ("Elven Longblade", "Martial Melee", "100 gp", "-", "1d10", "slashing", "3 lbs.", "Finesse, precision, two-handed",
         "Short-polearm curved blade (2 ft. handle, 2 ft. single-edged blade) built for swift, accurate sweeping strikes. Precision: roll base weapon damage die twice and take the higher result."),
        # 4 Firearms Revamp Weapons (p. 110)
        ("Light One-Handed Firearm", "Firearm (One-Handed)", "35 gp", "30/80", "1d6", "piercing", "2 lbs.", "Dual-wielding, loading, precision",
         "Compact pistol. Can be upgraded with Revolver (+20 gp), Semiautomatic (+50 gp), Burst Fire (+30 gp), Automatic (+50 gp), or Scoped (+30 gp) traits."),
        ("Heavy One-Handed Firearm", "Firearm (One-Handed)", "45 gp", "50/100", "1d8", "piercing", "3 lbs.", "Heavy, loading, precision",
         "Heavy-caliber pistol or hand cannon. Can be upgraded with Revolver, Semiautomatic, Burst Fire, Automatic, or Scoped firearm traits."),
        ("Light Two-Handed Firearm", "Firearm (Two-Handed)", "45 gp", "100/220", "1d8", "piercing", "7 lbs.", "Loading, precision",
         "Carbine or light rifle. Can be upgraded with Revolver, Semiautomatic, Burst Fire, Automatic, or Scoped firearm traits."),
        ("Heavy Two-Handed Firearm", "Firearm (Two-Handed)", "100 gp", "150/300", "1d10", "piercing", "10 lbs.", "Heavy, loading, precision",
         "Full-bore rifle or musket. Can be upgraded with Revolver, Semiautomatic, Burst Fire, Automatic, or Scoped firearm traits."),
    ]

    added_w = 0
    for nm, tp, val, rng, dmg, dt, wt, notes, desc in ma_weapons:
        k = (nm.lower(), REF_MA.lower())
        if k not in w_existing:
            w_items.append({
                "name": nm,
                "type": tp,
                "value": val,
                "range": rng,
                "damage": dmg,
                "damage_type": dt,
                "weight": wt,
                "notes": notes,
                "description": desc,
                "reference": REF_MA,
            })
            w_existing.add(k)
            added_w += 1

    wp_path.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "weapons", "items": w_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # 5 Armor & Mobility Options (p. 111)
    ar_path = OUT_A5E / "armor.json"
    ad = json.loads(ar_path.read_text(encoding="utf-8"))
    a_items: list[dict] = list(ad.get("items", []))
    a_existing = {(x["name"].strip().lower(), (x.get("reference") or "").strip().lower()) for x in a_items}

    ma_armor = [
        ("Armored Leg Braces", "Armor Add-On", "8 gp", "+1", "—", None, None, "3 lbs.",
         "Movement protection (+1 AC in light or no armor)",
         "Heavily reinforced supportive leg braces. Ignore up to 10 ft. of movement speed reduction from spells, effects, or medical issues, and gain +1 AC while wearing light or no armor."),
        ("Combat Wheelchair", "Armor Add-On", "45 gp", "+1", "—", None, None, "48 lbs.",
         "Downhill speed (+15 ft.), +2 to resist tripping",
         "Low-center-of-gravity combat wheelchair with tilted shield-like drive wheels and safety straps. Grants +1 AC while strapped in, immunity to damage from shallow volatile surfaces (e.g. acid puddles), +15 ft. downhill speed, and +2 to resist tripping. Action + half movement to enter/exit."),
        ("Armored Combat Wheelchair", "Armor Add-On", "100 gp", "+2", "—", None, None, "60 lbs.",
         "Downhill speed (+15 ft.), +2 to resist tripping (+2 AC in light/medium armor)",
         "Combat wheelchair fitted with latching lower-body steel plating. Grants +2 AC while secured in light or medium armor, immunity to shallow volatile surfaces, +15 ft. downhill speed, and +2 to resist tripping. Two actions to enter/exit."),
        ("Ehler's Armor", "Light", "15 gp", "12", "Unlimited", None, None, "10 lbs.",
         "Light Armor (12 + Dex) or supportive padding layer under medium/heavy armor",
         "Compression garment, gambeson, and stabilizing joint rings/bars built for hypermobile wearers. Provides AC 12 + Dex on its own or may be worn as a supportive under-layer beneath medium or heavy armor."),
        ("Jack Chains", "Armor Add-On", "8 gp", "+1", "—", None, "Disadvantage", "3 lbs.",
         "Attachable to light or medium armor (+1 AC; Stealth disadvantage)",
         "Linked shoulder, elbow, and forearm armor plates strapped over light or medium armor to grant +1 AC at the cost of disadvantage on Stealth checks."),
    ]

    added_a = 0
    for nm, tp, val, ac, mdex, sreq, stl, wt, notes, desc in ma_armor:
        k = (nm.lower(), REF_MA.lower())
        if k not in a_existing:
            a_items.append({
                "name": nm,
                "type": tp,
                "value": val,
                "armor_class": ac,
                "max_dex": mdex,
                "strength_requirement": sreq,
                "disadvantage_on_stealth": stl,
                "weight": wt,
                "notes": notes,
                "description": desc,
                "reference": REF_MA,
            })
            a_existing.add(k)
            added_a += 1

    ar_path.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "armor", "items": a_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote weapons.json ({len(w_items)}, +{added_w}) and armor.json ({len(a_items)}, +{added_a})")
    return len(w_items), len(a_items)


def sync_magic_items_and_firearm_upgrades() -> int:
    items: list[dict] = []

    def add(nm: str, tp: str, val: str, wt: str, desc: str, *, att: bool = False, cons: bool = False, eqp: bool = False) -> None:
        items.append({
            "name": nm,
            "type": tp,
            "value": val,
            "weight": wt,
            "effects": "",
            "description": desc,
            "is_container": False,
            "is_equipable": eqp,
            "is_consumable": cons,
            "is_attunable": att,
            "reference": REF_MA,
        })

    banner_note = "\n\n*Magic Banner Rule:* Held on a pole in one hand (with shield proficiency), grants +1 AC (Common/Uncommon), +2 AC (Rare), +3 AC (Very Rare), or +4 AC (Legendary/Artifact; unless noted otherwise)."

    # 19 Magic Banners & Pennants (pp. 115-118)
    banners = [
        ("Banner of Bravery", "Uncommon", "100 gp", False, "As an action, raise the banner: you and all allies within 30 ft. who can see it gain immunity to fear for 1 minute."),
        ("Banner of Protection", "Very Rare", "6,000 gp", False, "Once per short or long rest, as a reaction to being targeted by or inside a spell's AoE, plant the banner to raise a 10-ft.-radius dome for up to 1 minute (or until moved) that blocks spells of 3rd level and lower even if upcast."),
        ("Banner of the Last Stand", "Artifact", "Priceless", True, "Starts with 1d10 charges (regains 1 at dawn). While held: +2 Prestige Rating, +5 AC, allies within 120 ft. skip Constitution saves for up to 24 hrs of forced march (1 fatigue per 12 hrs), and Champions on a quest may gain a long rest's benefits from a short rest once. Spend 10 charges while bloodied to initiate a Last Stand (1 minute or end of combat): become Doomed (perish after combat), gain advantage on attacks & saves, and ignore incapacitated."),
        ("Blessed Banner", "Rare", "3,500 gp", True, "Twice per long rest, as an action cast Bless on up to 3 targets (including yourself) for 5 rounds without requiring concentration."),
        ("Bloody Banner", "Rare", "2,500 gp", True, "Once per long rest, as a reaction to becoming bloodied, raise the banner to grant inspiration to up to 3 creatures within 50 ft. who can see it."),
        ("Cavalry Guidon", "Rare", "4,000 gp", True, "Once per short rest, as an action while mounted, grant up to 5 mounts within 30 ft. the ability to Dash as a bonus action for 3 rounds."),
        ("Flag of Dragonfear", "Rare–Legendary", "4,000–12,000 gp", True, "As an action, unleash a draconic roar frightening all enemies within 120 ft. for 1 minute (Charisma save at end of each turn). Also grants damage resistance matching dragon type while attuned.\n\n| Dragon Type | Rarity | Cost | Save DC | Resistance |\n|---|---|---|---|---|\n| White / Brass | Rare | 4,000 gp | DC 14 | Cold |\n| Black / Copper | Rare | 5,000 gp | DC 15 | Acid |\n| Green / Bronze | Very Rare | 7,000 gp | DC 16 | Poison |\n| Blue / Silver | Very Rare | 9,000 gp | DC 17 | Lightning |\n| Red / Gold | Legendary | 12,000 gp | DC 19 | Fire |"),
        ("Heroic Banner", "Uncommon", "500 gp", False, "Once per long rest, as an action cast Heroism on yourself and up to 4 other targets without requiring concentration."),
        ("Hope's Light", "Very Rare", "20,000 gp", False, "3 charges (regains 1 at dawn; roll d20 on last charge, crumbles on 1). Plant into the ground to create a 1-hour Hallow effect (choose any Hallow secondary option; ends if moved or dispelled)."),
        ("Insulting Banner", "Rare (Cursed)", "2,000 gp", True, "Cursed banner disguised as a Blessed Banner. Functions as Blessed Banner outside combat, but activating it in combat casts 5th-level Vicious Mockery (2d6 psychic, disadvantage on next attack; DC 16 Wisdom negates) on all creatures within 10 ft., including you."),
        ("Knights Banderole", "Rare", "4,000 gp", False, "While mounted and holding this banner in hand, your steed gains +20 ft. movement speed."),
        ("Marshal's Pennant", "Very Rare", "7,000 gp", True, "Glows subtly in darkness. Max 5 charges (found with 1d4; regains 1 per long rest; roll d20 on last charge, loses magic on 1). Spend 1 charge after using your reaction to take an additional reaction before your next turn. Increases a Marshal's Commanding Presence radius by +10 ft."),
        ("Pirate's Colors", "Rare", "5,000 gp", False, "When affixed to a ship's mast or planted on its deck, increases the ship's speed by +30 ft. (+3 mph)."),
        ("Radiant Standard", "Very Rare", "10,000 gp", True, "Up to 1 hour/day (in 10-minute increments), activate as an action for 40 ft. bright light / +40 ft. dim light. Sight-based Perception checks within 40 ft. gain an expertise die, and invisibility/illusions are suppressed within the bright light."),
        ("Self Cleaning Colors", "Common", "100 gp", False, "Cannot be sullied, desecrated, or worn down; automatically mends damage over time unless burned."),
        ("Standard of the Storm's Eye", "Rare", "3,000 gp", True, "Once per long rest, plant as an action to conjure a Wind Wall protecting a 20-ft. cube centered on the banner."),
        ("Tactician's Standard", "Rare", "4,000 gp", True, "While held aloft, extend your Mass Combat class-type leadership benefit to two additional military units."),
        ("Valorous Standard", "Very Rare", "12,000 gp", True, "While wielded in one hand, allies within 15 ft. gain a +2 bonus to saving throws against combat maneuvers and spells."),
        ("Vexillum of the Dead", "Artifact", "Priceless", True, "Max 15 charges (found with 1d12; regains 1d4 at midnight or 1 when a creature dies to Slaughter/Malediction). Passive 120-ft. undead aura: radiant resistance, immune to Channel Divinity turning, and ignore sunlight penalties. Spend charges: *Arise* (2 chg, 9th-lvl Create Undead), *Bolster* (1 chg, restore 10 HP or 40 morale to 5 undead or 1 unit), *Malediction* (1 chg, 9th-lvl Bestow Curse DC 18), *Slaughter* (2 chg, 9th-lvl Circle of Death DC 18)."),
    ]
    for nm, rar, val, att, body in banners:
        add(
            nm,
            f"Magic Item — Banner ({rar})",
            val,
            "3 lbs.",
            f"**Wondrous Item ({rar}" + (", requires attunement" if att else "") + f")**\n\n{body}{banner_note}",
            att=att,
            eqp=True,
        )

    # 5 Magic Musical Instruments (p. 119)
    instruments = [
        ("Bagpipes of the Moors", "Rare", "2,000 gp", True, "Exudes fog/mist scaling by play duration (1 round: 60 ft., 1 min: 300 ft., 10 min: 3,000 ft., 1 hr: 5-mile radius). A bard's Battle Hymn can affect anyone within the fog regardless of line of sight."),
        ("Cavalry's Charge", "Rare", "3,800 gp", True, "Magical trumpet. Playing it lets up to 5 creatures within 50 ft. move up to 60 ft. (or their speed, whichever is lower) as a reaction. Upgrades bard Song of Rest to a flat +8 HP and extends Marching Song radius to 120 ft."),
        ("Horn of the Hammerfall", "Very Rare", "9,500 gp", True, "10 charges (regains 1d6 per long rest; roll d20 on last charge, cracks on 1). Spend 1 charge as an action to grant all allies within 30 ft. an expertise die on their next attack roll. Also upgrades bard Ode of Blood so targets aren't incapacitated until damaged."),
        ("Shawm of Storms", "Rare", "3,000 gp", True, "Cast Call Lightning once per long rest. Once per short rest, a bard playing it can use Call to Arms (converting the triggering attack's damage to lightning). Always clearly audible inside any storm."),
        ("Ward Drums", "Rare", "1,500 gp", False, "Pound as a reaction to negate damage dealt to a door, portcullis, or wall. Once per short rest, a bard playing the drums can apply the Overbearing Rhythm hymn without expending a use."),
    ]
    for nm, rar, val, att, body in instruments:
        add(
            nm,
            f"Magic Item — Instrument ({rar})",
            val,
            "3 lbs.",
            f"**Wondrous Item ({rar}" + (", requires attunement" if att else "") + f")**\n\n{body}",
            att=att,
            eqp=True,
        )

    # 6 Firearm Upgrades & Ammunition (p. 110)
    add("Bullets, Rifle or Pistol (10)", "Ammunition", "1 gp", "0.5 lb.", "10 firearm rounds for Martial Artistry firearms.", cons=True)
    add("Firearm Upgrade: Revolver", "Weapon Upgrade", "+20 gp", "—", "Adds the Revolver trait to a firearm or crossbow: holds up to 6 rounds before reloading (reload 3 rounds as an action or bonus action with a free hand; optional 10 gp speed-loader reloads all 6 as a bonus action).")
    add("Firearm Upgrade: Semiautomatic", "Weapon Upgrade", "+50 gp", "—", "Adds the Semiautomatic trait to a firearm or crossbow: holds up to 15 rounds (reload 3 rounds as an action, or swap a 10 gp 14-round magazine as a bonus action).")
    add("Firearm Upgrade: Burst Fire", "Weapon Upgrade", "+30 gp", "—", "Requires Semiautomatic. Declare before attacking and expend 3 rounds of ammunition to gain an expertise die on the attack roll.")
    add("Firearm Upgrade: Automatic", "Weapon Upgrade", "+50 gp", "—", "Requires Burst Fire. Increases magazine capacity to 30 rounds; expend 10 rounds to attack a 10-ft. square (roll normal weapon damage; creatures make Dexterity save vs. maneuver DC for half damage, or no damage with half cover or greater).")
    add("Firearm Upgrade: Scoped", "Weapon Upgrade", "+30 gp", "—", "If you did not move or attack on your previous turn, increases normal range by +20 ft., long range by +40 ft., and grants the Precision trait (or lets weapons that already have Precision reroll additional damage dice such as Sneak Attack).")

    items.sort(key=lambda x: (x["type"], x["name"].lower()))
    out_p = OUT_A5E / "magic_items_martial_artistry.json"
    out_p.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "equipment", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_p.relative_to(REPO_ROOT)}: {len(items)} items (19 banners, 5 instruments, 6 firearm upgrades/ammo)")
    return len(items)


def main() -> None:
    sync_classes()
    sync_warcaster_spells()
    sync_weapons_and_armor()
    sync_magic_items_and_firearm_upgrades()


if __name__ == "__main__":
    main()
