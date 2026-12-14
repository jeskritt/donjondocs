"""Offline extractor & verifier normalizing Daggerheart Core (SRD 1.0) and Hope & Fear PDFs
into clean DonjonDocs JSON catalogs under `data/daggerheart/`.

Sources (DPCGL / Daggerheart SRD 2.0):
- Core SRD: G:\\My Drive\\RPG\\Daggerheart\\Daggerheart-SRD-9-09-25.pdf
- Hope & Fear: G:\\My Drive\\RPG\\Daggerheart\\Daggerheart_HF_Full_Art_and_Printer_Friendly_Cards_-_8-14-26.pdf

Usage:
    python scripts/sync_daggerheart_data.py
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

import pymupdf


SRD_PDF = Path(r"G:\My Drive\RPG\Daggerheart\Daggerheart-SRD-9-09-25.pdf")
HF_PDF = Path(r"G:\My Drive\RPG\Daggerheart\Daggerheart_HF_Full_Art_and_Printer_Friendly_Cards_-_8-14-26.pdf")
OUT_DIR = Path(__file__).resolve().parents[1] / "data" / "daggerheart"
STYLE_NAME = "Daggerheart"

_LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\u00ad": "",
    "\u00a0": " ",
    "\u200b": "",
    "\uf0e0": "->",
    # Daggerheart SRD & Hope & Fear Private Use Area (PUA) tabular digits in stat blocks
    "\ue53f": "0",
    "\ue540": "0",
    "\ue541": "1",
    "\ue542": "2",
    "\ue543": "3",
    "\ue544": "4",
    "\ue545": "5",
    "\ue546": "6",
    "\ue547": "7",
    "\ue548": "8",
    "\ue549": "9",
}

_TRAITS_SET = {"Agility", "Strength", "Finesse", "Instinct", "Presence", "Knowledge"}


_FF_WORD_ENDINGS = frozenset(
    {
        "off", "staff", "cliff", "bluff", "scuff", "snuff", "stuff", "puff", "buff",
        "gruff", "cuff", "muff", "skiff", "stiff", "whiff", "riff", "scoff", "doff",
        "sheriff", "mastiff", "plaintiff", "bailiff", "tariff", "chaff", "quaff",
        "gaff", "quarterstaff", "flagstaff", "distaff", "midriff",
    }
)


def _fix_ff_ligature(m: re.Match) -> str:
    word = m.group(1) + "ff"
    if word.lower() in _FF_WORD_ENDINGS:
        return f"{word} {m.group(2)}"
    return f"{word}{m.group(2)}"


def clean_text(raw: str) -> str:
    if not raw:
        return ""
    s = raw
    for k, v in _LIGATURES.items():
        s = s.replace(k, v)
    s = re.sub(r"([a-z])-\s*\n\s*([a-z])", r"\1\2", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    # PyMuPDF's dict extractor expands fi/fl/ffi/ffl/ff ligatures to ASCII while keeping
    # the PDF's spurious trailing space (e.g. "Diffi culty", "fl oating", "Wyrmfi end").
    s = re.sub(r"\b([A-Za-z]*(?:ffi|ffl|fi|fl))[ \t]+([a-z])", r"\1\2", s)
    s = re.sub(r"\b([A-Za-z]*)ff[ \t]+([a-z])", _fix_ff_ligature, s)
    s = re.sub(r"\s+([.,;:!?])", r"\1", s)
    s = re.sub(r"(\d)\s*-\s*mile", r"\1-mile", s)
    return s.strip()


def _is_art_caption_span(span: dict) -> bool:
    font = str(span.get("font") or "")
    size = float(span.get("size") or 0.0)
    if "EllisHand" in font:
        return True
    if size > 0 and size < 6.8:
        return True
    return False


def reflow_paragraphs(lines: list[str]) -> str:
    """Join wrapped PDF lines into clean Markdown paragraphs & bullet lists."""
    out: list[str] = []
    buf: list[str] = []

    def _flush() -> None:
        if buf:
            out.append(" ".join(buf).strip())
            buf.clear()

    for raw in lines:
        line = clean_text(raw)
        if not line:
            _flush()
            continue
        if line.startswith("•") or line.startswith("- "):
            _flush()
            bullet_txt = line.lstrip("•- ").strip()
            buf.append(f"- {bullet_txt}")
        elif re.match(r"^[A-Z][A-Za-z0-9’' \-]+:\s", line) and buf and not buf[-1].endswith(":"):
            _flush()
            prefix, rest = line.split(":", 1)
            buf.append(f"**{prefix.strip()}:** {rest.strip()}")
        else:
            if not buf:
                if re.match(r"^[A-Z][A-Za-z0-9’' \-]+:\s", line):
                    prefix, rest = line.split(":", 1)
                    buf.append(f"**{prefix.strip()}:** {rest.strip()}")
                else:
                    buf.append(line)
            else:
                buf.append(line)
    _flush()
    text = "\n\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return clean_text(text)


def extract_column_lines(
    page: pymupdf.Page,
    col_bounds: list[tuple[float, float]],
    *,
    y_min: float = 30.0,
    y_max: float = 738.0,
    skip_sidebar_callouts: bool = False,
) -> list[list[str]]:
    """Return cleaned line lists, one per column, reading strictly top-to-bottom per column.

    Filters out `EllisHandRegular` art captions, running footers, and optional
    Hope & Fear sidebar boxes.
    """
    cols: list[list[tuple[float, float, str, str]]] = [[] for _ in col_bounds]
    d = page.get_text("dict")
    for block in d.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            x0, y0, x1, y1 = line["bbox"]
            if y0 < y_min or y0 >= y_max:
                continue
            spans = [s for s in line.get("spans", []) if not _is_art_caption_span(s)]
            if not spans:
                continue
            txt = clean_text("".join(s.get("text", "") for s in spans))
            if not txt:
                continue
            if txt in {
                "Daggerheart SRD",
                "Daggerheart © Darrington Press 2025",
                "Daggerheart © Darrington Press 2026",
            } or txt.startswith("Chapter "):
                continue
            if re.fullmatch(r"\d{1,3}", txt) and y0 > 710:
                continue
            font0 = str(spans[0].get("font") or "")
            cx = x0 + 4.0
            for idx, (lo, hi) in enumerate(col_bounds):
                if lo <= cx < hi:
                    cols[idx].append((y0, x0, txt, font0))
                    break

    result: list[list[str]] = []
    for c in cols:
        c.sort(key=lambda t: (round(t[0] / 3.0), t[1]))
        merged: list[tuple[str, str]] = []
        last_y: float | None = None
        for y0, _x0, txt, font0 in c:
            if last_y is not None and abs(y0 - last_y) <= 3.0 and merged:
                prev_txt, prev_font = merged[-1]
                merged[-1] = (f"{prev_txt} {txt}".strip(), prev_font)
            else:
                merged.append((txt, font0))
                last_y = y0
        if skip_sidebar_callouts:
            # Drop Hope & Fear italicized narrative sidebar boxes (e.g. "When to Choose the Reborne Community",
            # "Examining Divinity in Daggerheart", "Angels in the Hallows Above") — those are standalone
            # BoldItalic heading lines with NO colon (`:`) and NO trailing period, whereas actual features
            # start with `<Feature Name>:` in BoldItalic followed by body text on the same line.
            cleaned_col: list[str] = []
            in_sidebar = False
            for txt, font0 in merged:
                if (
                    "BoldItalic" in font0
                    and ":" not in txt
                    and not txt.endswith((".", "!", "?"))
                    and len(txt.split()) >= 2
                ):
                    in_sidebar = True
                    continue
                if txt.isupper() and (
                    "FEATURE" in txt
                    or "ANCESTRY" in txt
                    or "COMMUNITY" in txt
                    or "TRANSFORMATION" in txt
                ):
                    in_sidebar = False
                if not in_sidebar:
                    cleaned_col.append(txt)
            result.append(cleaned_col)
        else:
            result.append([t for t, _ in merged])
    return result


def title_case_card(name: str) -> str:
    """Convert ALL CAPS PDF card headings to clean Title Case preserving small words & apostrophes."""
    small = {"of", "the", "a", "an", "in", "on", "to", "for", "and", "or", "with", "at", "by", "from", "into", "through"}
    words = re.split(r"(\s+|-)", name.strip())
    out = []
    first_word = True
    for w in words:
        if not w or w.isspace() or w == "-":
            out.append(w)
            continue
        low = w.lower()
        if not first_word and low in small:
            out.append(low)
        else:
            if "'" in w or "’" in w:
                sep = "’" if "’" in w else "'"
                parts = w.split(sep)
                out.append(parts[0].capitalize() + sep + parts[1].lower())
            else:
                out.append(w.capitalize())
        first_word = False
    return "".join(out)


# ---------------------------------------------------------------------------
# 1. Domain Cards (Core SRD 189 + Hope & Fear Dread 21 = 210)
# ---------------------------------------------------------------------------

_DOMAIN_HEADER_RE = re.compile(r"^Level\s+(\d+)\s+([A-Za-z]+)\s+(Ability|Spell|Grimoire)$")
_RECALL_RE = re.compile(r"^Recall\s+Cost:\s*(\d+)$", re.I)


def parse_domain_card_stream(lines: list[str], reference: str) -> list[dict]:
    cards: list[dict] = []
    n = len(lines)
    meta_indices: list[tuple[int, int, str, str]] = []
    for idx, line in enumerate(lines):
        m = _DOMAIN_HEADER_RE.match(line)
        if m:
            meta_indices.append((idx, int(m.group(1)), m.group(2), m.group(3)))

    for pos, (m_idx, lvl, domain, kind) in enumerate(meta_indices):
        title_lines: list[str] = []
        t_idx = m_idx - 1
        while t_idx >= 0 and len(title_lines) < 3:
            cand = lines[t_idx].strip()
            if not cand:
                t_idx -= 1
                continue
            if cand.endswith(" DOMAIN") and cand.isupper():
                break
            if cand in {"DOMAIN CARD REFERENCE", "APPENDIX"} or "This section contains" in cand:
                break
            if cand == cand.upper() and any(ch.isalpha() for ch in cand) and len(cand) <= 45 and not cand.startswith("•"):
                if cand.endswith((".", "!", "?")):
                    break
                title_lines.insert(0, cand)
                t_idx -= 1
            else:
                break
        title = title_case_card(" ".join(title_lines))

        body_start = m_idx + 1
        recall_cost = 0
        if body_start < n:
            rm = _RECALL_RE.match(lines[body_start])
            if rm:
                recall_cost = int(rm.group(1))
                body_start += 1

        if pos + 1 < len(meta_indices):
            next_m_idx = meta_indices[pos + 1][0]
            body_end = next_m_idx - 1
            skipped_title = 0
            while body_end > body_start and skipped_title < 3:
                cand = lines[body_end].strip()
                if cand.endswith(" DOMAIN") and cand.isupper():
                    body_end -= 1
                    continue
                if cand == cand.upper() and any(ch.isalpha() for ch in cand) and len(cand) <= 45 and not cand.startswith("•") and not cand.endswith((".", "!", "?")):
                    body_end -= 1
                    skipped_title += 1
                else:
                    break
            while body_end >= body_start and lines[body_end].strip().endswith(" DOMAIN") and lines[body_end].strip().isupper():
                body_end -= 1
            body_lines = lines[body_start : body_end + 1]
        else:
            body_lines = lines[body_start:]

        body_md = reflow_paragraphs(body_lines)
        cards.append(
            {
                "card_type": "domain",
                "subtype": kind,
                "category": domain,
                "title": title,
                "level": lvl,
                "cost": f"Recall {recall_cost}",
                "tags": [domain, kind, f"Level {lvl}"],
                "meta": {
                    "domain": domain,
                    "recall_cost": recall_cost,
                    "card_kind": kind,
                },
                "body_md": body_md,
                "reference": reference,
            }
        )
    return cards


def extract_all_domain_cards(srd: pymupdf.Document, hf: pymupdf.Document) -> list[dict]:
    srd_lines: list[str] = []
    srd_cols = [(0, 306), (306, 612), (612, 918), (918, 1224)]
    for pno in range(60, len(srd) + 1):
        for col in extract_column_lines(srd[pno - 1], srd_cols, y_min=30, y_max=738):
            srd_lines.extend(col)
    start_idx = next(i for i, l in enumerate(srd_lines) if l == "ARCANA DOMAIN")
    core_cards = parse_domain_card_stream(srd_lines[start_idx:], "Daggerheart SRD")

    hf_lines: list[str] = []
    for pno, bounds in [
        (181, [(0, 220), (220, 388), (388, 612)]),
        (182, [(0, 235), (235, 405), (405, 612)]),
    ]:
        for col in extract_column_lines(hf[pno - 1], bounds, y_min=30, y_max=742):
            hf_lines.extend(col)
    hf_start = next(i for i, l in enumerate(hf_lines) if l == "DREAD DOMAIN")
    dread_cards = parse_domain_card_stream(hf_lines[hf_start:], "Daggerheart: Hope & Fear")

    return core_cards + dread_cards


# ---------------------------------------------------------------------------
# 2. Ancestries (18 Core + 6 Hope & Fear = 24)
# ---------------------------------------------------------------------------

CORE_ANCESTRIES = [
    "CLANK", "DRAKONA", "DWARF", "ELF", "FAERIE", "FAUN", "FIRBOLG", "FUNGRIL",
    "GALAPA", "GIANT", "GOBLIN", "HALFLING", "HUMAN", "INFERNIS", "KATARI",
    "ORC", "RIBBET", "SIMIAH",
]


def extract_ancestries(srd: pymupdf.Document, hf: pymupdf.Document) -> list[dict]:
    cards: list[dict] = []
    srd_cols = [(0, 306), (306, 612), (612, 918), (918, 1224)]
    lines: list[str] = []
    for pno in range(14, 17):
        for col in extract_column_lines(srd[pno - 1], srd_cols, y_min=30, y_max=738):
            lines.extend(col)

    start = next(i for i, l in enumerate(lines) if l == "CLANK")
    end = next(i for i, l in enumerate(lines) if l == "MIXED ANCESTRY")
    chunk = lines[start:end]

    anchors = [(idx, l) for idx, l in enumerate(chunk) if l in CORE_ANCESTRIES]
    for pos, (a_idx, name) in enumerate(anchors):
        nxt = anchors[pos + 1][0] if pos + 1 < len(anchors) else len(chunk)
        sec = chunk[a_idx + 1 : nxt]
        f_idx = next((i for i, l in enumerate(sec) if l.startswith("ANCESTRY FEATURE")), None)
        flavor = reflow_paragraphs(sec[:f_idx]) if f_idx is not None else ""
        features = reflow_paragraphs(sec[f_idx + 1 :]) if f_idx is not None else reflow_paragraphs(sec)
        body_md = features
        if flavor:
            first_para = flavor.split("\n\n")[0]
            body_md = f"*{first_para}*\n\n### Ancestry Features\n\n{features}"
        cards.append(
            {
                "card_type": "ancestry",
                "subtype": "Ancestry",
                "category": "Core",
                "title": title_case_card(name),
                "level": None,
                "cost": "",
                "tags": ["Ancestry", "Core"],
                "meta": {"expansion": "Core"},
                "body_md": body_md,
                "reference": "Daggerheart SRD",
            }
        )

    hf_anc_pages = [
        (20, "Aetheris", "Hope & Fear"),
        (22, "Earthkin", "Elemental Kin"),
        (23, "Emberkin", "Elemental Kin"),
        (24, "Skykin", "Elemental Kin"),
        (25, "Tidekin", "Elemental Kin"),
        (26, "Gnome", "Hope & Fear"),
    ]
    for pno, title, cat in hf_anc_pages:
        cols = extract_column_lines(
            hf[pno - 1], [(0, 306), (306, 612)], y_min=30, y_max=745, skip_sidebar_callouts=True
        )
        all_l = cols[0] + cols[1]
        f_idx = next((i for i, l in enumerate(all_l) if "ANCESTRY FEATURE" in l.upper()), None)
        intro_lines = [l for l in cols[0] if l.upper() != title.upper() and "ELEMENTAL KIN" not in l.upper()]
        if f_idx is not None and f_idx < len(cols[0]):
            intro_lines = cols[0][1:f_idx]
        feat_lines = all_l[f_idx + 1 :] if f_idx is not None else []
        flavor = reflow_paragraphs(intro_lines).split("\n\n")[0] if intro_lines else ""
        features = reflow_paragraphs(feat_lines)
        body_md = f"*{flavor}*\n\n### Ancestry Features\n\n{features}" if flavor else features
        cards.append(
            {
                "card_type": "ancestry",
                "subtype": "Ancestry",
                "category": cat,
                "title": title,
                "level": None,
                "cost": "",
                "tags": ["Ancestry", "Hope & Fear"] + (["Elemental Kin"] if cat == "Elemental Kin" else []),
                "meta": {"expansion": "Hope & Fear"},
                "body_md": body_md,
                "reference": "Daggerheart: Hope & Fear",
            }
        )
    return cards


# ---------------------------------------------------------------------------
# 3. Communities (9 Core + 6 Hope & Fear = 15)
# ---------------------------------------------------------------------------

CORE_COMMUNITIES = [
    "HIGHBORNE", "LOREBORNE", "ORDERBORNE", "RIDGEBORNE", "SEABORNE",
    "SLYBORNE", "UNDERBORNE", "WANDERBORNE", "WILDBORNE",
]


def extract_communities(srd: pymupdf.Document, hf: pymupdf.Document) -> list[dict]:
    cards: list[dict] = []
    srd_cols = [(0, 306), (306, 612), (612, 918), (918, 1224)]
    lines: list[str] = []
    for pno in (17, 18):
        for col in extract_column_lines(srd[pno - 1], srd_cols, y_min=30, y_max=738):
            lines.extend(col)

    start = next(i for i, l in enumerate(lines) if l == "HIGHBORNE")
    end = next(i for i, l in enumerate(lines) if l in {"CORE MECHANICS", "FLOW OF THE GAME"})
    chunk = lines[start:end]

    anchors = [(i, l) for i, l in enumerate(chunk) if l in CORE_COMMUNITIES]
    for pos, (a_idx, name) in enumerate(anchors):
        nxt = anchors[pos + 1][0] if pos + 1 < len(anchors) else len(chunk)
        sec = chunk[a_idx + 1 : nxt]
        f_idx = next((i for i, l in enumerate(sec) if "COMMUNITY FEATURE" in l), None)
        pre = reflow_paragraphs(sec[:f_idx]) if f_idx is not None else ""
        feat = reflow_paragraphs(sec[f_idx + 1 :]) if f_idx is not None else ""
        paras = [p for p in pre.split("\n\n") if p.strip()]
        adj = next((p for p in paras if "are often " in p.lower()), "")
        body_parts = []
        if paras:
            body_parts.append(f"*{paras[0]}*")
        if adj and adj != paras[0]:
            body_parts.append(f"**Traits:** {adj}")
        body_parts.append(f"### Community Feature\n\n{feat}")
        cards.append(
            {
                "card_type": "community",
                "subtype": "Community",
                "category": "Core",
                "title": title_case_card(name),
                "level": None,
                "cost": "",
                "tags": ["Community", "Core"],
                "meta": {"expansion": "Core"},
                "body_md": "\n\n".join(body_parts),
                "reference": "Daggerheart SRD",
            }
        )

    hf_comm_pages = [
        (28, "Duneborne"),
        (29, "Freeborne"),
        (30, "Frostborne"),
        (31, "Hearthborne"),
        (32, "Reborne"),
        (33, "Warborne"),
    ]
    for pno, title in hf_comm_pages:
        cols = extract_column_lines(
            hf[pno - 1], [(0, 315), (315, 612)], y_min=30, y_max=745, skip_sidebar_callouts=True
        )
        all_l = [l for l in (cols[0] + cols[1]) if l.upper() != title.upper()]
        f_idx = next((i for i, l in enumerate(all_l) if "COMMUNITY FEATURE" in l.upper()), None)
        pre = reflow_paragraphs(all_l[:f_idx]) if f_idx is not None else ""
        feat = reflow_paragraphs(all_l[f_idx + 1 :]) if f_idx is not None else ""
        paras = [p for p in pre.split("\n\n") if p.strip()]
        adj = next((p for p in paras if "are often " in p.lower()), "")
        body_parts = []
        if paras:
            body_parts.append(f"*{paras[0]}*")
        if adj and adj != paras[0]:
            body_parts.append(f"**Traits:** {adj}")
        body_parts.append(f"### Community Feature\n\n{feat}")
        cards.append(
            {
                "card_type": "community",
                "subtype": "Community",
                "category": "Hope & Fear",
                "title": title,
                "level": None,
                "cost": "",
                "tags": ["Community", "Hope & Fear"],
                "meta": {"expansion": "Hope & Fear"},
                "body_md": "\n\n".join(body_parts),
                "reference": "Daggerheart: Hope & Fear",
            }
        )
    return cards


# ---------------------------------------------------------------------------
# 4. Transformations (Hope & Fear: 6)
# ---------------------------------------------------------------------------

def extract_transformations(hf: pymupdf.Document) -> list[dict]:
    cards: list[dict] = []
    hf_trans_pages = [
        (36, "Demigod"),
        (37, "Ghost"),
        (38, "Reanimated"),
        (39, "Shapeshifter"),
        (40, "Vampire"),
        (41, "Werewolf"),
    ]
    for pno, title in hf_trans_pages:
        cols = extract_column_lines(
            hf[pno - 1], [(0, 310), (310, 612)], y_min=30, y_max=745, skip_sidebar_callouts=True
        )
        all_l = cols[0] + cols[1]
        f_idx = next((i for i, l in enumerate(all_l) if "TRANSFORMATION FEATURE" in l.upper()), None)
        intro_lines = [l for l in cols[0] if l.upper() != title.upper()]
        if f_idx is not None and f_idx < len(cols[0]):
            intro_lines = cols[0][1:f_idx]
        raw_feat_lines = all_l[f_idx + 1 :] if f_idx is not None else []
        feat_lines: list[str] = []
        for l in raw_feat_lines:
            if l.upper() in {"BACKGROUND QUESTIONS", "CONNECTIONS", "PLAYING A TRANSFORMATION"} or l.upper().startswith("BACKGROUND QUESTION"):
                break
            feat_lines.append(l)
        flavor = reflow_paragraphs(intro_lines).split("\n\n")[0] if intro_lines else ""
        features = reflow_paragraphs(feat_lines)
        body_md = f"*{flavor}*\n\n### Transformation Features\n\n{features}" if flavor else features
        cards.append(
            {
                "card_type": "transformation",
                "subtype": "Transformation",
                "category": "Hope & Fear",
                "title": title,
                "level": None,
                "cost": "",
                "tags": ["Transformation", "Hope & Fear"],
                "meta": {"expansion": "Hope & Fear"},
                "body_md": body_md,
                "reference": "Daggerheart: Hope & Fear",
            }
        )
    return cards


# ---------------------------------------------------------------------------
# 5. Subclasses (18 Core + 8 Hope & Fear = 26)
# ---------------------------------------------------------------------------

CORE_SUBCLASS_MAP: list[tuple[str, str, str]] = [
    ("Bard", "TROUBADOUR", "Troubadour"),
    ("Bard", "WORDSMITH", "Wordsmith"),
    ("Druid", "WARDEN OF THE ELEMENTS", "Warden of the Elements"),
    ("Druid", "WARDEN OF RENEWAL", "Warden of Renewal"),
    ("Guardian", "STALWART", "Stalwart"),
    ("Guardian", "VENGEANCE", "Vengeance"),
    ("Ranger", "BEASTBOUND", "Beastbound"),
    ("Ranger", "WAYFINDER", "Wayfinder"),
    ("Rogue", "NIGHTWALKER", "Nightwalker"),
    ("Rogue", "SYNDICATE", "Syndicate"),
    ("Seraph", "DIVINE WIELDER", "Divine Wielder"),
    ("Seraph", "WINGED SENTINEL", "Winged Sentinel"),
    ("Sorcerer", "ELEMENTAL ORIGIN", "Elemental Origin"),
    ("Sorcerer", "PRIMAL ORIGIN", "Primal Origin"),
    ("Warrior", "CALL OF THE BRAVE", "Call of the Brave"),
    ("Warrior", "CALL OF THE SLAYER", "Call of the Slayer"),
    ("Wizard", "SCHOOL OF KNOWLEDGE", "School of Knowledge"),
    ("Wizard", "SCHOOL OF WAR", "School of War"),
]

HF_SUBCLASS_MAP: list[tuple[str, int, int, str, str]] = [
    ("Assassin", 9, 10, "EXECUTIONERS GUILD", "Executioners Guild"),
    ("Assassin", 9, 10, "POISONERS GUILD", "Poisoners Guild"),
    ("Brawler", 11, 13, "JUGGERNAUT", "Juggernaut"),
    ("Brawler", 11, 13, "MARTIAL ARTIST", "Martial Artist"),
    ("Warlock", 15, 16, "PACT OF THE ENDLESS", "Pact of the Endless"),
    ("Warlock", 15, 16, "PACT OF THE WRATHFUL", "Pact of the Wrathful"),
    ("Witch", 17, 18, "HEDGE", "Hedge"),
    ("Witch", 17, 18, "MOON", "Moon"),
]


def _parse_subclass_section(lines: list[str], hero_class: str, title: str, reference: str) -> dict:
    stop_markers = {
        "BACKGROUND QUESTIONS",
        "CONNECTIONS",
        "RANGER COMPANION",
        "BEASTFORM OPTIONS",
        "MARTIAL STANCES",
        "ANCESTRIES",
        "SPHERE OF INFLUENCE EXAMPLES",
    }
    trimmed: list[str] = []
    for l in lines:
        if l.upper() in stop_markers:
            break
        trimmed.append(l)

    spellcast = ""
    for i, l in enumerate(trimmed):
        if l.upper().startswith("SPELLCAST TRAIT"):
            rest = re.split(r"trait", l, maxsplit=1, flags=re.I)[1].strip(" :-—")
            if rest:
                spellcast = rest.title()
            elif i + 1 < len(trimmed):
                spellcast = trimmed[i + 1].strip().title()
            break

    body_parts: list[str] = []
    section_names = ("FOUNDATION FEATURE", "SPECIALIZATION FEATURE", "MASTERY FEATURE")
    cur_head: str | None = None
    cur_buf: list[str] = []
    intro_buf: list[str] = []

    def _flush_sec() -> None:
        if cur_head and cur_buf:
            body_parts.append(f"### {cur_head}\n\n{reflow_paragraphs(cur_buf)}")
            cur_buf.clear()

    skip_next = False
    for i, l in enumerate(trimmed):
        if skip_next:
            skip_next = False
            continue
        up = l.upper()
        if up.startswith("SPELLCAST TRAIT"):
            if not re.split(r"trait", l, maxsplit=1, flags=re.I)[1].strip(" :-—"):
                skip_next = True
            continue
        matched_head = None
        for sh in section_names:
            if up.startswith(sh):
                matched_head = title_case_card(l)
                break
        if matched_head:
            _flush_sec()
            cur_head = matched_head
            continue
        if cur_head is None:
            intro_buf.append(l)
        else:
            cur_buf.append(l)
    _flush_sec()

    if intro_buf:
        body_parts.insert(0, f"*{reflow_paragraphs(intro_buf)}*")

    return {
        "card_type": "subclass",
        "subtype": "Foundation",
        "category": hero_class,
        "title": title,
        "level": 1,
        "cost": f"Spellcast: {spellcast}" if spellcast else "",
        "tags": [hero_class, "Subclass"] + ([spellcast] if spellcast else []),
        "meta": {
            "hero_class": hero_class,
            "spellcast_trait": spellcast,
        },
        "body_md": "\n\n".join(body_parts),
        "reference": reference,
    }


def extract_subclasses(srd: pymupdf.Document, hf: pymupdf.Document) -> list[dict]:
    cards: list[dict] = []
    srd_cols = [(0, 306), (306, 612), (612, 918), (918, 1224)]
    lines: list[str] = []
    for pno in range(5, 15):
        for col in extract_column_lines(srd[pno - 1], srd_cols, y_min=30, y_max=738):
            lines.extend(col)

    found: list[tuple[int, str, str]] = []
    for hero_class, key, title in CORE_SUBCLASS_MAP:
        for i, l in enumerate(lines):
            if l.upper() == key and "Play the " in " ".join(lines[i + 1 : i + 4]):
                found.append((i, hero_class, title))
                break
    found.sort(key=lambda x: x[0])

    for pos, (idx, hero_class, title) in enumerate(found):
        nxt = found[pos + 1][0] if pos + 1 < len(found) else len(lines)
        cards.append(_parse_subclass_section(lines[idx + 1 : nxt], hero_class, title, "Daggerheart SRD"))

    hf_lines_by_range: dict[tuple[int, int], list[str]] = {}
    for _, p1, p2, _, _ in HF_SUBCLASS_MAP:
        if (p1, p2) not in hf_lines_by_range:
            buf: list[str] = []
            for pno in range(p1, p2 + 1):
                for col in extract_column_lines(hf[pno - 1], [(0, 306), (306, 612)], y_min=30, y_max=745):
                    buf.extend(col)
            hf_lines_by_range[(p1, p2)] = buf

    for hero_class, p1, p2, key, title in HF_SUBCLASS_MAP:
        buf = hf_lines_by_range[(p1, p2)]
        siblings = [(k, t) for hc, a, b, k, t in HF_SUBCLASS_MAP if hc == hero_class]
        pos_map = []
        for k, t in siblings:
            for i, l in enumerate(buf):
                if l.upper() == k and "Play the " in " ".join(buf[i + 1 : i + 4]):
                    pos_map.append((i, k, t))
                    break
        pos_map.sort()
        for pi, (idx, k, t) in enumerate(pos_map):
            if k == key:
                nxt = pos_map[pi + 1][0] if pi + 1 < len(pos_map) else len(buf)
                cards.append(_parse_subclass_section(buf[idx + 1 : nxt], hero_class, title, "Daggerheart: Hope & Fear"))
                break
    return cards


# ---------------------------------------------------------------------------
# 6. Beastforms (24 Core Druid) & Martial Stances (16 Hope & Fear Brawler)
# ---------------------------------------------------------------------------

def extract_beastforms_and_stances(srd: pymupdf.Document, hf: pymupdf.Document) -> list[dict]:
    cards: list[dict] = []
    srd_cols = [(0, 306), (306, 612), (612, 918), (918, 1224)]
    lines: list[str] = []
    for pno in (7, 8):
        for col in extract_column_lines(srd[pno - 1], srd_cols, y_min=30, y_max=738):
            lines.extend(col)

    start = next(i for i, l in enumerate(lines) if l == "TIER 1")
    end = next(i for i, l in enumerate(lines) if l in {"BACKGROUND QUESTIONS", "GUARDIAN"})
    chunk = lines[start:end]

    cur_tier = 1
    entries: list[tuple[int, int, str]] = []
    for i, l in enumerate(chunk):
        tm = re.fullmatch(r"TIER\s+(\d)", l)
        if tm:
            cur_tier = int(tm.group(1))
            continue
        if (
            l == l.upper()
            and any(ch.isalpha() for ch in l)
            and len(l) <= 35
            and i + 1 < len(chunk)
            and chunk[i + 1].startswith("(")
        ):
            entries.append((i, cur_tier, l))

    for pos, (idx, tier, raw_title) in enumerate(entries):
        nxt = entries[pos + 1][0] if pos + 1 < len(entries) else len(chunk)
        sec = [l for l in chunk[idx + 1 : nxt] if not re.fullmatch(r"TIER\s+\d", l)]
        examples = sec[0] if sec and sec[0].startswith("(") else ""
        rest = sec[1:] if examples else sec
        stat_line = ""
        attack_line = ""
        adv_line = ""
        feat_start = 0
        for j, l in enumerate(rest):
            if "Evasion" in l and not stat_line:
                stat_line = l
                feat_start = j + 1
            elif ("phy" in l or "mag" in l) and any(r in l for r in ("Melee", "Very Close", "Close", "Far")) and not attack_line:
                attack_line = l
                feat_start = j + 1
            elif l.startswith("Gain advantage on:") and not adv_line:
                adv_line = l
                feat_start = j + 1
            elif ":" in l and j >= feat_start:
                break
        body_parts = []
        if examples:
            body_parts.append(f"*{examples}*")
        if stat_line or attack_line:
            body_parts.append(f"**Stats:** {stat_line}" + (f" • **Attack:** {attack_line}" if attack_line else ""))
        if adv_line:
            body_parts.append(f"**{adv_line}**")
        feats = reflow_paragraphs(rest[feat_start:])
        if feats:
            body_parts.append(feats)
        cards.append(
            {
                "card_type": "beastform",
                "subtype": "Beastform",
                "category": f"Tier {tier}",
                "title": title_case_card(raw_title),
                "level": tier,
                "cost": f"Tier {tier}",
                "tags": ["Druid", "Beastform", f"Tier {tier}"],
                "meta": {"tier": tier, "stats": stat_line, "attack": attack_line},
                "body_md": "\n\n".join(body_parts),
                "reference": "Daggerheart SRD",
            }
        )

    ms_cols = extract_column_lines(hf[184 - 1], [(0, 612)], y_min=150, y_max=745)[0]
    cur_tier = 1
    stance_buf: list[tuple[int, str, str]] = []
    for l in ms_cols:
        tm = re.match(r"^KNOWN\s+TIER\s+(\d)$", l, re.I)
        if tm:
            cur_tier = int(tm.group(1))
            continue
        m = re.match(r"^([A-Z][A-Za-z \-']+):\s+(.+)$", l)
        if m and m.group(1) not in {"Focus", "MARTIAL ARTIST"}:
            stance_buf.append((cur_tier, m.group(1).strip(), m.group(2).strip()))
        elif stance_buf:
            t, nm, desc = stance_buf[-1]
            stance_buf[-1] = (t, nm, f"{desc} {l}".strip())

    for tier, name, desc in stance_buf:
        cards.append(
            {
                "card_type": "martial_stance",
                "subtype": "Martial Stance",
                "category": f"Tier {tier}",
                "title": name,
                "level": tier,
                "cost": "1 Focus",
                "tags": ["Brawler", "Martial Stance", f"Tier {tier}"],
                "meta": {"tier": tier},
                "body_md": clean_text(desc),
                "reference": "Daggerheart: Hope & Fear",
            }
        )
    return cards


# ---------------------------------------------------------------------------
# 7. Cell-Block Vertical-Center Table Parser (ZERO cross-row bleeding!)
# ---------------------------------------------------------------------------

def _extract_styled_spans(
    page: pymupdf.Page,
    x_lo: float,
    x_hi: float,
    *,
    y_min: float = 40.0,
    y_max: float = 735.0,
) -> list[dict]:
    """Return every non-caption, non-footer span in the region with bbox, text, font, size."""
    spans_out: list[dict] = []
    for block in page.get_text("dict").get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            lx0, ly0, lx1, ly1 = line["bbox"]
            if ly0 < y_min or ly0 >= y_max:
                continue
            for span in line.get("spans", []):
                if _is_art_caption_span(span):
                    continue
                sx0, sy0, sx1, sy1 = span["bbox"]
                if sx0 < x_lo or sx0 >= x_hi:
                    continue
                txt = clean_text(span.get("text", ""))
                if not txt:
                    continue
                spans_out.append(
                    {
                        "x0": sx0,
                        "y0": sy0,
                        "x1": sx1,
                        "y1": sy1,
                        "yc": 0.5 * (sy0 + sy1),
                        "text": txt,
                        "font": str(span.get("font") or ""),
                        "size": float(span.get("size") or 0.0),
                    }
                )
    return spans_out


def _spans_to_lines(spans: list[dict]) -> list[dict]:
    """Group spans sharing the same visual y line (within 3pt) inside a single column."""
    if not spans:
        return []
    ordered = sorted(spans, key=lambda s: (round(s["yc"] / 3.0), s["x0"]))
    lines: list[dict] = []
    for sp in ordered:
        if lines and abs(sp["yc"] - lines[-1]["yc"]) <= 3.0:
            cur = lines[-1]
            cur["text"] = f"{cur['text']} {sp['text']}".strip()
            cur["x1"] = max(cur["x1"], sp["x1"])
            cur["y0"] = min(cur["y0"], sp["y0"])
            cur["y1"] = max(cur["y1"], sp["y1"])
            cur["yc"] = 0.5 * (cur["y0"] + cur["y1"])
            cur["spans"].append(sp)
        else:
            lines.append(
                {
                    "x0": sp["x0"],
                    "y0": sp["y0"],
                    "x1": sp["x1"],
                    "y1": sp["y1"],
                    "yc": sp["yc"],
                    "text": sp["text"],
                    "font0": sp["font"],
                    "size0": sp["size"],
                    "spans": [sp],
                }
            )
    return lines


def _cluster_column_cells(col_lines: list[dict], *, max_line_gap: float = 11.2, break_on_bold_italic: bool = False) -> list[dict]:
    """Group wrapped lines belonging to the same table cell into one cell-block.

    Within a Daggerheart 8pt table cell, wrapped lines have baseline step ~9-10pt,
    whereas distinct table rows have a larger gap OR start with a BoldItalic feature
    name / dash (`—`).
    """
    cells: list[dict] = []
    for ln in sorted(col_lines, key=lambda l: l["yc"]):
        starts_new = False
        if not cells:
            starts_new = True
        else:
            prev = cells[-1]
            dy = ln["yc"] - prev["last_yc"]
            if dy > max_line_gap:
                starts_new = True
            elif ln["text"] in {"—", "-", "–"} or prev["text"] in {"—", "-", "–"}:
                starts_new = True
            elif break_on_bold_italic and "BoldItalic" in ln["font0"] and ":" in ln["text"]:
                # Check if previous cell already ended a sentence or is another feature
                if prev["text"].endswith((".", "!", "?", "—")) or "BoldItalic" in prev["font0"]:
                    starts_new = True

        if starts_new:
            cells.append(
                {
                    "y0": ln["y0"],
                    "y1": ln["y1"],
                    "yc": ln["yc"],
                    "last_yc": ln["yc"],
                    "text": ln["text"],
                    "font0": ln["font0"],
                }
            )
        else:
            prev = cells[-1]
            prev["y1"] = max(prev["y1"], ln["y1"])
            prev["yc"] = 0.5 * (prev["y0"] + prev["y1"])
            prev["last_yc"] = ln["yc"]
            prev["text"] = f"{prev['text']} {ln['text']}".strip()
    return cells


def _assign_cells_to_anchors(
    cells: list[dict],
    anchors: list[float],
    *,
    max_dist: float = 38.0,
) -> list[str]:
    """Assign each cell-block to the vertically-centered row anchor closest to `cell['yc']`."""
    out = ["" for _ in anchors]
    if not anchors:
        return out
    for cell in cells:
        best_idx = min(range(len(anchors)), key=lambda i: abs(cell["yc"] - anchors[i]))
        if abs(cell["yc"] - anchors[best_idx]) <= max_dist:
            out[best_idx] = f"{out[best_idx]} {cell['text']}".strip() if out[best_idx] else cell["text"]
    return out


def _detect_table_sections(
    spans: list[dict],
    header_words: tuple[str, ...],
) -> list[dict]:
    """Split a half-page's spans into table sections delimited by header rows & TIER/subheadings."""
    all_lines = _spans_to_lines(spans)
    events: list[dict] = []
    for ln in all_lines:
        txt = ln["text"]
        if txt in {"Daggerheart SRD"} or txt.startswith("Chapter "):
            continue
        tm = re.search(r"TIER\s+(\d)\s*\(", txt, re.I)
        if tm and ln["size0"] >= 10.0:
            events.append({"kind": "tier", "y": ln["y0"], "tier": int(tm.group(1))})
            continue
        if re.search(r"\bPhysical\s+Weapons\b", txt, re.I) and ln["size0"] >= 9.5:
            events.append({"kind": "dmg", "y": ln["y0"], "dmg": "Physical"})
            continue
        if re.search(r"\bMagic\s+Weapons\b", txt, re.I) and ln["size0"] >= 9.5:
            events.append({"kind": "dmg", "y": ln["y0"], "dmg": "Magic"})
            continue
        if "COMBAT WHEELCHAIR" in txt.upper() and ln["size0"] >= 10.0:
            events.append({"kind": "stop", "y": ln["y0"]})
            continue
        if txt.upper() == "CONSUMABLES" and ln["size0"] >= 12.0:
            events.append({"kind": "stop", "y": ln["y0"]})
            continue

        # Header row check (EvelethCleanRegular 8pt containing all expected header_words)
        if "Eveleth" in ln["font0"] and ln["size0"] <= 9.0:
            # Find each wanted header word's x0 among this line's spans (and any nearby header line within 12pt for 2-line headers like Base / Thresholds)
            pass

    # Find header rows directly from Eveleth 8pt spans grouped within 14pt y
    ev_spans = [s for s in spans if "Eveleth" in s["font"] and 7.0 <= s["size"] <= 9.0]
    ev_rows: list[list[dict]] = []
    for sp in sorted(ev_spans, key=lambda s: (s["y0"], s["x0"])):
        if ev_rows and abs(sp["y0"] - ev_rows[-1][0]["y0"]) <= 14.0:
            ev_rows[-1].append(sp)
        else:
            ev_rows.append([sp])

    for grp in ev_rows:
        # Map each wanted word (case-insensitive) to x0
        col_starts: list[float] = []
        ok = True
        for want in header_words:
            found_x = None
            for sp in sorted(grp, key=lambda s: s["x0"]):
                # A single span can contain multiple words or one word
                toks = sp["text"].split()
                for tok in toks:
                    if tok.upper() == want.upper():
                        found_x = sp["x0"]
                        break
                if found_x is not None:
                    break
            if found_x is None:
                ok = False
                break
            col_starts.append(found_x)
        if ok:
            events.append(
                {
                    "kind": "header",
                    "y_top": min(s["y0"] for s in grp),
                    "y_bot": max(s["y1"] for s in grp),
                    "y": min(s["y0"] for s in grp),
                    "col_starts": col_starts,
                }
            )

    events.sort(key=lambda e: e["y"])
    return events


