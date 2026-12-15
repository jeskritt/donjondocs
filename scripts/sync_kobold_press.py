"""Extract Kobold Press OGL 1.0a 5e bestiaries via Open5e API (or local cache).

Produces 4 modular JSON catalogs under data/dnd5e/ tagged with distinct Source Book
references so all 5e-family systems (D&D 2014/2024, A5e, Voidrunner, UM5, Carbon,
GeneFunk) can filter and cross-mix them cleanly:
- data/dnd5e/monsters_kp_tob.json   ("Kobold Press: Tome of Beasts" — ToB 2023 preferred,
                                     repaired against ToB 2016 speed/prefix quirks, plus
                                     13 ToB 2016 exclusives)
- data/dnd5e/monsters_kp_cc.json    ("Kobold Press: Creature Codex")
- data/dnd5e/monsters_kp_tob2.json  ("Kobold Press: Tome of Beasts 2")
- data/dnd5e/monsters_kp_tob3.json  ("Kobold Press: Tome of Beasts 3")
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = REPO_ROOT / "data" / "dnd5e"
STYLE = "Dungeons & Dragons 5e"
HEADERS = {"User-Agent": "DonjonDocs-Sync/1.0"}

# Standard 5e CR -> XP table for Challenge lines.
CR_XP: dict[str, int] = {
    "0": 10,
    "1/8": 25,
    "1/4": 50,
    "1/2": 100,
    "1": 200,
    "2": 450,
    "3": 700,
    "4": 1100,
    "5": 1800,
    "6": 2300,
    "7": 2900,
    "8": 3900,
    "9": 5000,
    "10": 5900,
    "11": 7200,
    "12": 8400,
    "13": 10000,
    "14": 11500,
    "15": 13000,
    "16": 15000,
    "17": 18000,
    "18": 20000,
    "19": 22000,
    "20": 25000,
    "21": 33000,
    "22": 41000,
    "23": 50000,
    "24": 62000,
    "25": 75000,
    "26": 90000,
    "27": 105000,
    "28": 120000,
    "29": 135000,
    "30": 155000,
}

# Explicit ToB 2016 -> ToB 2023 lowercase name pairs for deduplication & speed repair.
TOB_2016_TO_2023: dict[str, str] = {
    "aboleth, nihilith": "nihileth",
    "adult rime worm": "rime worm",
    "angel, chained": "chained angel",
    "deep one hybrid priest": "deep one priest",
    "derro fetal savant": "fetal savant",
    "derro shadow antipaladin": "shadow antipaladin",
    "devilbound gnomish prince": "devilbound gnome",
    "eater of dust (yakat-shi)": "eater of dust",
    "erina scrounger": "erina",
    "fire dancer swarm": "swarm of fire dancers",
    "gbahali (postosuchus)": "gbahali",
    "ghoul, darakhul": "darakhul",
    "ghoul, imperial": "imperial ghoul",
    "ghoul, iron": "iron ghoul",
    "hraesvelgr the corpse swallower": "hraesvelgr",
    "ia'affrat": "ia\u2019affrat",
    "j'ba fofi spider": "j\u2019ba fofi spider",
    "jotun giant": "jotun",
    "kishi demon": "kishi",
    "kobold alchemist": "alchemist",
    "kobold chieftain": "chieftain",
    "kobold trapsmith": "trapsmith",
    "koralk (harvester devil)": "koralk",
    "lemurfolk greyfur": "greyfur",
    "malphas (storm crow)": "malphas",
    "manabane scarab swarm": "swarm of manabane scarabs",
    "nkosi war ostrich": "war ostrich",
    "ogre chieftain, corrupted": "corrupted chieftain",
    "prismatic beetle swarm": "swarm of prismatic beetles",
    "psoglav demon": "psoglav",
    "shadow fey duelist": "duelist",
    "shadow fey enchantress": "enchantress",
    "shadow fey forest hunter": "forest hunter",
    "shadow fey guardian": "guardian",
    "sluagh swarm": "swarm of sluaghs",
    "thursir giant": "thursir",
    "tosculi hive-queen": "tosculi hive queen",
    "urochar (strangling watcher)": "urochar",
    "vaettir": "v\u00e6ttir",
    "vine lord's tendril puppet": "tendril puppet",
    "weaving spider": "clockwork weaving spider",
    "wharfling swarm": "swarm of wharflings",
    "wolf spirit swarm": "swarm of wolf spirits",
    "wyrmling wind dragon": "wind dragon wyrmling",
}

# Restore truncated sub-entry prefixes in Open5e's tob-2023 scrape so creatures remain searchable.
TOB_2023_NAME_FIXES: dict[str, str] = {
    "alchemist": "Kobold Alchemist",
    "chieftain": "Kobold Chieftain",
    "trapsmith": "Kobold Trapsmith",
    "duelist": "Shadow Fey Duelist",
    "enchantress": "Shadow Fey Enchantress",
    "forest hunter": "Shadow Fey Forest Hunter",
    "guardian": "Shadow Fey Guardian",
    "fetal savant": "Derro Fetal Savant",
    "shadow antipaladin": "Derro Shadow Antipaladin",
    "corrupted chieftain": "Corrupted Ogre Chieftain",
    "greyfur": "Lemurfolk Greyfur",
    "tendril puppet": "Vine Lord's Tendril Puppet",
    "war ostrich": "Nkosi War Ostrich",
}

# Verified speeds for ToB-2023 entries not present in Open5e's tob-2016 dataset
# (cross-checked against Tome of Beasts PDF / Open5e walk-fly inversion pattern).
TOB_2023_SPEED_OVERRIDES: dict[str, dict[str, int | bool]] = {
    "akyishigal": {"walk": 40, "burrow": 20, "climb": 40, "fly": 40},
    "ancient cave dragon": {"walk": 40, "burrow": 40, "climb": 40},
    "camazotz": {"walk": 30, "climb": 30, "fly": 80},
    "mechuiti": {"walk": 30, "climb": 30},
    "mithral dragon wyrmling": {"walk": 30, "fly": 60},
    "planewatcher": {"walk": 30, "fly": 90},
    "qorgeth": {"walk": 50, "burrow": 50, "climb": 30},
    "queen of night and magic": {"walk": 30, "fly": 60, "hover": True},
    "queen of witches": {"walk": 40, "fly": 50, "hover": True},
    "quicksilver siege orb": {"walk": 10, "fly": 40, "hover": True},
    "river king": {"walk": 30, "swim": 60},
}

SENTINEL_EMPTY = {"", "false", "none", "null", "n/a"}


def _clean_text(text: str | None) -> str:
    if text is None:
        return ""
    s = str(text).strip()
    if s.lower() in SENTINEL_EMPTY:
        return ""
    s = (
        s.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2013", "-")
        .replace("\u2014", "—")
        .replace("\u2212", "-")
        .replace("\u00a0", " ")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )
    return s


def _clean_name(name: str) -> str:
    s = _clean_text(name)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _ability_mod(score: int) -> str:
    mod = (int(score) - 10) // 2
    return f"+{mod}" if mod >= 0 else str(mod)


def _format_speed(speed_dict: dict | None) -> str:
    if not isinstance(speed_dict, dict) or not speed_dict:
        return "30 ft."
    normalized: dict[str, int | bool] = {}
    for k, v in speed_dict.items():
        key = k.strip().lower()
        if key == "bur.":
            key = "burrow"
        normalized[key] = v

    parts: list[str] = []
    if "walk" in normalized and normalized["walk"]:
        parts.append(f"{int(normalized['walk'])} ft.")
    order = ["burrow", "climb", "fly", "swim", "lightwalking"]
    hover = bool(normalized.get("hover"))
    for k in order:
        if k in normalized and normalized[k]:
            seg = f"{k} {int(normalized[k])} ft."
            if k == "fly" and hover:
                seg += " (hover)"
            parts.append(seg)
    for k, v in sorted(normalized.items()):
        if k in {"walk", "hover"} or k in order or not v:
            continue
        if isinstance(v, (int, float)):
            parts.append(f"{k} {int(v)} ft.")
    return ", ".join(parts) if parts else "0 ft."


def _format_saves(m: dict) -> str:
    mapping = [
        ("strength_save", "Str"),
        ("dexterity_save", "Dex"),
        ("constitution_save", "Con"),
        ("intelligence_save", "Int"),
        ("wisdom_save", "Wis"),
        ("charisma_save", "Cha"),
    ]
    parts: list[str] = []
    for field, abbr in mapping:
        val = m.get(field)
        if val is not None:
            iv = int(val)
            parts.append(f"{abbr} {'+' if iv >= 0 else ''}{iv}")
    return ", ".join(parts)


def _format_skills(skills: dict | None) -> str:
    if not isinstance(skills, dict) or not skills:
        return ""
    parts: list[str] = []
    for k, v in skills.items():
        if v is None:
            continue
        label = _clean_text(k)
        if not label:
            continue
        # Title-case standard skill names while preserving multi-word skills like Sleight of Hand
        words = label.split()
        label_fmt = " ".join(w.lower() if w.lower() == "of" else w.capitalize() for w in words)
        iv = int(v)
        parts.append(f"{label_fmt} {'+' if iv >= 0 else ''}{iv}")
    return ", ".join(parts)


def _format_entry_block(entries: list[dict] | None) -> list[str]:
    out: list[str] = []
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        ename = _clean_text(e.get("name")).rstrip(".")
        edesc = _clean_text(e.get("desc"))
        if not ename and not edesc:
            continue
        paras = [p.strip() for p in re.split(r"\n{2,}", edesc) if p.strip()]
        if not paras:
            out.append(f"> ***{ename}.***")
        else:
            first = re.sub(r"\s*\n\s*", " ", paras[0])
            out.append(f"> ***{ename}.*** {first}")
            for extra in paras[1:]:
                extra_clean = re.sub(r"\s*\n\s*", " ", extra)
                out.append(">")
                out.append(f"> {extra_clean}")
        out.append(">")
    while out and out[-1] == ">":
        out.pop()
    return out


def _convert_monster(m: dict, reference: str) -> dict:
    name = _clean_name(m["name"])
    size = _clean_text(m.get("size")) or "Medium"
    mtype = _clean_text(m.get("type")).lower() or "monstrosity"
    subtype = _clean_text(m.get("subtype")).lower()
    type_full = f"{mtype} ({subtype})" if subtype else mtype
    alignment = _clean_text(m.get("alignment")).lower() or "unaligned"

    ac = int(m["armor_class"])
    armor_desc = _clean_text(m.get("armor_desc"))
    ac_str = f"{ac} ({armor_desc})" if armor_desc else str(ac)

    hp = int(m["hit_points"])
    hit_dice = _clean_text(m.get("hit_dice"))
    # Normalize spacing in hit_dice like 10d8+20 -> 10d8 + 20
    hit_dice = re.sub(r"(\d+d\d+)\s*([+-])\s*(\d+)", r"\1 \2 \3", hit_dice)
    hp_str = f"{hp} ({hit_dice})" if hit_dice else str(hp)

    speed_str = _format_speed(m.get("speed"))

    stats = [
        int(m.get("strength", 10)),
        int(m.get("dexterity", 10)),
        int(m.get("constitution", 10)),
        int(m.get("intelligence", 10)),
        int(m.get("wisdom", 10)),
        int(m.get("charisma", 10)),
    ]
    stat_row = "|" + "|".join(f"{val} ({_ability_mod(val)})" for val in stats) + "|"

    cr_raw = _clean_text(m.get("challenge_rating")) or "0"
    xp = CR_XP.get(cr_raw)
    cr_line = f"{cr_raw} ({xp:,} XP)" if xp is not None else cr_raw

    saves_str = _format_saves(m)
    skills_str = _format_skills(m.get("skills"))
    vuln_str = _clean_text(m.get("damage_vulnerabilities"))
    res_str = _clean_text(m.get("damage_resistances"))
    imm_str = _clean_text(m.get("damage_immunities"))
    cond_str = _clean_text(m.get("condition_immunities"))
    senses_str = _clean_text(m.get("senses"))
    langs_str = _clean_text(m.get("languages")) or "—"

    special = list(m.get("special_abilities") or [])
    actions = list(m.get("actions") or [])
    bonus_actions = list(m.get("bonus_actions") or [])
    reactions = list(m.get("reactions") or [])
    legendary_actions = list(m.get("legendary_actions") or [])
    legendary_desc = _clean_text(m.get("legendary_desc"))

    # Fix Open5e's Berberoka (ToB 3) quirk where Multiattack & attacks landed in special_abilities.
    if not actions and special:
        split_idx = next(
            (i for i, e in enumerate(special) if _clean_text(e.get("name")).lower() == "multiattack"),
            None,
        )
        if split_idx is not None:
            actions = special[split_idx:]
            special = special[:split_idx]

    md_lines = [
        "___",
        f"> ## {name}",
        f"> *{size} {type_full}, {alignment}*",
        "> ___",
        f"> - **Armor Class** {ac_str}",
        f"> - **Hit Points** {hp_str}",
        f"> - **Speed** {speed_str}",
        "> ___",
        "> |STR|DEX|CON|INT|WIS|CHA|",
        "> |:---:|:---:|:---:|:---:|:---:|:---:|",
        f"> {stat_row}",
        "> ___",
    ]
    if saves_str:
        md_lines.append(f"> - **Saving Throws** {saves_str}")
    if skills_str:
        md_lines.append(f"> - **Skills** {skills_str}")
    if vuln_str:
        md_lines.append(f"> - **Damage Vulnerabilities** {vuln_str}")
    if res_str:
        md_lines.append(f"> - **Damage Resistances** {res_str}")
    if imm_str:
        md_lines.append(f"> - **Damage Immunities** {imm_str}")
    if cond_str:
        md_lines.append(f"> - **Condition Immunities** {cond_str}")
    if senses_str:
        md_lines.append(f"> - **Senses** {senses_str}")
    md_lines.append(f"> - **Languages** {langs_str}")
    md_lines.append(f"> - **Challenge** {cr_line}")
    md_lines.append("> ___")

    if special:
        md_lines.extend(_format_entry_block(special))

    if actions:
        if md_lines[-1] != "> ___":
            md_lines.append(">")
        md_lines.append("> ### Actions")
        md_lines.extend(_format_entry_block(actions))

    if bonus_actions:
        if md_lines[-1] != "> ___":
            md_lines.append(">")
        md_lines.append("> ### Bonus Actions")
        md_lines.extend(_format_entry_block(bonus_actions))

    if reactions:
        if md_lines[-1] != "> ___":
            md_lines.append(">")
        md_lines.append("> ### Reactions")
        md_lines.extend(_format_entry_block(reactions))

    if legendary_actions:
        if md_lines[-1] != "> ___":
            md_lines.append(">")
        md_lines.append("> ### Legendary Actions")
        if legendary_desc:
            md_lines.append(f"> {re.sub(r'\\s*\\n\\s*', ' ', legendary_desc)}")
            md_lines.append(">")
        md_lines.extend(_format_entry_block(legendary_actions))

    stat_block_md = "\n".join(md_lines)
    desc = f"{size} {type_full}, {alignment} (CR {cr_raw}) — AC {ac_str}, HP {hp_str}, Speed {speed_str}."

    return {
        "name": name,
        "description": desc,
        "features": {
            "stat_block_only": True,
            "ally_type": "Monster",
            "cr": cr_raw,
            "legendary": bool(legendary_actions),
            "stat_block_md": stat_block_md,
        },
        "reference": reference,
    }


def _merge_tob(tob_2016: list[dict], tob_2023: list[dict]) -> list[dict]:
    """Merge ToB 2023 (preferred) with ToB 2016 speed repairs + 2016-only exclusives."""
    t16_by_key = {m["name"].strip().lower(): m for m in tob_2016}
    rev_rename = {v: k for k, v in TOB_2016_TO_2023.items()}

    merged: list[dict] = []
    covered_16: set[str] = set()

    for m23 in tob_2023:
        rec = dict(m23)
        k23 = rec["name"].strip().lower()

        # Match against ToB 2016 entry (exact or renamed) for speed repair.
        k16 = k23 if k23 in t16_by_key else rev_rename.get(k23)
        if k16 and k16 in t16_by_key:
            covered_16.add(k16)
            # Open5e's tob-2023 scraper scrambled walk/fly and stripped swim/climb/hover;
            # restore uncorrupted speeds from ToB 2016 when they diverge.
            sp16 = t16_by_key[k16].get("speed")
            if isinstance(sp16, dict) and sp16:
                rec["speed"] = dict(sp16)
        elif k23 in TOB_2023_SPEED_OVERRIDES:
            rec["speed"] = dict(TOB_2023_SPEED_OVERRIDES[k23])

        # Restore truncated sub-entry prefixes (e.g. "Alchemist" -> "Kobold Alchemist").
        if k23 in TOB_2023_NAME_FIXES:
            rec["name"] = TOB_2023_NAME_FIXES[k23]

        merged.append(rec)

    # Append ToB 2016 creatures omitted from ToB 2023.
    for m16 in tob_2016:
        k16 = m16["name"].strip().lower()
        if k16 not in covered_16:
            merged.append(dict(m16))

    return merged


def _fetch_slug(slug: str) -> list[dict]:
    url = f"https://api.open5e.com/v1/monsters/?document__slug={slug}&limit=100&format=json"
    items: list[dict] = []
    while url:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=30) as resp:
            page = json.loads(resp.read().decode("utf-8"))
        items.extend(page.get("results", []))
        url = page.get("next")
        if url:
            time.sleep(0.15)
    return items


def _load_slug(slug: str, cache_dir: Path | None) -> list[dict]:
    if cache_dir is not None:
        p = cache_dir / f"{slug}.json"
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    return _fetch_slug(slug)


def _write_catalog(path: Path, raw_items: list[dict], reference: str) -> int:
    converted: list[dict] = []
    seen: set[str] = set()
    for m in raw_items:
        item = _convert_monster(m, reference)
        key = item["name"].lower()
        if key in seen:
            continue
        seen.add(key)
        converted.append(item)
    converted.sort(key=lambda x: x["name"].lower())
    payload = {
        "style": STYLE,
        "kind": "abilities",
        "items": converted,
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(converted)


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync Kobold Press OGL 1.0a bestiaries from Open5e.")
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="Optional directory containing pre-downloaded Open5e JSON files (tob.json, tob-2023.json, cc.json, tob2.json, tob3.json).",
    )
    args = parser.parse_args()

    tob16 = _load_slug("tob", args.cache_dir)
    tob23 = _load_slug("tob-2023", args.cache_dir)
    cc = _load_slug("cc", args.cache_dir)
    tob2 = _load_slug("tob2", args.cache_dir)
    tob3 = _load_slug("tob3", args.cache_dir)

    tob_merged = _merge_tob(tob16, tob23)

    counts = {
        "monsters_kp_tob.json": _write_catalog(
            OUT_DIR / "monsters_kp_tob.json", tob_merged, "Kobold Press: Tome of Beasts"
        ),
        "monsters_kp_cc.json": _write_catalog(
            OUT_DIR / "monsters_kp_cc.json", cc, "Kobold Press: Creature Codex"
        ),
        "monsters_kp_tob2.json": _write_catalog(
            OUT_DIR / "monsters_kp_tob2.json", tob2, "Kobold Press: Tome of Beasts 2"
        ),
        "monsters_kp_tob3.json": _write_catalog(
            OUT_DIR / "monsters_kp_tob3.json", tob3, "Kobold Press: Tome of Beasts 3"
        ),
    }
    total = sum(counts.values())
    for fname, cnt in counts.items():
        print(f"Wrote {fname}: {cnt} monsters")
    print(f"Total Kobold Press OGL monsters: {total}")


if __name__ == "__main__":
    main()
