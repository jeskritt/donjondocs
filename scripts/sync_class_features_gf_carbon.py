"""Extract Class Features and Subclasses/Archetypes for GeneFunk 2090 and Carbon 2185.

Produces:
- data/genefunk/class_features_genefunk.json (8 Classes' features + 21 Subclasses)
- data/carbon/class_features_carbon.json     (6 Classes' features + Subclasses)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf

from scripts.sync_genefunk_and_carbon_options import (
    CARBON_CRB,
    GF_CRB,
    REF_CARBON_CRB,
    REF_GF_CRB,
    _carbon_extract_stream,
    _carbon_lines_to_md,
    _clean,
    _gf_extract_stream,
    _gf_lines_to_md,
    _make_option,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

_SKIP_GF = {
    "class features",
    "ability score improvement",
    "hit points",
    "proficiencies",
    "equipment",
}

_SKIP_CARBON = {
    "character improvement",
    "class features",
    "hit points",
    "proficiencies",
    "equipment",
    "starting equipment",
    "daimyo focus",
    "doc specialization",
    "enforcer specialization",
    "hacker specialization",
    "investigator specialization",
    "scoundrel specialization",
}


def _load_existing(sys_dir: Path, skip_file: str) -> set[tuple[str, str]]:
    seen: set[tuple[str, str]] = set()
    for f in sys_dir.glob("*.json"):
        if f.name == skip_file:
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("kind") in {"abilities", "shadow_amps"}:
            for it in d.get("items", []):
                seen.add((it["name"].strip().lower(), (it.get("reference") or "").strip().lower()))
    return seen


def _dedup_and_write(path: Path, style: str, items: list[dict]) -> None:
    existing = _load_existing(path.parent, path.name)
    name_counts: dict[str, int] = {}
    for it in items:
        lk = it["name"].strip().lower()
        name_counts[lk] = name_counts.get(lk, 0) + 1

    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for it in items:
        nm = it["name"].strip()
        ref = (it.get("reference") or "").strip()
        req = it["features"]["requirement"]
        if name_counts[nm.lower()] > 1 or (nm.lower(), ref.lower()) in existing:
            if req and not nm.lower().endswith(f"({req.lower()})"):
                nm = f"{nm} ({req})"
                it["name"] = nm
        k = (nm.lower(), ref.lower())
        if k in seen or k in existing:
            continue
        seen.add(k)
        out.append(it)

    kind_order = {"archetype": 0, "feature": 1}
    out.sort(key=lambda o: (kind_order.get(o["features"]["option_kind"], 9), o["features"]["requirement"].lower(), o["name"].lower()))
    path.write_text(
        json.dumps({"style": style, "kind": "abilities", "items": out}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {path.relative_to(REPO_ROOT)}: {len(out)} entries")


def extract_genefunk_classes() -> list[dict]:
    doc = pymupdf.open(str(GF_CRB))
    toc = doc.get_toc()
    # Collect classes & their level-3 subclass TOC entries
    classes: list[tuple[str, int, int, list[tuple[str, int]]]] = []
    cls_raw: list[tuple[str, int, list[tuple[str, int]]]] = []
    in_ch3 = False
    for lvl, title, pg in toc:
        t = _clean(title)
        if lvl == 1 and "classes" in t.lower():
            in_ch3 = True
            continue
        if in_ch3 and lvl == 1:
            break
        if in_ch3 and lvl == 2 and t not in {"Class Summary Table", "Contacts"}:
            cls_raw.append((t, pg, []))
        elif in_ch3 and lvl == 3 and cls_raw:
            cls_raw[-1][2].append((t, pg))

    for i, (nm, p1, subs) in enumerate(cls_raw):
        p2 = cls_raw[i + 1][1] - 1 if i + 1 < len(cls_raw) else 117
        classes.append((nm, p1, p2, subs))

    opts: list[dict] = []
    for cls_nm, p1, p2, subs in classes:
        st = _gf_extract_stream(doc, p1, p2)
        # Filter out side-tab margin text ("HCapsule-Black" 8.0pt chapter index tabs)
        st = [ln for ln in st if not (ln.font == "HCapsule-Black" and ln.size <= 9.0)]

        # Find start of first subclass (either first TOC subclass heading or HCapsule-SemiExpanded subclass banner)
        first_sub_pg = subs[0][1] if subs else p2 + 1
        sub_names_l = {s.lower() for s, _ in subs if s.lower() != "bujutsu training"}

        # Locate Equipment / Class Features start
        eq_i = next((i for i, ln in enumerate(st) if "TisaPro-Bold" in ln.font and ln.text.strip().lower() == "equipment"), 0)

        # Find where subclasses start
        sub_start_i = len(st)
        for i in range(eq_i + 1, len(st)):
            ln = st[i]
            if ln.page >= first_sub_pg - 1 and "SC700" in ln.font and ln.text.strip().lower() in sub_names_l:
                sub_start_i = i
                break

        # A. Core Class Features (SC700 headings between Equipment and sub_start_i)
        cf_slice = st[eq_i + 1 : sub_start_i]
        cf_starts = [(ln.text.strip(), i) for i, ln in enumerate(cf_slice) if "SC700" in ln.font]
        for idx_i, (nm, s_i) in enumerate(cf_starts):
            nl = nm.lower()
            if nl in _SKIP_GF or nl.startswith(("creating a ", "quick build", "multiclassing", "table")):
                continue
            e_i = cf_starts[idx_i + 1][1] if idx_i + 1 < len(cf_starts) else len(cf_slice)
            md_body = _gf_lines_to_md(cf_slice[s_i + 1 : e_i], skip_h_fonts={"SC700"})
            if len(md_body) < 40:
                continue
            md = f"**Class:** {cls_nm}\n\n{md_body}"
            opts.append(_make_option(nm, "feature", "Class Feature", md, REF_GF_CRB, requirement=cls_nm))

        # B. Subclasses (from sub_start_i to end of class)
        if sub_start_i < len(st):
            sc_slice = st[sub_start_i:]
            sc_starts = [
                (ln.text.strip(), i)
                for i, ln in enumerate(sc_slice)
                if "SC700" in ln.font and ln.text.strip().lower() in sub_names_l
            ]
            for idx_i, (nm, s_i) in enumerate(sc_starts):
                e_i = sc_starts[idx_i + 1][1] if idx_i + 1 < len(sc_starts) else len(sc_slice)
                md_body = _gf_lines_to_md(sc_slice[s_i + 1 : e_i], skip_h_fonts={"SC700"})
                if len(md_body) < 120:
                    continue
                md = f"**Class:** {cls_nm}\n\n{md_body}"
                opts.append(_make_option(f"{nm} ({cls_nm})", "archetype", "Subclass", md, REF_GF_CRB, requirement=cls_nm))

        # C. Samurai Bujutsu Training modular techniques (TisaPro-Bold 11pt under "Bujutsu Training")
        if cls_nm.lower() == "samurai":
            buj_i = next(
                (i for i, ln in enumerate(st) if "SemiExpanded" in ln.font and "bujutsu training" in ln.text.lower()),
                None,
            )
            if buj_i is not None:
                buj_slice = st[buj_i + 1 :]
                # Stop at SC700 ("Ability Score Improvement", "Extra Attack", etc.) or Quick Build sidebar
                tech_starts: list[tuple[str, int]] = []
                for idx_b, ln in enumerate(buj_slice):
                    if ln.font == "TisaPro-Bold" and 10.5 <= ln.size <= 11.8:
                        nm = ln.text.strip()
                        if nm and not nm.lower().startswith(("prerequisite", "table")):
                            tech_starts.append((nm, idx_b))
                for idx_t, (nm, s_i) in enumerate(tech_starts):
                    e_i = tech_starts[idx_t + 1][1] if idx_t + 1 < len(tech_starts) else len(buj_slice)
                    # Trim at any SC700 or TisaSansPro-Bold Quick Build box inside the slice
                    chunk: list = []
                    for ln in buj_slice[s_i + 1 : e_i]:
                        if "SC700" in ln.font or ("TisaSansPro" in ln.font and ln.size >= 12.0) or "quick build" in ln.text.lower():
                            break
                        if "TisaSansPro-Bold" in ln.font and ln.text.strip().startswith(("Genome:", "Class:", "Background:", "Saving Throws:", "STR", "HP:", "Speed:", "AC:", "DR:", "Skill Proficiencies:", "Attacks:", "Equipment:")):
                            break
                        chunk.append(ln)
                    md_body = _gf_lines_to_md(chunk, skip_h_fonts={"SC700"})
                    if len(md_body) < 35:
                        continue
                    md = f"**Class:** Samurai — Bujutsu Training\n\n{md_body}"
                    opts.append(_make_option(nm, "feature", "Class Feature", md, REF_GF_CRB, requirement="Samurai"))

    return opts


def extract_carbon_classes() -> list[dict]:
    doc = pymupdf.open(str(CARBON_CRB))
    classes = [
        ("Daimyo", 30, 32),
        ("Doc", 33, 36),
        ("Enforcer", 37, 41),
        ("Hacker", 42, 47),
        ("Investigator", 48, 51),
        ("Scoundrel", 52, 55),
    ]
    opts: list[dict] = []

    for cls_nm, p1, p2 in classes:
        st = _carbon_extract_stream(doc, p1, p2)
        # Subclasses are FuturaStd-Book ~24pt (excluding the 47pt class banner)
        sub_starts = [
            (ln.text.strip(), i)
            for i, ln in enumerate(st)
            if "Futura" in ln.font and 21.0 <= ln.size <= 32.0 and ln.text.strip().upper() != cls_nm.upper()
        ]
        first_sub_i = sub_starts[0][1] if sub_starts else len(st)

        # A. Core Class Features: Futura 16-20pt before first_sub_i
        cf_slice = st[:first_sub_i]
        cf_starts = [
            (ln.text.strip(), i)
            for i, ln in enumerate(cf_slice)
            if "Futura" in ln.font and 16.0 <= ln.size <= 20.5
        ]
        for idx_i, (nm_up, s_i) in enumerate(cf_starts):
            nl = nm_up.lower()
            if nl in _SKIP_CARBON or nl.startswith(("creating a ", "the ", "table")):
                continue
            e_i = cf_starts[idx_i + 1][1] if idx_i + 1 < len(cf_starts) else len(cf_slice)
            md_body = _carbon_lines_to_md(cf_slice[s_i + 1 : e_i])
            if len(md_body) < 40:
                continue
            nm = nm_up.title()
            md = f"**Class:** {cls_nm}\n\n{md_body}"
            opts.append(_make_option(nm, "feature", "Class Feature", md, REF_CARBON_CRB, requirement=cls_nm))

        # B. Subclasses (24pt Futura headings)
        for idx_i, (nm_up, s_i) in enumerate(sub_starts):
            nl = nm_up.lower()
            if nl.startswith(("the ", "table", "exploits", "programs")):
                continue
            e_i = sub_starts[idx_i + 1][1] if idx_i + 1 < len(sub_starts) else len(st)
            md_body = _carbon_lines_to_md(st[s_i + 1 : e_i])
            if len(md_body) < 120:
                continue
            nm = nm_up.title()
            md = f"**Class:** {cls_nm}\n\n{md_body}"
            opts.append(_make_option(f"{nm} ({cls_nm})", "archetype", "Subclass", md, REF_CARBON_CRB, requirement=cls_nm))

    return opts


def main() -> None:
    gf = extract_genefunk_classes()
    _dedup_and_write(
        REPO_ROOT / "data" / "genefunk" / "class_features_genefunk.json",
        "GeneFunk 2090",
        gf,
    )

    cb = extract_carbon_classes()
    _dedup_and_write(
        REPO_ROOT / "data" / "carbon" / "class_features_carbon.json",
        "Carbon 2185",
        cb,
    )


if __name__ == "__main__":
    main()