def _slice_table_spans(spans: list[dict], y_start: float, y_end: float, col_starts: list[float]) -> list[list[dict]]:
    """Bucket 8pt QuestaSans table body spans in `[y_start, y_end)` into columns by `col_starts`."""
    cols: list[list[dict]] = [[] for _ in col_starts]
    for sp in spans:
        if sp["y0"] < y_start or sp["y0"] >= y_end:
            continue
        if "QuestaSans" not in sp["font"] or not (7.2 <= sp["size"] <= 8.6):
            continue
        x0 = sp["x0"]
        cidx = 0
        for idx, cx in enumerate(col_starts):
            if x0 >= cx - 7.0:
                cidx = idx
        cols[cidx].append(sp)
    return cols


def extract_weapons_from_pages(
    doc: pymupdf.Document,
    page_halves: list[tuple[int, float, float, str]],
    reference: str,
) -> list[dict]:
    weapons: list[dict] = []
    cur_tier = 1
    cur_dmg_cat = "Physical"
    seen_names: set[str] = set()

    for pno, x_lo, x_hi, slot_kind in page_halves:
        spans = _extract_styled_spans(doc[pno - 1], x_lo, x_hi)
        events = _detect_table_sections(spans, ("Name", "Trait", "Range", "Damage", "Burden", "Feature"))
        for idx, ev in enumerate(events):
            if ev["kind"] == "tier":
                cur_tier = ev["tier"]
            elif ev["kind"] == "dmg":
                cur_dmg_cat = ev["dmg"]
            elif ev["kind"] == "header":
                y_start = ev["y_bot"] + 1.0
                y_end = events[idx + 1]["y"] - 2.0 if idx + 1 < len(events) else 735.0
                col_spans = _slice_table_spans(spans, y_start, y_end, ev["col_starts"])
                # Anchors come from column 1 (Trait)
                trait_lines = [ln for ln in _spans_to_lines(col_spans[1]) if ln["text"] in _TRAITS_SET]
                if not trait_lines:
                    continue
                anchors = [ln["yc"] for ln in trait_lines]
                traits = [ln["text"] for ln in trait_lines]
                names = _assign_cells_to_anchors(_cluster_column_cells(_spans_to_lines(col_spans[0])), anchors)
                ranges = _assign_cells_to_anchors(_cluster_column_cells(_spans_to_lines(col_spans[2])), anchors)
                damages = _assign_cells_to_anchors(_cluster_column_cells(_spans_to_lines(col_spans[3])), anchors)
                burdens = _assign_cells_to_anchors(_cluster_column_cells(_spans_to_lines(col_spans[4])), anchors)
                feats = _assign_cells_to_anchors(
                    _cluster_column_cells(_spans_to_lines(col_spans[5]), break_on_bold_italic=True), anchors
                )

                for i in range(len(anchors)):
                    nm = clean_text(names[i])
                    if not nm:
                        continue
                    feat = clean_text(feats[i])
                    if feat in {"—", "-", "–"}:
                        feat = ""
                    if nm.lower() in seen_names:
                        nm = f"{nm} (T{cur_tier})"
                    seen_names.add(nm.lower())
                    dmg = clean_text(damages[i])
                    dmg_kind = "Magic" if "mag" in dmg.lower() else "Physical"
                    weapons.append(
                        {
                            "name": nm,
                            "type": f"{slot_kind} • {dmg_kind} • Tier {cur_tier}",
                            "damage": dmg,
                            "damage_type": dmg_kind,
                            "range": clean_text(ranges[i]),
                            "effects": json.dumps(
                                {
                                    "category": slot_kind,
                                    "tier": cur_tier,
                                    "trait": traits[i],
                                    "range": clean_text(ranges[i]),
                                    "burden": clean_text(burdens[i]),
                                    "feature": feat,
                                },
                                ensure_ascii=False,
                            ),
                            "description": feat,
                            "reference": reference,
                        }
                    )
    return weapons


