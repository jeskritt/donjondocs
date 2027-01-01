"""Extract verified Level Up: A5e & Voidrunner Character Options from Foundry VTT packs.

Produces:
- data/a5e/character_options_foundry.json       (A5e Feats, Heritages, Paragon Gifts, Cultures, Backgrounds from owned official + 3rd-party books)
- data/voidrunner/character_options_vrc.json    (Voidrunner's Codex Heritages, Paragon Gifts, Cultures, Backgrounds — Feats/ASM merged separately)
"""

from __future__ import annotations

import html as html_lib
import json
import re
from pathlib import Path

FOUNDRY_PACKS = Path(
    r"C:\Users\jeskr\.gemini\antigravity-cli\brain\9dd4a58d-1931-45ae-b31e-470aaa042c6f\scratch\foundry_a5e\packs"
)
REPO_ROOT = Path(__file__).resolve().parents[1]

# Map owned Foundry A5e source keys to canonical DonjonDocs reference book names
A5E_OWNED_SOURCES: dict[str, str] = {
    "adventurersGuide": "A5e AG",
    "dungeonDelversGuide": "A5e DDG",
    "trialsAndTreasures": "A5e T&T",
    "toSaveAKingdom": "A5e To Save A Kingdom",
    "planestridersJournal": "A5e Planestrider",
    "secretsOfTheTome": "A5e SotT",
    "moarComplete": "MoAR Complete",
    "martialArtistry": "Martial Artistry",
    "mysteriousAndMarvelousMiscellanea": "A5e MMM",
    "paranormalPower": "A5e Paranormal Power",
    "secretsOfTheSelkies": "A5e Secrets of the Selkies",
}


def _resolve_a5e_ref(raw_src: str) -> str | None:
    if raw_src in A5E_OWNED_SOURCES:
        return A5E_OWNED_SOURCES[raw_src]
    if re.fullmatch(r"gpg\d+", raw_src):
        return "A5e GPG"
    return None


def _build_uuid_lookup() -> tuple[dict[str, str], dict[str, dict]]:
    """Build `_id -> name` and `_id -> full doc` maps across relevant Foundry packs."""
    id_to_name: dict[str, str] = {}
    id_to_doc: dict[str, dict] = {}
    for pack_name in (
        "feats", "backgrounds", "backgroundFeatures", "cultures", "cultureFeatures",
        "heritages", "heritageFeatures", "paragonGifts", "spells", "maneuvers",
        "adventuringGear", "classes", "destinies", "destinyFeatures",
    ):
        pdir = FOUNDRY_PACKS / pack_name
        if not pdir.is_dir():
            continue
        for f in pdir.glob("*.json"):
            try:
                j = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            doc_id = j.get("_id")
            if doc_id:
                id_to_name[doc_id] = j.get("name") or ""
                if pack_name in {"backgroundFeatures", "cultureFeatures", "heritageFeatures"}:
                    id_to_doc[doc_id] = j
    return id_to_name, id_to_doc


