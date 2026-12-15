"""Extract verified Level Up: A5e catalogs from FoundryVTT-Level-Up-Official JSON packs.

Produces:
- data/a5e/monsters_mm1.json         (Monstrous Menagerie I — 677 monsters, reference: "A5e MM")
- data/a5e/maneuvers_moar.json       (Manual of Adventurous Resources: Complete — 39 maneuvers + Jan 2025 Errata)
- data/a5e/spells_moar.json          (Manual of Adventurous Resources: Complete — 118 spells + Jan 2025 Errata)
- data/a5e/maneuvers_martial_artistry.json (Martial Artistry — 8 unique traditions, 123 maneuvers, deduped)
- Also exports Foundry-verified early GPG maneuvers/spells to scratch for merging with full-PDF GPG Annual 2022–2025 scan.
"""

from __future__ import annotations

import glob
import html as html_lib
import json
import math
import os
import re
from pathlib import Path

FOUNDRY_PACKS = Path(
    r"C:\Users\jeskr\.gemini\antigravity-cli\brain\9dd4a58d-1931-45ae-b31e-470aaa042c6f\scratch\foundry_a5e\packs"
)
REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_A5E = REPO_ROOT / "data" / "a5e"

STYLE_A5E = "Level Up: Advanced 5e"

SIZE_LABELS = {
    "tiny": "Tiny",
    "sm": "Small",
    "med": "Medium",
    "lg": "Large",
    "huge": "Huge",
    "grg": "Gargantuan",
    "titan": "Titanic",
}

SKILL_LABELS = {
    "acr": ("Acrobatics", "dex"),
    "ani": ("Animal Handling", "wis"),
    "arc": ("Arcana", "int"),
    "ath": ("Athletics", "str"),
    "cul": ("Culture", "int"),
    "dec": ("Deception", "cha"),
    "eng": ("Engineering", "int"),
    "his": ("History", "int"),
    "ins": ("Insight", "wis"),
    "itm": ("Intimidation", "cha"),
    "inv": ("Investigation", "int"),
    "med": ("Medicine", "wis"),
    "nat": ("Nature", "int"),
    "prc": ("Perception", "wis"),
    "prf": ("Performance", "cha"),
    "per": ("Persuasion", "cha"),
    "rel": ("Religion", "int"),
    "sci": ("Science", "int"),
    "slt": ("Sleight of Hand", "dex"),
    "ste": ("Stealth", "dex"),
    "sur": ("Survival", "wis"),
}

LANG_LABELS = {
    "abyssal": "Abyssal",
    "aquan": "Aquan",
    "auran": "Auran",
    "celestial": "Celestial",
    "common": "Common",
    "deep": "Deep Speech",
    "draconic": "Draconic",
    "druidic": "Druidic",
    "dwarvish": "Dwarvish",
    "elvish": "Elvish",
    "giant": "Giant",
    "gnoll": "Gnoll",
    "gnomish": "Gnomish",
    "goblin": "Goblin",
    "grimlock": "Grimlock",
    "halfling": "Halfling",
    "ignan": "Ignan",
    "infernal": "Infernal",
    "minotaur": "Minotaur",
    "mycelial": "Mycelial",
    "orc": "Orc",
    "primordial": "Primordial",
    "sylvan": "Sylvan",
    "terran": "Terran",
    "cant": "Thieves' Cant",
    "undercommon": "Undercommon",
}

TRADITION_LABELS = {
    "adamantMountain": "Adamant Mountain",
    "arcaneKnight": "Arcane Knight",
    "beastUnity": "Beast Unity",
    "bitingZephyr": "Biting Zephyr",
    "comedicJabs": "Comedic Jabs",
    "cuttingOmen": "Cutting Omen",
    "duskwoodSniper": "Duskwood Sniper",
    "eldritchBlackguard": "Eldritch Blackguard",
    "fourNations": "Four Kingdoms",
    "gallantHeart": "Gallant Heart",
    "grindingCog": "Grinding Cog",
    "inquisitorsBrand": "Inquisitor's Brand",
    "mirrorsGlint": "Mirror's Glint",
    "mistAndShade": "Mist and Shade",
    "rapidCurrent": "Rapid Current",
    "razorsEdge": "Razor's Edge",
    "sanguineKnot": "Sanguine Knot",
    "selflessSentinel": "Selfless Sentinel",
    "serpentsGrip": "Serpent's Grip",
    "spiritedSteed": "Spirited Steed",
    "surgeonsPrecision": "Surgeon's Precision",
    "temperedIron": "Tempered Iron",
    "thunderingBombard": "Thundering Bombard",
    "toothAndClaw": "Tooth and Claw",
    "trickshotChicanery": "Trickshot Chicanery",
    "unendingWheel": "Unending Wheel",
    "vipersFangs": "Viper's Fangs",
}