def extract_armor_from_pages(
    doc: pymupdf.Document,
    page_halves: list[tuple[int, float, float]],
    reference: str,
) -> list[dict]:
    armors: list[dict] = []
    cur_tier = 1
    seen: set[str] = set()

    for pno, x_lo, x_hi in page_halves:
        spans = _extract_styled_spans(doc[pno - 1], x_lo, x_hi)
        events = _detect_table_sections(spans, ("Name", "Thresholds", "Score", "Feature"))
        for idx, ev in enumerate(events):
            if ev["kind"] == "tier":
                cur_tier = ev["tier"]
            elif ev["kind"] == "header":
                y_start = ev["y_bot"] + 1.0
                y_end = events[idx + 1]["y"] - 2.0 if idx + 1 < len(events) else 735.0
                col_spans = _slice_table_spans(spans, y_start, y_end, ev["col_starts"])
                thresh_lines = [ln for ln in _spans_to_lines(col_spans[1]) if re.search(r"\d+\s*/\s*\d+", ln["text"])]
                if not thresh_lines:
                    continue
                anchors = [ln["yc"] for ln in thresh_lines]
                names = _assign_cells_to_anchors(_cluster_column_cells(_spans_to_lines(col_spans[0])), anchors)
                scores = _assign_cells_to_anchors(_cluster_column_cells(_spans_to_lines(col_spans[2])), anchors)
                feats = _assign_cells_to_anchors(
                    _cluster_column_cells(_spans_to_lines(col_spans[3]), break_on_bold_italic=True), anchors
                )

                for i in range(len(anchors)):
                    nm = clean_text(names[i])
                    if not nm:
                        continue
                    m = re.search(r"(\d+)\s*/\s*(\d+)", thresh_lines[i]["text"])
                    if not m:
                        continue
                    major, severe = int(m.group(1)), int(m.group(2))
                    score = int(re.sub(r"\D", "", scores[i]) or 3)
                    feat = clean_text(feats[i])
                    if feat in {"—", "-", "–"}:
                        feat = ""
                    if nm.lower() in seen:
                        nm = f"{nm} (T{cur_tier})"
                    seen.add(nm.lower())
                    armors.append(
                        {
                            "name": nm,
                            "type": f"Tier {cur_tier}",
                            "armor_class": f"{major}/{severe}",
                            "base_ac": score,
                            "description": feat,
                            "effects": json.dumps(
                                {
                                    "tier": cur_tier,
                                    "base_major": major,
                                    "base_severe": severe,
                                    "base_armor_score": score,
                                    "feature": feat,
                                },
                                ensure_ascii=False,
                            ),
                            "reference": reference,
                        }
                    )
    return armors


