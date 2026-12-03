"""
AI Helper Docstring
Purpose: Linear-time O(N) stat-block combat parser extracting combat-tracker fields (AC, HP, DR, Init Mod, Vulnerabilities/Resistances/Immunities/Condition Immunities for 5e-family; Armor, Physical/Mental Wound Thresholds, Wound Monitor box counts, AGI init mod for Shadowrun: Anarchy 2.0) from Markdown stat blocks and live `CharacterRecord` sheets.
Interactions:
- `app.ui.components.combat.picker_dialog`: auto-populates combatant forms when picking from Creature Catalog, System Stat Blocks, or My Characters.
- `app.builders.get_builder` & `app.schemas.registry.parse_character`: computes live stats for imported PC sheets without duplicating builder math.
"""

from __future__ import annotations

import re
from typing import Any

from app.builders import get_builder
from app.rule_systems import SheetStyle
from app.schemas.registry import parse_character
from app.services.combat_conditions import is_sra2_style, resolve_style

# Strictly linear patterns (no nested unbounded quantifiers).
_QUOTE_PREFIX = re.compile(r"^\s*>?\s*")
_BULLET_PREFIX = re.compile(r"^[-*•]\s+")
_HEADING = re.compile(r"^#{1,4}\s+(.+?)\s*$")
_FIRST_INT = re.compile(r"(-?\d+)")
_SIGNED_INT = re.compile(r"([+-]?\d+)")
_PARENS_MOD = re.compile(r"\(([+-]?\d+)\)")
_THRESHOLDS_RE = re.compile(r"(\d+)\s*/\s*(\d+)\s*/\s*(\d+)")
_ARMOR_NUM_RE = re.compile(r"\bArmor\s*:?\s*(\d+)", re.IGNORECASE)
_DR_INLINE_RE = re.compile(r"\b(?:Damage\s+Reduction|DR)\s*:?\s*(\d+)", re.IGNORECASE)


def _clean_line(line: str) -> str:
    """Strip leading blockquote markers (`> `) and list bullets (`- `)."""
    s = _QUOTE_PREFIX.sub("", line, count=1).strip()
    s = _BULLET_PREFIX.sub("", s, count=1).strip()
    return s


def _strip_md_emphasis(text: str) -> str:
    """Strip markdown bold/italic/code wrappers (`*`, `_`, `` ` ``) cleanly."""
    return text.replace("**", "").replace("*", "").replace("`", "").strip()


def _extract_labeled_value(clean_line: str, labels: tuple[str, ...]) -> str | None:
    """If `clean_line` begins with one of `labels` (ignoring `*`/`_` emphasis), return the trailing value."""
    plain = _strip_md_emphasis(clean_line)
    low = plain.lower()
    for lbl in labels:
        if low.startswith(lbl):
            rest = plain[len(lbl):].lstrip(" :—–-").strip()
            if rest:
                return rest
    return None


def _parse_markdown_table_stats(lines: list[str]) -> dict[str, str]:
    """Extract `{HEADER_UPPER: CELL}` from the first Markdown stat table (e.g. `|STR|DEX|...` or `|STR|AGI|...`)."""
    for i in range(len(lines) - 2):
        hdr = lines[i]
        sep = lines[i + 1]
        val = lines[i + 2]
        if "|" not in hdr or "|" not in sep or "|" not in val:
            continue
        if "---" not in sep and ":--" not in sep and "--:" not in sep:
            continue
        headers = [_strip_md_emphasis(c).upper() for c in hdr.strip("|").split("|")]
        values = [_strip_md_emphasis(c) for c in val.strip("|").split("|")]
        if len(headers) >= 4 and len(values) >= len(headers):
            return {h: values[idx] for idx, h in enumerate(headers) if h}
    return {}


def _parse_5e_ability_mod(cell: str) -> int | None:
    """Parse `+2` from `14 (+2)` or derive `(score - 10) // 2` from plain `14`."""
    m = _PARENS_MOD.search(cell)
    if m:
        return int(m.group(1))
    m_num = _FIRST_INT.search(cell)
    if m_num:
        return (int(m_num.group(1)) - 10) // 2
    return None


