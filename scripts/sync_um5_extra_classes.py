"""Extract Ultramodern5 REDUX 1.2 (Techie, Magus, Dark Magic options) & NeuroSpasta (Freediver, Births, Backgrounds, Archetypes).

Produces:
- data/um5/class_features_and_options_redux_ns.json
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[1]
REDUX_PDF = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Non-Fantasy\Ultramodern_redux\Ultramodern5-REDUX-Version-1.2.pdf")
NS_PDF = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Non-Fantasy\Ultramodern_redux\NeuroSpasta.pdf")

STYLE_UM5 = "Ultramodern 5e"
REF_REDUX = "UM5 REDUX 1.2"
REF_NS = "UM5 NeuroSpasta"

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
}


def _clean(s: str) -> str:
    for k, v in _LIGATURES.items():
        s = s.replace(k, v)
    # Fix split ligatures like "fi rst" or "fl y" produced by GillSansMT in REDUX 1.2
    s = re.sub(r"\b(fi|fl|ff|ffi|ffl)\s+([a-z])", r"\1\2", s)
    s = re.sub(r"([a-z])(fi|fl)\s+([a-z])", r"\1\2\3", s)
    return re.sub(r"[ \t]+", " ", s).strip()


def _title_case(raw: str) -> str:
    s = _clean(raw)
    if not s:
        return s
    minor = {"a", "an", "and", "as", "at", "but", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with"}
    acronyms = {"ia": "IA", "iaz": "IAZ", "cpf": "CPF", "i/o": "I/O", "i/t": "I/T", "mzp": "MZP", "ppa": "PPA", "unpk": "UNPK", "rc": "RC", "ap": "AP", "gia": "GIA", "vr": "VR"}
    words = s.split()
    out: list[str] = []
    for idx, w in enumerate(words):
        lw = w.lower()
        if lw in acronyms:
            out.append(acronyms[lw])
        elif "/" in w:
            parts = [acronyms.get(p.lower(), p.capitalize()) for p in w.split("/")]
            out.append("/".join(parts))
        elif "-" in w:
            parts = [acronyms.get(p.lower(), p.capitalize()) for p in w.split("-")]
            out.append("-".join(parts))
        elif idx > 0 and lw in minor:
            out.append(lw)
        else:
            out.append(w.capitalize())
    return " ".join(out)


def _extract_two_col_lines(doc: pymupdf.Document, p1: int, p2: int, *, drop_header_y: float = 55.0, drop_footer_y: float = 755.0) -> list[dict]:
    """Return ordered list of `{pg, x, y, fn, sz, text, bold, italic}` across pages `p1..p2` (1-indexed)."""
    out: list[dict] = []
    for pg in range(p1, p2 + 1):
        page = doc[pg - 1]
        mid_x = page.rect.width * 0.48
        left_lines: list[dict] = []
        right_lines: list[dict] = []
        for b in page.get_text("dict")["blocks"]:
            if b.get("type") != 0:
                continue
            for l in b["lines"]:
                x0, y0, x1, y1 = l["bbox"]
                if y0 < drop_header_y or y0 > drop_footer_y:
                    continue
                txt = _clean("".join(s["text"] for s in l["spans"]))
                if not txt or txt.isdigit():
                    continue
                fn = l["spans"][0]["font"]
                sz = round(max(s["size"] for s in l["spans"]), 1)
                bold = any("bold" in s["font"].lower() for s in l["spans"])
                italic = any("italic" in s["font"].lower() or "oblique" in s["font"].lower() for s in l["spans"])
                rec = {"pg": pg, "x": x0, "y": y0, "x1": x1, "fn": fn, "sz": sz, "text": txt, "bold": bold, "italic": italic}
                # Wide banner line across both columns goes into left before columns
                if x0 < mid_x and x1 > page.rect.width * 0.65 and sz >= 16.0:
                    left_lines.append(rec)
                elif x0 < mid_x:
                    left_lines.append(rec)
                else:
                    right_lines.append(rec)
        left_lines.sort(key=lambda r: (round(r["y"], 1), round(r["x"], 1)))
        right_lines.sort(key=lambda r: (round(r["y"], 1), round(r["x"], 1)))
        # Deduplicate drop-shadow headings (same text within 4pt y on same page)
        for col in (left_lines, right_lines):
            deduped: list[dict] = []
            for r in col:
                if deduped and deduped[-1]["text"].lower() == r["text"].lower() and abs(deduped[-1]["y"] - r["y"]) < 6.0 and abs(deduped[-1]["x"] - r["x"]) < 8.0:
                    continue
                deduped.append(r)
            out.extend(deduped)
    return out


def _lines_to_md(lines: list[dict], *, subheading_fn=None) -> str:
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
                paras.append(_join_wrapped(cur))
                cur = []
            paras.append(f"### {_title_case(txt)}")
            prev_y = None
            prev_pg = r["pg"]
            continue
        if txt.startswith(("•", "", "-", "–")):
            if cur:
                paras.append(_join_wrapped(cur))
                cur = []
            cur = ["- " + txt.lstrip("•-– ").strip()]
            prev_y = r["y"]
            prev_pg = r["pg"]
            continue
        # Paragraph break on vertical gap or bold lead-in ("Cost.", "Prerequisite.", etc.)
        gap = (r["pg"] == prev_pg and prev_y is not None and (r["y"] - prev_y) > 16.5)
        bold_lead = r["bold"] and "." in txt[:45] and not cur == []
        if gap or bold_lead:
            if cur:
                paras.append(_join_wrapped(cur))
                cur = []
        cur.append(txt)
        prev_y = r["y"]
        prev_pg = r["pg"]
    if cur:
        paras.append(_join_wrapped(cur))
    body = "\n\n".join(p for p in paras if p.strip())
    return re.sub(r"\n{3,}", "\n\n", body).strip()


def _join_wrapped(parts: list[str]) -> str:
    out = ""
    for p in parts:
        if not out:
            out = p
        elif out.endswith("-") and not out.endswith(" -") and p and p[0].islower():
            out = out[:-1] + p
        else:
            out = out + " " + p
    return re.sub(r"\s+", " ", out).strip()


def _make_option(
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


def _merge_consecutive_headings(lines: list[dict], is_hdr) -> list[tuple[bool, str, list[dict]]]:
    """Group consecutive heading lines (wrapped titles like 'Shiny' + 'red' + 'button') into one header."""
    events: list[tuple[bool, str, list[dict]]] = []
    i = 0
    while i < len(lines):
        if is_hdr(lines[i]):
            hdr_parts = [lines[i]["text"]]
            pg = lines[i]["pg"]
            y = lines[i]["y"]
            x = lines[i]["x"]
            j = i + 1
            while j < len(lines) and is_hdr(lines[j]) and lines[j]["pg"] == pg and abs(lines[j]["x"] - x) < 40 and 0 < (lines[j]["y"] - y) < 28:
                hdr_parts.append(lines[j]["text"])
                y = lines[j]["y"]
                j += 1
            events.append((True, " ".join(hdr_parts), lines[i:j]))
            i = j
        else:
            events.append((False, lines[i]["text"], [lines[i]]))
            i += 1
    return events


def extract_redux_extras() -> list[dict]:
    doc = pymupdf.open(str(REDUX_PDF))
    items: list[dict] = []

    # 1) TECHIE (pp. 104–106)
    t_lines = _extract_two_col_lines(doc, 104, 106, drop_header_y=45.0, drop_footer_y=755.0)
    # Filter out header/footer noise ("FIVE: CLASSES")
    t_lines = [r for r in t_lines if r["text"].upper() not in {"FIVE: CLASSES"} and not (r["fn"] == "PhageRough" and r["sz"] == 14.0)]
    t_events = _merge_consecutive_headings(t_lines, lambda r: r["fn"] == "PhageRough" and r["sz"] >= 16.5)

    # Known Techie heading fixes (REDUX 1.2 splits "Shiny red button" across drop/graphic)
    techie_sections: list[tuple[str, list[dict]]] = []
    cur_title: str | None = None
    cur_body: list[dict] = []
    for is_h, title, chunk in t_events:
        if is_h:
            if title.lower() == "multiclassing":
                break
            if cur_title is not None:
                techie_sections.append((cur_title, cur_body))
            norm = _title_case(title)
            if norm.lower() in {"shiny red", "shiny red button"}:
                norm = "Shiny Red Button"
            elif norm.lower() == "mcguy something":
                norm = "McGuy Something"
            cur_title = norm
            cur_body = []
        else:
            if cur_title is not None:
                cur_body.append(chunk[0])
    if cur_title is not None:
        techie_sections.append((cur_title, cur_body))

    # Merge "Button Functions" into "Shiny Red Button" so Techie has the full button options inline AND clean sections
    skip_techie = {"hit points", "proficiencies", "equipment", "archetype", "ability score improvement", "prerequisites"}
    merged_techie: list[tuple[str, list[dict]]] = []
    for title, body in techie_sections:
        if title.lower() == "button functions" and merged_techie and merged_techie[-1][0] == "Shiny Red Button":
            merged_techie[-1][1].extend(body)
        else:
            merged_techie.append((title, body))

    for title, body in merged_techie:
        if title.lower() in skip_techie:
            continue
        md = _lines_to_md(body, subheading_fn=lambda r: r["fn"] == "PhageRegular" and r["sz"] >= 13.5)
        if len(md) >= 35:
            items.append(_make_option(title, kind="feature", category="Class Feature", ref=REF_REDUX, body_md=md, requirement="Techie"))

    # 2) LADDER — OCCULTIST (p. 236)
    occ_lines = _extract_two_col_lines(doc, 236, 236, drop_header_y=45.0, drop_footer_y=755.0)
    occ_lines = [r for r in occ_lines if r["text"].upper() != "NINE: MAGIC" and not (r["fn"] == "PhageRough" and r["sz"] == 14.0)]
    start_idx = next((i for i, r in enumerate(occ_lines) if "occultist" in r["text"].lower() and r["fn"] == "PhageRough"), None)
    if start_idx is not None:
        occ_body = [r for r in occ_lines[start_idx + 1:] if not (r["fn"] == "PhageRough" and r["sz"] >= 20.0)]
        occ_md = _lines_to_md(occ_body, subheading_fn=lambda r: r["fn"] == "PhageRough" and r["sz"] >= 16.5)
        if len(occ_md) >= 60:
            items.append(_make_option("Occultist", kind="ladder", category="Supernatural Ladder", ref=REF_REDUX, body_md=occ_md))

    # 3) MAGUS CLASS FEATURES (p. 238)
    m_lines = _extract_two_col_lines(doc, 238, 238, drop_header_y=45.0, drop_footer_y=755.0)
    m_lines = [r for r in m_lines if r["text"].upper() != "NINE: MAGIC" and not (r["fn"] == "PhageRough" and r["sz"] == 14.0)]
    m_events = _merge_consecutive_headings(m_lines, lambda r: r["fn"] == "PhageRough" and r["sz"] >= 16.5)
    cur_title = None
    cur_body = []
    magus_sections: list[tuple[str, list[dict]]] = []
    for is_h, title, chunk in m_events:
        if is_h:
            if cur_title is not None:
                magus_sections.append((cur_title, cur_body))
            cur_title = _title_case(title)
            cur_body = []
        else:
            if cur_title is not None:
                cur_body.append(chunk[0])
    if cur_title is not None:
        magus_sections.append((cur_title, cur_body))
    for title, body in magus_sections:
        if title.lower() in {"archetype", "ability score improvement", "hit points", "proficiencies"}:
            continue
        md = _lines_to_md(body)
        if len(md) >= 35:
            items.append(_make_option(title, kind="feature", category="Class Feature", ref=REF_REDUX, body_md=md, requirement="Magus"))

    # 4) DARK MAGIC ARCHETYPES & FEATS (pp. 239–241)
    da_lines = _extract_two_col_lines(doc, 239, 241, drop_header_y=45.0, drop_footer_y=755.0)
    da_lines = [r for r in da_lines if r["text"].upper() != "NINE: MAGIC" and not (r["fn"] == "PhageRough" and r["sz"] == 14.0)]
    # Stop at "Spell list"
    stop_i = next((i for i, r in enumerate(da_lines) if r["fn"] == "PhageRough" and r["sz"] >= 20.0 and "spell list" in r["text"].lower()), len(da_lines))
    da_lines = da_lines[:stop_i]
    feats_i = next((i for i, r in enumerate(da_lines) if r["fn"] == "PhageRough" and r["sz"] >= 20.0 and r["text"].strip().lower() == "feats"), len(da_lines))

    # Archetypes slice (before Feats)
    arch_slice = [r for r in da_lines[:feats_i] if not (r["fn"] == "PhageRough" and r["sz"] >= 20.0)]
    arch_events = _merge_consecutive_headings(arch_slice, lambda r: r["fn"] == "PhageRough" and r["sz"] >= 16.5)
    cur_title = None
    cur_body = []
    for is_h, title, chunk in arch_events:
        if is_h:
            if cur_title is not None:
                md = _lines_to_md(cur_body, subheading_fn=lambda r: r["fn"] == "PhageRegular" and r["sz"] >= 13.5)
                if len(md) >= 60:
                    items.append(_make_option(cur_title, kind="archetype", category="Archetype", ref=REF_REDUX, body_md=md, requirement=""))
            cur_title = _title_case(title)
            cur_body = []
        else:
            if cur_title is not None:
                cur_body.append(chunk[0])
    if cur_title is not None:
        md = _lines_to_md(cur_body, subheading_fn=lambda r: r["fn"] == "PhageRegular" and r["sz"] >= 13.5)
        if len(md) >= 60:
            items.append(_make_option(cur_title, kind="archetype", category="Archetype", ref=REF_REDUX, body_md=md, requirement=""))

    # Feats slice (after Feats heading)
    if feats_i < len(da_lines):
        feat_slice = da_lines[feats_i + 1:]
        feat_events = _merge_consecutive_headings(feat_slice, lambda r: r["fn"] == "PhageRegular" and r["sz"] >= 13.5)
        cur_title = None
        cur_body = []
        for is_h, title, chunk in feat_events:
            if is_h:
                if cur_title is not None:
                    md = _lines_to_md(cur_body)
                    if len(md) >= 35 and cur_title.lower() not in {"come natu", "collective spells"}:
                        items.append(_make_option(cur_title, kind="feat", category="Feat", ref=REF_REDUX, body_md=md))
                norm_t = _title_case(title)
                if norm_t.lower() in {"natu", "come natu", "comes naturally"}:
                    norm_t = "Comes Naturally"
                cur_title = norm_t
                cur_body = []
            else:
                if cur_title is not None:
                    cur_body.append(chunk[0])
        if cur_title is not None:
            md = _lines_to_md(cur_body)
            if len(md) >= 35 and cur_title.lower() not in {"come natu", "collective spells"}:
                items.append(_make_option(cur_title, kind="feat", category="Feat", ref=REF_REDUX, body_md=md))

    return items


def extract_neurospasta() -> list[dict]:
    doc = pymupdf.open(str(NS_PDF))
    items: list[dict] = []

    # 1) Births / Origins (pp. 20–28): Nugenic, Prosthetic, True-Born, Virtuant
    b_lines = _extract_two_col_lines(doc, 20, 28, drop_header_y=35.0, drop_footer_y=760.0)
    b_events = _merge_consecutive_headings(b_lines, lambda r: r["fn"] == "RexliaFree-Regular" and r["sz"] >= 19.5)
    cur_title: str | None = None
    cur_body: list[dict] = []
    for is_h, title, chunk in b_events:
        if is_h:
            if cur_title is not None:
                md = _lines_to_md(cur_body, subheading_fn=lambda r: r["fn"] == "RexliaFree-Regular" and r["sz"] >= 15.5)
                if len(md) >= 80:
                    items.append(_make_option(cur_title, kind="heritage", category="Birth", ref=REF_NS, body_md=md))
            cur_title = _title_case(title)
            cur_body = []
        else:
            if cur_title is not None:
                cur_body.append(chunk[0])
    if cur_title is not None:
        md = _lines_to_md(cur_body, subheading_fn=lambda r: r["fn"] == "RexliaFree-Regular" and r["sz"] >= 15.5)
        if len(md) >= 80:
            items.append(_make_option(cur_title, kind="heritage", category="Birth", ref=REF_NS, body_md=md))

    # 2) Backgrounds (pp. 29–32)
    bg_lines = _extract_two_col_lines(doc, 29, 32, drop_header_y=35.0, drop_footer_y=760.0)
    bg_lines = [r for r in bg_lines if not (r["fn"] == "RexliaFree-Regular" and r["sz"] >= 22.0)]
    bg_events = _merge_consecutive_headings(bg_lines, lambda r: r["fn"] == "RexliaFree-Regular" and r["sz"] >= 15.5)
    # Note: Criminal Syndicate & Expatriate sit adjacent without body text between them in NeuroSpasta p.29 if table/box split;
    # keep max_dy tight for backgrounds by splitting known consecutive pair if merged.
    cur_title = None
    cur_body = []
    for is_h, title, chunk in bg_events:
        if is_h:
            if cur_title is not None:
                md = _lines_to_md(cur_body)
                if len(md) >= 50:
                    items.append(_make_option(cur_title, kind="background", category="Background", ref=REF_NS, body_md=md))
            cur_title = _title_case(title)
            cur_body = []
        else:
            if cur_title is not None:
                cur_body.append(chunk[0])
    if cur_title is not None:
        md = _lines_to_md(cur_body)
        if len(md) >= 50:
            items.append(_make_option(cur_title, kind="background", category="Background", ref=REF_NS, body_md=md))

    # 3) Freediver Class Features & Diving Knacks (pp. 34–37)
    f_lines = _extract_two_col_lines(doc, 34, 37, drop_header_y=35.0, drop_footer_y=760.0)
    # Stop at the 20pt "DIVE TALENTS" chapter heading on p.37
    stop_i = next((i for i, r in enumerate(f_lines) if r["pg"] == 37 and r["fn"] == "RexliaFree-Regular" and r["sz"] >= 19.5 and "dive talents" in r["text"].lower()), len(f_lines))
    f_lines = f_lines[:stop_i]
    # Remove the 20pt "CLASS FEATURES" heading on p.34
    f_lines = [r for r in f_lines if not (r["fn"] == "RexliaFree-Regular" and r["sz"] >= 19.5)]
    f_events = _merge_consecutive_headings(f_lines, lambda r: r["fn"] == "RexliaFree-Regular" and r["sz"] >= 15.5)
    skip_fd = {"hit points", "proficiencies", "equipment", "archetype", "ability score improvement"}
    cur_title = None
    cur_body = []
    fd_sections: list[tuple[str, list[dict]]] = []
    for is_h, title, chunk in f_events:
        if is_h:
            if cur_title is not None:
                fd_sections.append((cur_title, cur_body))
            cur_title = _title_case(title)
            cur_body = []
        else:
            if cur_title is not None:
                cur_body.append(chunk[0])
    if cur_title is not None:
        fd_sections.append((cur_title, cur_body))

    for title, body in fd_sections:
        if title.lower() in skip_fd:
            continue
        if title.lower() == "diving knack":
            # Split out individual named Diving Knacks (12pt RexliaFree-Regular) AND keep main Diving Knack intro
            knack_events = _merge_consecutive_headings(
                body,
                lambda r: r["fn"] == "RexliaFree-Regular" and 11.8 <= r["sz"] <= 12.5 and r["text"].lower() != "freediver",
            )
            intro_lines: list[dict] = []
            k_title: str | None = None
            k_body: list[dict] = []
            for is_kh, kt, kchunk in knack_events:
                if is_kh:
                    if k_title is not None:
                        kmd = _lines_to_md(k_body)
                        if len(kmd) >= 30:
                            items.append(_make_option(f"{_title_case(k_title)} (Diving Knack)", kind="feature", category="Class Feature", ref=REF_NS, body_md=kmd, requirement="Freediver"))
                    k_title = kt
                    k_body = []
                else:
                    if k_title is None:
                        intro_lines.append(kchunk[0])
                    else:
                        k_body.append(kchunk[0])
            if k_title is not None:
                kmd = _lines_to_md(k_body)
                if len(kmd) >= 30:
                    items.append(_make_option(f"{_title_case(k_title)} (Diving Knack)", kind="feature", category="Class Feature", ref=REF_NS, body_md=kmd, requirement="Freediver"))
            intro_md = _lines_to_md(intro_lines)
            if len(intro_md) >= 35:
                items.append(_make_option("Diving Knack", kind="feature", category="Class Feature", ref=REF_NS, body_md=intro_md, requirement="Freediver"))
        else:
            md = _lines_to_md(body)
            if len(md) >= 35:
                items.append(_make_option(title, kind="feature", category="Class Feature", ref=REF_NS, body_md=md, requirement="Freediver"))

    # 4) NeuroSpasta Archetypes (pp. 55–58): class-agnostic UM5 archetypes
    a_lines = _extract_two_col_lines(doc, 55, 58, drop_header_y=35.0, drop_footer_y=760.0)
    a_lines = [r for r in a_lines if not (r["fn"] == "RexliaFree-Regular" and r["sz"] >= 23.0)]
    a_events = _merge_consecutive_headings(a_lines, lambda r: r["fn"] == "RexliaFree-Regular" and r["sz"] >= 19.5)
    cur_title = None
    cur_body = []
    for is_h, title, chunk in a_events:
        if is_h:
            if cur_title is not None:
                md = _lines_to_md(cur_body, subheading_fn=lambda r: r["fn"] == "RexliaFree-Regular" and r["sz"] >= 15.5)
                if len(md) >= 60:
                    items.append(_make_option(cur_title, kind="archetype", category="Archetype", ref=REF_NS, body_md=md, requirement=""))
            cur_title = _title_case(title)
            cur_body = []
        else:
            if cur_title is not None:
                cur_body.append(chunk[0])
    if cur_title is not None:
        md = _lines_to_md(cur_body, subheading_fn=lambda r: r["fn"] == "RexliaFree-Regular" and r["sz"] >= 15.5)
        if len(md) >= 60:
            items.append(_make_option(cur_title, kind="archetype", category="Archetype", ref=REF_NS, body_md=md, requirement=""))

    return items


def main() -> None:
    out_path = REPO_ROOT / "data" / "um5" / "class_features_and_options_redux_ns.json"
    existing: set[tuple[str, str]] = set()
    for f in out_path.parent.glob("*.json"):
        if f.name == out_path.name:
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("kind") == "abilities":
            for it in d.get("items", []):
                existing.add((it["name"].strip().lower(), (it.get("reference") or "").strip().lower()))

    raw = extract_redux_extras() + extract_neurospasta()
    seen: set[tuple[str, str]] = set()
    out: list[dict] = []
    for it in raw:
        k = (it["name"].strip().lower(), (it.get("reference") or "").strip().lower())
        if k in seen or k in existing:
            continue
        seen.add(k)
        out.append(it)

    kind_order = {"heritage": 0, "background": 1, "ladder": 2, "archetype": 3, "feat": 4, "feature": 5}
    out.sort(key=lambda o: (kind_order.get(o["features"]["option_kind"], 9), o["features"]["requirement"].lower(), o["name"].lower()))
    out_path.write_text(
        json.dumps({"style": STYLE_UM5, "kind": "abilities", "items": out}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_path.relative_to(REPO_ROOT)}: {len(out)} entries")
    from collections import Counter
    print("  By kind:", dict(Counter(o["features"]["option_kind"] for o in out)))
    print("  Features by req:", dict(Counter(o["features"]["requirement"] for o in out if o["features"]["option_kind"] == "feature")))


if __name__ == "__main__":
    main()