def extract_loot_from_regions(
    doc: pymupdf.Document,
    regions: list[tuple[int, float, float, float, float, str]],
    reference: str,
) -> list[dict]:
    items_out: list[dict] = []
    seen: set[str] = set()

    for pno, x_lo, x_hi, y_min, y_max, kind in regions:
        spans = _extract_styled_spans(doc[pno - 1], x_lo, x_hi, y_min=y_min, y_max=y_max)
        events = _detect_table_sections(spans, ("ROLL", "LOOT", "DESCRIPTION"))
        for idx, ev in enumerate(events):
            if ev["kind"] != "header":
                continue
            y_start = ev["y_bot"] + 1.0
            y_end = events[idx + 1]["y"] - 2.0 if idx + 1 < len(events) else y_max
            col_spans = _slice_table_spans(spans, y_start, y_end, ev["col_starts"])
            roll_lines = [ln for ln in _spans_to_lines(col_spans[0]) if re.fullmatch(r"\d{1,2}", ln["text"])]
            if not roll_lines:
                continue
            anchors = [ln["yc"] for ln in roll_lines]
            names = _assign_cells_to_anchors(_cluster_column_cells(_spans_to_lines(col_spans[1])), anchors)
            descs = _assign_cells_to_anchors(
                _cluster_column_cells(_spans_to_lines(col_spans[2]), max_line_gap=10.8), anchors
            )
            for i in range(len(anchors)):
                nm = clean_text(names[i])
                desc = clean_text(descs[i])
                if not nm:
                    continue
                if nm.lower() in seen:
                    nm = f"{nm} ({kind})"
                seen.add(nm.lower())
                items_out.append(
                    {
                        "name": nm,
                        "type": kind,
                        "description": desc,
                        "value": f"Roll {roll_lines[i]['text']}",
                        "is_consumable": kind == "Consumable",
                        "reference": reference,
                    }
                )
    return items_out


