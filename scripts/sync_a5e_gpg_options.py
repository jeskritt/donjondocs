"""Extract Level Up: A5e Character Options from Gate Pass Gazette Annuals 2022–2025 PDFs.

Deduplicates against data/a5e/character_options_foundry.json so GPG entries already
covered by Foundry packs are never duplicated.

Produces:
- data/a5e/character_options_gpg.json (Feats, Synergy Feats, Heritages, Cultures, Backgrounds, Archetypes)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[1]
GPG_DIR = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up\Gate Pass Gazette")

GPG_BOOKS: list[tuple[str, Path]] = [
    ("GPG Annual 2022", GPG_DIR / "GPG_Annual_2022_bookmarked.pdf"),
    ("GPG Annual 2023", GPG_DIR / "GPG_Annual2023.pdf"),
    ("GPG Annual 2024", GPG_DIR / "GPG_Annual2024_Digital.pdf"),
    ("GPG Annual 2025", GPG_DIR / "Level_Up_Gate_Pass_Gazette_Annual_2025_(A5E).pdf"),
]

# Known A5e class names (for matching "Name (Class)" archetype headings)
A5E_CLASSES = {
    "adept", "artificer", "bard", "berserker", "cleric", "druid", "elementalist",
    "esper", "fighter", "herald", "marshal", "ranger", "rogue", "savant",
    "scholar", "sorcerer", "trooper", "warlock", "wielder", "witch", "wizard",
    "scout", "scientist", "psion", "psyknight", "bloodblade", "dirgesinger",
    "knight", "medic", "pugilist", "strategist",
}


@dataclass
class GpgLine:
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
        if prefix in {"one-", "two-", "half-", "non-", "self-", "long-", "short-", "high-", "low-", "well-", "full-", "multi-", "anti-", "pre-", "post-", "sub-", "super-", "re-", "co-", "in-", "out-", "off-", "over-", "under-", "spell-", "hit-", "hand-", "bonus-", "free-", "action-", "weapon-", "light-", "medium-", "heavy-", "first-", "second-", "third-", "1st-", "2nd-", "3rd-", "genie-", "star-", "thump-", "silver-"} or re.fullmatch(r"\d+-", prefix):
            return prev + nxt
        return prev[:-1] + nxt
    return f"{prev} {nxt}"


def _extract_stream(doc: pymupdf.Document, start_pg: int, end_pg: int) -> list[GpgLine]:
    out: list[GpgLine] = []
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
                if not plain:
                    continue
                # Skip page header/footer noise
                if re.match(r"^(Gate Pass Gazette|Issue \d+|Annual 202\d)$", plain, re.I) or plain.isdigit():
                    continue
                if pending_drop:
                    plain = pending_drop + plain
                    md = pending_drop + md
                    pending_drop = ""
                out.append(GpgLine(pg, col, min_y, plain, md, p_font, p_size, is_bullet))

    # Merge wrapped RogueSansCond headings
    merged: list[GpgLine] = []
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


def _lines_to_md(lines: list[GpgLine]) -> str:
    blocks: list[str] = []
    cur = ""
    cur_bullet = False
    prev: GpgLine | None = None

    def _flush() -> None:
        nonlocal cur, cur_bullet
        if cur.strip():
            blocks.append(f"- {cur.strip()}" if cur_bullet else cur.strip())
        cur = ""
        cur_bullet = False

    for ln in lines:
        if "RogueSans" in ln.font and ln.size >= 13.0:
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


def _extract_article_options(doc: pymupdf.Document, ref: str, title: str, p1: int, p2: int) -> list[dict]:
    tl = title.lower()
    st = _extract_stream(doc, p1, p2)
    out: list[dict] = []

    # 1. Feat / Synergy Feat articles (word boundary so "Class Features" doesn't match "feat"!)
    if re.search(r"\bfeats?\b", tl):
        is_synergy_art = "synergy" in tl
        # Identify feat start indices (RogueSansCond >= 16pt)
        skip_titles = {
            "feats", "synergy feats", "new feats", "combat tradition", "maneuvers",
            "scrap crafter", "scrap crafter (artificer)", "bonus proficiencies",
        }
        starts: list[tuple[str, int]] = []
        for i, ln in enumerate(st):
            if "RogueSans" in ln.font and ln.size >= 16.0:
                lt = ln.text.strip()
                if lt.lower() in skip_titles or lt.lower().startswith("table:") or "tradition" in lt.lower():
                    starts.append(("__SKIP__", i))
                    continue
                # Stop if we hit a combat maneuver section (1st degree / 2nd degree)
                if re.search(r"\b(1st|2nd|3rd|4th|5th)\s+degree\b", lt, re.I):
                    starts.append(("__STOP__", i))
                    continue
                # Check if it's an archetype inside a mixed article (e.g. "Scrap Crafter (Artificer)")
                m_arch = re.match(r"^(.+?)\s*\(([^)]+)\)$", lt)
                if m_arch and m_arch.group(2).strip().lower() in A5E_CLASSES:
                    starts.append(("__ARCH__" + lt, i))
                    continue
                starts.append((lt, i))

        for idx_i, (nm, s_i) in enumerate(starts):
            if nm == "__STOP__":
                break
            if nm == "__SKIP__":
                continue
            e_i = starts[idx_i + 1][1] if idx_i + 1 < len(starts) else len(st)
            bl = st[s_i + 1 : e_i]
            if not bl:
                continue
            if nm.startswith("__ARCH__"):
                arch_nm = nm[len("__ARCH__"):]
                m_a = re.match(r"^(.+?)\s*\(([^)]+)\)$", arch_nm)
                cls_nm = m_a.group(2).strip() if m_a else ""
                md = _lines_to_md(bl)
                if len(md) >= 120:
                    out.append(_make_option(arch_nm, "archetype", "Archetype", md, ref, requirement=cls_nm))
                continue
            # Check if this heading is actually a feat (mentions Prerequisite or "You gain" / "benefits" / feat text)
            head_txt = " ".join(x.text for x in bl[:4])
            m_req = re.search(r"Prerequisite:\s*([^\n]+)", bl[0].text if bl else "", re.I)
            if not m_req and len(bl) > 1:
                m_req = re.search(r"Prerequisite:\s*([^\n]+)", bl[1].text, re.I)
            req = m_req.group(1).strip() if m_req else ""
            md = _lines_to_md(bl)
            if len(md) < 80:
                continue
            # Skip non-feat prose headings (intro/sidebar headers without feat rules)
            if not req and not any(k in head_txt.lower() for k in ("you gain", "benefit", "when you", "you can", "your ", "as an action", "as a bonus action", "as a reaction")):
                continue
            cat = "Synergy Feat" if (is_synergy_art or "levels in" in req.lower() or "feat" in req.lower()) else "Feat"
            out.append(_make_option(nm, "feat", cat, md, ref, requirement=req))
        return out

    # 2. Optional Class Feature articles (e.g. Fighter / Rogue / Ranger / Savant / Druid Class Features)
    if "class features" in tl or "class options" in tl:
        cls_req = ""
        for cls in A5E_CLASSES:
            if re.search(rf"\b{cls}\b", tl):
                cls_req = cls.title()
                break
        starts = [(ln.text.strip(), i) for i, ln in enumerate(st) if "RogueSans" in ln.font and ln.size >= 17.5]
        for idx_i, (nm, s_i) in enumerate(starts):
            if nm.lower().startswith(("table:", "sidebar:", "gpg annual", "index", "optional ", "new ")):
                continue
            e_i = starts[idx_i + 1][1] if idx_i + 1 < len(starts) else len(st)
            bl = st[s_i + 1 : e_i]
            md = _lines_to_md(bl)
            if len(md) >= 120 and any(k in md.lower()[:350] for k in ("level", "you gain", "you can", "prerequisite", "replaces", "when you")):
                out.append(_make_option(nm, "feature", "Class Feature", md, ref, requirement=cls_req))
        return out

    # 3. Archetype articles: RogueSansCond >= 21pt headings matching "Name (Class)" or archetype titles
    if "archetype" in tl or "prestige" in tl:
        starts = []
        for i, ln in enumerate(st):
            if "RogueSans" in ln.font and ln.size >= 21.0:
                starts.append((ln.text.strip(), i))
        for idx_i, (nm, s_i) in enumerate(starts):
            e_i = starts[idx_i + 1][1] if idx_i + 1 < len(starts) else len(st)
            bl = st[s_i + 1 : e_i]
            md = _lines_to_md(bl)
            if len(md) < 250:
                continue
            nl = nm.lower()
            if nl.startswith(("table:", "sidebar:", "archetype", "prestige", "playing ", "suggested ", "variants", "gpg annual", "assembling ", "day ", "exploration ", "index")):
                continue
            req = ""
            m_cls = re.match(r"^(.+?)\s*\(([^)]+)\)$", nm)
            if m_cls:
                if m_cls.group(2).strip().lower() not in A5E_CLASSES:
                    continue
                req = m_cls.group(2).strip()
            else:
                # Must either infer class from article title or be a Prestige Class with level features
                for cls in A5E_CLASSES:
                    if re.search(rf"\b{cls}\b", tl):
                        req = cls.title()
                        nm = f"{nm} ({req})"
                        break
                if not req and "prestige" not in tl:
                    continue
                if "prestige" in tl and "1st level" not in md.lower() and "prerequisite" not in md.lower():
                    continue
            # Require actual archetype/class level progression text
            if not any(k in md.lower() for k in ("3rd level", "2nd level", "1st level", "6th level", "7th level", "archetype")):
                continue
            cat = "Prestige Class" if "prestige" in tl else "Archetype"
            out.append(_make_option(nm, "archetype", cat, md, ref, requirement=req))
        return out

    # 3. Heritage / Culture / Background / Origins articles
    if any(k in tl for k in ("heritage", "culture", "background", "origin", "birdfolk")):
        # Detect top-level RogueSansCond >= 21pt blocks
        starts = [(ln.text.strip(), i) for i, ln in enumerate(st) if "RogueSans" in ln.font and ln.size >= 21.0]
        # Special case: single-heritage spotlight article with "<Name> Traits", "<Name> Gifts", "<Name> Paragon"
        trait_hdr = next((nm for nm, _ in starts if nm.lower().endswith(" traits")), None)
        if trait_hdr:
            h_name = re.sub(r"\s+traits$", "", trait_hdr, flags=re.I).strip()
            h_start = next(i for nm, i in starts if nm == trait_hdr)
            # Collect everything from Traits through Gifts & Paragon until a Culture or Background or Archetype starts
            h_end = len(st)
            for nm, idx in starts:
                if idx > h_start and not nm.lower().startswith(h_name.lower()) and not any(w in nm.lower() for w in ("trait", "gift", "paragon", "suggested culture")):
                    h_end = idx
                    break
            md = _lines_to_md(st[h_start:h_end])
            if len(md) >= 180 and h_name:
                out.append(_make_option(h_name, "heritage", "Heritage", md, ref))

        # Also extract any explicitly tagged or clearly structured Cultures / Backgrounds / Heritages in the article
        for idx_i, (nm, s_i) in enumerate(starts):
            nl = nm.lower()
            if any(nl.endswith(suf) for suf in (" traits", " gifts", " paragon", " culture", " names", " suggested cultures")) and trait_hdr and nl.startswith(trait_hdr.lower().split()[0]):
                continue
            e_i = starts[idx_i + 1][1] if idx_i + 1 < len(starts) else len(st)
            bl = st[s_i + 1 : e_i]
            md = _lines_to_md(bl)
            if len(md) < 160:
                continue
            low_md = md.lower()
            if "(culture)" in nl or "characters raised in" in low_md[:350] or ("culture" in tl and ("languages." in low_md or "skill proficiencies" in low_md) and "ability score increase" not in low_md[:350]):
                clean_nm = re.sub(r"\s*\(culture\)\s*$", "", nm, flags=re.I).strip()
                out.append(_make_option(clean_nm, "culture", "Culture", md, ref))
            elif "(background)" in nl or ("ability score increase" in low_md[:400] and ("equipment" in low_md or "memento" in low_md or "connection" in low_md)):
                clean_nm = re.sub(r"\s*\(background\)\s*$", "", nm, flags=re.I).strip()
                out.append(_make_option(clean_nm, "background", "Background", md, ref))
            elif "(heritage)" in nl or ("age." in low_md[:400] and "size." in low_md[:500] and "speed." in low_md[:600]):
                clean_nm = re.sub(r"\s*\(heritage\)\s*$", "", nm, flags=re.I).strip()
                out.append(_make_option(clean_nm, "heritage", "Heritage", md, ref))
            elif re.match(r"^(.+?)\s*\(([^)]+)\)$", nm):
                m_c = re.match(r"^(.+?)\s*\(([^)]+)\)$", nm)
                if m_c and m_c.group(2).strip().lower() in A5E_CLASSES:
                    out.append(_make_option(nm, "archetype", "Archetype", md, ref, requirement=m_c.group(2).strip()))

    return out


def main() -> None:
    # Load existing Foundry A5e options to deduplicate cleanly
    foundry_path = REPO_ROOT / "data" / "a5e" / "character_options_foundry.json"
    existing_names: set[str] = set()
    if foundry_path.is_file():
        for it in json.loads(foundry_path.read_text(encoding="utf-8"))["items"]:
            existing_names.add(it["name"].strip().lower())

    kws = ("feat", "synergy", "heritage", "culture", "background", "origin", "archetype", "prestige", "birdfolk", "class features", "class options")
    all_opts: list[dict] = []
    seen_gpg: set[str] = set()

    for ref, pdf_path in GPG_BOOKS:
        if not pdf_path.is_file():
            print(f"  [SKIP] Missing {pdf_path}")
            continue
        doc = pymupdf.open(str(pdf_path))
        toc = doc.get_toc()
        book_cnt = 0
        for i, (lvl, title, pg) in enumerate(toc):
            if lvl != 2:
                continue
            t = _clean(title)
            if not any(k in t.lower() for k in kws):
                continue
            # Find end page (next TOC entry at lvl <= 2)
            end_pg = len(doc)
            for j in range(i + 1, len(toc)):
                if toc[j][0] <= 2 and toc[j][2] >= pg:
                    end_pg = toc[j][2]
                    break
            extracted = _extract_article_options(doc, ref, t, pg, end_pg)
            for opt in extracted:
                nk = opt["name"].strip().lower()
                if nk in existing_names or nk in seen_gpg:
                    continue
                seen_gpg.add(nk)
                all_opts.append(opt)
                book_cnt += 1
        print(f"  {ref}: +{book_cnt} unique options")

    kind_order = {"heritage": 0, "culture": 1, "background": 2, "archetype": 3, "feat": 4, "feature": 5}
    all_opts.sort(key=lambda o: (kind_order.get(o["features"]["option_kind"], 9), o["features"]["option_category"].lower(), o["name"].lower()))

    out_path = REPO_ROOT / "data" / "a5e" / "character_options_gpg.json"
    out_path.write_text(
        json.dumps({"style": "Level Up: Advanced 5e", "kind": "abilities", "items": all_opts}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_path.relative_to(REPO_ROOT)}: {len(all_opts)} GPG options")


if __name__ == "__main__":
    main()
