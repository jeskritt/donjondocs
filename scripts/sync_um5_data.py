"""Extract verified Ultramodern5 REDUX & Xenobestiary catalogs from Foundry VTT packs.

Produces:
- data/um5/monsters_xenobestiary.json  (UM5 Xenobestiary — ~403 Adversaries, Aliens, Mechs, Outsiders, Robots, Vehicles, Fantasy)
- data/um5/adversary_traits.json       (131 UM5 Adversary Traits, Animyst Traits, Additional Equipment, Bespoke Customizations, Martial Disciplines, Antecedent Mutations, Grenades)
- Refreshes UM5 REDUX 1.2 entries inside data/um5/allies_library.json (deduplicated against Xenobestiary, fixing legacy PDF typos, preserving NeuroSpasta & Armoury entries)
"""

from __future__ import annotations

import html as html_lib
import json
import math
import re
from pathlib import Path

DUMP_DIR = Path(
    r"C:\Users\jeskr\.gemini\antigravity-cli\brain\9dd4a58d-1931-45ae-b31e-470aaa042c6f\scratch\um5_foundry_dump"
)
REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_UM5 = REPO_ROOT / "data" / "um5"
STYLE_UM5 = "Ultramodern 5e"

SIZE_LABELS = {
    "tiny": "Tiny",
    "sm": "Small",
    "med": "Medium",
    "lg": "Large",
    "huge": "Huge",
    "grg": "Gargantuan",
    "immense": "Immense",
}