# ---------------------------------------------------------------------------
# 8. Adversaries & Environments (Core SRD + Hope & Fear -> GlobalAbility)
# ---------------------------------------------------------------------------

_ADV_TYPES = ("Bruiser", "Horde", "Leader", "Minion", "Ranged", "Skulk", "Social", "Solo", "Standard", "Support")
_ENV_TYPES = ("Event", "Exploration", "Social", "Traversal")

_ADV_TIER_RE = re.compile(
    r"^Tier\s+([1-4])\s+(Bruiser|Horde|Leader|Minion|Ranged|Skulk|Social|Solo|Standard|Support)(?:\s*\(([^)]+)\))?",
    re.I,
)
_ENV_TIER_RE = re.compile(
    r"^Tier\s+([1-4])\s+(Event|Exploration|Social|Traversal)\b",
    re.I,
)
_FEATURE_LINE_RE = re.compile(
    r"^([A-Z0-9][A-Za-z0-9’'\"()/\- ,&!?+]+?)\s*[-–—]\s*(Action|Reaction|Passive|Evolution|Pool)\s*:\s*(.*)$"
)
_FEAR_COST_RE = re.compile(r"\bspend\s+(a|an|1|2|3|4|5|any number of|X|\d+)\s+Fear\b", re.I)


def _extract_fear_features(feat_lines: list[str]) -> tuple[list[dict], list[str]]:
    """Parse structured feature entries from lines following `FEATURES`."""
    entries: list[dict] = []
    cur: dict | None = None
    for raw in feat_lines:
        ln = clean_text(raw)
        if not ln:
            continue
        m = _FEATURE_LINE_RE.match(ln)
        if m:
            if cur is not None:
                entries.append(cur)
            cur = {
                "name": m.group(1).strip(),
                "kind": m.group(2).strip(),
                "text": m.group(3).strip(),
            }
        elif cur is not None:
            if ln.startswith("•") or ln.startswith("- "):
                cur["text"] = f"{cur['text']}\n- {ln.lstrip('•- ').strip()}"
            else:
                cur["text"] = f"{cur['text']} {ln}".strip()
        else:
            # Pre-feature note line
            entries.append({"name": "Note", "kind": "Passive", "text": ln})
    if cur is not None:
        entries.append(cur)

    fear_feats: list[dict] = []
    md_lines: list[str] = []
    for ent in entries:
        txt = clean_text(ent["text"])
        md_lines.append(f"- **{ent['name']} — {ent['kind']}:** {txt}")
        fm = _FEAR_COST_RE.search(txt)
        if fm:
            raw_cost = fm.group(1).lower()
            cost_int = 1 if raw_cost in {"a", "an", "x", "any number of"} else int(raw_cost)
            fear_feats.append(
                {
                    "name": ent["name"],
                    "kind": ent["kind"],
                    "cost": cost_int,
                    "variable_cost": raw_cost in {"x", "any number of"},
                    "text": txt,
                }
            )
    return fear_feats, md_lines


