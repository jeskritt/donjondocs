"""Extract Archetypes, Feats, Heritages, Cultures, Backgrounds, and Prestige Classes from extended Level Up: A5e books.

Books covered (deduplicated cleanly against Foundry, GPG, AG, and extra-classes catalogs):
- Dungeon Delver's Guide         (A5e DDG)
- Planestrider's Journal         (A5e Planestrider)
- Adventures in ZEITGEIST        (A5e ZEITGEIST)
- Secrets of the Tome            (A5e SotT)
- Manual of Adventurous Resources: Complete (MoAR Complete — Ch. 6 Archetypes & Ch. 8 Feats)
- Martial Artistry               (Martial Artistry — Ch. Archetypes, Alternate Class Features, Martial Knacks)

Produces:
- data/a5e/character_options_extended_books.json
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import pymupdf

from scripts.sync_a5e_extra_classes import (
    PDF_MA,
    PDF_MOAR,
    PDF_SOTT,
    PDF_ZEIT,
    REPO_ROOT,
    STYLE_A5E,
    clean_text,
    extract_two_col_lines,
    lines_to_md,
    make_option,
    merge_headings,
)

PDF_DDG = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up\Level_Up_Dungeon_Delvers_Guide.pdf")
PDF_PLANE = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up\LU_Planestriders_Journal_1.0.pdf")
PDF_PETS = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up\Lvl-Up_PetsSidekicks-Digital-08012025.pdf")

KNOWN_A5E_CLASSES = {
    "adept", "artificer", "bard", "berserker", "champion", "cleric", "druid",
    "elementalist", "fighter", "gunslinger", "herald", "marshal", "pactweaver",
    "ranger", "rogue", "savant", "sentinel", "sorcerer", "warcaster", "warlock",
    "wielder", "wizard", "scout",
}


def extract_ddg_archetypes() -> list[dict]:
    doc = pymupdf.open(str(PDF_DDG))
    ref = "A5e DDG"
    items: list[dict] = []

    lines = extract_two_col_lines(doc, 33, 46, drop_top=50.0, drop_bottom=755.0)
    lines = [r for r in lines if not ("AJensonPro-Bold" in r["fn"] and r["sz"] == 13.0)]
    events = merge_headings(lines, lambda r: "RogueSansCond-Medium" in r["fn"] and 18.0 <= r["sz"] <= 20.5)

    cur_cls: str | None = None
    cur_nm: str | None = None
    cur_b: list[dict] = []

    def _flush() -> None:
        if cur_cls and cur_nm:
            md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSansCond-Medium" in r["fn"] and 14.5 <= r["sz"] <= 17.5)
            if len(md) >= 120:
                items.append(make_option(f"{cur_nm} ({cur_cls})", kind="archetype", category="Archetype", ref=ref, body_md=f"**Class:** {cur_cls}\n\n{md}", requirement=cur_cls))

    for is_h, title, chunk in events:
        if is_h and ":" in title:
            cls_part, nm_part = [p.strip() for p in title.split(":", 1)]
            if cls_part.lower() in KNOWN_A5E_CLASSES and nm_part:
                _flush()
                cur_cls = cls_part
                cur_nm = nm_part
                cur_b = []
                continue
        if cur_nm is not None:
            cur_b.extend(chunk)
    _flush()
    return items


def extract_planestrider_options() -> list[dict]:
    doc = pymupdf.open(str(PDF_PLANE))
    ref = "A5e Planestrider"
    items: list[dict] = []

    # 1) Amazing Archetypes (pp. 10–37)
    alines = extract_two_col_lines(doc, 10, 37, drop_top=50.0, drop_bottom=755.0, ignore_fn_substrings=("SabonLTPro",))
    alines = [r for r in alines if not ("AJensonPro-Bold" in r["fn"] and r["sz"] == 13.0) and not ("RogueSansCond-Bold" in r["fn"] and r["sz"] >= 22.0)]
    a_events = merge_headings(alines, lambda r: "RogueSansCond-Medium" in r["fn"] and 18.0 <= r["sz"] <= 20.5)
    arch_re = re.compile(r"^(.+?)\s*\(\s*([A-Za-z]+)\s+Archetype\s*\)$", re.I)

    cur_cls: str | None = None
    cur_nm: str | None = None
    cur_b: list[dict] = []

    def _flush_arch() -> None:
        if cur_cls and cur_nm:
            md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSansCond-Medium" in r["fn"] and 14.5 <= r["sz"] <= 17.5)
            if len(md) >= 120:
                items.append(make_option(f"{cur_nm} ({cur_cls})", kind="archetype", category="Archetype", ref=ref, body_md=f"**Class:** {cur_cls}\n\n{md}", requirement=cur_cls))

    for is_h, title, chunk in a_events:
        if is_h:
            m = arch_re.match(title)
            if m and m.group(2).lower() in KNOWN_A5E_CLASSES:
                _flush_arch()
                cur_nm = m.group(1).strip()
                cur_cls = m.group(2).strip().capitalize()
                cur_b = []
                continue
        if cur_nm is not None:
            cur_b.extend(chunk)
    _flush_arch()

    # 2) Fantastic Feats (pp. 38–42)
    flines = extract_two_col_lines(doc, 38, 42, drop_top=50.0, drop_bottom=755.0)
    flines = [r for r in flines if not ("AJensonPro-Bold" in r["fn"] and r["sz"] == 13.0)]
    start_f = next((i for i, r in enumerate(flines) if "RogueSansCond-Bold" in r["fn"] and "fantastic feats" in r["text"].lower()), 0)
    flines = flines[start_f + 1 :]
    f_events = merge_headings(flines, lambda r: "RogueSansCond-Medium" in r["fn"] and 18.0 <= r["sz"] <= 20.5)
    cur_t: str | None = None
    cur_b = []
    for is_h, title, chunk in f_events:
        if is_h:
            if cur_t:
                md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSansCond-Medium" in r["fn"] and 14.5 <= r["sz"] <= 17.5)
                if len(md) >= 40:
                    is_syn = "(synergy feat)" in cur_t.lower() or "synergy feat" in md[:140].lower()
                    clean_nm = re.sub(r"\s*\(Synergy Feat\)\s*$", "", cur_t, flags=re.I).strip()
                    items.append(make_option(clean_nm, kind="feat", category="Synergy Feat" if is_syn else "Feat", ref=ref, body_md=md))
            cur_t = title
            cur_b = []
        else:
            if cur_t is not None:
                cur_b.extend(chunk)
    if cur_t:
        md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSansCond-Medium" in r["fn"] and 14.5 <= r["sz"] <= 17.5)
        if len(md) >= 40:
            is_syn = "(synergy feat)" in cur_t.lower() or "synergy feat" in md[:140].lower()
            clean_nm = re.sub(r"\s*\(Synergy Feat\)\s*$", "", cur_t, flags=re.I).strip()
            items.append(make_option(clean_nm, kind="feat", category="Synergy Feat" if is_syn else "Feat", ref=ref, body_md=md))

    # 3) Obscure Origins — Cultures & Heritages (pp. 43–45)
    olines = extract_two_col_lines(doc, 43, 45, drop_top=50.0, drop_bottom=755.0)
    olines = [r for r in olines if not ("AJensonPro-Bold" in r["fn"] and r["sz"] == 13.0) and not ("RogueSansCond-Bold" in r["fn"] and r["sz"] >= 22.0)]
    stop_o = next((i for i, r in enumerate(olines) if "AJensonPro-Semibold" in r["fn"] and "other planar heritages" in r["text"].lower()), len(olines))
    olines = olines[:stop_o]
    o_events = merge_headings(olines, lambda r: "RogueSansCond-Medium" in r["fn"] and 18.0 <= r["sz"] <= 20.5)
    cur_t = None
    cur_b = []
    for is_h, title, chunk in o_events:
        if is_h:
            if cur_t:
                md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSansCond-Medium" in r["fn"] and 14.5 <= r["sz"] <= 17.5)
                if len(md) >= 60:
                    if "(culture)" in cur_t.lower():
                        nm = re.sub(r"\s*\(Culture\)\s*$", "", cur_t, flags=re.I).strip()
                        items.append(make_option(nm, kind="culture", category="Culture", ref=ref, body_md=md))
                    elif "heritage" in cur_t.lower():
                        nm = re.sub(r"\s*Heritage\s*$", "", cur_t, flags=re.I).strip()
                        items.append(make_option(nm, kind="heritage", category="Heritage", ref=ref, body_md=md))
            cur_t = title
            cur_b = []
        else:
            if cur_t is not None:
                cur_b.extend(chunk)
    if cur_t:
        md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSansCond-Medium" in r["fn"] and 14.5 <= r["sz"] <= 17.5)
        if len(md) >= 60:
            if "(culture)" in cur_t.lower():
                nm = re.sub(r"\s*\(Culture\)\s*$", "", cur_t, flags=re.I).strip()
                items.append(make_option(nm, kind="culture", category="Culture", ref=ref, body_md=md))
            elif "heritage" in cur_t.lower():
                nm = re.sub(r"\s*Heritage\s*$", "", cur_t, flags=re.I).strip()
                items.append(make_option(nm, kind="heritage", category="Heritage", ref=ref, body_md=md))

    return items


def extract_zeitgeist_options() -> list[dict]:
    doc = pymupdf.open(str(PDF_ZEIT))
    ref = "A5e ZEITGEIST"
    items: list[dict] = []

    # 1) Minor Heritages (pp. 28–33) & New Cultures (pp. 33–36)
    lines = extract_two_col_lines(doc, 28, 36, drop_top=38.0, drop_bottom=755.0)
    mh_i = next((i for i, r in enumerate(lines) if "NiveauSerifBlack" in r["fn"] and "minor heritages" in r["text"].lower()), 0)
    nc_i = next((i for i, r in enumerate(lines) if "NiveauSerifBlack" in r["fn"] and "new cultures" in r["text"].lower()), len(lines))
    bg_i = next((i for i, r in enumerate(lines) if "NiveauSerifBlack" in r["fn"] and r["sz"] >= 18.0 and r["text"].lower() == "backgrounds"), len(lines))

    # Minor Heritages (NiveauSerifBold-SmallCap 12pt — skip standard core races if only lore blurb, keep ones with Traits or unique heritages)
    for slice_lines, kind, cat in [
        (lines[mh_i + 1 : nc_i], "heritage", "Heritage"),
        (lines[nc_i + 1 : bg_i], "culture", "Culture"),
    ]:
        evs = merge_headings(slice_lines, lambda r: "NiveauSerifBold-SmallCap" in r["fn"] and 11.5 <= r["sz"] <= 13.0)
        cur_t: str | None = None
        cur_b: list[dict] = []
        skip_sub = {"traits", "gifts", "paragon", "suggested cultures", "languages", "skill proficiencies"}
        for is_h, title, chunk in evs:
            if is_h and not any(title.lower().endswith(s) for s in (" traits", " gifts", " paragon", " culture")) and title.lower() not in skip_sub:
                if cur_t:
                    md = lines_to_md(cur_b)
                    if len(md) >= 120:
                        items.append(make_option(cur_t, kind=kind, category=cat, ref=ref, body_md=md))
                cur_t = title
                cur_b = []
            else:
                if cur_t is not None:
                    cur_b.extend(chunk)
        if cur_t:
            md = lines_to_md(cur_b)
            if len(md) >= 120:
                items.append(make_option(cur_t, kind=kind, category=cat, ref=ref, body_md=md))

    # 2) Backgrounds (pp. 36–39, NiveauSerifBlack-SmallCa 16pt)
    bglines = extract_two_col_lines(doc, 36, 40, drop_top=38.0, drop_bottom=755.0)
    b_start = next((i for i, r in enumerate(bglines) if "NiveauSerifBlack" in r["fn"] and r["sz"] >= 18.0 and r["text"].lower() == "backgrounds"), 0)
    b_stop = next((i for i, r in enumerate(bglines) if "NiveauSerifBlack" in r["fn"] and r["sz"] >= 18.0 and "character themes" in r["text"].lower()), len(bglines))
    b_evs = merge_headings(bglines[b_start + 1 : b_stop], lambda r: "NiveauSerifBlack" in r["fn"] and 15.0 <= r["sz"] <= 17.5)
    cur_t = None
    cur_b = []
    for is_h, title, chunk in b_evs:
        if is_h:
            if cur_t:
                md = lines_to_md(cur_b, subheading_fn=lambda r: "NiveauSerifBold-SmallCap" in r["fn"] and 11.5 <= r["sz"] <= 13.0)
                if len(md) >= 80:
                    items.append(make_option(cur_t, kind="background", category="Background", ref=ref, body_md=md))
            cur_t = title
            cur_b = []
        else:
            if cur_t is not None:
                cur_b.extend(chunk)
    if cur_t:
        md = lines_to_md(cur_b, subheading_fn=lambda r: "NiveauSerifBold-SmallCap" in r["fn"] and 11.5 <= r["sz"] <= 13.0)
        if len(md) >= 80:
            items.append(make_option(cur_t, kind="background", category="Background", ref=ref, body_md=md))

    # 3) Character Themes & Feats (pp. 40–52, NiveauSerifBlack-SmallCa 16pt)
    flines = extract_two_col_lines(doc, 40, 52, drop_top=38.0, drop_bottom=755.0)
    f_start = next((i for i, r in enumerate(flines) if "NiveauSerifBlack" in r["fn"] and r["sz"] >= 18.0 and "character themes" in r["text"].lower()), 0)
    f_evs = merge_headings(flines[f_start + 1 :], lambda r: "NiveauSerifBlack" in r["fn"] and 15.0 <= r["sz"] <= 17.5)
    cur_t = None
    cur_b = []
    for is_h, title, chunk in f_evs:
        if is_h:
            if cur_t and cur_t.lower() not in {"character themes", "feats"}:
                md = lines_to_md(cur_b, subheading_fn=lambda r: "NiveauSerifBold-SmallCap" in r["fn"] and 11.5 <= r["sz"] <= 13.0)
                if len(md) >= 80:
                    items.append(make_option(cur_t, kind="feat", category="Feat", ref=ref, body_md=md))
            cur_t = title
            cur_b = []
        else:
            if cur_t is not None:
                cur_b.extend(chunk)
    if cur_t and cur_t.lower() not in {"character themes", "feats"}:
        md = lines_to_md(cur_b, subheading_fn=lambda r: "NiveauSerifBold-SmallCap" in r["fn"] and 11.5 <= r["sz"] <= 13.0)
        if len(md) >= 80:
            items.append(make_option(cur_t, kind="feat", category="Feat", ref=ref, body_md=md))

    # 4) New Archetypes (pp. 61–79, NiveauSerifBlack-SmallCa 16pt: "<Class>—<Name>")
    alines = extract_two_col_lines(doc, 61, 79, drop_top=38.0, drop_bottom=755.0)
    a_start = next((i for i, r in enumerate(alines) if "NiveauSerifBlack" in r["fn"] and r["sz"] >= 18.0 and "archetype" in r["text"].lower()), 0)
    a_evs = merge_headings(alines[a_start + 1 :], lambda r: "NiveauSerifBlack" in r["fn"] and 15.0 <= r["sz"] <= 17.5)
    cur_cls: str | None = None
    cur_nm: str | None = None
    cur_b = []

    def _flush_za() -> None:
        if cur_cls and cur_nm:
            md = lines_to_md(cur_b, subheading_fn=lambda r: "NiveauSerifBold-SmallCap" in r["fn"] and 11.5 <= r["sz"] <= 13.0)
            if len(md) >= 120:
                items.append(make_option(f"{cur_nm} ({cur_cls})", kind="archetype", category="Archetype", ref=ref, body_md=f"**Class:** {cur_cls}\n\n{md}", requirement=cur_cls))

    for is_h, title, chunk in a_evs:
        if is_h and ("—" in title or "–" in title or ":" in title):
            sep = "—" if "—" in title else ("–" if "–" in title else ":")
            cls_part, nm_part = [p.strip() for p in title.split(sep, 1)]
            if cls_part.lower() in KNOWN_A5E_CLASSES and nm_part:
                _flush_za()
                cur_cls = cls_part
                cur_nm = nm_part
                cur_b = []
                continue
        if cur_nm is not None:
            cur_b.extend(chunk)
    _flush_za()

    # 5) Prestige Classes (pp. 221–232, NiveauSerifBlack-SmallCa 16pt)
    plines = extract_two_col_lines(doc, 221, 232, drop_top=38.0, drop_bottom=755.0)
    p_start = next((i for i, r in enumerate(plines) if "NiveauSerifBlack" in r["fn"] and r["sz"] >= 18.0 and "prestige classes" in r["text"].lower()), 0)
    p_evs = merge_headings(plines[p_start + 1 :], lambda r: "NiveauSerifBlack" in r["fn"] and 15.0 <= r["sz"] <= 17.5)
    cur_t = None
    cur_b = []
    for is_h, title, chunk in p_evs:
        if is_h:
            if cur_t:
                md = lines_to_md(cur_b, subheading_fn=lambda r: "NiveauSerifBold-SmallCap" in r["fn"] and 11.5 <= r["sz"] <= 13.0)
                if len(md) >= 120:
                    items.append(make_option(cur_t, kind="archetype", category="Prestige Class", ref=ref, body_md=md, requirement=""))
            cur_t = title
            cur_b = []
        else:
            if cur_t is not None:
                cur_b.extend(chunk)
    if cur_t:
        md = lines_to_md(cur_b, subheading_fn=lambda r: "NiveauSerifBold-SmallCap" in r["fn"] and 11.5 <= r["sz"] <= 13.0)
        if len(md) >= 120:
            items.append(make_option(cur_t, kind="archetype", category="Prestige Class", ref=ref, body_md=md, requirement=""))

    return items


def extract_sott_ch2_archetypes() -> list[dict]:
    doc = pymupdf.open(str(PDF_SOTT))
    ref = "A5e SotT"
    items: list[dict] = []

    lines = extract_two_col_lines(doc, 20, 42, drop_top=52.0, drop_bottom=755.0)
    lines = [r for r in lines if not ("AJensonPro-Bold" in r["fn"] and r["sz"] == 13.0)]
    evs = merge_headings(lines, lambda r: "RogueSansCond-Bold" in r["fn"] and r["sz"] >= 23.0, max_dy=32.0)
    arch_re = re.compile(r"^([A-Za-z]+)\s+Archetype\s*:\s*(.+)$", re.I)

    cur_cls: str | None = None
    cur_nm: str | None = None
    cur_b: list[dict] = []

    def _flush() -> None:
        if cur_cls and cur_nm:
            md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSans" in r["fn"] and 16.0 <= r["sz"] <= 20.0)
            if len(md) >= 120:
                items.append(make_option(f"{cur_nm} ({cur_cls})", kind="archetype", category="Archetype", ref=ref, body_md=f"**Class:** {cur_cls}\n\n{md}", requirement=cur_cls))

    for is_h, title, chunk in evs:
        if is_h:
            m = arch_re.match(title)
            if m and m.group(1).lower() in KNOWN_A5E_CLASSES:
                _flush()
                cur_cls = m.group(1).strip().capitalize()
                cur_nm = m.group(2).strip()
                cur_b = []
                continue
        if cur_nm is not None:
            cur_b.extend(chunk)
    _flush()
    return items


def extract_moar_ch6_archetypes_and_feats() -> list[dict]:
    doc = pymupdf.open(str(PDF_MOAR))
    ref = "MoAR Complete"
    items: list[dict] = []

    # Build page -> class map from footer "[CormorantGaramond-Bold:12.0] <Class> Archetype"
    pg_class: dict[int, str] = {}
    for pg in range(111, 184):
        for b in doc[pg - 1].get_text("dict")["blocks"]:
            if b.get("type") != 0:
                continue
            for l in b["lines"]:
                fn = l["spans"][0]["font"]
                if "CormorantGaramond-Bold" in fn:
                    txt = clean_text("".join(s["text"] for s in l["spans"]))
                    m = re.match(r"^([A-Za-z]+)\s+Archetype$", txt, re.I)
                    if m and m.group(1).lower() in KNOWN_A5E_CLASSES:
                        pg_class[pg] = m.group(1).strip().capitalize()

    lines = extract_two_col_lines(
        doc,
        112,
        183,
        drop_top=15.0,
        drop_bottom=745.0,
        ignore_fn_substrings=("TribalGaramond", "AlmendraSC"),
    )
    lines = [r for r in lines if not ("CormorantGaramond-Bold" in r["fn"] and r["sz"] == 12.0)]
    evs = merge_headings(lines, lambda r: "TheBlowar" in r["fn"] and r["sz"] >= 30.0, max_dy=45.0)

    cur_cls: str | None = None
    cur_nm: str | None = None
    cur_b: list[dict] = []

    def _flush() -> None:
        if cur_cls and cur_nm:
            md = lines_to_md(cur_b, subheading_fn=lambda r: "InknutAntiqua" in r["fn"] and 12.0 <= r["sz"] <= 15.0)
            if len(md) >= 120:
                items.append(make_option(f"{cur_nm} ({cur_cls})", kind="archetype", category="Archetype", ref=ref, body_md=f"**Class:** {cur_cls}\n\n{md}", requirement=cur_cls))

    for is_h, title, chunk in evs:
        if is_h:
            pg = chunk[0]["pg"]
            cls = pg_class.get(pg) or pg_class.get(pg + 1) or pg_class.get(pg - 1)
            if cls:
                _flush()
                cur_cls = cls
                cur_nm = title
                cur_b = []
                continue
        if cur_nm is not None:
            cur_b.extend(chunk)
    _flush()

    # Chapter 8 Feats & Synergy Feats (pp. 194–203)
    flines = extract_two_col_lines(
        doc,
        194,
        203,
        drop_top=15.0,
        drop_bottom=745.0,
        ignore_fn_substrings=("TribalGaramond", "AlmendraSC"),
    )
    flines = [r for r in flines if not ("CormorantGaramond-Bold" in r["fn"] and r["sz"] == 12.0)]
    in_synergy = False
    cur_t: str | None = None
    cur_cat = "Feat"
    cur_b = []
    f_evs = merge_headings(flines, lambda r: "InknutAntiqua" in r["fn"] and (12.5 <= r["sz"] <= 15.0 or r["sz"] >= 18.0))
    for is_h, title, chunk in f_evs:
        if is_h:
            sz = chunk[0]["sz"]
            if sz >= 18.0:
                if cur_t:
                    md = lines_to_md(cur_b)
                    if len(md) >= 40:
                        items.append(make_option(cur_t, kind="feat", category=cur_cat, ref=ref, body_md=md))
                    cur_t = None
                    cur_b = []
                if "synergy" in title.lower():
                    in_synergy = True
                continue
            if cur_t:
                md = lines_to_md(cur_b)
                if len(md) >= 40:
                    items.append(make_option(cur_t, kind="feat", category=cur_cat, ref=ref, body_md=md))
            cur_t = title
            cur_cat = "Synergy Feat" if in_synergy else "Feat"
            cur_b = []
        else:
            if cur_t is not None:
                cur_b.extend(chunk)
    if cur_t:
        md = lines_to_md(cur_b)
        if len(md) >= 40:
            items.append(make_option(cur_t, kind="feat", category=cur_cat, ref=ref, body_md=md))

    return items


def extract_martial_artistry_options() -> list[dict]:
    doc = pymupdf.open(str(PDF_MA))
    ref = "Martial Artistry"
    items: list[dict] = []

    # 1) Chapter Archetypes (pp. 66–73, 21.3pt: "<Name> (<Class>)")
    lines = extract_two_col_lines(doc, 66, 78, drop_top=32.0, drop_bottom=755.0, ignore_fn_substrings=("Solbera",))
    acf_i = next((i for i, r in enumerate(lines) if r["sz"] >= 24.0 and "alternate class features" in r["text"].lower()), len(lines))
    mk_i = next((i for i, r in enumerate(lines) if r["sz"] >= 24.0 and "martial knacks" in r["text"].lower()), len(lines))

    # Archetypes
    a_slice = [r for r in lines[:acf_i] if r["sz"] < 24.0]
    a_evs = merge_headings(a_slice, lambda r: 20.0 <= r["sz"] <= 23.0, max_dy=30.0)
    arch_re = re.compile(r"^(.+?)\s*\(\s*([A-Za-z]+)\s*\)$")
    cur_cls: str | None = None
    cur_nm: str | None = None
    cur_b: list[dict] = []

    def _flush_ma() -> None:
        if cur_cls and cur_nm:
            md = lines_to_md(cur_b, subheading_fn=lambda r: 15.5 <= r["sz"] <= 17.5)
            if len(md) >= 120:
                items.append(make_option(f"{cur_nm} ({cur_cls})", kind="archetype", category="Archetype", ref=ref, body_md=f"**Class:** {cur_cls}\n\n{md}", requirement=cur_cls))

    for is_h, title, chunk in a_evs:
        if is_h:
            m = arch_re.match(title)
            if m and m.group(2).lower() in KNOWN_A5E_CLASSES:
                _flush_ma()
                cur_nm = m.group(1).strip()
                cur_cls = m.group(2).strip().capitalize()
                cur_b = []
                continue
        if cur_nm is not None:
            cur_b.extend(chunk)
    _flush_ma()

    # 2) Alternate Class Features (pp. 74–76: Martial Herald, Tactical Ranger, Thug Rogue, Skulduggery Scout)
    acf_map = {
        "martial herald": "Herald",
        "tactical ranger": "Ranger",
        "thug rogue": "Rogue",
        "skulduggery scout": "Ranger",
    }
    if acf_i < mk_i:
        acf_slice = lines[acf_i + 1 : mk_i]
        acf_evs = merge_headings(acf_slice, lambda r: 20.0 <= r["sz"] <= 23.0, max_dy=30.0)
        cur_t: str | None = None
        cur_b = []
        for is_h, title, chunk in acf_evs:
            if is_h:
                if cur_t:
                    cls = acf_map.get(cur_t.lower(), "")
                    md = lines_to_md(cur_b, subheading_fn=lambda r: 15.5 <= r["sz"] <= 17.5)
                    if len(md) >= 80 and cls:
                        items.append(make_option(cur_t, kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** {cls} (Alternate Class Features)\n\n{md}", requirement=cls))
                cur_t = title
                cur_b = []
            else:
                if cur_t is not None:
                    cur_b.extend(chunk)
        if cur_t:
            cls = acf_map.get(cur_t.lower(), "")
            md = lines_to_md(cur_b, subheading_fn=lambda r: 15.5 <= r["sz"] <= 17.5)
            if len(md) >= 80 and cls:
                items.append(make_option(cur_t, kind="feature", category="Class Feature", ref=ref, body_md=f"**Class:** {cls} (Alternate Class Features)\n\n{md}", requirement=cls))

    # 3) Martial Knacks (pp. 77–78, 16.3pt headings)
    if mk_i < len(lines):
        mk_slice = lines[mk_i + 1 :]
        mk_evs = merge_headings(mk_slice, lambda r: 15.5 <= r["sz"] <= 17.5)
        cur_t = None
        cur_b = []
        for is_h, title, chunk in mk_evs:
            if is_h:
                if cur_t:
                    md = lines_to_md(cur_b)
                    if len(md) >= 35:
                        items.append(make_option(cur_t, kind="feat", category="Martial Knack", ref=ref, body_md=md))
                cur_t = title
                cur_b = []
            else:
                if cur_t is not None:
                    cur_b.extend(chunk)
        if cur_t:
            md = lines_to_md(cur_b)
            if len(md) >= 35:
                items.append(make_option(cur_t, kind="feat", category="Martial Knack", ref=ref, body_md=md))

    return items


def extract_pets_and_sidekicks_options() -> list[dict]:
    """Extract Chapter 3 Character Options from Level Up: Pets & Sidekicks.

    Covers:
    - Background: Beast Friend (p. 40)
    - 12 Pet/Companion Feats (pp. 41–44)
    - 7 Pet-Focused Archetypes (Sculptor, Interceder, Cavalier, Tutor, Shadow Tamer, Necromaster, Familiarist)
    - 15 Pet-Focused Class Features / Techniques / Tricks / Talents / Knacks / Lessons / Invocations
      across Adept, Bard, Berserker, Druid, Fighter, Marshal, Ranger, and Warlock (pp. 48–59)
    """
    doc = pymupdf.open(str(PDF_PETS))
    ref = "A5e P&S"
    items: list[dict] = []

    # 1) Background: Beast Friend (pp. 40–41 up to Feats)
    bg_lines = extract_two_col_lines(doc, 40, 41, drop_top=48.0, drop_bottom=755.0)
    bg_lines = [r for r in bg_lines if not ("AJensonPro-Bold" in r["fn"] and r["sz"] <= 14.0)]
    bf_start = next((i for i, r in enumerate(bg_lines) if "RogueSansCond-Medium" in r["fn"] and r["text"].lower() == "beast friend"), None)
    bf_stop = next((i for i, r in enumerate(bg_lines) if "AJensonPro-Semibold" in r["fn"] and r["sz"] >= 24.0 and r["text"].lower() == "feats"), len(bg_lines))
    if bf_start is not None:
        bf_md = lines_to_md(bg_lines[bf_start + 1 : bf_stop], subheading_fn=lambda r: "RogueSansCond-Medium" in r["fn"] and 15.0 <= r["sz"] <= 18.0)
        if len(bf_md) >= 80:
            items.append(make_option("Beast Friend", kind="background", category="Background", ref=ref, body_md=bf_md))

    # 2) Feats (pp. 41–44 up to Combat Tradition)
    f_lines = extract_two_col_lines(doc, 41, 44, drop_top=48.0, drop_bottom=755.0)
    f_lines = [r for r in f_lines if not ("AJensonPro-Bold" in r["fn"] and r["sz"] <= 14.0)]
    f_start = next((i for i, r in enumerate(f_lines) if "AJensonPro-Semibold" in r["fn"] and r["sz"] >= 24.0 and r["text"].lower() == "feats"), 0)
    f_stop = next((i for i, r in enumerate(f_lines) if "AJensonPro-Semibold" in r["fn"] and r["sz"] >= 24.0 and "combat tradition" in r["text"].lower()), len(f_lines))
    f_evs = merge_headings(f_lines[f_start + 1 : f_stop], lambda r: "RogueSansCond-Medium" in r["fn"] and 18.0 <= r["sz"] <= 20.5)
    cur_t: str | None = None
    cur_b: list[dict] = []
    for is_h, title, chunk in f_evs:
        if is_h:
            if cur_t:
                md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSansCond-Medium" in r["fn"] and 15.0 <= r["sz"] <= 18.0)
                if len(md) >= 40:
                    items.append(make_option(cur_t, kind="feat", category="Feat", ref=ref, body_md=md))
            cur_t = title
            cur_b = []
        else:
            if cur_t is not None:
                cur_b.extend(chunk)
    if cur_t:
        md = lines_to_md(cur_b, subheading_fn=lambda r: "RogueSansCond-Medium" in r["fn"] and 15.0 <= r["sz"] <= 18.0)
        if len(md) >= 40:
            items.append(make_option(cur_t, kind="feat", category="Feat", ref=ref, body_md=md))

    # 3) Class Features & Pet-Focused Archetypes (pp. 48–59)
    c_lines = extract_two_col_lines(doc, 48, 59, drop_top=48.0, drop_bottom=755.0)
    c_lines = [r for r in c_lines if not ("AJensonPro-Bold" in r["fn"] and r["sz"] <= 14.0)]
    # Drop the optional sidebar on p.49 ("Optional Rule: Other Classes with Companions")
    # Partition stream by 24pt class banners (`RogueSansCond-Bold` >= 23pt)
    class_blocks: list[tuple[str, list[dict]]] = []
    cur_cls: str | None = None
    cur_chunk: list[dict] = []
    for r in c_lines:
        if "RogueSansCond-Bold" in r["fn"] and r["sz"] >= 23.0 and r["text"].strip().lower() in KNOWN_A5E_CLASSES:
            if cur_cls is not None:
                class_blocks.append((cur_cls, cur_chunk))
            cur_cls = r["text"].strip().capitalize()
            cur_chunk = []
        elif cur_cls is not None:
            cur_chunk.append(r)
    if cur_cls is not None:
        class_blocks.append((cur_cls, cur_chunk))

    archetype_19pt_names = {
        "sculptor archetype": "Sculptor",
        "interceder archetype": "Interceder",
        "cavalier archetype": "Cavalier",
        "tutor archetype": "Tutor",
        "shadow tamer": "Shadow Tamer",
        "necromaster archetype": "Necromaster",
        "familiarist archetype": "Familiarist",
    }
    modular_19pt_prefixes = (
        "new practiced techniques",
        "new adventuring tricks",
        "new developed talents",
        "new soldiering knacks",
        "new lessons of war",
        "new invocation",
    )

    for cls_nm, blk in class_blocks:
        # Strip sidebar "Optional Rule: Other Classes with Companions" inside Artificer block
        opt_i = next((i for i, r in enumerate(blk) if "AJensonPro-Semibold" in r["fn"] and "optional rule" in r["text"].lower()), None)
        if opt_i is not None:
            blk = blk[:opt_i]

        # Split by 19pt RogueSansCond-Medium sub-sections inside this class block
        sec_evs = merge_headings(blk, lambda r: "RogueSansCond-Medium" in r["fn"] and 18.0 <= r["sz"] <= 20.5)
        cur_sec: str | None = None
        sec_body: list[dict] = []
        sections: list[tuple[str, list[dict]]] = []
        for is_h, title, chunk in sec_evs:
            if is_h:
                if cur_sec is not None:
                    sections.append((cur_sec, sec_body))
                cur_sec = title
                sec_body = []
            else:
                if cur_sec is not None:
                    sec_body.extend(chunk)
        if cur_sec is not None:
            sections.append((cur_sec, sec_body))

        for sec_title, sbody in sections:
            stl = sec_title.lower()
            if stl in archetype_19pt_names:
                arch_nm = archetype_19pt_names[stl]
                md = lines_to_md(sbody, subheading_fn=lambda r: "RogueSansCond-Medium" in r["fn"] and 14.5 <= r["sz"] <= 18.0)
                if len(md) >= 120:
                    items.append(
                        make_option(
                            f"{arch_nm} ({cls_nm})",
                            kind="archetype",
                            category="Archetype",
                            ref=ref,
                            body_md=f"**Class:** {cls_nm}\n\n{md}",
                            requirement=cls_nm,
                        )
                    )
            elif any(stl.startswith(p) for p in modular_19pt_prefixes):
                # Split individual 17pt RogueSansCond-Medium options (e.g. Companion Arts, Shared Song, Empowered Familiar)
                opt_evs = merge_headings(sbody, lambda r: "RogueSansCond-Medium" in r["fn"] and 16.5 <= r["sz"] <= 18.0)
                cat_lbl = "Eldritch Invocation" if "invocation" in stl else "Class Feature"
                cur_o: str | None = None
                cur_ob: list[dict] = []
                for is_oh, otitle, ochunk in opt_evs:
                    if is_oh:
                        if cur_o:
                            omd = lines_to_md(cur_ob, subheading_fn=lambda r: "RogueSansCond-Medium" in r["fn"] and 14.5 <= r["sz"] <= 16.0)
                            if len(omd) >= 35:
                                items.append(
                                    make_option(
                                        cur_o,
                                        kind="feature",
                                        category=cat_lbl,
                                        ref=ref,
                                        body_md=f"**Class:** {cls_nm} — {sec_title}\n\n{omd}",
                                        requirement=cls_nm,
                                    )
                                )
                        cur_o = otitle
                        cur_ob = []
                    else:
                        if cur_o is not None:
                            cur_ob.extend(ochunk)
                if cur_o:
                    omd = lines_to_md(cur_ob, subheading_fn=lambda r: "RogueSansCond-Medium" in r["fn"] and 14.5 <= r["sz"] <= 16.0)
                    if len(omd) >= 35:
                        items.append(
                            make_option(
                                cur_o,
                                kind="feature",
                                category=cat_lbl,
                                ref=ref,
                                body_md=f"**Class:** {cls_nm} — {sec_title}\n\n{omd}",
                                requirement=cls_nm,
                            )
                        )
            else:
                # Standalone class feature addition (e.g. Druid: Heroic Wild Shapes, Ranger: Mystical Beastmaster)
                md = lines_to_md(sbody, subheading_fn=lambda r: "RogueSansCond-Medium" in r["fn"] and 14.5 <= r["sz"] <= 18.0)
                if len(md) >= 50:
                    items.append(
                        make_option(
                            sec_title,
                            kind="feature",
                            category="Class Feature",
                            ref=ref,
                            body_md=f"**Class:** {cls_nm}\n\n{md}",
                            requirement=cls_nm,
                        )
                    )

    return items


def main() -> None:
    out_path = REPO_ROOT / "data" / "a5e" / "character_options_extended_books.json"

    # Build deduplication sets across all existing A5e JSON files:
    # 1. Exact (name, reference) -> prevents GlobalAbility DB unique collisions
    # 2. Same (name, option_kind) -> avoids duplicating Feats/Heritages/Cultures/Backgrounds already in Foundry or GPG
    existing_key: set[tuple[str, str]] = set()
    existing_kind_name: set[tuple[str, str]] = set()
    for f in out_path.parent.glob("*.json"):
        if f.name == out_path.name:
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("kind") == "abilities":
            for it in d.get("items", []):
                nm_l = it["name"].strip().lower()
                ref_l = (it.get("reference") or "").strip().lower()
                existing_key.add((nm_l, ref_l))
                feat = it.get("features")
                if isinstance(feat, str) and feat.startswith("{"):
                    try:
                        feat = json.loads(feat)
                    except Exception:
                        feat = None
                if isinstance(feat, dict) and feat.get("option_kind"):
                    existing_kind_name.add((nm_l, feat["option_kind"].lower()))

    raw = (
        extract_ddg_archetypes()
        + extract_planestrider_options()
        + extract_zeitgeist_options()
        + extract_sott_ch2_archetypes()
        + extract_moar_ch6_archetypes_and_feats()
        + extract_martial_artistry_options()
        + extract_pets_and_sidekicks_options()
    )

    seen_key: set[tuple[str, str]] = set()
    seen_kn: set[tuple[str, str]] = set()
    out: list[dict] = []
    for it in raw:
        nm_l = it["name"].strip().lower()
        ref_l = (it.get("reference") or "").strip().lower()
        knd = it["features"]["option_kind"].lower()
        if (nm_l, ref_l) in existing_key or (nm_l, ref_l) in seen_key:
            continue
        if (nm_l, knd) in existing_kind_name or (nm_l, knd) in seen_kn:
            continue
        seen_key.add((nm_l, ref_l))
        seen_kn.add((nm_l, knd))
        out.append(it)

    kind_order = {"heritage": 0, "culture": 1, "background": 2, "archetype": 3, "feat": 4, "feature": 5}
    out.sort(key=lambda o: (kind_order.get(o["features"]["option_kind"], 9), o["reference"].lower(), o["name"].lower()))
    out_path.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "abilities", "items": out}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_path.relative_to(REPO_ROOT)}: {len(out)} entries")
    print("  By book:", dict(Counter(o["reference"] for o in out)))
    print("  By kind:", dict(Counter(o["features"]["option_kind"] for o in out)))


if __name__ == "__main__":
    main()
