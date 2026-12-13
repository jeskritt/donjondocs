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
from app.services.combat_conditions import is_draw_steel_style, is_sra2_style, resolve_style
from app.services.combat_difficulty import normalize_cr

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
_PAREN_CR_RE = re.compile(r"\(\s*(?:BASE\s+)?CR\s*([0-9]+(?:/[0-9]+)?)\s*\)", re.IGNORECASE)
_CHALLENGE_INLINE_RE = re.compile(
    r"\b(?:BASE\s+CHALLENGE|CHALLENGE\s+RATING|CHALLENGE|CR)\b\s*[:.]?\s*([0-9]+(?:/[0-9]+)?)",
    re.IGNORECASE,
)
_SD_LEVEL_RE = re.compile(r"\b(?:LV|LEVEL)\s*[:.]?\s*(\d{1,2})\b", re.IGNORECASE)
_SD_AC_INLINE_RE = re.compile(r"\bAC\s+(\d{1,2})\b", re.IGNORECASE)
_SD_HP_INLINE_RE = re.compile(r"\bHP\s+(\d{1,4})\b", re.IGNORECASE)
_SD_DEX_INLINE_RE = re.compile(r"(?:^|[,\s])D\s*([+-]\d+)\b")
_A5E_ROLE_RE = re.compile(r"\b(elite|horde|heroic)\b", re.IGNORECASE)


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
    heading_idx: int | None = None
    for idx, ln in enumerate(lines):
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
            heading_idx = idx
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

    # 2.5 Draw Steel stat-block extraction (Level X Org Role, EV X, Stamina X, Speed X, Stability X).
    if is_draw_steel_style(style) or (
        {"M", "A", "R", "I", "P"} <= set(table.keys())
        and any("stamina" in ln.lower() for ln in lines)
    ):
        ds_out: dict[str, Any] = {}
        if "name" in out:
            ds_out["name"] = out["name"]
        joined = "\n".join(_strip_md_emphasis(ln) for ln in lines[:12])
        m_lvl = re.search(r"\bLevel\s+(\d{1,2})\b", joined, re.IGNORECASE)
        if m_lvl:
            ds_out["level"] = int(m_lvl.group(1))
        for org_tok in ("solo", "leader", "elite", "platoon", "horde", "minion", "retainer"):
            if re.search(rf"\b{org_tok}\b", joined, re.IGNORECASE):
                ds_out["organization"] = org_tok
                break
        for role_tok in ("Ambusher", "Artillery", "Brute", "Controller", "Defender", "Harrier", "Hexer", "Mount", "Support"):
            if re.search(rf"\b{role_tok}\b", joined, re.IGNORECASE):
                ds_out["role"] = role_tok
                break
        m_ev = re.search(r"\bEV\s+(\d{1,4})(?:\s+for\s+4\s+minions)?", joined, re.IGNORECASE)
        if m_ev:
            ev_num = int(m_ev.group(1))
            ds_out["ev"] = ev_num
            if ds_out.get("organization") == "minion" or "minion" in m_ev.group(0).lower():
                ds_out["ev_per_four"] = ev_num
        m_stam = re.search(r"\bStamina\s*:?\s*(\d{1,5})\b", joined, re.IGNORECASE)
        if m_stam:
            ds_out["hp_max"] = int(m_stam.group(1))
            ds_out["hp_current"] = int(m_stam.group(1))
        m_spd = re.search(r"\bSpeed\s*:?\s*(\d{1,2})\b", joined, re.IGNORECASE)
        if m_spd:
            ds_out["speed"] = int(m_spd.group(1))
        m_stb = re.search(r"\bStability\s*:?\s*([+-]?\d{1,2})\b", joined, re.IGNORECASE)
        if m_stb:
            ds_out["stability"] = int(m_stb.group(1))
        m_fs = re.search(r"\bFree\s+Strike\s*:?\s*(\d{1,2})\b", joined, re.IGNORECASE)
        if m_fs:
            ds_out["free_strike"] = int(m_fs.group(1))
        m_sz = re.search(r"\bSize\s*:?\s*([0-9]+[TSML]?)\b", joined, re.IGNORECASE)
        if m_sz:
            ds_out["size"] = m_sz.group(1)
        for ln in lines[:14]:
            imm = _extract_labeled_value(ln, ("immunities", "immunity"))
            if imm:
                ds_out["immunities"] = imm
            wk = _extract_labeled_value(ln, ("weaknesses", "weakness"))
            if wk:
                ds_out["weaknesses"] = wk
            wc = _extract_labeled_value(ln, ("with captain",))
            if wc:
                ds_out["with_captain"] = wc
        return ds_out

    # 3. 5e-family / Shadowdark extraction.
    resolved_style = resolve_style(style) if style is not None else None
    if "DEX" in table:
        dex_mod = _parse_5e_ability_mod(table["DEX"])
        if dex_mod is not None:
            out["init_mod"] = dex_mod

    # Inspect header/subtitle lines immediately following heading for A5e role tags
    # (`*Elite Medium Humanoid (CR 5)*`, `HORDE SMALL HUMANOID`, `HEROIC LARGE BEAST`)
    # and inline `(CR X)` markers without false-matching action text further down.
    header_window = lines[(heading_idx + 1 if heading_idx is not None else 0) : (heading_idx + 6 if heading_idx is not None else 5)]
    for hln in header_window:
        plain_h = _strip_md_emphasis(hln)
        if not plain_h or set(plain_h) <= {"_", "-", "*", " "}:
            continue
        low_h = plain_h.lower()
        if low_h.startswith(("armor class", "ac ", "hit points", "hp ")):
            break
        if "monster_role" not in out:
            m_role = _A5E_ROLE_RE.search(plain_h)
            if m_role:
                out["monster_role"] = m_role.group(1).lower()
        if "cr" not in out:
            m_pcr = _PAREN_CR_RE.search(plain_h)
            if m_pcr:
                norm = normalize_cr(m_pcr.group(1))
                if norm is not None:
                    out["cr"] = norm

    for ln in lines:
        if not ln:
            continue
        plain_ln = _strip_md_emphasis(ln)

        if "cr" not in out:
            cr_val = _extract_labeled_value(ln, ("base challenge", "challenge rating", "challenge", "cr"))
            if cr_val is not None:
                norm = normalize_cr(cr_val.split()[0] if cr_val.split() else cr_val)
                if norm is not None:
                    out["cr"] = norm
            elif "(cr " in plain_ln.lower():
                m_pcr = _PAREN_CR_RE.search(plain_ln)
                if m_pcr:
                    norm = normalize_cr(m_pcr.group(1))
                    if norm is not None:
                        out["cr"] = norm
            elif "base challenge" in plain_ln.lower():
                m_ch = _CHALLENGE_INLINE_RE.search(plain_ln)
                if m_ch:
                    norm = normalize_cr(m_ch.group(1))
                    if norm is not None:
                        out["cr"] = norm

        if resolved_style == SheetStyle.SHADOWDARK or (
            _SD_AC_INLINE_RE.search(plain_ln) and _SD_HP_INLINE_RE.search(plain_ln) and _SD_LEVEL_RE.search(plain_ln)
        ):
            if "ac" not in out:
                m_sd_ac = _SD_AC_INLINE_RE.search(plain_ln)
                if m_sd_ac:
                    out["ac"] = max(0, int(m_sd_ac.group(1)))
            if "hp_max" not in out:
                m_sd_hp = _SD_HP_INLINE_RE.search(plain_ln)
                if m_sd_hp:
                    out["hp_max"] = max(0, int(m_sd_hp.group(1)))
            if "init_mod" not in out:
                m_sd_dex = _SD_DEX_INLINE_RE.search(plain_ln)
                if m_sd_dex:
                    out["init_mod"] = int(m_sd_dex.group(1))
            if "level" not in out:
                m_lv = _SD_LEVEL_RE.search(plain_ln)
                if m_lv:
                    lv_num = int(m_lv.group(1))
                    if 0 <= lv_num <= 20:
                        out["level"] = lv_num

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


