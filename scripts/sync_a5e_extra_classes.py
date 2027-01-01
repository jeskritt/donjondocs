"""Extract core Class Features and Archetypes for all 9 non-AG Level Up: A5e classes.

Classes covered:
- Artificer      (GPG Issue #0: GPG_00c.pdf)
- Savant         (Adventures in ZEITGEIST: level_up_Adventures_in_Zeitgeist_a5e.pdf)
- Pactweaver     (Secrets of the Tome: Secrets_of_the_Tome.pdf)
- Elementalist   (MoAR Complete)
- Wielder        (MoAR Complete)
- Champion       (Martial Artistry)
- Gunslinger     (Martial Artistry)
- Sentinel       (Martial Artistry)
- Warcaster      (Martial Artistry)

Produces:
- data/a5e/class_features_and_archetypes_ext.json
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[1]

PDF_GPG0 = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up\Gate Pass Gazette\Issues - 2022\GPG_00c.pdf")
PDF_ZEIT = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up\level_up_Adventures_in_Zeitgeist_a5e.pdf")
PDF_SOTT = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up\Secrets_of_the_Tome.pdf")
PDF_MOAR = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up\3rd Party\Manual of Adventurous Resources\MoAR_Complete_Screen_Pages_144dpi_2025-01-12.pdf")
PDF_MA = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up\3rd Party\Martial_Artistry_A_Compendium_of_Combat\Martial_Artistry.pdf")

STYLE_A5E = "Level Up: Advanced 5e"

_LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\u2019": "'",
    "\u2018": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2014": "—",
    "\u2013": "–",
    "\u00a0": " ",
    "\u2002": " ",
    "\u2005": " ",
    "\ufeff": "",
}

_SKIP_COMMON = {
    "hit points",
    "proficiencies",
    "equipment",
    "ability score improvement",
    "ability score increase",
    "archetype",
    "archetype feature",
    "class features",
    "creating an artificer",
    "creating an elementalist",
    "creating a wielder",
    "creating a champion",
    "creating a gunslinger",
    "creating a sentinel",
    "creating a warcaster",
    "artificer archetype",
    "pactweaver archetype",
    "elementalist archetype",
    "wielder archetype",
    "champion archetype",
    "gunslinger archetype",
    "sentinel archetype",
    "warcaster archetype",
}


def clean_text(s: str) -> str:
    for k, v in _LIGATURES.items():
        s = s.replace(k, v)
    return re.sub(r"[ \t]+", " ", s).strip()


def join_wrapped(parts: list[str]) -> str:
    out = ""
    for p in parts:
        if not out:
            out = p
        elif out.endswith("-") and not out.endswith(" -") and p and p[0].islower():
            out = out[:-1] + p
        else:
            out = out + " " + p
    return re.sub(r"\s+", " ", out).strip()


def extract_two_col_lines(
    doc: pymupdf.Document,
    p1: int,
    p2: int,
    *,
    drop_top: float = 42.0,
    drop_bottom: float = 750.0,
    mid_ratio: float = 0.48,
    ignore_fn_substrings: tuple[str, ...] = (),
) -> list[dict]:
    """Extract two-column reading-order lines across 1-indexed pages `p1..p2`."""
    out: list[dict] = []
    for pg in range(p1, min(p2, doc.page_count) + 1):
        page = doc[pg - 1]
        w = page.rect.width
        h = page.rect.height
        mid_x = w * mid_ratio
        top_lim = drop_top
        bot_lim = min(drop_bottom, h - 32.0)

        left: list[dict] = []
        right: list[dict] = []
        for b in page.get_text("dict")["blocks"]:
            if b.get("type") != 0:
                continue
            for l in b["lines"]:
                x0, y0, x1, y1 = l["bbox"]
                if y0 < top_lim or y0 > bot_lim:
                    continue
                fn = l["spans"][0]["font"]
                if any(sub in fn for sub in ignore_fn_substrings):
                    continue
                txt = clean_text("".join(s["text"] for s in l["spans"]))
                if not txt or txt.isdigit():
                    continue
                sz = round(max(s["size"] for s in l["spans"]), 1)
                bold = any("bold" in s["font"].lower() for s in l["spans"])
                rec = {"pg": pg, "x": x0, "y": y0, "x1": x1, "fn": fn, "sz": sz, "text": txt, "bold": bold}
                if x0 < mid_x:
                    left.append(rec)
                else:
                    right.append(rec)
        left.sort(key=lambda r: (round(r["y"], 1), round(r["x"], 1)))
        right.sort(key=lambda r: (round(r["y"], 1), round(r["x"], 1)))
        out.extend(left)
        out.extend(right)
    return out


def merge_headings(lines: list[dict], is_hdr, *, max_dy: float = 26.0) -> list[tuple[bool, str, list[dict]]]:
    events: list[tuple[bool, str, list[dict]]] = []
    i = 0
    while i < len(lines):
        if is_hdr(lines[i]):
            parts = [lines[i]["text"]]
            pg = lines[i]["pg"]
            y = lines[i]["y"]
            x = lines[i]["x"]
            j = i + 1
            while (
                j < len(lines)
                and is_hdr(lines[j])
                and lines[j]["pg"] == pg
                and abs(lines[j]["x"] - x) < 45
                and 0 < (lines[j]["y"] - y) < max_dy
            ):
                parts.append(lines[j]["text"])
                y = lines[j]["y"]
                j += 1
            events.append((True, clean_text(" ".join(parts)), lines[i:j]))
            i = j
        else:
            events.append((False, lines[i]["text"], [lines[i]]))
            i += 1
    return events


def lines_to_md(lines: list[dict], *, subheading_fn=None) -> str:
    paras: list[str] = []
    cur: list[str] = []
    prev_y: float | None = None
    prev_pg: int | None = None
    for r in lines:
        txt = r["text"]
        if not txt:
            continue
        if subheading_fn and subheading_fn(r):
            if cur:
                paras.append(join_wrapped(cur))
                cur = []
            paras.append(f"### {txt}")
            prev_y = None
            prev_pg = r["pg"]
            continue
        if txt.startswith(("•", "", "-", "–")):
            if cur:
                paras.append(join_wrapped(cur))
                cur = []
            cur = ["- " + txt.lstrip("•-– ").strip()]
            prev_y = r["y"]
            prev_pg = r["pg"]
            continue
        gap = r["pg"] == prev_pg and prev_y is not None and (r["y"] - prev_y) > 15.5
        if gap and cur:
            paras.append(join_wrapped(cur))
            cur = []
        cur.append(txt)
        prev_y = r["y"]
        prev_pg = r["pg"]
    if cur:
        paras.append(join_wrapped(cur))
    return re.sub(r"\n{3,}", "\n\n", "\n\n".join(p for p in paras if p.strip())).strip()


def make_option(
    name: str,
    *,
    kind: str,
    category: str,
    ref: str,
    body_md: str,
    requirement: str = "",
) -> dict:
    clean_body = body_md.strip()
    first = ""
    for para in clean_body.split("\n\n"):
        p = para.strip()
        if p and not p.startswith("#") and not p.startswith("|"):
            first = re.sub(r"\*\*([^*]+)\*\*", r"\1", p)
            break
    if len(first) > 220:
        first = first[:217].rsplit(" ", 1)[0] + "…"
    return {
        "name": name.strip(),
        "description": first or f"{category} from {ref}.",
        "reference": ref,
        "features": {
            "option_kind": kind,
            "option_category": category,
            "requirement": requirement,
            "body_md": clean_body,
        },
    }


def extract_gpg0_artificer() -> list[dict]:
    doc = pymupdf.open(str(PDF_GPG0))
    ref = "A5e GPG"
    items: list[dict] = []

    # Core features (pp. 11–18 up to Field Discoveries list) + Field Discoveries (pp. 18–19) + Archetypes (pp. 19–27)
    lines = extract_two_col_lines(doc, 11, 27, drop_top=40.0, drop_bottom=755.0)
    # Start at "Artificial Spellcasting"
    start_i = next((i for i, r in enumerate(lines) if "RogueSans" in r["fn"] and r["text"].lower() == "artificial spellcasting"), 0)
    stop_i = next((i for i, r in enumerate(lines) if "RogueSans" in r["fn"] and r["text"].lower() == "artificer spell list"), len(lines))
    lines = lines[start_i:stop_i]

    # Split into 3 zones: core features -> Field Discoveries -> Artificer Archetypes
    fd_i = next((i for i, r in enumerate(lines) if r["pg"] >= 18 and "RogueSans" in r["fn"] and r["sz"] >= 23.0 and r["text"].lower() == "field discoveries"), len(lines))
    arch_i = next((i for i, r in enumerate(lines) if r["pg"] >= 19 and "RogueSans" in r["fn"] and r["sz"] >= 23.0 and r["text"].lower() == "artificer archetypes"), len(lines))

    # A) Core features (include Artificial Spellcasting at 18pt + all 24pt headings)
    core_lines = lines[:fd_i]
    core_events = merge_headings(
        core_lines,
        lambda r: "RogueSans" in r["fn"] and (r["sz"] >= 23.0 or (r["sz"] >= 17.5 and r["text"].lower() == "artificial spellcasting")),
    )
    cur_t: str | None = None
    cur_b: list[dict] = []
    for is_h, title, chunk in core_events:
        if is_h:
            if cur_t and cur_t.lower() not in _SKIP_COMMON:
                md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSans" in r["fn"] and 15.0 <= r["sz"] <= 19.0)
                if len(md) >= 40:
                    items.append(make_option(cur_t, kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** Artificer\n\n{md}", requirement="Artificer"))
            cur_t = title
            cur_b = []
        else:
            if cur_t is not None:
                cur_b.append(chunk[0])
    if cur_t and cur_t.lower() not in _SKIP_COMMON:
        md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSans" in r["fn"] and 15.0 <= r["sz"] <= 19.0)
        if len(md) >= 40:
            items.append(make_option(cur_t, kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** Artificer\n\n{md}", requirement="Artificer"))

    # B) Field Discoveries (18pt RogueSansCond-Bold)
    fd_lines = lines[fd_i + 1 : arch_i]
    fd_events = merge_headings(fd_lines, lambda r: "RogueSans" in r["fn"] and 17.0 <= r["sz"] <= 19.5)
    cur_t = None
    cur_b = []
    for is_h, title, chunk in fd_events:
        if is_h:
            if cur_t:
                md = lines_to_md(cur_b)
                if len(md) >= 35:
                    items.append(make_option(f"{cur_t} (Field Discovery)", kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** Artificer — Field Discovery\n\n{md}", requirement="Artificer"))
            cur_t = title
            cur_b = []
        else:
            if cur_t is not None:
                cur_b.append(chunk[0])
    if cur_t:
        md = lines_to_md(cur_b)
        if len(md) >= 35:
            items.append(make_option(f"{cur_t} (Field Discovery)", kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** Artificer — Field Discovery\n\n{md}", requirement="Artificer"))

    # C) Artificer Archetypes (24pt RogueSansCond-Bold: Bombardier, Machinist, Stitcher)
    arch_lines = lines[arch_i + 1 :]
    arch_events = merge_headings(arch_lines, lambda r: "RogueSans" in r["fn"] and r["sz"] >= 23.0)
    cur_t = None
    cur_b = []
    for is_h, title, chunk in arch_events:
        if is_h:
            if cur_t:
                md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSans" in r["fn"] and 15.0 <= r["sz"] <= 19.5)
                if len(md) >= 120:
                    items.append(make_option(f"{cur_t} (Artificer)", kind="archetype", category="Archetype", ref=ref, body_md=f"**Class:** Artificer\n\n{md}", requirement="Artificer"))
            cur_t = title
            cur_b = []
        else:
            if cur_t is not None:
                cur_b.append(chunk[0])
    if cur_t:
        md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSans" in r["fn"] and 15.0 <= r["sz"] <= 19.5)
        if len(md) >= 120:
            items.append(make_option(f"{cur_t} (Artificer)", kind="archetype", category="Archetype", ref=ref, body_md=f"**Class:** Artificer\n\n{md}", requirement="Artificer"))

    return items


def extract_zeitgeist_savant() -> list[dict]:
    doc = pymupdf.open(str(PDF_ZEIT))
    ref = "A5e ZEITGEIST"
    items: list[dict] = []

    lines = extract_two_col_lines(doc, 54, 61, drop_top=38.0, drop_bottom=755.0)
    start_i = next((i for i, r in enumerate(lines) if "NiveauSerifBold" in r["fn"] and r["text"].lower() == "adroit defense"), 0)
    stop_i = next((i for i, r in enumerate(lines) if "NiveauSerifBlack" in r["fn"] and r["sz"] >= 18.0 and "archetype" in r["text"].lower()), len(lines))
    lines = lines[start_i:stop_i]

    schemes_i = next((i for i, r in enumerate(lines) if "NiveauSerifBlack" in r["fn"] and "savant schemes" in r["text"].lower()), len(lines))

    # A) Savant Core Features & Tricks (NiveauSerifBold-SmallCap 12pt)
    core_events = merge_headings(lines[:schemes_i], lambda r: "NiveauSerifBold-SmallCap" in r["fn"] and 11.5 <= r["sz"] <= 13.0)
    skip_sv = _SKIP_COMMON | {"types of tricks", "adventure seeds: savant", "table: savant"}
    cur_t: str | None = None
    cur_b: list[dict] = []
    for is_h, title, chunk in core_events:
        if is_h:
            if cur_t and cur_t.lower() not in skip_sv and not cur_t.lower().startswith("adventure seeds"):
                md = lines_to_md(cur_b)
                if len(md) >= 35:
                    items.append(make_option(cur_t, kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** Savant\n\n{md}", requirement="Savant"))
            cur_t = title
            cur_b = []
        else:
            if cur_t is not None:
                cur_b.append(chunk[0])
    if cur_t and cur_t.lower() not in skip_sv and not cur_t.lower().startswith("adventure seeds"):
        md = lines_to_md(cur_b)
        if len(md) >= 35:
            items.append(make_option(cur_t, kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** Savant\n\n{md}", requirement="Savant"))

    # B) Savant Schemes (NiveauSerifBold-SmallCap 12pt after "Savant Schemes")
    if schemes_i < len(lines):
        sch_events = merge_headings(lines[schemes_i + 1 :], lambda r: "NiveauSerifBold-SmallCap" in r["fn"] and 11.5 <= r["sz"] <= 13.0)
        cur_t = None
        cur_b = []
        for is_h, title, chunk in sch_events:
            if is_h:
                if cur_t:
                    md = lines_to_md(cur_b)
                    if len(md) >= 35:
                        items.append(make_option(f"{cur_t} (Savant Scheme)", kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** Savant — Scheme\n\n{md}", requirement="Savant"))
                cur_t = title
                cur_b = []
            else:
                if cur_t is not None:
                    cur_b.append(chunk[0])
        if cur_t:
            md = lines_to_md(cur_b)
            if len(md) >= 35:
                items.append(make_option(f"{cur_t} (Savant Scheme)", kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** Savant — Scheme\n\n{md}", requirement="Savant"))

    return items


def extract_sott_pactweaver() -> list[dict]:
    doc = pymupdf.open(str(PDF_SOTT))
    ref = "A5e SotT"
    items: list[dict] = []

    # A) Core features & Spiritual Insights (pp. 47–53)
    lines = extract_two_col_lines(doc, 47, 53, drop_top=52.0, drop_bottom=755.0)
    # Remove running headers ("Secrets of the Tome", "Chapter 3: Pactweaver")
    lines = [r for r in lines if not ("AJensonPro-Bold" in r["fn"] and r["sz"] == 13.0)]
    start_i = next((i for i, r in enumerate(lines) if "RogueSans" in r["fn"] and r["text"].lower() == "lesser spirit binding"), 0)
    stop_i = next((i for i, r in enumerate(lines) if "RogueSans" in r["fn"] and "pactweaver spell list" in r["text"].lower()), len(lines))
    lines = lines[start_i:stop_i]
    si_i = next((i for i, r in enumerate(lines) if r["pg"] >= 52 and "RogueSansCond-Bold" in r["fn"] and r["sz"] >= 23.0 and "spiritual insights" in r["text"].lower()), len(lines))

    # Core features (19pt RogueSansCond-Medium)
    core_events = merge_headings(lines[:si_i], lambda r: "RogueSansCond-Medium" in r["fn"] and 18.0 <= r["sz"] <= 20.0)
    cur_t: str | None = None
    cur_b: list[dict] = []
    for is_h, title, chunk in core_events:
        if is_h:
            if cur_t and cur_t.lower() not in _SKIP_COMMON:
                md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSansCond-Light" in r["fn"] and r["sz"] >= 16.0)
                if len(md) >= 35:
                    items.append(make_option(cur_t, kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** Pactweaver\n\n{md}", requirement="Pactweaver"))
            cur_t = title
            cur_b = []
        else:
            if cur_t is not None:
                cur_b.append(chunk[0])
    if cur_t and cur_t.lower() not in _SKIP_COMMON:
        md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSansCond-Light" in r["fn"] and r["sz"] >= 16.0)
        if len(md) >= 35:
            items.append(make_option(cur_t, kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** Pactweaver\n\n{md}", requirement="Pactweaver"))

    # Spiritual Insights (19pt RogueSansCond-Medium after p.52 Spiritual Insights 24pt banner)
    if si_i < len(lines):
        si_events = merge_headings(lines[si_i + 1 :], lambda r: "RogueSansCond-Medium" in r["fn"] and 18.0 <= r["sz"] <= 20.0)
        cur_t = None
        cur_b = []
        for is_h, title, chunk in si_events:
            if is_h:
                if cur_t:
                    md = lines_to_md(cur_b)
                    if len(md) >= 35:
                        items.append(make_option(f"{cur_t} (Spiritual Insight)", kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** Pactweaver — Spiritual Insight\n\n{md}", requirement="Pactweaver"))
                cur_t = title
                cur_b = []
            else:
                if cur_t is not None:
                    cur_b.append(chunk[0])
        if cur_t:
            md = lines_to_md(cur_b)
            if len(md) >= 35:
                items.append(make_option(f"{cur_t} (Spiritual Insight)", kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** Pactweaver — Spiritual Insight\n\n{md}", requirement="Pactweaver"))

    # B) Pactweaver Archetypes (pp. 96–100, 24pt RogueSansCond-Bold)
    alines = extract_two_col_lines(doc, 96, 100, drop_top=52.0, drop_bottom=755.0)
    alines = [r for r in alines if not ("AJensonPro-Bold" in r["fn"] and r["sz"] == 13.0) and not ("AJensonPro-Semibold" in r["fn"] and r["sz"] >= 24.0)]
    a_events = merge_headings(alines, lambda r: "RogueSansCond-Bold" in r["fn"] and r["sz"] >= 23.0)
    cur_t = None
    cur_b = []
    for is_h, title, chunk in a_events:
        if is_h:
            if cur_t:
                md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSans" in r["fn"] and 16.0 <= r["sz"] <= 20.0)
                if len(md) >= 120:
                    items.append(make_option(f"{cur_t} (Pactweaver)", kind="archetype", category="Archetype", ref=ref, body_md=f"**Class:** Pactweaver\n\n{md}", requirement="Pactweaver"))
            cur_t = title
            cur_b = []
        else:
            if cur_t is not None:
                cur_b.append(chunk[0])
    if cur_t:
        md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSans" in r["fn"] and 16.0 <= r["sz"] <= 20.0)
        if len(md) >= 120:
            items.append(make_option(f"{cur_t} (Pactweaver)", kind="archetype", category="Archetype", ref=ref, body_md=f"**Class:** Pactweaver\n\n{md}", requirement="Pactweaver"))

    return items


def extract_moar_elementalist_and_wielder() -> list[dict]:
    doc = pymupdf.open(str(PDF_MOAR))
    ref = "MoAR Complete"
    items: list[dict] = []

    def _parse_moar_class(cls_name: str, p1: int, p_arch_start: int, p_end: int, stop_phrase: str) -> None:
        # Core features + modular options (p1 .. p_arch_start)
        lines = extract_two_col_lines(
            doc,
            p1,
            p_end,
            drop_top=15.0,
            drop_bottom=745.0,
            ignore_fn_substrings=("TribalGaramond", "AlmendraSC"),
        )
        # Drop running footers/headers ("Elementalist Class", "Wielder Class")
        lines = [r for r in lines if not ("CormorantGaramond-Bold" in r["fn"] and r["sz"] == 12.0)]
        start_i = next((i for i, r in enumerate(lines) if "InknutAntiqua" in r["fn"] and r["text"].lower() == "equipment"), 0)
        # Skip past Equipment to the first feature heading
        lines = lines[start_i + 1 :]
        arch_banner_i = next((i for i, r in enumerate(lines) if r["pg"] >= p_arch_start and "InknutAntiqua" in r["fn"] and r["sz"] >= 18.0 and "archetype" in r["text"].lower()), len(lines))
        stop_i = next((i for i, r in enumerate(lines) if r["pg"] > p_arch_start and stop_phrase.lower() in r["text"].lower() and "InknutAntiqua" in r["fn"]), len(lines))

        # Core features (InknutAntiqua-Regular 13pt or InknutAntiqua-Bold 13-14pt)
        core_slice = lines[:arch_banner_i]
        core_events = merge_headings(core_slice, lambda r: "InknutAntiqua" in r["fn"] and 12.5 <= r["sz"] <= 15.0)
        cur_t: str | None = None
        cur_b: list[dict] = []
        skip_m = _SKIP_COMMON | {"elemental invocations", "elemental discoveries", "relic arts", "artifact whispers", "spells known of 1st-level and higher", "spellcasting ability", "artifact focus", "artifact charges"}
        for is_h, title, chunk in core_events:
            if is_h:
                if cur_t and cur_t.lower() not in skip_m and not cur_t.lower().startswith("table"):
                    md = lines_to_md(cur_b)
                    if len(md) >= 35:
                        items.append(make_option(cur_t, kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** {cls_name}\n\n{md}", requirement=cls_name))
                cur_t = title
                cur_b = []
            else:
                if cur_t is not None:
                    cur_b.append(chunk[0])
        if cur_t and cur_t.lower() not in skip_m and not cur_t.lower().startswith("table"):
            md = lines_to_md(cur_b)
            if len(md) >= 35:
                items.append(make_option(cur_t, kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** {cls_name}\n\n{md}", requirement=cls_name))

        # Archetypes (TheBlowar-Regular 36pt banners)
        arch_slice = lines[arch_banner_i + 1 : stop_i]
        arch_events = merge_headings(
            arch_slice,
            lambda r: "TheBlowar" in r["fn"] and r["sz"] >= 30.0,
            max_dy=45.0,
        )
        cur_t = None
        cur_b = []
        for is_h, title, chunk in arch_events:
            if is_h:
                if cur_t:
                    md = lines_to_md(cur_b, subheading_fn=lambda r: "InknutAntiqua" in r["fn"] and 12.0 <= r["sz"] <= 15.0)
                    if len(md) >= 120:
                        items.append(make_option(f"{cur_t} ({cls_name})", kind="archetype", category="Archetype", ref=ref, body_md=f"**Class:** {cls_name}\n\n{md}", requirement=cls_name))
                cur_t = title
                cur_b = []
            else:
                if cur_t is not None:
                    cur_b.append(chunk[0])
        if cur_t:
            md = lines_to_md(cur_b, subheading_fn=lambda r: "InknutAntiqua" in r["fn"] and 12.0 <= r["sz"] <= 15.0)
            if len(md) >= 120:
                items.append(make_option(f"{cur_t} ({cls_name})", kind="archetype", category="Archetype", ref=ref, body_md=f"**Class:** {cls_name}\n\n{md}", requirement=cls_name))

    _parse_moar_class("Elementalist", 71, 86, 93, "Elementalist Spell List")
    _parse_moar_class("Wielder", 98, 104, 109, "Wielder Spells")
    return items


def extract_martial_artistry_classes() -> list[dict]:
    doc = pymupdf.open(str(PDF_MA))
    ref = "Martial Artistry"
    items: list[dict] = []

    specs = [
        ("Champion", 21, 24, 28, "Champion Archetypes", "The Gunslinger"),
        ("Gunslinger", 30, 33, 35, "Gunslinger Archetypes", "The Sentinel"),
        ("Sentinel", 37, 49, 51, "Sentinel Archetypes", "Warcaster"),
        ("Warcaster", 53, 59, 62, "Warcaster Archetypes", "Warcaster Spell List"),
    ]

    for cls_name, p_start, p_arch, p_end, arch_banner, stop_lbl in specs:
        lines = extract_two_col_lines(doc, p_start, p_end, drop_top=32.0, drop_bottom=755.0, ignore_fn_substrings=("Solbera",))
        # Start after "Class Features" (21.3pt)
        cf_i = next((i for i, r in enumerate(lines) if r["sz"] >= 20.0 and "class features" in r["text"].lower()), 0)
        lines = lines[cf_i + 1 :]
        # Stop at stop_lbl
        stop_i = next((i for i, r in enumerate(lines) if r["sz"] >= 20.0 and stop_lbl.lower() in r["text"].lower()), len(lines))
        lines = lines[:stop_i]
        arch_i = next((i for i, r in enumerate(lines) if r["pg"] >= p_arch and r["sz"] >= 20.0 and arch_banner.lower() in r["text"].lower()), len(lines))

        # Core features (16.3pt Type3 headings before arch_i; for Sentinel, skip Companion statblocks between "Companions" and "Teamwork")
        core_slice = lines[:arch_i]
        if cls_name == "Sentinel":
            comp_i = next((i for i, r in enumerate(core_slice) if r["sz"] >= 20.0 and r["text"].lower() == "companions"), None)
            team_i = next((i for i, r in enumerate(core_slice) if r["sz"] >= 20.0 and r["text"].lower() == "teamwork"), None)
            if comp_i is not None and team_i is not None and comp_i < team_i:
                core_slice = core_slice[:comp_i] + core_slice[team_i + 1 :]
        # Also remove 21.3pt sub-section banners ("Warrior's Forte", "Tricks of the Trail", "Legerdermain") while keeping their 16.3pt/13pt items
        sub_banner_i = next((i for i, r in enumerate(core_slice) if r["sz"] >= 20.0 and r["text"].lower() in {"warrior's forte", "tricks of the trail", "legerdermain"}), None)
        if sub_banner_i is not None:
            # Core features up to sub_banner_i (16.3pt); modular options after sub_banner_i (13.0pt or 16.3pt)
            main_slice = core_slice[:sub_banner_i]
            opt_slice = core_slice[sub_banner_i + 1 :]
        else:
            main_slice = core_slice
            opt_slice = []

        core_events = merge_headings(main_slice, lambda r: 15.5 <= r["sz"] <= 17.5)
        cur_t: str | None = None
        cur_b: list[dict] = []
        for is_h, title, chunk in core_events:
            if is_h:
                if cur_t and cur_t.lower() not in _SKIP_COMMON:
                    md = lines_to_md(cur_b, subheading_fn=lambda r: 12.5 <= r["sz"] <= 14.0)
                    if len(md) >= 35:
                        items.append(make_option(cur_t, kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** {cls_name}\n\n{md}", requirement=cls_name))
                cur_t = title
                cur_b = []
            else:
                if cur_t is not None:
                    cur_b.append(chunk[0])
        if cur_t and cur_t.lower() not in _SKIP_COMMON:
            md = lines_to_md(cur_b, subheading_fn=lambda r: 12.5 <= r["sz"] <= 14.0)
            if len(md) >= 35:
                items.append(make_option(cur_t, kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** {cls_name}\n\n{md}", requirement=cls_name))

        # Modular options (Warrior's Forte / Tricks of the Trail / Legerdemain) in 13.0pt or 16.3pt
        if opt_slice:
            opt_events = merge_headings(opt_slice, lambda r: 12.5 <= r["sz"] <= 17.0)
            cur_t = None
            cur_b = []
            for is_h, title, chunk in opt_events:
                if is_h:
                    if cur_t and cur_t.lower() not in _SKIP_COMMON:
                        md = lines_to_md(cur_b)
                        if len(md) >= 35:
                            items.append(make_option(cur_t, kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** {cls_name}\n\n{md}", requirement=cls_name))
                    cur_t = title
                    cur_b = []
                else:
                    if cur_t is not None:
                        cur_b.append(chunk[0])
            if cur_t and cur_t.lower() not in _SKIP_COMMON:
                md = lines_to_md(cur_b)
                if len(md) >= 35:
                    items.append(make_option(cur_t, kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** {cls_name}\n\n{md}", requirement=cls_name))

        # Archetypes (16.3pt headings after arch_i)
        arch_slice = lines[arch_i + 1 :]
        arch_events = merge_headings(arch_slice, lambda r: 15.5 <= r["sz"] <= 17.5)
        cur_t = None
        cur_b = []
        for is_h, title, chunk in arch_events:
            if is_h:
                if cur_t:
                    md = lines_to_md(cur_b, subheading_fn=lambda r: 12.5 <= r["sz"] <= 14.0)
                    if len(md) >= 120:
                        items.append(make_option(f"{cur_t} ({cls_name})", kind="archetype", category="Archetype", ref=ref, body_md=f"**Class:** {cls_name}\n\n{md}", requirement=cls_name))
                cur_t = title
                cur_b = []
            else:
                if cur_t is not None:
                    cur_b.append(chunk[0])
        if cur_t:
            md = lines_to_md(cur_b, subheading_fn=lambda r: 12.5 <= r["sz"] <= 14.0)
            if len(md) >= 120:
                items.append(make_option(f"{cur_t} ({cls_name})", kind="archetype", category="Archetype", ref=ref, body_md=f"**Class:** {cls_name}\n\n{md}", requirement=cls_name))

    return items


def main() -> None:
    out_path = REPO_ROOT / "data" / "a5e" / "class_features_and_archetypes_ext.json"
    existing: set[tuple[str, str]] = set()
    for f in out_path.parent.glob("*.json"):
        if f.name == out_path.name:
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("kind") == "abilities":
            for it in d.get("items", []):
                existing.add((it["name"].strip().lower(), (it.get("reference") or "").strip().lower()))

    raw = (
        extract_gpg0_artificer()
        + extract_zeitgeist_savant()
        + extract_sott_pactweaver()
        + extract_moar_elementalist_and_wielder()
        + extract_martial_artistry_classes()
    )

    # Disambiguate colliding names across classes/books
    name_counts = Counter(it["name"].strip().lower() for it in raw)
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for it in raw:
        nm = it["name"].strip()
        ref = (it.get("reference") or "").strip()
        req = it["features"]["requirement"]
        if (name_counts[nm.lower()] > 1 or (nm.lower(), ref.lower()) in existing) and req and not nm.lower().endswith(f"({req.lower()})"):
            nm = f"{nm} ({req})"
            it["name"] = nm
        k = (nm.lower(), ref.lower())
        if k in seen or k in existing:
            continue
        seen.add(k)
        out.append(it)

    kind_order = {"archetype": 0, "feature": 1}
    out.sort(key=lambda o: (kind_order.get(o["features"]["option_kind"], 9), o["features"]["requirement"].lower(), o["name"].lower()))
    out_path.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "abilities", "items": out}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_path.relative_to(REPO_ROOT)}: {len(out)} entries")
    print("  Archetypes by class:", dict(Counter(o["features"]["requirement"] for o in out if o["features"]["option_kind"] == "archetype")))
    print("  Features by class:", dict(Counter(o["features"]["requirement"] for o in out if o["features"]["option_kind"] == "feature")))


if __name__ == "__main__":
    main()