SKILL_META = {
    "acr": ("Acrobatics", "dex"),
    "ani": ("Animal Handling", "wis"),
    "arc": ("Arcana", "int"),
    "ath": ("Athletics", "str"),
    "com": ("Computers", "int"),
    "dec": ("Deception", "cha"),
    "dem": ("Demolitions", "int"),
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

CR_XP = {
    "0": 10, "1/8": 25, "1/4": 50, "1/2": 100,
    "1": 200, "2": 450, "3": 700, "4": 1100, "5": 1800,
    "6": 2300, "7": 2900, "8": 3900, "9": 5000, "10": 5900,
    "11": 7200, "12": 8400, "13": 10000, "14": 11500, "15": 13000,
    "16": 15000, "17": 18000, "18": 20000, "19": 22000, "20": 25000,
    "21": 33000, "22": 41000, "23": 50000, "24": 62000, "25": 75000,
    "26": 90000, "27": 105000, "28": 120000, "29": 135000, "30": 155000,
    "40": 3265000,
}

# Clean up minor Foundry naming quirks / trailing CR tags
_CR_SUFFIX_RE = re.compile(r"\s*\(CR\s*[0-9]+(?:/[0-9]+)?\)\s*$", re.I)
_NAME_FIXES = {
    "Xenobute Drone": "Xenobite Drone",
    "Sword Master": "Swordmaster",
    "Bell-Tower Sniper": "Bell Tower Sniper",
    "Beserker": "Berserker",
    "Tai Chai": "Tai Chi",
}


def clean_name(raw: str) -> str:
    s = _CR_SUFFIX_RE.sub("", (raw or "").strip()).strip()
    s = re.sub(r"\s+", " ", s)
    return _NAME_FIXES.get(s, s)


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


def html_to_md(raw: str | None) -> str:
    if not raw:
        return ""
    s = str(raw)
    # Strip Foundry secret/gm-notes sections or embedded style/hr artifacts cleanly
    s = re.sub(r"<section[^>]*class=[\"']secret[\"'][^>]*>.*?</section>", "", s, flags=re.I | re.S)
    s = re.sub(r"@UUID\[[^\]]+\]\{([^}]+)\}", r"\1", s)
    s = re.sub(r"@UUID\[[^\]]+\]", "", s)
    s = re.sub(r"@Compendium\[[^\]]+\]\{([^}]+)\}", r"\1", s)
    s = re.sub(r"@Compendium\[[^\]]+\]", "", s)
    s = re.sub(r"@Embed\[[^\]]+\]", "", s, flags=re.I)
    s = re.sub(r"&(?:amp;)?Reference\[([A-Za-z'’ \-]+?)(?:\s+[^\]]*)?\]", r"\1", s, flags=re.I)
    # Clean Foundry roll / check enrichers like [[/save dex dc=14]] or [[/r 2d6]]
    s = re.sub(
        r"\[\[/save\s+([a-z]+)\s+(?:dc=)?(\d+)[^\]]*\]\]",
        lambda m: f"DC {m.group(2)} {m.group(1).upper()} saving throw",
        s,
        flags=re.I,
    )
    s = re.sub(
        r"\[\[/check\s+([a-z]+)\s+(?:dc=)?(\d+)[^\]]*\]\]",
        lambda m: f"DC {m.group(2)} {m.group(1).title()} check",
        s,
        flags=re.I,
    )
    s = re.sub(r"\[\[/damage\s+([^\]]+?)\]\]", lambda m: m.group(1).replace("average", "").strip(), s, flags=re.I)
    s = re.sub(r"\[\[/r(?:oll)?\s+([^\]]+?)\]\]", r"\1", s, flags=re.I)
    s = re.sub(r"\[\[([^\]]+?)\]\]", r"\1", s)

    # Convert simple HTML tables to Markdown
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
    s = re.sub(r"<hr[^>]*>", "\n\n", s, flags=re.I)
    s = re.sub(r"<h[1-6][^>]*>(.*?)</h[1-6]>", lambda m: "\n\n" + re.sub(r"<[^>]+>", "", m.group(1)).strip() + "\n\n", s, flags=re.I | re.S)
    s = re.sub(r"<li[^>]*>(.*?)</li>", lambda m: f"\n- {m.group(1).strip()}", s, flags=re.I | re.S)
    s = re.sub(r"</?(?:ul|ol)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<p[^>]*>", "\n\n", s, flags=re.I)
    s = re.sub(r"</p>", "", s, flags=re.I)
    s = re.sub(r"<(?:strong|b)[^>]*>(.*?)</(?:strong|b)>", lambda m: f"**{m.group(1).strip()}**" if m.group(1).strip() else "", s, flags=re.I | re.S)
    s = re.sub(r"<(?:em|i)[^>]*>(.*?)</(?:em|i)>", lambda m: f"*{m.group(1).strip()}*" if m.group(1).strip() else "", s, flags=re.I | re.S)
    s = re.sub(r"<[^>]+>", "", s)
    s = html_lib.unescape(s)
    s = re.sub(r"&Reference\[([A-Za-z'’\-]+(?:\s+[A-Za-z'’\-]+)*?)(?:\s+[a-z_]+=[^\]]*)?\]", r"\1", s, flags=re.I)
    s = re.sub(r"\(/r(?:oll)?\s+([^)]+)\)", r"(\1)", s, flags=re.I)
    s = s.replace("\u00a0", " ")
    # Fix ligatures & excess whitespace
    s = s.replace("\ufb01", "fi").replace("\ufb02", "fl").replace("\ufb00", "ff")
    # Collapse soft linebreaks inside paragraphs (while preserving blank-line paragraph breaks and list/table lines)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.splitlines()]
    merged: list[str] = []
    for ln in lines:
        if not ln:
            if merged and merged[-1] != "":
                merged.append("")
        elif ln.startswith(("- ", "|")) or (merged and (merged[-1] == "" or merged[-1].startswith("|"))):
            merged.append(ln)
        elif merged:
            merged[-1] = f"{merged[-1]} {ln}"
        else:
            merged.append(ln)
    out = "\n".join(merged)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    return out


def _resolve_item_inline_rolls(raw_html: str, item: dict, ab_mods: dict[str, int], prof: int) -> str:
    """Replace Foundry v4 [[/attack]] and [[/damage average]] enrichers with exact computed numbers."""
    if "[[" not in (raw_html or ""):
        return raw_html or ""
    s = raw_html
    isys = item.get("system") or {}
    acts = isys.get("activities") or {}
    first_atk = next((a for a in acts.values() if isinstance(a, dict) and a.get("type") == "attack"), None)
    props = set(isys.get("properties") or [])
    itype_val = str((isys.get("type") or {}).get("value") or "").lower()
    is_ranged = "r" in itype_val or (first_atk and ((first_atk.get("attack") or {}).get("type") or {}).get("value") == "ranged")

    # Determine attack ability modifier
    atk_ab = ""
    if first_atk:
        atk_ab = str((first_atk.get("attack") or {}).get("ability") or "").lower()
    if not atk_ab:
        if is_ranged:
            atk_ab = "dex"
        elif "fin" in props:
            atk_ab = "dex" if ab_mods.get("dex", 0) >= ab_mods.get("str", 0) else "str"
        else:
            atk_ab = "str"
    ab_mod = ab_mods.get(atk_ab, 0)

    # Compute attack bonus
    atk_bonus = ab_mod + prof
    if first_atk:
        atk_cfg = first_atk.get("attack") or {}
        raw_b = str(atk_cfg.get("bonus") or "").strip()
        if atk_cfg.get("flat") and raw_b:
            try:
                atk_bonus = int(raw_b)
            except ValueError:
                pass
        elif raw_b:
            try:
                atk_bonus += int(raw_b)
            except ValueError:
                pass

    s = re.sub(r"\[\[/attack[^\]]*\]\]", signed(atk_bonus), s, flags=re.I)

    # Compute damage formula + average
    dmg_base = (isys.get("damage") or {}).get("base") or {}
    num = dmg_base.get("number")
    den = dmg_base.get("denomination")
    bonus_str = str(dmg_base.get("bonus") or "").strip()
    dtypes = [str(t).lower() for t in (dmg_base.get("types") or []) if t]
    dtype_lbl = "/".join(dtypes)
    custom_f = (dmg_base.get("custom") or {}).get("formula") if (dmg_base.get("custom") or {}).get("enabled") else ""

    dmg_text = ""
    if num and den:
        try:
            n_i = int(num)
            d_i = int(den)
            extra = ab_mod
            if bonus_str and bonus_str.lstrip("+-").isdigit():
                extra += int(bonus_str)
            avg = int(math.floor(n_i * (d_i + 1) / 2.0)) + extra
            if extra > 0:
                form = f"{n_i}d{d_i} + {extra}"
            elif extra < 0:
                form = f"{n_i}d{d_i} - {abs(extra)}"
            else:
                form = f"{n_i}d{d_i}"
            dmg_text = f"{avg} ({form}) {dtype_lbl}".strip()
        except (TypeError, ValueError):
            pass
    elif custom_f:
        dmg_text = f"{custom_f} {dtype_lbl}".strip()
    elif first_atk:
        parts = (first_atk.get("damage") or {}).get("parts") or []
        if parts and isinstance(parts[0], dict):
            p0 = parts[0]
            p_num, p_den = p0.get("number"), p0.get("denomination")
            p_types = "/".join(p0.get("types") or [])
            if p_num and p_den:
                avg = int(math.floor(int(p_num) * (int(p_den) + 1) / 2.0))
                dmg_text = f"{avg} ({p_num}d{p_den}) {p_types}".strip()

    if dmg_text:
        s = re.sub(r"\[\[/damage\s+average[^\]]*\]\]", dmg_text, s, flags=re.I)
        s = re.sub(r"\[\[/damage\]\]", dmg_text, s, flags=re.I)
    return s


def _folder_path(fid: str | None, folders: dict[str, tuple[str, str | None]]) -> str:
    parts = []
    seen = set()
    while fid and fid in folders and fid not in seen:
        seen.add(fid)
        nm, parent = folders[fid]
        parts.append(nm)
        fid = parent
    return " / ".join(reversed(parts))


def convert_foundry_actor(
    actor: dict,
    embedded_items: list[dict],
    folder_path: str,
    ref_book: str,
) -> dict | None:
    name = clean_name(actor.get("name") or "")
    if not name:
        return None
    sys_d = actor.get("system") or {}
    details = sys_d.get("details") or {}
    attrs = sys_d.get("attributes") or {}
    abilities = sys_d.get("abilities") or {}
    skills = sys_d.get("skills") or {}
    traits = sys_d.get("traits") or {}

    cr_str = format_cr(details.get("cr", 0))
    prof = cr_to_prof(cr_str)
    xp = CR_XP.get(cr_str, 0)

    size_lbl = SIZE_LABELS.get(str(traits.get("size") or "med").lower(), "Medium")
    ctype_d = details.get("type") or {}
    if isinstance(ctype_d, dict):
        ct_val = str(ctype_d.get("value") or ctype_d.get("custom") or "humanoid").strip()
        ct_sub = str(ctype_d.get("subtype") or "").strip()
        ctype_str = f"{ct_val} ({ct_sub})" if ct_sub else ct_val
    else:
        ctype_str = str(ctype_d or "humanoid")
    alignment = str(details.get("alignment") or "").strip()

    # Ability scores & saves
    ab_order = ("str", "dex", "con", "int", "wis", "cha")
    ab_cells = []
    ab_mods: dict[str, int] = {}
    saves = []
    for ab in ab_order:
        ab_d = abilities.get(ab) or {}
        val = int(ab_d.get("value") if ab_d.get("value") is not None else 10)
        mod = (val - 10) // 2
        ab_mods[ab] = mod
        ab_cells.append(f"{val} ({signed(mod)})")
        if ab_d.get("proficient"):
            saves.append(f"{ab.title()} {signed(mod + prof)}")

    # Extract Minion AC/HP from any Minion feat item
    minion_ac: int | None = None
    minion_hp: int | None = None
    for it in embedded_items:
        if (it.get("name") or "").strip().lower() == "minion":
            m_desc = html_to_md(((it.get("system") or {}).get("description") or {}).get("value") or "")
            m_ac = re.search(r"decreases?\s+its\s+AC\s+to\s+(\d+)", m_desc, re.I)
            m_hp = re.search(r"hit\s+points?\s+to\s+(\d+)", m_desc, re.I)
            if m_ac:
                minion_ac = int(m_ac.group(1))
            if m_hp:
                minion_hp = int(m_hp.group(1))

    # Compute AC (flat -> equipped armor -> minion_ac + 1 -> 10 + dex)
    ac_d = attrs.get("ac") or {}
    ac_num: int | None = None
    ac_note = ""
    if ac_d.get("flat") is not None:
        try:
            ac_num = int(ac_d["flat"])
        except (TypeError, ValueError):
            pass
    if ac_num is None:
        # Check equipped armor items
        best_armor = 0
        shield_b = 0
        for it in embedded_items:
            if it.get("type") != "equipment":
                continue
            isys = it.get("system") or {}
            arm = isys.get("armor") or {}
            val = arm.get("value")
            if not val:
                continue
            atype = str((isys.get("type") or {}).get("value") or "").lower()
            if atype == "shield":
                shield_b = max(shield_b, int(val))
            else:
                dex_cap = arm.get("dex")
                dex_add = ab_mods["dex"] if dex_cap is None else min(ab_mods["dex"], int(dex_cap))
                cand = int(val) + dex_add
                if cand > best_armor:
                    best_armor = cand
                    ac_note = it.get("name") or "armor"
        if best_armor > 0:
            ac_num = best_armor + shield_b
    if ac_num is None and minion_ac is not None:
        ac_num = minion_ac + 1
        ac_note = "armor"
    if ac_num is None:
        ac_num = 10 + ab_mods["dex"]
    ac_line = f"{ac_num} ({ac_note})" if ac_note else str(ac_num)
    if minion_ac is not None:
        ac_line += f" or {minion_ac} with minion"

    # HP
    hp_d = attrs.get("hp") or {}
    hp_max = int(hp_d.get("max") or hp_d.get("value") or 1)
    hp_form = str(hp_d.get("formula") or "").strip()
    if hp_form in {"0", ""}:
        hp_form = ""
    hp_line = f"{hp_max} ({hp_form})" if hp_form else str(hp_max)
    if minion_hp is not None:
        hp_line += f" or {minion_hp} with minion"

    # Speed
    mv = attrs.get("movement") or {}
    spd_parts = []
    walk = int(mv.get("walk") or 0)
    spd_parts.append(f"{walk} ft.")
    for mode in ("burrow", "climb", "fly", "swim"):
        dist = int(mv.get(mode) or 0)
        if dist > 0:
            hover = " (hover)" if mode == "fly" and mv.get("hover") else ""
            spd_parts.append(f"{mode} {dist} ft.{hover}")
    speed_line = ", ".join(spd_parts)

    # Skills
    skill_parts = []
    perc_mod = ab_mods["wis"]
    for sk_key, (sk_name, sk_ab) in SKILL_META.items():
        sk_d = skills.get(sk_key) or {}
        pval = float(sk_d.get("value") or 0)
        if pval > 0:
            smod = ab_mods[sk_ab] + int(math.floor(prof * pval))
            if sk_key == "prc":
                perc_mod = smod
            skill_parts.append(f"{sk_name} {signed(smod)}")

    # Senses
    senses_d = attrs.get("senses") or {}
    sense_parts = []
    if isinstance(senses_d, dict):
        for sk in ("blindsight", "darkvision", "tremorsense", "truesight"):
            dist = senses_d.get(sk)
            if dist and int(dist) > 0:
                sense_parts.append(f"{sk} {int(dist)} ft.")
        spec = str(senses_d.get("special") or "").strip()
        if spec and "passive perception" not in spec.lower():
            sense_parts.append(spec)
    sense_parts.append(f"passive Perception {10 + perc_mod}")

    # Defenses & Languages
    def _trait_join(t_obj) -> str:
        if not isinstance(t_obj, dict):
            return ""
        vals = [str(v).strip() for v in (t_obj.get("value") or []) if str(v).strip()]
        cust = str(t_obj.get("custom") or "").strip()
        if cust:
            vals.append(cust)
        return ", ".join(vals)

    vuln_s = _trait_join(traits.get("dv"))
    res_s = _trait_join(traits.get("dr"))
    imm_s = _trait_join(traits.get("di"))
    cimm_s = _trait_join(traits.get("ci"))
    lang_s = _trait_join(traits.get("languages")) or "—"

    # Categorize embedded items
    sec_traits: list[tuple[str, str]] = []
    sec_actions: list[tuple[str, str]] = []
    sec_bonus: list[tuple[str, str]] = []
    sec_react: list[tuple[str, str]] = []
    sec_leg: list[tuple[str, str]] = []

    for it in embedded_items:
        it_name = (it.get("name") or "").strip()
        it_type = (it.get("type") or "").lower()
        if not it_name or it_type in {"equipment", "consumable", "loot", "backpack"}:
            continue
        isys = it.get("system") or {}
        raw_desc = ((isys.get("description") or {}).get("value") or "")
        resolved_html = _resolve_item_inline_rolls(raw_desc, it, ab_mods, prof)
        desc = html_to_md(resolved_html)
        # Strip duplicate leading title if description repeats item name
        if desc.lower().startswith(f"**{it_name.lower()}.**"):
            desc = desc[len(it_name) + 5:].strip()
        elif desc.lower().startswith(f"{it_name.lower()}."):
            desc = desc[len(it_name) + 1:].strip()
        if not desc:
            continue

        # Determine activation type
        act_type = str((isys.get("activation") or {}).get("type") or "").lower()
        if not act_type and isinstance(isys.get("activities"), dict):
            for a in isys["activities"].values():
                if isinstance(a, dict):
                    at = str((a.get("activation") or {}).get("type") or "").lower()
                    if at:
                        act_type = at
                        break

        if act_type == "legendary" or "legendary" in it_name.lower():
            sec_leg.append((it_name, desc))
        elif act_type == "reaction":
            sec_react.append((it_name, desc))
        elif act_type == "bonus":
            sec_bonus.append((it_name, desc))
        elif act_type == "action" or it_type == "weapon":
            sec_actions.append((it_name, desc))
        else:
            sec_traits.append((it_name, desc))

    # Build Markdown stat block
    sub_parts = f"{size_lbl} {ctype_str}"
    if alignment:
        sub_parts += f", {alignment}"
    md_lines = [
        "___",
        f"> ## {name}",
        f"> *{sub_parts} (CR {cr_str})*",
        "> ___",
        f"> - **Armor Class** {ac_line}",
        f"> - **Hit Points** {hp_line}",
        f"> - **Speed** {speed_line}",
        "> ___",
        "> |STR|DEX|CON|INT|WIS|CHA|",
        "> |:---:|:---:|:---:|:---:|:---:|:---:|",
        f"> |{'|'.join(ab_cells)}|",
        "> ___",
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
    md_lines.append(f"> - **Languages** {lang_s}")
    xp_lbl = f" ({xp:,} XP)" if xp else ""
    md_lines.append(f"> - **Challenge** {cr_str}{xp_lbl}")
    md_lines.append("> ___")

    def _emit(title: str | None, rows: list[tuple[str, str]]) -> None:
        if not rows:
            return
        if title:
            md_lines.append(f"> ### {title}")
        for rname, rdesc in rows:
            paras = [p.strip() for p in rdesc.split("\n\n") if p.strip()]
            if not paras:
                continue
            md_lines.append(f"> ***{rname}.*** {paras[0]}")
            for p in paras[1:]:
                md_lines.append(">")
                for subl in p.splitlines():
                    md_lines.append(f"> {subl}")
            md_lines.append(">")

    _emit(None, sec_traits)
    _emit("Actions", sec_actions)
    _emit("Bonus Actions", sec_bonus)
    _emit("Reactions", sec_react)
    _emit("Legendary Actions", sec_leg)
    while md_lines and md_lines[-1] == ">":
        md_lines.pop()

    top_cat = folder_path.split(" / ")[0] if folder_path else "General"
    if top_cat in {"Vehicles", "Mechs"} or "battle armor" in name.lower():
        ally_type = "Vehicle"
    elif top_cat in {"Robots", "Automata", "Sentinels"} or "drone" in name.lower():
        ally_type = "Drone"
    else:
        ally_type = "Monster"

    is_adversary = top_cat in {"Humanoid", "Trained"}
    summary = f"{sub_parts} (CR {cr_str}) — AC {ac_num}, HP {hp_max}, Speed {speed_line}."
    return {
        "name": name,
        "description": summary,
        "features": {
            "stat_block_only": True,
            "ally_type": ally_type,
            "cr": cr_str,
            "um5_monster": {
                "cr": cr_str,
                "category": top_cat,
                "is_adversary": is_adversary,
                "minion_ac": minion_ac,
                "minion_hp": minion_hp,
            },
            "stat_block_md": "\n".join(md_lines),
        },
        "reference": ref_book,
    }


def _parse_trait_deltas(name: str, body_md: str) -> dict:
    """Auto-extract simple mechanical deltas (AC, CR, HP/HD, resistances/immunities) from UM5 trait rules."""
    low = body_md.lower()
    ac_delta = 0
    m_ac = re.search(r"gains?\s+(?:a\s+)?\+(\d+)\s+bonus\s+to\s+ac|\+(\d+)\s+to\s+ac|ac\s+is\s+increased\s+by\s+(\d+)|increases?\s+its\s+ac\s+by\s+(\d+)", low)
    if m_ac:
        ac_delta = int(next(g for g in m_ac.groups() if g))

    cr_delta = 0
    m_cr = re.search(r"\bcr\s*\+\s*(\d+)\b", f"{name} {body_md}", re.I)
    if m_cr:
        cr_delta = int(m_cr.group(1))

    hp_per_hd = 0
    m_hp = re.search(r"\+(\d+)\s+(?:hp|hit\s+points?)\s+per\s+hit\s+di(?:e|ce)", low)
    if m_hp:
        hp_per_hd = int(m_hp.group(1))

    resistances: list[str] = []
    for m_r in re.finditer(
        r"resistance\s+to\s+(?!one\b|the\b|a\b|an\b|any\b|all\b)([a-z, ]{3,45}?)\s+damage|"
        r"damage\s+resistance\s+(?:to\s+)?(?!to\b|one\b|the\b|a\b|an\b|any\b|all\b)([a-z]+)",
        low,
    ):
        tok = (m_r.group(1) or m_r.group(2) or "").strip(" .,;")
        if tok and tok not in resistances:
            resistances.append(tok)

    immunities: list[str] = []
    for m_i in re.finditer(r"immunit(?:y|ies)\s+to\s+([a-z, ]{3,45}?)\s+damage|immune\s+to\s+([a-z, ]{3,40}?)\s+damage", low):
        tok = (m_i.group(1) or m_i.group(2) or "").strip(" .,;")
        if tok and tok not in immunities and "all" not in tok:
            immunities.append(tok)

    return {
        "ac_delta": ac_delta,
        "cr_delta": cr_delta,
        "hp_per_hd": hp_per_hd,
        "resistances": ", ".join(resistances),
        "immunities": ", ".join(immunities),
    }


def extract_traits() -> list[dict]:
    raw = json.loads((DUMP_DIR / "um5b_traits.json").read_text(encoding="utf-8"))
    folders = {v["_id"]: (v.get("name"), v.get("folder")) for k, v in raw.items() if k.startswith("!folders!")}
    out: list[dict] = []
    seen: set[str] = set()

    for k, v in raw.items():
        if not k.startswith("!items!"):
            continue
        nm = clean_name(v.get("name") or "")
        if not nm or nm.lower() in seen:
            continue
        seen.add(nm.lower())
        fp = _folder_path(v.get("folder"), folders)
        cat = fp.split(" / ")[-1] if fp else "Adversary Traits"
        cat_clean = {
            "Adversary Traits": "Adversary Trait",
            "Animyst Traits": "Animyst Trait",
            "Bespoke Customization": "Bespoke Customization",
            "Additional Equipment": "Additional Equipment",
            "Martial Disciplines": "Martial Discipline",
            "Antecendent Mutations": "Antecedent Mutation",
            "Grenades": "Grenade",
        }.get(cat, cat)

        desc = html_to_md(((v.get("system") or {}).get("description") or {}).get("value") or "")
        if not desc:
            continue
        deltas = _parse_trait_deltas(nm, desc)
        out.append({
            "name": nm,
            "description": f"{cat_clean}: {desc[:180]}",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": desc,
                "um5_trait": {
                    "category": cat_clean,
                    "body_md": desc,
                    **deltas,
                },
            },
            "reference": "UM5 Xenobestiary (Traits)",
        })

    # Add UM5 REDUX 1.2 Alien Adversary Traits (Konoe & Khitin) not present in Xenobestiary traits pack
    redux_extra_traits = [
        (
            "Alien: Konoe",
            "Adversary Trait",
            "A konoe possesses darkvision to 60 feet. It automatically knows the location of all creatures not underground within 30 feet and possesses all-around vision. A konoe is vulnerable to basic compounds, suffering ongoing damage each round in contact with high-pH substances until cleaned (saltwater 1, baking soda 3, bleach 5, sodium hydroxide 7). Whenever a konoe makes a melee attack, no matter the number of attacks it makes, it can make one additional melee attack as part of the same action.",
            {"ac_delta": 0, "cr_delta": 0, "hp_per_hd": 0, "resistances": "", "immunities": ""},
        ),
        (
            "Alien: Khitin",
            "Adversary Trait",
            "A khitin increases its ground speed to 40 feet, has darkvision out to 60 feet, possesses a climb speed of 25 feet, and gains a +1 bonus to AC from its chitinous exoskeleton.",
            {"ac_delta": 1, "cr_delta": 0, "hp_per_hd": 0, "resistances": "", "immunities": ""},
        ),
    ]
    for nm, cat_clean, desc, deltas in redux_extra_traits:
        if nm.lower() not in seen:
            seen.add(nm.lower())
            out.append({
                "name": nm,
                "description": f"{cat_clean}: {desc[:180]}",
                "features": {
                    "stat_block_only": True,
                    "ally_type": "Trait",
                    "stat_block_md": desc,
                    "um5_trait": {
                        "category": cat_clean,
                        "body_md": desc,
                        **deltas,
                    },
                },
                "reference": "UM5 REDUX 1.2 (Traits)",
            })

    out.sort(key=lambda x: (x["features"]["um5_trait"]["category"], x["name"].lower()))
    return out


def extract_actors_from_dump(dump_name: str, ref_book: str) -> list[dict]:
    raw = json.loads((DUMP_DIR / dump_name).read_text(encoding="utf-8"))
    folders = {v["_id"]: (v.get("name"), v.get("folder")) for k, v in raw.items() if k.startswith("!folders!")}
    # Index embedded items by actor id
    items_by_actor: dict[str, list[dict]] = {}
    for k, v in raw.items():
        if k.startswith("!actors.items!"):
            rest = k[len("!actors.items!"):]
            aid = rest.split(".", 1)[0]
            items_by_actor.setdefault(aid, []).append(v)

    results: list[dict] = []
    seen: set[str] = set()
    for k, v in raw.items():
        if not k.startswith("!actors!"):
            continue
        aid = v.get("_id") or k.split("!")[-1]
        fp = _folder_path(v.get("folder"), folders)
        # Preserve original item ordering when available
        ordered_items = []
        raw_item_map = {it.get("_id"): it for it in items_by_actor.get(aid, [])}
        for iid in v.get("items") or []:
            if iid in raw_item_map:
                ordered_items.append(raw_item_map.pop(iid))
        ordered_items.extend(raw_item_map.values())

        entry = convert_foundry_actor(v, ordered_items, fp, ref_book)
        if entry is None:
            continue
        nk = entry["name"].lower()
        if nk in seen:
            # Disambiguate rare duplicate names inside Xenobestiary using folder category
            cat = entry["features"]["um5_monster"]["category"]
            entry["name"] = f"{entry['name']} ({cat})"
            nk = entry["name"].lower()
        if nk not in seen:
            seen.add(nk)
            results.append(entry)
    results.sort(key=lambda x: x["name"].lower())
    return results


def main() -> None:
    # 1. Xenobestiary Monsters (preferred source on overlaps with REDUX 1.2)
    xeno_items = extract_actors_from_dump("um5b_antagonists.json", "UM5 Xenobestiary")
    xeno_names = {x["name"].strip().lower() for x in xeno_items}
    (OUT_UM5 / "monsters_xenobestiary.json").write_text(
        json.dumps({"style": STYLE_UM5, "kind": "abilities", "items": xeno_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote data/um5/monsters_xenobestiary.json: {len(xeno_items)} monsters")

    # 2. Adversary Traits & Customizations
    trait_items = extract_traits()
    (OUT_UM5 / "adversary_traits.json").write_text(
        json.dumps({"style": STYLE_UM5, "kind": "abilities", "items": trait_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote data/um5/adversary_traits.json: {len(trait_items)} traits/customizations")

    # 3. Clean UM5 REDUX 1.2 Antagonists (deduplicated against Xenobestiary) + preserve NeuroSpasta & Armoury in allies_library.json
    redux_items = extract_actors_from_dump("um5_redux_antagonists.json", "UM5 REDUX 1.2")
    redux_unique = [x for x in redux_items if x["name"].strip().lower() not in xeno_names]

    existing_allies = json.loads((OUT_UM5 / "allies_library.json").read_text(encoding="utf-8"))["items"]
    keep_other = [x for x in existing_allies if x.get("reference") != "UM5 REDUX 1.2"]
    # Also avoid name collisions between NeuroSpasta/Armoury and Xenobestiary only if same reference (different references coexist!)
    merged_allies = redux_unique + keep_other
    merged_allies.sort(key=lambda x: (x.get("reference") or "", x["name"].lower()))
    (OUT_UM5 / "allies_library.json").write_text(
        json.dumps({"style": STYLE_UM5, "kind": "abilities", "items": merged_allies}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(
        f"Updated data/um5/allies_library.json: {len(merged_allies)} entries "
        f"({len(redux_unique)} REDUX-unique + {len(keep_other)} NeuroSpasta/Armoury; "
        f"{len(redux_items) - len(redux_unique)} REDUX overlaps superseded by Xenobestiary)"
    )


if __name__ == "__main__":
    main()
