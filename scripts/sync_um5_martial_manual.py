"""Extract Ultramodern5: Martial Manual catalogs from PDF into data/um5/.

Produces:
- data/um5/classes.json                         (17 Martial Manual classes superseding the 10 REDUX 1.2 overlaps + 3 preserved non-martial classes = 20 total)
- data/um5/spells_martial_manual.json           (192 Apex Talents across all 11 Supernatural Ladders)
- data/um5/character_options_martial_manual.json (248 Character Options: 19 Ladders, 37 Archetypes, 133 General Feats, 12 Teamwork Feats, 18 Epic Boons, 29 Backgrounds)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

PDF_PATH = Path(
    r"G:\My Drive\RPG\DnD 5e\3rd Party\Non-Fantasy\Ultramodern_redux\Ultramodern5-MartialManual.pdf"
)
REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_UM5 = REPO_ROOT / "data" / "um5"
STYLE_UM5 = "Ultramodern 5e"
REF_MM = "UM5 Martial Manual"

# Curated primary ability & Weapon Mastery (2024) notes for all 17 Martial Manual classes
CLASS_PRIMARY_ABILITY: dict[str, str] = {
    "Charlatan": "Charisma",
    "Chrysalis": "Wisdom (or Apex Ability)",
    "Civilian": "Any",
    "Equestrian": "Strength or Dexterity",
    "Face": "Charisma",
    "Grounder": "Strength or Dexterity",
    "Gunslinger": "Dexterity",
    "Heavy": "Strength",
    "Infiltrator": "Dexterity",
    "Inquisitor": "Intelligence or Wisdom",
    "Marshal": "Charisma",
    "Martial Artist": "Dexterity",
    "Maven": "Intelligence",
    "Maverick": "Dexterity",
    "Medic": "Intelligence",
    "Sniper": "Dexterity",
    "Striker": "Strength or Dexterity",
}

SUPERSEDED_REDUX_CLASSES = {
    "civilian",
    "face",
    "grounder",
    "gunslinger",
    "heavy",
    "infiltrator",
    "marshal",
    "martial artist",
    "medic",
    "sniper",
}

# Preserved non-martial UM5 classes with clean summaries
PRESERVED_CLASS_DESCRIPTIONS: dict[str, str] = {
    "Magus": "Wielder of DARK magic driven by the optional Vigor ability score, channeling Vessel and River energy across Paths of power.",
    "Techie": "Gadgeteer and battlefield engineer specializing in crafting, jury-rigging, drones, and high-tech equipment mastery.",
    "Freediver": "Cyber-warfare specialist from NeuroSpasta who dives into neural and computer networks using Dive Talents and Programs.",
}

APEX_TALENT_GROUPS = [
    "Flux Talents",
    "Freak Talents",
    "Geiger Talents",
    "Kinetic Talents",
    "Morph Talents",
    "Phenom Talents",
    "Shaper Talents",
    "Siphon Talents",
    "Spectre Talents",
    "String Talents",
    "Tinker Talents",
]


@dataclass
class LineItem:
    page: int       # 1-based PDF page
    col: int        # 0 = left, 1 = right
    y0: float
    x0: float
    text: str       # clean plain text
    md: str         # inline-formatted text (bold/italic)
    kind: str       # 'h1', 'h2', 'h3', 'submeta', 'bullet', 'body'
    font: str
    size: float


def _clean_text(s: str) -> str:
    s = s.replace("\u00a0", " ")
    s = s.replace("\ufb01", "fi").replace("\ufb02", "fl").replace("\ufb00", "ff")
    s = s.replace("\ufb03", "ffi").replace("\ufb04", "ffl")
    s = s.replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\t", " ")
    s = re.sub(r"[ ]{2,}", " ", s)
    return s.strip()


def _norm_key(s: str) -> str:
    s = _clean_text(s).lower()
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return s


def _extract_page_lines(doc: pymupdf.Document, page_1based: int, *, skip_wide_tables: bool = True) -> list[LineItem]:
    """Extract reading-order lines from a 2-column Martial Manual page."""
    page = doc[page_1based - 1]
    mid_x = page.rect.width / 2.0  # ~310.5

    # Detect table regions via white-text header bars or wide multi-cell rows
    d = page.get_text("dict")
    raw_spans: list[tuple[int, float, float, float, dict]] = []  # (col, y0, x0, x1, span)

    # First identify y-bands of wide summary tables (like Apex Talent tier grids)
    wide_table_bands: list[tuple[float, float]] = []
    if skip_wide_tables:
        # Find white-colored header spans (0xffffff) that span across columns or sit in wide tables
        white_ys: list[float] = []
        for blk in d["blocks"]:
            if blk.get("type") != 0:
                continue
            bx0, by0, bx1, by1 = blk["bbox"]
            if by0 < 52 or by0 > 760:
                continue
            for ln in blk["lines"]:
                for sp in ln["spans"]:
                    if sp["color"] == 0xFFFFFF and sp["text"].strip():
                        # Check if it's an Apex summary table header ("Talent" / "Tier 1")
                        t = sp["text"].strip()
                        if t in {"Talent", "Tier 1", "Tier 2", "Tier 3", "Tier 4"} or (bx0 < 250 and bx1 > 370):
                            white_ys.append(ln["bbox"][1])
        if white_ys:
            # Find contiguous table lines right below white header bars (rows with numeric/dash cells across full width)
            tbl_top = min(white_ys) - 6.0
            # Scan lines below tbl_top that look like table cells (short cells across x > 310 matching same y as left cell)
            ys_left: set[int] = set()
            ys_right_short: set[int] = set()
            for blk in d["blocks"]:
                if blk.get("type") != 0:
                    continue
                for ln in blk["lines"]:
                    ly = ln["bbox"][1]
                    if ly < tbl_top or ly > 760:
                        continue
                    txt = "".join(sp["text"] for sp in ln["spans"]).strip()
                    if not txt:
                        continue
                    lx0, lx1 = ln["bbox"][0], ln["bbox"][2]
                    if lx0 < 250:
                        ys_left.add(int(round(ly / 3.0)))
                    if lx0 > 240 and (lx1 - lx0) < 60 and re.fullmatch(r"(?:\d+|—|-|Tier\s*\d+|Level)", txt):
                        ys_right_short.add(int(round(ly / 3.0)))
            shared = sorted(ys_left & ys_right_short)
            if shared:
                tbl_bot = max(shared) * 3.0 + 16.0
                wide_table_bands.append((tbl_top, tbl_bot))

    def _in_wide_table(y0: float) -> bool:
        return any(top <= y0 <= bot for top, bot in wide_table_bands)

    for blk in d["blocks"]:
        if blk.get("type") != 0:
            continue
        bx0, by0, bx1, by1 = blk["bbox"]
        if by0 < 52 or by0 > 760:
            continue
        for ln in blk["lines"]:
            lx0, ly0, lx1, ly1 = ln["bbox"]
            if ly0 < 52 or ly0 > 760:
                continue
            if _in_wide_table(ly0):
                continue
            # Filter chapter-cover giant titles & running headers/footers
            spans = [sp for sp in ln["spans"] if sp["text"]]
            if not spans:
                continue
            sp0 = spans[0]
            if sp0["font"] in {"Neogrey", "PhageRough", "Maratype"}:
                continue
            # Skip decorative oversized drop-cap letters only if isolated, else handle later
            cx = (lx0 + lx1) / 2.0
            # Wide lines spanning center are rare outside tables; assign by x0
            col = 0 if lx0 < mid_x - 15 else 1
            for sp in spans:
                raw_spans.append((col, sp["bbox"][1], sp["bbox"][0], sp["bbox"][2], sp))

    # Group spans by column, then cluster into visual lines within 3.0pt y-tolerance
    out: list[LineItem] = []
    for col in (0, 1):
        col_spans = [r for r in raw_spans if r[0] == col]
        col_spans.sort(key=lambda r: (r[1], r[2]))

        clusters: list[list[tuple[int, float, float, float, dict]]] = []
        for item in col_spans:
            if not clusters:
                clusters.append([item])
                continue
            # Compare against first non-bullet span y0 in current cluster
            ref_y = clusters[-1][0][1]
            if abs(item[1] - ref_y) <= 3.0:
                clusters[-1].append(item)
            else:
                clusters.append([item])

        # Handle drop-caps (font '28DaysLater') by prepending to the very next body line
        pending_dropcap = ""
        for cl in clusters:
            cl.sort(key=lambda r: r[2])  # left-to-right by x0
            is_bullet = False
            parts_plain: list[str] = []
            parts_md: list[str] = []
            primary_font = ""
            primary_size = 0.0
            primary_color = 0
            min_x = min(r[2] for r in cl)
            min_y = min(r[1] for r in cl)

            for _, _, _, _, sp in cl:
                fn = sp["font"]
                sz = sp["size"]
                txt = sp["text"]
                if fn == "28DaysLater":
                    pending_dropcap += txt.strip()
                    continue
                if "Wingdings" in fn or txt.strip() in {"\x8b", "\u2039", "‹"}:
                    is_bullet = True
                    continue
                if not txt.strip():
                    if parts_plain and not parts_plain[-1].endswith(" "):
                        parts_plain.append(" ")
                        parts_md.append(" ")
                    continue
                if not primary_font:
                    primary_font = fn
                    primary_size = sz
                    primary_color = sp["color"]
                clean_seg = txt.replace("\u00a0", " ")
                parts_plain.append(clean_seg)
                # Preserve inline bold/italic on body text (not headings)
                if fn == "GillSansMT-Bold":
                    parts_md.append(f"**{clean_seg.strip()}**" if clean_seg.strip() else clean_seg)
                    if clean_seg.endswith(" "):
                        parts_md.append(" ")
                elif fn in {"GillSansMT-Italic", "GillSansMT-BoldItalic"}:
                    parts_md.append(f"*{clean_seg.strip()}*" if clean_seg.strip() else clean_seg)
                    if clean_seg.endswith(" "):
                        parts_md.append(" ")
                else:
                    parts_md.append(clean_seg)

            plain = _clean_text("".join(parts_plain))
            md = _clean_text("".join(parts_md))
            # Merge adjacent bold markers caused by split spans: "**foo** **bar**" -> "**foo bar**"
            md = re.sub(r"\*\*\s+\*\*", " ", md)
            md = re.sub(r"\*\*\*\*", "", md)
            md = re.sub(r"\*\s+\*", " ", md)

            if not plain:
                continue
            if pending_dropcap:
                plain = pending_dropcap + plain
                md = pending_dropcap + md
                pending_dropcap = ""

            # Classify line kind
            if primary_font == "Neogrey-Medium" and primary_size >= 17.0:
                kind = "h1"
            elif primary_font == "Neogrey-Medium" and primary_size >= 13.5:
                kind = "h2"
            elif primary_font == "Neogrey-Medium":
                kind = "h3"
            elif primary_font == "GillSansMT-BoldItalic" and re.match(
                r"^(General Feat|Epic Boon|Teamwork Feat|Origin Feat|Fighting Style)", plain, re.I
            ):
                kind = "submeta"
            elif is_bullet:
                kind = "bullet"
            else:
                kind = "body"

            out.append(
                LineItem(
                    page=page_1based,
                    col=col,
                    y0=min_y,
                    x0=min_x,
                    text=plain,
                    md=md,
                    kind=kind,
                    font=primary_font,
                    size=primary_size,
                )
            )
    return out


_PAGE_CACHE: dict[tuple[int, bool], list[LineItem]] = {}


def _extract_stream(doc: pymupdf.Document, start_pg: int, end_pg: int, *, skip_wide_tables: bool = True) -> list[LineItem]:
    stream: list[LineItem] = []
    for pg in range(start_pg, end_pg + 1):
        ck = (pg, skip_wide_tables)
        if ck not in _PAGE_CACHE:
            _PAGE_CACHE[ck] = _extract_page_lines(doc, pg, skip_wide_tables=skip_wide_tables)
        # Shallow copy LineItem objects so multi-line heading merges don't mutate cached lines
        stream.extend(
            LineItem(
                page=x.page, col=x.col, y0=x.y0, x0=x.x0,
                text=x.text, md=x.md, kind=x.kind, font=x.font, size=x.size,
            )
            for x in _PAGE_CACHE[ck]
        )
    # Merge multi-line headings of same kind immediately following each other (e.g. wrapped H1/H2/H3 titles)
    merged: list[LineItem] = []
    for ln in stream:
        if (
            merged
            and ln.kind in {"h1", "h2", "h3"}
            and merged[-1].kind == ln.kind
            and merged[-1].page == ln.page
            and merged[-1].col == ln.col
            and (ln.y0 - merged[-1].y0) < (ln.size * 1.45)
            # Don't merge TIER 2 with 1ST LEVEL - TIER 2 or two distinct feat headers
            and not re.match(r"^(TIER \d|1ST|2ND|3RD|\d+TH LEVEL|PUSH\b|TRAINED ABILITIES)", ln.text, re.I)
            and not re.match(r"^(TIER \d|1ST|2ND|3RD|\d+TH LEVEL|PUSH\b)", merged[-1].text, re.I)
        ):
            prev = merged[-1]
            prev.text = f"{prev.text} {ln.text}".strip()
            prev.md = prev.text
            prev.y0 = ln.y0
        else:
            merged.append(ln)
    return merged


def _join_wrapped(prev: str, nxt: str) -> str:
    if prev.endswith("-") and nxt and nxt[0].islower():
        # Keep genuine hyphenated compounds (e.g. "one-handed", "short-range")?
        # Check common compound prefixes; otherwise strip line-wrap hyphen
        prefix = prev.rsplit(" ", 1)[-1].lower()
        if prefix in {"one-", "two-", "half-", "non-", "self-", "long-", "short-", "close-", "high-", "low-", "mid-", "anti-", "pre-", "post-", "sub-", "super-", "multi-", "semi-", "all-", "hit-", "hand-", "man-", "in-", "out-", "well-", "full-", "zero-", "re-", "co-", "counter-", "cross-", "first-", "second-", "third-", "single-", "double-", "triple-", "four-", "five-", "six-", "ten-", "action-", "bonus-", "free-", "armor-", "armour-", "bullet-", "fire-", "quick-", "side-", "rogue-", "no-", "micro-", "exo-", "team-", "used-"}:
            return prev + nxt
        return prev[:-1] + nxt
    return f"{prev} {nxt}"


def _lines_to_markdown(lines: list[LineItem], *, h2_level: str = "###", h3_level: str = "####") -> str:
    """Convert a slice of LineItems into clean, readable Markdown."""
    blocks: list[str] = []
    cur_para = ""
    cur_kind = ""
    prev_ln: LineItem | None = None

    def _flush() -> None:
        nonlocal cur_para, cur_kind
        if cur_para.strip():
            txt = cur_para.strip()
            if cur_kind == "bullet":
                blocks.append(f"- {txt}")
            else:
                blocks.append(txt)
        cur_para = ""
        cur_kind = ""

    for ln in lines:
        if ln.kind == "h1":
            _flush()
            blocks.append(f"## {ln.text}")
            prev_ln = ln
            continue
        if ln.kind == "h2":
            _flush()
            blocks.append(f"{h2_level} {ln.text}")
            prev_ln = ln
            continue
        if ln.kind == "h3":
            _flush()
            # Format TIER / LEVEL / PUSH headers cleanly
            blocks.append(f"{h3_level} {ln.text}")
            prev_ln = ln
            continue
        if ln.kind == "submeta":
            _flush()
            blocks.append(f"*{ln.text}*")
            prev_ln = ln
            continue
        if ln.kind == "bullet":
            _flush()
            cur_para = ln.md
            cur_kind = "bullet"
            prev_ln = ln
            continue

        # Body line: decide whether to continue previous paragraph/bullet or start a new paragraph
        same_col = prev_ln is not None and prev_ln.page == ln.page and prev_ln.col == ln.col
        dy = (ln.y0 - prev_ln.y0) if (same_col and prev_ln is not None) else 0.0
        starts_bold_lead = ln.md.startswith("**") and ("." in ln.text[:45] or ":" in ln.text[:45])

        if not cur_para:
            cur_para = ln.md
            cur_kind = "body"
        elif starts_bold_lead:
            _flush()
            cur_para = ln.md
            cur_kind = "body"
        elif same_col and dy > 14.5:
            _flush()
            cur_para = ln.md
            cur_kind = "body"
        elif not same_col and cur_para.endswith((".", "!", "?", '"', "”")) and ln.text and ln.text[0].isupper() and ln.x0 > (42 if ln.col == 0 else 325):
            # Indented paragraph start at top of new column
            _flush()
            cur_para = ln.md
            cur_kind = "body"
        else:
            cur_para = _join_wrapped(cur_para, ln.md)

        prev_ln = ln

    _flush()
    out = "\n\n".join(blocks)
    # Collapse double blank lines between consecutive bullet items for compact lists
    out = re.sub(r"(?m)(^- [^\n]+)\n\n(?=- )", r"\1\n", out)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    return out


def _toc_children(toc: list, parent_title: str, parent_lvl: int) -> list[tuple[str, int]]:
    found = False
    kids: list[tuple[str, int]] = []
    for lvl, title, pg in toc:
        if lvl == parent_lvl and _clean_text(title) == parent_title:
            found = True
            continue
        if found:
            if lvl <= parent_lvl:
                break
            if lvl == parent_lvl + 1:
                kids.append((_clean_text(title), pg))
    return kids


def _slice_by_headings(
    stream: list[LineItem],
    expected_entries: list[tuple[str, int]],
    heading_kinds: set[str],
) -> list[tuple[str, list[LineItem]]]:
    """Match each expected TOC (title, page) sequentially to its heading in `stream` and slice bodies."""
    matches: list[tuple[str, int]] = []  # (title, stream_idx)
    cursor = 0

    for title, toc_pg in expected_entries:
        nk = _norm_key(title)
        found_idx: int | None = None
        # Search in a window starting near toc_pg - 1 .. toc_pg + 2
        for pass_loose in (False, True):
            for idx in range(cursor, len(stream)):
                ln = stream[idx]
                if ln.page < toc_pg - 1:
                    continue
                if ln.page > toc_pg + 2:
                    break
                if not pass_loose and ln.kind not in heading_kinds:
                    continue
                lnk = _norm_key(ln.text)
                if lnk == nk or (pass_loose and ln.kind in heading_kinds and (lnk.startswith(nk + " ") or nk.startswith(lnk + " "))):
                    found_idx = idx
                    break
            if found_idx is not None:
                break
        if found_idx is None:
            print(f"  [WARN] Could not locate heading {title!r} near p.{toc_pg}")
            continue
        matches.append((title, found_idx))
        cursor = found_idx + 1

    slices: list[tuple[str, list[LineItem]]] = []
    for i, (title, start_idx) in enumerate(matches):
        end_idx = matches[i + 1][1] if i + 1 < len(matches) else len(stream)
        slices.append((title, stream[start_idx + 1 : end_idx]))
    return slices


# ---------------------------------------------------------------------------
# 1. Classes (17 Martial Manual + 3 Preserved)
# ---------------------------------------------------------------------------


def extract_classes(doc: pymupdf.Document, toc: list) -> list[dict]:
    cls_toc = [(t, p) for t, p in _toc_children(toc, "Classes", 1) if t != "Multiclassing"]
    # Also collect level-3 feature names per class from TOC for clean summary
    cls_features_map: dict[str, list[str]] = {}
    cur_cls = None
    in_classes = False
    for lvl, title, pg in toc:
        t = _clean_text(title)
        if lvl == 1 and t == "Classes":
            in_classes = True
            continue
        if in_classes and lvl == 1:
            break
        if in_classes and lvl == 2:
            cur_cls = t if t != "Multiclassing" else None
            if cur_cls:
                cls_features_map[cur_cls] = []
        elif in_classes and lvl == 3 and cur_cls:
            if t not in {"Class Features", f"Playing A {cur_cls}", f"Playing a {cur_cls}", f"Playing An {cur_cls}"}:
                cls_features_map[cur_cls].append(t)

    mm_classes: list[dict] = []
    for i, (name, pg) in enumerate(cls_toc):
        end_pg = cls_toc[i + 1][1] if i + 1 < len(cls_toc) else 153
        stream = _extract_stream(doc, pg, min(pg + 2, end_pg), skip_wide_tables=True)
        # Slice starting from the class H1 heading
        nk = _norm_key(name)
        start_i = 0
        for idx, ln in enumerate(stream):
            if ln.kind == "h1" and _norm_key(ln.text) == nk:
                start_i = idx + 1
                break
        # Stop at next class H1 if on same page
        next_nk = _norm_key(cls_toc[i + 1][0]) if i + 1 < len(cls_toc) else ""
        end_i = len(stream)
        for idx in range(start_i, len(stream)):
            if next_nk and stream[idx].kind == "h1" and _norm_key(stream[idx].text) == next_nk:
                end_i = idx
                break
        sub = stream[start_i:end_i]
        raw_txt = "\n".join(ln.text for ln in sub)

        # Parse Hit Dice
        m_hd = re.search(r"Hit Dice\.?\s*1?(d\d+)", raw_txt, re.I)
        hit_dice = m_hd.group(1).lower() if m_hd else "d8"

        # Parse Saving Throws
        m_sv = re.search(r"Saving Throws\.?\s*([^\n]+)", raw_txt, re.I)
        saves_raw = m_sv.group(1).strip().rstrip(".") if m_sv else ""
        if "select any two" in saves_raw.lower():
            saving_throws = "Any two"
        elif "strength or dexterity" in saves_raw.lower():
            saving_throws = "Strength or Dexterity (choose one), Constitution"
        else:
            saving_throws = saves_raw

        # Slice the PROFICIENCIES block specifically so prose lines never false-match
        prof_start = 0
        prof_end = len(sub)
        for idx, ln in enumerate(sub):
            if ln.kind == "h3" and _norm_key(ln.text) == "proficiencies":
                prof_start = idx + 1
                for j in range(prof_start, len(sub)):
                    if sub[j].kind in {"h1", "h2", "h3"}:
                        prof_end = j
                        break
                break
        prof_slice = sub[prof_start:prof_end]

        def _grab_prof(label_re: str) -> str:
            for idx, ln in enumerate(prof_slice):
                m = re.match(rf"^(?:{label_re})\.\s*(.*)$", ln.text, re.I)
                if m:
                    parts = [m.group(1).strip()]
                    for j in range(idx + 1, min(idx + 5, len(prof_slice))):
                        nxt = prof_slice[j]
                        if nxt.kind != "body" or re.match(
                            r"^(Armou?r|Weapons|Tools|Saving Throws|Skills|Equipment|Hit Dice|Hit Points)\.",
                            nxt.text,
                            re.I,
                        ):
                            break
                        if nxt.page == ln.page and nxt.col == ln.col and (nxt.y0 - prof_slice[j - 1].y0) > 14.5:
                            break
                        parts.append(nxt.text.strip())
                    val = re.sub(r"\s+", " ", " ".join(parts)).strip().rstrip(".")
                    val = re.sub(r"\b(One|Two)-\s+(Handed)\b", r"\1-\2", val, flags=re.I)
                    return val
            return ""

        arm = _grab_prof("Armou?r")
        wep = _grab_prof("Weapons")
        tools = _grab_prof("Tools")
        skills = _grab_prof("Skills")

        prof_parts = []
        if arm and arm.lower() != "none":
            prof_parts.append(arm)
        if wep and wep.lower() != "none":
            prof_parts.append(wep)
        if tools and tools.lower() != "none":
            prof_parts.append(tools)
        proficiencies = "; ".join(prof_parts) if prof_parts else "Simple weapons"

        # Build concise, rich Markdown description: intro paragraphs before Class Features + Skills + Key Features list
        intro_lines: list[LineItem] = []
        for ln in sub:
            if ln.kind in {"h2", "h3"} and _norm_key(ln.text) in {"class features", "hit points"}:
                break
            intro_lines.append(ln)
        intro_md = _lines_to_markdown(intro_lines, h2_level="###", h3_level="####")

        desc_parts = [intro_md] if intro_md else []
        if skills:
            desc_parts.append(f"**Skills:** {skills}")
        feats_list = [f for f in cls_features_map.get(name, []) if not f.lower().startswith("playing ")]
        if feats_list:
            desc_parts.append("**Key Features:** " + ", ".join(feats_list[:18]))

        entry: dict = {
            "name": name,
            "hit_dice": hit_dice,
            "primary_ability": CLASS_PRIMARY_ABILITY.get(name, "Any"),
            "saving_throws": saving_throws,
            "proficiencies": proficiencies,
            "description": "\n\n".join(desc_parts),
            "reference": REF_MM,
        }
        if name.lower() in SUPERSEDED_REDUX_CLASSES:
            entry["supersedes_reference"] = "UM5 REDUX 1.2"
        mm_classes.append(entry)

    # Preserve non-martial UM5 classes (Magus, Techie, Freediver) from existing classes.json
    existing_path = OUT_UM5 / "classes.json"
    existing_items = json.loads(existing_path.read_text(encoding="utf-8"))["items"]
    mm_names = {c["name"].lower() for c in mm_classes}
    preserved: list[dict] = []
    for item in existing_items:
        nm = item["name"]
        if nm.lower() in mm_names:
            continue
        copy_it = dict(item)
        if not copy_it.get("description") and nm in PRESERVED_CLASS_DESCRIPTIONS:
            copy_it["description"] = PRESERVED_CLASS_DESCRIPTIONS[nm]
        preserved.append(copy_it)

    all_classes = mm_classes + preserved
    all_classes.sort(key=lambda c: c["name"].lower())
    return all_classes


# ---------------------------------------------------------------------------
# 2. Apex Talents (192 -> GlobalSpell)
# ---------------------------------------------------------------------------


def _parse_apex_talent_meta(body_lines: list[LineItem], body_md: str) -> dict:
    # Starting tier from first H3 like "TIER 1", "TIER 2", or "1ST LEVEL - TIER 1"
    tier = "1"
    for ln in body_lines[:6]:
        m = re.search(r"\bTIER\s+(\d+)\b", ln.text, re.I)
        if m:
            tier = m.group(1)
            break

    low = body_md.lower()
    concentration = "concentration" in low
    has_alter = bool(re.search(r"\balter\b", "\n".join(ln.text for ln in body_lines[:8]), re.I)) or "alter talent" in low

    # Casting time from first tier paragraph
    if re.search(r"\bbonus action\b", low[:600]):
        casting_time = "1 bonus action"
    elif re.search(r"\breaction\b", low[:600]):
        casting_time = "1 reaction"
    elif re.search(r"\bas an action\b|\buse your action\b|\btake an action\b|\b1 action\b|\ban action\b", low[:600]):
        casting_time = "1 action"
    elif re.search(r"\b1 minute\b|\bten minutes\b|\b10 minutes\b", low[:600]):
        casting_time = "1 minute"
    else:
        casting_time = "Passive / Special"

    # Range
    m_rng = re.search(r"\bwithin\s+(\d+\s*feet|\d+\s*ft\.?|reach|sight)\b", body_md[:700], re.I)
    if m_rng:
        rng = m_rng.group(1).replace("feet", "ft.")
    elif re.search(r"\btouch\b", low[:500]):
        rng = "Touch"
    else:
        rng = "Self / See text"

    # Duration
    m_dur = re.search(
        r"(?:for|lasts?|up to)\s+(\d+\s+(?:rounds?|minutes?|hours?|days?)|1\s+(?:round|minute|hour|day))",
        body_md[:800],
        re.I,
    )
    if concentration and m_dur:
        duration = f"Concentration, up to {m_dur.group(1)}"
    elif concentration:
        duration = "Concentration"
    elif m_dur:
        duration = m_dur.group(1)
    else:
        duration = "Instantaneous / See text"

    # Components / tags (Tier + Alter + Push DCs)
    comp_bits = [f"Tier {tier}"]
    if has_alter:
        comp_bits.append("Alter")
    push_dcs = sorted({int(m) for m in re.findall(r"PUSH\s*[-–—]\s*DC\s*(\d+)", body_md, re.I)})
    if push_dcs:
        comp_bits.append("Push DC " + "/".join(str(d) for d in push_dcs))

    return {
        "level": tier,
        "casting_time": casting_time,
        "range": rng,
        "components": ", ".join(comp_bits),
        "duration": duration,
        "concentration": concentration,
        "ritual": False,
    }


def extract_apex_talents(doc: pymupdf.Document, toc: list) -> list[dict]:
    talents: list[dict] = []
    seen: set[str] = set()

    # Determine start/end page for each Apex Talent group from TOC
    group_pages: list[tuple[str, int]] = []
    for lvl, title, pg in toc:
        t = _clean_text(title)
        if lvl == 3 and t in APEX_TALENT_GROUPS:
            group_pages.append((t, pg))

    for gi, (grp_title, grp_start) in enumerate(group_pages):
        grp_end = group_pages[gi + 1][1] if gi + 1 < len(group_pages) else 241
        ladder_name = grp_title.replace(" Talents", "").strip()
        expected = [
            (t, p)
            for t, p in _toc_children(toc, grp_title, 3)
            if "tier reference table" not in t.lower()
        ]

        stream = _extract_stream(doc, grp_start, grp_end, skip_wide_tables=True)
        # Truncate stream at next group's heading or "GENERAL FEATS"
        next_stop = _norm_key(group_pages[gi + 1][0]) if gi + 1 < len(group_pages) else "general feats"
        for idx, ln in enumerate(stream):
            if ln.page > grp_start and ln.kind in {"h1", "h2"} and _norm_key(ln.text) == next_stop:
                stream = stream[:idx]
                break

        slices = _slice_by_headings(stream, expected, {"h2"})
        for name, body_lines in slices:
            # Drop trailing next-section H1 if it slipped onto the same page
            while body_lines and body_lines[-1].kind == "h1":
                body_lines.pop()
            # Clean formatting for TIER / LEVEL / PUSH subheads
            body_md = _lines_to_markdown(body_lines, h2_level="###", h3_level="####")
            if not body_md:
                continue
            meta = _parse_apex_talent_meta(body_lines, body_md)

            entry_name = name
            if entry_name.lower() in seen:
                entry_name = f"{name} ({ladder_name})"
            seen.add(entry_name.lower())

            talents.append({
                "name": entry_name,
                "level": meta["level"],
                "school": f"Apex: {ladder_name}",
                "classes": "Apex, Chrysalis",
                "casting_time": meta["casting_time"],
                "range": meta["range"],
                "components": meta["components"],
                "duration": meta["duration"],
                "ritual": False,
                "concentration": meta["concentration"],
                "description": f"**Apex Ladder:** {ladder_name} (Starting Tier {meta['level']})\n\n{body_md}",
                "reference": REF_MM,
            })

    talents.sort(key=lambda t: (t["school"].lower(), int(t["level"]), t["name"].lower()))
    return talents


# ---------------------------------------------------------------------------
# 3. Character Options (Ladders, Archetypes, Feats & Boons, Backgrounds)
# ---------------------------------------------------------------------------


def _make_option(
    name: str,
    option_kind: str,
    option_category: str,
    body_md: str,
    *,
    requirement: str = "",
) -> dict:
    # Build concise 1-line summary (strip markdown headers/stars)
    plain_lines = [
        re.sub(r"[#*_`]+", "", ln).strip()
        for ln in body_md.splitlines()
        if ln.strip() and not ln.strip().startswith("#") and not ln.strip().startswith("*General Feat") and not ln.strip().startswith("*Epic Boon")
    ]
    summary = plain_lines[0] if plain_lines else body_md[:180]
    if len(summary) > 200:
        summary = summary[:197].rstrip() + "…"
    return {
        "name": name,
        "description": summary,
        "features": {
            "option_kind": option_kind,
            "option_category": option_category,
            "requirement": requirement,
            "body_md": body_md,
        },
        "reference": REF_MM,
    }


def extract_character_options(doc: pymupdf.Document, toc: list) -> list[dict]:
    options: list[dict] = []

    # --- A. Normal Ladders (pp. 65-73) ---
    normal_ladders = _toc_children(toc, "Normal Ladders", 3)
    nl_stream = _extract_stream(doc, 65, 73, skip_wide_tables=True)
    # Stop before "SUPERNATURAL" H1 on p.73
    for idx, ln in enumerate(nl_stream):
        if ln.kind == "h1" and "supernatural" in ln.text.lower():
            nl_stream = nl_stream[:idx]
            break
    for name, body_lines in _slice_by_headings(nl_stream, normal_ladders, {"h2"}):
        md = _lines_to_markdown(body_lines, h2_level="###", h3_level="####")
        if md:
            options.append(_make_option(name, "ladder", "Normal Ladder", md))

    # --- B. Supernatural Ladders (pp. 73-80) ---
    super_ladders = _toc_children(toc, "Supernatural Ladders", 2)
    sl_stream = _extract_stream(doc, 73, 80, skip_wide_tables=True)
    # Stop before "General Non-Ladder Bonuses" on p.80
    for idx, ln in enumerate(sl_stream):
        if ln.kind in {"h1", "h2"} and "general non-ladder" in ln.text.lower():
            sl_stream = sl_stream[:idx]
            break
    for name, body_lines in _slice_by_headings(sl_stream, super_ladders, {"h2"}):
        md = _lines_to_markdown(body_lines, h2_level="###", h3_level="####")
        if md:
            options.append(_make_option(name, "ladder", "Supernatural Ladder", md))

    # --- C. Archetypes (pp. 153-180) ---
    archetypes = _toc_children(toc, "Archetypes", 1)
    arch_stream = _extract_stream(doc, 153, 180, skip_wide_tables=True)
    for name, body_lines in _slice_by_headings(arch_stream, archetypes, {"h1"}):
        # Fix ALL-CAPS/odd title casing like "Man-AT-Arms"
        clean_nm = "Man-At-Arms" if name == "Man-AT-Arms" else name
        md = _lines_to_markdown(body_lines, h2_level="###", h3_level="####")
        if md:
            options.append(_make_option(clean_nm, "archetype", "Archetype", md))

    # --- D. General Feats (pp. 241-252) ---
    gen_feats = _toc_children(toc, "General Feats", 2)
    gf_stream = _extract_stream(doc, 241, 252, skip_wide_tables=True)
    for idx, ln in enumerate(gf_stream):
        if ln.kind in {"h1", "h2"} and "teamwork feats" in ln.text.lower():
            gf_stream = gf_stream[:idx]
            break
    for name, body_lines in _slice_by_headings(gf_stream, gen_feats, {"h3"}):
        req = ""
        if body_lines and body_lines[0].kind == "submeta":
            m_req = re.search(r"Requirement:\s*([^)]+)\)", body_lines[0].text, re.I)
            if m_req:
                req = m_req.group(1).strip()
        md = _lines_to_markdown(body_lines, h2_level="###", h3_level="####")
        if md:
            options.append(_make_option(name, "feat", "General Feat", md, requirement=req))

    # --- E. Teamwork Feats (pp. 252-253) ---
    tw_feats = _toc_children(toc, "Teamwork Feats", 2)
    tw_stream = _extract_stream(doc, 252, 253, skip_wide_tables=True)
    # Start after TEAMWORK FEATS heading, end before EPIC BOONS heading
    s_i = 0
    e_i = len(tw_stream)
    for idx, ln in enumerate(tw_stream):
        if ln.kind in {"h1", "h2"} and "teamwork feats" in ln.text.lower():
            s_i = idx + 1
        if ln.kind in {"h1", "h2"} and "epic boons" in ln.text.lower():
            e_i = idx
            break
    for name, body_lines in _slice_by_headings(tw_stream[s_i:e_i], tw_feats, {"h3"}):
        req = ""
        if body_lines and body_lines[0].kind == "submeta":
            m_req = re.search(r"Requirement:\s*([^)]+)\)", body_lines[0].text, re.I)
            if m_req:
                req = m_req.group(1).strip()
        md = _lines_to_markdown(body_lines, h2_level="###", h3_level="####")
        if md:
            options.append(_make_option(name, "feat", "Teamwork Feat", md, requirement=req))

    # --- F. Epic Boons (pp. 253-256) ---
    boons = _toc_children(toc, "Epic Boons", 2)
    eb_stream = _extract_stream(doc, 253, 256, skip_wide_tables=True)
    s_i = 0
    for idx, ln in enumerate(eb_stream):
        if ln.kind in {"h1", "h2"} and "epic boons" in ln.text.lower():
            s_i = idx + 1
            break
    for name, body_lines in _slice_by_headings(eb_stream[s_i:], boons, {"h3"}):
        req = "Level 19+"
        if body_lines and body_lines[0].kind == "submeta":
            m_req = re.search(r"Requirement:\s*([^)]+)\)", body_lines[0].text, re.I)
            if m_req:
                req = m_req.group(1).strip()
        md = _lines_to_markdown(body_lines, h2_level="###", h3_level="####")
        if md:
            options.append(_make_option(name, "feat", "Epic Boon", md, requirement=req))

    # --- G. Backgrounds (pp. 51-55) ---
    bgs = _toc_children(toc, "Backgrounds", 3)
    bg_stream = _extract_stream(doc, 51, 55, skip_wide_tables=True)
    for idx, ln in enumerate(bg_stream):
        if ln.kind in {"h1", "h2"} and "apex backgrounds" in ln.text.lower():
            bg_stream = bg_stream[:idx]
            break
    for name, body_lines in _slice_by_headings(bg_stream, bgs, {"h2"}):
        md = _lines_to_markdown(body_lines, h2_level="###", h3_level="####")
        if md:
            options.append(_make_option(name, "background", "Background", md))

    # --- H. Apex Backgrounds (pp. 55-57) ---
    abgs = _toc_children(toc, "Apex Backgrounds", 3)
    abg_stream = _extract_stream(doc, 55, 57, skip_wide_tables=True)
    s_i = 0
    e_i = len(abg_stream)
    for idx, ln in enumerate(abg_stream):
        if ln.kind in {"h1", "h2"} and "apex backgrounds" in ln.text.lower():
            s_i = idx + 1
        if ln.kind in {"h1", "h2"} and _norm_key(ln.text) == "origin":
            e_i = idx
            break
    for name, body_lines in _slice_by_headings(abg_stream[s_i:e_i], abgs, {"h2"}):
        md = _lines_to_markdown(body_lines, h2_level="###", h3_level="####")
        if md:
            options.append(_make_option(name, "background", "Apex Background", md))

    # Deduplicate / disambiguate any name collisions across option categories
    seen: dict[str, int] = {}
    for opt in options:
        lk = opt["name"].lower()
        seen[lk] = seen.get(lk, 0) + 1
    final_seen: set[str] = set()
    for opt in options:
        lk = opt["name"].lower()
        if seen[lk] > 1:
            cat_lbl = opt["features"]["option_category"]
            opt["name"] = f"{opt['name']} ({cat_lbl})"
            lk = opt["name"].lower()
        final_seen.add(lk)

    # Sort deterministically by kind, category, name
    kind_order = {"ladder": 0, "archetype": 1, "feat": 2, "background": 3}
    options.sort(
        key=lambda o: (
            kind_order.get(o["features"]["option_kind"], 9),
            o["features"]["option_category"].lower(),
            o["name"].lower(),
        )
    )
    return options


def main() -> None:
    if not PDF_PATH.is_file():
        raise FileNotFoundError(f"Martial Manual PDF not found at {PDF_PATH}")
    doc = pymupdf.open(str(PDF_PATH))
    toc = doc.get_toc()

    # 1. Classes
    classes = extract_classes(doc, toc)
    (OUT_UM5 / "classes.json").write_text(
        json.dumps({"style": STYLE_UM5, "kind": "classes", "items": classes}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote data/um5/classes.json: {len(classes)} classes")

    # 2. Apex Talents
    talents = extract_apex_talents(doc, toc)
    (OUT_UM5 / "spells_martial_manual.json").write_text(
        json.dumps({"style": STYLE_UM5, "kind": "spells", "items": talents}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote data/um5/spells_martial_manual.json: {len(talents)} Apex talents")

    # 3. Character Options
    options = extract_character_options(doc, toc)
    (OUT_UM5 / "character_options_martial_manual.json").write_text(
        json.dumps({"style": STYLE_UM5, "kind": "abilities", "items": options}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote data/um5/character_options_martial_manual.json: {len(options)} character options")


if __name__ == "__main__":
    main()
