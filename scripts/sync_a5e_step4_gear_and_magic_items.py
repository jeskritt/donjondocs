"""Extract & sync Step 4 official Level Up: A5e Weapons, Vehicles, Mundane Gear & Magic Items.

Updates / produces:
- data/a5e/weapons.json                  (+14 official weapons: Pets Lariat, ZEITGEIST firearms/bayonets, TSAK weapons)
- data/a5e/vehicles_and_gear_official.json (AG 14 vehicles, Planestrider 8 webships + items, DDG 20 gear + 18 magic items, Pets Sleigh + 15 gear + ~45 magic items, TSAK 27 items, GPG 55 items, ZEITGEIST gear)
- data/a5e/magic_items_tt.json           (780 clean unique Trials & Treasures magic items, artifacts, potions & poisons — Foundry)
- data/a5e/magic_items_sott.json         (75 Secrets of the Tome magic items, artifact & 17 Legendary Tomes — PDF)
- data/a5e/magic_items_zeitgeist.json    (Adventures in ZEITGEIST Ch. 6 magic items — PDF)
"""

from __future__ import annotations

import glob
import json
import re
import sys
from pathlib import Path
import pymupdf as fitz

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from sync_a5e_foundry import FOUNDRY_PACKS, SIZE_LABELS, STYLE_A5E, html_to_md
from sync_a5e_pdfs import clean_pdf_text, extract_page_columns

PDF_BASE = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up")
OUT_A5E = REPO_ROOT / "data" / "a5e"

_RARITY_LABELS = {
    "mundane": "Mundane",
    "common": "Common",
    "uncommon": "Uncommon",
    "rare": "Rare",
    "veryrare": "Very Rare",
    "very rare": "Very Rare",
    "legendary": "Legendary",
    "artifact": "Artifact",
    "varies": "Varies",
}

_OBJTYPE_MAP = {
    "weapon": "Magic Weapon",
    "armor": "Magic Armor",
    "shield": "Magic Shield",
    "helm": "Magic Armor",
    "consumable": "Consumable",
    "container": "Container",
    "jewelry": "Wondrous Item",
    "clothing": "Wondrous Item",
    "tool": "Tool",
    "ammunition": "Ammunition",
    "miscellaneous": "Wondrous Item",
    "": "Wondrous Item",
}


def _fmt_price(price_d) -> str:
    if isinstance(price_d, dict):
        sp = (price_d.get("special") or "").strip()
        val = price_d.get("value")
        denom = (price_d.get("denomination") or "gp").strip()
        if val:
            try:
                fval = float(val)
                val_s = f"{int(fval):,}" if fval == int(fval) else f"{fval:g}"
            except (ValueError, TypeError):
                val_s = str(val)
            return f"{val_s} {denom}"
        return sp or "—"
    return str(price_d or "—")


def _fmt_weight(w) -> str:
    if w in (None, "", 0, "0"):
        return "—"
    try:
        fw = float(w)
        if fw == 0:
            return "—"
        ws = str(int(fw)) if fw == int(fw) else f"{fw:g}"
        return f"{ws} lb." if fw == 1 else f"{ws} lbs."
    except (ValueError, TypeError):
        return str(w)


def _format_foundry_gear_item(d: dict, ref_book: str) -> dict:
    name = d["name"].strip()
    sys_d = d.get("system") or {}
    obj_t = str(sys_d.get("objectType") or "").strip().lower()
    raw_rar = str(sys_d.get("rarity") or "mundane").strip().lower()
    rar_lbl = _RARITY_LABELS.get(raw_rar, raw_rar.title())
    attune = bool(sys_d.get("requiresAttunement", False))
    price_s = _fmt_price(sys_d.get("price"))
    weight_s = _fmt_weight(sys_d.get("weight"))

    is_magic = raw_rar != "mundane"
    if raw_rar == "artifact":
        cat_type = "Artifact"
    elif is_magic:
        sub = _OBJTYPE_MAP.get(obj_t, "Wondrous Item")
        cat_type = f"Magic Item — {sub}" if not sub.startswith("Magic ") else sub
    else:
        cat_type = {
            "consumable": "Consumable",
            "container": "Container",
            "tool": "Tool",
            "ammunition": "Ammunition",
            "weapon": "Gear / Weapon",
            "shield": "Shield",
            "armor": "Armor",
        }.get(obj_t, "Adventuring Gear")

    desc_md = html_to_md(sys_d.get("description") or "")
    meta_bits = []
    if is_magic:
        meta_bits.append(f"**Rarity:** {rar_lbl}")
    if attune:
        meta_bits.append("**Attunement:** Required")
    if price_s and price_s != "—":
        meta_bits.append(f"**Cost:** {price_s}")
    header = " · ".join(meta_bits)
    full_desc = f"{header}\n\n{desc_md}".strip() if header else desc_md

    return {
        "name": name,
        "type": cat_type,
        "value": price_s,
        "weight": weight_s,
        "effects": "",
        "description": full_desc,
        "is_container": obj_t == "container",
        "is_equipable": obj_t in {"weapon", "armor", "shield", "helm", "clothing", "jewelry"},
        "is_consumable": obj_t in {"consumable", "ammunition"},
        "is_attunable": attune,
        "reference": ref_book,
    }


