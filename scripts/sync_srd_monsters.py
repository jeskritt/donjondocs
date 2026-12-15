"""Extract full CC-BY-4.0 D&D 5e SRD 5.1 (2014) and SRD 5.2 (2024) monster bestiaries & templates.

Produces:
- data/dnd5e/monsters.json          (SRD 5.1 Monsters A-Z + remaining Appendix MM-A beasts + Appendix MM-B NPCs, deduped against allies_library.json)
- data/dnd5e/monster_templates.json (SRD 5.1 Half-Dragon Templates by draconic heritage)
- data/dnd2024/monsters.json        (SRD 5.2 Monsters A-Z, deduped against allies_library.json)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_51 = REPO_ROOT / "data" / "dnd5e"
OUT_52 = REPO_ROOT / "data" / "dnd2024"

PDF_51 = Path(r"G:\My Drive\RPG\DnD 5e\SRD5.1-CCBY4.0_License_live links.pdf")
PDF_52 = Path(r"G:\My Drive\RPG\DnD 2024\SRD_CC_v5.2.pdf")

STYLE_51 = "Dungeons & Dragons 5e"
STYLE_52 = "Dungeons & Dragons 5e (2024)"

SIZE_TYPES_51 = (
    r"^(Tiny|Small|Medium|Large|Huge|Gargantuan)\s+"
    r"(?:swarm of [a-z]+ [a-z]+|"
    r"aberration|beast|celestial|construct|dragon|elemental|fey|fiend|giant|"
    r"humanoid|monstrosity|ooze|plant|undead)"
)
SIZE_RE_51 = re.compile(SIZE_TYPES_51, re.IGNORECASE)

CR_NUM_RE = re.compile(r"^(\d+(?:/\d+)?)")


def _clean_srd51(text: str) -> str:
    text = text.replace("\xad\n", "").replace("\xad", "")
    text = text.replace("\u2010", "-").replace("\u2011", "-")
    text = re.sub(r"-{2,3}", "-", text)
    text = re.sub(r"[\t\r\u00a0]+", " ", text)
    text = (
        text.replace("’", "'")
        .replace("‘", "'")
        .replace("“", '"')
        .replace("”", '"')
        .replace("−", "-")
        .replace("–", "-")
    )
    text = re.sub(r"([a-z])-\s*\n\s*([a-z])", r"\1\2", text)
    text = re.sub(r" {2,}", " ", text)
    return text


def _extract_columns_51(doc: pymupdf.Document, page_indices: range) -> list[str]:
    all_lines: list[str] = []
    for pno in page_indices:
        page = doc[pno]
        w, h = page.rect.width, page.rect.height
        mid = w / 2.0
        blocks = [
            b for b in page.get_text("blocks")
            if b[6] == 0 and b[1] >= 48 and b[3] <= h - 30
        ]
        # Preserve top-to-bottom order of wide header blocks, then left col, then right col.
        wide = sorted([b for b in blocks if (b[2] - b[0]) >= w * 0.6], key=lambda b: b[1])
        left = sorted([b for b in blocks if b[0] < mid - 15 and (b[2] - b[0]) < w * 0.6], key=lambda b: b[1])
        right = sorted([b for b in blocks if b[0] >= mid - 15 and (b[2] - b[0]) < w * 0.6], key=lambda b: b[1])
        for b in wide + left + right:
            txt = _clean_srd51(b[4])
            for ln in txt.splitlines():
                s = ln.strip()
                if not s or s == "System Reference Document 5.1" or re.match(r"^\d{1,3}$", s):
                    continue
                # Skip alphabetical section banners like "Monsters (A)"
                if re.match(r"^Monsters\s*\([A-Z]\)$", s):
                    continue
                if s.startswith(("Appendix MM-A", "Appendix MM-B")):
                    continue
                all_lines.append(s)
            all_lines.append("")
    return all_lines


def _extract_cr(cr_raw: str) -> str:
    m = CR_NUM_RE.match((cr_raw or "").strip())
    return m.group(1) if m else ""


def parse_srd51_monsters(doc: pymupdf.Document) -> list[dict]:
    existing_allies = {
        it["name"].strip().lower()
        for it in json.loads((OUT_51 / "allies_library.json").read_text(encoding="utf-8")).get("items", [])
    }

    # Combine Monsters A-Z (pp. 261-357 -> 0-idx 260..357), MM-A (pp. 366-394 -> 365..394), MM-B (pp. 395-403 -> 394..403)
    ranges = [
        ("Monster", range(260, 357)),
        ("Monster", range(365, 394)),
        ("NPC", range(394, len(doc))),
    ]

    results: list[dict] = []
    seen_names: set[str] = set()

    for default_kind, prange in ranges:
        lines = _extract_columns_51(doc, prange)
        n = len(lines)
        starts: list[tuple[int, str, str]] = []
        for i in range(1, n):
            ln = lines[i]
            if not SIZE_RE_51.match(ln):
                continue
            window = "\n".join(lines[i + 1 : min(n, i + 6)])
            if "Armor Class" not in window:
                continue
            t_idx = i - 1
            while t_idx >= 0 and not lines[t_idx].strip():
                t_idx -= 1
            if t_idx < 0:
                continue
            name = lines[t_idx].strip()
            # Clean occasional trailing punctuation / weird hyphens
            name = re.sub(r"\s+", " ", name).strip()
            if len(name) > 55 or name.endswith(".") or name.startswith(("Armor ", "Hit ", "Speed ")):
                continue
            starts.append((t_idx, name, ln))

        for s_idx, (pos, name, size_line) in enumerate(starts):
            end = starts[s_idx + 1][0] if s_idx + 1 < len(starts) else n
            blines = [l.strip() for l in lines[pos:end] if l.strip()]

            # Stop before non-stat-block prose sections like "Half-Dragon Template", "Dragons", "Demons", "Angels"
            # or "Variant:" lore headers that trail the last monster before the next stat block.
            # Notice: keep real "Variant:" rules if short, but trim "Half-Dragon Template" table from Sea Hag!
            trimmed_blines: list[str] = []
            for bl in blines:
                if bl == "Half-Dragon Template":
                    break
                if bl in {
                    "Animated Objects", "Dragons", "Black Dragons", "Blue Dragons", "Brass Dragons",
                    "Bronze Dragons", "Copper Dragons", "Gold Dragons", "Green Dragons", "Red Dragons",
                    "Silver Dragons", "White Dragons", "Demons", "Devils", "Dinosaurs", "Elementals",
                    "Elves, Drow", "Fungi", "Genies", "Giants", "Golems", "Hags", "Lycanthropes",
                    "Mephits", "Mummies", "Oozes", "Skeletons", "Sphinxes", "Vampires", "Zombies",
                    "Angels", "Gargoyles", "Ghouls", "Lich", "Nagas", "Nonplayer Characters",
                    "Miscellaneous Creatures", "Customizing NPCs",
                } and len(trimmed_blines) > 6:
                    break
                # Stop at single-letter / group banner lines like "Aboleth" / "Dragons, Chromatic" or
                # "The following creatures..." intro prose after a creature ends
                if len(trimmed_blines) > 10 and bl.startswith((
                    "This appendix ", "Creatures with ", "To create a ",
                    "Racial Traits.", "The statistics in this ",
                )):
                    break
                trimmed_blines.append(bl)
            blines = trimmed_blines

            ac = hp = speed = cr = ""
            scores: list[str] = []
            meta: list[str] = []
            body: list[str] = []
            in_scores = False
            in_meta = False
            para: list[str] = []

            meta_prefixes = (
                "Saving Throws ",
                "Skills ",
                "Damage Vulnerabilities ",
                "Damage Resistances ",
                "Damage Immunities ",
                "Condition Immunities ",
                "Senses ",
                "Languages ",
                "Challenge ",
            )
            section_headers = {
                "Actions",
                "Reactions",
                "Bonus Actions",
                "Legendary Actions",
                "Lair Actions",
            }

            def _flush():
                if not para:
                    return
                j = " ".join(para).strip()
                # Bold-italicize standard trait / action lead-ins like "Multiattack." or "Fire Breath (Recharge 5-6)."
                if not j.startswith(("-", "•", "*")):
                    j = re.sub(
                        r"^([A-Z][A-Za-z0-9 '’/(),\-]{1,55}\.)\s*",
                        r"***\1*** ",
                        j,
                    )
                body.append(f"> {j}\n>")
                para.clear()

            # Find where size_line sits in blines (usually index 1)
            start_body_idx = 2
            for k_i, bl in enumerate(blines[:4]):
                if bl == size_line:
                    start_body_idx = k_i + 1
                    break

            for ln in blines[start_body_idx:]:
                if ln.startswith("Armor Class "):
                    ac = ln[12:].strip()
                    in_meta = False
                elif ln.startswith("Hit Points "):
                    hp = ln[11:].strip()
                    in_meta = False
                elif ln.startswith("Speed "):
                    speed = ln[6:].strip()
                    in_meta = False
                elif ln in {"STR", "DEX", "CON", "INT", "WIS", "CHA"}:
                    in_scores = True
                    in_meta = False
                elif in_scores and re.findall(r"\d+\s*\([+\-]\d+\)", ln):
                    scores.extend(re.findall(r"\d+\s*\([+\-]\d+\)", ln))
                    if len(scores) >= 6:
                        in_scores = False
                elif ln.startswith(meta_prefixes):
                    in_scores = False
                    in_meta = True
                    if ln.startswith("Challenge "):
                        cr = ln[10:].strip()
                    meta.append(ln)
                elif ln in section_headers:
                    in_scores = False
                    in_meta = False
                    _flush()
                    body.append(f"> ### {ln}")
                elif in_meta and not cr and not re.match(r"^[A-Z][A-Za-z0-9 '\-()]{1,40}\.\s", ln):
                    # Wrapped continuation of Damage Resistances / Immunities / Senses / Skills / Languages
                    meta[-1] = f"{meta[-1]} {ln}"
                else:
                    in_scores = False
                    in_meta = False
                    # Spellcasting slot bullets / indented lines start new lines cleanly
                    is_spell_line = bool(re.match(
                        r"^(Cantrips|1st|2nd|3rd|4th|5th|6th|7th|8th|9th|At will|\d+/day)",
                        ln,
                        re.IGNORECASE,
                    ))
                    is_new_trait = bool(re.match(
                        r"^[A-Z][A-Za-z0-9 '’/(),\-]{1,50}\.\s",
                        ln,
                    ))
                    # Avoid splitting mid-sentence after "Hit:" or "Melee Weapon Attack:" or "DC 15 ..."
                    if is_new_trait and re.match(r"^(Hit|Melee|Ranged|DC|Each|The|If|On|A|An|When|While|Until|For|In|At|This|That|These|Those|Any|One|Two|Three)\b", ln):
                        # Only split if it actually ends a short Title. pattern (<=3 words before period)
                        first_tok = ln.split(".", 1)[0]
                        if len(first_tok.split()) > 3 or first_tok.lower() in {"hit", "the", "if", "on", "a", "an", "in", "at", "for"}:
                            is_new_trait = False
                    if para and (is_new_trait or is_spell_line or ln.startswith(("•", "- "))):
                        _flush()
                    para.append(ln)
            _flush()

            if len(scores) < 6:
                scores = ["10 (+0)"] * 6

            # Skip if already present in allies_library.json or already emitted
            low = name.lower()
            if low in existing_allies or low in seen_names:
                continue
            seen_names.add(low)

            cr_num = _extract_cr(cr)
            md_lines = [
                "___",
                f"> ## {name}",
                f"> *{size_line}*",
                "> ___",
                f"> - **Armor Class** {ac or '10'}",
                f"> - **Hit Points** {hp or '—'}",
                f"> - **Speed** {speed or '30 ft.'}",
                "> ___",
                "> |STR|DEX|CON|INT|WIS|CHA|",
                "> |:---:|:---:|:---:|:---:|:---:|:---:|",
                f"> |{'|'.join(scores[:6])}|",
                "> ___",
            ]
            for ml in meta:
                matched_pref = next((p for p in meta_prefixes if ml.startswith(p)), None)
                if matched_pref:
                    label = matched_pref.strip()
                    val = ml[len(matched_pref):].strip()
                    md_lines.append(f"> - **{label}** {val}")
                else:
                    md_lines.append(f"> - {ml}")
            md_lines.append("> ___")
            md_lines.extend(body)
            stat_md = "\n".join(md_lines).rstrip(">\n")

            is_legendary = any("### Legendary Actions" in b for b in body)
            results.append({
                "name": name,
                "description": f"{size_line} (CR {cr_num or '0'}) — AC {ac or '10'}, HP {hp or '—'}, Speed {speed or '30 ft.'}.",
                "features": {
                    "stat_block_only": True,
                    "ally_type": default_kind,
                    "cr": cr_num,
                    "legendary": is_legendary,
                    "stat_block_md": stat_md,
                },
                "reference": "SRD 5.1",
            })

    results.sort(key=lambda x: x["name"].lower())
    return results


def build_srd51_templates() -> list[dict]:
    """Build SRD 5.1 Half-Dragon templates (CC-BY-4.0, SRD 5.1 pp. 320-321)."""
    breath_table = (
        "| Size | Breath Weapon | Optional Prerequisite |\n"
        "|---|---|---|\n"
        "| Large or smaller | As a wyrmling | Challenge 2 or higher |\n"
        "| Huge | As a young dragon | Challenge 7 or higher |\n"
        "| Gargantuan | As an adult dragon | Challenge 8 or higher |"
    )
    heritages = [
        ("Half-Dragon (Black or Copper)", "acid", "Acid Breath (line)"),
        ("Half-Dragon (Blue or Bronze)", "lightning", "Lightning Breath (line)"),
        ("Half-Dragon (Brass, Gold, or Red)", "fire", "Fire Breath (cone or line)"),
        ("Half-Dragon (Green)", "poison", "Poison Breath (cone)"),
        ("Half-Dragon (Silver or White)", "cold", "Cold Breath (cone)"),
    ]
    out: list[dict] = []
    for name, dmg_type, breath_lbl in heritages:
        body_md = (
            f"A beast, humanoid, giant, or monstrosity can become a half-dragon. It keeps its statistics, except as follows.\n\n"
            f"**Senses.** Gains blindsight out to 10 feet and darkvision out to 60 feet.\n\n"
            f"**Damage Resistance.** Gains resistance to {dmg_type} damage.\n\n"
            f"**Languages.** Speaks Draconic in addition to any other languages it knows.\n\n"
            f"**New Action — {breath_lbl} (Recharge 5-6).** Gains the breath weapon of its dragon half based on size (if the base creature does not meet the optional CR prerequisite, recalculate CR):\n\n"
            f"{breath_table}"
        )
        out.append({
            "name": name,
            "description": f"SRD 5.1 Template: Grants blindsight 10 ft., darkvision 60 ft., {dmg_type} resistance, Draconic, and {breath_lbl}.",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": body_md,
                "template_meta": {
                    "category": "SRD 5.1 Template",
                    "body_md": body_md,
                    "ac_delta": 0,
                    "cr_delta": 0,
                    "hp_per_hd": 0,
                    "resistances": dmg_type,
                    "immunities": "",
                    "prefix_name": "Half-Dragon",
                },
            },
            "reference": "SRD 5.1 (Templates)",
        })
    return out


# ---------------------------------------------------------------------------
# SRD 5.2 (2024) Monsters A-Z (pp. 255-340)
# ---------------------------------------------------------------------------

COL_SPLIT_X_52 = 300.0
FOOTER_Y_52 = 738.0


def _clean_text_52(s: str) -> str:
    s = s.replace("\u00a0", " ").replace("\u200b", "")
    s = re.sub(r"\xad\s*", "", s)
    s = re.sub(r"([A-Za-z])-\s*\n\s*([a-z])", r"\1\2", s)
    s = s.replace("−", "-")
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


def _join_line_spans_52(line: dict) -> str:
    return "".join(sp["text"] for sp in line["spans"])


def _extract_column_lines_52(doc: pymupdf.Document, start_page: int, end_page: int) -> list[dict]:
    out = []
    for pno in range(start_page, end_page + 1):
        page = doc[pno - 1]
        d = page.get_text("dict")
        col_lines: list[list[dict]] = [[], []]
        for blk in d["blocks"]:
            if blk["type"] != 0:
                continue
            for line in blk["lines"]:
                x0, y0, x1, y1 = line["bbox"]
                if y0 >= FOOTER_Y_52:
                    continue
                txt = _join_line_spans_52(line).replace("\u00a0", " ").strip()
                if not txt:
                    continue
                if txt == "System Reference Document 5.2" or txt == str(pno):
                    continue
                col = 0 if x0 < COL_SPLIT_X_52 else 1
                spans = line["spans"]
                non_ws = [s for s in spans if s["text"].strip()]
                if not non_ws:
                    continue
                primary = max(non_ws, key=lambda s: len(s["text"].strip()))
                max_sz = max(s["size"] for s in non_ws)
                col_lines[col].append({
                    "page": pno,
                    "col": col,
                    "x0": x0,
                    "y0": y0,
                    "x1": x1,
                    "y1": y1,
                    "text": txt,
                    "spans": spans,
                    "primary_font": primary["font"],
                    "primary_size": round(primary["size"], 1),
                    "max_size": round(max_sz, 1),
                })
        for c in (0, 1):
            col_lines[c].sort(key=lambda r: (round(r["y0"], 1), round(r["x0"], 1)))
            out.extend(col_lines[c])
    return out


def parse_srd52_monsters(doc: pymupdf.Document) -> list[dict]:
    existing_allies = {
        it["name"].strip().lower()
        for it in json.loads((OUT_52 / "allies_library.json").read_text(encoding="utf-8")).get("items", [])
    }
    lines = _extract_column_lines_52(doc, 255, 341)
    # Stop right before the "Animals" section heading (GillSans-SemiBold >= 20pt on p. 341)
    animals_idx = next(
        (k for k, ln in enumerate(lines) if ln["text"] == "Animals" and ln["max_size"] >= 20.0),
        len(lines),
    )
    lines = lines[:animals_idx]

    # Identify individual stat-block starts: GillSans-SemiBold 14.0..16.0pt immediately followed by Optima-Italic subtitle
    # (ignoring 18.0pt family headers like "Black Dragons", "Air Elemental", etc.).
    # Note: a few long monster names wrap across 2 GillSans-SemiBold 14.8pt lines!
    chunks: list[tuple[str, list[dict]]] = []
    i = 0
    n = len(lines)
    while i < n:
        ln = lines[i]
        is_sb_title = (
            ln["primary_font"].startswith("GillSans-SemiBold")
            and 13.5 <= ln["max_size"] <= 16.0
        )
        if is_sb_title:
            name_parts = [_clean_text_52(ln["text"])]
            j = i + 1
            while (
                j < n
                and lines[j]["primary_font"].startswith("GillSans-SemiBold")
                and 13.5 <= lines[j]["max_size"] <= 16.0
                and lines[j]["page"] == ln["page"]
                and lines[j]["col"] == ln["col"]
            ):
                name_parts.append(_clean_text_52(lines[j]["text"]))
                j += 1
            # Confirm next line is Optima-Italic subtitle (size <= 9.5)
            if j < n and "Italic" in lines[j]["primary_font"] and lines[j]["primary_size"] <= 9.5:
                chunks.append((" ".join(name_parts), []))
                i = j
                continue
        if chunks:
            # Skip 18.0pt family section headers & single-letter index banners ("A", "B", ...) & intro blurbs between stat blocks
            if ln["primary_font"].startswith("GillSans-SemiBold") and ln["max_size"] >= 17.0:
                i += 1
                continue
            chunks[-1][1].append(ln)
        i += 1

    # Trim any trailing non-stat-block lore/sidebar lines (e.g., family flavor blurb right before next 18pt header)
    results: list[dict] = []
    seen_names: set[str] = set()

    for name, clines in chunks:
        if not clines:
            continue
        low = name.lower()
        if low in existing_allies or low in seen_names:
            continue

        subtitle = ""
        idx = 0
        if idx < len(clines) and "Italic" in clines[idx]["primary_font"] and clines[idx]["primary_size"] <= 9.5:
            subtitle = _clean_text_52(clines[idx]["text"])
            idx += 1

        top_stats: list[str] = []
        abil_lines: list[dict] = []
        sec_stats: list[str] = []
        sections: list[tuple[str, list[dict]]] = []

        mode = "top"
        cur_sec_title: str | None = None
        cur_sec_lines: list[dict] = []

        for ln in clines[idx:]:
            t = ln["text"]
            font = ln["primary_font"]
            sz = ln["primary_size"]

            if (
                font == "GillSans"
                and sz >= 11.5
                and t in {"Traits", "Actions", "Bonus Actions", "Reactions", "Legendary Actions"}
            ):
                if cur_sec_title is not None:
                    sections.append((cur_sec_title, cur_sec_lines))
                cur_sec_title = t
                cur_sec_lines = []
                mode = "section"
                continue

            if mode == "section":
                # Stop if an un-tagged section banner (e.g., "Monsters A-Z" or 20pt letter banner) appears
                if ln["max_size"] >= 16.5:
                    break
                cur_sec_lines.append(ln)
                continue

            if mode == "top":
                if ("MOD" in t and "SAVE" in t) or font.startswith("GillSans"):
                    mode = "abil"
                    abil_lines.append(ln)
                else:
                    top_stats.append(t)
            elif mode == "abil":
                if font.startswith("Optima"):
                    mode = "sec"
                    sec_stats.append(t)
                else:
                    abil_lines.append(ln)
            elif mode == "sec":
                sec_stats.append(t)

        if cur_sec_title is not None:
            sections.append((cur_sec_title, cur_sec_lines))

        top_joined = _clean_text_52(" ".join(top_stats))
        ac_m = re.search(r"AC\s+(.+?)(?=\s+Initiative\b|\s+HP\b|$)", top_joined)
        init_m = re.search(r"Initiative\s+(.+?)(?=\s+HP\b|$)", top_joined)
        hp_m = re.search(r"HP\s+(.+?)(?=\s+Speed\b|$)", top_joined)
        spd_m = re.search(r"Speed\s+(.+)$", top_joined)
        ac_str = ac_m.group(1).strip() if ac_m else "10"
        init_str = init_m.group(1).strip() if init_m else "+0 (10)"
        hp_str = hp_m.group(1).strip() if hp_m else "1"
        spd_str = spd_m.group(1).strip() if spd_m else "30 ft."

        # Parse ability scores using exact (page, col, row-y-cluster, x-column) geometry so slight
        # 0.2pt vertical offsets between label and modifier spans can never scramble columns.
        ab_order = ("Str", "Dex", "Con", "Int", "Wis", "Cha")
        abil_map: dict[str, tuple[str, str, str]] = {ab.upper(): ("10", "+0", "+0") for ab in ab_order}
        # Flatten individual non-empty spans with coordinates
        ab_spans: list[tuple[int, int, float, float, str]] = []
        for aln in abil_lines:
            # Join contiguous spans inside the same line only if needed, or preserve line bbox
            txt_clean = aln["text"].replace("−", "-").replace("\t", " ")
            ab_spans.append((aln["page"], aln["col"], aln["y0"], aln["x0"], txt_clean))
        # Group by (page, col) then cluster by y0 within 5pt
        by_pc: dict[tuple[int, int], list[tuple[float, float, str]]] = {}
        for pg, col, y0, x0, txt_c in ab_spans:
            by_pc.setdefault((pg, col), []).append((y0, x0, txt_c))
        for (pg, col), rows_raw in by_pc.items():
            rows_raw.sort(key=lambda r: (r[0], r[1]))
            clusters: list[list[tuple[float, float, str]]] = []
            for item in rows_raw:
                if clusters and abs(item[0] - clusters[-1][0][0]) <= 5.0:
                    clusters[-1].append(item)
                else:
                    clusters.append([item])
            for cl in clusters:
                cl.sort(key=lambda r: r[1])
                row_txt = re.sub(r"\s+", " ", " ".join(r[2] for r in cl))
                for ab in ab_order:
                    pat = rf"{ab[0]}\s*{ab[1:]}\s*(\d+)\s*([+-]\d+)\s*([+-]\d+)"
                    m = re.search(pat, row_txt)
                    if m:
                        abil_map[ab.upper()] = (m.group(1), m.group(2), m.group(3))

        sec_joined = _clean_text_52(" ".join(sec_stats))
        sec_keys = [
            "Skills", "Vulnerabilities", "Resistances", "Immunities",
            "Gear", "Senses", "Languages", "CR",
        ]
        sec_pattern = r"(?=(" + "|".join(sec_keys) + r")\s)"
        sec_entries: list[tuple[str, str]] = []
        cr_raw = ""
        parts = re.split(sec_pattern, sec_joined)
        pi = 0
        while pi < len(parts):
            tok = parts[pi].strip()
            if tok in sec_keys and pi + 1 < len(parts):
                val = re.sub(rf"^{re.escape(tok)}\s+", "", parts[pi + 1].strip()).strip()
                sec_entries.append((tok, val))
                if tok == "CR":
                    cr_raw = val
                pi += 2
            else:
                pi += 1

        cr_num = _extract_cr(cr_raw)

        md_lines = [
            "___",
            f"> ## {name}",
            f"> *{subtitle}*",
            "> ___",
            f"> - **Armor Class** {ac_str}",
            f"> - **Initiative** {init_str}",
            f"> - **Hit Points** {hp_str}",
            f"> - **Speed** {spd_str}",
            "> ___",
            "> |STR|DEX|CON|INT|WIS|CHA|",
            "> |:---:|:---:|:---:|:---:|:---:|:---:|",
        ]
        ab_cells = []
        for ab in ("STR", "DEX", "CON", "INT", "WIS", "CHA"):
            sc, mod, sv = abil_map[ab]
            ab_cells.append(f"{sc} ({mod} / Save {sv})" if sv != mod else f"{sc} ({mod})")
        md_lines.append("> |" + "|".join(ab_cells) + "|")
        md_lines.append("> ___")
        for k, v in sec_entries:
            md_lines.append(f"> - **{k}** {v}")
        md_lines.append("> ___")

        is_legendary = False
        for sec_title, slines in sections:
            if sec_title == "Legendary Actions":
                is_legendary = True
            if sec_title != "Traits":
                md_lines.append(f"> ### {sec_title}")

            # Group entries: new entry when Optima-BoldItalic starts a line, OR when an Optima-Bold spell-tier line
            # ("At Will:", "1/Day Each:", "2/Day Each:") starts a line, OR when italic intro text precedes BoldItalic.
            entries: list[list[dict]] = []
            for sln in slines:
                first_sp = next((s for s in sln["spans"] if s["text"].strip()), None)
                is_bi = bool(first_sp and "BoldItalic" in first_sp["font"])
                is_spell_sub = bool(
                    first_sp
                    and "Bold" in first_sp["font"]
                    and not "Italic" in first_sp["font"]
                    and re.match(r"^(At Will|1/Day|2/Day|3/Day|\d+/Day)", first_sp["text"].strip(), re.I)
                )
                if is_bi or is_spell_sub:
                    entries.append([sln])
                elif entries:
                    entries[-1].append(sln)
                else:
                    entries.append([sln])

            for ent in entries:
                parts_ent = []
                for eln in ent:
                    row_s = []
                    for sp in eln["spans"]:
                        st = sp["text"].replace("\u00a0", " ")
                        if not st:
                            continue
                        if st.strip() and "BoldItalic" in sp["font"]:
                            lead = st[: len(st) - len(st.lstrip())]
                            trail = st[len(st.rstrip()) :]
                            row_s.append(f"{lead}***{st.strip()}***{trail}")
                        elif st.strip() and "Bold" in sp["font"]:
                            lead = st[: len(st) - len(st.lstrip())]
                            trail = st[len(st.rstrip()) :]
                            row_s.append(f"{lead}**{st.strip()}**{trail}")
                        elif st.strip() and "Italic" in sp["font"]:
                            lead = st[: len(st) - len(st.lstrip())]
                            trail = st[len(st.rstrip()) :]
                            row_s.append(f"{lead}*{st.strip()}*{trail}")
                        else:
                            row_s.append(st)
                    parts_ent.append("".join(row_s).strip())
                txt_ent = "\n".join(parts_ent)
                txt_ent = re.sub(r"([A-Za-z])-\n([a-z])", r"\1\2", txt_ent)
                txt_ent = re.sub(r"\n+", " ", txt_ent)
                txt_ent = re.sub(r"\*\*\*\s*\*\*\*", " ", txt_ent)
                txt_ent = re.sub(r"\*\*\s*\*\*", " ", txt_ent)
                txt_ent = re.sub(r"(?<!\*)\*\s+\*(?!\*)", " ", txt_ent)
                txt_ent = re.sub(r"[ \t]+", " ", txt_ent).strip()
                if txt_ent:
                    md_lines.append(f"> {txt_ent}")
                    md_lines.append(">")

        while md_lines and md_lines[-1] == ">":
            md_lines.pop()

        stat_md = "\n".join(md_lines)
        seen_names.add(low)
        ally_type = "NPC" if "humanoid" in subtitle.lower() else "Monster"
        results.append({
            "name": name,
            "description": f"{subtitle} (CR {cr_num or '0'}) — AC {ac_str}, HP {hp_str}, Speed {spd_str}.",
            "features": {
                "stat_block_only": True,
                "ally_type": ally_type,
                "cr": cr_num,
                "legendary": is_legendary,
                "stat_block_md": stat_md,
            },
            "reference": "SRD 5.2",
        })

    results.sort(key=lambda x: x["name"].lower())
    return results


def main() -> None:
    doc51 = pymupdf.open(PDF_51)
    m51 = parse_srd51_monsters(doc51)
    t51 = build_srd51_templates()

    (OUT_51 / "monsters.json").write_text(
        json.dumps({"style": STYLE_51, "kind": "abilities", "items": m51}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (OUT_51 / "monster_templates.json").write_text(
        json.dumps({"style": STYLE_51, "kind": "abilities", "items": t51}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    doc52 = pymupdf.open(PDF_52)
    m52 = parse_srd52_monsters(doc52)
    (OUT_52 / "monsters.json").write_text(
        json.dumps({"style": STYLE_52, "kind": "abilities", "items": m52}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # Audit summary
    print(f"SRD 5.1 monsters.json: {len(m51)} items")
    print(f"  missing CR: {[x['name'] for x in m51 if not x['features']['cr']]}")
    print(f"  legendary: {sum(1 for x in m51 if x['features']['legendary'])}")
    print(f"SRD 5.1 monster_templates.json: {len(t51)} items")

    print(f"\nSRD 5.2 monsters.json: {len(m52)} items")
    print(f"  missing CR: {[x['name'] for x in m52 if not x['features']['cr']]}")
    print(f"  legendary: {sum(1 for x in m52 if x['features']['legendary'])}")
    print(f"  missing Actions: {[x['name'] for x in m52 if '### Actions' not in x['features']['stat_block_md']][:15]}")
    # Check SRD 5.2 p.293 Half-Dragon text briefly
    print("\n--- SRD 5.2 Half-Dragon check ---")
    hd52 = next((x for x in m52 if x["name"] == "Half-Dragon"), None)
    print("Found SRD 5.2 Half-Dragon:", bool(hd52), (hd52["description"] if hd52 else ""))


if __name__ == "__main__":
    main()
