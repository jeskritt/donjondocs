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
    "adept", "artificer", "bard", "berserker", "champion", "cleric", "druid",
    "elementalist", "esper", "fighter", "gunslinger", "herald", "marshal",
    "pactweaver", "ranger", "rogue", "savant", "scholar", "sentinel", "sorcerer",
    "trooper", "warcaster", "warlock", "wielder", "witch", "wizard", "scout",
    "scientist", "psion", "psyknight", "bloodblade", "dirgesinger", "knight",
    "medic", "pugilist", "strategist",
}

# Plural/title aliases -> canonical class name for single-class GPG archetype articles
_TITLE_CLASS_HINTS: list[tuple[str, str]] = [
    (r"\brangers?\b", "Ranger"),
    (r"\bheralds?\b", "Herald"),
    (r"\bclerics?\b", "Cleric"),
    (r"\bwarlocks?\b", "Warlock"),
    (r"\bdr(?:uid|uids)\b", "Druid"),
    (r"\bartificers?\b", "Artificer"),
    (r"\bbards?\b", "Bard"),
    (r"\bsorcerers?\b", "Sorcerer"),
    (r"\bwizards?\b", "Wizard"),
    (r"\bsavants?\b", "Savant"),
    (r"\bmarshals?\b", "Marshal"),
    (r"\bfighters?\b", "Fighter"),
    (r"\brogues?\b", "Rogue"),
    (r"\badepts?\b", "Adept"),
    (r"\bberserkers?\b", "Berserker"),
]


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


def _infer_class_from_title(tl: str) -> str:
    for pat, cls_nm in _TITLE_CLASS_HINTS:
        if re.search(pat, tl, re.I):
            return cls_nm
    return ""


def _parse_arch_heading(nm: str) -> tuple[str, str, str] | None:
    """Parse `<Name> (<Class>)`, `<Name> (<Class> Patron/Archetype)`, or `<Name> (Prestige Class)`.

    Returns `(clean_name, category, requirement)` or `None`.
    """
    m = re.match(r"^(.+?)\s*\(([^)]+)\)$", nm.strip())
    if m:
        base = m.group(1).strip()
        inner = m.group(2).strip()
        inner_l = inner.lower()
        if "prestige" in inner_l:
            return (base, "Prestige Class", "")
        inner_cls = re.sub(r"\s+(?:archetype|patron|subclass)$", "", inner_l).strip()
        if inner_cls in A5E_CLASSES:
            cls_nm = inner_cls.title()
            return (f"{base} ({cls_nm})", "Archetype", cls_nm)
    # Handle `<Name> Warlock` style (e.g. `Pactbreaker Warlock`)
    m2 = re.match(r"^(.+?)\s+(Warlock|Ranger|Cleric|Herald|Fighter|Wizard|Druid|Rogue|Bard|Sorcerer|Marshal|Adept|Berserker|Artificer|Savant)$", nm.strip(), re.I)
    if m2 and len(m2.group(1).strip()) >= 3:
        base = m2.group(1).strip()
        cls_nm = m2.group(2).strip().title()
        return (f"{base} ({cls_nm})", "Archetype", cls_nm)
    return None


