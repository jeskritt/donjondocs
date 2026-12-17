"""Extract & sync Step 3 official Level Up: A5e Monsters, NPCs, Summons & Heroic Companions.

Produces:
- data/a5e/monsters_ag_summons.json   (25 official Adventurer's Guide summon stat blocks — Foundry)
- data/a5e/monsters_ddg.json          (57 Dungeon Delver's Guide monsters & NPCs — Foundry)
- data/a5e/monsters_tsak.json         (73 To Save A Kingdom monsters & NPCs — Foundry)
- data/a5e/monsters_gpg.json          (39 Gate Pass Gazette monsters — Foundry)
- data/a5e/monsters_sott.json         (8 Secrets of the Tome iconic spellcaster NPCs — PDF)
- data/a5e/monsters_planestrider.json (55 Planestrider's Journal monsters & NPCs — PDF)
- data/a5e/monsters_zeitgeist.json    (22 Adventures in ZEITGEIST Ch. 7 monsters & NPCs — PDF)
- data/a5e/companions_pets.json       (Pets & Sidekicks Heroic Companions & Variants — PDF)
"""

from __future__ import annotations

import glob
import json
import re
import sys
from pathlib import Path
import pymupdf as fitz

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from sync_a5e_foundry import FOUNDRY_PACKS, STYLE_A5E, format_monster
from sync_a5e_pdfs import (
    _CHALLENGE_HDR_RE,
    _CHALLENGE_ONLY_RE,
    _TYPE_XP_RE,
    _parse_statblock_lines,
    _title_case_monster_name,
    clean_pdf_text,
    extract_page_columns,
)

PDF_BASE = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up")
OUT_A5E = REPO_ROOT / "data" / "a5e"


def _write_catalog(filename: str, items: list[dict]) -> Path:
    # Deduplicate by (name, reference) keeping richer entry
    dedup: dict[tuple[str, str], dict] = {}
    for it in items:
        k = (it["name"].strip().lower(), it.get("reference", ""))
        if k not in dedup or len(it["features"]["stat_block_md"]) > len(dedup[k]["features"]["stat_block_md"]):
            dedup[k] = it
    out_items = sorted(dedup.values(), key=lambda x: x["name"].lower())
    p = OUT_A5E / filename
    p.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "abilities", "items": out_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {p.relative_to(REPO_ROOT)}: {len(out_items)} entries")
    return p


# ---------------------------------------------------------------------------
# A. Foundry-Structured Official Monster Packs (AG Summons, DDG, TSAK, GPG)
# ---------------------------------------------------------------------------


def sync_foundry_monsters() -> None:
    buckets: dict[str, list[dict]] = {
        "ag": [],
        "ddg": [],
        "tsak": [],
        "gpg": [],
    }
    for f in sorted(glob.glob(str(FOUNDRY_PACKS / "monsters" / "**" / "*.json"), recursive=True)):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        src = (d.get("system") or {}).get("source") or ""
        if src == "adventurersGuide":
            m = format_monster(d, "A5e AG")
            m["features"]["ally_type"] = "Companion"
            buckets["ag"].append(m)
        elif src == "dungeonDelversGuide":
            m = format_monster(d, "A5e DDG")
            buckets["ddg"].append(m)
        elif src == "toSaveAKingdom":
            m = format_monster(d, "A5e To Save A Kingdom")
            buckets["tsak"].append(m)
        elif src.startswith("gpg"):
            # Map gpg0..gpg20 to clean reference tag
            m = format_monster(d, "A5e GPG")
            buckets["gpg"].append(m)

    _write_catalog("monsters_ag_summons.json", buckets["ag"])
    _write_catalog("monsters_ddg.json", buckets["ddg"])
    _write_catalog("monsters_tsak.json", buckets["tsak"])
    _write_catalog("monsters_gpg.json", buckets["gpg"])


# ---------------------------------------------------------------------------
# B. Shared A5e PDF Stat Block Scanner (handles wrapped names, multi-line types,
#    Items lines, and non-bestiary narrative stops!)
# ---------------------------------------------------------------------------

_RUNNING_HEADERS_RE = re.compile(
    r"^(?:Secrets of the Tome|Planestrider['’]s Journal|Pets & Sidekicks|"
    r"Adventures in ZEITGEIST|Chapter \d+.*|A Modern Menagerie.*|"
    r"Chapter Seven.*|Chapter Two.*)$"
)