def _split_statblock_stream(lines: list[str], header_re: re.Pattern, *, is_env: bool = False) -> list[tuple[str, re.Match, list[str]]]:
    """Split a linear column-ordered stream of lines into `(title, tier_match, body_lines)` tuples."""
    anchors: list[tuple[int, str, re.Match]] = []
    stop_banners = {
        "TIER 1 ADVERSARIES", "TIER 2 ADVERSARIES", "TIER 3 ADVERSARIES", "TIER 4 ADVERSARIES",
        "TIER 1 ENVIRONMENTS", "TIER 2 ENVIRONMENTS", "TIER 3 ENVIRONMENTS", "TIER 4 ENVIRONMENTS",
        "ADDITIONAL GM GUIDANCE", "THE WITHERWILD CAMPAIGN FRAME", "USING ENVIRONMENTS",
        "ENVIRONMENT STAT BLOCKS", "CHAPTER FOUR:", "CAMPAIGN FRAMES",
    }

    for idx, ln in enumerate(lines):
        m = header_re.match(ln)
        if not m:
            continue
        # For Adversaries vs Environments, Social appears in both — disambiguate using nearby lines!
        lookahead = " ".join(lines[idx + 1 : idx + 12])
        if is_env and ("ATK:" in lookahead or "Thresholds:" in lookahead or "Motives & Tactics:" in lookahead):
            continue
        if not is_env and ("Impulses:" in lookahead or "Potential Adversaries:" in lookahead) and "ATK:" not in lookahead:
            continue

        # Walk back 1-2 ALL-CAPS lines immediately preceding idx to capture the stat block title
        title_parts: list[str] = []
        t_idx = idx - 1
        while t_idx >= 0 and len(title_parts) < 3:
            cand = lines[t_idx].strip()
            if not cand:
                t_idx -= 1
                continue
            up = cand.upper()
            if any(up.startswith(b) for b in stop_banners) or re.match(r"^TIER\s+[1-4]\b", up) or re.match(r"^\(LEVELS\s+\d+", up):
                break
            if cand == up and any(ch.isalpha() for ch in cand) and len(cand) <= 55 and not cand.startswith("•"):
                if cand.endswith((".", "!", "?", ":")):
                    break
                title_parts.insert(0, cand)
                t_idx -= 1
            else:
                break
        if not title_parts:
            continue
        anchors.append((idx, title_case_card(" ".join(title_parts)), m))

    blocks: list[tuple[str, re.Match, list[str]]] = []
    for pos, (a_idx, title, m) in enumerate(anchors):
        if pos + 1 < len(anchors):
            nxt_idx = anchors[pos + 1][0]
            # Walk back past next title lines & optional TIER banner
            end_idx = nxt_idx - 1
            skipped = 0
            while end_idx > a_idx and skipped < 3:
                cand = lines[end_idx].strip()
                up = cand.upper()
                if any(up.startswith(b) for b in stop_banners) or re.match(r"^TIER\s+[1-4]\b", up) or re.match(r"^\(LEVELS\s+\d+", up):
                    end_idx -= 1
                    continue
                if cand == up and any(ch.isalpha() for ch in cand) and len(cand) <= 55 and not cand.startswith("•") and not cand.endswith((".", "!", "?", ":")):
                    end_idx -= 1
                    skipped += 1
                else:
                    break
            while end_idx > a_idx:
                up = lines[end_idx].strip().upper()
                if any(up.startswith(b) for b in stop_banners) or re.match(r"^TIER\s+[1-4]\s+(ADVERSAR|ENVIRON)", up) or re.match(r"^\(LEVELS\s+\d+", up):
                    end_idx -= 1
                else:
                    break
            body = lines[a_idx + 1 : end_idx + 1]
        else:
            body = lines[a_idx + 1 :]
        # Trim any trailing section headers (e.g. ADDITIONAL GM GUIDANCE, USING ENVIRONMENTS)
        trimmed: list[str] = []
        for bl in body:
            up = bl.strip().upper()
            if any(up.startswith(b) for b in ("ADDITIONAL GM GUIDANCE", "THE WITHERWILD", "USING ENVIRONMENTS", "ENVIRONMENT STAT BLOCKS", "CHAPTER FOUR")):
                break
            trimmed.append(bl)
        blocks.append((title, m, trimmed))
    return blocks


def _parse_adversary_block(title: str, tier_match: re.Match, body_lines: list[str], reference: str) -> dict:
    tier = int(tier_match.group(1))
    adv_type = tier_match.group(2).title()
    horde_note = (tier_match.group(3) or "").strip()

    feat_idx = next((i for i, l in enumerate(body_lines) if l.strip().upper() == "FEATURES"), len(body_lines))
    header_lines = body_lines[:feat_idx]
    feat_lines = body_lines[feat_idx + 1 :]

    # Join header lines cleanly while keeping key labels parseable
    header_joined = "\n".join(header_lines)
    header_flat = " ".join(header_lines)

    # Flavor is everything before "Motives & Tactics:" or "Difficulty:"
    flavor_lines = []
    for l in header_lines:
        if l.startswith(("Motives & Tactics:", "Difficulty:", "ATK:", "Experience:")):
            break
        flavor_lines.append(l)
    flavor = clean_text(" ".join(flavor_lines))

    motives_m = re.search(r"Motives\s*&\s*Tactics:\s*(.+?)(?=\s*Difficulty:|$)", header_flat, re.I)
    motives = clean_text(motives_m.group(1)) if motives_m else ""

    diff_m = re.search(r"Difficulty:\s*(\d+)", header_flat, re.I)
    difficulty = int(diff_m.group(1)) if diff_m else 11

    thresh_m = re.search(r"Thresholds:\s*(None|\d+\s*/\s*\d+)", header_flat, re.I)
    major_t: int | None = None
    severe_t: int | None = None
    if thresh_m and thresh_m.group(1).lower() != "none":
        parts = [int(p.strip()) for p in thresh_m.group(1).split("/")]
        major_t, severe_t = parts[0], parts[1]

    hp_m = re.search(r"\bHP:\s*(\d+)", header_flat, re.I)
    hp_max = int(hp_m.group(1)) if hp_m else 1

    stress_m = re.search(r"\bStress:\s*(\d+)", header_flat, re.I)
    stress_max = int(stress_m.group(1)) if stress_m else 1

    atk_m = re.search(r"ATK:\s*([+-−]?\d+(?:d\d+)?)\s*\|\s*([^|]+?):\s*([^|]+?)\s*\|\s*([^\n]+)", header_joined, re.I)
    if not atk_m:
        atk_m = re.search(r"ATK:\s*([+-−]?\d+(?:d\d+)?)\s*\|\s*([^|]+?):\s*([^|]+?)\s*\|\s*(.+?)(?=\s*Experience:|$)", header_flat, re.I)
    atk_mod = atk_m.group(1).replace("−", "-").strip() if atk_m else "+0"
    weapon_name = clean_text(atk_m.group(2)) if atk_m else "Strike"
    weapon_range = clean_text(atk_m.group(3)) if atk_m else "Melee"
    weapon_damage = clean_text(atk_m.group(4)) if atk_m else ""

    exp_m = re.search(r"Experience:\s*(.+)$", header_flat, re.I)
    experiences = clean_text(exp_m.group(1)) if exp_m else ""

    fear_feats, feat_md_lines = _extract_fear_features(feat_lines)
    all_feat_text = " ".join(feat_md_lines)

    # Detect special Daggerheart passives: Minion (X), Horde (dmg), Relentless (X), Slow, Evolution, Pool
    minion_m = re.search(r"Minion\s*\((\d+)\)", all_feat_text, re.I)
    minion_threshold = int(minion_m.group(1)) if minion_m else (3 if adv_type == "Minion" else 0)

    horde_m = re.search(r"Horde\s*\(([^)]+)\)", all_feat_text, re.I)
    horde_reduced = clean_text(horde_m.group(1)) if horde_m else ""

    rel_m = re.search(r"Relentless\s*\((\d+)\)", all_feat_text, re.I)
    relentless_max = int(rel_m.group(1)) if rel_m else 1

    is_slow = bool(re.search(r"\*\*Slow\s*—\s*Passive:\*\*", all_feat_text, re.I))
    has_evolution = bool(re.search(r"—\s*Evolution:\*\*", all_feat_text, re.I))
    pool_m = re.search(r"\*\*([^*]+?)\s*—\s*Pool:\*\*", all_feat_text, re.I)
    if not pool_m:
        pool_m = re.search(r"add a token to the ([A-Z][A-Za-z'’ \-]+? Pool)\b", all_feat_text)
    pool_name = pool_m.group(1).strip() if pool_m else ""

    # Build clean Markdown stat block
    type_line = f"Tier {tier} {adv_type}" + (f" ({horde_note})" if horde_note else "")
    thresh_disp = f"{major_t}/{severe_t}" if (major_t is not None and severe_t is not None) else "None"
    md_parts = [
        f"## {title}",
        f"*{type_line}*",
    ]
    if flavor:
        md_parts.append(f"*{flavor}*")
    if motives:
        md_parts.append(f"**Motives & Tactics:** {motives}")
    md_parts.append(
        f"**Difficulty:** {difficulty} | **Thresholds:** {thresh_disp} | **HP:** {hp_max} | **Stress:** {stress_max}"
    )
    md_parts.append(
        f"**ATK:** {atk_mod} | **{weapon_name}:** {weapon_range} | {weapon_damage}"
    )
    if experiences:
        md_parts.append(f"**Experience:** {experiences}")
    if feat_md_lines:
        md_parts.append("### Features\n" + "\n".join(feat_md_lines))

    stat_block_md = "\n\n".join(md_parts)
    dh_meta = {
        "tier": tier,
        "adv_type": adv_type.lower(),
        "horde_note": horde_note,
        "difficulty": difficulty,
        "major_threshold": major_t,
        "severe_threshold": severe_t,
        "hp_max": hp_max,
        "stress_max": stress_max,
        "atk_mod": atk_mod,
        "weapon_name": weapon_name,
        "weapon_range": weapon_range,
        "weapon_damage": weapon_damage,
        "experiences": experiences,
        "motives": motives,
        "minion_threshold": minion_threshold,
        "horde_reduced_damage": horde_reduced,
        "relentless_max": relentless_max,
        "is_slow": is_slow,
        "has_evolution": has_evolution,
        "pool_name": pool_name,
        "fear_features": fear_feats,
    }
    return {
        "name": title,
        "description": f"{type_line} • Diff {difficulty} • Thresh {thresh_disp} • HP {hp_max} • Stress {stress_max}",
        "reference": reference,
        "features": json.dumps(
            {
                "ally_type": "Adversary",
                "stat_block_only": True,
                "stat_block_md": stat_block_md,
                "dh_adversary": dh_meta,
            },
            ensure_ascii=False,
        ),
    }