def _make_vehicle_item(
    name: str,
    size: str,
    ac: str,
    hp: str,
    speed: str,
    crew: str,
    cost: str,
    supply: str,
    weight: str,
    special: str,
    desc: str,
    ref_book: str,
) -> dict:
    sb_lines = [
        f"> ## {name}",
        f"> *{size} Vehicle*",
        "> ___",
        f"> - **Armor Class** {ac}",
        f"> - **Hit Points** {hp}",
        f"> - **Speed** {speed}",
        f"> - **Crew** {crew}",
    ]
    if supply and supply != "—":
        sb_lines.append(f"> - **Supply** {supply}")
    if cost and cost != "—":
        sb_lines.append(f"> - **Cost** {cost}")
    if special:
        sb_lines.append(f"> - **Special** {special}")
    sb_lines.append("> ___")
    if desc:
        for para in desc.split("\n\n"):
            p = para.strip()
            if p:
                sb_lines.append(f"> {p}")
                sb_lines.append(">")
        while sb_lines and sb_lines[-1] == ">":
            sb_lines.pop()

    summary = f"{size} Vehicle — AC {ac}, HP {hp}, Speed {speed}, Crew {crew}." + (f" {special}." if special else "")
    full_desc = f"{summary}\n\n{desc}".strip() if desc else summary
    return {
        "name": name,
        "type": "Vehicle",
        "value": cost or "—",
        "weight": weight or "—",
        "effects": {
            "ally_type": "Vehicle",
            "stat_block_md": "\n".join(sb_lines),
        },
        "description": full_desc,
        "is_container": False,
        "is_equipable": False,
        "is_consumable": False,
        "is_attunable": False,
        "reference": ref_book,
    }


def _reflow_item_prose(lines: list[str]) -> str:
    if not lines:
        return ""
    paras: list[str] = []
    buf: list[str] = []

    def _flush() -> None:
        if buf:
            txt = " ".join(buf)
            txt = re.sub(r"([a-z])-\s+([a-z])", r"\1\2", txt)
            txt = re.sub(r"\s{2,}", " ", txt).strip()
            if txt:
                paras.append(txt)
            buf.clear()

    para_start = re.compile(
        r"^(?:Crafting Components:|Variant:|Spells$|Powers$|Rite:|•|[-–]\s|"
        r"\d+:\s|[A-Z][A-Z0-9'’ \-]{3,40}$|"
        r"TABLE:|Table:|"
        r"[A-Z][A-Za-z'’ \-]{1,35}\.\s+[A-Z])"
    )
    for ln in lines:
        s = ln.strip()
        if not s:
            _flush()
            continue
        if para_start.match(s) and buf:
            _flush()
        buf.append(s)
        if re.match(r"^(?:Spells|Powers|[A-Z][A-Z0-9'’ \-]{3,40})$", s):
            _flush()
    _flush()
    return "\n\n".join(paras)


# ---------------------------------------------------------------------------
# 1. Weapons (update data/a5e/weapons.json with official new weapons)
# ---------------------------------------------------------------------------


