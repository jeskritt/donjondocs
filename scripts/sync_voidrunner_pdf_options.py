"""Extract Voidrunner Character Options from PDFs not present in Foundry packs:
- Voidrunner's Codex PDF: Chapter 6 Feats + Chapter 2 Class Archetypes (Psion, Psyknight, Scientist, Scout, Trooper)
- Alpha Star Magazine Issues 1 & 2: Heritages (Felan, Borian), Cultures, Backgrounds, Archetypes

Produces:
- data/voidrunner/character_options_vrc_pdf.json (deduplicated against data/voidrunner/character_options_vrc.json)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[1]
VR_DIR = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up\Voidrunner")
VRC_PDF = VR_DIR / "LevelUp_VoidrunnersCodex_Digital-2.pdf"
ASM1_PDF = VR_DIR / "Alpha Star Magazine" / "ASM_01_Final_Digital.pdf"
ASM2_PDF = VR_DIR / "Alpha Star Magazine" / "Alpha_Star_Magazine_Issue_2_(A5E).pdf"


@dataclass
class VrLine:
    page: int
    col: int
    y0: float
    text: str
    md: str
    font: str
    size: float
    is_bullet: bool = False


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
        if prefix in {"one-", "two-", "half-", "non-", "self-", "long-", "short-", "high-", "low-", "well-", "full-", "multi-", "anti-", "pre-", "post-", "sub-", "super-", "re-", "co-", "in-", "out-", "off-", "over-", "under-", "zero-", "cyber-", "bio-", "xeno-", "star-", "void-", "psionic-", "first-", "second-", "third-", "1st-", "2nd-", "3rd-", "world-"} or re.fullmatch(r"\d+-", prefix):
            return prev + nxt
        return prev[:-1] + nxt
    return f"{prev} {nxt}"


def _extract_stream(doc: pymupdf.Document, start_pg: int, end_pg: int, *, top_y: float = 48.0) -> list[VrLine]:
    out: list[VrLine] = []
    for pg in range(start_pg, min(end_pg, len(doc)) + 1):
        page = doc[pg - 1]
        mid_x = page.rect.width / 2.0
        d = page.get_text("dict")
        raw: list[tuple[int, float, float, dict]] = []
        for blk in d["blocks"]:
            if blk.get("type") != 0:
                continue
            bx0, by0, bx1, by1 = blk["bbox"]
            if by0 < top_y or by0 > page.rect.height - 45:
                continue
            for ln in blk["lines"]:
                ly0 = ln["bbox"][1]
                if ly0 < top_y or ly0 > page.rect.height - 45:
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
                if clusters and abs(item[1] - clusters[-1][0][1]) <= 3.2:
                    clusters[-1].append(item)
                else:
                    clusters.append([item])

            pending_drop = ""
            for cl in clusters:
                cl.sort(key=lambda r: r[2])
                is_bullet = False
                p_plain, p_md = [], []
                p_font, p_size = "", 0.0
                min_y = min(r[1] for r in cl)
                for _, _, _, sp in cl:
                    fn, sz, txt = sp["font"], sp["size"], sp["text"]
                    if "AJensonPro" in fn:
                        continue
                    if sz > 26.0 and len(txt.strip()) == 1 and "Palatino" in fn:
                        pending_drop += txt.strip()
                        continue
                    if "Wingdings" in fn or txt.strip() in {"•", "\uf0ac", "", "‹"}:
                        is_bullet = True
                        continue
                    if not txt.strip():
                        if p_plain and not p_plain[-1].endswith(" "):
                            p_plain.append(" ")
                            p_md.append(" ")
                        continue
                    if not p_font:
                        p_font, p_size = fn, sz
                    seg = txt.replace("\u00a0", " ")
                    p_plain.append(seg)
                    if "BoldItalic" in fn and "Palatino" in fn:
                        p_md.append(f"***{seg.strip()}***" + (" " if seg.endswith(" ") else ""))
                    elif "Bold" in fn and "Palatino" in fn:
                        p_md.append(f"**{seg.strip()}**" + (" " if seg.endswith(" ") else ""))
                    elif "Italic" in fn and "Palatino" in fn:
                        p_md.append(f"*{seg.strip()}*" + (" " if seg.endswith(" ") else ""))
                    else:
                        p_md.append(seg)

                plain = _clean("".join(p_plain))
                md = _clean("".join(p_md))
                md = re.sub(r"\*\*\*\s+\*\*\*", " ", md)
                md = re.sub(r"\*\*\s+\*\*", " ", md)
                md = re.sub(r"\*\s+\*", " ", md)
                if not plain or plain.isdigit() or plain.lower() in {"voidrunner's codex", "alpha star magazine"}:
                    continue
                if pending_drop:
                    plain = pending_drop + plain
                    md = pending_drop + md
                    pending_drop = ""
                out.append(VrLine(pg, col, min_y, plain, md, p_font, p_size, is_bullet))

    # Merge wrapped RogueSansCond headings
    merged: list[VrLine] = []
    for ln in out:
        if (
            merged
            and "RogueSans" in ln.font
            and "RogueSans" in merged[-1].font
            and abs(ln.size - merged[-1].size) < 1.0
            and ln.page == merged[-1].page
            and ln.col == merged[-1].col
            and (ln.y0 - merged[-1].y0) < (ln.size * 1.45)
        ):
            merged[-1].text = f"{merged[-1].text} {ln.text}".strip()
            merged[-1].md = merged[-1].text
            merged[-1].y0 = ln.y0
        else:
            merged.append(ln)
    return merged


def _lines_to_md(lines: list[VrLine], *, subhead_min: float = 13.0) -> str:
    blocks: list[str] = []
    cur = ""
    cur_bullet = False
    prev: VrLine | None = None

    def _flush() -> None:
        nonlocal cur, cur_bullet
        if cur.strip():
            blocks.append(f"- {cur.strip()}" if cur_bullet else cur.strip())
        cur = ""
        cur_bullet = False

    for ln in lines:
        if "RogueSans" in ln.font and ln.size >= subhead_min:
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
        starts_bold = ln.md.startswith(("**", "***")) and ("." in ln.text[:48] or ":" in ln.text[:48])
        if not cur:
            cur = ln.md
        elif starts_bold or (same_col and dy > 15.5):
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


def extract_vrc_pdf() -> list[dict]:
    doc = pymupdf.open(str(VRC_PDF))
    ref = "Voidrunner's Codex"
    opts: list[dict] = []

    # 1. Chapter 6 Feats (pp. 241-250, stop at "Combat Traditions")
    ft_st = _extract_stream(doc, 241, 250)
    # Truncate at "Combat Traditions"
    for i, ln in enumerate(ft_st):
        if "RogueSans" in ln.font and ln.size >= 24.0 and "combat traditions" in ln.text.lower():
            ft_st = ft_st[:i]
            break
    feat_starts = [(ln.text.strip(), i) for i, ln in enumerate(ft_st) if "RogueSansCond-Medium" in ln.font and 17.5 <= ln.size <= 21.0]
    for idx_i, (nm, s_i) in enumerate(feat_starts):
        e_i = feat_starts[idx_i + 1][1] if idx_i + 1 < len(feat_starts) else len(ft_st)
        bl = ft_st[s_i + 1 : e_i]
        if not bl:
            continue
        req = ""
        m_req = re.search(r"Prerequisite:\s*([^\n]+)", bl[0].text, re.I)
        if m_req:
            req = m_req.group(1).strip()
        md = _lines_to_md(bl)
        if len(md) >= 80:
            cat = "Synergy Feat" if ("levels in" in req.lower() or "feat" in req.lower()) else "Feat"
            opts.append(_make_option(nm, "feat", cat, md, ref, requirement=req))

    # 2. Chapter 2 Class Archetypes
    arch_ranges = [
        ("Psion", 82, 86),
        ("Psyknight", 95, 99),
        ("Scientist", 113, 119),
        ("Scout", 130, 137),
        ("Trooper", 146, 153),
    ]
    for cls_nm, p1, p2 in arch_ranges:
        st = _extract_stream(doc, p1, p2)
        # Start strictly AFTER "<Class> Archetypes" 30pt heading so base class features never leak in
        arch_hdr_i = next(
            (i for i, ln in enumerate(st) if "RogueSans" in ln.font and ln.size >= 24.0 and f"{cls_nm.lower()} archetypes" in ln.text.lower()),
            0,
        )
        st = st[arch_hdr_i + 1 :] if arch_hdr_i else st
        starts = [(ln.text.strip(), i) for i, ln in enumerate(st) if "RogueSansCond-Medium" in ln.font and 17.5 <= ln.size <= 21.0]
        for idx_i, (nm, s_i) in enumerate(starts):
            if nm.lower().startswith(("table:", "suggested ", f"{cls_nm.lower()} archetype")):
                continue
            e_i = starts[idx_i + 1][1] if idx_i + 1 < len(starts) else len(st)
            bl = st[s_i + 1 : e_i]
            md = f"**Class:** {cls_nm}\n\n" + _lines_to_md(bl)
            if len(md) >= 180:
                opts.append(_make_option(f"{nm} ({cls_nm})", "archetype", "Archetype", md, ref, requirement=cls_nm))

    return opts


def extract_asm(pdf_path: Path, ref: str) -> list[dict]:
    doc = pymupdf.open(str(pdf_path))
    st = _extract_stream(doc, 5, len(doc) - 1, top_y=18.0)
    opts: list[dict] = []

    # Locate all 24pt RogueSansCond entries (plus EthnocentricRg article breaks)
    stops: list[tuple[str, str, int]] = []
    for i, ln in enumerate(st):
        if "Ethnocentric" in ln.font and ln.size >= 20.0:
            stops.append(("__ART__", ln.text.strip(), i))
        elif "RogueSans" in ln.font and ln.size >= 22.0:
            stops.append(("H24", ln.text.strip(), i))

    for idx_i, (tag, nm, s_i) in enumerate(stops):
        if tag != "H24":
            continue
        e_i = stops[idx_i + 1][2] if idx_i + 1 < len(stops) else len(st)
        bl = st[s_i + 1 : e_i]

        # Match explicit "(Culture)", "(Background)", "(<Class> Archetype)"
        m_cult = re.match(r"^(.+?)\s*\(Culture\)$", nm, re.I)
        m_bg = re.match(r"^(.+?)\s*\(Background\)$", nm, re.I)
        m_arch = re.match(r"^(.+?)\s*\(([^)]+?)\s+Archetype\)$", nm, re.I)

        if m_cult:
            md = _lines_to_md(bl)
            if len(md) >= 100:
                opts.append(_make_option(m_cult.group(1).strip(), "culture", "Culture", md, ref))
        elif m_bg:
            md = _lines_to_md(bl)
            if len(md) >= 100:
                opts.append(_make_option(m_bg.group(1).strip(), "background", "Background", md, ref))
        elif m_arch:
            arch_nm = m_arch.group(1).strip()
            cls_nm = m_arch.group(2).strip()
            md = f"**Class:** {cls_nm}\n\n" + _lines_to_md(bl)
            if len(md) >= 150:
                opts.append(_make_option(f"{arch_nm} ({cls_nm})", "archetype", "Archetype", md, ref, requirement=cls_nm))
        elif nm.lower().endswith(" traits"):
            # Heritage block (e.g. "Felan Traits" + "Felan Gifts" + "Felan Paragon")
            h_name = re.sub(r"\s+traits$", "", nm, flags=re.I).strip()
            # Extend end across matching "<Name> Gifts" and "<Name> Paragon"
            h_end = e_i
            for j in range(idx_i + 1, len(stops)):
                t2, nm2, idx2 = stops[j]
                if t2 == "H24" and nm2.lower().startswith(h_name.lower()) and any(k in nm2.lower() for k in ("gift", "paragon")):
                    h_end = stops[j + 1][2] if j + 1 < len(stops) else len(st)
                else:
                    break
            md = _lines_to_md(st[s_i:h_end])
            if len(md) >= 180:
                opts.append(_make_option(h_name, "heritage", "Heritage", md, ref))

    return opts


def main() -> None:
    existing_path = REPO_ROOT / "data" / "voidrunner" / "character_options_vrc.json"
    existing_kind_names: set[tuple[str, str]] = set()
    if existing_path.is_file():
        for it in json.loads(existing_path.read_text(encoding="utf-8"))["items"]:
            feat = it.get("features") or {}
            knd = (feat.get("option_kind") or "").strip().lower() if isinstance(feat, dict) else ""
            existing_kind_names.add((it["name"].strip().lower(), knd))

    all_opts: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for batch in (
        extract_vrc_pdf(),
        extract_asm(ASM1_PDF, "Alpha Star Magazine #1"),
        extract_asm(ASM2_PDF, "Alpha Star Magazine #2"),
    ):
        for opt in batch:
            nk = (opt["name"].strip().lower(), opt["features"]["option_kind"].strip().lower())
            if nk in existing_kind_names or nk in seen:
                continue
            seen.add(nk)
            all_opts.append(opt)

    kind_order = {"heritage": 0, "culture": 1, "background": 2, "archetype": 3, "feat": 4, "feature": 5}
    all_opts.sort(key=lambda o: (kind_order.get(o["features"]["option_kind"], 9), o["features"]["option_category"].lower(), o["name"].lower()))

    out_path = REPO_ROOT / "data" / "voidrunner" / "character_options_vrc_pdf.json"
    out_path.write_text(
        json.dumps({"style": "Voidrunner", "kind": "abilities", "items": all_opts}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_path.relative_to(REPO_ROOT)}: {len(all_opts)} Voidrunner PDF options")


if __name__ == "__main__":
    main()