def _html_to_md(raw: str | None, id_to_name: dict[str, str]) -> str:
    if not raw:
        return ""
    s = str(raw)
    # Resolve Foundry @UUID[...]{Label} and @UUID[...Item.ID]
    s = re.sub(r"@UUID\[[^\]]+\]\{([^}]+)\}", r"\1", s)

    def _repl_uuid(m: re.Match) -> str:
        uid = m.group(1).rsplit(".", 1)[-1]
        return id_to_name.get(uid, "")

    s = re.sub(r"@UUID\[([^\]]+)\]", _repl_uuid, s)
    s = re.sub(r"@Compendium\[[^\]]+\]\{([^}]+)\}", r"\1", s)
    s = re.sub(r"@Compendium\[[^\]]+\]", "", s)
    s = re.sub(r"\[\[/r(?:oll)?\s+([^\]]+?)\]\]", r"\1", s, flags=re.I)
    s = re.sub(r"\[\[([^\]]+?)\]\]", r"\1", s)

    # Convert simple HTML tables to Markdown
    def _conv_table(tm: re.Match) -> str:
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", tm.group(0), re.I | re.S)
        if not rows:
            return ""
        md_rows = []
        for idx, rhtml in enumerate(rows):
            cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", rhtml, re.I | re.S)
            clean_cells = [re.sub(r"\s+", " ", _html_to_md(c, id_to_name)).strip().replace("|", "\\|") for c in cells]
            if not clean_cells:
                continue
            md_rows.append("| " + " | ".join(clean_cells) + " |")
            if idx == 0:
                md_rows.append("|" + "|".join(["---"] * len(clean_cells)) + "|")
        return "\n\n" + "\n".join(md_rows) + "\n\n"

    s = re.sub(r"<table[^>]*>.*?</table>", _conv_table, s, flags=re.I | re.S)
    s = re.sub(r"<hr[^>]*>", "\n\n", s, flags=re.I)
    s = re.sub(
        r"<h[1-6][^>]*>(.*?)</h[1-6]>",
        lambda m: "\n\n### " + re.sub(r"<[^>]+>", "", m.group(1)).strip() + "\n\n",
        s,
        flags=re.I | re.S,
    )
    s = re.sub(r"<li[^>]*>(.*?)</li>", lambda m: f"\n- {m.group(1).strip()}", s, flags=re.I | re.S)
    s = re.sub(r"</?(?:ul|ol)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<p[^>]*>", "\n\n", s, flags=re.I)
    s = re.sub(r"</p>", "", s, flags=re.I)
    s = re.sub(
        r"<(?:strong|b)[^>]*>(.*?)</(?:strong|b)>",
        lambda m: f"**{m.group(1).strip()}**" if m.group(1).strip() else "",
        s,
        flags=re.I | re.S,
    )
    s = re.sub(
        r"<(?:em|i)[^>]*>(.*?)</(?:em|i)>",
        lambda m: f"*{m.group(1).strip()}*" if m.group(1).strip() else "",
        s,
        flags=re.I | re.S,
    )
    s = re.sub(r"<[^>]+>", "", s)
    s = html_lib.unescape(s)
    s = s.replace("\u00a0", " ").replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"\*\*\s+\*\*", " ", s)
    s = re.sub(r"\*\*\*\*", "", s)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.splitlines()]
    out_lines: list[str] = []
    for ln in lines:
        if not ln:
            if out_lines and out_lines[-1] != "":
                out_lines.append("")
        else:
            out_lines.append(ln)
    out = "\n".join(out_lines)
    out = re.sub(r"(?m)(^- [^\n]+)\n\n(?=- )", r"\1\n", out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def _append_granted_features_if_sparse(doc: dict, body_md: str, id_to_name: dict[str, str], id_to_doc: dict[str, dict]) -> str:
    """If a background/culture/heritage description omits its granted feature text, append granted feature bodies."""
    grants = (doc.get("system") or {}).get("grants") or {}
    extra_sections: list[str] = []
    low_body = body_md.lower()
    for g in grants.values():
        if not isinstance(g, dict) or g.get("grantType") != "feature":
            continue
        feats = g.get("features") or {}
        uuids: list[str] = []
        for bucket in ("base", "options"):
            for item in feats.get(bucket) or []:
                if isinstance(item, dict) and item.get("uuid"):
                    uuids.append(item["uuid"])
                elif isinstance(item, str):
                    uuids.append(item)
        for u in uuids:
            fid = u.rsplit(".", 1)[-1]
            fdoc = id_to_doc.get(fid)
            if not fdoc:
                continue
            fnm = (fdoc.get("name") or "").strip()
            if not fnm or fnm.lower() in low_body:
                continue
            fmd = _html_to_md((fdoc.get("system") or {}).get("description"), id_to_name)
            if fmd:
                extra_sections.append(f"**{fnm}.** {fmd}")
    if extra_sections:
        return (body_md + "\n\n" + "\n\n".join(extra_sections)).strip()
    return body_md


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


def extract_packs() -> tuple[list[dict], list[dict]]:
    id_to_name, id_to_doc = _build_uuid_lookup()
    a5e_items: list[dict] = []
    vr_items: list[dict] = []

    pack_specs = [
        ("feats", "feat", "Feat"),
        ("heritages", "heritage", "Heritage"),
        ("paragonGifts", "heritage", "Paragon Gift"),
        ("cultures", "culture", "Culture"),
        ("backgrounds", "background", "Background"),
    ]

    for pack_dir, opt_kind, opt_cat in pack_specs:
        pdir = FOUNDRY_PACKS / pack_dir
        if not pdir.is_dir():
            continue
        for f in sorted(pdir.glob("*.json")):
            j = json.loads(f.read_text(encoding="utf-8"))
            name = (j.get("name") or "").strip()
            if not name:
                continue
            sysd = j.get("system") or {}
            src = sysd.get("source")
            if isinstance(src, dict):
                src = src.get("book") or ""
            src = str(src or "").strip()

            is_vr = src == "voidrunnersCodex"
            a5e_ref = None if is_vr else _resolve_a5e_ref(src)
            if not is_vr and a5e_ref is None:
                continue

            body_md = _html_to_md(sysd.get("description"), id_to_name)
            if pack_dir in {"backgrounds", "cultures", "heritages"}:
                body_md = _append_granted_features_if_sparse(j, body_md, id_to_name, id_to_doc)
            if not body_md:
                continue

            prereq = str(sysd.get("prerequisite") or "").strip()
            if prereq.lower() in {"none", "-", "—"}:
                prereq = ""
            # Distinguish A5e Synergy Feats if mentioned in text/prereq
            cat = opt_cat
            if pack_dir == "feats" and ("synergy" in prereq.lower() or "levels in" in prereq.lower()):
                cat = "Synergy Feat"

            ref = "Voidrunner's Codex" if is_vr else a5e_ref
            entry = _make_option(name, opt_kind, cat, body_md, ref, requirement=prereq)
            if is_vr:
                vr_items.append(entry)
            else:
                a5e_items.append(entry)

    return _dedup_and_sort(a5e_items), _dedup_and_sort(vr_items)


def _dedup_and_sort(items: list[dict]) -> list[dict]:
    # Disambiguate collisions within the same (name, reference) across categories
    by_nr: dict[tuple[str, str], list[dict]] = {}
    for it in items:
        key = (it["name"].lower(), it["reference"].lower())
        by_nr.setdefault(key, []).append(it)
    out: list[dict] = []
    seen_final: set[tuple[str, str]] = set()
    for group in by_nr.values():
        if len(group) == 1:
            out.append(group[0])
            seen_final.add((group[0]["name"].lower(), group[0]["reference"].lower()))
        else:
            # Prefer disambiguating by category if different kinds, else keep longest
            cats = {g["features"]["option_category"] for g in group}
            if len(cats) > 1:
                for g in group:
                    g["name"] = f"{g['name']} ({g['features']['option_category']})"
                    k2 = (g["name"].lower(), g["reference"].lower())
                    if k2 not in seen_final:
                        seen_final.add(k2)
                        out.append(g)
            else:
                best = max(group, key=lambda x: len(x["features"]["body_md"]))
                out.append(best)

    kind_order = {"heritage": 0, "culture": 1, "background": 2, "archetype": 3, "feat": 4, "feature": 5}
    out.sort(key=lambda o: (kind_order.get(o["features"]["option_kind"], 9), o["features"]["option_category"].lower(), o["name"].lower(), o["reference"].lower()))
    return out


def main() -> None:
    a5e_items, vr_items = extract_packs()
    a5e_out = REPO_ROOT / "data" / "a5e" / "character_options_foundry.json"
    a5e_out.write_text(
        json.dumps({"style": "Level Up: Advanced 5e", "kind": "abilities", "items": a5e_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {a5e_out.relative_to(REPO_ROOT)}: {len(a5e_items)} A5e options")

    vr_out = REPO_ROOT / "data" / "voidrunner" / "character_options_vrc.json"
    vr_out.write_text(
        json.dumps({"style": "Voidrunner", "kind": "abilities", "items": vr_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {vr_out.relative_to(REPO_ROOT)}: {len(vr_items)} Voidrunner options")


if __name__ == "__main__":
    main()