def sync_weapons() -> int:
    w_path = OUT_A5E / "weapons.json"
    payload = json.loads(w_path.read_text(encoding="utf-8"))
    # Keep original AG weapons cleanly and append/replace expansion weapons idempotently
    base_weapons = [x for x in payload["items"] if x.get("reference") == "A5e AG"]

    new_weapons = [
        # Pets & Sidekicks Rare Weapon (p. 62)
        {
            "name": "Lariat",
            "type": "Rare Melee",
            "value": "1 gp",
            "range": "20 ft.",
            "damage": "None",
            "damage_type": "special",
            "weight": "10 lbs.",
            "notes": "Finesse, reach (20), trip",
            "description": (
                "This sturdy length of rope with a loop at the end is typically used to snare and guide herd animals from horseback. "
                "Make a melee weapon attack against a creature within 30 feet. On a hit, the creature must make a Dexterity saving throw "
                "against your maneuver DC or be grappled (escape DC equals your maneuver DC; one creature at a time). "
                "While grappled, as a bonus action you can make a contested Strength check (using your mount's Strength if mounted) to move or pull the creature."
            ),
            "reference": "A5e Pets & Sidekicks",
        },
        # Adventures in ZEITGEIST Common & Advanced Firearms + Bayonets (p. 87)
        {
            "name": "Pistol",
            "type": "Common Firearm (Ranged)",
            "value": "75 gp",
            "range": "20/60 ft.",
            "damage": "1d10",
            "damage_type": "piercing",
            "weight": "3 lbs.",
            "notes": "Ammunition (range 20/60), muzzle-loading",
            "description": "A muzzle-loaded one-handed firearm with a firegem percussion cap firing lead ball ammunition.",
            "reference": "A5e ZEITGEIST",
        },
        {
            "name": "Carbine",
            "type": "Common Firearm (Ranged)",
            "value": "75 gp",
            "range": "50/150 ft.",
            "damage": "1d12",
            "damage_type": "piercing",
            "weight": "5 lbs.",
            "notes": "Ammunition (range 50/150), muzzle-loading, two-handed",
            "description": "Like a pistol, but with a stock and barrel totaling three to four feet in length.",
            "reference": "A5e ZEITGEIST",
        },
        {
            "name": "Musket",
            "type": "Common Firearm (Ranged)",
            "value": "90 gp",
            "range": "60/180 ft.",
            "damage": "2d8",
            "damage_type": "piercing",
            "weight": "10 lbs.",
            "notes": "Ammunition (range 60/180), heavy, muzzle-loading, two-handed",
            "description": "An extended-barrel smoothbore firearm over five and a half feet long for long-range accuracy.",
            "reference": "A5e ZEITGEIST",
        },
        {
            "name": "Shotgun",
            "type": "Common Firearm (Ranged)",
            "value": "75 gp",
            "range": "30/90 ft.",
            "damage": "1d10",
            "damage_type": "piercing",
            "weight": "6 lbs.",
            "notes": "Ammunition (range 30/90), muzzle-loading, two-handed, scatter",
            "description": "A smoothbore firearm firing pellets that spread out in a roughly 5-foot radius at range.",
            "reference": "A5e ZEITGEIST",
        },
        {
            "name": "Arcane Fusil, Fire",
            "type": "Advanced Firearm (Ranged)",
            "value": "300 gp",
            "range": "20/60 ft.",
            "damage": "1",
            "damage_type": "fire",
            "weight": "3 lbs.",
            "notes": "Trigger charge (range 20/60), burn",
            "description": "A planarite-lined pistol (lantern blaster) channeling elemental fire energy.",
            "reference": "A5e ZEITGEIST",
        },
        {
            "name": "Arcane Fusil, Lightning",
            "type": "Advanced Firearm (Ranged)",
            "value": "300 gp",
            "range": "20/60 ft.",
            "damage": "1d8",
            "damage_type": "lightning",
            "weight": "3 lbs.",
            "notes": "Trigger charge (range 20/60), shock",
            "description": "A planarite-lined pistol (lantern blaster) firing bolts of elemental lightning.",
            "reference": "A5e ZEITGEIST",
        },
        {
            "name": "Grenade",
            "type": "Advanced Firearm (Thrown)",
            "value": "50 gp",
            "range": "20/60 ft.",
            "damage": "3d6",
            "damage_type": "bludgeoning",
            "weight": "1 lb.",
            "notes": "Thrown (range 20/60), inaccurate, consumable",
            "description": "Hand-thrown dodecahedral firedust explosive with firegem percussion caps. Does not add ability score modifier to damage; destroyed after use.",
            "reference": "A5e ZEITGEIST",
        },
        {
            "name": "Target Pistol",
            "type": "Advanced Firearm (Ranged)",
            "value": "300 gp",
            "range": "40/160 ft.",
            "damage": "1d10",
            "damage_type": "piercing",
            "weight": "3 lbs.",
            "notes": "Ammunition (range 40/160), muzzle-loading, rifled",
            "description": "Precision rifled pistol firing stabilized Latimer bullets for extended range.",
            "reference": "A5e ZEITGEIST",
        },
        {
            "name": "Rifled Carbine",
            "type": "Advanced Firearm (Ranged)",
            "value": "300 gp",
            "range": "80/320 ft.",
            "damage": "1d12",
            "damage_type": "piercing",
            "weight": "5 lbs.",
            "notes": "Ammunition (range 80/320), muzzle-loading, two-handed, rifled",
            "description": "Carbine with a rifled barrel firing conical Latimer bullets for superior accuracy at range.",
            "reference": "A5e ZEITGEIST",
        },
        {
            "name": "Rifled Musket",
            "type": "Advanced Firearm (Ranged)",
            "value": "315 gp",
            "range": "100/400 ft.",
            "damage": "2d8",
            "damage_type": "piercing",
            "weight": "10 lbs.",
            "notes": "Ammunition (range 100/400), heavy, muzzle-loading, two-handed, rifled",
            "description": "Fully rifled three-and-a-half to four-foot barrel firing conical Latimer bullets.",
            "reference": "A5e ZEITGEIST",
        },
        {
            "name": "Short Bayonet",
            "type": "Simple Melee",
            "value": "5 gp",
            "range": "-",
            "damage": "1d4",
            "damage_type": "piercing",
            "weight": "2 lbs.",
            "notes": "Finesse, light",
            "description": "Affixes to a pistol so the wielder can switch between ranged and melee attacks without drawing a new weapon.",
            "reference": "A5e ZEITGEIST",
        },
        {
            "name": "Standard Bayonet",
            "type": "Simple Melee",
            "value": "10 gp",
            "range": "-",
            "damage": "1d6",
            "damage_type": "piercing",
            "weight": "3 lbs.",
            "notes": "Versatile (1d8)",
            "description": "Affixes to a carbine or shotgun so the wielder can switch between ranged and melee attacks without drawing a new weapon.",
            "reference": "A5e ZEITGEIST",
        },
        {
            "name": "Long Bayonet",
            "type": "Simple Melee",
            "value": "15 gp",
            "range": "-",
            "damage": "1d8",
            "damage_type": "piercing",
            "weight": "4 lbs.",
            "notes": "Heavy, reach, two-handed",
            "description": "Affixes to a musket so the wielder can switch between ranged and melee attacks without drawing a new weapon.",
            "reference": "A5e ZEITGEIST",
        },
    ]

    all_weapons = base_weapons + new_weapons
    payload["items"] = all_weapons
    w_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Updated {w_path.relative_to(REPO_ROOT)}: {len(all_weapons)} weapons (+{len(new_weapons)} official)")
    return len(all_weapons)


# ---------------------------------------------------------------------------
# 2. Generic PDF A5e Magic Item Extractor (SotT Ch. 5, Pets Ch. 4, ZEITGEIST Ch. 6)
# ---------------------------------------------------------------------------

_MAGIC_TYPE_RE = re.compile(
    r"^(?:Wondrous\s+item|Weapon|Armor|Shield|Potion|Ring|Rod|Staff|Wand|Scroll|Ammunition|Poison|Vehicle|Spell\s+scroll)"
    r"(?:\s*\([^)]*\))?(?:\s*[,;]\s*|\s+\(?)(?:common|uncommon|rare|very\s+rare|legendary|artifact|varies)\b",
    re.I,
)