CR_XP = {
    "0": 10, "1/8": 25, "1/4": 50, "1/2": 100,
    "1": 200, "2": 450, "3": 700, "4": 1100, "5": 1800,
    "6": 2300, "7": 2900, "8": 3900, "9": 5000, "10": 5900,
    "11": 7200, "12": 8400, "13": 10000, "14": 11500, "15": 13000,
    "16": 15000, "17": 18000, "18": 20000, "19": 22000, "20": 25000,
    "21": 33000, "22": 41000, "23": 50000, "24": 62000, "25": 75000,
    "26": 90000, "27": 105000, "28": 120000, "29": 135000, "30": 155000,
}

# Build a quick UUID -> Name lookup across Foundry packs for bare @UUID[...] links without {Label}
_UUID_MAP: dict[str, str] = {}


def build_uuid_map() -> None:
    if _UUID_MAP:
        return
    for pack in ("spells", "maneuvers", "monsters", "adventuringGear", "classFeatures", "feats"):
        pdir = FOUNDRY_PACKS / pack
        if not pdir.is_dir():
            continue
        for f in glob.glob(str(pdir / "**" / "*.json"), recursive=True):
            try:
                d = json.loads(Path(f).read_text(encoding="utf-8"))
                _id = d.get("_id")
                nm = d.get("name")
                if _id and nm:
                    _UUID_MAP[_id] = nm
            except Exception:
                pass


def html_to_md(raw: str | None) -> str:
    """Convert Foundry HTML fragments (including @UUID, [[/r ...]], tables, lists) to clean Markdown."""
    if not raw:
        return ""
    s = str(raw)
    # 1. Resolve Foundry @UUID[...]{Label} -> Label, and bare @UUID[...Item.<id>] -> looked-up name
    s = re.sub(r"@UUID\[[^\]]+\]\{([^}]+)\}", r"\1", s)

    def _bare_uuid(m: re.Match) -> str:
        inner = m.group(1)
        last = inner.split(".")[-1]
        return _UUID_MAP.get(last, "")

    s = re.sub(r"@UUID\[([^\]]+)\]", _bare_uuid, s)
    s = re.sub(r"@Compendium\[[^\]]+\]\{([^}]+)\}", r"\1", s)
    s = re.sub(r"@Compendium\[[^\]]+\]", "", s)
    # 2. Clean inline rolls [[/r 2d6]] or [[2d6]] -> 2d6
    s = re.sub(r"\[\[/[a-zA-Z]+\s+([^\]]+?)\]\]", r"\1", s)
    s = re.sub(r"\[\[([^\]]+?)\]\]", r"\1", s)

    # 3. Convert simple HTML tables to Markdown tables
    def _conv_table(tm: re.Match) -> str:
        tbl = tm.group(0)
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", tbl, re.I | re.S)
        if not rows:
            return ""
        md_rows = []
        for idx, rhtml in enumerate(rows):
            cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", rhtml, re.I | re.S)
            clean_cells = [re.sub(r"\s+", " ", html_to_md(c)).strip().replace("|", "\\|") for c in cells]
            if not clean_cells:
                continue
            md_rows.append("| " + " | ".join(clean_cells) + " |")
            if idx == 0:
                md_rows.append("|" + "|".join(["---"] * len(clean_cells)) + "|")
        return "\n\n" + "\n".join(md_rows) + "\n\n"

    s = re.sub(r"<table[^>]*>.*?</table>", _conv_table, s, flags=re.I | re.S)

    # 4. Headings, paragraphs, breaks, lists, emphasis
    s = re.sub(r"<hr[^>]*>", "\n\n---\n\n", s, flags=re.I)
    for lvl in (1, 2, 3, 4, 5, 6):
        s = re.sub(
            rf"<h{lvl}[^>]*>(.*?)</h{lvl}>",
            lambda m, h="#" * min(lvl + 1, 4): f"\n\n{h} {re.sub(r'<[^>]+>', '', m.group(1)).strip()}\n\n",
            s,
            flags=re.I | re.S,
        )
    s = re.sub(r"<li[^>]*>(.*?)</li>", lambda m: f"\n- {m.group(1).strip()}", s, flags=re.I | re.S)
    s = re.sub(r"</?(?:ul|ol)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<p[^>]*>", "\n\n", s, flags=re.I)
    s = re.sub(r"</p>", "", s, flags=re.I)
    s = re.sub(r"<(?:strong|b)[^>]*>(.*?)</(?:strong|b)>", lambda m: f"**{m.group(1).strip()}**" if m.group(1).strip() else "", s, flags=re.I | re.S)
    s = re.sub(r"<(?:em|i)[^>]*>(.*?)</(?:em|i)>", lambda m: f"*{m.group(1).strip()}*" if m.group(1).strip() else "", s, flags=re.I | re.S)
    s = re.sub(r"<[^>]+>", "", s)
    s = html_lib.unescape(s)
    s = s.replace("\u00a0", " ")
    # Normalize blank lines & whitespace
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.splitlines()]
    out = "\n".join(lines)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    return out