def _is_size_type_line(ln: str) -> bool:
    u = ln.strip().upper()
    return bool(
        re.match(
            r"^(?:ELITE\s+|HORDE\s+|HEROIC\s+|LEGENDARY\s+)*"
            r"(?:TINY|SMALL|MEDIUM|LARGE|HUGE|GARGANTUAN|TITANIC)\b",
            u,
        )
    )


def _extract_a5e_standard_statblocks(
    pdf_path: Path,
    page_ranges: list[tuple[int, int]],
    ref_book: str,
    *,
    stop_headings: set[str] | None = None,
    capture_heroic: bool = False,
    capture_variants: bool = False,
    force_ally_type: str | None = None,
    header_y: float = 42.0,
) -> list[dict]:
    """Scan page ranges for A5e-style ALL-CAPS CHALLENGE / BASE CHALLENGE stat blocks."""
    doc = fitz.open(pdf_path)
    all_lines: list[tuple[int, str]] = []
    for sp, ep in page_ranges:
        for pno in range(sp - 1, min(ep, len(doc))):
            for ln in extract_page_columns(doc[pno], header_y=header_y):
                s = re.sub(r"[\x00-\x1f]+", " ", clean_pdf_text(ln)).strip()
                s = re.sub(r"\s{2,}", " ", s)
                if not s:
                    continue
                if _RUNNING_HEADERS_RE.match(s):
                    continue
                all_lines.append((pno + 1, s))
    doc.close()

    # Locate every stat block header using AC/HP lookahead (eliminates false positives!)
    starts: list[dict] = []
    n = len(all_lines)
    i = 0
    while i < n:
        pno, ln = all_lines[i]
        m_only = _CHALLENGE_ONLY_RE.match(ln)
        m_hdr = None if m_only else _CHALLENGE_HDR_RE.match(ln)
        if not m_only and not m_hdr:
            i += 1
            continue

        # Verify an AC/HP stat block actually begins within next 8 lines
        lookahead = [all_lines[k][1] for k in range(i + 1, min(n, i + 10))]
        has_ac = any(x.startswith(("AC ", "Armor Class ")) for x in lookahead)
        has_hp = any(x.startswith(("HP ", "Hit Points ")) for x in lookahead)
        if not (has_ac and has_hp):
            i += 1
            continue

        cr_tok = (m_only.group(1) if m_only else m_hdr.group(2)).strip()
        is_base_ch = "BASE CHALLENGE" in ln.upper()
        name_parts: list[str] = []
        block_start = i

        if m_hdr:
            name_parts.append(m_hdr.group(1).strip())
            cur = i + 1
        else:
            # Look back 1-2 ALL-CAPS name lines before CHALLENGE X
            back = i - 1
            while back >= 0 and (i - back) <= 2:
                prev = all_lines[back][1].strip()
                if prev.isupper() and len(prev) <= 45 and not prev.startswith(("AC ", "HP ", "STR", "ACTIONS", "BONUS", "REACTIONS", "LEGENDARY")):
                    name_parts.insert(0, prev)
                    block_start = back
                    back -= 1
                else:
                    break
            cur = i + 1

        # Sometimes name wraps onto the line AFTER "CHALLENGE X" (e.g., "HEAVENS-CHASER / CHALLENGE 8 / LEVATON" or "AXE BEAK / BASE CHALLENGE 1/4 / COMPANION")
        xp_str = ""
        while cur < n and not _is_size_type_line(all_lines[cur][1]) and not all_lines[cur][1].startswith(("AC ", "Armor Class ")):
            nxt = all_lines[cur][1].strip()
            mxp_n = re.search(r"([0-9,]+\s*XP)\b", nxt, re.I)
            if mxp_n:
                xp_str = mxp_n.group(1).upper()
                nxt = (nxt[:mxp_n.start()] + nxt[mxp_n.end():]).strip()
            if nxt and nxt.isupper() and len(nxt) <= 45 and nxt != "(DOUBLED FOR ELITE)":
                name_parts.append(nxt)
            cur += 1

        # Collect type line + optional wrapped subtype/XP lines until AC
        type_parts: list[str] = []
        while cur < n and not all_lines[cur][1].startswith(("AC ", "Armor Class ")):
            tln = all_lines[cur][1].strip()
            mxp = re.search(r"([0-9,]+\s*XP)\b", tln, re.I)
            if mxp:
                xp_str = mxp.group(1).upper()
                tln = (tln[:mxp.start()] + tln[mxp.end():]).strip()
            if tln and tln.upper() != "(DOUBLED FOR ELITE)":
                type_parts.append(tln)
            cur += 1

        raw_name = re.sub(r"\s+", " ", " ".join(name_parts)).strip()
        raw_name = re.sub(r"-\s+", "-", raw_name)
        type_line = re.sub(r"\s+", " ", " ".join(type_parts)).strip()
        if not raw_name:
            i += 1
            continue

        starts.append({
            "page": pno,
            "block_start": block_start,
            "body_start": cur,
            "raw_name": raw_name,
            "cr": cr_tok,
            "type_line": type_line,
            "xp": xp_str,
            "is_base_ch": is_base_ch,
        })
        i = cur + 1

    # Now slice each stat block's body cleanly up to the next stat block OR narrative prose break
    stop_set = {s.lower() for s in (stop_headings or set())}
    parsed_records: list[dict] = []

    for idx_s, st in enumerate(starts):
        end_bound = starts[idx_s + 1]["block_start"] if idx_s + 1 < len(starts) else n
        raw_body = [all_lines[k][1] for k in range(st["body_start"], end_bound)]

        stat_body: list[str] = []
        heroic_body: list[str] = []
        variant_blocks: list[tuple[str, list[str]]] = []

        mode = "stat"  # "stat" | "heroic" | "variant"
        in_actions = False
        cur_var_name = ""
        cur_var_lines: list[str] = []

        def _flush_variant() -> None:
            nonlocal cur_var_name, cur_var_lines
            if cur_var_name and cur_var_lines:
                variant_blocks.append((cur_var_name, list(cur_var_lines)))
            cur_var_name = ""
            cur_var_lines = []

        j = 0
        while j < len(raw_body):
            ln = raw_body[j]
            low = ln.lower()

            # Check explicit narrative stop headings (e.g. next chapter/section/lore heading)
            if low in stop_set:
                break

            # Heroic Companion advancement header in Pets & Sidekicks: "HEROIC <NAME> COMPANION" or "HEROIC FEATURES"
            if capture_heroic and (
                ln.upper() == "HEROIC FEATURES"
                or (ln.upper().startswith("HEROIC ") and ln.isupper() and len(ln) <= 55 and not _is_size_type_line(ln))
            ):
                mode = "heroic"
                j += 1
                continue

            # Companion Variant header in Pets & Sidekicks: "<Base> Variant:" or "<Base> Companion Variant:"
            if capture_variants and re.match(r"^[A-Z][A-Za-z0-9'’ \-]{1,45}Variant:\s*(.*)$", ln):
                _flush_variant()
                m_v = re.match(r"^[A-Z][A-Za-z0-9'’ \-]{1,45}Variant:\s*(.*)$", ln)
                v_rest = m_v.group(1).strip() if m_v else ""
                if v_rest:
                    cur_var_name = v_rest
                    j += 1
                elif j + 1 < len(raw_body):
                    cur_var_name = raw_body[j + 1].strip()
                    j += 2
                else:
                    j += 1
                mode = "variant"
                continue

            # Stop on narrative prose sections after ACTIONS/BONUS ACTIONS/REACTIONS/LEGENDARY ACTIONS
            if mode == "stat" and ln.upper() in {"ACTIONS", "BONUS ACTIONS", "REACTIONS", "LEGENDARY ACTIONS", "LAIR ACTIONS", "VILLAIN ACTIONS"}:
                in_actions = True

            # Detect start of next narrative lore section in mixed books (Planestrider, SotT, Pets & Sidekicks)
            if (in_actions or mode in {"heroic", "variant"}) and (
                ln.startswith((
                    "Suggested Names",
                    "Encounter Element:",
                    "Planar Traits.",
                    "Artificer Archetype:",
                    "Bard Archetype:",
                    "Cleric Archetype:",
                    "Druid Archetype:",
                    "Sorcerer Archetype:",
                    "Warlock Archetype:",
                    "Wizard Archetype:",
                    "A Transactional Spellcaster",
                    "Appendix ",
                    "Table: ",
                    "TABLE: ",
                    "Finding ",
                    "Dealing with ",
                    "Varying Humanoid Heritage",
                ))
            ):
                break

            if in_actions and mode == "stat" and j + 1 < len(raw_body):
                nxt = raw_body[j + 1]
                if (
                    len(ln) <= 45
                    and not ln.endswith((".", ":", ")", "—", "-"))
                    and ln[0].isupper()
                    and not ln.isupper()
                    and not ln.startswith(("*", "•", "-", "Level ", "Cantrip", "1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th", "9th", "Hit:"))
                    and "(" not in ln
                    and len(ln.split()) <= 5
                    and len(nxt) >= 25
                    and nxt[0].isupper()
                    and not re.match(r"^(?:Melee|Ranged|Hit:|The |Each |If |When |While |On a |A creature |At the )", nxt)
                ):
                    peek = " ".join(raw_body[j + 1 : min(len(raw_body), j + 6)])
                    if not re.search(r"Melee |Ranged |Hit:|saving throw|Spell Attack|\+\d+ to hit", peek):
                        break

            if capture_heroic and mode in {"heroic", "variant"} and j + 1 < len(raw_body):
                nxt = raw_body[j + 1]
                if (
                    len(ln) <= 35
                    and not ln.endswith((".", ":", ")", "—", "-"))
                    and ln[0].isupper()
                    and not ln.isupper()
                    and not ln.startswith(("*", "•", "-", "Level "))
                    and "(" not in ln
                    and len(ln.split()) <= 4
                    and len(nxt) >= 25
                    and nxt[0].isupper()
                    and not nxt.startswith(("Level ", "Instead ", "Unlike ", "In addition", "When ", "While ", "If ", "On a ", "The ", "This ", "A ", "An "))
                    and not re.match(r"^[A-Z][a-z]+(?: [A-Z][a-z]+)?\.", nxt)
                ):
                    peek_blk = " ".join(raw_body[j + 1 : min(len(raw_body), j + 10)])
                    if "Suggested Names" in peek_blk or not re.search(r"Level \d+|Heroic Feature|Combat Training|maneuver DC|hit points|bonus action", peek_blk, re.I):
                        break

            if mode == "stat":
                stat_body.append(ln)
            elif mode == "heroic":
                heroic_body.append(ln)
            else:
                cur_var_lines.append(ln)
            j += 1

        _flush_variant()
        parsed_records.append({
            "st": st,
            "stat_body": stat_body,
            "heroic_body": heroic_body,
            "variant_blocks": variant_blocks,
        })

    # In Pets & Sidekicks, multi-statblock families (e.g., Badger + Giant Badger, Draft Horse + Warhorse)
    # place the shared HEROIC <FAMILY> block right after the last stat block of the family.
    # Propagate that shared heroic_body backward to immediately preceding sibling stat blocks within 2 pages!
    if capture_heroic:
        for idx_r in range(len(parsed_records) - 2, -1, -1):
            rec = parsed_records[idx_r]
            nxt_rec = parsed_records[idx_r + 1]
            if not rec["heroic_body"] and nxt_rec["heroic_body"]:
                if (nxt_rec["st"]["page"] - rec["st"]["page"]) <= 2:
                    rec["heroic_body"] = list(nxt_rec["heroic_body"])

    results: list[dict] = []
    for rec in parsed_records:
        st = rec["st"]
        stat_body = rec["stat_body"]
        heroic_body = rec["heroic_body"]
        variant_blocks = rec["variant_blocks"]

        force_role = "heroic" if st["is_base_ch"] or "HEROIC" in st["type_line"].upper() else None
        item = _parse_statblock_lines(
            st["raw_name"],
            st["cr"],
            st["type_line"],
            st["xp"],
            stat_body,
            ref_book,
            force_role=force_role,
            heroic_lines=heroic_body if heroic_body else None,
        )
        if item is None:
            continue
        if force_ally_type:
            is_tiny_small_beast = "BEAST" in st["type_line"].upper() and any(s in st["type_line"].upper() for s in ("TINY", "SMALL")) and st["cr"] in {"0", "1/8"}
            item["features"]["ally_type"] = "Pet" if is_tiny_small_beast else force_ally_type
        results.append(item)

        if capture_variants and variant_blocks:
            for v_name, v_lines in variant_blocks:
                v_clean_name = re.sub(r"\s+", " ", v_name).strip()
                if not v_clean_name or len(v_clean_name) > 70:
                    continue
                v_item = _parse_statblock_lines(
                    v_clean_name,
                    st["cr"],
                    st["type_line"],
                    st["xp"],
                    stat_body,
                    ref_book,
                    force_role=force_role,
                    heroic_lines=heroic_body if heroic_body else None,
                    variant_notes=v_lines,
                )
                if v_item is not None:
                    v_item["features"]["ally_type"] = item["features"]["ally_type"]
                    results.append(v_item)

    return results