def _parse_environment_block(title: str, tier_match: re.Match, body_lines: list[str], reference: str) -> dict:
    tier = int(tier_match.group(1))
    env_type = tier_match.group(2).title()

    feat_idx = next((i for i, l in enumerate(body_lines) if l.strip().upper() == "FEATURES"), len(body_lines))
    header_lines = body_lines[:feat_idx]
    feat_lines = body_lines[feat_idx + 1 :]
    header_flat = " ".join(header_lines)

    flavor_lines = []
    for l in header_lines:
        if l.startswith(("Impulses:", "Difficulty:", "Potential Adversaries:")):
            break
        flavor_lines.append(l)
    flavor = clean_text(" ".join(flavor_lines))

    imp_m = re.search(r"Impulses:\s*(.+?)(?=\s*Difficulty:|$)", header_flat, re.I)
    impulses = clean_text(imp_m.group(1)) if imp_m else ""

    diff_m = re.search(r"Difficulty:\s*([^\n|]+?)(?=\s*Potential Adversaries:|$)", header_flat, re.I)
    diff_raw = clean_text(diff_m.group(1)).strip(" |") if diff_m else "11"
    diff_num_m = re.search(r"(\d+)", diff_raw)
    difficulty = int(diff_num_m.group(1)) if diff_num_m else 0

    pot_m = re.search(r"Potential Adversaries:\s*(.+)$", header_flat, re.I)
    potential = clean_text(pot_m.group(1)) if pot_m else ""

    fear_feats, feat_md_lines = _extract_fear_features(feat_lines)

    md_parts = [
        f"## {title}",
        f"*Tier {tier} {env_type} Environment*",
    ]
    if flavor:
        md_parts.append(f"*{flavor}*")
    if impulses:
        md_parts.append(f"**Impulses:** {impulses}")
    md_parts.append(f"**Difficulty:** {diff_raw}")
    if potential:
        md_parts.append(f"**Potential Adversaries:** {potential}")
    if feat_md_lines:
        md_parts.append("### Features\n" + "\n".join(feat_md_lines))

    stat_block_md = "\n\n".join(md_parts)
    env_meta = {
        "tier": tier,
        "env_type": env_type,
        "difficulty": difficulty,
        "difficulty_label": diff_raw,
        "impulses": impulses,
        "potential_adversaries": potential,
        "fear_features": fear_feats,
    }
    return {
        "name": title,
        "description": f"Tier {tier} {env_type} Environment • Diff {diff_raw}",
        "reference": reference,
        "features": json.dumps(
            {
                "ally_type": "Environment",
                "stat_block_only": True,
                "stat_block_md": stat_block_md,
                "dh_environment": env_meta,
            },
            ensure_ascii=False,
        ),
    }


def extract_adversaries_and_environments(
    srd: pymupdf.Document,
    hf: pymupdf.Document,
) -> tuple[list[dict], list[dict]]:
    # Core SRD: Adversaries on p.38..51, Environments on p.52..56 (4 columns per spread)
    srd_cols = [(0, 306), (306, 612), (612, 918), (918, 1224)]
    srd_adv_lines: list[str] = []
    for pno in range(38, 52):
        for col in extract_column_lines(srd[pno - 1], srd_cols, y_min=30, y_max=738):
            srd_adv_lines.extend(col)
    start_adv = next(i for i, l in enumerate(srd_adv_lines) if l == "ACID BURROWER")
    srd_adv_blocks = _split_statblock_stream(srd_adv_lines[start_adv:], _ADV_TIER_RE, is_env=False)

    srd_env_lines: list[str] = []
    for pno in range(52, 57):
        for col in extract_column_lines(srd[pno - 1], srd_cols, y_min=30, y_max=738):
            srd_env_lines.extend(col)
    start_env = next(i for i, l in enumerate(srd_env_lines) if l == "ABANDONED GROVE")
    srd_env_blocks = _split_statblock_stream(srd_env_lines[start_env:], _ENV_TIER_RE, is_env=True)

    # Hope & Fear: Adversaries on p.63..98, Environments on p.100..115 (2 columns per page)
    hf_cols = [(0, 308), (308, 612)]
    hf_adv_lines: list[str] = []
    for pno in range(63, 99):
        for col in extract_column_lines(hf[pno - 1], hf_cols, y_min=30, y_max=742):
            hf_adv_lines.extend(col)
    hf_adv_blocks = _split_statblock_stream(hf_adv_lines, _ADV_TIER_RE, is_env=False)

    hf_env_lines: list[str] = []
    for pno in range(100, 116):
        for col in extract_column_lines(hf[pno - 1], hf_cols, y_min=30, y_max=742):
            hf_env_lines.extend(col)
    hf_env_blocks = _split_statblock_stream(hf_env_lines, _ENV_TIER_RE, is_env=True)

    adversaries = (
        [_parse_adversary_block(t, m, b, "Daggerheart SRD") for t, m, b in srd_adv_blocks]
        + [_parse_adversary_block(t, m, b, "Daggerheart: Hope & Fear") for t, m, b in hf_adv_blocks]
    )
    environments = (
        [_parse_environment_block(t, m, b, "Daggerheart SRD") for t, m, b in srd_env_blocks]
        + [_parse_environment_block(t, m, b, "Daggerheart: Hope & Fear") for t, m, b in hf_env_blocks]
    )

    # Deduplicate any cross-book name collisions cleanly
    seen_a: set[str] = set()
    for a in adversaries:
        low = a["name"].lower()
        if low in seen_a:
            a["name"] = f"{a['name']} (H&F)"
        seen_a.add(a["name"].lower())

    seen_e: set[str] = set()
    for e in environments:
        low = e["name"].lower()
        if low in seen_e:
            e["name"] = f"{e['name']} (H&F)"
        seen_e.add(e["name"].lower())

    return adversaries, environments


# ---------------------------------------------------------------------------
# 9. Classes Catalog (13 Classes: 9 Core + 4 Hope & Fear)
# ---------------------------------------------------------------------------

CLASSES_CATALOG = [
    {"name": "Bard", "hit_dice": "HP 5 / Ev 10", "primary_ability": "Grace & Codex", "saving_throws": "Presence", "proficiencies": "Troubadour, Wordsmith", "description": "Masters of artistry, rally dice, and enchanting performance.", "reference": "Daggerheart SRD"},
    {"name": "Druid", "hit_dice": "HP 6 / Ev 10", "primary_ability": "Sage & Arcana", "saving_throws": "Instinct", "proficiencies": "Warden of the Elements, Warden of Renewal", "description": "Wilderness shapeshifters channeling Beastforms and elemental nature.", "reference": "Daggerheart SRD"},
    {"name": "Guardian", "hit_dice": "HP 7 / Ev 9", "primary_ability": "Valor & Blade", "saving_throws": "Strength", "proficiencies": "Stalwart, Vengeance", "description": "Unstoppable stalwart defenders built to absorb punishing blows.", "reference": "Daggerheart SRD"},
    {"name": "Ranger", "hit_dice": "HP 6 / Ev 12", "primary_ability": "Bone & Sage", "saving_throws": "Agility", "proficiencies": "Beastbound, Wayfinder", "description": "Relentless hunters using Ranger's Focus and primal instinct.", "reference": "Daggerheart SRD"},
    {"name": "Rogue", "hit_dice": "HP 6 / Ev 12", "primary_ability": "Midnight & Grace", "saving_throws": "Finesse", "proficiencies": "Nightwalker, Syndicate", "description": "Cloaked infiltrators striking from shadow with Sneak Attack.", "reference": "Daggerheart SRD"},
    {"name": "Seraph", "hit_dice": "HP 7 / Ev 9", "primary_ability": "Splendor & Valor", "saving_throws": "Strength", "proficiencies": "Divine Wielder, Winged Sentinel", "description": "Divine champions empowered by Prayer Dice and sacred radiance.", "reference": "Daggerheart SRD"},
    {"name": "Sorcerer", "hit_dice": "HP 6 / Ev 10", "primary_ability": "Arcana & Midnight", "saving_throws": "Instinct", "proficiencies": "Elemental Origin, Primal Origin", "description": "Innate arcane wielders shaping volatile raw magic.", "reference": "Daggerheart SRD"},
    {"name": "Warrior", "hit_dice": "HP 6 / Ev 11", "primary_ability": "Blade & Bone", "saving_throws": "Agility", "proficiencies": "Call of the Brave, Call of the Slayer", "description": "Tactical weapon masters excelling in Attack of Opportunity and martial precision.", "reference": "Daggerheart SRD"},
    {"name": "Wizard", "hit_dice": "HP 5 / Ev 11", "primary_ability": "Codex & Splendor", "saving_throws": "Knowledge", "proficiencies": "School of Knowledge, School of War", "description": "Studious arcane scholars commanding grimoires and Strange Patterns.", "reference": "Daggerheart SRD"},
    {"name": "Assassin", "hit_dice": "HP 5 / Ev 12", "primary_ability": "Blade & Midnight", "saving_throws": "Finesse", "proficiencies": "Executioners Guild, Poisoners Guild", "description": "Lethal specialists who Mark targets for Death with surgical strikes or toxins.", "reference": "Daggerheart: Hope & Fear"},
    {"name": "Brawler", "hit_dice": "HP 6 / Ev 10", "primary_ability": "Valor & Bone", "saving_throws": "Instinct", "proficiencies": "Juggernaut, Martial Artist", "description": "Unarmed combat masters wielding Brawler's Strike and Martial Stances.", "reference": "Daggerheart: Hope & Fear"},
    {"name": "Warlock", "hit_dice": "HP 5 / Ev 11", "primary_ability": "Dread & Grace", "saving_throws": "Presence", "proficiencies": "Pact of the Endless, Pact of the Wrathful", "description": "Pact-bound channelers trading Patron Favor for terrifying Dread magic.", "reference": "Daggerheart: Hope & Fear"},
    {"name": "Witch", "hit_dice": "HP 6 / Ev 10", "primary_ability": "Sage & Dread", "saving_throws": "Knowledge", "proficiencies": "Hedge, Moon", "description": "Hex-weavers walking the boundary between wild craft and lunar shadow.", "reference": "Daggerheart: Hope & Fear"},
]


