"""Extract D&D 5e 2014 (SRD 5.1) and D&D 5e 2024 (SRD 5.2) Core Class Features from CC-BY-4.0 SRD PDFs.

Produces:
- data/dnd5e/class_features_srd51.json   (All 12 SRD 5.1 classes' features)
- data/dnd2024/class_features_srd52.json (All 12 SRD 5.2 classes' features)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf

from scripts.sync_srd_character_options import (
    REPO_ROOT,
    SRD51_PDF,
    SRD52_PDF,
    _extract_srd_stream,
    _lines_to_md,
    _make_option,
)

# Headings inside class chapters that are structural boilerplate, not selectable class features
_SKIP_HEADINGS = {
    "class features",
    "hit points",
    "proficiencies",
    "equipment",
    "creating a barbarian",
    "creating a bard",
    "creating a cleric",
    "creating a druid",
    "creating a fighter",
    "creating a monk",
    "creating a paladin",
    "creating a ranger",
    "creating a rogue",
    "creating a sorcerer",
    "creating a warlock",
    "creating a wizard",
    "core barbarian traits",
    "core bard traits",
    "core cleric traits",
    "core druid traits",
    "core fighter traits",
    "core monk traits",
    "core paladin traits",
    "core ranger traits",
    "core rogue traits",
    "core sorcerer traits",
    "core warlock traits",
    "core wizard traits",
    "becoming a barbarian …",
    "becoming a bard …",
    "becoming a cleric …",
    "becoming a druid …",
    "becoming a fighter …",
    "becoming a monk …",
    "becoming a paladin …",
    "becoming a ranger …",
    "becoming a rogue …",
    "becoming a sorcerer …",
    "becoming a warlock …",
    "becoming a wizard …",
    "as a level 1 character",
    "as a multiclass character",
    "ability score improvement",
}


def _dedup_and_write(path: Path, style: str, items: list[dict], existing_file: Path) -> None:
    existing_names: set[str] = set()
    if existing_file.is_file():
        for it in json.loads(existing_file.read_text(encoding="utf-8"))["items"]:
            existing_names.add(it["name"].strip().lower())

    # Count duplicates across classes so shared names (e.g. "Extra Attack", "Unarmored Defense", "Spellcasting")
    # get clean "(Class)" suffixes while unique names stay clean
    name_counts: dict[str, int] = {}
    for it in items:
        lk = it["name"].strip().lower()
        name_counts[lk] = name_counts.get(lk, 0) + 1

    out: list[dict] = []
    seen: set[str] = set()
    for it in items:
        nm = it["name"].strip()
        cls_nm = it["features"]["requirement"]
        if name_counts[nm.lower()] > 1 or nm.lower() in existing_names:
            if not nm.lower().endswith(f"({cls_nm.lower()})"):
                nm = f"{nm} ({cls_nm})"
                it["name"] = nm
        lk = nm.lower()
        if lk in seen or lk in existing_names:
            continue
        seen.add(lk)
        out.append(it)

    out.sort(key=lambda o: (o["features"]["requirement"].lower(), o["name"].lower()))
    path.write_text(
        json.dumps({"style": style, "kind": "abilities", "items": out}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {path.relative_to(REPO_ROOT)}: {len(out)} class features")


def extract_srd52_class_features() -> list[dict]:
    doc = pymupdf.open(str(SRD52_PDF))
    ref = "SRD 5.2"
    # Exact (Class, start_pg, stop_pg) before Spell List / Subclass / Eldritch Invocations
    ranges = [
        ("Barbarian", 28, 30),
        ("Bard", 31, 33),
        ("Cleric", 36, 38),
        ("Druid", 41, 44),
        ("Fighter", 47, 49),
        ("Monk", 49, 52),
        ("Paladin", 53, 55),
        ("Ranger", 57, 60),
        ("Rogue", 61, 64),
        ("Sorcerer", 64, 67),
        ("Warlock", 70, 72),
        ("Wizard", 77, 79),
    ]
    opts: list[dict] = []
    for cls_nm, p1, p2 in ranges:
        st = _extract_srd_stream(doc, p1, p2, header_y=45.0)
        # Start strictly at "<Class> Class Features"
        s_i = next(
            (i for i, ln in enumerate(st) if "GillSans" in ln.font and f"{cls_nm.lower()} class features" in ln.text.lower()),
            None,
        )
        if s_i is None:
            continue
        # Stop at Subclass / Spell List / Eldritch Invocation Options / next Class H1
        e_i = len(st)
        for j in range(s_i + 1, len(st)):
            ln = st[j]
            if "GillSans" in ln.font and ln.size >= 13.5:
                tl = ln.text.lower()
                if (
                    "subclass:" in tl
                    or "spell list" in tl
                    or "eldritch invocation" in tl
                    or ln.size >= 16.0
                ):
                    e_i = j
                    break
        sub = st[s_i + 1 : e_i]
        # Every SRD 5.2 class feature heading starts with "Level N: ..." in GillSans-SemiBold 12pt
        feat_starts = [
            (ln.text.strip(), i)
            for i, ln in enumerate(sub)
            if "GillSans-SemiBold" in ln.font and 11.0 <= ln.size <= 13.0 and re.match(r"^Level\s+\d+:", ln.text, re.I)
        ]
        for idx_i, (raw_hdr, fs_i) in enumerate(feat_starts):
            fe_i = feat_starts[idx_i + 1][1] if idx_i + 1 < len(feat_starts) else len(sub)
            # Clean "Level 1: Rage" -> name="Rage", level="Level 1"
            m = re.match(r"^(Level\s+\d+):\s*(.+)$", raw_hdr, re.I)
            lvl_lbl = m.group(1) if m else ""
            feat_nm = m.group(2).strip() if m else raw_hdr
            if feat_nm.lower() in _SKIP_HEADINGS or feat_nm.lower() == "epic boon" or "subclass" in feat_nm.lower():
                continue
            md_body = _lines_to_md(sub[fs_i + 1 : fe_i], subhead_size=11.0)
            if len(md_body) < 40:
                continue
            md = f"**Class:** {cls_nm} ({lvl_lbl})\n\n{md_body}"
            opts.append(_make_option(feat_nm, "feature", "Class Feature", md, ref, requirement=cls_nm))
    return opts


def extract_srd51_class_features() -> list[dict]:
    doc = pymupdf.open(str(SRD51_PDF))
    ref = "SRD 5.1"
    # (Class, start_pg, stop_pg, stop_heading_lower)
    ranges = [
        ("Barbarian", 8, 10, "primal paths"),
        ("Bard", 11, 14, "bard colleges"),
        ("Cleric", 15, 18, "divine domains"),
        ("Druid", 19, 23, "druid circles"),
        ("Fighter", 24, 25, "martial archetypes"),
        ("Monk", 26, 29, "monastic traditions"),
        ("Paladin", 30, 34, "sacred oaths"),
        ("Ranger", 35, 38, "ranger archetypes"),
        ("Rogue", 39, 41, "roguish archetypes"),
        ("Sorcerer", 42, 45, "sorcerous origins"),
        ("Warlock", 46, 48, "otherworldly patrons"),
        ("Wizard", 52, 55, "arcane traditions"),
    ]
    opts: list[dict] = []
    for cls_nm, p1, p2, stop_h in ranges:
        st = _extract_srd_stream(doc, p1, p2, footer_y=735.0, header_y=45.0)
        # Start after "Equipment" inside Class Features
        cf_i = next((i for i, ln in enumerate(st) if "GillSans" in ln.font and ln.text.lower() == "class features"), 0)
        eq_i = next((i for i in range(cf_i + 1, len(st)) if "GillSans" in st[i].font and st[i].text.lower() == "equipment"), cf_i)
        # Stop at subclass section heading (e.g. "Primal Paths", "Martial Archetypes", "Eldritch Invocations")
        end_i = len(st)
        for j in range(eq_i + 1, len(st)):
            ln = st[j]
            if "GillSans" in ln.font and ln.size >= 13.0 and (ln.text.lower() == stop_h or ln.size >= 18.0):
                end_i = j
                break
        sub = st[eq_i + 1 : end_i]
        # Skip equipment bullet list lines until first GillSans-SemiBold 12-14pt feature heading
        feat_starts = [
            (ln.text.strip(), i)
            for i, ln in enumerate(sub)
            if "GillSans-SemiBold" in ln.font and 11.5 <= ln.size <= 14.5
        ]
        for idx_i, (feat_nm, fs_i) in enumerate(feat_starts):
            fl = feat_nm.lower()
            if fl in _SKIP_HEADINGS or fl.startswith(("the ", "table", "your ", "pact boon")) and fl != "pact boon":
                continue
            if fl in {"cantrips", "spell slots", "spells known of 1st level and higher", "spellcasting ability", "ritual casting", "spellcasting focus", "preparing and casting spells", "spellbook", "learning spells of 1st level and higher"}:
                continue
            fe_i = feat_starts[idx_i + 1][1] if idx_i + 1 < len(feat_starts) else len(sub)
            md_body = _lines_to_md(sub[fs_i + 1 : fe_i], subhead_size=10.5)
            if len(md_body) < 40:
                continue
            md = f"**Class:** {cls_nm}\n\n{md_body}"
            opts.append(_make_option(feat_nm, "feature", "Class Feature", md, ref, requirement=cls_nm))
    return opts


def main() -> None:
    s51 = extract_srd51_class_features()
    _dedup_and_write(
        REPO_ROOT / "data" / "dnd5e" / "class_features_srd51.json",
        "Dungeons & Dragons 5e",
        s51,
        REPO_ROOT / "data" / "dnd5e" / "character_options_srd51.json",
    )

    s52 = extract_srd52_class_features()
    _dedup_and_write(
        REPO_ROOT / "data" / "dnd2024" / "class_features_srd52.json",
        "Dungeons & Dragons 5e (2024)",
        s52,
        REPO_ROOT / "data" / "dnd2024" / "character_options_srd52.json",
    )


if __name__ == "__main__":
    main()