def _extract_pdf_magic_items(
    pdf_path: Path,
    start_pg: int,
    end_pg: int,
    ref_book: str,
    *,
    running_header_re: re.Pattern | None = None,
    toc_names: list[str] | None = None,
) -> list[dict]:
    doc = fitz.open(pdf_path)
    lines: list[str] = []
    for pno in range(start_pg, min(end_pg, len(doc)) + 1):
        for ln in extract_page_columns(doc[pno - 1]):
            s = re.sub(r"[\x00-\x1f]+", " ", clean_pdf_text(ln)).strip()
            s = re.sub(r"\s{2,}", " ", s)
            if not s:
                continue
            if running_header_re and running_header_re.match(s):
                continue
            lines.append(s)
    doc.close()

    toc_set = {re.sub(r"\s+", " ", t).strip().lower() for t in (toc_names or [])}

    # Find every item by its "<Type>, <rarity>..." line
    starts: list[tuple[int, str, int]] = []  # (title_start_idx, name, meta_start_idx)
    n = len(lines)
    for i, ln in enumerate(lines):
        if not _MAGIC_TYPE_RE.match(ln) or i == 0:
            continue
        title_idx = i - 1
        name = lines[title_idx].strip()
        # Reject false-positive mid-prose matches where the preceding line is a sentence ending in '.' or starts lowercase
        if not name or name[0].islower() or name.endswith(".") or len(name) > 75:
            continue
        # Handle 2-line wrapped magic item titles (e.g., "Bag of Other\nPeople's Holding")
        if title_idx > 0:
            prev = lines[title_idx - 1].strip()
            cand = f"{prev} {name}"
            if (
                cand.lower() in toc_set
                or (
                    len(prev) <= 38
                    and len(name) <= 38
                    and not prev.endswith((".", "!", "?", "”", ")"))
                    and prev[0].isupper()
                    and not prev.startswith(("Crafting Components:", "TABLE:", "Table:", "Variant:", "Rite:", "•", "-"))
                    and not _MAGIC_TYPE_RE.match(prev)
                    and prev not in {"Artifact", "Legendary Tomes", "Magic Items", "Powers", "Spells"}
                    and (not starts or starts[-1][2] < title_idx - 1)
                )
            ):
                # Only combine if prev isn't obviously the last line of the previous item's body
                if cand.lower() in toc_set or (len(prev.split()) <= 5 and all(w[0].isupper() or w.lower() in {"of", "the", "and", "in", "a", "an", "for", "to", "with", "on", "or"} for w in prev.split() if w)):
                    title_idx = title_idx - 1
                    name = cand
        starts.append((title_idx, re.sub(r"\s+", " ", name).strip(), i))

    items: list[dict] = []
    for idx_s, (t_idx, name, m_idx) in enumerate(starts):
        end_idx = starts[idx_s + 1][0] if idx_s + 1 < len(starts) else n
        # Collect wrapped type/rarity/cost line(s) until closing ')' or end of first line
        meta_parts = [lines[m_idx]]
        body_i = m_idx + 1
        if "(" in lines[m_idx] and ")" not in lines[m_idx] and body_i < end_idx:
            meta_parts.append(lines[body_i])
            body_i += 1
        meta_line = re.sub(r"\s+", " ", " ".join(meta_parts)).strip()
        meta_line = re.sub(r"([a-z])-\s+([a-z])", r"\1\2", meta_line)

        # Trim trailing chapter/section headers like "Artifact", "Legendary Tomes", "Training and Mastery"
        body_slice = list(lines[body_i:end_idx])
        stop_idx = len(body_slice)
        for k, bl in enumerate(body_slice):
            if bl in {"Artifact", "Legendary Tomes", "Training and Mastery", "The Rites of Rulership", "Prestige Classes", "Appendix A: Conditions"}:
                stop_idx = k
                break
        body_slice = body_slice[:stop_idx]

        # Parse category, rarity, attunement, cost
        low_meta = meta_line.lower()
        is_attune = "requires attunement" in low_meta
        m_cost = re.search(r"cost\s+([0-9,]+\s*(?:gp|sp|cp|pp)|varies|priceless)", low_meta)
        cost_s = m_cost.group(1).strip() if m_cost else "—"
        if cost_s in {"varies", "priceless"}:
            cost_s = cost_s.title()

        m_cat = re.match(
            r"^([^,;]+?)(?:\s*[,;]\s*|\s+\(?)(common|uncommon|rare|very\s+rare|legendary|artifact|varies)\b",
            meta_line,
            re.I,
        )
        raw_cat = m_cat.group(1).strip() if m_cat else "Wondrous item"
        raw_rar = m_cat.group(2).strip().lower() if m_cat else "rare"
        rar_lbl = _RARITY_LABELS.get(raw_rar, raw_rar.title())

        if raw_rar == "artifact":
            cat_type = "Artifact"
        elif "(tome)" in raw_cat.lower():
            cat_type = "Magic Item — Tome"
        elif raw_cat.lower().startswith("weapon"):
            cat_type = "Magic Weapon"
        elif raw_cat.lower().startswith("armor"):
            cat_type = "Magic Armor"
        elif raw_cat.lower().startswith("shield"):
            cat_type = "Magic Shield"
        elif raw_cat.lower().startswith(("potion", "scroll", "poison")):
            cat_type = "Magic Item — Consumable"
        elif raw_cat.lower().startswith("ring"):
            cat_type = "Magic Item — Ring"
        elif raw_cat.lower().startswith(("rod", "staff", "wand")):
            cat_type = f"Magic Item — {raw_cat.split('(')[0].strip().title()}"
        else:
            cat_type = "Magic Item — Wondrous Item"

        body_md = _reflow_item_prose(body_slice)
        full_desc = f"*{meta_line}*\n\n{body_md}".strip()

        items.append({
            "name": name,
            "type": cat_type,
            "value": cost_s,
            "weight": "—",
            "effects": "",
            "description": full_desc,
            "is_container": "bag of" in name.lower() or "pouch" in name.lower() or "quiver" in name.lower(),
            "is_equipable": any(k in raw_cat.lower() for k in ("weapon", "armor", "shield", "ring", "wondrous")),
            "is_consumable": any(k in raw_cat.lower() for k in ("potion", "scroll", "poison", "ammunition")),
            "is_attunable": is_attune,
            "reference": ref_book,
        })
    return items


# ---------------------------------------------------------------------------
# 3. Trials & Treasures (Foundry — 780 clean unique items)
# ---------------------------------------------------------------------------