def _extract_article_options(doc: pymupdf.Document, ref: str, title: str, p1: int, p2: int) -> list[dict]:
    tl = title.lower()
    # Skip GPG #0 Artificer & Constructed Heritage (already extracted from Foundry & GPG #0 extra-classes)
    if ref == "GPG Annual 2022" and tl in {"artificer", "constructed heritage", "jabberwock"}:
        return []
    # Skip pure non-option article types (monsters, adventures, spells, combat traditions without feats/options, gear)
    if any(k in tl for k in ("cultural gear", "magic items", "exploration challenges", "year of celebration", "villain spotlight", "curious creatures", "tome of tables", "combat arenas", "house faeries", "peculiar plants", "monster", "behemoth", "poltergeist", "fellspire", "mechanoskulls", "blastfire", "wailrus")):
        if not any(k in tl for k in ("feat", "heritage", "culture", "background", "origin", "archetype", "prestige")):
            return []

    st = _extract_stream(doc, p1, p2)
    if not st:
        return []
    out: list[dict] = []

    # 1. Feat / Synergy Feat articles (word boundary so "Class Features" doesn't match "feat"!)
    if re.search(r"\bfeats?\b", tl):
        is_synergy_art = "synergy" in tl
        skip_titles = {
            "feats", "synergy feats", "new feats", "combat tradition", "maneuvers",
            "scrap crafter", "scrap crafter (artificer)", "bonus proficiencies",
            "pankration synergy feat chain",
        }
        starts: list[tuple[str, int]] = []
        for i, ln in enumerate(st):
            if "RogueSans" in ln.font and ln.size >= 16.0:
                lt = ln.text.strip()
                if lt.lower() in skip_titles or lt.lower().startswith("table:") or "tradition" in lt.lower():
                    starts.append(("__SKIP__", i))
                    continue
                if re.search(r"\b(1st|2nd|3rd|4th|5th)\s+degree\b", lt, re.I):
                    starts.append(("__STOP__", i))
                    continue
                parsed_arch = _parse_arch_heading(lt)
                if parsed_arch is not None:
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
                arch_raw = nm[len("__ARCH__"):]
                parsed = _parse_arch_heading(arch_raw)
                md = _lines_to_md(bl)
                if parsed and len(md) >= 120:
                    out.append(_make_option(parsed[0], "archetype", parsed[1], md, ref, requirement=parsed[2]))
                continue
            head_txt = " ".join(x.text for x in bl[:4])
            m_req = re.search(r"Prerequisite:\s*([^\n]+)", bl[0].text if bl else "", re.I)
            if not m_req and len(bl) > 1:
                m_req = re.search(r"Prerequisite:\s*([^\n]+)", bl[1].text, re.I)
            req = m_req.group(1).strip() if m_req else ""
            md = _lines_to_md(bl)
            if len(md) < 80:
                continue
            if not req and not any(k in head_txt.lower() for k in ("you gain", "benefit", "when you", "you can", "your ", "as an action", "as a bonus action", "as a reaction")):
                continue
            cat = "Synergy Feat" if (is_synergy_art or "levels in" in req.lower() or "feat" in req.lower()) else "Feat"
            out.append(_make_option(nm, "feat", cat, md, ref, requirement=req))
        return out

    # 2. Optional Class Feature articles (incl. Extra Witchy, Aspects of Divinity, Minor Magics for Martials)
    if any(k in tl for k in ("class features", "class options", "extra witchy", "aspects of divinity", "minor magics for martials")):
        cls_req = _infer_class_from_title(tl)
        if "extra witchy" in tl:
            cls_req = "Warlock"
        elif "aspects of divinity" in tl:
            cls_req = "Cleric"
        # Special case: Extra Witchy has 24pt section headers ("New Warlock Pacts", "New Invocations") + 18pt entries
        if "extra witchy" in tl:
            in_inv = False
            starts = [(ln.text.strip(), i, ln.size) for i, ln in enumerate(st) if "RogueSans" in ln.font and ln.size >= 17.0]
            for idx_i, (nm, s_i, sz) in enumerate(starts):
                nl = nm.lower()
                if sz >= 22.0:
                    if "invocation" in nl:
                        in_inv = True
                    continue
                e_i = starts[idx_i + 1][1] if idx_i + 1 < len(starts) else len(st)
                md = _lines_to_md(st[s_i + 1 : e_i])
                if len(md) >= 80:
                    cat = "Eldritch Invocation" if in_inv else "Class Feature"
                    out.append(_make_option(nm, "feature", cat, f"**Class:** Warlock\n\n{md}", ref, requirement="Warlock"))
            return out
        # Special case: Aspects of Divinity has 24pt "Channel Divinity: ..." features (stop at "New Monster")
        if "aspects of divinity" in tl:
            starts = [(ln.text.strip(), i) for i, ln in enumerate(st) if "RogueSans" in ln.font and ln.size >= 22.0]
            for idx_i, (nm, s_i) in enumerate(starts):
                if nm.lower().startswith("new monster"):
                    break
                e_i = starts[idx_i + 1][1] if idx_i + 1 < len(starts) else len(st)
                md = _lines_to_md(st[s_i + 1 : e_i])
                if len(md) >= 120:
                    out.append(_make_option(nm, "feature", "Class Feature", f"**Class:** Cleric\n\n{md}", ref, requirement="Cleric"))
            return out
        starts = [(ln.text.strip(), i) for i, ln in enumerate(st) if "RogueSans" in ln.font and ln.size >= 17.5]
        for idx_i, (nm, s_i) in enumerate(starts):
            if nm.lower().startswith(("table:", "sidebar:", "gpg annual", "index", "optional ", "new ", "minor magics")):
                continue
            e_i = starts[idx_i + 1][1] if idx_i + 1 < len(starts) else len(st)
            bl = st[s_i + 1 : e_i]
            md = _lines_to_md(bl)
            if len(md) >= 100 and any(k in md.lower()[:350] for k in ("level", "you gain", "you can", "prerequisite", "replaces", "when you", "exertion", "as an action", "as a bonus action")):
                out.append(_make_option(nm, "feature", "Class Feature", md, ref, requirement=cls_req))
        return out

    # 3. General content-based scan across ALL remaining articles:
    # Detect top-level RogueSansCond >= 21pt blocks (Heritages, Cultures, Backgrounds, Archetypes, Prestige Classes)
    starts = [(ln.text.strip(), i) for i, ln in enumerate(st) if "RogueSans" in ln.font and ln.size >= 21.0]
    if not starts:
        return out

    # 3a. Single-heritage spotlight block: "<Name> Traits" (+ Gifts + Paragon)
    # Handle multiple heritages in one article too (e.g. "Galeoni Traits" + "Pode Traits")
    consumed_indices: set[int] = set()
    for idx_i, (nm, s_i) in enumerate(starts):
        if nm.lower().endswith(" traits") and not nm.lower().startswith("variants:"):
            h_name = re.sub(r"\s+traits$", "", nm, flags=re.I).strip()
            # Normalize plural ("Pantherans" -> "Pantheran") if preceded by singular "(Heritage)" heading
            if idx_i > 0 and "(heritage)" in starts[idx_i - 1][0].lower():
                h_name = re.sub(r"\s*\(heritage\)\s*$", "", starts[idx_i - 1][0], flags=re.I).strip()
                consumed_indices.add(idx_i - 1)
            consumed_indices.add(idx_i)
            h_end = len(st)
            for j in range(idx_i + 1, len(starts)):
                nm2, idx2 = starts[j]
                nl2 = nm2.lower()
                if nl2.startswith(h_name.lower()[:5]) and any(w in nl2 for w in ("trait", "gift", "paragon", "suggested culture", "culture")):
                    consumed_indices.add(j)
                    continue
                if nl2 in {"suggested cultures", "suggested flightless cultures", "suggested mystic cultures"}:
                    consumed_indices.add(j)
                    continue
                h_end = idx2
                break
            md = _lines_to_md(st[s_i:h_end])
            if len(md) >= 180 and h_name and h_name.lower() not in {"planetouched"}:
                out.append(_make_option(h_name, "heritage", "Heritage", md, ref))

    # 3b. Scan each remaining 21pt+ heading by explicit tag OR unmistakable mechanical structure
    inferred_cls = _infer_class_from_title(tl)
    if "exemplars of the academy" in tl:
        inferred_cls = "Savant"

    for idx_i, (nm, s_i) in enumerate(starts):
        if idx_i in consumed_indices:
            continue
        nl = nm.lower()
        if nl.startswith(("table:", "sidebar:", "archetype", "prestige", "playing ", "suggested ", "variants", "gpg annual", "assembling ", "day ", "exploration ", "index", "new monster", "choosing a ", "languages in ")):
            continue
        e_i = starts[idx_i + 1][1] if idx_i + 1 < len(starts) else len(st)
        bl = st[s_i + 1 : e_i]
        md = _lines_to_md(bl)
        if len(md) < 160:
            continue
        low_md = md.lower()

        # Explicit Culture or unmistakable Culture body ("Characters raised in ...")
        if "(culture)" in nl or "characters raised in" in low_md[:380]:
            clean_nm = re.sub(r"\s*\(culture\)\s*$", "", nm, flags=re.I).strip()
            if clean_nm and clean_nm.lower() not in {"culture", "dual heritage cultures"}:
                out.append(_make_option(clean_nm, "culture", "Culture", md, ref))
            continue

        # Explicit Background or unmistakable Background body (Ability Score Increase + Connection/Memento/Equipment)
        if "(background)" in nl or (
            "ability score increase" in low_md[:1400]
            and any(k in low_md for k in ("memento", "connection"))
            and "size." not in low_md[:350]
            and "3rd level" not in low_md[:1200]
        ):
            clean_nm = re.sub(r"\s*\(background\)\s*$", "", nm, flags=re.I).strip()
            if clean_nm:
                out.append(_make_option(clean_nm, "background", "Background", md, ref))
            continue

        # Explicit Heritage (when not already handled via "<Name> Traits")
        if "(heritage)" in nl or ("age." in low_md[:400] and "size." in low_md[:500] and "speed." in low_md[:600]):
            clean_nm = re.sub(r"\s*\(heritage\)\s*$", "", nm, flags=re.I).strip()
            if clean_nm:
                out.append(_make_option(clean_nm, "heritage", "Heritage", md, ref))
            continue

        # Explicit Archetype / Prestige Class heading (`Name (Class)`, `Name (Warlock Patron)`, `Name (Prestige Class)`, `Pactbreaker Warlock`)
        parsed = _parse_arch_heading(nm)
        if parsed is not None:
            arch_nm, cat, req = parsed
            if len(md) >= 240 and any(k in low_md for k in ("3rd level", "2nd level", "1st level", "6th level", "7th level", "archetype", "patron", "prerequisite")):
                out.append(_make_option(arch_nm, "archetype", cat, md, ref, requirement=req))
            continue

        # Untagged Archetype inside a single-class article (e.g. Lone Rangers, Favored Hands of Divinity, Heralds of the Dark, Rangers Past the Gate)
        if inferred_cls and len(md) >= 260 and any(
            k in low_md for k in ("3rd level", "2nd level", "1st level", "at 1st level", "at 2nd level", "at 3rd level", "archetype school", "tenets of the")
        ) and not any(k in low_md[:250] for k in ("armor class", "hit points", "challenge", "str dex con")):
            out.append(_make_option(f"{nm} ({inferred_cls})", "archetype", "Archetype", f"**Class:** {inferred_cls}\n\n{md}", ref, requirement=inferred_cls))
            continue

    return out