def write_catalog(filename: str, kind: str, items: list[dict]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    payload = {"style": STYLE_NAME, "kind": kind, "items": items}
    (OUT_DIR / filename).write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def audit_items(label: str, items: list[dict], *, is_card: bool = True) -> list[str]:
    warnings: list[str] = []
    seen_keys: set[str] = set()
    for idx, it in enumerate(items):
        if is_card:
            key = f"{it['card_type']}|{it['category']}|{it['title']}".lower()
            title = it["title"]
            body = it["body_md"]
        else:
            key = it["name"].lower()
            title = it["name"]
            body = it.get("description", "")
        if key in seen_keys:
            warnings.append(f"[{label}] DUPLICATE KEY: {key}")
        seen_keys.add(key)
        if not title or len(title) > 80:
            warnings.append(f"[{label}] BAD TITLE #{idx}: {title!r}")
        for bad_ch in ("\ufb00", "\ufb01", "\ufb02", "\ufb03", "\ufb04", "\u00ad"):
            if bad_ch in title or bad_ch in body:
                warnings.append(f"[{label}] LIGATURE LEAK in {title!r}")
        if any(0xE000 <= ord(ch) <= 0xF8FF for ch in title + body):
            warnings.append(f"[{label}] PUA GLYPH LEAK in {title!r}")
        if not is_card and label in {"adversaries", "environments"}:
            feat_blob = it.get("features", "")
            if any(0xE000 <= ord(ch) <= 0xF8FF for ch in feat_blob):
                warnings.append(f"[{label}] PUA GLYPH LEAK in features of {title!r}")
            if "### Features" not in feat_blob:
                warnings.append(f"[{label}] MISSING FEATURES SECTION in {title!r}")
            if any(leak in feat_blob for leak in ("Daggerheart SRD", "Daggerheart ©", "Chapter 3:")):
                warnings.append(f"[{label}] HEADER/FOOTER LEAK in {title!r}")
        if any(leak in body for leak in ("Daggerheart SRD", "Daggerheart ©", "Chapter 2:", "SPHERE OF INFLUENCE")):
            warnings.append(f"[{label}] HEADER/FOOTER LEAK in {title!r}")
        if is_card and len(body) < 25:
            warnings.append(f"[{label}] SHORT BODY ({len(body)} chars) in {title!r}: {body!r}")
        if is_card and re.search(r"### [^\n]+\s*$", body):
            warnings.append(f"[{label}] EMPTY TRAILING SECTION in {title!r}")
        if not is_card and label == "items":
            if len(body) < 12 or (body and body[0].islower()):
                warnings.append(f"[{label}] SUSPECT ITEM DESC in {title!r}: {body[:60]!r}")
        if not is_card and label in {"weapons", "armor"}:
            if body and body[0].islower():
                warnings.append(f"[{label}] LOWERCASE FEATURE START in {title!r}: {body[:60]!r}")
    return warnings


def main() -> int:
    if not SRD_PDF.exists() or not HF_PDF.exists():
        print(f"ERROR: Missing source PDF(s): {SRD_PDF} / {HF_PDF}")
        return 1

    srd = pymupdf.open(SRD_PDF)
    hf = pymupdf.open(HF_PDF)

    domain_cards = extract_all_domain_cards(srd, hf)
    ancestry_cards = extract_ancestries(srd, hf)
    community_cards = extract_communities(srd, hf)
    transformation_cards = extract_transformations(hf)
    subclass_cards = extract_subclasses(srd, hf)
    form_stance_cards = extract_beastforms_and_stances(srd, hf)

    srd_weapon_halves = [
        (23, 612, 1224, "Primary"),
        (24, 0, 612, "Primary"),
        (24, 612, 1224, "Primary"),
        (25, 0, 612, "Primary"),
        (25, 612, 1224, "Primary"),
        (26, 0, 612, "Primary"),
        (26, 612, 1224, "Primary"),
        (27, 0, 612, "Secondary"),
        (27, 612, 1224, "Secondary"),
    ]
    hf_weapon_halves = (
        [(p, 0, 612, "Primary") for p in range(44, 51)]
        + [(p, 0, 612, "Secondary") for p in (51, 52)]
    )
    weapons = (
        extract_weapons_from_pages(srd, srd_weapon_halves, "Daggerheart SRD")
        + extract_weapons_from_pages(hf, hf_weapon_halves, "Daggerheart: Hope & Fear")
    )
    # Deduplicate cross-book weapon names cleanly (if any)
    seen_w: set[str] = set()
    for w in weapons:
        low = w["name"].lower()
        if low in seen_w:
            w["name"] = f"{w['name']} (H&F)"
        seen_w.add(w["name"].lower())

    armor = (
        extract_armor_from_pages(srd, [(29, 0, 612), (29, 612, 1224)], "Daggerheart SRD")
        + extract_armor_from_pages(hf, [(53, 0, 612), (54, 0, 612)], "Daggerheart: Hope & Fear")
    )
    seen_a: set[str] = set()
    for a in armor:
        low = a["name"].lower()
        if low in seen_a:
            a["name"] = f"{a['name']} (H&F)"
        seen_a.add(a["name"].lower())

    srd_loot_regions = [
        (30, 0, 612, 40, 735, "Item"),
        (30, 612, 1224, 40, 735, "Item"),
        (31, 0, 612, 40, 385, "Item"),
        (31, 0, 308, 465, 735, "Consumable"),
        (31, 308, 612, 465, 735, "Consumable"),
        (31, 612, 932, 40, 735, "Consumable"),
        (31, 932, 1224, 40, 735, "Consumable"),
        (32, 0, 308, 40, 735, "Consumable"),
        (32, 308, 612, 40, 735, "Consumable"),
    ]
    hf_loot_regions = (
        [(p, 0, 612, 40, 735, "Item") for p in (55, 56, 57)]
        + [(p, 0, 612, 40, 735, "Consumable") for p in (58, 59, 60, 61)]
    )
    items = (
        extract_loot_from_regions(srd, srd_loot_regions, "Daggerheart SRD")
        + extract_loot_from_regions(hf, hf_loot_regions, "Daggerheart: Hope & Fear")
    )
    seen_i: set[str] = set()
    for it in items:
        low = it["name"].lower()
        if low in seen_i:
            it["name"] = f"{it['name']} (H&F)"
        seen_i.add(it["name"].lower())

    adversaries, environments = extract_adversaries_and_environments(srd, hf)

    write_catalog("cards_domains.json", "cards", domain_cards)
    write_catalog("cards_subclasses.json", "cards", subclass_cards)
    write_catalog("cards_ancestries.json", "cards", ancestry_cards)
    write_catalog("cards_communities.json", "cards", community_cards)
    write_catalog("cards_transformations.json", "cards", transformation_cards)
    write_catalog("cards_forms_stances.json", "cards", form_stance_cards)
    write_catalog("classes.json", "classes", CLASSES_CATALOG)
    write_catalog("weapons.json", "weapons", weapons)
    write_catalog("armor.json", "armor", armor)
    write_catalog("items.json", "items", items)
    write_catalog("adversaries.json", "abilities", adversaries)
    write_catalog("environments.json", "abilities", environments)

    print("=== EXTRACTION SUMMARY ===")
    print(f"Domain Cards:      {len(domain_cards)} {dict(Counter(c['category'] for c in domain_cards))}")
    print(f"Subclass Cards:    {len(subclass_cards)}")
    print(f"Ancestry Cards:    {len(ancestry_cards)}")
    print(f"Community Cards:   {len(community_cards)}")
    print(f"Transformations:   {len(transformation_cards)}")
    print(f"Beastforms/Stances:{len(form_stance_cards)} {dict(Counter(c['card_type'] for c in form_stance_cards))}")
    print(f"Classes:           {len(CLASSES_CATALOG)}")
    print(f"Weapons:           {len(weapons)}")
    print(f"Armor:             {len(armor)}")
    print(f"Items/Consumables: {len(items)} {dict(Counter(i['type'] for i in items))}")
    print(f"Adversaries:       {len(adversaries)} {dict(Counter(a['reference'] for a in adversaries))}")
    print(f"Environments:      {len(environments)} {dict(Counter(e['reference'] for e in environments))}")

    all_warnings: list[str] = []
    all_warnings += audit_items("domains", domain_cards, is_card=True)
    all_warnings += audit_items("subclasses", subclass_cards, is_card=True)
    all_warnings += audit_items("ancestries", ancestry_cards, is_card=True)
    all_warnings += audit_items("communities", community_cards, is_card=True)
    all_warnings += audit_items("transformations", transformation_cards, is_card=True)
    all_warnings += audit_items("forms_stances", form_stance_cards, is_card=True)
    all_warnings += audit_items("weapons", weapons, is_card=False)
    all_warnings += audit_items("armor", armor, is_card=False)
    all_warnings += audit_items("items", items, is_card=False)
    all_warnings += audit_items("adversaries", adversaries, is_card=False)
    all_warnings += audit_items("environments", environments, is_card=False)

    print(f"\n=== AUDIT WARNINGS: {len(all_warnings)} ===")
    for w in all_warnings[:60]:
        print(" ", w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