def sync_trials_and_treasures() -> int:
    tt_raw = []
    for f in sorted(glob.glob(str(FOUNDRY_PACKS / "adventuringGear" / "**" / "*.json"), recursive=True)):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        if (d.get("system") or {}).get("source") == "trialsAndTreasures":
            tt_raw.append(d)

    all_names = {x["name"] for x in tt_raw}
    items: list[dict] = []
    seen: set[str] = set()
    for d in tt_raw:
        nm = d["name"].strip()
        # Filter Foundry-exploded generic +1/+2/+3 mundane weapon/armor/shield clones
        if re.search(r"\s\+[123]$", nm) and not nm.startswith((
            "Weapon", "Armor", "Shield", "Ammunition", "Wand of the War Mage",
            "Rod of the Pact Keeper", "Amulet of the Devout", "Arcane Grimoire",
            "Moon Sickle", "Rhythm-Maker",
        )):
            continue
        # Filter (Heavy)/(Light)/(Medium)/(Tower) shield clones when base exists
        m_sh = re.match(r"^(.+)\s+\((?:Heavy|Light|Medium|Tower)\)$", nm)
        if m_sh and m_sh.group(1) in all_names:
            continue
        k = nm.lower()
        if k in seen:
            continue
        seen.add(k)
        items.append(_format_foundry_gear_item(d, "A5e T&T"))

    items.sort(key=lambda x: x["name"].lower())
    out_p = OUT_A5E / "magic_items_tt.json"
    out_p.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "equipment", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_p.relative_to(REPO_ROOT)}: {len(items)} Trials & Treasures items")
    return len(items)


# ---------------------------------------------------------------------------
# 4. Vehicles, Mundane Gear & Expansion Magic Items
# ---------------------------------------------------------------------------


