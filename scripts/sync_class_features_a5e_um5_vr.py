"""Extract Core Class Features (and A5e AG Core Archetypes) for:
- Level Up: A5e (Adventurer's Guide v2a -> data/a5e/class_features_and_archetypes_ag.json)
- Voidrunner (Voidrunner's Codex -> data/voidrunner/class_features_vrc.json)
- Ultramodern5 (Martial Manual -> data/um5/class_features_martial_manual.json)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf

from scripts.sync_um5_martial_manual import (
    PDF_PATH as UM5_MM_PDF,
    _extract_stream as _um5_extract_stream,
    _lines_to_markdown as _um5_lines_to_md,
    _norm_key as _um5_norm_key,
    _toc_children as _um5_toc_children,
)
from scripts.sync_voidrunner_pdf_options import (
    VRC_PDF,
    _extract_stream as _en_extract_stream,
    _lines_to_md as _en_lines_to_md,
    _make_option,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
A5E_AG_PDF = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up\Level_Up_Adventurers_Guide_v2a.pdf")

_BOILERPLATE_SKIP = {
    "hit points",
    "proficiencies",
    "equipment",
    "ability score improvement",
    "class features",
    "archetype",
    "suggested equipment",
    "creating an adept",
    "creating a bard",
    "creating a berserker",
    "creating a cleric",
    "creating a druid",
    "creating a fighter",
    "creating a herald",
    "creating a marshal",
    "creating a ranger",
    "creating a rogue",
    "creating a sorcerer",
    "creating a warlock",
    "creating a wizard",
}


def _load_existing_ability_names(sys_dir: Path, skip_file: str) -> set[tuple[str, str]]:
    """Collect existing `(name.lower(), reference.lower())` across all `kind=abilities` files in `sys_dir`."""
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
    existing = _load_existing_ability_names(path.parent, path.name)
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


# ---------------------------------------------------------------------------
# 1. Level Up: A5e Adventurer's Guide (13 Core Classes: Features + Archetypes)
# ---------------------------------------------------------------------------


def extract_a5e_ag() -> list[dict]:
    doc = pymupdf.open(str(A5E_AG_PDF))
    ref = "A5e AG"
    # (Class, start_pg, end_pg_inclusive)
    classes = [
        ("Adept", 110, 121),
        ("Bard", 124, 137),
        ("Berserker", 140, 149),
        ("Cleric", 152, 168),
        ("Druid", 170, 185),
        ("Fighter", 187, 198),
        ("Herald", 200, 212),
        ("Marshal", 214, 224),
        ("Ranger", 226, 237),
        ("Rogue", 239, 251),
        ("Sorcerer", 254, 268),
        ("Warlock", 271, 288),
        ("Wizard", 291, 307),
    ]
    opts: list[dict] = []

    for cls_nm, p1, p2 in classes:
        st = _en_extract_stream(doc, p1, p2)
        # Find "EQUIPMENT" (start of actual features after boilerplate) and "<CLASS> ARCHETYPES"
        eq_i = next((i for i, ln in enumerate(st) if "RogueSansCond-Medium" in ln.font and ln.text.strip().lower() == "equipment"), 0)
        arch_i = next(
            (i for i, ln in enumerate(st) if "RogueSans" in ln.font and ln.size >= 22.0 and f"{cls_nm.lower()} archetypes" in ln.text.lower()),
            len(st),
        )

        # A. Class Features (between Equipment and Archetypes)
        cf_slice = st[eq_i + 1 : arch_i]
        # Skip equipment bullet items before first RogueSansCond-Medium 18-21pt heading
        cf_starts = [
            (ln.text.strip(), i)
            for i, ln in enumerate(cf_slice)
            if "RogueSansCond-Medium" in ln.font and 17.5 <= ln.size <= 21.0
        ]
        for idx_i, (nm, s_i) in enumerate(cf_starts):
            nl = nm.lower()
            if nl in _BOILERPLATE_SKIP or nl.startswith(("table:", "sidebar:", "the ", f"{cls_nm.lower()} archetype")):
                continue
            e_i = cf_starts[idx_i + 1][1] if idx_i + 1 < len(cf_starts) else len(cf_slice)
            md_body = _en_lines_to_md(cf_slice[s_i + 1 : e_i], subhead_min=15.0)
            if len(md_body) < 40:
                continue
            md = f"**Class:** {cls_nm}\n\n{md_body}"
            opts.append(_make_option(nm, "feature", "Class Feature", md, ref, requirement=cls_nm))

        # B. Core Archetypes (after "<CLASS> ARCHETYPES", stopping before Spell List)
        if arch_i < len(st):
            ar_slice = st[arch_i + 1 :]
            ar_starts = [
                (ln.text.strip(), i)
                for i, ln in enumerate(ar_slice)
                if "RogueSansCond-Medium" in ln.font and 17.5 <= ln.size <= 21.0
            ]
            for idx_i, (nm, s_i) in enumerate(ar_starts):
                nl = nm.lower()
                if nl in _BOILERPLATE_SKIP or nl.startswith(("table:", "sidebar:", "suggested ")) or re.match(
                    r"^(cantrips|\d+(?:st|nd|rd|th)-level|expanded spell list|.*spell list)$", nl
                ):
                    continue
                e_i = ar_starts[idx_i + 1][1] if idx_i + 1 < len(ar_starts) else len(ar_slice)
                md_body = _en_lines_to_md(ar_slice[s_i + 1 : e_i], subhead_min=15.0)
                if len(md_body) < 200:
                    continue
                md = f"**Class:** {cls_nm}\n\n{md_body}"
                opts.append(_make_option(f"{nm} ({cls_nm})", "archetype", "Archetype", md, ref, requirement=cls_nm))

    return opts


# ---------------------------------------------------------------------------
# 2. Voidrunner's Codex (5 Classes: Core Class Features)
# ---------------------------------------------------------------------------


def extract_vrc_class_features() -> list[dict]:
    doc = pymupdf.open(str(VRC_PDF))
    ref = "Voidrunner's Codex"
    classes = [
        ("Psion", 77, 82),
        ("Psyknight", 88, 95),
        ("Scientist", 101, 113),
        ("Scout", 121, 130),
        ("Trooper", 139, 146),
    ]
    opts: list[dict] = []

    for cls_nm, p1, p2 in classes:
        st = _en_extract_stream(doc, p1, p2)
        eq_i = next((i for i, ln in enumerate(st) if "RogueSansCond-Medium" in ln.font and ln.text.strip().lower() == "equipment"), 0)
        arch_i = next(
            (i for i, ln in enumerate(st) if "RogueSans" in ln.font and ln.size >= 24.0 and f"{cls_nm.lower()} archetypes" in ln.text.lower()),
            len(st),
        )
        cf_slice = st[eq_i + 1 : arch_i]
        cf_starts = [
            (ln.text.strip(), i)
            for i, ln in enumerate(cf_slice)
            if "RogueSansCond-Medium" in ln.font and 17.5 <= ln.size <= 21.0
        ]
        for idx_i, (nm, s_i) in enumerate(cf_starts):
            nl = nm.lower()
            if nl in _BOILERPLATE_SKIP or nl.startswith(("table:", "sidebar:", f"{cls_nm.lower()} archetype")):
                continue
            e_i = cf_starts[idx_i + 1][1] if idx_i + 1 < len(cf_starts) else len(cf_slice)
            md_body = _en_lines_to_md(cf_slice[s_i + 1 : e_i], subhead_min=13.5)
            if len(md_body) < 40:
                continue
            md = f"**Class:** {cls_nm}\n\n{md_body}"
            opts.append(_make_option(nm, "feature", "Class Feature", md, ref, requirement=cls_nm))

    return opts


# ---------------------------------------------------------------------------
# 3. Ultramodern5 Martial Manual (17 Classes: Core Class Features)
# ---------------------------------------------------------------------------


def extract_um5_class_features() -> list[dict]:
    doc = pymupdf.open(str(UM5_MM_PDF))
    toc = doc.get_toc()
    ref = "UM5 Martial Manual"
    cls_toc = [(t, p) for t, p in _um5_toc_children(toc, "Classes", 1) if t != "Multiclassing"]

    # Gather level-3 feature TOC entries per class
    cls_feats: dict[str, list[tuple[str, int]]] = {}
    cur_cls = None
    in_classes = False
    for lvl, title, pg in toc:
        t = title.strip()
        if lvl == 1 and t == "Classes":
            in_classes = True
            continue
        if in_classes and lvl == 1:
            break
        if in_classes and lvl == 2:
            cur_cls = t if t != "Multiclassing" else None
            if cur_cls:
                cls_feats[cur_cls] = []
        elif in_classes and lvl == 3 and cur_cls:
            tl = t.lower()
            if tl in {"class features", "ability score improvement", "archetype", "level progression"} or tl.startswith("playing "):
                continue
            cls_feats[cur_cls].append((t, pg))

    opts: list[dict] = []
    for i, (cls_nm, start_pg) in enumerate(cls_toc):
        end_pg = cls_toc[i + 1][1] if i + 1 < len(cls_toc) else 153
        expected = cls_feats.get(cls_nm, [])
        if not expected:
            continue
        st = _um5_extract_stream(doc, start_pg, end_pg, skip_wide_tables=True)
        # Trim stream to this class's H1 -> next class's H1
        next_nk = _um5_norm_key(cls_toc[i + 1][0]) if i + 1 < len(cls_toc) else ""
        s_cls = next((idx for idx, ln in enumerate(st) if ln.kind == "h1" and _um5_norm_key(ln.text) == _um5_norm_key(cls_nm)), 0)
        e_cls = len(st)
        if next_nk:
            for idx in range(s_cls + 1, len(st)):
                if st[idx].kind == "h1" and _um5_norm_key(st[idx].text) == next_nk:
                    e_cls = idx
                    break
        sub = st[s_cls + 1 : e_cls]

        # Match each TOC feature sequentially to its H2 heading
        matches: list[tuple[str, int]] = []
        cursor = 0
        for feat_nm, f_pg in expected:
            fnk = _um5_norm_key(feat_nm)
            found = None
            for idx in range(cursor, len(sub)):
                ln = sub[idx]
                if ln.page < f_pg - 1:
                    continue
                if ln.page > f_pg + 2:
                    break
                if ln.kind in {"h2", "h3"} and (_um5_norm_key(ln.text) == fnk or _um5_norm_key(ln.text).startswith(fnk + " ")):
                    found = idx
                    break
            if found is not None:
                matches.append((feat_nm, found))
                cursor = found + 1

        for mi, (feat_nm, fs_i) in enumerate(matches):
            fe_i = matches[mi + 1][1] if mi + 1 < len(matches) else len(sub)
            md_body = _um5_lines_to_md(sub[fs_i + 1 : fe_i], h2_level="###", h3_level="####")
            if len(md_body) < 40:
                continue
            md = f"**Class:** {cls_nm}\n\n{md_body}"
            opts.append(_make_option(feat_nm, "feature", "Class Feature", md, ref, requirement=cls_nm))

    return opts


def main() -> None:
    a5e_items = extract_a5e_ag()
    _dedup_and_write(
        REPO_ROOT / "data" / "a5e" / "class_features_and_archetypes_ag.json",
        "Level Up: Advanced 5e",
        a5e_items,
    )

    vr_items = extract_vrc_class_features()
    _dedup_and_write(
        REPO_ROOT / "data" / "voidrunner" / "class_features_vrc.json",
        "Voidrunner",
        vr_items,
    )

    um5_items = extract_um5_class_features()
    _dedup_and_write(
        REPO_ROOT / "data" / "um5" / "class_features_martial_manual.json",
        "Ultramodern 5e",
        um5_items,
    )


if __name__ == "__main__":
    main()
