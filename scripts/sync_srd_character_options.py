"""Extract D&D 5e 2014 (SRD 5.1) and D&D 5e 2024 (SRD 5.2) Character Options from CC-BY-4.0 SRD PDFs.

Produces:
- data/dnd5e/character_options_srd51.json   (Races, Background, Feat, Subclasses, Eldritch Invocations)
- data/dnd2024/character_options_srd52.json (Backgrounds, Species, Origin/General/Fighting Style/Epic Boon Feats, Subclasses, Eldritch Invocations)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

SRD51_PDF = Path(r"G:\My Drive\RPG\DnD 5e\SRD5.1-CCBY4.0_License_live links.pdf")
SRD52_PDF = Path(r"G:\My Drive\RPG\DnD 2024\SRD_CC_v5.2.pdf")
REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass
class SrdLine:
    page: int
    col: int
    y0: float
    text: str
    md: str
    font: str
    size: float


def _clean(s: str) -> str:
    s = s.replace("\u00a0", " ").replace("\r", "").replace("\t", " ")
    s = s.replace("\ufb01", "fi").replace("\ufb02", "fl").replace("\ufb00", "ff")
    s = s.replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"[ ]{2,}", " ", s)
    return s.strip()


def _join_wrapped(prev: str, nxt: str) -> str:
    if prev.endswith("-") and nxt and nxt[0].islower():
        prefix = prev.rsplit(" ", 1)[-1].lower()
        keep = {
            "one-", "two-", "three-", "four-", "five-", "six-", "ten-", "half-", "non-", "self-",
            "long-", "short-", "high-", "low-", "well-", "full-", "multi-", "anti-", "pre-", "post-",
            "sub-", "super-", "re-", "co-", "in-", "out-", "off-", "over-", "under-", "foot-", "feet-",
            "day-", "level-", "spell-", "hit-", "hand-", "bonus-", "free-", "action-", "weapon-",
            "light-", "medium-", "heavy-", "first-", "second-", "third-", "1st-", "2nd-", "3rd-",
            "5-", "10-", "15-", "20-", "30-", "60-", "120-", "dragon-", "half-", "stone-", "dark-",
        }
        if prefix in keep or re.fullmatch(r"\d+-", prefix):
            return prev + nxt
        return prev[:-1] + nxt
    return f"{prev} {nxt}"


def _extract_srd_stream(doc: pymupdf.Document, start_pg: int, end_pg: int, *, footer_y: float = 735.0, header_y: float = 48.0) -> list[SrdLine]:
    out: list[SrdLine] = []
    for pg in range(start_pg, end_pg + 1):
        page = doc[pg - 1]
        mid_x = page.rect.width / 2.0
        d = page.get_text("dict")
        col_blocks: dict[int, list[tuple[float, dict]]] = {0: [], 1: []}
        for blk in d["blocks"]:
            if blk.get("type") != 0:
                continue
            bx0, by0, bx1, by1 = blk["bbox"]
            if by0 >= footer_y:
                continue
            # Check running header text
            btxt = _clean("".join(sp["text"] for ln in blk["lines"] for sp in ln["spans"]))
            if not btxt:
                continue
            if by0 < header_y and (btxt.startswith("System Reference Document") or btxt.isdigit()):
                continue
            if btxt.startswith("System Reference Document") or (by0 > 720 and btxt.isdigit()):
                continue
            col = 0 if bx0 < mid_x - 10 else 1
            col_blocks[col].append((by0, blk))

        for col in (0, 1):
            # Sort blocks top-to-bottom within column, keeping PyMuPDF's internal line order intact
            col_blocks[col].sort(key=lambda t: t[0])
            for _, blk in col_blocks[col]:
                for ln in blk["lines"]:
                    ly0 = ln["bbox"][1]
                    if ly0 >= footer_y:
                        continue
                    spans = [sp for sp in ln["spans"] if sp["text"]]
                    if not spans:
                        continue
                    sp0 = spans[0]
                    plain_parts = []
                    md_parts = []
                    for sp in spans:
                        t = sp["text"].replace("\u00a0", " ").replace("\r", "").replace("\t", " ")
                        plain_parts.append(t)
                        fn = sp["font"]
                        if "BoldItalic" in fn or ("Bold" in fn and "Italic" in fn):
                            md_parts.append(f"***{t.strip()}***" + (" " if t.endswith(" ") else "") if t.strip() else t)
                        elif "Bold" in fn and "GillSans" not in fn:
                            md_parts.append(f"**{t.strip()}**" + (" " if t.endswith(" ") else "") if t.strip() else t)
                        elif "Italic" in fn:
                            md_parts.append(f"*{t.strip()}*" + (" " if t.endswith(" ") else "") if t.strip() else t)
                        else:
                            md_parts.append(t)
                    plain = _clean("".join(plain_parts))
                    md = _clean("".join(md_parts))
                    md = re.sub(r"\*\*\*\s+\*\*\*", " ", md)
                    md = re.sub(r"\*\*\s+\*\*", " ", md)
                    md = re.sub(r"\*\s+\*", " ", md)
                    if not plain:
                        continue
                    if plain.startswith("System Reference Document") or (ly0 < 40 and plain.isdigit()):
                        continue
                    out.append(SrdLine(pg, col, ly0, plain, md, sp0["font"], sp0["size"]))
    # Merge consecutive wrapped 13-16pt GillSans headings in the same column
    merged: list[SrdLine] = []
    for ln in out:
        if (
            merged
            and "GillSans" in ln.font
            and "GillSans" in merged[-1].font
            and abs(ln.size - merged[-1].size) < 0.5
            and ln.size >= 13.0
            and ln.page == merged[-1].page
            and ln.col == merged[-1].col
            and (ln.y0 - merged[-1].y0) < 22.0
        ):
            merged[-1].text = f"{merged[-1].text} {ln.text}".strip()
            merged[-1].md = merged[-1].text
            merged[-1].y0 = ln.y0
        else:
            merged.append(ln)
    return merged


def _lines_to_md(lines: list[SrdLine], *, subhead_size: float = 10.8) -> str:
    blocks: list[str] = []
    cur = ""
    prev: SrdLine | None = None

    def _flush() -> None:
        nonlocal cur
        if cur.strip():
            blocks.append(cur.strip())
        cur = ""

    for ln in lines:
        is_heading = "GillSans" in ln.font and ln.size >= subhead_size
        if is_heading:
            _flush()
            blocks.append(f"### {ln.text}")
            prev = ln
            continue
        starts_trait = ln.md.startswith(("***", "**")) and ("." in ln.text[:48] or ":" in ln.text[:48])
        starts_bullet = ln.text.startswith(("•", "-", "–"))
        same_col = prev is not None and prev.page == ln.page and prev.col == ln.col
        dy = (ln.y0 - prev.y0) if (same_col and prev is not None) else 0.0

        if starts_bullet:
            _flush()
            cur = "- " + ln.md.lstrip("•–- ").strip()
        elif not cur:
            cur = ln.md
        elif starts_trait:
            _flush()
            cur = ln.md
        elif same_col and dy > 15.0:
            _flush()
            cur = ln.md
        else:
            cur = _join_wrapped(cur, ln.md)
        prev = ln

    _flush()
    out = "\n\n".join(blocks)
    out = re.sub(r"(?m)(^- [^\n]+)\n\n(?=- )", r"\1\n", out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def _make_option(name: str, kind: str, cat: str, body_md: str, ref: str, *, requirement: str = "") -> dict:
    plain_lines = [
        re.sub(r"[#*_`]+", "", ln).strip()
        for ln in body_md.splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    summary = plain_lines[0] if plain_lines else body_md[:180]
    if len(summary) > 200:
        summary = summary[:197].rstrip() + "…"
    return {
        "name": name,
        "description": summary,
        "features": {
            "option_kind": kind,
            "option_category": cat,
            "requirement": requirement,
            "body_md": body_md,
        },
        "reference": ref,
    }


# ---------------------------------------------------------------------------
# SRD 5.2 (D&D 2024)
# ---------------------------------------------------------------------------


def extract_srd52() -> list[dict]:
    doc = pymupdf.open(str(SRD52_PDF))
    ref = "SRD 5.2"
    opts: list[dict] = []

    # 1. Backgrounds (p. 83)
    bg_stream = _extract_srd_stream(doc, 83, 84, header_y=45.0)
    bg_names = ["Acolyte", "Criminal", "Sage", "Soldier"]
    b_start = next(i for i, ln in enumerate(bg_stream) if ln.text == "Background Descriptions")
    b_end = next(i for i, ln in enumerate(bg_stream) if ln.text == "Character Species")
    bg_slice = bg_stream[b_start + 1 : b_end]
    bg_idxs = [(ln.text, i) for i, ln in enumerate(bg_slice) if ln.text in bg_names and "GillSans" in ln.font]
    for idx_i, (nm, s_i) in enumerate(bg_idxs):
        e_i = bg_idxs[idx_i + 1][1] if idx_i + 1 < len(bg_idxs) else len(bg_slice)
        md = _lines_to_md(bg_slice[s_i + 1 : e_i])
        opts.append(_make_option(nm, "background", "Background", md, ref))

    # 2. Species (pp. 84-86)
    sp_stream = _extract_srd_stream(doc, 84, 86, header_y=45.0)
    sp_names = ["Dragonborn", "Dwarf", "Elf", "Gnome", "Goliath", "Halfling", "Human", "Orc", "Tiefling"]
    s_start = next(i for i, ln in enumerate(sp_stream) if ln.text == "Species Descriptions")
    sp_slice = sp_stream[s_start + 1 :]
    sp_idxs = [(ln.text, i) for i, ln in enumerate(sp_slice) if ln.text in sp_names and "GillSans" in ln.font and ln.size >= 11.5]
    for idx_i, (nm, s_i) in enumerate(sp_idxs):
        e_i = sp_idxs[idx_i + 1][1] if idx_i + 1 < len(sp_idxs) else len(sp_slice)
        md = _lines_to_md(sp_slice[s_i + 1 : e_i])
        opts.append(_make_option(nm, "heritage", "Species", md, ref))

    # 3. Feats (pp. 87-88)
    ft_stream = _extract_srd_stream(doc, 87, 88, header_y=45.0)
    cat_headers = {
        "Origin Feats": "Origin Feat",
        "General Feats": "General Feat",
        "Fighting Style Feats": "Fighting Style Feat",
        "Epic Boon Feats": "Epic Boon",
    }
    f_start = next(i for i, ln in enumerate(ft_stream) if ln.text == "Origin Feats")
    ft_slice = ft_stream[f_start:]
    cur_cat = "Origin Feat"
    feat_starts: list[tuple[str, str, int]] = []
    for i, ln in enumerate(ft_slice):
        if "GillSans" in ln.font and ln.text in cat_headers:
            cur_cat = cat_headers[ln.text]
            feat_starts.append(("__CAT__", cur_cat, i))
        elif "GillSans" in ln.font and 11.0 <= ln.size <= 13.0 and ln.text not in cat_headers:
            feat_starts.append((ln.text, cur_cat, i))
    for idx_i, (nm, cat, s_i) in enumerate(feat_starts):
        if nm == "__CAT__":
            continue
        e_i = feat_starts[idx_i + 1][2] if idx_i + 1 < len(feat_starts) else len(ft_slice)
        body_lines = ft_slice[s_i + 1 : e_i]
        req = ""
        header_txt = " ".join(ln.text for ln in body_lines[:3])
        m_req = re.search(r"Prerequisite:\s*([^)]+)\)", header_txt, re.I)
        if m_req:
            req = m_req.group(1).strip()
        md = _lines_to_md(body_lines)
        opts.append(_make_option(nm, "feat", cat, md, ref, requirement=req))

    # 4. 12 Subclasses (from TOC)
    toc = doc.get_toc()
    subclasses = []
    for lvl, title, pg in toc:
        m = re.match(r"^([A-Za-z]+)\s+Subclass:\s*(.+)$", title.strip())
        if m:
            subclasses.append((m.group(1), m.group(2).strip(), pg))
    # Find next class page after each subclass
    class_pages = sorted([pg for lvl, title, pg in toc if lvl == 3 and 28 <= pg <= 83] + [83])
    for cls_nm, sc_nm, pg in subclasses:
        next_pgs = [p for p in class_pages if p > pg]
        end_pg = min(next_pgs[0], pg + 2) if next_pgs else pg + 1
        st = _extract_srd_stream(doc, pg, end_pg, header_y=45.0)
        # Find subclass title heading
        s_i = next((i for i, ln in enumerate(st) if "GillSans" in ln.font and sc_nm.lower() in ln.text.lower()), None)
        if s_i is None:
            continue
        # Stop at next class H1 (size >= 17) or next major section ("Character Origins")
        e_i = len(st)
        for j in range(s_i + 1, len(st)):
            if "GillSans" in st[j].font and st[j].size >= 15.0:
                e_i = j
                break
        md = f"**Class:** {cls_nm}\n\n" + _lines_to_md(st[s_i + 1 : e_i], subhead_size=11.0)
        opts.append(_make_option(f"{sc_nm} ({cls_nm})", "archetype", "Subclass", md, ref, requirement=cls_nm))

    # 5. Warlock Eldritch Invocations (SRD 5.2 pp. 72-74)
    inv_st = _extract_srd_stream(doc, 72, 74, header_y=45.0)
    i_start = next((i for i, ln in enumerate(inv_st) if "eldritch invocation" in ln.text.lower() and "GillSans" in ln.font and ln.size >= 13.0), None)
    if i_start is not None:
        i_end = next((i for i in range(i_start + 1, len(inv_st)) if "GillSans" in inv_st[i].font and inv_st[i].size >= 13.5), len(inv_st))
        inv_slice = inv_st[i_start + 1 : i_end]
        inv_starts = [(ln.text, i) for i, ln in enumerate(inv_slice) if "GillSans-SemiBold" in ln.font and 10.5 <= ln.size <= 12.5]
        for idx_i, (nm, s_i) in enumerate(inv_starts):
            e_i = inv_starts[idx_i + 1][1] if idx_i + 1 < len(inv_starts) else len(inv_slice)
            bl = inv_slice[s_i + 1 : e_i]
            req = "Warlock"
            m_req = re.search(r"Prerequisite:\s*([^\n]+)", " ".join(x.text for x in bl[:2]), re.I)
            if m_req:
                req = f"Warlock ({m_req.group(1).strip()})"
            md = _lines_to_md(bl)
            if md:
                opts.append(_make_option(nm, "feature", "Eldritch Invocation", md, ref, requirement=req))

    return opts


# ---------------------------------------------------------------------------
# SRD 5.1 (D&D 2014)
# ---------------------------------------------------------------------------


def extract_srd51() -> list[dict]:
    doc = pymupdf.open(str(SRD51_PDF))
    ref = "SRD 5.1"
    opts: list[dict] = []

    # 1. Races (pp. 3-7)
    race_st = _extract_srd_stream(doc, 3, 7, footer_y=735.0, header_y=45.0)
    race_names = ["Dwarf", "Elf", "Halfling", "Human", "Dragonborn", "Gnome", "Half-Elf", "Half-Orc", "Tiefling"]
    r_idxs = [(ln.text, i) for i, ln in enumerate(race_st) if ln.text in race_names and "GillSans" in ln.font and ln.size >= 13.0]
    for idx_i, (nm, s_i) in enumerate(r_idxs):
        e_i = r_idxs[idx_i + 1][1] if idx_i + 1 < len(r_idxs) else len(race_st)
        md = _lines_to_md(race_st[s_i + 1 : e_i], subhead_size=11.0)
        opts.append(_make_option(nm, "heritage", "Race", md, ref))

    # 2. Background: Acolyte (pp. 60-61)
    bg_st = _extract_srd_stream(doc, 60, 61, footer_y=735.0, header_y=45.0)
    a_start = next((i for i, ln in enumerate(bg_st) if ln.text == "Acolyte" and "GillSans" in ln.font), None)
    if a_start is not None:
        a_end = next((i for i in range(a_start + 1, len(bg_st)) if "GillSans" in bg_st[i].font and bg_st[i].size >= 18.0), len(bg_st))
        md = _lines_to_md(bg_st[a_start + 1 : a_end], subhead_size=11.0)
        opts.append(_make_option("Acolyte (Background)", "background", "Background", md, ref))

    # 3. Feat: Grappler (p. 75)
    ft_st = _extract_srd_stream(doc, 75, 75, footer_y=735.0, header_y=45.0)
    g_start = next((i for i, ln in enumerate(ft_st) if ln.text == "Grappler" and "GillSans" in ln.font), None)
    if g_start is not None:
        g_end = next((i for i in range(g_start + 1, len(ft_st)) if "GillSans" in ft_st[i].font and ft_st[i].size >= 13.0), len(ft_st))
        md = _lines_to_md(ft_st[g_start + 1 : g_end], subhead_size=11.0)
        opts.append(_make_option("Grappler", "feat", "Feat", md, ref, requirement="Strength 13 or higher"))

    # 4. 12 SRD 5.1 Subclasses (explicit class -> subclass heading & page range)
    srd51_subclasses = [
        ("Barbarian", "Path of the Berserker", 9, 10),
        ("Bard", "College of Lore", 13, 14),
        ("Cleric", "Life Domain", 17, 18),
        ("Druid", "Circle of the Land", 21, 23),
        ("Fighter", "Champion", 25, 25),
        ("Monk", "Way of the Open Hand", 28, 29),
        ("Paladin", "Oath of Devotion", 32, 34),
        ("Ranger", "Hunter", 37, 38),
        ("Rogue", "Thief", 40, 41),
        ("Sorcerer", "Draconic Bloodline", 44, 45),
        ("Warlock", "The Fiend", 50, 51),
        ("Wizard", "School of Evocation", 54, 55),
    ]
    for cls_nm, sc_nm, p1, p2 in srd51_subclasses:
        st = _extract_srd_stream(doc, p1, p2, footer_y=735.0, header_y=45.0)
        s_i = next((i for i, ln in enumerate(st) if "GillSans" in ln.font and ln.text.lower() == sc_nm.lower()), None)
        if s_i is None:
            print(f"  [WARN] SRD 5.1 subclass {sc_nm} not found on pp.{p1}-{p2}")
            continue
        e_i = len(st)
        for j in range(s_i + 1, len(st)):
            if "GillSans" in st[j].font and st[j].size >= 13.5:
                e_i = j
                break
        md = f"**Class:** {cls_nm}\n\n" + _lines_to_md(st[s_i + 1 : e_i], subhead_size=11.0)
        opts.append(_make_option(f"{sc_nm} ({cls_nm})", "archetype", "Subclass", md, ref, requirement=cls_nm))

    # 5. Warlock Eldritch Invocations (SRD 5.1 pp. 48-50)
    inv_st = _extract_srd_stream(doc, 48, 50, footer_y=735.0, header_y=45.0)
    i_start = next((i for i, ln in enumerate(inv_st) if ln.text == "Eldritch Invocations" and "GillSans" in ln.font), None)
    if i_start is not None:
        i_end = next((i for i in range(i_start + 1, len(inv_st)) if "GillSans" in inv_st[i].font and inv_st[i].size >= 13.5), len(inv_st))
        inv_slice = inv_st[i_start + 1 : i_end]
        inv_starts = [(ln.text, i) for i, ln in enumerate(inv_slice) if "GillSans-SemiBold" in ln.font and 10.5 <= ln.size <= 13.0]
        for idx_i, (nm, s_i) in enumerate(inv_starts):
            e_i = inv_starts[idx_i + 1][1] if idx_i + 1 < len(inv_starts) else len(inv_slice)
            bl = inv_slice[s_i + 1 : e_i]
            req = "Warlock"
            m_req = re.search(r"Prerequisite:\s*([^\n]+)", " ".join(x.text for x in bl[:2]), re.I)
            if m_req:
                req = f"Warlock ({m_req.group(1).strip()})"
            md = _lines_to_md(bl, subhead_size=11.0)
            if md:
                opts.append(_make_option(nm, "feature", "Eldritch Invocation", md, ref, requirement=req))

    return opts


def _write_options(path: Path, style: str, items: list[dict]) -> None:
    # Deduplicate names cleanly
    seen: set[str] = set()
    deduped: list[dict] = []
    for it in items:
        k = it["name"].lower()
        if k in seen:
            continue
        seen.add(k)
        deduped.append(it)
    kind_order = {"heritage": 0, "culture": 1, "background": 2, "archetype": 3, "feat": 4, "feature": 5}
    deduped.sort(key=lambda o: (kind_order.get(o["features"]["option_kind"], 9), o["features"]["option_category"].lower(), o["name"].lower()))
    path.write_text(
        json.dumps({"style": style, "kind": "abilities", "items": deduped}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {path.relative_to(REPO_ROOT)}: {len(deduped)} options")


def main() -> None:
    s51 = extract_srd51()
    _write_options(REPO_ROOT / "data" / "dnd5e" / "character_options_srd51.json", "Dungeons & Dragons 5e", s51)

    s52 = extract_srd52()
    _write_options(REPO_ROOT / "data" / "dnd2024" / "character_options_srd52.json", "Dungeons & Dragons 5e (2024)", s52)


if __name__ == "__main__":
    main()