def parse_combat_stats(
    body_md: str,
    style: SheetStyle | str | None = None,
) -> dict[str, Any]:
    """Extract combat-ready fields from a Markdown stat block (5e-family or SRA2).

    Returns only fields that could be parsed cleanly; callers fall back to defaults
    for anything missing. Safe on arbitrary/adversarial input (linear scan).
    """
    if not body_md or not body_md.strip():
        return {}

    sra2_mode = is_sra2_style(style)
    raw_lines = body_md.splitlines()
    lines = [_clean_line(ln) for ln in raw_lines]
    out: dict[str, Any] = {}

    # 1. Name from first Markdown heading.
    for ln in lines:
        m = _HEADING.match(ln)
        if m:
            raw_name = _strip_md_emphasis(m.group(1))
            # Strip trailing parenthetical tag like "Spirit of Air (Summoned Spirit)"
            if "(" in raw_name and raw_name.endswith(")"):
                base = raw_name[: raw_name.rfind("(")].strip()
                if base:
                    raw_name = base
            if raw_name:
                out["name"] = raw_name
            break

    # 2. Parse attribute table (DEX for 5e init mod; AGI for SRA2 init mod).
    table = _parse_markdown_table_stats(lines)

    # Auto-detect SRA2 stat blocks even if encounter style is unset/mixed when
    # `Wound Thresholds` or `AGI` + `WIL` + `LOG` table is present.
    looks_sra2 = sra2_mode or (
        {"AGI", "WIL", "LOG"} <= set(table.keys())
        or any("wound threshold" in ln.lower() for ln in lines)
    )

    if looks_sra2:
        if "AGI" in table:
            m_agi = _FIRST_INT.search(table["AGI"])
            if m_agi:
                out["init_mod"] = int(m_agi.group(1))

        for ln in lines:
            plain = _strip_md_emphasis(ln)
            low = plain.lower()

            if "wound threshold" in low:
                # Example: "Wound Thresholds: Physical 6 / 9 / 12 (Kevlar Vest Armor 3) · Mental 3 / 6 / 9"
                phys_idx = low.find("physical")
                ment_idx = low.find("mental")
                if phys_idx != -1:
                    seg = plain[phys_idx:ment_idx] if ment_idx > phys_idx else plain[phys_idx:]
                    m_t = _THRESHOLDS_RE.search(seg)
                    if m_t:
                        out["phys_thresholds"] = [int(m_t.group(1)), int(m_t.group(2)), int(m_t.group(3))]
                if ment_idx != -1:
                    seg = plain[ment_idx:]
                    m_t = _THRESHOLDS_RE.search(seg)
                    if m_t:
                        out["mental_thresholds"] = [int(m_t.group(1)), int(m_t.group(2)), int(m_t.group(3))]
                if "immune to " in low:
                    imm_idx = low.find("immune to ")
                    end_paren = plain.find(")", imm_idx)
                    imm_txt = plain[imm_idx + len("immune to "): end_paren if end_paren != -1 else None].strip(" .;)")
                    if imm_txt:
                        out["immunities"] = imm_txt

            if "armor" in low and "armor" not in out:
                m_arm = _ARMOR_NUM_RE.search(plain)
                if m_arm:
                    out["armor"] = int(m_arm.group(1))

            if "condition monitor" in low:
                # Count `[ ]` boxes before "Light" and between "Light" and "Serious".
                light_pos = low.find("light")
                serious_pos = low.find("serious")
                if light_pos != -1:
                    l_count = plain[:light_pos].count("[ ]") + plain[:light_pos].count("[x]")
                    if l_count > 0:
                        out["light_count"] = min(6, l_count)
                if light_pos != -1 and serious_pos != -1 and serious_pos > light_pos:
                    s_seg = plain[light_pos:serious_pos]
                    s_count = s_seg.count("[ ]") + s_seg.count("[x]")
                    if s_count > 0:
                        out["serious_count"] = min(4, s_count)

        return out

    # 3. 5e-family extraction.
    if "DEX" in table:
        dex_mod = _parse_5e_ability_mod(table["DEX"])
        if dex_mod is not None:
            out["init_mod"] = dex_mod

    for ln in lines:
        if not ln:
            continue

        if "ac" not in out:
            val = _extract_labeled_value(ln, ("armor class", "ac"))
            if val is not None:
                m_ac = _FIRST_INT.search(val)
                if m_ac:
                    out["ac"] = max(0, int(m_ac.group(1)))

        if "hp_max" not in out:
            val = _extract_labeled_value(ln, ("hit points", "hp"))
            if val is not None:
                m_hp = _FIRST_INT.search(val)
                if m_hp:
                    out["hp_max"] = max(0, int(m_hp.group(1)))

        if "dr" not in out:
            val = _extract_labeled_value(ln, ("damage reduction", "dr"))
            if val is not None:
                m_dr = _FIRST_INT.search(val)
                if m_dr:
                    out["dr"] = max(0, int(m_dr.group(1)))
            elif "dr " in ln.lower() or "damage reduction" in ln.lower():
                m_dr = _DR_INLINE_RE.search(_strip_md_emphasis(ln))
                if m_dr:
                    out["dr"] = max(0, int(m_dr.group(1)))

        init_val = _extract_labeled_value(ln, ("initiative",))
        if init_val is not None:
            m_init = _SIGNED_INT.search(init_val)
            if m_init:
                out["init_mod"] = int(m_init.group(1))

        if "vulnerabilities" not in out:
            val = _extract_labeled_value(ln, ("damage vulnerabilities", "vulnerabilities"))
            if val:
                out["vulnerabilities"] = val[:500]

        if "resistances" not in out:
            val = _extract_labeled_value(ln, ("damage resistances", "resistances"))
            if val:
                out["resistances"] = val[:500]

        if "immunities" not in out:
            val = _extract_labeled_value(ln, ("damage immunities",))
            if val:
                out["immunities"] = val[:500]

        if "condition_immunities" not in out:
            val = _extract_labeled_value(ln, ("condition immunities",))
            if val:
                out["condition_immunities"] = val[:500]

    return out