def format_cr(cr_val) -> str:
    if cr_val is None or cr_val == "":
        return "0"
    try:
        f = float(cr_val)
    except (TypeError, ValueError):
        return str(cr_val).strip()
    if abs(f - 0.125) < 0.01:
        return "1/8"
    if abs(f - 0.25) < 0.01:
        return "1/4"
    if abs(f - 0.5) < 0.01:
        return "1/2"
    return str(int(round(f)))


def cr_to_prof(cr_str: str) -> int:
    try:
        val = 0.0 if "/" in cr_str else float(cr_str)
    except ValueError:
        val = 0.0
    if val < 5:
        return 2
    return 2 + int((val - 1) // 4)


def signed(n: int) -> str:
    return f"+{n}" if n >= 0 else str(n)


def format_monster(d: dict, ref_book: str) -> dict:
    name = d["name"].strip()
    sys_d = d.get("system") or {}
    details = sys_d.get("details") or {}
    attrs = sys_d.get("attributes") or {}
    abilities = sys_d.get("abilities") or {}
    skills = sys_d.get("skills") or {}
    traits = sys_d.get("traits") or {}
    profs = sys_d.get("proficiencies") or {}

    cr_str = format_cr(details.get("cr", 0))
    prof = cr_to_prof(cr_str)
    is_elite = bool(details.get("elite", False))
    is_swarm = bool(details.get("isSwarm", False))
    is_squad = bool(details.get("isSquad", False))
    size_lbl = SIZE_LABELS.get(str(traits.get("size") or "med").lower(), "Medium")
    ctypes = [str(ct).title() for ct in (details.get("creatureTypes") or []) if ct]
    ctype_str = "/".join(ctypes) if ctypes else "Creature"
    if is_swarm:
        ctype_str = f"Swarm of {ctype_str}s"
    if is_squad:
        ctype_str = f"Squad of {ctype_str}s"

    # Determine legendary status from items
    items = d.get("items") or []
    is_legendary = any(
        "legendary" in (it.get("name") or "").lower()
        or any((a.get("activation") or {}).get("type") == "legendaryAction" for a in ((it.get("system") or {}).get("actions") or {}).values())
        for it in items
    )

    role_tag = "Elite " if is_elite else ""
    leg_tag = "Legendary " if is_legendary and not is_elite else ""
    xp = CR_XP.get(cr_str, 0)
    if is_elite and xp:
        xp *= 2

    # AC
    ac_raw = (attrs.get("ac") or {}).get("baseFormula") or (attrs.get("ac") or {}).get("value") or 10
    ac_str = str(ac_raw).strip()
    if ac_str.startswith("10 + @dex.mod"):
        dex_val = int((abilities.get("dex") or {}).get("value", 10) or 10)
        ac_str = str(10 + (dex_val - 10) // 2)
    m_ac = re.search(r"(\d+)", ac_str)
    ac_num = int(m_ac.group(1)) if m_ac else 10

    # HP + Hit Dice
    hp_obj = attrs.get("hp") or {}
    hp_val = int(hp_obj.get("baseMax") or hp_obj.get("value") or 1)
    bloodied = hp_val // 2
    hd_parts = []
    con_val = int((abilities.get("con") or {}).get("value", 10) or 10)
    con_mod = (con_val - 10) // 2
    for die in ("d4", "d6", "d8", "d10", "d12", "d20"):
        tot = int(((attrs.get("hitDice") or {}).get(die) or {}).get("total") or 0)
        if tot > 0:
            con_bonus = tot * con_mod
            if con_bonus > 0:
                hd_parts.append(f"{tot}{die} + {con_bonus}")
            elif con_bonus < 0:
                hd_parts.append(f"{tot}{die} - {abs(con_bonus)}")
            else:
                hd_parts.append(f"{tot}{die}")
    hp_extra = "; ".join(p for p in (" + ".join(hd_parts), f"bloodied {bloodied}" if bloodied > 0 else "") if p)
    hp_line = f"{hp_val} ({hp_extra})" if hp_extra else str(hp_val)

    # Speed
    mv = attrs.get("movement") or {}
    spd_parts = []
    walk = int(((mv.get("walk") or {}).get("distance")) or 0)
    spd_parts.append(f"{walk} ft.")
    for mode in ("burrow", "climb", "fly", "swim"):
        dist = int(((mv.get(mode) or {}).get("distance")) or 0)
        if dist > 0:
            hover = " (hover)" if mode == "fly" and (mv.get("traits") or {}).get("hover") else ""
            spd_parts.append(f"{mode} {dist} ft.{hover}")
    speed_line = ", ".join(spd_parts)

    # Ability scores & saves
    ab_order = ("str", "dex", "con", "int", "wis", "cha")
    ab_cells = []
    ab_mods: dict[str, int] = {}
    saves = []
    for ab in ab_order:
        ab_d = abilities.get(ab) or {}
        val = int(ab_d.get("value", 10) or 10)
        mod = (val - 10) // 2
        ab_mods[ab] = mod
        ab_cells.append(f"{val} ({signed(mod)})")
        sv = ab_d.get("save") or {}
        if sv.get("proficient"):
            smod = mod + prof
            exp = int(sv.get("expertiseDice") or 0)
            exp_s = f" (+1d{2 + 2*exp})" if exp > 0 else ""
            saves.append(f"{ab.title()} {signed(smod)}{exp_s}")

    maneuver_dc = 8 + prof + max(ab_mods["str"], ab_mods["dex"])

    # Skills
    skill_parts = []
    perc_mod = ab_mods["wis"]
    for sk_key, (sk_name, sk_ab) in SKILL_LABELS.items():
        sk_d = skills.get(sk_key) or {}
        p_lvl = float(sk_d.get("proficient") or 0)
        exp = int(sk_d.get("expertiseDice") or 0)
        if p_lvl > 0 or exp > 0:
            smod = ab_mods[sk_ab] + int(math.floor(prof * p_lvl))
            if sk_key == "prc":
                perc_mod = smod
            exp_s = f" (+1d{min(8, 2 + 2*exp)})" if exp > 0 else ""
            skill_parts.append(f"{sk_name} {signed(smod)}{exp_s}")

    # Senses
    senses_obj = attrs.get("senses") or {}
    sense_parts = []
    for sk in ("blindsight", "darkvision", "tremorsense", "truesight"):
        sd = senses_obj.get(sk) or {}
        dist = sd.get("distance")
        if dist and int(dist) > 0:
            extra = " (blind beyond this radius)" if sk == "blindsight" and sd.get("otherwiseBlind") else ""
            sense_parts.append(f"{sk} {int(dist)} ft.{extra}")
    sense_parts.append(f"passive Perception {10 + perc_mod}")

    # Languages
    langs = [LANG_LABELS.get(str(l).lower(), str(l)) for l in (profs.get("languages") or []) if str(l).strip()]
    lang_str = ", ".join(langs) if langs else "—"

    # Defenses
    def _join_list(val) -> str:
        if not val:
            return ""
        return ", ".join(str(x).strip() for x in val if str(x).strip())

    vuln_s = _join_list(traits.get("damageVulnerabilities"))
    res_s = _join_list(traits.get("damageResistances"))
    imm_s = _join_list(traits.get("damageImmunities"))
    cimm_s = _join_list(traits.get("conditionImmunities"))

    # Categorize monster items into Traits, Actions, Bonus Actions, Reactions, Legendary Actions, Spells
    sec_traits: list[tuple[str, str]] = []
    sec_actions: list[tuple[str, str]] = []
    sec_bonus: list[tuple[str, str]] = []
    sec_react: list[tuple[str, str]] = []
    sec_leg: list[tuple[str, str]] = []
    sec_spells: list[tuple[str, str]] = []

    for it in items:
        it_name = (it.get("name") or "").strip()
        it_type = (it.get("type") or "").lower()
        it_sys = it.get("system") or {}
        desc = html_to_md(it_sys.get("description") or "")
        if not it_name:
            continue
        if it_type == "spell":
            lvl = int(it_sys.get("level") or 0)
            lvl_lbl = "Cantrip" if lvl == 0 else f"Lvl {lvl}"
            sec_spells.append((f"{it_name} ({lvl_lbl})", desc))
            continue

        # Check uses / recharge tag
        uses = it_sys.get("uses") or {}
        tag_parts = []
        if uses.get("max"):
            per = (uses.get("per") or "").strip()
            if per == "recharge":
                thr = (uses.get("recharge") or {}).get("threshold") or 6
                tag_parts.append(f"Recharge {thr}–6" if int(thr) < 6 else "Recharge 6")
            elif per:
                tag_parts.append(f"{uses['max']}/{per.title()}")
        display_name = f"{it_name} ({', '.join(tag_parts)})" if tag_parts and "(" not in it_name else it_name

        acts = it_sys.get("actions") or {}
        act_types = {str((a.get("activation") or {}).get("type") or "").lower() for a in acts.values() if isinstance(a, dict)}
        # Build attack/damage summary if desc doesn't already include it
        if not desc and acts:
            first_act = next(iter(acts.values()))
            parts = []
            for r in (first_act.get("rolls") or {}).values():
                if isinstance(r, dict) and r.get("type") == "attack":
                    b = r.get("bonus") or ""
                    parts.append(f"Attack: +{b} to hit" if b and not str(b).startswith(("+", "-")) else f"Attack: {b} to hit")
                elif isinstance(r, dict) and r.get("type") == "damage":
                    parts.append(f"{r.get('formula', '')} {r.get('damageType', '')} damage".strip())
            desc = ". ".join(parts)

        if not desc:
            continue

        if "legendaryaction" in act_types or "(legendary action)" in it_name.lower() or it_name.lower() == "legendary actions":
            sec_leg.append((display_name.replace(" (Legendary Action)", ""), desc))
        elif "reaction" in act_types:
            sec_react.append((display_name, desc))
        elif "bonusaction" in act_types:
            sec_bonus.append((display_name, desc))
        elif "action" in act_types or it_type == "object":
            sec_actions.append((display_name, desc))
        else:
            sec_traits.append((display_name, desc))

    # Build Markdown stat block
    md_lines = [
        "___",
        f"> ## {name}",
        f"> *{role_tag}{leg_tag}{size_lbl} {ctype_str} (CR {cr_str})*",
        "> ___",
        f"> - **Armor Class** {ac_str}",
        f"> - **Hit Points** {hp_line}",
        f"> - **Speed** {speed_line}",
        "> ___",
        "> |STR|DEX|CON|INT|WIS|CHA|",
        "> |:---:|:---:|:---:|:---:|:---:|:---:|",
        f"> |{'|'.join(ab_cells)}|",
        "> ___",
        f"> - **Proficiency** +{prof}; **Maneuver DC** {maneuver_dc}",
    ]
    if saves:
        md_lines.append(f"> - **Saving Throws** {', '.join(saves)}")
    if skill_parts:
        md_lines.append(f"> - **Skills** {', '.join(skill_parts)}")
    if vuln_s:
        md_lines.append(f"> - **Damage Vulnerabilities** {vuln_s}")
    if res_s:
        md_lines.append(f"> - **Damage Resistances** {res_s}")
    if imm_s:
        md_lines.append(f"> - **Damage Immunities** {imm_s}")
    if cimm_s:
        md_lines.append(f"> - **Condition Immunities** {cimm_s}")
    md_lines.append(f"> - **Senses** {', '.join(sense_parts)}")
    md_lines.append(f"> - **Languages** {lang_str}")
    if xp:
        md_lines.append(f"> - **Challenge** {cr_str} ({xp:,} XP)")
    md_lines.append("> ___")

    def _emit_section(title: str | None, entries: list[tuple[str, str]]) -> None:
        if not entries:
            return
        if title:
            md_lines.append(f"> ### {title}")
        for ename, edesc in entries:
            paras = [p.strip() for p in edesc.split("\n\n") if p.strip()]
            if not paras:
                continue
            md_lines.append(f"> ***{ename}.*** {paras[0]}")
            for p in paras[1:]:
                md_lines.append(">")
                for subl in p.splitlines():
                    md_lines.append(f"> {subl}")
            md_lines.append(">")

    _emit_section(None, sec_traits)
    _emit_section("Actions", sec_actions)
    _emit_section("Bonus Actions", sec_bonus)
    _emit_section("Reactions", sec_react)
    _emit_section("Legendary Actions", sec_leg)
    if sec_spells:
        md_lines.append("> ### Prepared / Innate Spells")
        spell_names = ", ".join(sn for sn, _ in sec_spells)
        md_lines.append(f"> {spell_names}")

    # Trim trailing bare ">"
    while md_lines and md_lines[-1] == ">":
        md_lines.pop()

    # Classify ally_type: small/beast pets & mounts keep friendly Ally labels, rest are "Monster"
    is_beast = "beast" in [c.lower() for c in ctypes]
    if is_beast and cr_str in {"0", "1/8"} and size_lbl in {"Tiny", "Small"}:
        ally_type = "Pet"
    elif is_beast and cr_str in {"0", "1/8", "1/4", "1/2", "1", "2"}:
        ally_type = "Companion"
    else:
        ally_type = "Monster"

    summary = f"{role_tag}{leg_tag}{size_lbl} {ctype_str} (CR {cr_str}) — AC {ac_num}, HP {hp_val}, Speed {speed_line}."
    return {
        "name": name,
        "description": summary,
        "features": {
            "stat_block_only": True,
            "ally_type": ally_type,
            "cr": cr_str,
            "a5e_monster": {
                "cr": cr_str,
                "monster_role": "elite" if is_elite else "standard",
                "legendary": is_legendary,
                "size": size_lbl,
                "creature_type": ctype_str,
            },
            "stat_block_md": "\n".join(md_lines),
        },
        "reference": ref_book,
    }


def format_maneuver(d: dict, ref_book: str, *, extra_note: str = "") -> dict:
    name = d["name"].strip()
    sys_d = d.get("system") or {}
    degree = str(sys_d.get("degree") or "1")
    trad_slug = str(sys_d.get("tradition") or "").strip()
    trad = TRADITION_LABELS.get(trad_slug, trad_slug.title() if trad_slug else "Basic")
    exertion = str(sys_d.get("exertionCost") if sys_d.get("exertionCost") is not None else "1")
    is_stance = bool(sys_d.get("isStance", False))

    act_code = "A"
    acts = sys_d.get("actions") or {}
    for a in acts.values():
        if not isinstance(a, dict):
            continue
        at = str((a.get("activation") or {}).get("type") or "").lower()
        if at == "bonusaction":
            act_code = "BA"
            break
        if at == "reaction":
            act_code = "R"
            break
        if at == "action":
            act_code = "A"
            break
    if is_stance:
        act_code = f"{act_code} (Stance)"

    desc = html_to_md(sys_d.get("description") or "")
    prereq = (sys_d.get("prerequisite") or "").strip()
    if prereq and "prerequisite" not in desc.lower() and "requirement" not in desc.lower():
        desc = f"**Prerequisite:** {prereq}\n\n{desc}" if desc else f"**Prerequisite:** {prereq}"
    if extra_note:
        desc = f"{desc}\n\n*{extra_note}*" if desc else f"*{extra_note}*"

    return {
        "name": name,
        "tier": degree,
        "tradition": trad,
        "exertion": exertion,
        "activation": act_code,
        "description": desc,
        "reference": ref_book,
    }


def format_spell(d: dict, ref_book: str, *, extra_note: str = "") -> dict:
    name = d["name"].strip()
    sys_d = d.get("system") or {}
    lvl = str(sys_d.get("level") if sys_d.get("level") is not None else "0")
    schools = sys_d.get("schools") or {}
    prim = str(schools.get("primary") or "").title()
    sec = [str(x).lower() for x in (schools.get("secondary") or []) if x]
    classes_list = [str(c).title() for c in (sys_d.get("classes") or []) if c]
    classes_str = ", ".join(classes_list)

    # Components
    comp_d = sys_d.get("components") or {}
    c_parts = []
    if comp_d.get("vocalized"):
        c_parts.append("V")
    if comp_d.get("seen"):
        c_parts.append("S")
    if comp_d.get("material"):
        mats = (sys_d.get("materials") or "").strip()
        c_parts.append(f"M ({mats})" if mats else "M")
    comp_str = ", ".join(c_parts)

    # Casting time, Range, Duration from first action
    cast_str = "1 action"
    range_str = ""
    dur_str = "Instantaneous"
    acts = sys_d.get("actions") or {}
    if acts:
        first_act = next((a for a in acts.values() if isinstance(a, dict)), {})
        act_d = first_act.get("activation") or {}
        atype = str(act_d.get("type") or "action")
        acost = act_d.get("cost") or 1
        type_map = {
            "action": "action",
            "bonusAction": "bonus action",
            "reaction": "reaction",
            "minute": "minute",
            "hour": "hour",
            "special": "special",
        }
        t_lbl = type_map.get(atype, atype)
        if t_lbl == "special":
            cast_str = "Special"
        else:
            plural = "s" if int(acost) > 1 and t_lbl in {"minute", "hour"} else ""
            cast_str = f"{acost} {t_lbl}{plural}"
        if sys_d.get("ritual") and "ritual" not in cast_str.lower():
            cast_str += " (ritual)"

        # Range
        ranges = first_act.get("ranges") or {}
        if ranges:
            r0 = next((r for r in ranges.values() if isinstance(r, dict)), {})
            rk = str(r0.get("range") or "")
            range_map = {
                "self": "Self",
                "touch": "Touch",
                "short": "Short (30 feet)",
                "medium": "Medium (60 feet)",
                "long": "Long (120 feet)",
                "sight": "Sight",
                "unlimited": "Unlimited",
                "fiveFeet": "5 feet",
            }
            if rk in range_map:
                range_str = range_map[rk]
            elif rk.isdigit():
                unit = r0.get("unit") or "feet"
                range_str = f"{rk} {unit}"
            else:
                range_str = rk.title()

        # Duration
        dur_d = first_act.get("duration") or {}
        dunit = str(dur_d.get("unit") or "instantaneous")
        dval = str(dur_d.get("value") or "").strip()
        if dunit == "instantaneous":
            dur_str = "Instantaneous"
        elif dunit == "special":
            dur_str = "Special"
        elif dunit == "permanent":
            dur_str = "Permanent"
        else:
            plural = "s" if dval.isdigit() and int(dval) > 1 else ""
            dur_str = f"{dval} {dunit}{plural}".strip()
        if sys_d.get("concentration") and "concentration" not in dur_str.lower():
            dur_str = f"Concentration ({dur_str})"

    body = html_to_md(sys_d.get("description") or "")
    header_parts = []
    if classes_str:
        header_parts.append(f"**Classes:** {classes_str}")
    if sec:
        header_parts.append(f"**Spell Schools:** {prim} ({', '.join(sec)})" if prim else f"**Spell Schools:** {', '.join(sec)}")
    if comp_str:
        header_parts.append(f"**Components:** {comp_str}")
    prefix = "  \n".join(header_parts)
    full_desc = f"{prefix}\n\n{body}" if (prefix and body) else (prefix or body)
    if extra_note:
        full_desc = f"{full_desc}\n\n*{extra_note}*"

    return {
        "name": name,
        "level": lvl,
        "school": prim,
        "classes": classes_str,
        "casting_time": cast_str,
        "range": range_str,
        "components": comp_str,
        "duration": dur_str,
        "ritual": bool(sys_d.get("ritual", False)),
        "concentration": bool(sys_d.get("concentration", False)),
        "description": full_desc,
        "reference": ref_book,
    }


def apply_moar_errata(maneuvers: list[dict], spells: list[dict]) -> None:
    """Apply official MoAR Complete Errata (Jan 12, 2025) to extracted maneuvers & spells."""
    for m in maneuvers:
        if m["name"].lower() == "magical reserves":
            errata_txt = (
                "The strain of this process takes a metaphysical toll. You take 1 point of necrotic "
                "damage per exertion point spent on this maneuver and your maximum hit points are "
                "reduced by the same amount until you finish a long rest. This damage cannot be "
                "reduced or prevented in any way."
            )
            if "cannot be reduced or prevented" not in m["description"].lower():
                m["description"] = re.sub(
                    r"The strain of this process[^.\n]*\.(?:[^\n]*\.)?",
                    errata_txt,
                    m["description"],
                    flags=re.I,
                )
                if "cannot be reduced or prevented" not in m["description"].lower():
                    m["description"] += f"\n\n**Errata (Jan 2025):** {errata_txt}"

    for s in spells:
        nm = s["name"].lower()
        if nm == "ventriloquism":
            s["range"] = "Short (30 feet)"
        elif nm == "razor whirlwind":
            s["description"] = re.sub(r"\bConstitution\b", "Dexterity", s["description"])
        elif nm == "dimension rend":
            if "1d8 additional damage per spell level above 3rd" not in s["description"].lower():
                s["description"] += "\n\n**Cast at Higher Levels (Errata):** This spell deals 1d8 additional damage per spell level above 3rd."


def main() -> None:
    build_uuid_map()

    # 1. Monstrous Menagerie I (677 monsters)
    mm1_items = []
    for f in sorted(glob.glob(str(FOUNDRY_PACKS / "monsters" / "**" / "*.json"), recursive=True)):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        if (d.get("system") or {}).get("source") == "monstrousMenagerie":
            mm1_items.append(format_monster(d, "A5e MM"))
    mm1_items.sort(key=lambda x: x["name"].lower())
    (OUT_A5E / "monsters_mm1.json").write_text(
        json.dumps({"style": STYLE_A5E, "kind": "abilities", "items": mm1_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote monsters_mm1.json: {len(mm1_items)} monsters")

    # 2. MoAR Complete maneuvers & spells
    moar_maneuvers = []
    ma_maneuvers = []
    foundry_gpg_maneuvers = []

    MA_UNIQUE_TRADITIONS = {
        "duskwoodSniper",
        "fourNations",
        "inquisitorsBrand",
        "selflessSentinel",
        "serpentsGrip",
        "surgeonsPrecision",
        "thunderingBombard",
        "trickshotChicanery",
    }
    GPG_MAN_ANNUAL = {
        "gpg6": ("GPG Annual 2022", "Gate Pass Gazette #6"),
        "gpg9": ("GPG Annual 2022", "Gate Pass Gazette #9"),
        "gpg11": ("GPG Annual 2023", "Gate Pass Gazette #11"),
        "gpg19": ("GPG Annual 2023", "Gate Pass Gazette #19"),
    }

    for f in sorted(glob.glob(str(FOUNDRY_PACKS / "maneuvers" / "**" / "*.json"), recursive=True)):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        sys_d = d.get("system") or {}
        src = sys_d.get("source") or ""
        trad = sys_d.get("tradition") or ""
        if src == "moarComplete":
            moar_maneuvers.append(format_maneuver(d, "MoAR Complete"))
        elif (src == "martialArtistry" and trad in MA_UNIQUE_TRADITIONS) or (
            src == "secretsOfTheSelkies" and trad == "selflessSentinel"
        ):
            ma_maneuvers.append(format_maneuver(d, "Martial Artistry"))
        elif src in GPG_MAN_ANNUAL and not trad.endswith("MartialArtistry"):
            ann, issue_note = GPG_MAN_ANNUAL[src]
            foundry_gpg_maneuvers.append(format_maneuver(d, ann, extra_note=issue_note))

    moar_spells = []
    foundry_gpg_spells = []
    GPG_SPELL_ANNUAL = {
        "gpg6": ("GPG Annual 2022", "Gate Pass Gazette #6"),
        "gpg10": ("GPG Annual 2022", "Gate Pass Gazette #10"),
        "gpg14": ("GPG Annual 2023", "Gate Pass Gazette #14"),
        "gpg15": ("GPG Annual 2023", "Gate Pass Gazette #15"),
        "gpg17": ("GPG Annual 2023", "Gate Pass Gazette #17"),
    }
    for f in sorted(glob.glob(str(FOUNDRY_PACKS / "spells" / "**" / "*.json"), recursive=True)):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        sys_d = d.get("system") or {}
        src = sys_d.get("source") or ""
        if src == "moarComplete":
            moar_spells.append(format_spell(d, "MoAR Complete"))
        elif src in GPG_SPELL_ANNUAL:
            ann, issue_note = GPG_SPELL_ANNUAL[src]
            foundry_gpg_spells.append(format_spell(d, ann, extra_note=issue_note))

    apply_moar_errata(moar_maneuvers, moar_spells)

    moar_maneuvers.sort(key=lambda x: (x["tradition"].lower(), int(x["tier"]), x["name"].lower()))
    ma_maneuvers.sort(key=lambda x: (x["tradition"].lower(), int(x["tier"]), x["name"].lower()))
    moar_spells.sort(key=lambda x: x["name"].lower())

    (OUT_A5E / "maneuvers_moar.json").write_text(
        json.dumps({"style": STYLE_A5E, "kind": "combat_maneuvers", "items": moar_maneuvers}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (OUT_A5E / "spells_moar.json").write_text(
        json.dumps({"style": STYLE_A5E, "kind": "spells", "items": moar_spells}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (OUT_A5E / "maneuvers_martial_artistry.json").write_text(
        json.dumps({"style": STYLE_A5E, "kind": "combat_maneuvers", "items": ma_maneuvers}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    scratch_dir = FOUNDRY_PACKS.parent.parent
    (scratch_dir / "foundry_gpg_maneuvers.json").write_text(
        json.dumps(foundry_gpg_maneuvers, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (scratch_dir / "foundry_gpg_spells.json").write_text(
        json.dumps(foundry_gpg_spells, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"Wrote maneuvers_moar.json: {len(moar_maneuvers)}")
    print(f"Wrote spells_moar.json: {len(moar_spells)}")
    print(f"Wrote maneuvers_martial_artistry.json: {len(ma_maneuvers)}")
    print(f"Staged foundry_gpg: {len(foundry_gpg_maneuvers)} maneuvers, {len(foundry_gpg_spells)} spells")


if __name__ == "__main__":
    main()