def sync_vehicles_and_expansion_gear() -> int:
    items: list[dict] = []

    # 4a. Adventurer's Guide 14 Vehicles from Foundry
    for f in sorted(glob.glob(str(FOUNDRY_PACKS / "vehicles" / "**" / "*.json"), recursive=True)):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        sys_d = d.get("system") or {}
        if sys_d.get("source") != "adventurersGuide":
            continue
        name = d["name"].strip()
        sz_code = (sys_d.get("traits") or {}).get("size") or "lg"
        size = SIZE_LABELS.get(sz_code, sz_code.title())
        ac = str(((sys_d.get("attributes") or {}).get("ac") or {}).get("baseFormula") or "12")
        hp_d = (sys_d.get("attributes") or {}).get("hp") or {}
        hp = str(hp_d.get("baseMax") or hp_d.get("value") or 30)
        mov = (sys_d.get("attributes") or {}).get("movement") or {}
        walk = (mov.get("walk") or {}).get("distance") or 0
        journey = (mov.get("journey") or {}).get("distance") or 0
        speed_parts = []
        if walk:
            speed_parts.append(f"{walk} ft.")
        if journey:
            speed_parts.append(f"{journey} mph")
        speed = " / ".join(speed_parts) or "Drawn"
        crew = str((sys_d.get("crew") or {}).get("max") or 1)
        cost = _fmt_price((sys_d.get("details") or {}).get("cost"))
        cap = (sys_d.get("capacity") or {}).get("carry")
        supply = str(sys_d.get("supply") or "—")
        terrain = str((sys_d.get("details") or {}).get("terrain") or "").title()
        props = ", ".join(p.title() for p in ((sys_d.get("details") or {}).get("specialProperties") or []) if p)
        special = "; ".join(x for x in (f"Terrain: {terrain}" if terrain else "", props) if x)
        desc = f"Cargo capacity: {cap} lbs." if cap else ""
        items.append(_make_vehicle_item(name, size, ac, hp, speed, crew, cost, supply, _fmt_weight(sys_d.get("weight")), special, desc, "A5e AG"))

    # 4b. Planestrider's Journal: 8 Planar Vehicles / Webships (Table p. 54) + Planar Items
    ps_vehicles = [
        ("Bootlegger", "Gargantuan", "15", "300", "60 ft. / 6 mph", "15", "180,000 gp", "400", "Alchemy-Fueled, Armed (cannon ×2, ballista ×2), Planar, Three-Dimensional", "Alchemy-fueled planar vessel with an on-board alchemy lab capable of combusting potions to navigate between planes."),
        ("Cypsella", "Large", "15", "20", "100 ft. / 10 mph", "1", "48,000 gp", "20", "Planar, Supply-Fueled, Three-Dimensional", "Fast personal planar skiff fueled by Supply and capable of three-dimensional flight."),
        ("Fatenaught", "Titanic", "18", "700", "70 ft. / 7 mph", "30", "Priceless", "800", "Armed (cannon ×8, fateshot ×4, webber), Planar, Three-Dimensional", "Legendary Titanic webship armed with eight cannons, four fateshots, and a webber."),
        ("Intrepid", "Huge", "15", "60", "50 ft. / 5 mph", "1", "90,000 gp", "80", "Inspiring, Planar, Three-Dimensional", "Nimble planar explorer vessel renowned for inspiring its crew across the Astral Seas."),
        ("Lapidary", "Huge", "16", "140", "60 ft. / 6 mph", "1", "30,000 gp", "100", "Gem-Fueled, Planar, Reflective, Three-Dimensional", "Crystalline gem-fueled planar craft with a reflective hull."),
        ("Shadowspinneret", "Huge", "17", "100", "70 ft. / 7 mph", "1", "138,000 gp", "20", "Armed (fateshot, webber), Planar, Three-Dimensional", "Stealthy planar webship outfitted with a fateshot and webber."),
        ("Valhai Longship", "Gargantuan", "17", "400", "50 ft. / 5 mph", "20", "120,000 gp", "400", "Planar", "Planar longship that catches planar gusts through its crew's exertion."),
        ("Webjammer", "Gargantuan", "16", "500", "60 ft. / 6 mph", "20", "242,000 gp", "200", "Armed (cannon ×6, fateshot ×2), Planar, Three-Dimensional", "Iconic planefaring webship propelled across ethereal currents between realms."),
    ]
    for nm, sz, ac, hp, spd, crew, cost, sup, spec, desc in ps_vehicles:
        items.append(_make_vehicle_item(nm, sz, ac, hp, spd, crew, cost, sup, "—", spec, desc, "A5e Planestrider"))

    # Also extract Planestrider's Journal magic items (using generic PDF magic item scanner across the book!)
    ps_magic = _extract_pdf_magic_items(
        PDF_BASE / "LU_Planestriders_Journal_1.0.pdf",
        56,
        252,
        "A5e Planestrider",
        running_header_re=re.compile(r"^(?:Planestrider['’]s Journal|Chapter \d+.*)$"),
    )
    items.extend(ps_magic)

    # 4c. Dungeon Delver's Guide: 20 Ch. 1 Dungeon Gear (Table p. 49) + 18 Foundry DDG Magic Items
    ddg_gear = [
        ("Air Bladder", "Adventuring Gear", "8 sp", "1 lb.", False, "Inflated bladder holding enough air to breathe underwater for 1 minute (10 rounds)."),
        ("Alchemical Corrosive Oil", "Consumable", "2,000 gp", "—", True, "A weapon coated with this pungent green liquid deals an additional 2d6 acid damage."),
        ("Alchemical Frigid Oil", "Consumable", "500 gp", "—", True, "A weapon smeared with this bluish-white paste deals an additional 1d6 cold damage."),
        ("Alchemical Glaring Oil", "Consumable", "2,200 gp", "—", True, "Portable sunlight: sheds bright light 20 ft. and dim light 20 ft.; coated weapon deals an additional 2d6 radiant damage."),
        ("Alchemical Lifebane Oil", "Consumable", "600 gp", "—", True, "A weapon coated with this viscous black liquid deals an additional 1d8 necrotic damage."),
        ("Alchemical Scorching Oil", "Consumable", "500 gp", "—", True, "Ignites on air exposure; coated weapon deals an additional 1d6 fire damage and sheds bright light 10 ft. / dim light 20 ft."),
        ("Alchemical Shocking Oil", "Consumable", "400 gp", "—", True, "A weapon coated with this vibrant yellow oil deals an additional 1d4 lightning damage and sheds dim light 20 ft."),
        ("Ascender/Descender", "Adventuring Gear", "50 gp", "3 lbs.", False, "Set of mechanical rope climbing (ascender) and rappelling (descender) devices granting an expertise die on Athletics checks to move in the corresponding direction."),
        ("Boat, Collapsible", "Adventuring Gear", "100 gp", "50 lbs.", False, "Two-person collapsible kayak/canoe holding up to 500 lbs. without sinking; folds to be carried by a single humanoid."),
        ("Cave Tent", "Adventuring Gear", "1 gp", "10 lbs.", False, "Compact, durable shelter pitched without stakes for underground and rocky dungeon campsites."),
        ("Luminescent Compass", "Adventuring Gear", "65 gp", "1/2 lb.", False, "Glowing subterranean compass readable in total darkness."),
        ("Pole (10-foot), Collapsible", "Adventuring Gear", "1 gp", "7 lbs.", False, "Sectional 10-foot probing pole that collapses for compact stowage."),
        ("Rope Ladder, Basic", "Adventuring Gear", "2 gp", "6 lbs.", False, "Flexible rope ladder for descending shafts and dungeon ledges."),
        ("Rope Ladder, Heavy-Duty", "Adventuring Gear", "30 gp", "6 lbs.", False, "Reinforced heavy-duty rope ladder rated for armored adventurers and heavy cargo."),
        ("Snorkel", "Adventuring Gear", "3 sp", "—", False, "Breathing tube allowing a creature to breathe air while submerged just below the water's surface."),
        ("Spore Netting", "Adventuring Gear", "4 gp", "1/2 lb.", False, "Fine giant-spider-silk netting that keeps out toxic fungus spores as well as biting insects."),
        ("Spring Holster", "Adventuring Gear", "4 gp", "1/2 lb.", False, "Bracer holster allowing you to draw a very small concealed weapon (dagger, shuriken, derringer) from your sleeve as a reaction."),
        ("Underwater Lantern", "Adventuring Gear", "15 gp", "1 lb.", False, "Sealable glass lantern housing bioluminescent fungus; sheds bright light 5 ft. and dim light 10 ft. indefinitely if tended every 7 days."),
        ("Underwater Lantern, Alchemical", "Adventuring Gear", "30 gp", "1 lb.", False, "Alchemical underwater lantern burning for 1 hour (bright light 10 ft., dim light 20 ft.); refuelable for 25 gp."),
        ("Wand Bracer", "Adventuring Gear", "5 gp", "1/2 lb.", False, "Leather bracer with five channels sized to hold wands or similar slender implements for quick access."),
    ]
    for nm, tp, val, wt, cons, desc in ddg_gear:
        items.append({
            "name": nm,
            "type": tp,
            "value": val,
            "weight": wt,
            "effects": "",
            "description": desc,
            "is_container": False,
            "is_equipable": tp == "Adventuring Gear" and any(k in nm.lower() for k in ("holster", "bracer")),
            "is_consumable": cons,
            "is_attunable": False,
            "reference": "A5e DDG",
        })

    # Add Foundry DDG Magic Items (18) + TSAK (27) + GPG (55)
    for f in sorted(glob.glob(str(FOUNDRY_PACKS / "adventuringGear" / "**" / "*.json"), recursive=True)):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        src = (d.get("system") or {}).get("source") or ""
        if src == "dungeonDelversGuide":
            items.append(_format_foundry_gear_item(d, "A5e DDG"))
        elif src == "toSaveAKingdom":
            items.append(_format_foundry_gear_item(d, "A5e To Save A Kingdom"))
        elif src.startswith("gpg"):
            items.append(_format_foundry_gear_item(d, "A5e GPG"))

    # 4d. Pets & Sidekicks: Sleigh Vehicle + Scythe Blades + 14 Companion Gear + ~45 Magic Items
    items.append(
        _make_vehicle_item(
            "Sleigh", "Huge", "12", "70", "Drawn", "1", "85 gp", "60", "1,200 lbs.", "Drawn",
            "Vehicles equipped with skis for use on snow and ice (cannot be used on other terrain). Hauls cargo or passengers.",
            "A5e Pets & Sidekicks",
        )
    )
    pets_gear = [
        ("Blinkers", "Companion Gear", "1 gp", "2 lbs.", False, "Limits a mount's sight (disadvantage on sight Perception) while granting horses an expertise die on checks to avoid being frightened or rattled."),
        ("Natural Weapon Enhancer", "Companion Gear", "5 gp", "3 lbs.", False, "Sized blades/spikes/horseshoes that increase the damage dice of one of a creature's natural attacks by one step (d12 → 2d6)."),
        ("Pack Harness (Huge)", "Companion Gear", "8 gp", "20 lbs.", False, "Distributes load comfortably across a Huge beast of burden (-10% perceived weight); holds up to 14 saddlebags (cannot carry a rider)."),
        ("Pack Harness (Large)", "Companion Gear", "4 gp", "12 lbs.", False, "Distributes load comfortably across a Large beast of burden (-10% perceived weight); holds up to 8 saddlebags (cannot carry a rider)."),
        ("Pack Harness (Medium)", "Companion Gear", "3 gp", "8 lbs.", False, "Distributes load comfortably across a Medium beast of burden (-10% perceived weight); holds up to 5 saddlebags (cannot carry a rider)."),
        ("Saddle, Aerial", "Companion Gear", "25 gp", "40 lbs.", False, "Flying mount saddle allowing the rider to strap in/out as an action for advantage against falling or being knocked out of the saddle; holds 2 scabbards/quivers + 2 saddlebags."),
        ("Saddle, Competition", "Companion Gear", "35 gp", "10 lbs.", False, "Streamlined racing saddle granting an expertise die on riding Animal Handling and Athletics checks (disadvantage to avoid dismounting; 1 fatigue/hour on long rides)."),
        ("Saddle, Courier", "Companion Gear", "20 gp", "50 lbs.", False, "Comfortable travel saddle granting rider and mount an expertise die on checks to avoid travel fatigue; quick-detach connectors for up to 4 saddlebags."),
        ("Saddle, Military", "Companion Gear", "40 gp", "40 lbs.", False, "Extra-sturdy stirrups granting an expertise die on checks or saves to remain in the saddle; holds 2 scabbards/quivers + 2 saddlebags."),
        ("Saddlebag", "Container", "2 gp", "4 lbs.", False, "Carries 30 lbs. (1 cu. ft.) of gear; mounts can typically carry up to 2 saddlebags with a rider."),
        ("Saddle Quiver", "Container", "4 gp", "3 lbs.", False, "Saddle-mounted quiver holding up to 50 arrows with easy rider access."),
        ("Saddle Scabbard", "Companion Gear", "5 gp", "1 lb.", False, "Saddle-mounted scabbard allowing quick weapon draw (holds non-two-handed weapons unless sized Large+)."),
        ("Signal Whistle", "Companion Gear", "2 sp", "—", False, "Audible clearly up to 300 ft. (or 1 mile to passive Perception 10+); can be held in mouth as a bonus action."),
        ("Training Treats (Package)", "Consumable", "5 gp", "1/2 lb.", True, "Species-specific dried snacks granting an expertise die on Animal Handling checks during one training session."),
        ("Scythe Blades (Vehicular Feature)", "Vehicle Upgrade", "—", "—", False, "Wheel-mounted blades for a cart or chariot: creatures within 5 feet of its moving path must succeed on a DC 15 Dexterity save or take 3d6 slashing damage."),
    ]
    for nm, tp, val, wt, cons, desc in pets_gear:
        items.append({
            "name": nm,
            "type": tp,
            "value": val,
            "weight": wt,
            "effects": "",
            "description": desc,
            "is_container": tp == "Container",
            "is_equipable": False,
            "is_consumable": cons,
            "is_attunable": False,
            "reference": "A5e Pets & Sidekicks",
        })

    # Extract Pets & Sidekicks Ch. 4 Magic Items (pp. 63-75)
    pets_doc = fitz.open(PDF_BASE / "Lvl-Up_PetsSidekicks-Digital-08012025.pdf")
    pets_toc_names = [clean_pdf_text(t).strip() for l, t, pg in pets_doc.get_toc() if 63 <= pg <= 75 and l == 3]
    pets_doc.close()
    pets_magic = _extract_pdf_magic_items(
        PDF_BASE / "Lvl-Up_PetsSidekicks-Digital-08012025.pdf",
        63,
        75,
        "A5e Pets & Sidekicks",
        running_header_re=re.compile(r"^(?:Pets & Sidekicks|Chapter 4:.*)$"),
        toc_names=pets_toc_names,
    )
    items.extend(pets_magic)

    # 4e. ZEITGEIST Ch. 3 Civilized Gear & Ammunition
    zeit_gear = [
        ("Ammunition, Bullets and Firedust (20 shots)", "Ammunition", "1 gp", "2 lbs.", True, "Lead balls and hydrophobic firedust propellant for 20 firearm shots."),
        ("Firedust, Cask", "Consumable", "20 gp", "20 lbs.", True, "20-pound cask of firedust. If ignited by at least 5 fire damage, explodes in a 10-foot radius dealing 7d6 damage (DC 12 Dexterity save for half)."),
        ("Pocket Watch", "Adventuring Gear", "—", "—", False, "Tells accurate time and deters the attention of minor fey (may stop, skip, or run backward near powerful fey)."),
        ("Surgeon's Kit", "Tool", "—", "—", False, "During a short or long rest, make a DC 10 Medicine check: on success, the treated ally's first spent Hit Die restores +5 HP (on failure by 5+, that Hit Die restores 0 HP)."),
    ]
    for nm, tp, val, wt, cons, desc in zeit_gear:
        items.append({
            "name": nm,
            "type": tp,
            "value": val,
            "weight": wt,
            "effects": "",
            "description": desc,
            "is_container": False,
            "is_equipable": False,
            "is_consumable": cons,
            "is_attunable": False,
            "reference": "A5e ZEITGEIST",
        })

    # Exclude (name, reference) pairs already seeded in data/a5e/equipment.json
    # (e.g., the 14 core AG vehicles already present with full malfunction stat blocks).
    existing_eq_keys: set[tuple[str, str]] = set()
    eq_path = OUT_A5E / "equipment.json"
    if eq_path.exists():
        eq_data = json.loads(eq_path.read_text(encoding="utf-8"))
        for row in eq_data.get("items", []):
            existing_eq_keys.add(
                ((row.get("name") or "").strip().lower(), (row.get("reference") or "").strip().lower())
            )

    # Deduplicate by (name, reference) — always preserve structured Vehicle stat-block entries!
    dedup: dict[tuple[str, str], dict] = {}
    for it in items:
        if (it["name"].strip().lower(), it["reference"].strip().lower()) in existing_eq_keys:
            continue
        k = (it["name"].strip().lower(), it["reference"])
        prev = dedup.get(k)
        if prev is None:
            dedup[k] = it
        elif prev.get("type") == "Vehicle" and it.get("type") != "Vehicle":
            # Keep the Vehicle stat-block entry, enriching its description if needed
            if len(it.get("description") or "") > len(prev.get("description") or ""):
                prev["description"] = it["description"]
        elif it.get("type") == "Vehicle" and prev.get("type") != "Vehicle":
            dedup[k] = it
        elif len(it.get("description") or "") > len(prev.get("description") or ""):
            dedup[k] = it
    out_items = sorted(dedup.values(), key=lambda x: (x["reference"], x["name"].lower()))

    out_p = OUT_A5E / "vehicles_and_gear_official.json"
    out_p.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "equipment", "items": out_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_p.relative_to(REPO_ROOT)}: {len(out_items)} vehicles, gear & expansion magic items (Pets magic={len(pets_magic)}, Planestrider magic={len(ps_magic)})")
    return len(out_items)