def extract_character_combat_stats(record: Any) -> dict[str, Any]:
    """Compute live combat-tracker stats from a saved `CharacterRecord` via its builder."""
    style = resolve_style(record.style)
    parsed = parse_character(style, record.character_data or {})
    vd = get_builder(style)(parsed).build()

    if is_sra2_style(style):
        wounds = vd.get("wounds") or {}
        phys = wounds.get("physical_thresholds") or [3, 6, 9]
        ment = wounds.get("mental_thresholds") or [3, 6, 9]
        light_boxes = list(wounds.get("light") or [False, False])
        serious_boxes = list(wounds.get("serious") or [False])
        attrs = vd.get("attributes") or {}
        agi = int(attrs.get("AGI", 2)) if isinstance(attrs, dict) else 2
        return {
            "name": record.name,
            "init_mod": agi,
            "armor": int(vd.get("armor_total") or 0),
            "phys_thresholds": [int(x) for x in phys[:3]] if len(phys) >= 3 else [3, 6, 9],
            "mental_thresholds": [int(x) for x in ment[:3]] if len(ment) >= 3 else [3, 6, 9],
            "light": [bool(x) for x in light_boxes],
            "serious": [bool(x) for x in serious_boxes],
            "incapacitated": bool(wounds.get("incapacitated", False)),
            "stim_patch_active": bool(wounds.get("stim_patch_active", False)),
        }

    hp = vd.get("hp") or {}
    return {
        "name": record.name,
        "hp_max": max(0, int(hp.get("maximum") or 10)),
        "hp_current": max(0, int(hp.get("current") if hp.get("current") is not None else (hp.get("maximum") or 10))),
        "hp_temp": max(0, int(hp.get("temp") or 0)),
        "ac": max(0, int(vd.get("ac") or 10)),
        "dr": max(0, int(vd.get("damage_reduction") or 0)),
        "init_mod": int(vd.get("initiative") or 0),
    }
