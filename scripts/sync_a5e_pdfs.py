"""Extract verified Level Up: A5e & Voidrunner catalogs from PDFs via PyMuPDF.

Produces:
- data/a5e/monsters_mm2.json       (Monstrous Menagerie II — Standard, Elite, Horde, Heroic w/ per-level powers)
- data/a5e/maneuvers_gpg.json      (Gate Pass Gazette Annuals 2022–2025, Issues #0–#46, merged w/ Foundry)
- data/a5e/spells_gpg.json         (Gate Pass Gazette Annuals 2022–2025, Issues #0–#46, merged w/ Foundry)
- data/voidrunner/monsters.json    (Voidrunner's Codex Ch. 8 Alien Bestiary & NPCs + Alpha Star Magazine #2)
- Also extracts exact OGL Section 15 copyright notices for data/a5e/OGL.txt & data/voidrunner/OGL.txt.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
import pymupdf as fitz

PDF_BASE = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up")
REPO_ROOT = Path(__file__).resolve().parents[1]
SCRATCH_DIR = Path(
    r"C:\Users\jeskr\.gemini\antigravity-cli\brain\9dd4a58d-1931-45ae-b31e-470aaa042c6f\scratch"
)
OUT_A5E = REPO_ROOT / "data" / "a5e"
OUT_VR = REPO_ROOT / "data" / "voidrunner"

STYLE_A5E = "Level Up: Advanced 5e"
STYLE_VR = "Voidrunner"

# ---------------------------------------------------------------------------
# Shared geometry-aware two-column PDF text extraction & cleanup
# ---------------------------------------------------------------------------

_LIGATURE_FIX_RE = re.compile(r"\b([A-Za-z]*(?:ffi|ffl|fi|fl))[ \t]+([a-z])")
_FF_EXCLUDE = {
    "off", "staff", "cliff", "stiff", "bluff", "buff", "cuff", "fluff",
    "gruff", "huff", "muff", "puff", "ruff", "scuff", "skiff", "sniff",
    "snuff", "stuff", "tariff", "sheriff", "plaintiff", "bailiff", "mastiff",
    "whiff", "spiff", "biff", "tiff", "riff", "jiff", "quaff", "chaff",
    "gaff", "scoff", "doff", "toff",
}
_FF_SPLIT_RE = re.compile(r"\b([A-Za-z]*ff)[ \t]+([a-z]{2,})")


def _fix_ff(m: re.Match) -> str:
    w1, w2 = m.group(1), m.group(2)
    if w1.lower() in _FF_EXCLUDE:
        return m.group(0)
    return w1 + w2


def clean_pdf_text(text: str) -> str:
    s = (text or "").replace("\u00ad", "").replace("\u200b", "").replace("\ufb01", "fi").replace("\ufb02", "fl").replace("\ufb00", "ff").replace("\ufb03", "ffi").replace("\ufb04", "ffl")
    s = s.replace("\u00a0", " ")
    s = _LIGATURE_FIX_RE.sub(r"\1\2", s)
    s = _FF_SPLIT_RE.sub(_fix_ff, s)
    # De-hyphenate word splits across line breaks
    s = re.sub(r"([a-z])-\n([a-z])", r"\1\2", s)
    return s


def extract_page_columns(page: fitz.Page, *, header_y: float = 42.0, footer_y_margin: float = 38.0) -> list[str]:
    """Read a two-column RPG PDF page in strict visual reading order (left col top→bottom, right col top→bottom).

    Filters running headers, footers, page numbers, and decorative side letter tabs.
    Returns ordered text lines.
    """
    w = page.rect.width
    h = page.rect.height
    mid_x = w * 0.48
    blocks = page.get_text("dict").get("blocks", [])

    left_items: list[tuple[float, float, str]] = []
    right_items: list[tuple[float, float, str]] = []
    full_items: list[tuple[float, float, str]] = []

    for b in blocks:
        if b.get("type") != 0:
            continue
        x0, y0, x1, y1 = b["bbox"]
        if y1 < header_y or y0 > (h - footer_y_margin):
            continue
        # Skip thin outer-edge letter tabs (e.g. "A", "B", "C")
        if (x1 < 36 or x0 > w - 36) and (x1 - x0) < 35:
            continue

        # Collect block lines preserving inline text
        b_lines: list[tuple[float, float, str]] = []
        for ln in b.get("lines", []):
            lx0, ly0, lx1, ly1 = ln["bbox"]
            if ly1 < header_y or ly0 > (h - footer_y_margin):
                continue
            txt = "".join(sp.get("text", "") for sp in ln.get("spans", []))
            txt = re.sub(r"[ \t]+", " ", txt).strip()
            if not txt:
                continue
            b_lines.append((ly0, lx0, txt))
        if not b_lines:
            continue

        # Full-width block (e.g., banner title or 2-column table) vs left/right column
        span_w = x1 - x0
        if span_w > w * 0.56 and x0 < w * 0.35 and x1 > w * 0.65:
            full_items.extend(b_lines)
        elif (x0 + x1) / 2.0 < mid_x:
            left_items.extend(b_lines)
        else:
            right_items.extend(b_lines)

    # Sort lines within each column by y0 (quantized to 2pt to merge same-row split columns like "NAME   CHALLENGE X")
    def _merge_same_row(items: list[tuple[float, float, str]]) -> list[tuple[float, str]]:
        if not items:
            return []
        items.sort(key=lambda t: (round(t[0] / 3.0), t[1]))
        merged: list[tuple[float, str]] = []
        cur_y = items[0][0]
        cur_parts = [items[0][2]]
        for y, x, txt in items[1:]:
            if abs(y - cur_y) <= 3.5:
                cur_parts.append(txt)
            else:
                merged.append((cur_y, " ".join(cur_parts)))
                cur_y = y
                cur_parts = [txt]
        merged.append((cur_y, " ".join(cur_parts)))
        return merged

    full_m = _merge_same_row(full_items)
    left_m = _merge_same_row(left_items)
    right_m = _merge_same_row(right_items)

    # Top full-width items (above columns), then left col, then right col, then bottom full-width items
    col_min_y = min([y for y, _ in left_m + right_m], default=h)
    top_full = [t for y, t in full_m if y <= col_min_y + 10]
    bot_full = [t for y, t in full_m if y > col_min_y + 10]

    raw_lines = top_full + [t for _, t in left_m] + [t for _, t in right_m] + bot_full
    # Filter stray running headers/footers that slipped inside margins
    cleaned: list[str] = []
    for ln in raw_lines:
        s = clean_pdf_text(ln).strip()
        if not s:
            continue
        if re.fullmatch(r"\d{1,3}(?:\s+\d{1,3})*|[A-Z]", s):
            continue
        if s in {"Monstrous Menagerie II", "Voidrunner's Codex", "Chapter 8: Alien Bestiary", "Appendix B: Heroic Monsters"}:
            continue
        cleaned.append(s)
    return cleaned


def join_wrapped_lines(lines: list[str]) -> str:
    """Join wrapped PDF lines into clean paragraphs while preserving bullet points and section headers."""
    out: list[str] = []
    buf: list[str] = []

    def _flush():
        if buf:
            txt = " ".join(buf)
            txt = re.sub(r"([a-z])-\s+([a-z])", r"\1\2", txt)
            txt = re.sub(r"\s+", " ", txt).strip()
            if txt:
                out.append(txt)
            buf.clear()

    for ln in lines:
        s = ln.strip()
        if not s:
            _flush()
            continue
        if s.startswith(("•", "- ", "* ")):
            _flush()
            buf.append("- " + s.lstrip("•-* ").strip())
        elif re.match(r"^(?:Level\s+\d+|TABLE:|Cast at Higher Levels|Rare:)", s):
            _flush()
            buf.append(s)
        else:
            if buf and buf[-1].endswith("-"):
                buf[-1] = buf[-1][:-1] + s
            else:
                buf.append(s)
    _flush()
    return "\n\n".join(out)


# ---------------------------------------------------------------------------
# 1. A5e & Voidrunner Monster Stat Block Extractor (MoMe II + Voidrunner)
# ---------------------------------------------------------------------------

_CHALLENGE_ONLY_RE = re.compile(
    r"^(?:BASE\s+)?CHALLENGE\s+([0-9]+(?:/[0-9]+)?|\d+/\d+|—|-)\s*$"
)
_CHALLENGE_HDR_RE = re.compile(
    r"^([A-Z][A-Z0-9'’ ,\-/():]+?)\s+(?:BASE\s+)?CHALLENGE\s+([0-9]+(?:/[0-9]+)?|\d+/\d+|—|-)\s*$"
)
_TYPE_XP_RE = re.compile(
    r"^((?:ELITE\s+|HORDE\s+|HEROIC\s+|LEGENDARY\s+)*"
    r"(?:TINY|SMALL|MEDIUM|LARGE|HUGE|GARGANTUAN|TITANIC)"
    r"(?:\s+OR\s+(?:TINY|SMALL|MEDIUM|LARGE|HUGE|GARGANTUAN|TITANIC))?"
    r"(?:\s+[A-Z][A-Z ,/()'’\-]*)?)(?:\s+([0-9,]+\s*XP))?\s*$"
)
_SECTION_HEADINGS = {
    "ACTIONS": "Actions",
    "BONUS ACTIONS": "Bonus Actions",
    "REACTIONS": "Reactions",
    "LEGENDARY ACTIONS": "Legendary Actions",
    "LAIR ACTIONS": "Lair Actions",
    "HEROIC FEATURES": "Heroic Features",
    "VILLAIN ACTIONS": "Villain Actions",
}
_STAT_STOP_PREFIXES = (
    "Combat",
    "Legends and Lore",
    "Signs",
    "Behavior",
    "Names",
    "Sample Names",
    "Treasure",
    "Encounters",
    "False Rumor",
)
_META_FIELD_PREFIXES = (
    "AC ", "Armor Class ", "HP ", "Hit Points ", "Speed ", "Initiative ",
    "Proficiency ", "Saving Throws ", "Skills ",
    "Damage Vulnerabilities ", "Damage Resistances ", "Damage Immunities ",
    "Condition Immunities ", "Senses ", "Languages ",
)


def _title_case_monster_name(raw: str) -> str:
    # Smart title-case keeping small connectors lowercase unless first word
    small = {"of", "the", "in", "on", "and", "or", "a", "an", "to", "for", "with", "at", "by", "from"}
    words = raw.strip().split()
    out = []
    for i, w in enumerate(words):
        lw = w.lower()
        if i > 0 and lw in small:
            out.append(lw)
        elif "-" in w:
            out.append("-".join(p.capitalize() for p in w.split("-")))
        elif w.startswith("(") and len(w) > 1:
            out.append("(" + w[1:].capitalize())
        else:
            out.append(w.capitalize())
    return " ".join(out)


def _parse_statblock_lines(
    raw_name: str,
    cr_str: str,
    type_line: str,
    xp_str: str,
    body_lines: list[str],
    ref_book: str,
    *,
    force_role: str | None = None,
    heroic_lines: list[str] | None = None,
    variant_notes: list[str] | None = None,
) -> dict | None:
    name = _title_case_monster_name(raw_name) if raw_name.isupper() else raw_name.strip()
    type_up = type_line.upper()

    monster_role = force_role or "standard"
    if not force_role:
        if "HORDE" in type_up:
            monster_role = "horde"
        elif "ELITE" in type_up:
            monster_role = "elite"
        elif "HEROIC" in type_up:
            monster_role = "heroic"
    is_legendary = "LEGENDARY" in type_up

    # Parse meta fields vs ability scores vs feature paragraphs
    ac_val = ""
    hp_val = ""
    speed_val = ""
    init_val = ""
    prof_val = ""
    saves_val = ""
    skills_val = ""
    vuln_val = ""
    res_val = ""
    imm_val = ""
    cimm_val = ""
    senses_val = ""
    lang_val = ""
    abilities = ["10 (+0)"] * 6

    # Walk body_lines to extract header block and feature sections
    idx = 0
    n = len(body_lines)

    # Collect top stat lines until we hit traits or ACTIONS
    top_lines: list[str] = []
    ab_nums_found = False

    # First locate ability score values: look for 6 score(mod) tokens like `18 (+4)`
    ab_pair_re = re.compile(r"(\d{1,2})\s*\(([+–−-]?\d+)\)")
    ab_line_indices: set[int] = set()
    ab_found_pairs: list[str] = []
    for i, ln in enumerate(body_lines[:28]):
        if ln.strip() in _SECTION_HEADINGS:
            break
        # Check if line is just STR DEX CON INT WIS CHA headers
        toks = ln.upper().split()
        if toks and all(t in {"STR", "DEX", "CON", "INT", "WIS", "CHA"} for t in toks):
            ab_line_indices.add(i)
            continue
        pairs = ab_pair_re.findall(ln)
        if pairs and len(ab_found_pairs) < 6:
            # Make sure it's mostly ability tokens (not HP/Initiative)
            stripped_pairs = ab_pair_re.sub("", ln)
            stripped_pairs = re.sub(r"\b(?:STR|DEX|CON|INT|WIS|CHA)\b", "", stripped_pairs, flags=re.I).strip(" ,;.")
            if not stripped_pairs:
                for sc, md in pairs:
                    md_clean = md.replace("–", "-").replace("−", "-")
                    if not md_clean.startswith(("+", "-")):
                        md_clean = f"+{md_clean}"
                    ab_found_pairs.append(f"{sc} ({md_clean})")
                ab_line_indices.add(i)
                if len(ab_found_pairs) >= 6:
                    abilities = ab_found_pairs[:6]
                    ab_nums_found = True

    # Now parse labeled fields before traits begin
    current_field: str | None = None
    fields: dict[str, list[str]] = {}
    trait_start_idx = n

    field_keys = [
        ("Armor Class", ("AC ", "Armor Class ")),
        ("Hit Points", ("HP ", "Hit Points ")),
        ("Speed", ("Speed ",)),
        ("Initiative", ("Initiative ",)),
        ("Proficiency", ("Proficiency ",)),
        ("Saving Throws", ("Saving Throws ",)),
        ("Skills", ("Skills ",)),
        ("Damage Vulnerabilities", ("Damage Vulnerabilities ",)),
        ("Damage Resistances", ("Damage Resistances ",)),
        ("Damage Immunities", ("Damage Immunities ",)),
        ("Condition Immunities", ("Condition Immunities ",)),
        ("Senses", ("Senses ",)),
        ("Languages", ("Languages ",)),
    ]

    for i, ln in enumerate(body_lines):
        if i in ab_line_indices:
            current_field = None
            continue
        s = ln.strip()
        if not s:
            continue
        if s in _SECTION_HEADINGS:
            trait_start_idx = i
            break
        matched_key = None
        matched_rest = ""
        for fk, prefixes in field_keys:
            for pfx in prefixes:
                if s.startswith(pfx):
                    matched_key = fk
                    matched_rest = s[len(pfx):].strip()
                    break
            if matched_key:
                break
        if matched_key:
            current_field = matched_key
            fields.setdefault(matched_key, []).append(matched_rest)
        elif current_field is not None:
            # Does this look like the start of a Trait (`Trait Name. Description...`)?
            if current_field == "Languages" or re.match(r"^[A-Z][A-Za-z'’\-/ ]{1,45}(?:\s*\([^)]+\))?\.\s+[A-Z]", s):
                # Continuation of Languages only if lowercase or starts with telepathy/understands/can't
                if current_field == "Languages" and (s[0].islower() or s.startswith("(")):
                    fields[current_field].append(s)
                else:
                    trait_start_idx = i
                    break
            else:
                fields[current_field].append(s)
        else:
            # First non-field line after AC/HP/abilities -> traits start here!
            if fields:
                trait_start_idx = i
                break

    def _fjoin(k: str) -> str:
        raw = " ".join(fields.get(k, []))
        raw = re.sub(r"([a-z])-\s+([a-z])", r"\1\2", raw)
        return re.sub(r"\s+", " ", raw).strip()

    ac_val = _fjoin("Armor Class")
    hp_val = _fjoin("Hit Points")
    speed_val = _fjoin("Speed")
    init_val = _fjoin("Initiative")
    prof_val = _fjoin("Proficiency")
    saves_val = _fjoin("Saving Throws")
    skills_val = _fjoin("Skills")
    vuln_val = _fjoin("Damage Vulnerabilities")
    res_val = _fjoin("Damage Resistances")
    imm_val = _fjoin("Damage Immunities")
    cimm_val = _fjoin("Condition Immunities")
    senses_val = _fjoin("Senses")
    lang_val = _fjoin("Languages") or "—"

    if not ac_val or not hp_val:
        return None

    # Parse feature sections from trait_start_idx onwards
    sections: list[tuple[str | None, list[str]]] = []
    cur_sec: str | None = None
    cur_lines: list[str] = []
    for ln in body_lines[trait_start_idx:]:
        s = ln.strip()
        if not s:
            continue
        if s in _SECTION_HEADINGS:
            if cur_lines:
                sections.append((cur_sec, cur_lines))
                cur_lines = []
            cur_sec = _SECTION_HEADINGS[s]
        else:
            cur_lines.append(s)
    if cur_lines:
        sections.append((cur_sec, cur_lines))

    # Format feature blocks cleanly (detect `Feature Name. Body...` and `Level N: Feature Name. Body...`)
    feat_start_re = re.compile(
        r"^((?:Level\s+\d+(?:\s*[-–]\s*\d+)?:\s*)?[A-Z][A-Za-z0-9'’\-/ ]{1,55}(?:\s*\([^)]{1,45}\))?)\.\s+(.+)$"
    )

    def _format_feature_lines(flines: list[str]) -> list[str]:
        entries: list[tuple[str | None, list[str]]] = []
        for fl in flines:
            m = feat_start_re.match(fl)
            # Avoid false splitting mid-sentence on "Hit:", "Rating than...", or sentence starters
            if (
                m
                and not m.group(1).startswith((
                    "Hit", "On a", "If ", "When ", "While ", "At ", "The ", "Each ", "A ", "An ",
                    "In ", "For ", "Otherwise", "Rating ", "Additionally", "This ", "That ",
                ))
            ):
                entries.append((m.group(1).strip(), [m.group(2).strip()]))
            elif entries:
                if entries[-1][1][-1].endswith("-"):
                    entries[-1][1][-1] = entries[-1][1][-1][:-1] + fl
                else:
                    entries[-1][1].append(fl)
            else:
                entries.append((None, [fl]))
        md_out: list[str] = []
        for fname, fparts in entries:
            body = re.sub(r"\s+", " ", " ".join(fparts)).strip()
            body = re.sub(r"([a-z])-\s+([a-z])", r"\1\2", body)
            if fname:
                md_out.append(f"> ***{fname}.*** {body}")
            else:
                md_out.append(f"> {body}")
            md_out.append(">")
        return md_out

    # Format subtitle nicely
    sub_clean = _title_case_monster_name(type_line)
    # Fix case of role words
    if monster_role == "heroic" and "Heroic" not in sub_clean:
        sub_clean = f"Heroic {sub_clean}"
    elif monster_role == "elite" and "Elite" not in sub_clean:
        sub_clean = f"Elite {sub_clean}"
    elif monster_role == "horde" and "Horde" not in sub_clean:
        sub_clean = f"Horde {sub_clean}"

    md_lines = [
        "___",
        f"> ## {name}",
        f"> *{sub_clean} (CR {cr_str})*",
        "> ___",
        f"> - **Armor Class** {ac_val}",
        f"> - **Hit Points** {hp_val}",
        f"> - **Speed** {speed_val or '30 ft.'}",
    ]
    if init_val:
        md_lines.append(f"> - **Initiative** {init_val}")
    md_lines.extend([
        "> ___",
        "> |STR|DEX|CON|INT|WIS|CHA|",
        "> |:---:|:---:|:---:|:---:|:---:|:---:|",
        f"> |{'|'.join(abilities)}|",
        "> ___",
    ])
    if prof_val:
        md_lines.append(f"> - **Proficiency** {prof_val}")
    if saves_val:
        md_lines.append(f"> - **Saving Throws** {saves_val}")
    if skills_val:
        md_lines.append(f"> - **Skills** {skills_val}")
    if vuln_val:
        md_lines.append(f"> - **Damage Vulnerabilities** {vuln_val}")
    if res_val:
        md_lines.append(f"> - **Damage Resistances** {res_val}")
    if imm_val:
        md_lines.append(f"> - **Damage Immunities** {imm_val}")
    if cimm_val:
        md_lines.append(f"> - **Condition Immunities** {cimm_val}")
    if senses_val:
        md_lines.append(f"> - **Senses** {senses_val}")
    md_lines.append(f"> - **Languages** {lang_val}")
    if xp_str:
        md_lines.append(f"> - **Challenge** {cr_str} ({xp_str})")
    elif monster_role == "heroic":
        md_lines.append(f"> - **Base Challenge** {cr_str} (Heroic — +1 CR per 2 monster levels)")
    else:
        md_lines.append(f"> - **Challenge** {cr_str}")
    md_lines.append("> ___")

    for sec_title, sec_lines in sections:
        if sec_title:
            md_lines.append(f"> ### {sec_title}")
        md_lines.extend(_format_feature_lines(sec_lines))

    if variant_notes:
        md_lines.append("> ### Variant Modifications")
        md_lines.extend(_format_feature_lines(variant_notes))

    if heroic_lines:
        md_lines.append("> ### Heroic Advancement")
        # Preserve per-level features cleanly
        h_entries: list[tuple[str | None, list[str]]] = []
        lvl_re = re.compile(r"^(Level\s+\d+(?:\s*[-–]\s*\d+)?:\s*[^.]{2,60}|Heroic\s+[A-Za-z ]{2,40})\.\s*(.*)$")
        for hl in heroic_lines:
            if hl.strip().upper() == "HEROIC FEATURES":
                continue
            m = lvl_re.match(hl)
            if m:
                h_entries.append((m.group(1).strip(), [m.group(2).strip()] if m.group(2).strip() else []))
            elif h_entries:
                if h_entries[-1][1] and h_entries[-1][1][-1].endswith("-"):
                    h_entries[-1][1][-1] = h_entries[-1][1][-1][:-1] + hl
                else:
                    h_entries[-1][1].append(hl)
            else:
                h_entries.append((None, [hl]))
        for hname, hparts in h_entries:
            hbody = re.sub(r"\s+", " ", " ".join(hparts)).strip()
            hbody = re.sub(r"([a-z])-\s+([a-z])", r"\1\2", hbody)
            if hname:
                md_lines.append(f"> ***{hname}.*** {hbody}")
            elif hbody:
                md_lines.append(f"> {hbody}")
            md_lines.append(">")

    while md_lines and md_lines[-1] == ">":
        md_lines.pop()

    # Extract short AC/HP ints for summary
    m_ac = re.search(r"(\d+)", ac_val)
    m_hp = re.search(r"(\d+)", hp_val)
    ac_num = m_ac.group(1) if m_ac else "?"
    hp_num = m_hp.group(1) if m_hp else "?"
    ally_type = "Monster"
    if "BEAST" in type_up and cr_str in {"0", "1/8", "1/4", "1/2", "1", "2"} and monster_role == "standard":
        ally_type = "Pet" if cr_str in {"0", "1/8"} and any(s in type_up for s in ("TINY", "SMALL")) else "Companion"

    summary = f"{sub_clean} (CR {cr_str}) — AC {ac_num}, HP {hp_num}, Speed {speed_val or '30 ft.'}."
    return {
        "name": name,
        "description": summary,
        "features": {
            "stat_block_only": True,
            "ally_type": ally_type,
            "cr": cr_str,
            "a5e_monster": {
                "cr": cr_str,
                "monster_role": monster_role,
                "legendary": is_legendary,
            },
            "stat_block_md": "\n".join(md_lines),
        },
        "reference": ref_book,
    }


_VARIANT_HDR_RE = re.compile(
    r"^(?:[A-Z]\s+)?(?:([A-Z][A-Za-z'’ \-]{1,42})\s+)?Variant:\s*(.*)$"
)

# Regexes to extract mechanical overrides from A5e/Voidrunner variant paragraphs
_VAR_CR_XP_RE = re.compile(
    r"(?:equivalent\s+to\s+two\s+CR\s+|is\s+(?:a\s+)?CR\s+|Challenge\s+(?:Rating\s+)?)([0-9]+(?:/[0-9]+)?)"
    r"(?:\s+(?:horde|elite|heroic)\s+monster|\s+monsters?|\s+encounters?)?"
    r"(?:\s*\(([0-9,]+\s*XP)\))?",
    re.I,
)
_VAR_HP_RE = re.compile(
    r"(?:has|with)\s+(\d{1,4}\s*\([^)]{3,45}\)|\d{1,4})\s+hit\s+points",
    re.I,
)
_VAR_AC_RE = re.compile(
    r"\b(?:AC|Armor Class)\s+(\d{1,2}(?:\s*\([^)]{2,30}\))?)",
)
_VAR_SIZE_RE = re.compile(
    r"\b(?:It\s+is|is\s+a)\s+(Tiny|Small|Medium|Large|Huge|Gargantuan|Titanic)\b",
)


def _extract_variant_overrides(joined_v: str, base_cr: str, base_role: str) -> dict:
    """Parse CR, XP, HP, AC, Size, and Role overrides from a variant paragraph."""
    role = base_role
    if re.search(r"is a heroic monster|HEROIC FEATURES|Heroic Hit Dice|starts at monster level", joined_v, re.I):
        role = "heroic"
    elif re.search(r"is an elite monster", joined_v, re.I):
        role = "elite"
    elif re.search(r"\bhorde monster\b", joined_v, re.I):
        role = "horde"

    cr = base_cr
    xp = ""
    m_cr = _VAR_CR_XP_RE.search(joined_v)
    if m_cr:
        cr = m_cr.group(1).strip()
        xp = (m_cr.group(2) or "").strip()

    hp = ""
    m_hp = _VAR_HP_RE.search(joined_v)
    if m_hp:
        hp = re.sub(r"\s+", " ", m_hp.group(1)).strip()

    ac = ""
    m_ac = _VAR_AC_RE.search(joined_v)
    if m_ac:
        ac = re.sub(r"\s+", " ", m_ac.group(1)).strip()

    size = ""
    m_sz = _VAR_SIZE_RE.search(joined_v)
    if m_sz:
        size = m_sz.group(1).strip()

    return {"role": role, "cr": cr, "xp": xp, "hp": hp, "ac": ac, "size": size}


def _apply_overrides_to_stat_lines(stat_lines: list[str], ov: dict) -> list[str]:
    """Apply HP/AC overrides directly onto cloned base stat_lines before formatting."""
    out = list(stat_lines)
    if ov["ac"]:
        for idx, ln in enumerate(out[:14]):
            if ln.startswith(("AC ", "Armor Class ")):
                out[idx] = f"AC {ov['ac']}"
                break
    if ov["hp"]:
        for idx, ln in enumerate(out[:14]):
            if ln.startswith(("HP ", "Hit Points ")):
                out[idx] = f"HP {ov['hp']}"
                break
    return out


def _apply_overrides_to_type_line(type_line: str, ov: dict) -> str:
    res = type_line
    if ov["size"]:
        res = re.sub(
            r"\b(?:TINY|SMALL|MEDIUM|LARGE|HUGE|GARGANTUAN|TITANIC)\b",
            ov["size"].upper(),
            res,
            count=1,
            flags=re.I,
        )
    return res


def _build_variant_from_fallback_md(
    v_name: str,
    base_item: dict,
    v_lines: list[str],
    ref_book: str,
) -> dict:
    """Build a standalone variant entry when the base stat block lives in another book (e.g. MM1 Ancient Dragon -> MM2 Great Wyrm)."""
    base_md = base_item["features"]["stat_block_md"]
    base_meta = base_item["features"].get("a5e_monster") or {}
    base_cr = str(base_meta.get("cr") or base_item["features"].get("cr") or "0")
    base_role = str(base_meta.get("monster_role") or "standard")
    joined_v = re.sub(r"([a-z])-\s+([a-z])", r"\1\2", " ".join(v_lines))
    ov = _extract_variant_overrides(joined_v, base_cr, base_role)

    lines = base_md.splitlines()
    new_lines: list[str] = []
    for ln in lines:
        if ln.startswith("> ## "):
            new_lines.append(f"> ## {v_name}")
        elif ln.startswith("> *") and "(CR " in ln:
            sub = ln[3:-1]
            if ov["size"]:
                sub = re.sub(r"\b(?:Tiny|Small|Medium|Large|Huge|Gargantuan|Titanic)\b", ov["size"], sub, count=1)
            if ov["role"] == "elite" and not sub.lower().startswith("elite "):
                sub = f"Elite {sub}"
            elif ov["role"] == "horde" and not sub.lower().startswith("horde "):
                sub = f"Horde {sub}"
            elif ov["role"] == "heroic" and not sub.lower().startswith("heroic "):
                sub = f"Heroic {sub}"
            sub = re.sub(r"\(CR\s+[^)]+\)", f"(CR {ov['cr']})", sub)
            new_lines.append(f"> *{sub}*")
        elif ov["ac"] and ln.startswith("> - **Armor Class** "):
            new_lines.append(f"> - **Armor Class** {ov['ac']}")
        elif ov["hp"] and ln.startswith("> - **Hit Points** "):
            new_lines.append(f"> - **Hit Points** {ov['hp']}")
        elif ln.startswith("> - **Challenge** ") and (ov["cr"] != base_cr or ov["xp"]):
            xp_part = f" ({ov['xp']})" if ov["xp"] else ""
            new_lines.append(f"> - **Challenge** {ov['cr']}{xp_part}")
        else:
            new_lines.append(ln)

    # Append formatted variant modifications
    new_lines.append(">")
    new_lines.append(f"> ### Variant Modifications (from {base_item['name']})")
    feat_re = re.compile(r"^([A-Z][A-Za-z0-9'’\-/ ]{1,55}(?:\s*\([^)]{1,45}\))?)\.\s+(.+)$")
    entries: list[tuple[str | None, list[str]]] = []
    for vl in v_lines:
        m = feat_re.match(vl)
        if m and not m.group(1).startswith(("Hit", "On a", "If ", "When ", "While ", "At ", "The ", "Each ", "A ", "An ", "In ", "For ", "Otherwise", "It ", "This ", "That ")):
            entries.append((m.group(1).strip(), [m.group(2).strip()]))
        elif entries:
            if entries[-1][1][-1].endswith("-"):
                entries[-1][1][-1] = entries[-1][1][-1][:-1] + vl
            else:
                entries[-1][1].append(vl)
        else:
            entries.append((None, [vl]))
    for fn, fparts in entries:
        body = re.sub(r"([a-z])-\s+([a-z])", r"\1\2", re.sub(r"\s+", " ", " ".join(fparts))).strip()
        if fn:
            new_lines.append(f"> ***{fn}.*** {body}")
        elif body:
            new_lines.append(f"> {body}")
        new_lines.append(">")
    while new_lines and new_lines[-1] == ">":
        new_lines.pop()

    summary_ac = re.search(r"(\d+)", ov["ac"]).group(1) if ov["ac"] and re.search(r"(\d+)", ov["ac"]) else "?"
    summary_hp = re.search(r"(\d+)", ov["hp"]).group(1) if ov["hp"] and re.search(r"(\d+)", ov["hp"]) else "?"
    role_prefix = f"{ov['role'].title()} " if ov["role"] in {"elite", "horde", "heroic"} else ""
    summary = f"{role_prefix}Variant of {base_item['name']} (CR {ov['cr']}) — AC {summary_ac}, HP {summary_hp}."
    return {
        "name": v_name,
        "description": summary,
        "features": {
            "stat_block_only": True,
            "ally_type": "Monster",
            "cr": ov["cr"],
            "a5e_monster": {
                "cr": ov["cr"],
                "monster_role": ov["role"],
                "legendary": bool(base_meta.get("legendary", False)),
            },
            "stat_block_md": "\n".join(new_lines),
        },
        "reference": ref_book,
    }


def extract_bestiary_pdf(
    pdf_path: Path,
    start_page: int,
    end_page: int,
    ref_book: str,
    *,
    header_y: float = 42.0,
    fallback_bases: dict[str, dict] | None = None,
) -> list[dict]:
    """Extract all monster stat blocks (plus Heroic/Elite variants) from an A5e/Voidrunner bestiary PDF."""
    doc = fitz.open(pdf_path)
    all_lines: list[tuple[int, str]] = []
    for pno in range(start_page - 1, min(end_page, len(doc))):
        cols = extract_page_columns(doc[pno], header_y=header_y)
        for ln in cols:
            all_lines.append((pno + 1, ln))
    doc.close()

    # Find every stat block start:
    # Case A: single line `NAME CHALLENGE X`
    # Case B: two lines `NAME` (all caps) followed by `CHALLENGE X`
    starts: list[tuple[int, str, str, str, str, int]] = []
    i = 0
    total = len(all_lines)
    while i < total:
        _, ln = all_lines[i]
        m_only = _CHALLENGE_ONLY_RE.match(ln)
        m_ch = None if m_only else _CHALLENGE_HDR_RE.match(ln)
        raw_nm = ""
        cr_tok = ""
        start_i = i
        next_i = i + 1

        if m_ch:
            raw_nm = m_ch.group(1).strip()
            cr_tok = m_ch.group(2).strip()
        elif m_only and i >= 1:
            prev_ln = all_lines[i - 1][1].strip()
            # Previous line should be an ALL-CAPS monster name (possibly wrapping across 2 lines)
            if prev_ln and prev_ln.isupper() and len(prev_ln) <= 75 and not prev_ln.endswith("."):
                raw_nm = prev_ln
                start_i = i - 1
                if i >= 2:
                    prev2 = all_lines[i - 2][1].strip()
                    if (
                        prev2
                        and prev2.isupper()
                        and len(prev2) <= 45
                        and prev2 not in _SECTION_HEADINGS
                        and not prev2.endswith(("XP", "."))
                        and not re.match(r"^(?:STR|AC|HP|CHALLENGE|BASE)\b", prev2)
                    ):
                        # Only join if prev2 is clearly part of a 2-line ALL-CAPS monster title
                        if len(prev_ln.split()) <= 3 and len(prev2.split()) <= 3 and not _TYPE_XP_RE.match(prev2):
                            raw_nm = f"{prev2} {prev_ln}"
                            start_i = i - 2
                cr_tok = m_only.group(1).strip()

        if raw_nm and next_i < total:
            # Handle 2-line Heroic names where line 2 sits between "NAME BASE CHALLENGE X" and "HEROIC SIZE TYPE"
            # e.g. "CANINE BASE CHALLENGE 1/4" -> "COMPANION" -> "HEROIC MEDIUM BEAST"
            is_base_cr = "BASE CHALLENGE" in ln.upper()
            ty_idx = next_i
            m_ty = _TYPE_XP_RE.match(all_lines[ty_idx][1])
            if not m_ty and ty_idx + 1 < total:
                peek_nm2 = all_lines[ty_idx][1].strip()
                if peek_nm2.isupper() and len(peek_nm2) <= 40 and not peek_nm2.startswith(("AC ", "HP ")):
                    m_ty_after = _TYPE_XP_RE.match(all_lines[ty_idx + 1][1])
                    if m_ty_after:
                        raw_nm = f"{raw_nm} {peek_nm2}"
                        ty_idx = ty_idx + 1
                        m_ty = m_ty_after
            body_idx = ty_idx + 1
            if not m_ty and ty_idx + 1 < total:
                comb = all_lines[ty_idx][1] + " " + all_lines[ty_idx + 1][1]
                m_ty = _TYPE_XP_RE.match(comb)
                body_idx = ty_idx + 2
            # Require either an XP token OR a HEROIC / BASE CHALLENGE header (prevents false matches on prose)
            if m_ty and (m_ty.group(2) or is_base_cr or "HEROIC" in m_ty.group(1).upper()):
                type_str = m_ty.group(1).strip()
                xp_tok = (m_ty.group(2) or "").strip()
                if is_base_cr and "HEROIC" not in type_str.upper():
                    type_str = f"HEROIC {type_str}"
                # Check if creature type wrapped onto the next line (e.g. "MONSTROSITY (TITAN)" before "AC ...")
                if body_idx < total:
                    peek = all_lines[body_idx][1].strip()
                    if (
                        peek
                        and peek.isupper()
                        and not peek.startswith(("AC ", "HP ", "STR", "ACTIONS"))
                        and not _CHALLENGE_HDR_RE.match(peek)
                        and len(peek) <= 50
                    ):
                        type_str = f"{type_str} {peek}"
                        body_idx += 1
                starts.append((start_i, raw_nm, cr_tok, type_str, xp_tok, body_idx))
                i = body_idx
                continue
        i += 1

    monsters: list[dict] = []
    seen_names: set[str] = set()
    # Keep parsed base blueprints by lowercase name so variants referencing an earlier monster in the same PDF resolve cleanly
    parsed_bases: dict[str, tuple[str, str, str, list[str], str]] = {}

    for idx_s, (s_i, raw_name, cr_str, type_line, xp_str, body_start) in enumerate(starts):
        next_s = starts[idx_s + 1][0] if idx_s + 1 < len(starts) else total
        chunk = [all_lines[k][1] for k in range(body_start, next_s)]

        # Pass 1: Extract the base stat block lines (stopping cleanly at Combat / Variant / narrative lore)
        stat_lines: list[str] = []
        j = 0
        seen_actions_or_traits = False
        while j < len(chunk):
            ln = chunk[j]
            if ln in _SECTION_HEADINGS:
                seen_actions_or_traits = True
            if _VARIANT_HDR_RE.match(ln):
                break
            if ln in _STAT_STOP_PREFIXES or re.match(r"^(?:Legends and Lore|.+ Encounters|.+ Signs|.+ Behavior|Sample Names|Monster Signs)$", ln):
                break
            if seen_actions_or_traits and len(stat_lines) > 12:
                if (
                    re.match(r"^[A-Z][A-Za-z'’\-]+(?:\s+(?:of|the|in|and|or|[A-Z][A-Za-z'’\-]+)){0,4}$", ln)
                    and ln not in _SECTION_HEADINGS
                    and not ln.startswith(("AC ", "HP ", "Speed ", "Initiative ", "Proficiency ", "Saving ", "Skills ", "Damage ", "Condition ", "Senses ", "Languages ", "Level "))
                    and j + 1 < len(chunk)
                    and len(chunk[j + 1]) > 32
                    and not re.match(r"^(?:Level\s+\d+|[A-Z][A-Za-z'’\- ]+\.)", chunk[j + 1])
                ):
                    break
            stat_lines.append(ln)
            j += 1

        base_entry = _parse_statblock_lines(raw_name, cr_str, type_line, xp_str, stat_lines, ref_book)
        if base_entry is None:
            continue

        base_role = base_entry["features"]["a5e_monster"]["monster_role"]
        nm_key = base_entry["name"].lower()
        parsed_bases[nm_key] = (cr_str, type_line, xp_str, stat_lines, base_role)
        if nm_key not in seen_names:
            seen_names.add(nm_key)
            monsters.append(base_entry)

        # Pass 2: Scan the ENTIRE chunk (including after Combat!) for ALL `Variant:` blocks
        variant_chunks: list[tuple[str, str, list[str]]] = []
        v_idx = 0
        while v_idx < len(chunk):
            m_var = _VARIANT_HDR_RE.match(chunk[v_idx])
            if not m_var:
                v_idx += 1
                continue
            explicit_base = (m_var.group(1) or "").strip()
            var_title = (m_var.group(2) or "").strip()
            v_idx += 1
            if not var_title and v_idx < len(chunk):
                var_title = chunk[v_idx].strip()
                v_idx += 1
            # Clean stray trailing/leading punctuation or page-tab artifact
            var_title = re.sub(r"\s+", " ", var_title).strip()
            v_lines: list[str] = []
            saw_heroic_intro = False
            in_heroic_feats = False
            while v_idx < len(chunk):
                vln = chunk[v_idx]
                if _VARIANT_HDR_RE.match(vln):
                    break
                if vln.strip().upper() == "HEROIC FEATURES":
                    in_heroic_feats = True
                    v_lines.append(vln)
                    v_idx += 1
                    continue
                if "heroic monster" in vln.lower() or "following heroic features" in vln.lower():
                    saw_heroic_intro = True
                if vln in _STAT_STOP_PREFIXES or re.match(r"^(?:Legends and Lore|Sample Encounters|.+ Encounters|.+ Signs|.+ Behavior|Sample Names|Monster Signs)$", vln):
                    break
                # Stop at a sidebar or new monster family heading (e.g. "Nülda gold", "Dragons", "Fey Dragon")
                # Never break while waiting for HEROIC FEATURES right after heroic intro, or on Level N: lines.
                if (
                    v_lines
                    and not (saw_heroic_intro and not in_heroic_feats)
                    and not re.match(r"^(?:Level\s+\d+|Heroic\s+|The\s+|It\s+|When\s+|While\s+|Once\s+|As\s+|At\s+|Each\s+|A\s+|An\s+|Instead\s+|In\s+|If\s+|For\s+|Some\s+|Any\s+|All\s+|On\s+|Until\s+|You\s+|Creatures\s+|Actions|Bonus|Reactions|Traits|Legendary)", vln)
                    and re.match(r"^[A-Z][A-Za-züé'’\-]+(?:\s+(?:of|the|in|and|or|[A-Za-z'’\-]+)){0,3}$", vln)
                    and not vln.endswith((".", ":", ",", ";"))
                    and vln not in _SECTION_HEADINGS
                ):
                    if v_idx + 1 < len(chunk):
                        nxt = chunk[v_idx + 1].strip()
                        if nxt.upper() != "HEROIC FEATURES" and not re.match(r"^(?:Level\s+\d+|Heroic\s+)", nxt):
                            # Look ahead to confirm we aren't just skipping a running family header mid-sentence
                            if v_lines[-1].endswith((".", "!", "?", ")")):
                                break
                v_lines.append(vln)
                v_idx += 1
            if var_title and v_lines:
                variant_chunks.append((explicit_base, var_title, v_lines))

        # Emit ALL concrete variants (Heroic, Elite, Horde, AND Standard) with overrides applied!
        for explicit_base, v_title, v_lines in variant_chunks:
            v_clean_name = v_title.strip()
            if not v_clean_name or len(v_clean_name) > 70 or v_clean_name.lower() in seen_names:
                continue
            # Skip purely meta-guidance sections like "Other Corpses"
            if v_clean_name.lower() in {"other corpses"}:
                continue

            joined_v = re.sub(r"([a-z])-\s+([a-z])", r"\1\2", " ".join(v_lines))

            # Resolve base monster: explicit prefix in current PDF -> explicit prefix in fallback (MM1) -> preceding base
            resolved_pdf_base = None
            resolved_fallback = None
            if explicit_base:
                eb_low = explicit_base.lower()
                if eb_low in parsed_bases:
                    resolved_pdf_base = parsed_bases[eb_low]
                elif fallback_bases and eb_low in fallback_bases:
                    resolved_fallback = fallback_bases[eb_low]
                else:
                    # Try fuzzy suffix/prefix match in parsed_bases or fallback_bases
                    for k, val in parsed_bases.items():
                        if k == eb_low or k.endswith(f" {eb_low}") or eb_low in k:
                            resolved_pdf_base = val
                            break
                    if resolved_pdf_base is None and fallback_bases:
                        for k, val in fallback_bases.items():
                            if k == eb_low or eb_low in k:
                                resolved_fallback = val
                                break

            if resolved_fallback is not None:
                v_entry = _build_variant_from_fallback_md(v_clean_name, resolved_fallback, v_lines, ref_book)
            else:
                b_cr, b_type, b_xp, b_stat_lines, b_role = resolved_pdf_base or (cr_str, type_line, xp_str, stat_lines, base_role)
                ov = _extract_variant_overrides(joined_v, b_cr, b_role)
                ov_stat_lines = _apply_overrides_to_stat_lines(b_stat_lines, ov)
                ov_type = _apply_overrides_to_type_line(b_type, ov)
                ov_xp = ov["xp"] or (b_xp if ov["cr"] == b_cr else "")
                is_heroic_section = bool(re.search(r"HEROIC FEATURES|Heroic Hit Dice|Heroic Proficiency", joined_v, re.I))
                if is_heroic_section:
                    v_entry = _parse_statblock_lines(
                        v_clean_name, ov["cr"], ov_type, ov_xp, ov_stat_lines, ref_book,
                        force_role=ov["role"],
                        heroic_lines=v_lines,
                    )
                else:
                    v_entry = _parse_statblock_lines(
                        v_clean_name, ov["cr"], ov_type, ov_xp, ov_stat_lines, ref_book,
                        force_role=ov["role"],
                        variant_notes=v_lines,
                    )
            if v_entry:
                seen_names.add(v_entry["name"].lower())
                monsters.append(v_entry)

    return monsters


# ---------------------------------------------------------------------------
# 2. Gate Pass Gazette Annuals 2022–2025 Full-Book Maneuver & Spell Scanner
# ---------------------------------------------------------------------------

_GPG_ANNUALS = [
    ("GPG Annual 2022", r"Gate Pass Gazette\GPG_Annual_2022_bookmarked.pdf"),
    ("GPG Annual 2023", r"Gate Pass Gazette\GPG_Annual2023.pdf"),
    ("GPG Annual 2024", r"Gate Pass Gazette\GPG_Annual2024_Digital.pdf"),
    ("GPG Annual 2025", r"Gate Pass Gazette\Level_Up_Gate_Pass_Gazette_Annual_2025_(A5E).pdf"),
]

_MAN_DEG_RE = re.compile(
    r"^([1-5])(?:st|nd|rd|th)[-– ]degree\s+([A-Z][A-Za-z'’, \-]+?)\s+(action|bonus action|reaction)(?:\s*\((stance)\))?\s*$",
    re.I,
)
_MAN_NAME_PTS_RE = re.compile(r"^(.+?)\s*\((\d+(?:[-–]\d+)?|special|varies|variable)\s*(?:points?|pt\.?)?\)\s*$", re.I)

def _norm_key(name: str) -> str:
    k = name.replace("’", "'").replace("‘", "'").strip().lower()
    k = re.sub(r"\s+", " ", k)
    return k

_SPELL_LVL_RE = re.compile(
    r"^(Cantrip|([1-9])(?:st|nd|rd|th)[-– ]level)\s*\(([^)]+)\)\s*$",
    re.I,
)
_PRIMARY_SCHOOLS = {
    "abjuration", "conjuration", "divination", "enchantment",
    "evocation", "illusion", "necromancy", "transmutation",
}


def _build_page_to_issue_map(doc: fitz.Document) -> dict[int, str]:
    """Map 1-based PDF page number -> 'Gate Pass Gazette #N' using TOC bookmarks."""
    toc = doc.get_toc()
    markers: list[tuple[int, str]] = []
    for lvl, title, page in toc:
        m = re.search(r"(?:Gate Pass Gazette|GPG|Issue)\s*#?\s*(\d+)", title, re.I)
        if m and lvl == 1:
            markers.append((page, f"Gate Pass Gazette #{m.group(1)}"))
    markers.sort()
    mapping: dict[int, str] = {}
    for p in range(1, len(doc) + 1):
        cur = ""
        for mp, label in markers:
            if p >= mp:
                cur = label
            else:
                break
        mapping[p] = cur
    return mapping


def extract_gpg_maneuvers_and_spells() -> tuple[list[dict], list[dict]]:
    # Load Foundry-verified GPG items first (canonical base)
    fg_man = json.loads((SCRATCH_DIR / "foundry_gpg_maneuvers.json").read_text(encoding="utf-8"))
    fg_spl = json.loads((SCRATCH_DIR / "foundry_gpg_spells.json").read_text(encoding="utf-8"))

    man_by_key: dict[str, dict] = {_norm_key(m["name"]): m for m in fg_man}
    spl_by_key: dict[str, dict] = {_norm_key(s["name"]): s for s in fg_spl}

    # Also load existing A5e AG & MoAR spell/maneuver names to avoid false-positive cross-references
    ag_man_names = {_norm_key(m["name"]) for m in json.loads((OUT_A5E / "combat_maneuvers.json").read_text(encoding="utf-8"))["items"]}
    ag_spl_names = {_norm_key(s["name"]) for s in json.loads((OUT_A5E / "spells.json").read_text(encoding="utf-8"))["items"]}

    pdf_man_added = 0
    pdf_spl_added = 0

    for annual_label, rel in _GPG_ANNUALS:
        doc = fitz.open(PDF_BASE / rel)
        page_issue = _build_page_to_issue_map(doc)
        # Flatten all pages into ordered (page_no, line) stream
        stream: list[tuple[int, str]] = []
        for pno in range(len(doc)):
            for ln in extract_page_columns(doc[pno], header_y=36.0, footer_y_margin=32.0):
                stream.append((pno + 1, ln))
        doc.close()

        # --- Pass 1: Extract Maneuvers ---
        # Find every line matching _MAN_DEG_RE (or split across 2 lines when "(stance)" wraps)
        man_hits: list[tuple[int, int, str, str, str, str, str, int]] = []
        i = 1
        while i < len(stream):
            pno, ln = stream[i]
            m_deg = _MAN_DEG_RE.match(ln)
            body_start = i + 1
            if not m_deg and i + 1 < len(stream) and "(stance)" in stream[i + 1][1].lower():
                comb = ln + " " + stream[i + 1][1]
                m_deg = _MAN_DEG_RE.match(comb)
                body_start = i + 2
            if m_deg:
                prev_ln = stream[i - 1][1]
                m_nm = _MAN_NAME_PTS_RE.match(prev_ln)
                if m_nm:
                    m_name = m_nm.group(1).strip()
                    exert = m_nm.group(2).strip()
                    name_idx = i - 1
                else:
                    # Sometimes "(2 points)" wraps onto its own line or name is 2 lines above
                    if i >= 2 and re.fullmatch(r"\(\d+\s*points?\)", prev_ln, re.I):
                        m_name = stream[i - 2][1].strip()
                        exert = re.search(r"\d+", prev_ln).group(0)
                        name_idx = i - 2
                    else:
                        m_name = prev_ln.strip()
                        exert = "1"
                        name_idx = i - 1
                deg = m_deg.group(1)
                trad = re.sub(r"\s+", " ", m_deg.group(2).strip())
                if trad.lower() == "comedic jab":
                    trad = "Comedic Jabs"
                act_raw = m_deg.group(3).lower()
                is_stance = bool(m_deg.group(4))
                act_code = "BA" if "bonus" in act_raw else ("R" if "reaction" in act_raw else "A")
                if is_stance:
                    act_code += " (Stance)"
                man_hits.append((name_idx, pno, m_name, deg, trad, exert, act_code, body_start))
                i = body_start
                continue
            i += 1

        for idx_h, (name_idx, pno, m_name, deg, trad, exert, act_code, body_start) in enumerate(man_hits):
            end_i = man_hits[idx_h + 1][0] if idx_h + 1 < len(man_hits) else min(len(stream), body_start + 45)
            # Also cap at ~35 lines or next article/issue/page jump > 2 pages
            raw_body: list[str] = []
            for k in range(body_start, min(end_i, body_start + 45)):
                kp, kln = stream[k]
                if kp > pno + 1:
                    break
                if re.match(r"^(?:By\s+[A-Z]|Gate Pass Gazette|Issue\s+\d+|TABLE:|Open Game License|Credits)", kln):
                    break
                # Stop if next article heading appears after >=3 lines
                if len(raw_body) >= 3 and re.match(r"^(?:New |Chapter |Appendix )", kln):
                    break
                raw_body.append(kln)
            desc = join_wrapped_lines(raw_body)
            issue_str = page_issue.get(pno) or annual_label
            if desc and issue_str:
                desc = f"{desc}\n\n*({issue_str})*"
            key = _norm_key(m_name)
            key_no_stance = key[:-7].strip() if key.endswith(" stance") else key
            if (
                key not in man_by_key
                and key_no_stance not in man_by_key
                and f"{key} stance" not in man_by_key
                and key not in ag_man_names
                and len(m_name) <= 80
                and desc
            ):
                man_by_key[key] = {
                    "name": m_name.replace("’", "'"),
                    "tier": deg,
                    "tradition": trad,
                    "exertion": exert,
                    "activation": act_code,
                    "description": desc,
                    "reference": annual_label,
                }
                pdf_man_added += 1

        # --- Pass 2: Extract Spells ---
        # Look for lines with Casting Time / Cating Time and backtrack 1-4 lines to spell level & name
        spell_hits: list[tuple[int, int, str, str, str, str, int]] = []
        i = 1
        while i < len(stream):
            pno, ln = stream[i]
            m_lvl = _SPELL_LVL_RE.match(ln)
            lvl_end = i + 1
            if not m_lvl and "(" in ln and ")" not in ln and i + 1 < len(stream):
                comb = ln + " " + stream[i + 1][1]
                m_lvl = _SPELL_LVL_RE.match(comb)
                lvl_end = i + 2
            if m_lvl:
                # Verify "Casting Time:" / "Cating Time:" appears within next 4 lines
                lookahead = " ".join(stream[k][1] for k in range(lvl_end, min(len(stream), lvl_end + 5)))
                if re.search(r"\bCas?ting\s+Time:", lookahead, re.I):
                    s_name = stream[i - 1][1].strip()
                    lvl_num = "0" if m_lvl.group(1).lower().startswith("cantrip") else m_lvl.group(2)
                    schools_raw = m_lvl.group(3).strip()
                    spell_hits.append((i - 1, pno, s_name, lvl_num, schools_raw, annual_label, lvl_end))
                    i = lvl_end
                    continue
            i += 1

        for idx_s, (name_idx, pno, s_name, lvl_num, schools_raw, ann_lbl, meta_start) in enumerate(spell_hits):
            end_i = spell_hits[idx_s + 1][0] if idx_s + 1 < len(spell_hits) else min(len(stream), meta_start + 70)
            chunk_lines: list[str] = []
            for k in range(meta_start, min(end_i, meta_start + 70)):
                kp, kln = stream[k]
                if kp > pno + 2:
                    break
                if re.match(r"^(?:By\s+[A-Z]|Gate Pass Gazette|Issue\s+\d+|Open Game License|Credits|GPG Annual)", kln):
                    break
                chunk_lines.append(kln)

            # Parse spell metadata header lines
            s_fields: dict[str, list[str]] = {}
            cur_f: str | None = None
            body_start_rel = len(chunk_lines)
            s_keys = [
                ("classes", ("Classes:",)),
                ("casting_time", ("Casting Time:", "Cating Time:")),
                ("range", ("Range:",)),
                ("target", ("Target:", "Area:", "Target / Area:")),
                ("components", ("Components:",)),
                ("duration", ("Duration:",)),
                ("saving_throw", ("Saving Throw:",)),
            ]
            for rel_i, cl in enumerate(chunk_lines):
                matched = None
                rest = ""
                for fk, pfxs in s_keys:
                    for pfx in pfxs:
                        if cl.lower().startswith(pfx.lower()):
                            matched = fk
                            rest = cl[len(pfx):].strip()
                            break
                    if matched:
                        break
                if matched:
                    cur_f = matched
                    s_fields.setdefault(matched, []).append(rest)
                elif cur_f is not None:
                    # Does this line start the spell body?
                    if cur_f in {"duration", "saving_throw"} and len(cl) > 35:
                        body_start_rel = rel_i
                        break
                    if re.match(r"^(?:You |A |An |The |Choose |When |While |Target |Up to |For the |Until |With |Each |One |Your )", cl):
                        body_start_rel = rel_i
                        break
                    s_fields[cur_f].append(cl)
                else:
                    body_start_rel = rel_i
                    break

            def _sf(k: str) -> str:
                return re.sub(r"\s+", " ", " ".join(s_fields.get(k, []))).strip()

            cast_t = _sf("casting_time")
            rng = _sf("range")
            comp = _sf("components")
            dur = _sf("duration")
            cls_s = _sf("classes")
            tgt = _sf("target")
            save_s = _sf("saving_throw")
            body_txt = join_wrapped_lines(chunk_lines[body_start_rel:])

            # Primary school
            sch_tokens = [t.strip().lower() for t in re.split(r"[;,]", schools_raw) if t.strip()]
            prim_school = next((t.title() for t in sch_tokens if t in _PRIMARY_SCHOOLS), sch_tokens[0].title() if sch_tokens else "")

            hdr_parts = []
            if cls_s:
                hdr_parts.append(f"**Classes:** {cls_s}")
            if schools_raw:
                hdr_parts.append(f"**Spell Schools:** {schools_raw}")
            if tgt:
                hdr_parts.append(f"**Target / Area:** {tgt}")
            if comp:
                hdr_parts.append(f"**Components:** {comp}")
            if save_s:
                hdr_parts.append(f"**Saving Throw:** {save_s}")
            pfx = "  \n".join(hdr_parts)
            issue_str = page_issue.get(pno) or ann_lbl
            full_desc = f"{pfx}\n\n{body_txt}" if (pfx and body_txt) else (pfx or body_txt)
            if issue_str:
                full_desc = f"{full_desc}\n\n*({issue_str})*"

            key = _norm_key(s_name)
            if key not in spl_by_key and key not in ag_spl_names and len(s_name) <= 80 and cast_t and body_txt:
                spl_by_key[key] = {
                    "name": s_name.replace("’", "'"),
                    "level": lvl_num,
                    "school": prim_school,
                    "classes": cls_s,
                    "casting_time": cast_t,
                    "range": rng,
                    "components": comp,
                    "duration": dur,
                    "ritual": "ritual" in cast_t.lower(),
                    "concentration": "concentration" in dur.lower(),
                    "description": full_desc,
                    "reference": ann_lbl,
                }
                pdf_spl_added += 1

    man_list = sorted(man_by_key.values(), key=lambda x: (x["reference"], x["tradition"].lower(), int(x["tier"]), x["name"].lower()))
    spl_list = sorted(spl_by_key.values(), key=lambda x: (x["reference"], x["name"].lower()))
    print(f"GPG merged: {len(man_list)} maneuvers (+{pdf_man_added} from PDF), {len(spl_list)} spells (+{pdf_spl_added} from PDF)")
    return man_list, spl_list


def main() -> None:
    import sys
    only_mm2 = "--only-mm2" in sys.argv
    skip_gpg = "--skip-gpg" in sys.argv

    # Load MM1 base stat blocks so MM2 variants referencing MM1 creatures (e.g. Ancient Earth Dragon -> Earth Great Wyrm) inherit full stats!
    mm1_fallback: dict[str, dict] = {}
    mm1_file = OUT_A5E / "monsters_mm1.json"
    if mm1_file.exists():
        for it in json.loads(mm1_file.read_text(encoding="utf-8")).get("items", []):
            mm1_fallback[it["name"].strip().lower()] = it

    # 1. Monstrous Menagerie II (bestiary p.15–279 + Appendix B Heroic Monsters p.285–295)
    mm2_path = PDF_BASE / "Level_Up_Monstrous_Menagerie_II.pdf"
    mm2_items = extract_bestiary_pdf(
        mm2_path, start_page=15, end_page=295, ref_book="A5e MM2", fallback_bases=mm1_fallback
    )
    mm2_items.sort(key=lambda x: x["name"].lower())
    (OUT_A5E / "monsters_mm2.json").write_text(
        json.dumps({"style": STYLE_A5E, "kind": "abilities", "items": mm2_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    roles = {}
    for m in mm2_items:
        r = m["features"]["a5e_monster"]["monster_role"]
        roles[r] = roles.get(r, 0) + 1
    print(f"Wrote monsters_mm2.json: {len(mm2_items)} monsters (roles={roles})")
    if only_mm2:
        return

    # 2. Gate Pass Gazette Annuals 2022-2025
    if not skip_gpg:
        gpg_man, gpg_spl = extract_gpg_maneuvers_and_spells()
        (OUT_A5E / "maneuvers_gpg.json").write_text(
            json.dumps({"style": STYLE_A5E, "kind": "combat_maneuvers", "items": gpg_man}, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        (OUT_A5E / "spells_gpg.json").write_text(
            json.dumps({"style": STYLE_A5E, "kind": "spells", "items": gpg_spl}, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"Wrote maneuvers_gpg.json ({len(gpg_man)}) & spells_gpg.json ({len(gpg_spl)})")

    # 3. Voidrunner's Codex Ch. 8 Alien Bestiary & NPCs + Alpha Star Magazine #2
    vr_existing = json.loads((OUT_VR / "allies_library.json").read_text(encoding="utf-8"))["items"]
    vr_existing_names = {it["name"].strip().lower() for it in vr_existing}
    vr_fallback = {it["name"].strip().lower(): it for it in vr_existing}

    vr_codex = extract_bestiary_pdf(
        PDF_BASE / r"Voidrunner\LevelUp_VoidrunnersCodex_Digital-2.pdf",
        start_page=288,
        end_page=367,
        ref_book="Voidrunner's Codex",
        fallback_bases=vr_fallback,
    )
    vr_asm2 = extract_bestiary_pdf(
        PDF_BASE / r"Voidrunner\Alpha Star Magazine\Alpha_Star_Magazine_Issue_2_(A5E).pdf",
        start_page=20,
        end_page=26,
        ref_book="Alpha Star Magazine #2",
    )
    # Deduplicate against existing allies_library.json (which already has 12 robots/drones under Voidrunner's Codex)
    vr_all: list[dict] = []
    seen_vr = set(vr_existing_names)
    for m in vr_codex + vr_asm2:
        k = m["name"].strip().lower()
        if k not in seen_vr:
            seen_vr.add(k)
            vr_all.append(m)
    vr_all.sort(key=lambda x: x["name"].lower())
    (OUT_VR / "monsters.json").write_text(
        json.dumps({"style": STYLE_VR, "kind": "abilities", "items": vr_all}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote data/voidrunner/monsters.json: {len(vr_all)} new monsters (codex={len(vr_codex)}, asm2={len(vr_asm2)}, deduped against {len(vr_existing)} existing allies)")


if __name__ == "__main__":
    main()
