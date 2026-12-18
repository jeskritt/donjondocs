"""Step 1 MoAR Complete sync: Manual of Adventurous Resources: Complete (Purple Martin Games).

Updates/creates:
- data/a5e/classes.json: adds Elementalist & Wielder (MoAR Complete)
- data/a5e/destinies.json: adds Atonement, Legacy, Monster, Saint (MoAR Complete)
- data/a5e/spells_moar.json: adds 3 missing base spells (Marksman's Gaze, Winter's Bite, Wall of Snow)
  + all 7 MoAR Rare Spell variants (rare: true)
- data/a5e/spells.json, spells_moar.json, spells_rare_ag.json: tags Elementalist & Wielder
  onto matching spells from MoAR pp. 92-95 & 108-109
- data/a5e/weapons.json: adds 6 Ch. 7 weapons (Hook Sword, Kpinga, Sai, Tetsubo, Battle Book, Lantern Shield)
- data/a5e/armor.json: adds Battle Book (Shield) & Lantern Shield (Shield)
- data/a5e/companions_moar.json: Elementalist's scaling Elemental Companion stat block
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_A5E = REPO_ROOT / "data" / "a5e"
MOAR_PDF = Path(
    r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up\3rd Party\Manual of Adventurous Resources\MoAR_Complete_Screen_Pages_144dpi_2025-01-12.pdf"
)

STYLE_A5E = "Level Up: Advanced 5e"
REF_MOAR = "MoAR Complete"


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
            "name": "Elementalist",
            "hit_dice": "d8",
            "primary_ability": "Charisma, Intelligence, or Wisdom",
            "saving_throws": "Constitution, Charisma",
            "proficiencies": "Light armor; simple weapons",
            "reference": REF_MOAR,
        },
        {
            "name": "Wielder",
            "hit_dice": "d8",
            "primary_ability": "Strength or Dexterity, and Charisma",
            "saving_throws": "Strength, Constitution",
            "proficiencies": "Light armor, medium armor, shields; simple weapons, martial weapons",
            "reference": REF_MOAR,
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


def sync_destinies() -> int:
    p = OUT_A5E / "destinies.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    items: list[dict] = list(d.get("items", []))
    existing = {x["name"].strip().lower() for x in items}

    new_destinies = [
        {
            "name": "Atonement",
            "description": (
                "You carry a heavy burden of guilt, and your sense of conviction drives you to make "
                "things right. (Special: Look in the Mirror lets you switch to or from Atonement at any time.)"
            ),
            "src_inspiration": (
                "Repentance. You draw inspiration from undoing harm, resisting old patterns of destructive "
                "behavior, and demonstrating that you have changed."
            ),
            "inspiration_feat": (
                "Atoner's Blessing. Spend inspiration and an hour in honest, candid conversation with "
                "another creature so that you each remove a level of strife."
            ),
            "fullfillment": (
                "Balm of the Redeemed. Once per long rest you may either remove the Doomed condition from "
                "a creature with a touch or cast revivify with no need for material components."
            ),
            "reference": REF_MOAR,
        },
        {
            "name": "Legacy",
            "description": (
                "The great driving force in your life is a desire to create something that outlasts you, "
                "marking the world for centuries after you are gone."
            ),
            "src_inspiration": (
                "Building Blocks. You draw inspiration from progressing toward a great overarching goal "
                "or building a body of work that can outlast you."
            ),
            "inspiration_feat": (
                "Dogged Persistence. Spend inspiration (no action required) to: minimize damage from a "
                "single attack or source this turn; treat a long rest outside a haven as inside a haven; "
                "reroll a failed ability check; or restore a spent hit die."
            ),
            "fullfillment": (
                "Changed the World. Your prestige rating improves by 4. If your prestige rating is ever "
                "7 or lower, it is instead treated as 8."
            ),
            "reference": REF_MOAR,
        },
        {
            "name": "Monster",
            "description": (
                "An optional/villainous destiny for servants of otherworldly evil for whom the suffering "
                "and terror of others is an end unto itself. (Check with your Narrator before choosing.)"
            ),
            "src_inspiration": (
                "Evil. You draw inspiration from making the world a darker, more terrible place."
            ),
            "inspiration_feat": (
                "Vile Elusiveness. Spend inspiration to gain advantage on all checks made to evade the "
                "consequences of your actions for 1 hour (evading authorities, deception, destroying evidence)."
            ),
            "fullfillment": (
                "Bottomless Darkness. Once per hour with a touch (delayable up to 1 week), spoil food/wells, "
                "afflict a low-CR creature with a lasting malady, erase a pleasant memory, shatter trust for "
                "a week, or learn a creature's worst deed. You also gain the Evil alignment trait and aura."
            ),
            "reference": REF_MOAR,
        },
        {
            "name": "Saint",
            "description": (
                "An overflowing well of compassion, mercy, and kindness, performing selfless acts without "
                "thought of compensation and refusing to tolerate cruelty or injustice."
            ),
            "src_inspiration": (
                "Goodness. You draw inspiration from helping others who can do nothing for you in return, "
                "alleviating suffering, and seeking the best for others regardless of benefit to yourself."
            ),
            "inspiration_feat": (
                "Shield of Virtue. When you fail a saving throw, you may spend your inspiration to succeed instead."
            ),
            "fullfillment": (
                "Soul of Virtue. You gain a Lay on Hands pool as a herald of your level (or double your "
                "existing pool). You also gain the Good alignment trait and emit a strong good aura."
            ),
            "reference": REF_MOAR,
        },
    ]

    added = 0
    for nd in new_destinies:
        if nd["name"].lower() not in existing:
            items.append(nd)
            existing.add(nd["name"].lower())
            added += 1

    items.sort(key=lambda x: x["name"].lower())
    p.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "destinies", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {p.relative_to(REPO_ROOT)}: {len(items)} destinies (+{added})")
    return len(items)


def _extract_class_spell_set(doc: pymupdf.Document, page_indices: list[int]) -> set[str]:
    """Extract normalized spell names from MoAR class spell lists (`Spell Name (evo): ...`)."""
    names: set[str] = set()
    line_re = re.compile(r"^([A-Z][A-Za-z0-9'’\- /]{1,45}?)\s*\((?:abj|cjr|con|div|enc|evo|ill|nec|tra)\)\s*:", re.I)
    for pg in page_indices:
        txt = doc[pg].get_text("text")
        for raw_ln in txt.splitlines():
            m = line_re.match(raw_ln.strip())
            if m:
                names.add(m.group(1).strip().lower())
    return names


def sync_moar_spells_and_class_tags(doc: pymupdf.Document) -> tuple[int, int]:
    sp_path = OUT_A5E / "spells_moar.json"
    d = json.loads(sp_path.read_text(encoding="utf-8"))
    items: list[dict] = list(d.get("items", []))
    by_lower = {x["name"].strip().lower(): x for x in items}

    # 1. Add the 3 missing MoAR base spells
    missing_3 = [
        {
            "name": "Marksman's Gaze",
            "level": "0",
            "school": "Divination",
            "classes": "Bard, Cleric, Wizard",
            "casting_time": "1 bonus action",
            "range": "Self",
            "components": "V, S",
            "duration": "Concentration (1 minute)",
            "ritual": False,
            "concentration": True,
            "rare": False,
            "description": (
                "**Classes:** Bard, Cleric, Wizard  \n"
                "**Spell Schools:** Divination (arcane, divine, senses)  \n"
                "**Components:** V, S\n\n"
                "You focus your gaze to see past distractions. While the spell is active, you ignore "
                "the vision-based penalties to Perception and attack rolls imposed by non-magical rain, "
                "snow, smoke, fog, gas, and light foliage."
            ),
            "reference": REF_MOAR,
        },
        {
            "name": "Winter's Bite",
            "level": "1",
            "school": "Evocation",
            "classes": "Druid, Herald, Warlock, Wielder",
            "casting_time": "1 bonus action",
            "range": "Self",
            "components": "V",
            "duration": "1 minute",
            "ritual": False,
            "concentration": False,
            "rare": False,
            "description": (
                "**Classes:** Druid, Herald, Warlock, Wielder  \n"
                "**Spell Schools:** Evocation (arcane, cold, divine, nature, weaponry)  \n"
                "**Components:** V\n\n"
                "The next time you hit a creature with a weapon attack during this spell's duration, "
                "your weapon encrusts with frost, and the attack deals an extra 1d6 cold damage to the target. "
                "The target must make a Constitution saving throw. On a failed save, its speed is reduced by "
                "half for the remainder of this spell's duration, or until it succeeds on a Constitution saving "
                "throw made at the start of each of its turns.\n\n"
                "**Cast at Higher Levels.** The extra cold damage increases by 1d6 for each slot level above 1st."
            ),
            "reference": REF_MOAR,
        },
        {
            "name": "Wall of Snow",
            "level": "5",
            "school": "Evocation",
            "classes": "Druid, Elementalist, Sorcerer, Wizard",
            "casting_time": "1 action",
            "range": "Long (120 feet)",
            "components": "V, S, M (a quartz flake)",
            "duration": "Concentration (10 minutes)",
            "ritual": False,
            "concentration": True,
            "rare": False,
            "description": (
                "**Classes:** Druid, Elementalist (Water), Sorcerer, Wizard  \n"
                "**Spell Schools:** Evocation (arcane, cold, nature, obscurement, protection, terrain, utility)  \n"
                "**Components:** V, S, M (a quartz flake)\n\n"
                "A thick wall of packed snow appears at a point you choose (5 feet thick, five contiguous "
                "10-foot square sections resting on the ground; cannot span gaps over 20 feet). Creatures in "
                "the wall's space are pushed to one side (or use a reaction to make a Dexterity save to escape "
                "if surrounded). Creatures attempting to climb the wall or making unarmed or natural weapon "
                "attacks against it suffer 2d6 cold damage. Each section has AC 13, 60 HP, immunity to cold, "
                "and vulnerability to fire. In sub-freezing temperatures, maintaining concentration for the "
                "full 10 minutes makes the wall permanent."
            ),
            "reference": REF_MOAR,
        },
    ]

    added_base = 0
    for sp in missing_3:
        k = sp["name"].lower()
        # Check apostrophe variant too
        if k not in by_lower and k.replace("'", "’") not in by_lower:
            items.append(sp)
            by_lower[k] = sp
            added_base += 1

    # 2. Add the 7 MoAR Rare Spell variants inheriting full base spell stats
    rare_specs = [
        (
            "Lavenia’s Concentrated Hex",
            "Bestow Lesser Curse",
            "The spell's duration is Concentration (1 hour); if the target falls unconscious before the duration ends, you can use a bonus action to select a new target within range. You also gain this additional curse option: you deal an extra 1d6 necrotic damage when you deal damage to the target, and choose an ability — the target has disadvantage on checks made with that ability.",
            "Concentration (1 hour)",
            True,
            None,
        ),
        (
            "Aunt Marcie’s Backcountry Elder Sign",
            "Elder Sign",
            "Each of this spell's effects that apply to Aberrations also apply to Fiends and Undead.",
            None,
            None,
            None,
        ),
        (
            "Edward’s Intuitive Transmutation Touch",
            "Transmutation Circle",
            "The casting time of this spell is 1 action and it requires no material component. The target is an object up to Small-size, or up to 5 cubic feet of unattended raw material.",
            None,
            None,
            "1 action",
        ),
        (
            "Armstrong’s Exquisite Transmutation Masterpiece",
            "Transmutation Circle",
            "When you cast this spell, choose one tool. You are considered proficient with it for the casting of this spell.",
            None,
            None,
            None,
        ),
        (
            "Kass’s Razorwind Chariot",
            "Razor Whirlwind",
            "If you are Medium or smaller you can use 5 feet of your movement to enter or exit the whirlwind. While inside, you can't be harmed by the whirlwind, you move with it when it moves, and ranged weapon attacks against you are made at disadvantage.",
            None,
            None,
            None,
        ),
        (
            "Varnham’s Friendly Shadow",
            "Lingering Shadow",
            "Instead of trying to hide from the creature whose shadow you replace, you can replace the shadow of a willing creature. If you are noticed by an unfriendly creature, the creature you are attached to can attempt a Deception check against that creature's Insight to help you remain hidden.",
            None,
            None,
            None,
        ),
        (
            "Lambert’s Illuminating Weapon",
            "Weapon of the Chosen",
            "The spell deals radiant damage instead of lightning damage, and the damage dice are increased to d8s.",
            None,
            None,
            None,
        ),
    ]

    # Mark all 8 existing MoAR Rare Spell variants with rare=True
    moar_rare_markers = (
        "armstrong's exquisite transmutation masterpiece",
        "aunt marcie's backcountry elder sign",
        "edward's intuitive transmutation touch",
        "kass's razorwind chariot",
        "lambert's illuminating weapon",
        "lavenia's concentrated hex",
        "lavenia's concentrated hex (warlock)",
        "varnham's friendly shadow",
    )
    marked_rare = 0
    for it in items:
        nm_norm = it["name"].strip().lower().replace("’", "'")
        if nm_norm in moar_rare_markers and not it.get("rare"):
            it["rare"] = True
            marked_rare += 1

    added_rare = marked_rare
    for r_name, base_name, r_text, dur_ov, conc_ov, cast_ov in rare_specs:
        rk = r_name.lower()
        if rk in by_lower or rk.replace("’", "'") in by_lower:
            continue
        base = by_lower.get(base_name.lower())
        if base is None:
            raise RuntimeError(f"Missing base spell '{base_name}' for MoAR Rare Spell '{r_name}'")
        rare_row = {
            "name": r_name,
            "level": base["level"],
            "school": base.get("school", ""),
            "classes": base.get("classes", ""),
            "casting_time": cast_ov or base.get("casting_time", "1 action"),
            "range": base.get("range", ""),
            "components": base.get("components", ""),
            "duration": dur_ov or base.get("duration", ""),
            "ritual": bool(base.get("ritual", False)),
            "concentration": bool(conc_ov if conc_ov is not None else base.get("concentration", False)),
            "rare": True,
            "description": (
                f"**Rare Spell Variant of *{base['name']}*.**\n\n"
                f"**Rare Modification:** {r_text}\n\n"
                f"---\n\n{base.get('description', '')}"
            ).strip(),
            "reference": REF_MOAR,
        }
        items.append(rare_row)
        by_lower[rk] = rare_row
        added_rare += 1

    # 3. Extract Elementalist & Wielder spell lists from MoAR PDF and tag across spells.json, spells_moar.json, spells_rare_ag.json
    elem_spells = _extract_class_spell_set(doc, [91, 92, 93, 94])
    wield_spells = _extract_class_spell_set(doc, [107, 108])

    def _norm_sp(n: str) -> str:
        return re.sub(r"[^a-z0-9 ]+", "", n.lower().replace("’", "'")).strip()

    elem_norm = {_norm_sp(n) for n in elem_spells}
    wield_norm = {_norm_sp(n) for n in wield_spells}

    # First normalize Elementalist/Wielder tags inside spells_moar.json (also normalize "Elementalist (Water)" -> keep clean "Elementalist" in classes)
    tagged_total = 0
    for it in items:
        nk = _norm_sp(it["name"])
        orig = it.get("classes") or ""
        # Normalize parenthetical "(Fire)" / "(Water)" etc. on Elementalist in classes field so Class picker shows clean "Elementalist"
        cleaned = re.sub(r"Elementalist\s*\([^)]+\)", "Elementalist", orig, flags=re.I)
        if nk in elem_norm:
            cleaned = _add_class_tag(cleaned, "Elementalist")
        if nk in wield_norm:
            cleaned = _add_class_tag(cleaned, "Wielder")
        if cleaned != orig:
            it["classes"] = cleaned
            tagged_total += 1

    items.sort(key=lambda x: (x["name"].lower(), bool(x.get("rare", False))))
    sp_path.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "spells", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # Also tag Elementalist & Wielder on matching core AG spells (spells.json) and AG Rare Spells (spells_rare_ag.json)
    ag_path = OUT_A5E / "spells.json"
    ag_data = json.loads(ag_path.read_text(encoding="utf-8"))
    ag_by_norm: dict[str, str] = {}
    ag_tagged = 0
    for it in ag_data["items"]:
        nk = _norm_sp(it["name"])
        orig = it.get("classes") or ""
        updated = orig
        if nk in elem_norm:
            updated = _add_class_tag(updated, "Elementalist")
        if nk in wield_norm:
            updated = _add_class_tag(updated, "Wielder")
        if updated != orig:
            it["classes"] = updated
            ag_tagged += 1
        ag_by_norm[nk] = it.get("classes") or ""
    ag_path.write_text(json.dumps(ag_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Propagate to spells_rare_ag.json if base spell name appears in description
    rare_ag_path = OUT_A5E / "spells_rare_ag.json"
    if rare_ag_path.exists():
        rag_data = json.loads(rare_ag_path.read_text(encoding="utf-8"))
        for it in rag_data["items"]:
            desc = it.get("description") or ""
            m_b = re.search(r"Rare\s+(?:Spell\s+)?Variant\s+of\s+\*([^*]+)\*", desc, re.I)
            if m_b:
                bn = _norm_sp(m_b.group(1))
                orig = it.get("classes") or ""
                updated = orig
                if bn in elem_norm:
                    updated = _add_class_tag(updated, "Elementalist")
                if bn in wield_norm:
                    updated = _add_class_tag(updated, "Wielder")
                if updated != orig:
                    it["classes"] = updated
                    ag_tagged += 1
        rare_ag_path.write_text(json.dumps(rag_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"Wrote {sp_path.relative_to(REPO_ROOT)}: {len(items)} spells (+{added_base} base, +{added_rare} rare) | "
        f"Elementalist/Wielder tagged: moar={tagged_total}, ag={ag_tagged} (elem_list={len(elem_norm)}, wield_list={len(wield_norm)})"
    )
    return len(items), ag_tagged


def sync_weapons_and_armor() -> tuple[int, int]:
    # 1. Weapons (Ch. 7 p. 186)
    wp_path = OUT_A5E / "weapons.json"
    wd = json.loads(wp_path.read_text(encoding="utf-8"))
    w_items: list[dict] = list(wd.get("items", []))
    w_existing = {(x["name"].strip().lower(), (x.get("reference") or "").strip().lower()) for x in w_items}

    moar_weapons = [
        {
            "name": "Hook Sword",
            "type": "Martial Melee",
            "value": "12 gp",
            "range": "-",
            "damage": "1d6",
            "damage_type": "slashing",
            "weight": "2 lbs.",
            "notes": "Defensive (light), dual-wielding, finesse, trip",
            "description": "Traditional Chinese hooked sword usually wielded in pairs; uses shortsword statistics with the trip property.",
            "reference": REF_MOAR,
        },
        {
            "name": "Kpinga",
            "type": "Martial Melee",
            "value": "20 gp",
            "range": "20/60",
            "damage": "1d8",
            "damage_type": "piercing",
            "weight": "5 lbs.",
            "notes": "Thrown (20/60)",
            "description": "Intricate Azande multi-pronged throwing blade whose vicious prongs enhance torque; considered a symbol of status.",
            "reference": REF_MOAR,
        },
        {
            "name": "Sai",
            "type": "Martial Melee",
            "value": "6 gp",
            "range": "-",
            "damage": "1d4",
            "damage_type": "piercing",
            "weight": "1 lb.",
            "notes": "Defensive (light), dual-wielding, finesse, parrying",
            "description": "Okinawan dagger-like weapon with long crossguard tines; uses the statistics of a dueling dagger.",
            "reference": REF_MOAR,
        },
        {
            "name": "Tetsubo",
            "type": "Simple Melee",
            "value": "4 gp",
            "range": "-",
            "damage": "1d8",
            "damage_type": "bludgeoning",
            "weight": "10 lbs.",
            "notes": "Heavy, two-handed",
            "description": "Imposing iron-studded Japanese war club; uses the statistics of a fine greatclub.",
            "reference": REF_MOAR,
        },
        {
            "name": "Battle Book",
            "type": "Rare Melee",
            "value": "70 gp",
            "range": "-",
            "damage": "1d4",
            "damage_type": "bludgeoning",
            "weight": "6 lbs.",
            "notes": "Parrying, versatile (1d8), special (light shield + 100-page spellbook)",
            "description": "Heavy metal-bound, securely latched tome that functions as a light shield, a weapon (1d4 / versatile 1d8 bludgeoning), and a 100-page spellbook. A favorite of spellguards.",
            "reference": REF_MOAR,
        },
        {
            "name": "Lantern Shield",
            "type": "Rare Melee",
            "value": "100 gp",
            "range": "-",
            "damage": "1d6",
            "damage_type": "piercing",
            "weight": "12 lbs.",
            "notes": "Hand-mounted, dual-wielding, finesse, special (requires shield proficiency)",
            "description": (
                "Renaissance armorer's hybrid combining a light shield, parrying blade, and shuttered lantern "
                "(10 ft. bright / +10 ft. dim light; bonus action to toggle). At the start of each turn, choose "
                "to use it as a shield (static AC bonus; cannot attack with it this round) or as a parrying weapon "
                "(expertise die to AC against one attack)."
            ),
            "reference": REF_MOAR,
        },
    ]

    added_w = 0
    for mw in moar_weapons:
        k = (mw["name"].lower(), REF_MOAR.lower())
        if k not in w_existing:
            w_items.append(mw)
            w_existing.add(k)
            added_w += 1

    wp_path.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "weapons", "items": w_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # 2. Shield entries in armor.json for Battle Book & Lantern Shield
    ar_path = OUT_A5E / "armor.json"
    ad = json.loads(ar_path.read_text(encoding="utf-8"))
    a_items: list[dict] = list(ad.get("items", []))
    a_existing = {(x["name"].strip().lower(), (x.get("reference") or "").strip().lower()) for x in a_items}

    moar_shields = [
        {
            "name": "Battle Book (Shield)",
            "type": "Shield",
            "value": "70 gp",
            "armor_class": "+1",
            "max_dex": "—",
            "strength_requirement": None,
            "disadvantage_on_stealth": None,
            "weight": "6 lbs.",
            "notes": "Light shield; doubles as a 1d4/1d8 parrying melee weapon and 100-page spellbook",
            "description": "Heavy metal-bound book usable as a light shield (+1 AC), melee weapon, and 100-page spellbook.",
            "reference": REF_MOAR,
        },
        {
            "name": "Lantern Shield (Shield)",
            "type": "Shield",
            "value": "100 gp",
            "armor_class": "+1",
            "max_dex": "—",
            "strength_requirement": None,
            "disadvantage_on_stealth": None,
            "weight": "12 lbs.",
            "notes": "Light shield with built-in lantern (10/20 ft.); toggle shield mode or 1d6 parrying blade each turn",
            "description": "Hand-mounted shield/blade hybrid with integrated shuttered lantern. Choose shield AC bonus or parrying weapon mode at the start of each turn.",
            "reference": REF_MOAR,
        },
    ]

    added_a = 0
    for ms in moar_shields:
        k = (ms["name"].lower(), REF_MOAR.lower())
        if k not in a_existing:
            a_items.append(ms)
            a_existing.add(k)
            added_a += 1

    ar_path.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "armor", "items": a_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote weapons.json ({len(w_items)}, +{added_w}) and armor.json ({len(a_items)}, +{added_a})")
    return len(w_items), len(a_items)


def sync_elemental_companion() -> int:
    comp = {
        "name": "Elemental Companion (Elementalist)",
        "description": "Small Elemental (Scales with Elementalist level & PB) — AC 12 + PB, HP 2 + mod + 4×level.",
        "features": {
            "stat_block_only": True,
            "ally_type": "Companion",
            "cr": "0",
            "a5e_monster": {
                "cr": "0",
                "monster_role": "heroic",
                "legendary": False,
            },
            "stat_block_md": (
                "___\n"
                "> ## Elemental Companion\n"
                "> *Small Elemental (Medium at 7th level, Large at 11th level)*\n"
                "> ___\n"
                "> - **Armor Class** 12 + PB (natural armor; +2 with Guardian specialty)\n"
                "> - **Hit Points** 2 + spellcasting ability modifier + 4 × Elementalist level (d6 Hit Dice; +1 HP/lvl & d8s at 7th, +1 HP/lvl & d10s at 11th)\n"
                "> - **Speed** 30 ft.; 50 ft. (Fire), burrow 30 ft. (Earth), fly 60 ft. (Air), swim 60 ft. (Water)\n"
                "> ___\n"
                "> |STR|DEX|CON|INT|WIS|CHA|\n"
                "> |:---:|:---:|:---:|:---:|:---:|:---:|\n"
                "> |12 (+1)|12 (+1)|15 (+2)|10 (+0)|10 (+0)|6 (-2)|\n"
                "> ___\n"
                "> - **Saving Throws** Adds your PB to all saving throws\n"
                "> - **Skills** Athletics +1 + PB, Perception +0 + PB\n"
                "> - **Damage Immunities** fire (Fire only)\n"
                "> - **Condition Immunities** fatigue, grappled, paralyzed, petrified, poisoned, prone, restrained, strife, unconscious\n"
                "> - **Senses** darkvision 60 ft., tremorsense 60 ft. (Earth only), passive Perception 10 + PB\n"
                "> - **Languages** understands the languages you speak\n"
                "> - **Proficiency** PB · **Maneuver DC** 10 + PB\n"
                "> ___\n"
                "> ***Amorphous (Air, Fire, and Water).*** Can move through a space as narrow as 1 inch wide without squeezing and end its turn in other creatures' spaces.\n"
                "> ***Bonded Companion.*** Shares your initiative; acts on bonus-action command (otherwise Dash, Dodge, or Sprint). Can serve as the origin point of your spells/Elemental Blast within 60 ft.\n"
                "> ___\n"
                "> ### Actions\n"
                "> ***Slam.*** *Melee Weapon Attack:* your spell attack modifier to hit, reach 5 ft., one target. *Hit:* 1d6 + PB bludgeoning (or fire for Fire). Scales to 2d6 at 11th level and 3d6 at 17th level.\n"
                "> ***Lesser Elemental Blast.*** *Ranged Weapon Attack:* your spell attack modifier to hit, range 30 ft., one target. *Hit:* 1d6 + PB bludgeoning (or fire for Fire). Scales to 2d6 at 11th level and 3d6 at 17th level.\n"
                "> ___\n"
                "> ### Scaling Features (Puppeteer Archetype)\n"
                "> - **7th Level — Companion Specialty:** Grows to Medium; choose *Disaster* (2d6 elemental retaliation on melee hit), *Guardian* (+2 AC, reaction impose disadvantage on nearby attack), or *Storm* (reaction halve attack damage + Evasion on Dex saves).\n"
                "> - **11th Level — Elder Companion:** Grows to Large; unlocks elemental action (*Air: Whirlwind*, *Earth: Earth's Embrace*, *Fire: Wildfire*, or *Water: Whelm*).\n"
                "> - **15th Level — Share Soul:** 60 ft. telepathy & shared senses; self-targeted spells can also affect your companion."
            ),
        },
        "reference": REF_MOAR,
    }
    out_p = OUT_A5E / "companions_moar.json"
    out_p.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "abilities", "items": [comp]}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_p.relative_to(REPO_ROOT)}: 1 Elemental Companion stat block")
    return 1


def main() -> None:
    doc = pymupdf.open(MOAR_PDF)
    try:
        sync_classes()
        sync_destinies()
        sync_moar_spells_and_class_tags(doc)
        sync_weapons_and_armor()
        sync_elemental_companion()
    finally:
        doc.close()


if __name__ == "__main__":
    main()