def _parse_signed_mod(val: Any, default: int = 0) -> int:
    """Parse an integer or signed modifier string like `'+3'`, `'-1'`, `'0'` cleanly."""
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, (int, float)):
        return int(val)
    m = _SIGNED_INT.search(str(val))
    return int(m.group(1)) if m else default


def _stringify_mods(val: Any) -> str:
    """Convert a character defense list (`['fire', 'cold']`) or string into a compact string."""
    if not val:
        return ""
    if isinstance(val, str):
        return val.strip()[:500]
    if isinstance(val, (list, tuple, set)):
        parts = [str(x).strip() for x in val if str(x).strip()]
        return ", ".join(parts)[:500]
    return str(val).strip()[:500]


def extract_character_combat_stats(record: Any) -> dict[str, Any]:
    """Compute live combat-tracker stats from a saved `CharacterRecord` via its builder."""
    style = resolve_style(record.style)
    parsed = parse_character(style, record.character_data or {})
    vd = get_builder(parsed).build()

    if is_sra2_style(style):
        wounds = vd.get("wounds") or {}
        light_boxes = [bool(x) for x in (wounds.get("light_boxes") or [False, False])]
        serious_boxes = [bool(x) for x in (wounds.get("serious_boxes") or [False])]
        thresholds = wounds.get("thresholds") or []

        # Prefer Main armor thresholds when equipped, otherwise first (No armor) row.
        phys_row = next(
            (r for r in thresholds if str(r.get("label", "")).lower().startswith("main armor")),
            thresholds[0] if thresholds else None,
        )
        ment_row = next(
            (r for r in thresholds if str(r.get("label", "")).lower().startswith("mental")),
            None,
        )
        phys_t = (
            [int(phys_row["light"]), int(phys_row["serious"]), int(phys_row["incap"])]
            if isinstance(phys_row, dict)
            else [3, 6, 9]
        )
        ment_t = (
            [int(ment_row["light"]), int(ment_row["serious"]), int(ment_row["incap"])]
            if isinstance(ment_row, dict)
            else [3, 6, 9]
        )

        main_armor = next((a for a in (getattr(parsed, "armor", None) or []) if a.slot == "main"), None)
        armor_total = (int(main_armor.rating) if main_armor is not None else 0) + int(
            wounds.get("amp_armor_bonus") or 0
        )
        agi = int(getattr(parsed, "agility", 2) or 2)
        return {
            "name": record.name,
            "init_mod": agi,
            "armor": max(0, armor_total),
            "phys_thresholds": phys_t,
            "mental_thresholds": ment_t,
            "light": light_boxes,
            "serious": serious_boxes,
            "incapacitated": bool(wounds.get("incapacitated", False)),
            "stim_patch_active": bool(wounds.get("stim_patch_active", False)),
        }

    if is_draw_steel_style(style):
        vitals = vd.get("vitals") or {}
        tact = vd.get("tactical") or {}
        top_bar = vd.get("top_bar") or {}
        return {
            "name": record.name,
            "level": max(1, min(10, int(top_bar.get("level") or getattr(parsed, "level", 1)))),
            "hp_max": max(1, int(vitals.get("stamina_max") or 21)),
            "hp_current": int(vitals.get("stamina_current") if vitals.get("stamina_current") is not None else 21),
            "hp_temp": max(0, int(vitals.get("stamina_temp") or 0)),
            "immunities": ", ".join(tact.get("immunities") or []),
            "weaknesses": ", ".join(tact.get("weaknesses") or []),
            "organization": "hero",
            "speed": int(tact.get("speed") or 5),
            "stability": int(tact.get("stability") or 0),
            "size": str(tact.get("size") or "1M"),
            "recoveries_current": int(vitals.get("recoveries_current") or 0),
            "recoveries_max": int(vitals.get("recoveries_max") or 0),
            "victories": int(top_bar.get("victories") or 0),
            "heroic_resource_name": str(vitals.get("heroic_resource_name") or ""),
            "heroic_resource_current": int(vitals.get("heroic_resource_current") or 0),
        }

    top_bar = vd.get("top_bar") or {}
    combat = vd.get("combat") or {}
    hp_max_raw = top_bar.get("hp_max")
    if hp_max_raw is None:
        hp_max_raw = getattr(parsed, "hp_max", 10)
    hp_max = max(0, int(hp_max_raw or 0))

    hp_cur_raw = top_bar.get("hp_current")
    if hp_cur_raw is None:
        hp_cur_raw = getattr(parsed, "hp_current", hp_max)
    hp_cur = max(0, int(hp_cur_raw if hp_cur_raw is not None else hp_max))

    hp_temp_raw = combat.get("hp_temp")
    if hp_temp_raw is None:
        hp_temp_raw = getattr(parsed, "hp_temp", 0)

    ac_raw = top_bar.get("ac")
    dr_raw = top_bar.get("dr")
    if dr_raw is None and isinstance(vd.get("dr_breakdown"), dict):
        dr_raw = vd["dr_breakdown"].get("total")

    lv_raw = top_bar.get("level")
    if lv_raw is None:
        lv_raw = getattr(parsed, "level", 1)
    min_lv = 0 if style == SheetStyle.SHADOWDARK else 1
    char_level = max(min_lv, min(20, int(lv_raw if lv_raw is not None else 1)))

    return {
        "name": record.name,
        "level": char_level,
        "hp_max": hp_max,
        "hp_current": hp_cur,
        "hp_temp": max(0, int(hp_temp_raw or 0)),
        "ac": max(0, int(ac_raw if ac_raw is not None else 10)),
        "dr": max(0, int(dr_raw or 0)),
        "init_mod": _parse_signed_mod(top_bar.get("initiative"), default=0),
        "vulnerabilities": _stringify_mods(combat.get("vulnerabilities")),
        "resistances": _stringify_mods(combat.get("resistances")),
        "immunities": _stringify_mods(combat.get("immunities")),
    }