# ---------------------------------------------------------------------------
# 5. Secrets of the Tome Ch. 5 Magic Items & Legendary Tomes (pp. 191-229)
# ---------------------------------------------------------------------------


def sync_sott_magic_items() -> int:
    doc = fitz.open(PDF_BASE / "Secrets_of_the_Tome.pdf")
    toc_names = [
        clean_pdf_text(t).strip()
        for l, t, pg in doc.get_toc()
        if 191 <= pg <= 229 and l == 4 and not t.startswith("_")
    ]
    doc.close()

    items = _extract_pdf_magic_items(
        PDF_BASE / "Secrets_of_the_Tome.pdf",
        192,
        229,
        "A5e SotT",
        running_header_re=re.compile(r"^(?:Secrets of the Tome|Chapter 5:.*)$"),
        toc_names=toc_names,
    )
    # Deduplicate & sort
    dedup = {x["name"].strip().lower(): x for x in items}
    out_items = sorted(dedup.values(), key=lambda x: x["name"].lower())
    out_p = OUT_A5E / "magic_items_sott.json"
    out_p.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "equipment", "items": out_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_p.relative_to(REPO_ROOT)}: {len(out_items)} Secrets of the Tome magic items (TOC lvl4={len(toc_names)})")

    ext_k = {re.sub(r"[^a-z0-9]", "", x["name"].lower()) for x in out_items}
    missing = [t for t in toc_names if re.sub(r"[^a-z0-9]", "", t.lower()) not in ext_k]
    if missing:
        print(f"  SotT Ch5 TOC missing ({len(missing)}): {missing[:15]}")
    return len(out_items)


# ---------------------------------------------------------------------------
# 6. Adventures in ZEITGEIST Ch. 6 Magic Items (pp. 203-216)
# ---------------------------------------------------------------------------


def sync_zeitgeist_magic_items() -> int:
    items = _extract_pdf_magic_items(
        PDF_BASE / "level_up_Adventures_in_Zeitgeist_a5e.pdf",
        203,
        216,
        "A5e ZEITGEIST",
        running_header_re=re.compile(r"^(?:Adventures in ZEITGEIST|A Parade of Curiosities|Chapter Six)$"),
    )
    dedup = {x["name"].strip().lower(): x for x in items}
    out_items = sorted(dedup.values(), key=lambda x: x["name"].lower())
    out_p = OUT_A5E / "magic_items_zeitgeist.json"
    out_p.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "equipment", "items": out_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_p.relative_to(REPO_ROOT)}: {len(out_items)} ZEITGEIST magic items")
    return len(out_items)


def main() -> None:
    sync_weapons()
    sync_trials_and_treasures()
    sync_vehicles_and_expansion_gear()
    sync_sott_magic_items()
    sync_zeitgeist_magic_items()


if __name__ == "__main__":
    main()