def main() -> None:
    # Load ALL other A5e JSON files to prevent DB collisions and avoid duplicating Foundry/AG/Ext options
    out_path = REPO_ROOT / "data" / "a5e" / "character_options_gpg.json"
    existing_kind_names: set[tuple[str, str]] = set()
    existing_name_refs: set[tuple[str, str]] = set()
    for f in out_path.parent.glob("*.json"):
        if f.name == out_path.name:
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("kind") != "abilities":
            continue
        for it in d.get("items", []):
            nm_l = it["name"].strip().lower()
            ref_l = (it.get("reference") or "").strip().lower()
            existing_name_refs.add((nm_l, ref_l))
            feat = it.get("features")
            if isinstance(feat, str) and feat.startswith("{"):
                try:
                    feat = json.loads(feat)
                except Exception:
                    feat = None
            if isinstance(feat, dict) and feat.get("option_kind"):
                existing_kind_names.add((nm_l, feat["option_kind"].strip().lower()))

    all_opts: list[dict] = []
    seen_kn: set[tuple[str, str]] = set()
    seen_nr: set[tuple[str, str]] = set()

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
            # Include next article's start page when an article finishes on the same page
            # (skipping any headings that belong to the next article's title/issue banner)
            end_pg = len(doc)
            for j in range(i + 1, len(toc)):
                if toc[j][0] <= 2 and toc[j][2] > pg:
                    end_pg = toc[j][2] if "cubero" in t.lower() else max(pg, toc[j][2] - 1)
                    break
            extracted = _extract_article_options(doc, ref, t, pg, end_pg)
            for opt in extracted:
                nm_l = opt["name"].strip().lower()
                knd = opt["features"]["option_kind"].strip().lower()
                ref_l = ref.strip().lower()
                if (nm_l, knd) in existing_kind_names or (nm_l, knd) in seen_kn:
                    continue
                if (nm_l, ref_l) in existing_name_refs or (nm_l, ref_l) in seen_nr:
                    continue
                seen_kn.add((nm_l, knd))
                seen_nr.add((nm_l, ref_l))
                all_opts.append(opt)
                book_cnt += 1
        print(f"  {ref}: +{book_cnt} unique options")

    kind_order = {"heritage": 0, "culture": 1, "background": 2, "archetype": 3, "feat": 4, "feature": 5}
    all_opts.sort(key=lambda o: (kind_order.get(o["features"]["option_kind"], 9), o["features"]["option_category"].lower(), o["name"].lower()))

    out_path.write_text(
        json.dumps({"style": "Level Up: Advanced 5e", "kind": "abilities", "items": all_opts}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_path.relative_to(REPO_ROOT)}: {len(all_opts)} GPG options")
    from collections import Counter
    print("  By kind:", dict(Counter(o["features"]["option_kind"] for o in all_opts)))


if __name__ == "__main__":
    main()