# ---------------------------------------------------------------------------
# C. Adventures in ZEITGEIST Ch. 7 (Title-Case Stat Blocks, pp. 233-257)
# ---------------------------------------------------------------------------


def extract_zeitgeist_monsters() -> list[dict]:
    doc = fitz.open(PDF_BASE / "level_up_Adventures_in_Zeitgeist_a5e.pdf")
    all_lines: list[tuple[int, str]] = []
    for pno in range(233, 258):
        for ln in extract_page_columns(doc[pno - 1]):
            s = re.sub(r"[\x00-\x1f]+", " ", clean_pdf_text(ln)).strip()
            s = s.replace("⅛", "1/8").replace("¼", "1/4").replace("½", "1/2")
            s = re.sub(r"\s{2,}", " ", s)
            if not s or _RUNNING_HEADERS_RE.match(s) or s == "A Modern Menagerie":
                continue
            all_lines.append((pno, s))
    doc.close()

    z_hdr_re = re.compile(r"^(.+?)\s+Challenge\s+([0-9]+(?:/[0-9]+)?|—|-)\s*$")
    z_sec_map = {
        "traits": None,
        "actions": "ACTIONS",
        "bonus actions": "BONUS ACTIONS",
        "reactions": "REACTIONS",
        "legendary actions": "LEGENDARY ACTIONS",
        "technological weakness": "TECHNOLOGICAL WEAKNESS",
        "weakness": "WEAKNESS",
    }

    starts: list[tuple[int, str, str, int]] = []
    n = len(all_lines)
    for i, (pno, ln) in enumerate(all_lines):
        m = z_hdr_re.match(ln)
        if not m:
            continue
        look = [all_lines[k][1] for k in range(i + 1, min(n, i + 12))]
        if any(x.startswith(("Armor Class", "AC ")) for x in look) and any(x.startswith(("HP ", "Hit Points")) for x in look):
            starts.append((i, m.group(1).strip(), m.group(2).strip(), pno))

    items: list[dict] = []
    for idx_s, (start_i, name, cr, pno) in enumerate(starts):
        end_i = starts[idx_s + 1][0] if idx_s + 1 < len(starts) else n
        type_xp = all_lines[start_i + 1][1]
        mxp = re.search(r"\(([0-9,]+\s*XP)\)", type_xp)
        xp_str = mxp.group(1) if mxp else ""
        type_line = re.sub(r"\s*\([0-9,]+\s*XP\)\s*", "", type_xp).strip().upper()

        body_raw = [all_lines[k][1] for k in range(start_i + 2, end_i)]
        # Skip any short flavor text sitting between Type/XP and Armor Class (e.g., The Dread Borenbog)
        ac_pos = next((k for k, x in enumerate(body_raw[:10]) if x.startswith(("Armor Class", "AC "))), 0)
        if ac_pos > 0:
            body_raw = body_raw[ac_pos:]
        body_clean: list[str] = []
        in_actions = False
        for j, ln in enumerate(body_raw):
            low = ln.strip().lower()
            if low in z_sec_map:
                mapped = z_sec_map[low]
                if mapped:
                    body_clean.append(mapped)
                    if mapped in {"ACTIONS", "BONUS ACTIONS", "REACTIONS", "LEGENDARY ACTIONS"}:
                        in_actions = True
                continue
            # Stop when hitting the next lore heading before the next monster
            if in_actions and j + 1 < len(body_raw):
                nxt = body_raw[j + 1]
                if (
                    len(ln) <= 45
                    and not ln.endswith((".", ":", ")"))
                    and ln[0].isupper()
                    and "(" not in ln
                    and len(ln.split()) <= 5
                    and len(nxt) >= 25
                    and nxt[0].isupper()
                    and not re.match(r"^(?:Melee|Ranged|Hit:|The |Each |If |When |While |On a |A creature |At the )", nxt)
                ):
                    peek = " ".join(body_raw[j + 1 : min(len(body_raw), j + 5)])
                    if not re.search(r"Melee |Ranged |Hit:|saving throw|Spell Attack|\+\d+ to hit", peek):
                        break
            body_clean.append(ln)

        # Normalize double-spaces after labels in ZEITGEIST ("Armor Class  18" -> "AC 18", "HP  123" -> "HP 123")
        norm_body = [re.sub(r"\s{2,}", " ", x) for x in body_clean]
        # Convert TECHNOLOGICAL WEAKNESS section into a clean bold trait so _parse_statblock_lines keeps it cleanly
        final_body: list[str] = []
        weak_mode = False
        for x in norm_body:
            if x in {"TECHNOLOGICAL WEAKNESS", "WEAKNESS"}:
                weak_mode = True
                continue
            if weak_mode:
                if x in {"ACTIONS", "BONUS ACTIONS", "REACTIONS", "LEGENDARY ACTIONS"}:
                    weak_mode = False
                    final_body.append(x)
                else:
                    # Prefix first weakness line with "Weakness — " so it stands out cleanly
                    if not x.startswith("Weakness — ") and re.match(r"^[A-Z][^(.]+\([^)]+DC\s*\d+\)\.", x):
                        final_body.append(f"Technological Weakness — {x}")
                    else:
                        final_body.append(x)
            else:
                final_body.append(x)

        item = _parse_statblock_lines(name, cr, type_line, xp_str, final_body, "A5e ZEITGEIST")
        if item is not None:
            items.append(item)

    return items


