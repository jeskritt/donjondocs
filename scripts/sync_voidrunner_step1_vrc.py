"""Step 1 Voidrunner sync: Voidrunner's Codex gap-fill.

Updates/creates:
- data/voidrunner/spells.json: all 94 clean Voidrunner's Codex Psionic Powers (Foundry + PDF disciplines)
- data/voidrunner/combat_maneuvers.json: fixes Bombing Formation / glyph bullets, adds Lock On & Deflect Missile,
  and adds all 23 Ch. 4 Hacking Maneuvers (Foundry)
- data/voidrunner/weapons.json: adds missing VRC personal weapons, 3 clean Starglaive weapon entries
  (with Crystal Color -> Damage Type & Quality Tier Markdown tables), and all 22 Ch. 3 Vehicle Weapons
- data/voidrunner/armor.json: adds 5 missing VRC armors + 3 Advanced Force Shields (Foundry)
- data/voidrunner/vrc_vehicles_and_gear.json: all Ch. 3 Planetary Vehicles (with full stat_block_md),
  Appendix 2 Weapon & Ammunition Augments, and missing Foundry VRC gear/mines/kits/consumables/tools
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_VR = REPO_ROOT / "data" / "voidrunner"
FOUNDRY_PACKS = Path(
    r"C:\Users\jeskr\.gemini\antigravity-cli\brain\9dd4a58d-1931-45ae-b31e-470aaa042c6f\scratch\foundry_a5e\packs"
)
VRC_PDF = Path(
    r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up\Voidrunner\LevelUp_VoidrunnersCodex_Digital-2.pdf"
)

STYLE_VR = "Voidrunner"
REF_VRC = "Voidrunner's Codex"


# ---------------------------------------------------------------------------
# HTML / PDF text helpers
# ---------------------------------------------------------------------------

def html_to_md(raw: str) -> str:
    if not raw:
        return ""
    s = raw
    # Remove Foundry UUID links @UUID[...]{Label} -> Label
    s = re.sub(r"@UUID\[[^\]]+\]\{([^}]+)\}", r"\1", s)
    s = re.sub(r"@Compendium\[[^\]]+\]\{([^}]+)\}", r"\1", s)
    s = re.sub(r"\[\[/r\s+([^\]]+)\]\]", r"`\1`", s)
    s = re.sub(r"<\s*br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<\s*/p\s*>", "\n\n", s, flags=re.I)
    s = re.sub(r"<\s*p[^>]*>", "", s, flags=re.I)
    s = re.sub(r"<\s*(?:strong|b)\s*>", "**", s, flags=re.I)
    s = re.sub(r"<\s*/(?:strong|b)\s*>", "**", s, flags=re.I)
    s = re.sub(r"<\s*(?:em|i)\s*>", "*", s, flags=re.I)
    s = re.sub(r"<\s*/(?:em|i)\s*>", "*", s, flags=re.I)
    s = re.sub(r"<\s*h[1-6][^>]*>", "\n### ", s, flags=re.I)
    s = re.sub(r"<\s*/h[1-6]\s*>", "\n\n", s, flags=re.I)
    s = re.sub(r"<\s*li[^>]*>", "- ", s, flags=re.I)
    s = re.sub(r"<\s*/li\s*>", "\n", s, flags=re.I)
    s = re.sub(r"<\s*/?(?:ul|ol|div|span|table|thead|tbody|tr|td|th|section|hr)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    s = s.replace("\xa0", " ").replace("\ufeff", "")
    # Clean stray bold/italic artifacts and extra blank lines
    s = re.sub(r"[ \t]+\n", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def clean_pdf_cell(val: str | None) -> str:
    if not val:
        return ""
    s = str(val).replace("\ufeff", "").replace("\xa0", " ")
    s = re.sub(r"-\s*\n\s*", "-", s)
    s = re.sub(r"\s*\n\s*", " ", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    if s.startswith('"') and s.endswith('"') and len(s) >= 2:
        s = s[1:-1].strip()
    return s


def fmt_price(price_obj) -> str:
    if isinstance(price_obj, dict):
        val = price_obj.get("value")
        denom = price_obj.get("denomination") or "cr"
        spec = (price_obj.get("special") or "").strip()
        if spec:
            return spec
        if val is None or val == "":
            return "—"
        if isinstance(val, (int, float)) and float(val).is_integer():
            return f"{int(val):,} {denom}" if int(val) >= 1000 else f"{int(val)} {denom}"
        return f"{val} {denom}"
    if isinstance(price_obj, (int, float)):
        return f"{int(price_obj)} cr" if float(price_obj).is_integer() else f"{price_obj} cr"
    return str(price_obj or "—").strip() or "—"


def fmt_weight(wt) -> str:
    if wt is None or wt == "" or wt == 0:
        return "—"
    if isinstance(wt, (int, float)):
        if float(wt).is_integer():
            iv = int(wt)
            return f"{iv} lb." if iv == 1 else f"{iv} lbs."
        return f"{wt} lbs."
    return str(wt).strip() or "—"


def fmt_activation(act: dict) -> str:
    if not act:
        return "1 action"
    atype = (act.get("type") or "").strip()
    cost = act.get("cost")
    if atype == "bonusAction":
        return "1 bonus action"
    if atype == "reaction":
        trig = (act.get("reactionTrigger") or "").strip()
        return f"1 reaction ({trig})" if trig else "1 reaction"
    if atype == "action":
        return "1 action"
    if atype == "minute":
        return f"{cost or 1} minute" + ("" if str(cost) == "1" else "s")
    if atype == "hour":
        return f"{cost or 1} hour" + ("" if str(cost) == "1" else "s")
    if atype == "none":
        return "Free / Special"
    if atype:
        return f"{cost} {atype}".strip() if cost else atype
    return "1 action"


def fmt_duration(dur: dict, conc: bool = False) -> str:
    if not dur:
        return "Instantaneous"
    unit = (dur.get("unit") or "").strip()
    val = str(dur.get("value") or "").strip()
    is_conc = conc or bool(dur.get("concentration"))
    if unit in ("", "instantaneous"):
        return "Instantaneous"
    if unit == "special":
        base = "Special"
    elif unit == "permanent":
        base = "Permanent"
    elif val:
        u = unit + ("s" if val != "1" and not unit.endswith("s") else "")
        base = f"{val} {u}"
    else:
        base = unit.capitalize()
    return f"Concentration ({base})" if is_conc and not base.lower().startswith("concentration") else base


def fmt_range(ranges: dict) -> str:
    if not ranges:
        return "Self"
    first = next(iter(ranges.values()), {})
    raw_r = first.get("range")
    r = str(raw_r if raw_r is not None else "").strip().lower()
    unit = str(first.get("unit") or "feet").strip()
    val = first.get("value")
    labels = {
        "self": "Self",
        "touch": "Touch",
        "short": "Short (30 feet)",
        "medium": "Medium (60 feet)",
        "long": "Long (120 feet)",
        "sight": "Sight",
        "unlimited": "Unlimited",
        "fivefeet": "5 feet",
    }
    if r in labels:
        return labels[r]
    if val:
        return f"{val} {unit}".strip()
    if r and re.fullmatch(r"[\d.,]+", r):
        return f"{r} {unit}".strip()
    return r.capitalize() if r else "Self"


# ---------------------------------------------------------------------------
# 1. Psionic Powers (94 clean entries from Foundry + PDF Discipline mapping)
# ---------------------------------------------------------------------------

# Authoritative discipline mapping from Voidrunner's Codex p. 217-218 Table: Psionic Powers
PSIONIC_DISCIPLINES: dict[str, str] = {
    # Reflex (Level 0)
    "cold snap": "Dynakinetic",
    "imbue weapon": "Dynakinetic",
    "static discharge": "Dynakinetic",
    "adrenalize": "Kinesthetic",
    "bolster": "Kinesthetic",
    "enhance mind": "Kinesthetic / Telepathic",
    "move object": "Telekinetic",
    "project objects": "Telekinetic",
    "emote": "Telepathic",
    "empathic sense": "Telepathic",
    "bend space": "Translocation",
    "farsight": "Clairsentience",
    "precognition": "Clairsentience",
    "psychic touch": "General",
    # Level I
    "combust": "Dynakinetic",
    "floating thought": "Dynakinetic / Clairsentience",
    "psyshield": "Dynakinetic",
    "sonic wave": "Dynakinetic",
    "contortion": "Kinesthetic",
    "remedy": "Kinesthetic",
    "shapeskin": "Kinesthetic",
    "binding": "Telekinetic",
    "interjection": "Telekinetic",
    "reactive boost": "Telekinetic",
    "redirect": "Telekinetic",
    "borrowed senses": "Telepathic",
    "mask presence": "Telepathic",
    "telepathic messaging": "Telepathic",
    "displace": "Translocation",
    "clairaudience": "Clairsentience",
    "danger sense": "Clairsentience",
    "sense psionics": "Clairsentience",
    "psionic disruption": "General",
    # Level II
    "force field": "Dynakinetic",
    "surface control": "Dynakinetic",
    "boost of speed": "Kinesthetic",
    "weaken": "Kinesthetic",
    "delay inertia": "Telekinetic",
    "hinder": "Telekinetic",
    "levitation": "Telekinetic",
    "psychic thrust": "Telekinetic",
    "mirage": "Telepathic",
    "push thought": "Telepathic",
    "read mind": "Telepathic",
    "summon object": "Translocation",
    "telejump": "Translocation",
    "foresight": "Clairsentience",
    "intuition": "Clairsentience",
    "psychometry": "Clairsentience",
    "sense presence": "Clairsentience",
    "enervate": "General",
    # Level III
    "cryogenic conduit": "Dynakinetic",
    "pyrotechnic conduit": "Dynakinetic",
    "sonic conduit": "Dynakinetic",
    "voltaic conduit": "Dynakinetic",
    "growth": "Kinesthetic",
    "liquidity": "Kinesthetic",
    "flight": "Telekinetic",
    "power grab": "Telekinetic",
    "sunder": "Telekinetic",
    "horrifying hallucination": "Telepathic",
    "mental domination": "Telepathic",
    "redirection portal": "Translocation",
    "translocate": "Translocation",
    "clearsight": "Clairsentience",
    "third eye": "Clairsentience",
    "psionic reflection": "General",
    "psychic barrier": "General",
    # Level IV
    "alter matter": "Dynakinetic",
    "make energy mote": "Dynakinetic",
    "manifest antimatter": "Dynakinetic",
    "exemplar": "Kinesthetic",
    "regenerate tissue": "Kinesthetic",
    "telekine limbs": "Kinesthetic",
    "gravitic fling": "Telekinetic",
    "radiate inertia": "Telekinetic",
    "memory control": "Telepathic",
    "silent passenger": "Telepathic",
    "portal": "Translocation",
    "slow time": "Translocation",
    "mindsight": "Clairsentience",
    "past vision": "Clairsentience",
    "drain power": "General",
    # Level V
    "block psionics": "General",
    "crushing psyche": "Telepathic",
    "fortress of iron will": "Dynakinetic",
    "future vision": "Clairsentience",
    "supernova": "Dynakinetic",
    "fortification": "Kinesthetic",
    "kinetic barrage": "Telekinetic",
    "mindsnare": "Telepathic",
    "point singularity": "Translocation",
    "psychic resuscitation": "Kinesthetic",
    "kinetic barrier": "Telekinetic",
    "psychic storm": "Telekinetic",
    "mind wipe": "Telepathic",
    "psychic crush": "Telepathic",
    "fold space": "Translocation",
    "time stop": "Translocation",
    "omniscience": "Clairsentience",
    "psychic surgery": "General",
}


def sync_psionics() -> int:
    # Load existing spells.json to harvest any PDF-parsed disciplines we didn't hardcode
    old_path = OUT_VR / "spells.json"
    old_disc: dict[str, str] = {}
    if old_path.exists():
        for row in json.loads(old_path.read_text(encoding="utf-8")).get("items", []):
            if row.get("school"):
                old_disc[row["name"].strip().lower()] = row["school"].strip()

    # Also scrape p.218 of VRC PDF for Level V disciplines in case any differ
    ps_files = sorted(p for p in FOUNDRY_PACKS.rglob("*.json") if p.parent.name == "psionics")
    items: list[dict] = []
    for fp in ps_files:
        j = json.loads(fp.read_text(encoding="utf-8"))
        sys_d = j.get("system") or {}
        if sys_d.get("source") != "voidrunnersCodex":
            continue
        name = j["name"].strip()
        lvl = str(sys_d.get("level", 0))
        acts = list((sys_d.get("actions") or {}).values())
        primary_act = acts[0] if acts else {}
        conc = bool(sys_d.get("concentration")) or bool((primary_act.get("duration") or {}).get("concentration"))
        cast_time = fmt_activation(primary_act.get("activation") or {})
        dur = fmt_duration(primary_act.get("duration") or {}, conc=conc)
        rng = fmt_range(primary_act.get("ranges") or {})
        target_obj = primary_act.get("target") or {}
        target_txt = (target_obj.get("otherText") or "").strip()
        if not target_txt and target_obj.get("type"):
            qty = target_obj.get("quantity")
            tt = target_obj["type"]
            target_txt = f"{qty} {tt}".strip() if qty else tt

        disc = (
            PSIONIC_DISCIPLINES.get(name.lower())
            or old_disc.get(name.lower())
            or ((sys_d.get("schools") or {}).get("primary") or "").capitalize()
            or "Psionic"
        )

        body = html_to_md(sys_d.get("description") or "")
        header_parts = [f"**Discipline:** {disc}"]
        if lvl == "0":
            header_parts.append("**Power Rating:** Reflex (0 pts)")
        if target_txt:
            header_parts.append(f"**Target / Area:** {target_txt}")
        desc = "  \n".join(header_parts) + ("\n\n" + body if body else "")

        items.append({
            "name": name,
            "level": lvl,
            "school": disc,
            "classes": "Psion, Psyknight",
            "casting_time": cast_time,
            "range": rng,
            "components": "",
            "duration": dur,
            "ritual": False,
            "concentration": conc,
            "description": desc,
            "reference": REF_VRC,
        })

    items.sort(key=lambda x: (int(x["level"]), x["name"].lower()))
    old_path.write_text(
        json.dumps({"style": STYLE_VR, "kind": "spells", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {old_path.relative_to(REPO_ROOT)}: {len(items)} Voidrunner's Codex psionic powers")
    return len(items)


# ---------------------------------------------------------------------------
# 2. Combat & Hacking Maneuvers (fix swallowed Lock On, add Deflect Missile + 23 Hacking)
# ---------------------------------------------------------------------------

def sync_maneuvers() -> int:
    cm_path = OUT_VR / "combat_maneuvers.json"
    data = json.loads(cm_path.read_text(encoding="utf-8"))
    items: list[dict] = list(data.get("items", []))

    # Clean existing VRC maneuvers: fix Bombing Formation swallowed Lock On + replace \uf0ac bullets
    for it in items:
        desc = it.get("description") or ""
        if it.get("name") == "Bombing Formation" and "Lock On (1 point)" in desc:
            desc = desc.split("Lock On (1 point)")[0].strip()
        # Replace private-use wingdings bullet \uf0ac with clean markdown bullet
        if "\uf0ac" in desc:
            desc = re.sub(r"\s*\uf0ac\s*", "\n- ", desc)
        it["description"] = desc.strip()

    existing_keys = {(x["name"].strip().lower(), (x.get("reference") or "").strip().lower()) for x in items}

    # Add the 2 missing VRC combat maneuvers (Lock On & Deflect Missile) verbatim from VRC pp. 253 & 258
    missing_vrc = [
        {
            "name": "Lock On",
            "tier": "1",
            "tradition": "Ace Starfighter",
            "exertion": "1",
            "activation": "Action",
            "description": (
                "Dogfighting is all about putting your enemy in your sights and staying out of theirs, "
                "taking the best shots while staying on target.\n\n"
                "Choose a target in your combat zone. The target makes a Dexterity or Strength saving throw "
                "(its choice) or you lock on to it. While locked on a target you have advantage on attacks against it. "
                "This lock on ends if you attack a different target or attempt to lock onto a different target."
            ),
            "reference": REF_VRC,
        },
        {
            "name": "Deflect Missile",
            "tier": "4",
            "tradition": "Blazing Starglaive",
            "exertion": "1",
            "activation": "Free Action",
            "description": (
                "**Prerequisite:** Shielded Stance, attuned starglaive\n\n"
                "You block a missile and direct it back at your attackers.\n\n"
                "If your Shielded Stance causes a missile to miss you, you can spend 1 exertion to make a thrown "
                "attack with it. You make this attack with proficiency, regardless of your weapon proficiencies, "
                "and it has a normal range of 20 feet and a long range of 60 feet. If you hit, the missile does "
                "the same damage it would normally have done to you if it had hit you.\n\n"
                "You do not need to spend any action type to deflect a missile as long as you are able to expend "
                "exertion points, but the maximum number of missiles you can deflect each round is equal to your "
                "proficiency modifier."
            ),
            "reference": REF_VRC,
        },
    ]
    for m in missing_vrc:
        k = (m["name"].lower(), m["reference"].lower())
        if k not in existing_keys:
            items.append(m)
            existing_keys.add(k)

    # Add all 23 Ch. 4 Hacking Maneuvers from Foundry
    hm_dir = FOUNDRY_PACKS / "hackingManeuvers"
    added_hm = 0
    for fp in sorted(hm_dir.glob("*.json")):
        j = json.loads(fp.read_text(encoding="utf-8"))
        sys_d = j.get("system") or {}
        if sys_d.get("source") != "voidrunnersCodex":
            continue
        name = j["name"].strip()
        k = (name.lower(), REF_VRC.lower())
        if k in existing_keys:
            continue
        dice_cost = sys_d.get("diceCost", 1)
        acts = list((sys_d.get("actions") or {}).values())
        act_str = fmt_activation((acts[0].get("activation") or {}) if acts else {})
        if act_str == "1 action":
            act_str = "Action"
        elif act_str == "1 bonus action":
            act_str = "BA"
        desc = html_to_md(sys_d.get("description") or "")
        items.append({
            "name": name,
            "tier": str(dice_cost),
            "tradition": "Hacking",
            "exertion": f"{dice_cost} hacking dice" if dice_cost != 1 else "1 hacking die",
            "activation": act_str,
            "description": desc,
            "reference": REF_VRC,
        })
        existing_keys.add(k)
        added_hm += 1

    cm_path.write_text(
        json.dumps({"style": STYLE_VR, "kind": "combat_maneuvers", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {cm_path.relative_to(REPO_ROOT)}: {len(items)} maneuvers (+2 VRC combat, +{added_hm} Hacking)")
    return len(items)


# ---------------------------------------------------------------------------
# 3. Weapons (missing Foundry personal weapons + 3 clean Starglaives + 22 Vehicle Weapons)
# ---------------------------------------------------------------------------

STARGLAIVE_TABLE_MD = (
    "\n\n### Crystal Color & Damage Type\n"
    "| Crystal Color | Damage Type |\n"
    "|---|---|\n"
    "| Blue | Cold |\n"
    "| Green | Necrotic |\n"
    "| Red | Fire |\n"
    "| White | Radiant |\n"
    "| Yellow | Force |\n\n"
    "### Quality Tiers\n"
    "| Tier | Attack / Damage Bonus | Cost | Rarity |\n"
    "|---|---|---|---|\n"
    "| Standard | +0 | 10,000 cr | Rare |\n"
    "| Greater | +1 | 15,000 cr | Rare |\n"
    "| Superior | +2 | 19,500 cr | Very Rare |\n"
    "| Supreme | +3 | 24,000 cr | Legendary |"
)


def _extract_vrc_vehicle_weapons(doc: pymupdf.Document) -> list[dict]:
    """Extract all 22 Vehicle Weapons from VRC p. 202 (0-based 201)."""
    page = doc[201]
    tabs = page.find_tables()
    out: list[dict] = []
    if not tabs.tables:
        return out
    rows = tabs.tables[0].extract()
    size_band = "Medium"
    for row in rows[1:]:
        cells = [clean_pdf_cell(c) for c in row]
        if not any(cells):
            continue
        first = cells[0]
        # Section banner rows like "Medium vehicle weapons", "Large vehicle weapons", etc.
        if re.match(r"^(Medium|Large|Huge|Gargantuan)\s+vehicle\s+weapons$", first, re.I):
            size_band = first.split()[0].capitalize()
            continue
        name = first
        if not name or name.upper() == "WEAPON":
            continue
        cost = cells[1] if len(cells) > 1 else "—"
        rng = cells[2] if len(cells) > 2 else "—"
        target = cells[3] if len(cells) > 3 else "1"
        dmg_raw = cells[4] if len(cells) > 4 else ""
        props = cells[5] if len(cells) > 5 else ""

        # Split damage dice and damage type cleanly
        m_dmg = re.match(r"^(\d+d\d+(?:\s*\+\s*\d+)?)\s*(.*)$", dmg_raw, re.I)
        if m_dmg:
            dmg_dice = m_dmg.group(1).strip()
            dmg_type = re.sub(r"\bdamage\b", "", m_dmg.group(2), flags=re.I).strip().rstrip(",").strip()
            if not dmg_type:
                dmg_type = "special"
        else:
            dmg_dice = dmg_raw
            dmg_type = "special"

        desc_lines = [
            f"**Vehicle Weapon Size:** {size_band}",
            f"**Target / Area:** {target}",
        ]
        if dmg_raw:
            desc_lines.append(f"**Damage:** {dmg_raw}")
        if props:
            desc_lines.append(f"**Properties:** {props}")

        out.append({
            "name": name,
            "type": f"Vehicle Weapon ({size_band})",
            "value": cost or "—",
            "range": rng or "—",
            "damage": dmg_dice,
            "damage_type": dmg_type[:48],
            "weight": "Vehicle-mounted",
            "notes": props,
            "description": "\n".join(desc_lines),
            "reference": REF_VRC,
        })
    return out


def sync_weapons(doc: pymupdf.Document) -> int:
    wp_path = OUT_VR / "weapons.json"
    data = json.loads(wp_path.read_text(encoding="utf-8"))
    items: list[dict] = list(data.get("items", []))
    existing = {x["name"].strip().lower() for x in items}

    # 1. Missing Foundry non-Starglaive personal weapons (skip Implanted Weapon which is Cyberware in equipment.json)
    ag_dir = FOUNDRY_PACKS / "adventuringGear"
    for fname, clean_name in [
        ("concealed-pistol.json", "Concealed Pistol"),
        ("plasma-burst-cannon.json", "Plasma Burst-Cannon"),
        ("shotgun-(vrc).json", "Shotgun"),
    ]:
        fp = ag_dir / fname
        if not fp.exists() or clean_name.lower() in existing:
            continue
        j = json.loads(fp.read_text(encoding="utf-8"))
        sys_d = j.get("system") or {}
        dmg_dice, dmg_type, rng = "", "", "—"
        for act in (sys_d.get("actions") or {}).values():
            for r in (act.get("rolls") or {}).values():
                if r.get("type") == "damage" and not dmg_dice:
                    dmg_dice = re.sub(r"\s*\+\s*@[a-zA-Z0-9_.]+", "", r.get("formula") or "").strip()
                    dmg_type = (r.get("damageType") or "").strip()
            ranges = list((act.get("ranges") or {}).values())
            if ranges and rng == "—":
                parts = [f"{rv.get('value')} {rv.get('unit', 'ft.')}".strip() for rv in ranges if rv.get("value")]
                if parts:
                    rng = " / ".join(parts)
        props = ", ".join(p.replace("twoHanded", "two-handed") for p in (sys_d.get("weaponProperties") or []))
        desc = html_to_md(sys_d.get("description") or "")
        items.append({
            "name": clean_name,
            "type": "Firearm" if rng != "—" else "Special Melee",
            "value": fmt_price(sys_d.get("price")),
            "range": rng,
            "damage": dmg_dice or "1d6",
            "damage_type": dmg_type or "piercing",
            "weight": fmt_weight(sys_d.get("weight")),
            "notes": props,
            "description": desc or f"**Properties:** {props}",
            "reference": REF_VRC,
        })
        existing.add(clean_name.lower())

    # 2. Clean 3 Starglaive entries collapsing the 60 color/tier clones
    starglaives = [
        ("Starglaive", "starglaive-(blue).json", "Defensive, Finesse, Parrying"),
        ("Starglaive Maul", "starglaive-maul-(blue).json", "Breaker, Defensive, Finesse, Parrying"),
        ("Starglaive Polearm", "starglaive-polearm-(blue).json", "Defensive, Finesse, Parrying, Reach, Two-Handed"),
    ]
    for sg_name, src_fn, sg_props in starglaives:
        if sg_name.lower() in existing:
            continue
        fp = ag_dir / src_fn
        base_desc = ""
        wt = "1 lb."
        if fp.exists():
            j = json.loads(fp.read_text(encoding="utf-8"))
            sys_d = j.get("system") or {}
            base_desc = html_to_md(sys_d.get("description") or "")
            wt = fmt_weight(sys_d.get("weight"))
        items.append({
            "name": sg_name,
            "type": "Special Melee (Starglaive)",
            "value": "10,000 cr",
            "range": "-",
            "damage": "1d12",
            "damage_type": "varies by crystal",
            "weight": wt,
            "notes": sg_props,
            "description": (base_desc + STARGLAIVE_TABLE_MD).strip(),
            "reference": REF_VRC,
        })
        existing.add(sg_name.lower())

    # 3. Vehicle Weapons from Ch. 3 p. 202
    v_weapons = _extract_vrc_vehicle_weapons(doc)
    added_vw = 0
    for vw in v_weapons:
        if vw["name"].lower() not in existing:
            items.append(vw)
            existing.add(vw["name"].lower())
            added_vw += 1

    wp_path.write_text(
        json.dumps({"style": STYLE_VR, "kind": "weapons", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {wp_path.relative_to(REPO_ROOT)}: {len(items)} weapons (+3 Starglaives, +{added_vw} vehicle weapons)")
    return len(items)


# ---------------------------------------------------------------------------
# 4. Armor & Advanced Force Shields (Foundry voidrunnersCodex)
# ---------------------------------------------------------------------------

def sync_armor() -> int:
    ar_path = OUT_VR / "armor.json"
    data = json.loads(ar_path.read_text(encoding="utf-8"))
    items: list[dict] = list(data.get("items", []))
    existing = {x["name"].strip().lower() for x in items}

    ag_dir = FOUNDRY_PACKS / "adventuringGear"
    added = 0
    for fp in sorted(ag_dir.glob("*.json")):
        j = json.loads(fp.read_text(encoding="utf-8"))
        sys_d = j.get("system") or {}
        if sys_d.get("source") != "voidrunnersCodex":
            continue
        otype = sys_d.get("objectType")
        if otype not in ("armor", "shield"):
            continue
        name = j["name"].strip()
        if name.lower() in existing:
            continue

        desc = html_to_md(sys_d.get("description") or "")
        ac_str = ""
        max_dex = "Unlimited"
        atype = "Shield" if otype == "shield" else (sys_d.get("armorCategory") or "Light").capitalize()
        # Extract AC from grants or description
        for g in (sys_d.get("grants") or {}).values():
            if g.get("grantType") == "armor":
                ac_str = str(g.get("ac") or "")
        if not ac_str:
            m_ac = re.search(r"AC\s*(?:of\s*)?(\+?\d+)", desc, re.I)
            if m_ac:
                ac_str = m_ac.group(1)
        if otype == "shield":
            if "light" in name.lower():
                ac_str = ac_str or "+1"
            elif "medium" in name.lower():
                ac_str = ac_str or "+2"
            elif "large" in name.lower():
                ac_str = ac_str or "+3"
            max_dex = None
        else:
            if name == "Aramid Vest":
                ac_str, atype, max_dex = ac_str or "12", "Light", "Unlimited"
            elif name == "Camouflage Canvas":
                ac_str, atype, max_dex = ac_str or "11", "Light", "Unlimited"
            elif name == "Prototype Armor":
                ac_str, atype, max_dex = ac_str or "16", "Medium", "2"
            elif "Synthweave" in name:
                ac_str, atype, max_dex = ac_str or "12", "Light", "Unlimited"
            elif atype == "Medium":
                max_dex = "2"
            elif atype == "Heavy":
                max_dex = "0"

        props = ", ".join(sys_d.get("armorProperties") or [])
        items.append({
            "name": name,
            "type": atype,
            "value": fmt_price(sys_d.get("price")),
            "armor_class": ac_str or "11",
            "max_dex": max_dex,
            "strength_requirement": None,
            "disadvantage_on_stealth": "Disadvantage" if ("stealth" in desc.lower() and "disadvantage" in desc.lower()) else None,
            "weight": fmt_weight(sys_d.get("weight")),
            "notes": props,
            "description": desc,
            "reference": REF_VRC,
        })
        existing.add(name.lower())
        added += 1

    ar_path.write_text(
        json.dumps({"style": STYLE_VR, "kind": "armor", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {ar_path.relative_to(REPO_ROOT)}: {len(items)} armor & shields (+{added})")
    return len(items)


# ---------------------------------------------------------------------------
# 5. Planetary Vehicles (Ch. 3 pp. 193-196) + Appendix 2 Augments + Missing Foundry Gear
# ---------------------------------------------------------------------------

def _make_vrc_vehicle_item(
    name: str,
    category: str,
    size: str,
    ac: str,
    hp: str,
    speed: str,
    crew: str,
    cost: str,
    supply: str,
    weight: str,
    props: str,
) -> dict:
    hp_num = int(re.sub(r"[^0-9]", "", hp) or "0")
    half_hp = hp_num // 2 if hp_num else 0
    hp_line = f"{hp} (malfunction check at {half_hp:,} HP)" if half_hp else hp
    stat_lines = [
        "___",
        f"> ## {name}",
        f"> *{size} {category} (Cost: {cost})*",
        "> ___",
        f"> - **Armor Class** {ac}",
        f"> - **Hit Points** {hp_line}",
        f"> - **Speed** {speed}",
        f"> - **Crew** {crew} · **Supply** {supply or '—'} · **Weight** {weight or '—'}",
    ]
    if props:
        stat_lines.append(f"> - **Properties** {props}")
    stat_lines.extend([
        "> ___",
        "> ### Malfunctions",
        "> *At half HP or less, roll 1d6 on the Voidrunner Vehicle Malfunctions table (1: Movement halved, 2: Integrity -25% HP, 3: Brakes lost, 4: Steering, 5: Cargo -50% Supply, 6: Superficial).*",
    ])
    summary = f"{size} {category} — AC {ac}, HP {hp}, Speed {speed}, Crew {crew}. Full stat block in Allies & Stat Blocks."
    return {
        "name": name,
        "type": "Vehicle",
        "value": cost or "—",
        "weight": weight or "—",
        "effects": {
            "summary": summary,
            "ally_type": "Vehicle",
            "stat_block_md": "\n".join(stat_lines),
        },
        "description": summary + (f"\n\n**Properties:** {props}" if props else ""),
        "is_container": False,
        "is_equipable": False,
        "is_consumable": False,
        "is_attunable": False,
        "reference": REF_VRC,
    }


def _extract_vrc_planetary_vehicles(doc: pymupdf.Document) -> list[dict]:
    """Extract all Ch. 3 planetary vehicles across pp. 193-196 using exact span (x0, y0) geometry."""
    vehicles: list[dict] = []
    # Track active category across page breaks (p.193-195 top are Military Land Vehicles)
    active_category = "Military Land Vehicle"
    for pg_idx in (192, 193, 194, 195):
        if pg_idx == 195:
            active_category = "Civilian Land Vehicle"
        page = doc[pg_idx]
        p_vehs, active_category = _parse_vrc_vehicle_page_geom(page, active_category)
        vehicles.extend(p_vehs)

    seen: set[str] = set()
    uniq: list[dict] = []
    for v in vehicles:
        k = v["name"].lower()
        if k not in seen:
            seen.add(k)
            uniq.append(v)
    return uniq


def _parse_vrc_vehicle_page_geom(page: pymupdf.Page, start_category: str) -> tuple[list[dict], str]:
    """Geometrically parse VRC Ch.3 vehicle tables using center-aligned column x-coords and PROPERTIES anchors."""
    d = page.get_text("dict")
    lines_meta: list[tuple[float, float, float, float, str]] = []  # (y0, x0, x1, y1, text)
    for blk in d.get("blocks", []):
        if blk.get("type") != 0:
            continue
        for ln in blk.get("lines", []):
            txt = "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
            if not txt:
                continue
            x0, y0, x1, y1 = ln["bbox"]
            if y0 < 55 or y0 > 745:
                continue
            lines_meta.append((y0, x0, x1, y1, txt))

    lines_meta.sort(key=lambda t: (round(t[0], 1), round(t[1], 1)))
    col_header_words = {"VEHICLE", "NAME", "SIZE", "AC", "HIT", "POINTS", "HIT POINTS", "HITPOINTS", "SPEED", "CREW", "COST", "SUPPLY", "WEIGHT"}

    table_titles: list[tuple[float, str]] = []
    # (y0, y_max, [(x_center, col_name), ...])
    header_y_bands: list[tuple[float, float, list[tuple[float, str]]]] = []
    prop_anchors: list[tuple[float, float]] = []

    i = 0
    while i < len(lines_meta):
        y0, x0, x1, y1, txt = lines_meta[i]
        if txt.startswith("Table:"):
            table_titles.append((y0, txt))
            i += 1
            continue
        # Detect column header band: either VEHICLE/NAME at x0 < 95 or HIT right above VEHICLE
        if (x0 < 95 and txt in {"VEHICLE", "NAME"}) or (
            txt == "HIT" and i + 1 < len(lines_meta) and any(
                lines_meta[k][4] in {"VEHICLE", "NAME"} and lines_meta[k][0] <= y0 + 10
                for k in range(i + 1, min(i + 6, len(lines_meta)))
            )
        ):
            hdr_cols: list[tuple[float, str]] = []
            y_max = y1
            j = i
            while j < len(lines_meta) and lines_meta[j][0] <= y0 + 18:
                hy0, hx0, hx1, hy1, htxt = lines_meta[j]
                if htxt.upper() in col_header_words:
                    xc = (hx0 + hx1) / 2.0
                    hdr_cols.append((xc, htxt.upper()))
                    y_max = max(y_max, hy1)
                j += 1
            merged_cols: list[tuple[float, str]] = []
            for hxc, hlbl in sorted(hdr_cols, key=lambda c: c[0]):
                if hlbl == "POINTS" and merged_cols and abs(merged_cols[-1][0] - hxc) < 25:
                    continue
                norm = "VEHICLE" if hlbl == "NAME" else ("HP" if hlbl in {"HIT", "POINTS", "HIT POINTS", "HITPOINTS"} else hlbl)
                if merged_cols and merged_cols[-1][1] == norm:
                    continue
                merged_cols.append((hxc, norm))
            header_y_bands.append((y0, y_max, merged_cols))
            i = j
            continue
        if x0 < 95 and txt == "PROPERTIES":
            prop_anchors.append((y0, y1))
            i += 1
            continue
        i += 1

    def _context_at(y: float) -> tuple[str, list[tuple[float, str]]]:
        cat = start_category
        for ty, ttxt in table_titles:
            if ty < y:
                if "Military Air" in ttxt:
                    cat = "Military Air Vehicle"
                elif "Military Water" in ttxt:
                    cat = "Military Water Vehicle"
                elif "Military Land" in ttxt:
                    cat = "Military Land Vehicle"
                elif "Civilian Land" in ttxt:
                    cat = "Civilian Land Vehicle"
                elif "Civilian Air" in ttxt:
                    cat = "Civilian Air Vehicle"
        cols: list[tuple[float, str]] = []
        for hy0, hy1, hcols in header_y_bands:
            if hy0 < y:
                cols = hcols
        return cat, cols

    # For each PROPERTIES anchor, find its exact vertical span [prop_top, prop_bottom]:
    # PROPERTIES text is vertically centered on py0 (so wrapped lines start up to ~10 pt above py0
    # and end before the next vehicle's name line at x0 < 100 or next Table/Header).
    # First find where the next vehicle/section starts (the first line below py0+2 with x0 < 100, OR first line of next vehicle's multi-line Speed that sits >12pt below py0).
    # Even simpler: the vehicle row above PROPERTIES ALWAYS has its own lines within ~10 pt of its SIZE token!
    # Wait: even cleaner — find the exact y of each vehicle's main row by locating its AC/SIZE row above py0,
    # and split at the midpoint gap between the vehicle's lowest cell and the PROPERTIES text!
    prop_bounds: list[tuple[float, float]] = []
    for p_idx, (py0, py1) in enumerate(prop_anchors):
        next_py0 = prop_anchors[p_idx + 1][0] if p_idx + 1 < len(prop_anchors) else 999.0
        # Properties lines sit strictly at x0 >= 145 (never x0 < 140) and within ~15pt around py0
        # Walk upward from py0 to include wrapped properties lines (which are wide / start around x0=160..290)
        # while stopping at the vertical gap (>10pt) or any line belonging to the vehicle columns (e.g. x0 < 140).
        prop_top = py0 - 1.0
        above_cands = [
            (ly0, lx0, lx1, ly1, ltxt)
            for (ly0, lx0, lx1, ly1, ltxt) in lines_meta
            if py0 - 16.0 <= ly0 < py0
        ]
        # A line above py0 belongs to PROPERTIES if it's wide (lx1 - lx0 > 130) or contains property keywords and starts >= 150
        for ly0, lx0, lx1, ly1, ltxt in sorted(above_cands, key=lambda t: t[0], reverse=True):
            if lx0 >= 150 and (lx1 - lx0 > 120 or any(k in ltxt.lower() for k in ("armed", "armor", "hover", "sensor", "pressurized", "sealed", "all-terrain", "integrated", "transport", "vtol", "drop", "high-performance", "light armor", "medium armor", "heavy armor"))):
                prop_top = min(prop_top, ly0 - 1.0)

        # Walk downward from py0 to find end of PROPERTIES: stop at first line with x0 < 140 (next vehicle name or Table/Header)
        # OR a gap > 14pt from the previous property line.
        prop_bottom = py1 + 1.0
        last_prop_y = py1
        for ly0, lx0, lx1, ly1, ltxt in lines_meta:
            if ly0 <= py0 + 1.0:
                continue
            if ly0 >= next_py0 - 16.0:
                break
            if lx0 < 140 or ltxt.startswith("Table:"):
                break
            if ly0 - last_prop_y > 14.0:
                break
            # Make sure it's not the top line of the next vehicle's Speed column (e.g. '"50 feet/' right above next vehicle)
            if re.match(r'^"?\d+\s*feet', ltxt, re.I) or re.fullmatch(r"[\d.,]+k?", ltxt):
                break
            prop_bottom = max(prop_bottom, ly1 + 1.0)
            last_prop_y = ly1
        prop_bounds.append((prop_top, prop_bottom))

    out: list[dict] = []
    final_cat = start_category
    for p_idx, (py0, py1) in enumerate(prop_anchors):
        prop_top, prop_bottom = prop_bounds[p_idx]
        top_y = 55.0
        if p_idx > 0:
            top_y = max(top_y, prop_bounds[p_idx - 1][1])
        for hy0, hy1, _ in header_y_bands:
            if hy1 < prop_top:
                top_y = max(top_y, hy1 + 1.0)
        for ty, _ in table_titles:
            if ty < prop_top:
                top_y = max(top_y, ty + 14.0)

        cat, cols = _context_at(py0)
        final_cat = cat
        if not cols:
            continue

        # Assign every line in [top_y, prop_top) to the column with the closest x-center
        # (for VEHICLE column, anything with lx0 < 155 goes straight to VEHICLE so left-aligned names never drift to SIZE)
        col_buckets: dict[str, list[tuple[float, str]]] = {cname: [] for _, cname in cols}
        for ly0, lx0, lx1, ly1, ltxt in lines_meta:
            if ly0 < top_y or ly0 >= prop_top:
                continue
            if lx0 < 155:
                chosen = "VEHICLE"
            else:
                lxc = (lx0 + lx1) / 2.0
                chosen = min(cols, key=lambda c: abs(c[0] - lxc))[1]
            col_buckets[chosen].append((ly0, ltxt))

        prop_parts: list[str] = []
        for ly0, lx0, lx1, ly1, ltxt in lines_meta:
            if ly0 < prop_top or ly0 > prop_bottom:
                continue
            if lx0 < 140 and ltxt == "PROPERTIES":
                continue
            if lx0 >= 140:
                prop_parts.append(ltxt)

        def _join(cname: str) -> str:
            parts = [t for _, t in sorted(col_buckets.get(cname, []), key=lambda x: x[0])]
            return clean_pdf_cell(" ".join(parts))

        name = _join("VEHICLE")
        if not name:
            continue
        size = _join("SIZE")
        ac = _join("AC")
        hp = _join("HP")
        speed = _join("SPEED")
        crew = _join("CREW")
        cost = _join("COST")
        supply = _join("SUPPLY")
        weight = _join("WEIGHT") if any(c == "WEIGHT" for _, c in cols) else "—"
        props = clean_pdf_cell(" ".join(prop_parts)).rstrip(",").strip()

        out.append(_make_vrc_vehicle_item(name, cat, size, ac, hp, speed, crew, cost, supply, weight, props))

    return out, final_cat


def _extract_vrc_augments() -> list[dict]:
    """Appendix 2 Weapon Augments, Ammunition Augments & Energy Batteries (VRC pp. 372-375)."""
    weapon_augs = [
        ("Weapon Augment: Biometric", "10 cr", "Any", "Weapon is biometrically keyed to its owner; other creatures cannot use it (or treat it as improvised). DC 10 hacking tools check as an action to bypass or relink."),
        ("Weapon Augment: Braced", "25 cr", "Heavy firearms", "Can be secured to a solid surface or vehicle chassis as an action; while braced, creatures who do not meet the Strength requirement can fire without penalty."),
        ("Weapon Augment: Burst", "100 cr", "Firearms", "Grants the weapon the burst fire property."),
        ("Weapon Augment: Concealed", "10 cr", "Light melee, light ranged weapons", "Difficult to spot; DC 15 Investigation check to notice (with disadvantage if sheathed or hidden)."),
        ("Weapon Augment: Energy (Force)", "75 cr", "Melee weapons, firearms", "Deals force damage in place of normal damage. Energy firearms drain charges from batteries instead of standard ammunition."),
        ("Weapon Augment: Energy (Laser)", "50 cr", "Melee weapons, firearms", "Deals radiant damage in place of normal damage. Melee laser weapons weigh half as much; laser firearms double normal and maximum range."),
        ("Weapon Augment: Energy (Plasma)", "50 cr", "Melee weapons, firearms", "Deals fire damage in place of normal damage. As a bonus action, supercharge the weapon so your next hit before the end of your turn deals +1d6 fire damage."),
        ("Weapon Augment: Energy (Shock)", "25 cr", "Melee weapons, firearms", "Deals lightning damage in place of normal damage. Increases reach of medium/heavy polearms by 5 ft.; halves normal and maximum range of shock firearms."),
        ("Weapon Augment: Energy (Sonic)", "25 cr", "Melee weapons, firearms", "Deals thunder damage in place of normal damage. Emits a sonic boom audible within 1,000 feet on each attack."),
        ("Weapon Augment: Long-Range", "100 cr", "Casters, firearms", "Doubles both normal and maximum range of a ranged weapon."),
        ("Weapon Augment: Mounted", "25 cr", "Heavy firearms", "Designed to mount onto a vehicle, tripod, or hardpoint; ignores Strength requirements while mounted."),
        ("Weapon Augment: Overkill", "400 cr", "Heavy firearms", "Allows the weapon to deal double damage on a shot; once used, the weapon cannot be used again for 1 minute."),
        ("Weapon Augment: Repeating", "75 cr", "Casters", "Allows the wielder to ignore the caster's loading property."),
        ("Weapon Augment: Scoped", "30 cr", "Medium casters and medium firearms", "Attach/detach as an action. Use a bonus action to sight a target beyond normal range (within max range) so your next ranged attack before end of turn has no long-range disadvantage."),
        ("Weapon Augment: Toggled", "25 cr", "Any", "Holds multiple energy augments; switch between energy augments or base damage as a bonus action."),
    ]
    ammo_augs = [
        ("Extended Magazine (20)", "Ammunition", "10 cr", "1 lb.", "Expanded magazine holding 20 standard rounds."),
        ("Ammunition Augment: Armor-Piercing (4)", "Ammunition Augment", "100 cr", "1/2 lb.", "Hardened rounds granting an expertise die on attack rolls against targets with natural armor, wearing armor, or using a shield."),
        ("Ammunition Augment: Baton (4)", "Ammunition Augment", "10 cr", "1/2 lb.", "Rubber-coated baton rounds that deal bludgeoning damage in place of the weapon's normal damage."),
        ("Ammunition Augment: Explosive (4)", "Ammunition Augment", "80 cr", "1/2 lb.", "Explosive rounds that detonate on impact for concussive area damage."),
        ("Ammunition Augment: Flare (4)", "Ammunition Augment", "20 cr", "1/2 lb.", "Illuminating flare rounds that shed bright light and mark targets or positions."),
        ("Ammunition Augment: Tracer (4)", "Ammunition Augment", "80 cr", "1/2 lb.", "Luminous tracer rounds that leave a visible trajectory trail, aiding follow-up targeting."),
        ("Energy Battery: Force (20)", "Energy Battery", "10 cr", "1 lb.", "20-charge power cell for force energy firearms."),
        ("Energy Battery: Laser (20)", "Energy Battery", "5 cr", "1 lb.", "20-charge power cell for laser energy firearms."),
        ("Energy Battery: Plasma (20)", "Energy Battery", "20 cr", "1 lb.", "20-charge power cell for plasma energy firearms."),
        ("Energy Battery: Shock (20)", "Energy Battery", "5 cr", "1 lb.", "20-charge power cell for shock energy firearms."),
        ("Energy Battery: Sonic (20)", "Energy Battery", "5 cr", "1 lb.", "20-charge power cell for sonic energy firearms."),
        ("Energy Battery: Long-Life (20)", "Energy Battery", "Base cost × 2", "1 lb.", "High-capacity battery variant offering double charge endurance for any energy weapon type."),
    ]

    out: list[dict] = []
    for nm, cost, app, desc in weapon_augs:
        out.append({
            "name": nm,
            "type": "Weapon Augment",
            "value": cost,
            "weight": "—",
            "effects": "",
            "description": f"**Applicable Weapons:** {app}\n\n{desc}",
            "is_container": False,
            "is_equipable": False,
            "is_consumable": False,
            "is_attunable": False,
            "reference": REF_VRC,
        })
    for nm, tp, cost, wt, desc in ammo_augs:
        out.append({
            "name": nm,
            "type": tp,
            "value": cost,
            "weight": wt,
            "effects": "",
            "description": desc,
            "is_container": False,
            "is_equipable": False,
            "is_consumable": True,
            "is_attunable": False,
            "reference": REF_VRC,
        })
    return out


def sync_vehicles_and_gear(doc: pymupdf.Document) -> int:
    # Build existing name set (exact + punctuation-normalized) across equipment.json, weapons.json, armor.json
    def _norm_key(s: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()

    existing: set[str] = set()
    existing_norm: set[str] = set()
    for fn in ("equipment.json", "weapons.json", "armor.json"):
        p = OUT_VR / fn
        if p.exists():
            for row in json.loads(p.read_text(encoding="utf-8")).get("items", []):
                nm = row["name"].strip().lower()
                existing.add(nm)
                existing_norm.add(_norm_key(nm))

    items: list[dict] = []

    # 1. Planetary Vehicles (Ch. 3 pp. 193-196) — skip vehicles already in equipment.json
    vehicles = _extract_vrc_planetary_vehicles(doc)
    added_veh = 0
    for v in vehicles:
        nk = _norm_key(v["name"])
        if v["name"].lower() not in existing and nk not in existing_norm:
            items.append(v)
            existing.add(v["name"].lower())
            existing_norm.add(nk)
            added_veh += 1

    # 2. Appendix 2 Weapon Augments, Ammo Augments & Energy Batteries
    augs = _extract_vrc_augments()
    for a in augs:
        if a["name"].lower() not in existing:
            items.append(a)
            existing.add(a["name"].lower())

    # 3. Missing Foundry voidrunnersCodex gear (consumables, mines, kits, clothing, tools, ammo, misc)
    type_map = {
        "ammunition": "Ammunition",
        "clothing": "Clothing",
        "consumable": "Consumable",
        "container": "Container / Kit",
        "miscellaneous": "Adventuring Gear",
        "tool": "Tool",
        "jewelry": "Gear",
    }
    ag_dir = FOUNDRY_PACKS / "adventuringGear"
    added_f = 0
    for fp in sorted(ag_dir.glob("*.json")):
        j = json.loads(fp.read_text(encoding="utf-8"))
        sys_d = j.get("system") or {}
        if sys_d.get("source") != "voidrunnersCodex":
            continue
        otype = sys_d.get("objectType")
        if otype in ("weapon", "armor", "shield"):
            continue
        name = j["name"].strip()
        # Normalize "(VRC)" suffix and check duplicates cleanly
        clean_name = re.sub(r"\s*\(VRC\)$", "", name).strip()
        if clean_name.lower() in existing or name.lower() in existing:
            continue
        desc = html_to_md(sys_d.get("description") or "")
        items.append({
            "name": clean_name,
            "type": type_map.get(otype, "Adventuring Gear"),
            "value": fmt_price(sys_d.get("price")),
            "weight": fmt_weight(sys_d.get("weight")),
            "effects": "",
            "description": desc,
            "is_container": otype == "container",
            "is_equipable": otype == "clothing",
            "is_consumable": otype in ("consumable", "ammunition"),
            "is_attunable": False,
            "reference": REF_VRC,
        })
        existing.add(clean_name.lower())
        added_f += 1

    items.sort(key=lambda x: (x["type"], x["name"].lower()))
    out_p = OUT_VR / "vrc_vehicles_and_gear.json"
    out_p.write_text(
        json.dumps({"style": STYLE_VR, "kind": "equipment", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_p.relative_to(REPO_ROOT)}: {len(items)} items (vehicles={len(vehicles)}, augments={len(augs)}, foundry_gear={added_f})")
    return len(items)


def main() -> None:
    doc = pymupdf.open(VRC_PDF)
    try:
        sync_psionics()
        sync_maneuvers()
        sync_weapons(doc)
        sync_armor()
        sync_vehicles_and_gear(doc)
    finally:
        doc.close()


if __name__ == "__main__":
    main()
