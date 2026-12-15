"""Extract OGL 1.0a GeneFunk 2090 Core NPCs (pp. 279-298) & Shadows of Korea General NPCs (pp. 59-78) + Templates.

Produces:
- data/genefunk/npcs.json              (Core CRB NPCs + Shadows of Korea General NPCs)
- data/genefunk/monster_templates.json (GeneFunk 2090 Legendary NPC template, CRB p. 277)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[1]
PDF_DIR = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Non-Fantasy\GeneFunk 2090")
OUT_DIR = REPO_ROOT / "data" / "genefunk"

STYLE = "GeneFunk 2090"
REF_CRB = "GeneFunk 2090 CRB (OGL 1.0a)"
REF_SOK = "GeneFunk 2090: Shadows of Korea (OGL 1.0a)"

_NAV_WORDS = {
    "Genomes", "Classes", "Goods and", "Services", "Upgrades", "Daemons",
    "Brave New", "World", "NPCs", "Appendices", "Intro", "Character",
    "Creation", "Completing", "Contracts", "Combat", "Hacking", "Ability",
    "Scores", "Part I.", "Part II.", "Part III.", "PART IV.", "PART V.",
    "City of", "Busan", "New Rules", "Encounters",
}

_SIZE_RE = re.compile(
    r"^(Tiny|Small|Medium|Large|Huge|Gargantuan)\s+[a-z]",
    re.IGNORECASE,
)

_META_PREFIXES = (
    "Saving Throws ",
    "Saves ",
    "Skills ",
    "Damage Vulnerabilities ",
    "Damage Vulnerability ",
    "Damage Resistances ",
    "Damage Resistance ",
    "Damage Immunities ",
    "Damage Immunity ",
    "Condition Immunities ",
    "Condition Immunity ",
    "Senses ",
    "Languages ",
    "Challenge ",
)

_SECTION_HDRS = {
    "Actions",
    "Bonus Actions",
    "Reactions",
    "Legendary Actions",
}


def _clean(s: str) -> str:
    s = s.replace("\u00a0", " ").replace("\u200b", "").replace("\xad", "")
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("−", "-").replace("–", "-")
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


def _extract_two_col_lines(doc: pymupdf.Document, start_page: int, end_page: int) -> list[dict]:
    """Return reading-order lines across 1-indexed inclusive [start_page..end_page]."""
    out: list[dict] = []
    for pno in range(start_page, end_page + 1):
        page = doc[pno - 1]
        w, h = page.rect.width, page.rect.height
        col_w = w / 2.0
        d = page.get_text("dict")
        raw_lines: list[dict] = []
        for block in d.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                x0, y0, x1, y1 = line["bbox"]
                if y0 < 18 or y0 > h - 22:
                    continue
                if x0 > w - 42 or x1 < 42:
                    continue
                spans = line.get("spans", [])
                txt = _clean("".join(s.get("text", "") for s in spans))
                if not txt:
                    continue
                if re.match(r"^// .+ //$", txt) or re.match(r"^\d{1,3}$", txt):
                    continue
                if txt in _NAV_WORDS and (x0 < 72 or x1 > w - 72):
                    continue
                if txt.upper() in {"GENERAL NPCS", "CHALLENGE RATING 1/8-2", "CHALLENGE RATING 3-5", "CHALLENGE RATING 6-10", "CHALLENGE RATING 11+"}:
                    continue
                if re.match(r"^Challenge Rating\s+\d", txt, re.I):
                    continue
                non_ws = [s for s in spans if s.get("text", "").strip()]
                if not non_ws:
                    continue
                max_sz = max(s["size"] for s in non_ws)
                first_font = non_ws[0]["font"]
                fonts = {s["font"] for s in non_ws}
                is_bold = any("Bold" in f or "Heavy" in f or "Black" in f for f in fonts)
                is_italic = any("Italic" in f or "Oblique" in f for f in fonts)
                first_bold = "Bold" in first_font or "Heavy" in first_font or "Black" in first_font
                first_italic = "Italic" in first_font or "Oblique" in first_font
                col = 0 if x0 < (col_w - 10) else 1
                raw_lines.append({
                    "page": pno,
                    "col": col,
                    "x0": x0,
                    "y0": y0,
                    "text": txt,
                    "size": round(max_sz, 1),
                    "bold": is_bold,
                    "italic": is_italic,
                    "first_bold": first_bold,
                    "first_italic": first_italic,
                    "spans": spans,
                })
        # Cluster lines on same (col, y0 within 2.5pt) left-to-right so ability score rows stay in exact order!
        for col in (0, 1):
            cl = [r for r in raw_lines if r["col"] == col]
            cl.sort(key=lambda r: (round(r["y0"], 1), round(r["x0"], 1)))
            merged_col: list[dict] = []
            for r in cl:
                if merged_col and abs(r["y0"] - merged_col[-1]["y0"]) <= 1.8 and r["x0"] > merged_col[-1]["x0"] + 4:
                    merged_col[-1]["text"] = _clean(merged_col[-1]["text"] + " " + r["text"])
                    merged_col[-1]["spans"].extend(r["spans"])
                else:
                    merged_col.append(r)
            out.extend(merged_col)
    return out


def parse_genefunk_npcs(
    doc: pymupdf.Document,
    start_page: int,
    end_page: int,
    reference: str,
    existing_names: set[str],
) -> list[dict]:
    lines = _extract_two_col_lines(doc, start_page, end_page)
    n = len(lines)

    # Locate stat-block starts: Size+Type line followed within 5 lines by "Armor Class"
    starts: list[tuple[int, str, str]] = []
    for i in range(1, n):
        t = lines[i]["text"]
        if not _SIZE_RE.match(t):
            continue
        window = "\n".join(lines[j]["text"] for j in range(i + 1, min(n, i + 6)))
        if "Armor Class" not in window:
            continue
        # Title is the line right before size line (skip duplicated drop-shadow/banner headers if identical)
        t_idx = i - 1
        while t_idx >= 0 and not lines[t_idx]["text"].strip():
            t_idx -= 1
        if t_idx < 0:
            continue
        name = _clean(lines[t_idx]["text"])
        if len(name) > 55 or name.endswith(".") or name.startswith(("Armor ", "Hit ", "Speed ", "Damage ")):
            continue
        # Check if an earlier line at same y/col duplicated title (rare shadow text)
        starts.append((t_idx, i, name, t))

    results: list[dict] = []
    seen: set[str] = set(existing_names)

    for s_idx, (t_idx, size_idx, name, size_line) in enumerate(starts):
        end = starts[s_idx + 1][0] if s_idx + 1 < len(starts) else n
        chunk = lines[size_idx + 1 : end]

        ac = dr = hp = speed = cr = ""
        scores: list[str] = []
        meta: list[str] = []
        body: list[str] = []
        in_scores = False
        in_meta = False
        in_actions = False
        para: list[str] = []

        def _flush():
            if not para:
                return
            j = " ".join(para).strip()
            # Rejoin soft hyphen wraps like "gener- ic" -> "generic"
            j = re.sub(r"([A-Za-z])-\s+([a-z])", r"\1\2", j)
            j = re.sub(r"\s{2,}", " ", j)
            if not j.startswith(("-", "•", "*")):
                j = re.sub(
                    r"^([A-Z0-9][A-Za-z0-9 '’/(),\-+]{1,50}\.)\s*",
                    r"***\1*** ",
                    j,
                )
            body.append(f"> {j}\n>")
            para.clear()

        for ln_obj in chunk:
            ln = ln_obj["text"]
            if not ln:
                continue
            if ln.startswith("Armor Class "):
                ac = ln[12:].strip()
                in_meta = False
            elif ln.startswith("Damage Reduction "):
                dr = ln[17:].strip()
                in_meta = False
            elif ln.startswith("Hit Points "):
                hp = ln[11:].strip()
                in_meta = False
            elif ln.startswith("Speed "):
                speed = ln[6:].strip()
                in_meta = False
            elif re.match(r"^STR\b", ln) and "DEX" in ln and "CHA" in ln:
                in_scores = True
                in_meta = False
            elif ln in {"STR", "DEX", "CON", "INT", "WIS", "CHA"}:
                in_scores = True
                in_meta = False
            elif in_scores and re.findall(r"\d+\s*\([+\-]?\d+\)", ln):
                scores.extend(re.findall(r"\d+\s*\([+\-]?\d+\)", ln))
                if len(scores) >= 6:
                    in_scores = False
            elif ln.startswith(_META_PREFIXES):
                in_scores = False
                in_meta = True
                if ln.startswith("Challenge "):
                    cr = ln[10:].strip()
                meta.append(ln)
            elif ln.rstrip(":") in _SECTION_HDRS:
                in_scores = False
                in_meta = False
                in_actions = True
                _flush()
                body.append(f"> ### {ln.rstrip(':')}")
            elif in_meta and not cr and not (ln_obj["first_bold"] and "." in ln[:45]):
                meta[-1] = f"{meta[-1]} {ln}"
            else:
                in_scores = False
                in_meta = False
                # Detect trailing lore blurb AFTER Actions (non-bold/non-italic paragraph describing the NPC archetype,
                # e.g. "Adept hackers are competent..." or "Alpha anthroids are the dominant model...")
                if in_actions and not para and not ln_obj["first_bold"] and not ln_obj["first_italic"]:
                    # Check if this starts a non-mechanical lore paragraph (not a spell slot line or continuation)
                    if not re.match(r"^(1st|2nd|3rd|4th|5th|Cantrips|At will|\d+/day|•|-)", ln, re.I):
                        # Stop before flavor text if we already emitted at least one Action
                        if any("> ### Actions" in b for b in body) and len(body) >= 2:
                            break
                is_spell_line = bool(re.match(r"^(1st|2nd|3rd|4th|5th|Cantrips|At will|\d+/day)", ln, re.I))
                is_new_entry = bool(
                    ln_obj["first_bold"]
                    and re.match(r"^[A-Z0-9][A-Za-z0-9 '’/(),\-+]{1,50}\.", ln)
                )
                if para and (is_new_entry or is_spell_line or ln.startswith(("•", "- "))):
                    _flush()
                # If we just flushed an action and the next paragraph is pure non-bold/non-italic lore prose, break!
                if in_actions and not para and not ln_obj["first_bold"] and not ln_obj["first_italic"] and not is_spell_line:
                    if any("> ### Actions" in b for b in body) and len(body) >= 2:
                        break
                para.append(ln)
        _flush()

        if len(scores) < 6:
            scores = ["10 (+0)"] * 6
        else:
            # Normalize spacing and fix occasional PDF ability-modifier typos (e.g., 20 (+4) -> 20 (+5), 17 (+0) -> 17 (+3))
            fixed_scores = []
            for sc_raw in scores[:6]:
                m_sc = re.match(r"(\d+)", sc_raw.strip())
                if m_sc:
                    sc_val = int(m_sc.group(1))
                    mod_val = (sc_val - 10) // 2
                    mod_s = f"+{mod_val}" if mod_val >= 0 else str(mod_val)
                    fixed_scores.append(f"{sc_val} ({mod_s})")
                else:
                    fixed_scores.append(sc_raw)
            scores = fixed_scores

        # Fix known PDF typo: Chimera v3 prints "Armor Class 2 (subdermal plating)" (v1=14/DR2, v2=17/DR4, v3=20/DR6)
        if name == "Chimera v3" and ac.startswith("2 "):
            ac = "20 " + ac[2:]

        cr_m = re.match(r"^(\d+(?:/\d+)?)", cr)
        cr_num = cr_m.group(1) if cr_m else "0"

        low = name.lower()
        if low in seen:
            continue
        seen.add(low)

        md_lines = [
            "___",
            f"> ## {name}",
            f"> *{size_line}*",
            "> ___",
            f"> - **Armor Class** {ac or '10'}",
        ]
        if dr:
            md_lines.append(f"> - **Damage Reduction** {dr}")
        md_lines.extend([
            f"> - **Hit Points** {hp or '—'}",
            f"> - **Speed** {speed or '9 m.'}",
            "> ___",
            "> |STR|DEX|CON|INT|WIS|CHA|",
            "> |:---:|:---:|:---:|:---:|:---:|:---:|",
            f"> |{'|'.join(scores[:6])}|",
            "> ___",
        ])
        for ml in meta:
            matched_pref = next((p for p in _META_PREFIXES if ml.startswith(p)), None)
            if matched_pref:
                lbl = matched_pref.strip()
                if lbl == "Saves":
                    lbl = "Saving Throws"
                elif lbl == "Damage Resistance":
                    lbl = "Damage Resistances"
                elif lbl == "Damage Immunity":
                    lbl = "Damage Immunities"
                elif lbl == "Damage Vulnerability":
                    lbl = "Damage Vulnerabilities"
                elif lbl == "Condition Immunity":
                    lbl = "Condition Immunities"
                val = ml[len(matched_pref):].strip()
                md_lines.append(f"> - **{lbl}** {val}")
            else:
                md_lines.append(f"> - {ml}")
        md_lines.append("> ___")
        md_lines.extend(body)
        stat_md = "\n".join(md_lines).rstrip(">\n")

        is_legendary = any("### Legendary Actions" in b for b in body)
        ally_type = "NPC" if any(k in size_line.lower() for k in ("human", "anthroid", "cyborg")) else "Monster"
        dr_part = f", DR {dr}" if dr else ""
        results.append({
            "name": name,
            "description": f"{size_line} (CR {cr_num}) — AC {ac or '10'}{dr_part}, HP {hp or '—'}, Speed {speed or '9 m.'}.",
            "features": {
                "stat_block_only": True,
                "ally_type": ally_type,
                "cr": cr_num,
                "legendary": is_legendary,
                "stat_block_md": stat_md,
            },
            "reference": reference,
        })

    results.sort(key=lambda x: x["name"].lower())
    return results


def build_genefunk_templates() -> list[dict]:
    """Official GeneFunk 2090 CRB p. 277 Legendary NPC template."""
    leg_md = (
        "Turns any standard GeneFunk 2090 NPC into a Legendary boss (CRB p. 277).\n\n"
        "**Max Hit Dice.** All hit dice are maximized instead of averaged (e.g., 10d8 + 20 becomes 80 + 20 = 100 HP).\n\n"
        "**Increased Challenge.** Challenge Rating increases by +3 steps.\n\n"
        "**Legendary Actions (3/Round).** Gains 3 legendary actions usable at the end of another creature's turn (e.g., making an attack or taking a special action). Regains spent uses at the start of its turn.\n\n"
        "**Legendary Saving Throw (1/Day).** Once per day, automatically succeeds on a failed saving throw.\n\n"
        "**Legendary Attack (Recharge 4–6).** Deals maximum damage on its damage roll."
    )
    return [
        {
            "name": "Legendary NPC (GeneFunk)",
            "reference": "GeneFunk 2090 CRB (Templates)",
            "description": "GeneFunk 2090 Template (CRB p. 277): Maximizes Hit Dice HP, +3 CR, 3 Legendary Actions, Legendary Save (1/Day), and Max-Damage Legendary Attack (Recharge 4–6).",
            "features": {
                "stat_block_only": True,
                "ally_type": "Trait",
                "stat_block_md": leg_md,
                "template_meta": {
                    "category": "GeneFunk Template",
                    "body_md": leg_md,
                    "ac_delta": 0,
                    "cr_delta": 3,
                    "hp_per_hd": 0,
                    "hp_mult": 1,
                    "max_hit_dice": True,
                    "vulnerabilities": "",
                    "resistances": "",
                    "immunities": "",
                    "condition_immunities": "",
                    "prefix_name": "Legendary",
                },
            },
        }
    ]


def main() -> None:
    existing = {
        it["name"].strip().lower()
        for it in json.loads((OUT_DIR / "allies_library.json").read_text(encoding="utf-8")).get("items", [])
    }

    doc_crb = pymupdf.open(PDF_DIR / "GeneFunk_v8.1.pdf")
    crb_npcs = parse_genefunk_npcs(doc_crb, 279, 298, REF_CRB, existing)

    doc_sok = pymupdf.open(PDF_DIR / "Shadows_of_Korea_April_19_2021.pdf")
    sok_npcs = parse_genefunk_npcs(
        doc_sok, 59, 78, REF_SOK, existing | {x["name"].lower() for x in crb_npcs}
    )

    all_npcs = sorted(crb_npcs + sok_npcs, key=lambda x: x["name"].lower())
    (OUT_DIR / "npcs.json").write_text(
        json.dumps({"style": STYLE, "kind": "abilities", "items": all_npcs}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    tpls = build_genefunk_templates()
    (OUT_DIR / "monster_templates.json").write_text(
        json.dumps({"style": STYLE, "kind": "abilities", "items": tpls}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print(f"Wrote data/genefunk/npcs.json: {len(all_npcs)} NPCs ({len(crb_npcs)} CRB + {len(sok_npcs)} Shadows of Korea)")
    print(f"Wrote data/genefunk/monster_templates.json: {len(tpls)} template")
    print("Sample CRB:", [x["name"] for x in crb_npcs[:15]])
    print("Sample SoK:", [x["name"] for x in sok_npcs[:15]])


if __name__ == "__main__":
    main()