# ---------------------------------------------------------------------------
# D. Audit & Cross-Check
# ---------------------------------------------------------------------------


def audit_all_step3() -> None:
    files = [
        "monsters_ag_summons.json",
        "monsters_ddg.json",
        "monsters_tsak.json",
        "monsters_gpg.json",
        "monsters_sott.json",
        "monsters_planestrider.json",
        "monsters_zeitgeist.json",
        "companions_pets.json",
    ]
    print("\n=== STEP 3 QUALITY AUDIT ===")
    total_all = 0
    for fn in files:
        p = OUT_A5E / fn
        items = json.loads(p.read_text(encoding="utf-8"))["items"]
        total_all += len(items)
        no_ac = [x["name"] for x in items if "**Armor Class** ?" in x["features"]["stat_block_md"] or "AC ?," in x["description"]]
        no_hp = [x["name"] for x in items if "**Hit Points** ?" in x["features"]["stat_block_md"] or "HP ?," in x["description"]]
        short_md = [x["name"] for x in items if len(x["features"]["stat_block_md"]) < 180]
        bad_nm = [x["name"] for x in items if len(x["name"]) > 65 or len(x["name"]) < 2]
        print(
            f"  {fn:30s} count={len(items):3d} | no_ac={len(no_ac)} {no_ac[:4]} | no_hp={len(no_hp)} {no_hp[:4]} "
            f"| short_md={len(short_md)} {short_md[:4]} | bad_nm={len(bad_nm)} {bad_nm[:4]}"
        )
    print(f"  TOTAL STEP 3 STAT BLOCKS: {total_all}")


