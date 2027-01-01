"""Extract GeneFunk 2090 & Carbon 2185 Character Options from PDFs.

Produces:
- data/genefunk/character_options_genefunk.json (Backgrounds, Feats, Genomes from CRB + 65 Genetic Enhancements)
- data/carbon/character_options_carbon.json     (Origins & Backgrounds from Carbon 2185 CRB + Cities Sourcebook v1.1)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[1]
GF_CRB = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Non-Fantasy\GeneFunk 2090\GeneFunk_v8.1.pdf")
GF_ENH = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Non-Fantasy\GeneFunk 2090\Genetic_Enhancements.pdf")
CARBON_CRB = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Non-Fantasy\Carbon_2185_A_Cyberpunk_RPG\Carbon_2185_A_Cyberpunk_RPG_Core_Rulebook.pdf")
CARBON_CITIES = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Non-Fantasy\Carbon_2185_A_Cyberpunk_RPG\Carbon_2185_Cities_Sourcebook_V1.1.pdf")

REF_GF_CRB = "GeneFunk 2090 CRB (OGL 1.0a)"
REF_GF_ENH = "GeneFunk 2090: Genetic Enhancements (OGL 1.0a)"
REF_CARBON_CRB = "Carbon 2185 CRB (OGL 1.0a)"
REF_CARBON_CITIES = "Carbon 2185 Cities Sourcebook v1.1 (OGL 1.0a)"


@dataclass
class PdfLine:
    page: int
    col: int
    y0: float
    text: str
    md: str
    font: str
    size: float
    is_bullet: bool = False


def _clean(s: str) -> str:
    s = s.replace("\u00ad", "")  # soft hyphens (Carbon 2185)
    s = s.replace("\u00a0", " ").replace("\r", "").replace("\t", " ")
    s = s.replace("\ufb01", "fi").replace("\ufb02", "fl").replace("\ufb00", "ff")
    s = s.replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"[ ]{2,}", " ", s)
    return s.strip()


def _join_wrapped(prev: str, nxt: str) -> str:
    if prev.endswith("-") and nxt and nxt[0].islower():
        prefix = prev.rsplit(" ", 1)[-1].lower()
        if prefix in {"one-", "two-", "half-", "non-", "self-", "long-", "short-", "high-", "low-", "well-", "full-", "multi-", "anti-", "pre-", "post-", "sub-", "super-", "re-", "co-", "in-", "out-", "off-", "over-", "under-", "cyber-", "bio-", "gene-", "x-", "first-", "second-", "third-", "1st-", "2nd-", "3rd-", "well-", "hand-", "close-", "wide-"} or re.fullmatch(r"\d+-", prefix):
            return prev + nxt
        return prev[:-1] + nxt
    return f"{prev} {nxt}"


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
# GeneFunk 2090 Extractor (handles HCapsule small-caps dedup cleanly)
# ---------------------------------------------------------------------------


def _gf_extract_stream(doc: pymupdf.Document, start_pg: int, end_pg: int) -> list[PdfLine]:
    out: list[PdfLine] = []
    for pg in range(start_pg, min(end_pg, len(doc)) + 1):
        page = doc[pg - 1]
        mid_x = page.rect.width / 2.0
        d = page.get_text("dict")
        raw: list[tuple[int, float, float, dict]] = []
        for blk in d["blocks"]:
            if blk.get("type") != 0:
                continue
            bx0, by0, bx1, by1 = blk["bbox"]
            if by0 > page.rect.height - 45:
                continue
            for ln in blk["lines"]:
                ly0 = ln["bbox"][1]
                if ly0 > page.rect.height - 45:
                    continue
                col = 0 if ln["bbox"][0] < mid_x - 10 else 1
                for sp in ln["spans"]:
                    if sp["text"]:
                        raw.append((col, sp["bbox"][1], sp["bbox"][0], sp))

        for col in (0, 1):
            csp = [r for r in raw if r[0] == col]
            csp.sort(key=lambda r: (r[1], r[2]))
            clusters: list[list[tuple[int, float, float, dict]]] = []
            for item in csp:
                if clusters and abs(item[1] - clusters[-1][0][1]) <= 4.5:
                    clusters[-1].append(item)
                else:
                    clusters.append([item])

            for cl in clusters:
                cl.sort(key=lambda r: r[2])
                is_bullet = False
                p_plain, p_md = [], []
                p_font, p_size = "", 0.0
                min_y = min(r[1] for r in cl)
                prev_sc_word = ""
                for _, _, _, sp in cl:
                    fn, sz, txt = sp["font"], sp["size"], sp["text"]
                    if "Akzidenz" in fn or txt.strip().startswith("//"):
                        continue
                    # Fix HCapsule-Black-SC700 small-caps duplicate suffix spans (e.g. "Armor" + "rmor Enthusiast")
                    if "SC700" in fn:
                        ts = txt.strip()
                        if not ts:
                            continue
                        if not p_font:
                            p_font, p_size = fn, max(sz, 12.0)
                        if prev_sc_word and len(prev_sc_word) == 1 and prev_sc_word.isupper() and ts[0].upper() == prev_sc_word and len(ts) > 1:
                            # Single initial cap followed by full word overlay (e.g. "M" + "Military" -> "Military")
                            while p_plain and p_plain[-1] == " ":
                                p_plain.pop()
                                p_md.pop()
                            if p_plain:
                                p_plain[-1] = ts
                                p_md[-1] = ts
                            else:
                                p_plain.append(ts)
                                p_md.append(ts)
                            prev_sc_word = ts.split()[-1]
                        elif prev_sc_word and len(prev_sc_word) == 1 and prev_sc_word.isupper() and ts[0].islower():
                            # Single initial cap + small-caps tail (e.g. "A" + "rtist" -> "Artist")
                            p_plain.append(ts)
                            p_md.append(ts)
                            prev_sc_word = prev_sc_word + ts.split()[-1]
                        elif prev_sc_word and len(prev_sc_word) >= 2 and ts.lower().startswith(prev_sc_word[1:].lower()):
                            # Drop duplicated stem from small-caps overlay
                            rem = ts[len(prev_sc_word) - 1 :].strip()
                            if rem:
                                p_plain.append(" " + rem)
                                p_md.append(" " + rem)
                                prev_sc_word = rem.split()[-1]
                        else:
                            if p_plain and not p_plain[-1].endswith(" "):
                                p_plain.append(" ")
                                p_md.append(" ")
                            p_plain.append(ts)
                            p_md.append(ts)
                            prev_sc_word = ts.split()[-1]
                        continue
                    prev_sc_word = ""
                    if txt.strip() == "•" or txt.lstrip().startswith("•"):
                        is_bullet = True
                        txt = txt.lstrip("• \t")
                    if not txt.strip():
                        if p_plain and not p_plain[-1].endswith(" "):
                            p_plain.append(" ")
                            p_md.append(" ")
                        continue
                    if not p_font:
                        p_font, p_size = fn, sz
                    seg = txt.replace("\u00a0", " ")
                    p_plain.append(seg)
                    if "BoldIta" in fn:
                        p_md.append(f"***{seg.strip()}***" + (" " if seg.endswith(" ") else ""))
                    elif "Bold" in fn and sz < 10.5:
                        p_md.append(f"**{seg.strip()}**" + (" " if seg.endswith(" ") else ""))
                    elif "Ita" in fn:
                        p_md.append(f"*{seg.strip()}*" + (" " if seg.endswith(" ") else ""))
                    else:
                        p_md.append(seg)

                plain = _clean("".join(p_plain))
                plain = re.sub(r"\b([A-Za-z]+)\s+\1\b", r"\1", plain, flags=re.I) if "SC700" in p_font else plain
                md = _clean("".join(p_md))
                md = re.sub(r"\*\*\*\s+\*\*\*", " ", md)
                md = re.sub(r"\*\*\s+\*\*", " ", md)
                md = re.sub(r"\*\s+\*", " ", md)
                if not plain or plain.isdigit():
                    continue
                out.append(PdfLine(pg, col, min_y, plain, md, p_font, p_size, is_bullet))
    return out


def _gf_lines_to_md(lines: list[PdfLine], *, skip_h_fonts: set[str] | None = None) -> str:
    blocks: list[str] = []
    cur = ""
    cur_bullet = False
    prev: PdfLine | None = None

    def _flush() -> None:
        nonlocal cur, cur_bullet
        if cur.strip():
            blocks.append(f"- {cur.strip()}" if cur_bullet else cur.strip())
        cur = ""
        cur_bullet = False

    for ln in lines:
        if "HCapsule-Semi" in ln.font or ("SC700" in ln.font and not (skip_h_fonts and "SC700" in skip_h_fonts)):
            _flush()
            blocks.append(f"### {ln.text}")
            prev = ln
            continue
        if ln.is_bullet:
            _flush()
            cur = ln.md
            cur_bullet = True
            prev = ln
            continue
        same_col = prev is not None and prev.page == ln.page and prev.col == ln.col
        dy = (ln.y0 - prev.y0) if (same_col and prev is not None) else 0.0
        starts_bold = ln.md.startswith(("***", "**")) and ("." in ln.text[:48] or ":" in ln.text[:48])
        if not cur:
            cur = ln.md
        elif starts_bold or (same_col and dy > 15.0):
            _flush()
            cur = ln.md
        else:
            cur = _join_wrapped(cur, ln.md)
        prev = ln

    _flush()
    out = "\n\n".join(blocks)
    out = re.sub(r"(?m)(^- [^\n]+)\n\n(?=- )", r"\1\n", out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def extract_genefunk() -> list[dict]:
    doc = pymupdf.open(str(GF_CRB))
    toc = doc.get_toc()
    opts: list[dict] = []

    def _toc_kids(parent_title: str, parent_lvl: int) -> list[tuple[str, int]]:
        found = False
        kids = []
        for lvl, t, pg in toc:
            tc = _clean(t)
            if lvl == parent_lvl and tc == parent_title:
                found = True
                continue
            if found:
                if lvl <= parent_lvl:
                    break
                if lvl == parent_lvl + 1:
                    kids.append((tc, pg))
        return kids

    # 1. 11 Backgrounds (pp. 13-25)
    bgs = _toc_kids("Backgrounds", 2)
    bg_st = _gf_extract_stream(doc, 13, 26)
    bg_pos = []
    for nm, pg in bgs:
        idx = next((i for i, ln in enumerate(bg_st) if pg - 1 <= ln.page <= pg + 2 and re.sub(r"\s+", "", ln.text.lower()) == re.sub(r"\s+", "", nm.lower()) and ("HCapsule" in ln.font or "Bold" in ln.font)), None)
        if idx is not None:
            bg_pos.append((nm, idx))
    for i, (nm, s_i) in enumerate(bg_pos):
        e_i = bg_pos[i + 1][1] if i + 1 < len(bg_pos) else len(bg_st)
        # Truncate before "Generating Ability Scores"
        for j in range(s_i + 1, e_i):
            if "generating ability scores" in bg_st[j].text.lower():
                e_i = j
                break
        md = _gf_lines_to_md(bg_st[s_i + 1 : e_i])
        if len(md) >= 100:
            opts.append(_make_option(nm, "background", "Background", md, REF_GF_CRB))

    # 2. CRB Feats (pp. 29-33)
    ft_st = _gf_extract_stream(doc, 29, 33)
    f_start = next((i for i, ln in enumerate(ft_st) if ln.text.lower() == "ambidexterity"), 0)
    ft_slice = ft_st[f_start:]
    feat_starts = [(ln.text.strip(), i) for i, ln in enumerate(ft_slice) if "SC700" in ln.font]
    for i, (nm, s_i) in enumerate(feat_starts):
        e_i = feat_starts[i + 1][1] if i + 1 < len(feat_starts) else len(ft_slice)
        bl = ft_slice[s_i + 1 : e_i]
        req = ""
        if bl and bl[0].text.lower().startswith("prerequisite"):
            m_req = re.search(r"Prerequisite:\s*(.+)", bl[0].text, re.I)
            if m_req:
                req = m_req.group(1).strip()
        md = _gf_lines_to_md(bl, skip_h_fonts={"SC700"})
        if len(md) >= 60:
            opts.append(_make_option(nm, "feat", "Feat", md, REF_GF_CRB, requirement=req))

    # 3. Engineered Genomes (15 from TOC pp. 36-46) + Optimized, Transhuman, Unmodified (pp. 58-63)
    eng_genomes = [(nm, pg) for nm, pg in _toc_kids("Engineered", 2) if nm != "Custom Engineered"]
    g_st = _gf_extract_stream(doc, 36, 48)
    g_pos = []
    for nm, pg in eng_genomes:
        idx = next(
            (
                i
                for i, ln in enumerate(g_st)
                if pg - 1 <= ln.page <= pg + 2
                and (ln.text.lower() == nm.lower() or ln.text.lower().endswith(nm.lower()))
                and ("Bold" in ln.font or "HCapsule" in ln.font)
                and ln.size >= 8.0
            ),
            None,
        )
        if idx is not None:
            g_pos.append((nm, idx))
    for i, (nm, s_i) in enumerate(g_pos):
        e_i = g_pos[i + 1][1] if i + 1 < len(g_pos) else len(g_st)
        for j in range(s_i + 1, e_i):
            if g_st[j].text.lower() == "mutts" and "HCapsule" in g_st[j].font:
                e_i = j
                break
        md = _gf_lines_to_md(g_st[s_i + 1 : e_i])
        if len(md) >= 120:
            opts.append(_make_option(nm, "heritage", "Genome (Engineered)", md, REF_GF_CRB))

    for nm, p1, p2 in [("Mutts", 47, 48), ("Optimized", 58, 59), ("Transhuman", 59, 61), ("Unmodified", 61, 63)]:
        st = _gf_extract_stream(doc, p1, p2)
        s_i = next((i for i, ln in enumerate(st) if ln.text.lower() == nm.lower() and "HCapsule" in ln.font), 0)
        e_i = len(st)
        for j in range(s_i + 1, len(st)):
            if "HCapsule-Semi" in st[j].font and st[j].text.lower() in {"optimized", "transhuman", "unmodified", "genetic enhancement table", "classes"}:
                e_i = j
                break
        md = _gf_lines_to_md(st[s_i + 1 : e_i])
        if len(md) >= 120:
            opts.append(_make_option(nm, "heritage", "Genome", md, REF_GF_CRB))

    # 4. 65 Genetic Enhancements from Genetic_Enhancements.pdf (pp. 8-19)
    if GF_ENH.is_file():
        edoc = pymupdf.open(str(GF_ENH))
        est = _gf_extract_stream(edoc, 8, len(edoc))
        e_start = next((i for i, ln in enumerate(est) if ln.text == "Acute Olfaction" and "TisaPro-Bold" in ln.font), 0)
        est = est[e_start:]
        enh_starts = [(ln.text.strip(), i) for i, ln in enumerate(est) if "TisaPro-Bold" in ln.font and ln.size >= 10.5 and "Ita" not in ln.font]
        for i, (nm, s_i) in enumerate(enh_starts):
            if nm.lower().startswith(("open game license", "section ", "table ")):
                break
            e_i = enh_starts[i + 1][1] if i + 1 < len(enh_starts) else len(est)
            bl = est[s_i + 1 : e_i]
            req = ""
            if bl and bl[0].text.lower().startswith("prerequisite"):
                m_req = re.search(r"Prerequisite:\s*(.+)", bl[0].text, re.I)
                if m_req:
                    req = m_req.group(1).strip()
            md = _gf_lines_to_md(bl)
            if len(md) >= 60:
                opts.append(_make_option(nm, "feat", "Genetic Enhancement", md, REF_GF_ENH, requirement=req))

    return opts


# ---------------------------------------------------------------------------
# Carbon 2185 Extractor (CRB + Cities Sourcebook v1.1)
# ---------------------------------------------------------------------------


def _carbon_extract_stream(doc: pymupdf.Document, start_pg: int, end_pg: int) -> list[PdfLine]:
    out: list[PdfLine] = []
    for pg in range(start_pg, min(end_pg, len(doc)) + 1):
        page = doc[pg - 1]
        mid_x = page.rect.width / 2.0
        d = page.get_text("dict")
        col_blocks: dict[int, list[tuple[float, dict]]] = {0: [], 1: []}
        for blk in d["blocks"]:
            if blk.get("type") != 0:
                continue
            bx0, by0, bx1, by1 = blk["bbox"]
            if by0 > page.rect.height - 55:
                continue
            # Full-width top banner headings (e.g. "BADLANDER" / "ORIGIN • LAB RAT") go to col 0
            col = 0 if (bx0 < mid_x - 20 or (bx0 < 240 and bx1 > 360)) else 1
            col_blocks[col].append((by0, blk))

        for col in (0, 1):
            col_blocks[col].sort(key=lambda t: t[0])
            for _, blk in col_blocks[col]:
                for ln in blk["lines"]:
                    ly0 = ln["bbox"][1]
                    if ly0 > page.rect.height - 55:
                        continue
                    spans = [sp for sp in ln["spans"] if sp["text"]]
                    if not spans:
                        continue
                    sp0 = spans[0]
                    plain_p, md_p = [], []
                    for sp in spans:
                        t = sp["text"].replace("\u00ad", "").replace("\u00a0", " ")
                        plain_p.append(t)
                        fn = sp["font"]
                        if "Bold" in fn or ("Futura" in fn and sp["size"] <= 13.5):
                            md_p.append(f"**{t.strip()}**" + (" " if t.endswith(" ") else "") if t.strip() else t)
                        elif "Italic" in fn:
                            md_p.append(f"*{t.strip()}*" + (" " if t.endswith(" ") else "") if t.strip() else t)
                        else:
                            md_p.append(t)
                    plain = _clean("".join(plain_p))
                    md = _clean("".join(md_p))
                    md = re.sub(r"\*\*\s+\*\*", " ", md)
                    if not plain or plain.isdigit() or "Carbon 2185 | A Cyberpunk RPG" in plain:
                        continue
                    out.append(PdfLine(pg, col, ly0, plain, md, sp0["font"], sp0["size"]))
    return out


def _carbon_lines_to_md(lines: list[PdfLine]) -> str:
    blocks: list[str] = []
    cur = ""
    prev: PdfLine | None = None

    def _flush() -> None:
        nonlocal cur
        if cur.strip():
            blocks.append(cur.strip())
        cur = ""

    for ln in lines:
        if "Futura" in ln.font and ln.size >= 13.0 and ln.text.isupper():
            _flush()
            blocks.append(f"### {ln.text.title()}")
            prev = ln
            continue
        same_col = prev is not None and prev.page == ln.page and prev.col == ln.col
        dy = (ln.y0 - prev.y0) if (same_col and prev is not None) else 0.0
        starts_bold = ln.md.startswith("**") and ("." in ln.text[:45] or ":" in ln.text[:45])
        if not cur:
            cur = ln.md
        elif starts_bold or (same_col and dy > 18.0):
            _flush()
            cur = ln.md
        else:
            cur = _join_wrapped(cur, ln.md)
        prev = ln

    _flush()
    return re.sub(r"\n{3,}", "\n\n", "\n\n".join(blocks)).strip()


def extract_carbon() -> list[dict]:
    opts: list[dict] = []

    # 1. Carbon 2185 CRB Origins (6) & Backgrounds (10)
    crb = pymupdf.open(str(CARBON_CRB))
    origins = [
        ("Badlander", 15, 16),
        ("Gutter Punk", 17, 18),
        ("Korporate Kid", 19, 20),
        ("Regular Joe", 21, 21),
        ("Synth", 22, 23),
        ("Wormer", 24, 25),
    ]
    for nm, p1, p2 in origins:
        st = _carbon_extract_stream(crb, p1, p2)
        s_i = next((i for i, ln in enumerate(st) if ln.text.upper() == nm.upper() and ln.size >= 20.0), 0)
        md = _carbon_lines_to_md(st[s_i + 1 :])
        if len(md) >= 120:
            opts.append(_make_option(nm, "heritage", "Origin", md, REF_CARBON_CRB))

    bgs = [
        ("Corporate Drone", 59, 59),
        ("Criminal", 60, 60),
        ("Entertainer", 61, 61),
        ("Explorer", 62, 63),
        ("Laborer", 64, 64),
        ("Law Enforcement", 65, 65),
        ("Merchant (Background)", 66, 66),
        ("Military", 67, 67),
        ("Technician", 68, 68),
        ("Unskilled Worker", 69, 69),
    ]
    for nm, p1, p2 in bgs:
        st = _carbon_extract_stream(crb, p1, p2)
        s_i = next((i for i, ln in enumerate(st) if ln.text.upper() == nm.upper() and ln.size >= 14.0), -1)
        md = _carbon_lines_to_md(st[s_i + 1 :])
        if len(md) >= 80:
            opts.append(_make_option(nm, "background", "Background", md, REF_CARBON_CRB))

    # 2. Carbon Cities Sourcebook v1.1: London Backgrounds (pp. 25-29), Manhattan Origin: Lab Rat (pp. 99-100), Tokyo Backgrounds (pp. 170-174)
    if CARBON_CITIES.is_file():
        cc = pymupdf.open(str(CARBON_CITIES))
        # Lab Rat Origin
        lr_st = _carbon_extract_stream(cc, 99, 100)
        s_i = next((i for i, ln in enumerate(lr_st) if "LAB RAT" in ln.text.upper() and ln.size >= 20.0), 0)
        e_i = next((i for i in range(s_i + 1, len(lr_st)) if "VICES" in lr_st[i].text.upper() and lr_st[i].size >= 20.0), len(lr_st))
        md = _carbon_lines_to_md(lr_st[s_i + 1 : e_i])
        if len(md) >= 120:
            opts.append(_make_option("Lab Rat", "heritage", "Origin", md, REF_CARBON_CITIES))

        # London & Tokyo Backgrounds (15pt FuturaBT-Medium headings)
        for p1, p2, city_lbl in [(25, 29, "London"), (170, 174, "Tokyo")]:
            st = _carbon_extract_stream(cc, p1, p2)
            skip_h = {"CHARACTER OPTIONS", "BACKGROUND GENERATION", "VICES"}
            b_starts = [
                (ln.text.strip(), i)
                for i, ln in enumerate(st)
                if "Futura" in ln.font and 14.5 <= ln.size <= 16.5 and ln.text.isupper() and ln.text.strip() not in skip_h
            ]
            for i, (nm_up, s_i) in enumerate(b_starts):
                e_i = b_starts[i + 1][1] if i + 1 < len(b_starts) else len(st)
                md = f"**City:** {city_lbl}\n\n" + _carbon_lines_to_md(st[s_i + 1 : e_i])
                if len(md) >= 80:
                    opts.append(_make_option(nm_up.title(), "background", "Background", md, REF_CARBON_CITIES))

    return opts


def _write(path: Path, style: str, items: list[dict]) -> None:
    seen: set[tuple[str, str]] = set()
    deduped: list[dict] = []
    for it in items:
        k = (it["name"].lower(), it["reference"].lower())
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
    gf = extract_genefunk()
    _write(REPO_ROOT / "data" / "genefunk" / "character_options_genefunk.json", "GeneFunk 2090", gf)

    cb = extract_carbon()
    _write(REPO_ROOT / "data" / "carbon" / "character_options_carbon.json", "Carbon 2185", cb)


if __name__ == "__main__":
    main()
