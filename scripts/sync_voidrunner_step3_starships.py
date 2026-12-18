"""Step 3 Voidrunner sync: Star Captain's Manual Fleet Roster & Escape from Death Planet Starships.

Updates/creates:
- data/voidrunner/starships.json: all Star Captain's Manual Ch. 4 Capital Starships + 9 Starfighters &
  Shuttlecraft + 6 Escape from Death Planet Appendix 2 Starships & Starfighters (all as `type: "Vehicle"`
  with full PHB-style `effects.stat_block_md` for Equipment, Allies & Stat Blocks, and Combat Tracker)
- data/voidrunner/combat_maneuvers.json: adds the 10 Ch. 3 Starfighter Basic Maneuvers from Star Captain's Manual
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_VR = REPO_ROOT / "data" / "voidrunner"
VR_PDFS = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up\Voidrunner")
SCM_PDF = VR_PDFS / "LEVELUP_Star-Captains-Manual_digital.pdf"
EFDP_PDF = VR_PDFS / "Adventures" / "LEVELUP_Escape-From-Death-Planet_Digital.pdf"

STYLE_VR = "Voidrunner"
REF_SCM = "Star Captain's Manual"
REF_EFDP = "Escape from Death Planet"


def clean_text(raw: str) -> str:
    s = raw.replace("\ufeff", "").replace("\xa0", " ")
    s = re.sub(r"-\s*\n\s*", "", s)
    s = re.sub(r"[ \t]+\n", "\n", s)
    return s


def strip_running_headers(page_text: str) -> str:
    lines = []
    for ln in page_text.splitlines():
        st = ln.strip()
        if st in {
            "Star Captain",
            "Star Captain,s Manual",
            "s Manual",
            "Chapter 4:  Fleet Roster",
            "Chapter 4: Fleet Roster",
            "Voidrunner’s Codex",
            "Voidrunner's Codex",
            "Appendix 2",
        }:
            continue
        if re.fullmatch(r"\d{1,3}", st):
            continue
        lines.append(ln)
    return "\n".join(lines)


def _collapse_paragraph(text: str) -> str:
    s = re.sub(r"-\s*\n\s*", "", text)
    s = re.sub(r"\s*\n\s*", " ", s)
    s = re.sub(r"\s{2,}", " ", s)
    return s.strip()


def _parse_capital_ship_blocks(full_text: str, reference: str) -> list[dict]:
    """Parse capital starship stat blocks (`ALL-CAPS NAME\\nGRADE N ...`) from continuous PDF text."""
    # Find every `GRADE <N> <TYPE> (<COST> CR)` line and grab the ship header directly above it
    grade_re = re.compile(r"(?m)^(GRADE\s+\d+\s+[^\n]+\([^)]+CR\))$")
    matches = list(grade_re.finditer(full_text))
    ships: list[dict] = []

    for idx, m in enumerate(matches):
        grade_line = m.group(1).strip()
        # Look immediately before m.start() for the ALL-CAPS ship name (may wrap 1-2 lines)
        before = full_text[: m.start()].rstrip("\n")
        before_lines = before.splitlines()
        name_lines: list[str] = []
        k = len(before_lines) - 1
        while k >= 0 and len(name_lines) < 3:
            cand = before_lines[k].strip()
            if not cand:
                if name_lines:
                    break
                k -= 1
                continue
            # All-caps (allowing digits, spaces, quotes, apostrophes, hyphens, slashes)
            if cand == cand.upper() and re.search(r"[A-Z]{2,}", cand) and not cand.startswith("SPECIAL") and not cand.startswith("WEAPON"):
                name_lines.insert(0, cand)
                k -= 1
            else:
                break

        raw_upper_name = " ".join(name_lines).strip()
        # Also look for title-cased heading in narrative right above the ALL-CAPS name if available
        # (gives nice capitalization like "All-Master Class Transport" or "T’loth “Little Thorn” Class Corvette")
        title_name = _title_case_ship(raw_upper_name)
        # Search up to 15 lines above k for a matching title-case line
        norm_upper = re.sub(r"[^a-z0-9]", "", raw_upper_name.lower())
        narrative_lines: list[str] = []
        title_idx = None
        for back in range(k, max(-1, k - 25), -1):
            ln = before_lines[back].strip()
            norm_ln = re.sub(r"[^a-z0-9]", "", ln.lower())
            if norm_ln and norm_ln == norm_upper:
                title_name = ln
                title_idx = back
                break
        if title_idx is not None:
            narrative_lines = [ln.strip() for ln in before_lines[title_idx + 1 : k + 1] if ln.strip()]

        # Determine where this stat block ends: right before the NEXT ship's narrative/title (or end of text)
        block_start = m.end()
        if idx + 1 < len(matches):
            next_m = matches[idx + 1]
            # Walk back from next_m.start() past next ship's ALL-CAPS name AND its narrative title
            next_before = full_text[block_start : next_m.start()].rstrip("\n")
            nb_lines = next_before.splitlines()
            # Strip trailing ALL-CAPS name of next ship
            end_i = len(nb_lines)
            while end_i > 0 and not nb_lines[end_i - 1].strip():
                end_i -= 1
            next_caps: list[str] = []
            while end_i > 0 and len(next_caps) < 3:
                cand = nb_lines[end_i - 1].strip()
                if cand and cand == cand.upper() and re.search(r"[A-Z]{2,}", cand) and not cand.startswith("SPECIAL"):
                    next_caps.insert(0, cand)
                    end_i -= 1
                else:
                    break
            next_norm = re.sub(r"[^a-z0-9]", "", " ".join(next_caps).lower())
            # Also trim next ship's title + narrative intro directly preceding its ALL-CAPS name
            for back in range(end_i - 1, max(-1, end_i - 25), -1):
                ln = nb_lines[back].strip()
                norm_ln = re.sub(r"[^a-z0-9]", "", ln.lower())
                if norm_ln and norm_ln == next_norm:
                    end_i = back
                    break
            block_text = "\n".join(nb_lines[:end_i]).strip()
        else:
            block_text = full_text[block_start:].strip()

        ship = _format_capital_ship(title_name, grade_line, _collapse_paragraph("\n".join(narrative_lines)), block_text, reference)
        if ship:
            ships.append(ship)

    return ships


def _title_case_ship(s: str) -> str:
    def _cap_token(tok: str) -> str:
        if tok.upper() in {"IWS", "TBH", "FTL", "AI"}:
            return tok.upper()
        # Handle leading quotes/hyphens/apostrophes cleanly
        parts = re.split(r"([\"“”'’\-])", tok)
        return "".join(p.capitalize() if (p and p not in "\"“”'’-") else p for p in parts)

    return " ".join(_cap_token(w) for w in s.split())


def _format_capital_ship(name: str, grade_line: str, narrative: str, block: str, reference: str) -> dict | None:
    # Extract cost from grade_line: "GRADE 3 CARGO SHIP (22,000 CR)"
    m_grade = re.match(r"^GRADE\s+(\d+)\s+(.+?)\s*\(([^)]+)\)$", grade_line, re.I)
    grade_num = m_grade.group(1) if m_grade else "?"
    role_str = m_grade.group(2).strip().title() if m_grade else "Starship"
    cost_raw = m_grade.group(3).strip() if m_grade else "—"
    cost = re.sub(r"\bCR\b", "cr", cost_raw, flags=re.I)

    # Split block into major sections
    sec_re = re.compile(r"(?im)^(DEFENSES|PROPULSION|DECKS\s*&\s*SYSTEMS|WEAPON\s+MOUNTS|SPECIAL\s+PROPERTIES)\s*$")
    sec_matches = list(sec_re.finditer(block))
    sections: dict[str, str] = {}
    if sec_matches:
        sections["HEADER"] = block[: sec_matches[0].start()].strip()
        for si, sm in enumerate(sec_matches):
            key = re.sub(r"\s+", " ", sm.group(1).upper())
            end_pos = sec_matches[si + 1].start() if si + 1 < len(sec_matches) else len(block)
            sections[key] = block[sm.end() : end_pos].strip()
    else:
        sections["HEADER"] = block

    hdr = _collapse_paragraph(sections.get("HEADER", ""))
    def_txt = sections.get("DEFENSES", "")
    prop_txt = sections.get("PROPULSION", "")
    decks_txt = sections.get("DECKS & SYSTEMS", "")
    wpn_txt = sections.get("WEAPON MOUNTS", "")
    spec_txt = sections.get("SPECIAL PROPERTIES", "")

    # Pull key stats cleanly
    m_hp = re.search(r"\bHP\s+([\d,]+)", def_txt)
    hp_str = m_hp.group(1) if m_hp else "—"
    m_ac = re.search(r"\bAC\s+([^\n;]+)", def_txt)
    ac_str = _collapse_paragraph(m_ac.group(1)) if m_ac else "—"
    m_sh = re.search(r"\bShields\s+([^\n;]+)", def_txt)
    sh_str = _collapse_paragraph(m_sh.group(1)) if m_sh else "0"
    m_rc = re.search(r"\bRecharge\s+([^\n;]+)", def_txt)
    rc_str = _collapse_paragraph(m_rc.group(1)) if m_rc else "none"
    m_hk = re.search(r"\bHacking\s+DC\s+(\d+)", def_txt)
    hk_str = m_hk.group(1) if m_hk else "—"
    m_sv = re.search(r"Saving Throws\s+([^\n]+)", def_txt)
    sv_str = _collapse_paragraph(m_sv.group(1)) if m_sv else "—"
    m_res = re.search(r"Damage Resistances\s+([^\n]+)", def_txt)
    res_str = _collapse_paragraph(m_res.group(1)) if m_res else "—"
    m_imm = re.search(r"Damage Immunities\s+([^\n]+)", def_txt)
    imm_str = _collapse_paragraph(m_imm.group(1)) if m_imm else "—"
    m_cimm = re.search(r"Condition Immunities\s+(.+)$", def_txt, re.S)
    cimm_str = _collapse_paragraph(m_cimm.group(1)) if m_cimm else "—"

    m_imp = re.search(r"Impulse Speed\s+([^\n]+)", prop_txt)
    imp_str = _collapse_paragraph(m_imp.group(1)) if m_imp else "—"
    m_ftl = re.search(r"FTL Speed\s+([^\n]+)", prop_txt)
    ftl_str = _collapse_paragraph(m_ftl.group(1)) if m_ftl else "—"

    # Parse STR / DEX / CON / WIS ability values (4 pairs like "38 (+14)")
    abils = re.findall(r"(\d+\s*\([+-]?[\d.]+\))", prop_txt)
    if len(abils) < 4:
        abils = ["—", "—", "—", "—"]

    # Parse Crew / Size / Supply / Cargo from header
    m_crew = re.search(r"Crew\s+([^;]+)", hdr)
    crew_str = m_crew.group(1).strip() if m_crew else "—"
    m_size = re.search(r"Size\s+([^;]+)", hdr)
    size_str = m_size.group(1).strip() if m_size else "—"
    m_sup = re.search(r"Supply\s+([^;]+)", hdr)
    sup_str = m_sup.group(1).strip() if m_sup else "—"
    m_cargo = re.search(r"Cargo\s+([^;\n]+?)(?:\s+Officers Available|\s+Gear Available|$)", hdr)
    cargo_str = m_cargo.group(1).strip() if m_cargo else "—"

    # Parse Weapon Mounts (`› ...`)
    wpn_entries: list[str] = []
    if wpn_txt:
        raw_wpns = re.split(r"(?m)^\s*[›•]\s*", wpn_txt)
        for rw in raw_wpns:
            rw_c = _collapse_paragraph(rw)
            if rw_c and rw_c != "—":
                wpn_entries.append(rw_c)

    # Parse Special Properties (sentences starting with Bold-style title `Title. Body`)
    spec_entries: list[str] = []
    if spec_txt:
        # Join lines while preserving paragraph breaks before capitalized "Prop Name."
        spec_lines = [ln.strip() for ln in spec_txt.splitlines() if ln.strip()]
        cur = ""
        for ln in spec_lines:
            if re.match(r"^[A-Z0-9][A-Za-z0-9'’\- ]{1,32}\.\s+[A-Z]", ln) and cur:
                spec_entries.append(_collapse_paragraph(cur))
                cur = ln
            else:
                cur = (cur + "\n" + ln) if cur else ln
        if cur:
            spec_entries.append(_collapse_paragraph(cur))

    # Build clean PHB-style stat_block_md (parse_combat_stats reads Armor Class & Hit Points cleanly!)
    md_lines = [
        "___",
        f"> ## {name}",
        f"> *Grade {grade_num} {role_str} (Cost: {cost})*",
        "> ___",
        f"> - **Armor Class** {ac_str}",
        f"> - **Hit Points** {hp_str}",
        f"> - **Shields** {sh_str} (Recharge: {rc_str}) · **Hacking DC** {hk_str}",
        f"> - **Speed** Impulse {imp_str} · FTL {ftl_str}",
        f"> - **Crew** {crew_str} · **Size** {size_str} · **Supply** {sup_str} · **Cargo** {cargo_str}",
        "> ___",
        "> |STR|DEX|CON|WIS|",
        "> |:---:|:---:|:---:|:---:|",
        f"> |{abils[0]}|{abils[1]}|{abils[2]}|{abils[3]}|",
        "> ___",
        f"> - **Saving Throws** {sv_str}",
    ]
    if res_str and res_str != "—":
        md_lines.append(f"> - **Damage Resistances** {res_str}")
    if imm_str and imm_str != "—":
        md_lines.append(f"> - **Damage Immunities** {imm_str}")
    if cimm_str and cimm_str != "—":
        md_lines.append(f"> - **Condition Immunities** {cimm_str}")
    if decks_txt:
        decks_clean = _collapse_paragraph(decks_txt)
        md_lines.append(f"> - **Decks & Systems** {decks_clean}")
    if wpn_entries:
        md_lines.append("> ___")
        md_lines.append("> ### Weapon Mounts")
        for we in wpn_entries:
            m_w = re.match(r"^([^.]+)\.\s*(.*)$", we)
            if m_w:
                md_lines.append(f"> ***{m_w.group(1)}.*** {m_w.group(2)}")
            else:
                md_lines.append(f"> - {we}")
    if spec_entries:
        md_lines.append("> ___")
        md_lines.append("> ### Special Properties")
        for se in spec_entries:
            m_s = re.match(r"^([^.]+)\.\s*(.*)$", se)
            if m_s:
                md_lines.append(f"> ***{m_s.group(1)}.*** {m_s.group(2)}")
            else:
                md_lines.append(f"> {se}")

    summary = f"Grade {grade_num} {role_str} — AC {ac_str}, HP {hp_str}, Shields {sh_str}, Impulse {imp_str}, FTL {ftl_str}, Crew {crew_str}."
    desc = (f"{narrative}\n\n{summary}" if narrative else summary).strip()

    return {
        "name": name,
        "type": "Vehicle",
        "value": cost,
        "weight": size_str,
        "effects": {
            "summary": summary,
            "ally_type": "Vehicle",
            "stat_block_md": "\n".join(md_lines),
        },
        "description": desc,
        "is_container": False,
        "is_equipable": False,
        "is_consumable": False,
        "is_attunable": False,
        "reference": reference,
    }


def _make_small_craft(
    name: str,
    craft_type: str,
    cost: str,
    crew: str,
    speed: str,
    hp: str,
    ac: str,
    save: str,
    narrative: str,
    weapons: list[str],
    reference: str,
) -> dict:
    md_lines = [
        "___",
        f"> ## {name}",
        f"> *{craft_type} (Cost: {cost})*",
        "> ___",
        f"> - **Armor Class** {ac}",
        f"> - **Hit Points** {hp}",
        f"> - **Speed** {speed}",
        f"> - **Crew** {crew} · **Saving Throw** {save}",
    ]
    if weapons:
        md_lines.append("> ___")
        md_lines.append("> ### Weapon Mounts")
        for w in weapons:
            m_w = re.match(r"^([^.]+)\.\s*(.*)$", w)
            if m_w:
                md_lines.append(f"> ***{m_w.group(1)}.*** {m_w.group(2)}")
            else:
                md_lines.append(f"> - {w}")
    summary = f"{craft_type} — AC {ac}, HP {hp}, Speed {speed}, Crew {crew}, Save {save}."
    desc = (f"{narrative}\n\n{summary}" if narrative else summary).strip()
    return {
        "name": name,
        "type": "Vehicle",
        "value": cost,
        "weight": "Starfighter / Shuttle",
        "effects": {
            "summary": summary,
            "ally_type": "Vehicle",
            "stat_block_md": "\n".join(md_lines),
        },
        "description": desc,
        "is_container": False,
        "is_equipable": False,
        "is_consumable": False,
        "is_attunable": False,
        "reference": reference,
    }


def sync_starships() -> int:
    # 1. Star Captain's Manual Fleet Roster Capital Ships (pp. 100-158, 0-based 99-157)
    scm_doc = pymupdf.open(SCM_PDF)
    scm_text = "\n".join(strip_running_headers(scm_doc[pg].get_text("text")) for pg in range(99, 158))
    scm_doc.close()
    scm_capital = _parse_capital_ship_blocks(scm_text, REF_SCM)

    # 2. Star Captain's Manual 9 Starfighters & Shuttlecraft (pp. 159-161)
    scm_small = [
        _make_small_craft(
            "Bossman Class Cargo Shuttle", "Cargo Shuttle", "750 cr", "3", "Slow", "180", "10 + Dex", "Constitution",
            "Bare-bones sublight cargo shuttle with space for over 15 tons of cargo and twin turbo fusion engines (no FTL, no passenger seating).",
            [], REF_SCM,
        ),
        _make_small_craft(
            "D'hanga \"Vulture\" Class Bomber", "Starfighter Bomber", "1,200 cr", "1", "Average", "130", "12 + Dex", "Dexterity",
            "One-man heavy bomber armed with F'zah cluster bombs and feared by naval capital ship crews.",
            [
                "Light assault cannon. Ranged Weapon Attack: 1f, short range, assault. Hit: 14 (4d6) piercing damage.",
                "2x single torpedo launcher. Ranged Weapon Attack: 1f, medium range, ammunition (1), salvo. Hit: 55 (5d20) force damage. Capital ships or ground targets only; both torpedoes can launch in one attack action.",
            ], REF_SCM,
        ),
        _make_small_craft(
            "Razorback Class Starfighter", "Starfighter", "1,000 cr", "1", "Average", "100", "12 + Dex", "Dexterity",
            "Swift standard one-man starfighter armed with dual plasma cannons and a proton torpedo launcher.",
            [
                "Dual plasma cannon. Ranged Weapon Attack: 1f, short range, assault. Hit: 14 (4d6) fire damage.",
                "Single torpedo launcher. Ranged Weapon Attack: 1f, medium range, ammunition (1), salvo. Hit: 55 (5d20) force damage.",
            ], REF_SCM,
        ),
        _make_small_craft(
            "Rombdah Class Shuttle", "Heavy Cargo Shuttle", "650 cr", "2", "Slow", "200", "10 + Dex", "Constitution",
            "Sturdy, brick-shaped heavy shuttle with cargo space for over 30 tons.",
            [], REF_SCM,
        ),
        _make_small_craft(
            "Rook Class Dropship", "Troop Dropship", "650 cr", "2", "Slow", "130", "10 + Dex", "Constitution",
            "Orbital troop/equipment dropship with space for 10 marines; descends from orbit to ground in under 3 minutes.",
            [], REF_SCM,
        ),
        _make_small_craft(
            "Shashta \"Harbinger\" Class Assault Craft", "Boarding Shuttle", "900 cr", "2", "Slow", "150", "10 + Dex", "Constitution",
            "Armored boarding shuttle carrying 10 soldiers with four powerful ion engines for rapid target closure.",
            [], REF_SCM,
        ),
        _make_small_craft(
            "Skylark Class Shuttle", "Utility Shuttle", "750 cr", "1", "Average", "120", "12 + Dex", "Dexterity",
            "Popular workhorse sublight shuttle with space for 6 passengers, 1 pilot, and nearly 8 tons of cargo.",
            [], REF_SCM,
        ),
        _make_small_craft(
            "Vak \"Raven\" Class Starfighter", "Interceptor Starfighter", "1,100 cr", "1", "Fast", "90", "14 + Dex", "Dexterity",
            "Ominous, razor-fast interceptor armed with dual railguns.",
            [
                "Dual railguns. Ranged Weapon Attack: 1f, short range, assault. Hit: 14 (4d6) piercing damage.",
            ], REF_SCM,
        ),
        _make_small_craft(
            "Vosh Kalush Class Shuttle", "Armed Shuttle", "1,000 cr", "2", "Slow", "120", "10 + Dex", "Constitution",
            "Graceful micro-ion shuttle carrying 4 passengers and 2 pilots, lightly armed with a forward starlance.",
            [
                "Light starlance. Ranged Weapon Attack: 1f, short range, assault. Hit: 14 (4d6) radiant damage.",
            ], REF_SCM,
        ),
    ]

    # 3. Escape from Death Planet Appendix 2: 3 Capital Ships/Stations (pp. 65-68) + 3 Starfighters (p. 64)
    efdp_doc = pymupdf.open(EFDP_PDF)
    efdp_text = "\n".join(strip_running_headers(efdp_doc[pg].get_text("text")) for pg in range(64, 68))
    efdp_doc.close()
    efdp_capital = _parse_capital_ship_blocks(efdp_text, REF_EFDP)

    efdp_small = [
        _make_small_craft(
            "Orrigan's Claw Starfighter", "Pirate Starfighter", "1,000 cr", "1", "Fast", "100", "12 + Dex", "Dexterity",
            "Fast pirate starfighter flown by Orrigan's Claw raiders, outfitted with a light blaster cannon and sonic torpedo.",
            [
                "Light blaster cannon. Ranged Weapon Attack: 1f, short range, assault. Hit: 14 (4d6) fire damage.",
                "Single sonic torpedo launcher. Ranged Weapon Attack: 1f, medium range, ammunition (1), salvo. Hit: 55 (5d20) thunder/sonic damage.",
            ], REF_EFDP,
        ),
        _make_small_craft(
            "Unity's Joy Starfighter", "Defense Starfighter", "1,000 cr", "1", "Average", "150", "12 + Dex", "Dexterity",
            "Durable defense starfighter launched from the mining ship Unity's Joy.",
            [
                "Light assault cannon. Ranged Weapon Attack: 1f, short range, assault. Hit: 14 (4d6) piercing damage.",
                "Single torpedo launcher. Ranged Weapon Attack: 1f, medium range, ammunition (1), salvo. Hit: 55 (5d20) force damage.",
            ], REF_EFDP,
        ),
        _make_small_craft(
            "Imperium Starfighter", "Imperial Starfighter", "1,100 cr", "1", "Fast", "120", "11 + Dex", "Dexterity",
            "Standard fast starfighter deployed from Imperium warships such as the IWS Edict.",
            [
                "Light blaster cannon. Ranged Weapon Attack: 1f, short range, assault. Hit: 14 (4d6) fire damage.",
                "Single torpedo launcher. Ranged Weapon Attack: 1f, medium range, ammunition (2), salvo. Hit: 55 (5d20) force damage.",
            ], REF_EFDP,
        ),
    ]

    all_ships = scm_capital + scm_small + efdp_capital + efdp_small
    # Deduplicate by (name, reference)
    dedup: dict[tuple[str, str], dict] = {}
    for s in all_ships:
        k = (s["name"].strip().lower(), s["reference"].lower())
        if k not in dedup:
            dedup[k] = s
    out_items = sorted(dedup.values(), key=lambda x: (x["reference"], x["name"].lower()))

    out_p = OUT_VR / "starships.json"
    out_p.write_text(
        json.dumps({"style": STYLE_VR, "kind": "equipment", "items": out_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(
        f"Wrote {out_p.relative_to(REPO_ROOT)}: {len(out_items)} starships & starfighters "
        f"(SCM capital={len(scm_capital)}, SCM small={len(scm_small)}, EFDP capital={len(efdp_capital)}, EFDP small={len(efdp_small)})"
    )
    return len(out_items)


def sync_starfighter_basic_maneuvers() -> int:
    cm_path = OUT_VR / "combat_maneuvers.json"
    d = json.loads(cm_path.read_text(encoding="utf-8"))
    items: list[dict] = list(d.get("items", []))
    existing = {(x["name"].strip().lower(), (x.get("reference") or "").strip().lower()) for x in items}

    basic = [
        ("Bug Out", "Action + Move", "You know you cannot win. Turning your ship, you gun the engines and attempt to escape. Use your action and your move action to leave the sector, exiting the combat."),
        ("Combine Mecha", "BA (Formation)", "Only starfighters with the mecha property may perform this maneuver or join this formation, combining into a single mecha-type capital ship with a grade equal to the number of ships in the formation divided by 5, combined HP, highest AC, a single Bridge deck crewed by all pilots, and all constituent weapons. If any pilot breaks formation, the formation ends and damage taken is divided evenly among the ships."),
        ("Desperate Dodge", "Reaction", "As an enemy unleashes its weapons at you, use your reaction to force the attacker to make their attack at disadvantage. You may not attack until the end of your next turn."),
        ("Emergency Repairs", "Action", "Attemptable by any creature aboard a starfighter. Make an Engineering check: your starfighter gains temporary hit points equal to your roll (lost when you next land or dock). Alternatively, make a DC 15 Engineering check to repair a critical malfunction."),
        ("Evasive Action", "Action", "Focus your efforts on surviving the hail of fire. Until the beginning of your next turn, attacks made against you have disadvantage, and attacks made by or from your starfighter also have disadvantage."),
        ("Full Throttle", "Action", "Push your ship's engines to reach unsustainable speeds. Until the end of your turn, your ship's speed improves by 1 category (Slow → Average, or Average → Fast) to a maximum of Fast."),
        ("Hide (Starfighter)", "Action", "Hide in an asteroid field or debris field (requires a cluttered combat zone). Make a Stealth check; any pilot with a passive Perception lower than your result may not attack you."),
        ("Jockey For Position", "BA", "Choose a starfighter in the same combat zone and make a Space Vehicles check opposed by theirs. On a success, gain an expertise die when attacking your target until the start of your next turn; on a failure, your target gains an expertise die when attacking you until the end of their next turn."),
        ("Launch/Dock", "Action", "Launch your fighter, or land or dock it at a landing pad, airlock, docking bay, hangar, or solid surface capable of supporting its weight within the same combat zone."),
        ("Wingman", "Action", "Select an allied starfighter operating in the same combat zone to protect. Attacks against your wingman are made at disadvantage, while attacks against you are made at advantage."),
    ]

    added = 0
    for nm, act, desc in basic:
        k = (nm.lower(), REF_SCM.lower())
        if k in existing:
            continue
        items.append({
            "name": nm,
            "tier": "0",
            "tradition": "Starfighter Basic",
            "exertion": "0",
            "activation": act,
            "description": "**Prerequisite:** Piloting a starfighter (no combat tradition required).\n\n" + desc,
            "reference": REF_SCM,
        })
        existing.add(k)
        added += 1

    cm_path.write_text(
        json.dumps({"style": STYLE_VR, "kind": "combat_maneuvers", "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {cm_path.relative_to(REPO_ROOT)}: {len(items)} maneuvers (+{added} Starfighter Basic)")
    return len(items)


def main() -> None:
    sync_starships()
    sync_starfighter_basic_maneuvers()


if __name__ == "__main__":
    main()