def main() -> None:
    # 1-4. Foundry structured packs
    sync_foundry_monsters()

    # 5. Secrets of the Tome (8 iconic NPCs, pp. 19-46)
    sott_npcs = _extract_a5e_standard_statblocks(
        PDF_BASE / "Secrets_of_the_Tome.pdf",
        [(19, 46)],
        "A5e SotT",
    )
    _write_catalog("monsters_sott.json", sott_npcs)

    # 6. Planestrider's Journal (55 monsters, pp. 64-254)
    ps_monsters = _extract_a5e_standard_statblocks(
        PDF_BASE / "LU_Planestriders_Journal_1.0.pdf",
        [(64, 254)],
        "A5e Planestrider",
    )
    _write_catalog("monsters_planestrider.json", ps_monsters)

    # 7. Adventures in ZEITGEIST Ch. 7 (22 monsters, pp. 233-257)
    z_monsters = extract_zeitgeist_monsters()
    _write_catalog("monsters_zeitgeist.json", z_monsters)

    # 8. Pets & Sidekicks Companion Compendium (pp. 76-213)
    pets_comp = _extract_a5e_standard_statblocks(
        PDF_BASE / "Lvl-Up_PetsSidekicks-Digital-08012025.pdf",
        [(76, 213)],
        "A5e Pets & Sidekicks",
        capture_heroic=True,
        capture_variants=True,
        force_ally_type="Companion",
    )
    _write_catalog("companions_pets.json", pets_comp)

    audit_all_step3()


if __name__ == "__main__":
    main()
