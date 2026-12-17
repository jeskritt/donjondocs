"""
AI Helper Docstring
Purpose: Unified stat-block preset extractor and library listing service shared across all rule systems. Bridges `GlobalAbility` (Shadowrun Vehicles/Drones/Contacts/Spirits/Threats), `GlobalItem` (5e/A5e/UM5/Voidrunner Vehicles/Mounts/Drones/Pets), and the user-visible `Creature` catalog into a single `StatBlockPreset` format consumed by `allies.py`, `shadow_amps.py`, and `equipment.py`.
Interactions:
- `app.services.global_items_service.{list_abilities, list_items}`: system-scoped rulebook catalogs.
- `app.services.creature_service.list_creatures_visible_to`: user's own + public Creature Catalog entries.
- `app.ui.components.sheet.allies`: populates the "Seed from Library / Creature Catalog" dropdown.
- `app.ui.components.sheet_anarchy.shadow_amps` & `app.ui.components.sheet.equipment`: drives the "Also create stat block in Allies & Stat Blocks" checkbox.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import re
from typing import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.char_sheet import GlobalAbility, GlobalItem
from app.rule_systems import SheetStyle, short_label_for_style
from app.services.creature_service import list_creatures_visible_to
from app.services.global_items_service import list_abilities, list_items
from app.user_context import UserContext

_DESC_CR_RE = re.compile(r"\(\s*(?:Base\s+)?CR\s*([0-9]+(?:/[0-9]+)?)\s*\)", re.IGNORECASE)

# Item `type` values (case-insensitive) that represent entities working *with*
# a character and warrant seeding an Allies & Stat Blocks entry even when
# backed by a legacy CSV row without an explicit JSON `stat_block_md`.
STAT_BLOCK_ITEM_TYPES: dict[str, str] = {
    "vehicle": "Vehicle",
    "vehicles": "Vehicle",
    "mech": "Vehicle",
    "starship": "Vehicle",
    "drone": "Drone",
    "drones": "Drone",
    "robot": "Companion",
    "mount": "Companion",
    "mounts": "Companion",
    "pet": "Pet",
    "companion": "Companion",
}


@dataclass(frozen=True)
class StatBlockPreset:
    """One selectable entry in the Allies & Stat Blocks / Combat Tracker library picker."""

    key: str
    label: str
    name: str
    ally_type: str
    body_md: str
    source_group: str  # "Library" | "Creature Catalog"
    creature_id: str | None = None
    challenge_rating: str = ""
    extra_meta: dict | None = None
    source_system: str = ""
    source_book: str = ""


def _parse_json_dict(raw: str | None) -> dict | None:
    if not raw or not isinstance(raw, str):
        return None
    stripped = raw.strip()
    if not stripped.startswith("{"):
        return None
    try:
        parsed = json.loads(stripped)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


_DH_BP_COST_BY_TYPE: dict[str, int] = {
    "minion": 1,
    "social": 1,
    "support": 1,
    "horde": 2,
    "ranged": 2,
    "skulk": 2,
    "standard": 2,
    "leader": 3,
    "bruiser": 4,
    "solo": 5,
}


def extract_ability_stat_block(row: GlobalAbility) -> dict:
    """Extract structured Amp metadata and optional Allies stat block from a `GlobalAbility` row."""
    meta = _parse_json_dict(row.features) or {}
    return {
        "amp_type": meta.get("amp_type"),
        "rating": int(meta.get("rating", 1) or 0),
        "essence_cost": float(meta.get("essence_cost", 0.0) or 0.0),
        "effects": meta.get("effects") if isinstance(meta.get("effects"), list) else [],
        "ally_type": meta.get("ally_type"),
        "stat_block_md": meta.get("stat_block_md") or "",
        "stat_block_only": bool(meta.get("stat_block_only", False)),
        "summary": row.description or "",
        "ds_monster": meta.get("ds_monster") if isinstance(meta.get("ds_monster"), dict) else None,
        "monster_family": str(meta.get("monster_family") or ""),
        "malice_features": meta.get("malice_features") if isinstance(meta.get("malice_features"), list) else [],
        "dh_adversary": meta.get("dh_adversary") if isinstance(meta.get("dh_adversary"), dict) else None,
        "dh_environment": meta.get("dh_environment") if isinstance(meta.get("dh_environment"), dict) else None,
        "a5e_monster": meta.get("a5e_monster") if isinstance(meta.get("a5e_monster"), dict) else None,
        "um5_monster": meta.get("um5_monster") if isinstance(meta.get("um5_monster"), dict) else None,
        "um5_trait": meta.get("um5_trait") if isinstance(meta.get("um5_trait"), dict) else None,
        "template_meta": (
            meta.get("template_meta")
            if isinstance(meta.get("template_meta"), dict)
            else (meta.get("um5_trait") if isinstance(meta.get("um5_trait"), dict) else None)
        ),
        "cr": str(meta.get("cr") or (meta.get("a5e_monster") or {}).get("cr") or (meta.get("um5_monster") or {}).get("cr") or ""),
    }


def _synthesize_legacy_vehicle_md(row: GlobalItem, ally_type: str) -> str:
    """Build a clean starter Markdown stat block for legacy CSV Vehicle/Mount items."""
    details = []
    if row.value:
        details.append(f"**Cost:** {row.value}")
    if row.weight and row.weight not in {"-", "—"}:
        details.append(f"**Weight:** {row.weight}")
    meta_line = " &emsp; ".join(details)
    summary = (row.description or row.effects or "").strip()
    lines = [
        "___",
        f"> ## {row.name}",
        f"> *{ally_type} ({row.source})*",
        "> ___",
    ]
    if meta_line:
        lines.append(f"> {meta_line}")
    if summary:
        lines.append(f"> {summary}")
    lines.extend([
        "> ___",
        "> ### Notes & Modifications",
        "> *Customize speed, armor, HP, crew, and mounted armament here.*",
    ])
    return "\n".join(lines)


def extract_item_stat_block(row: GlobalItem) -> dict:
    """Extract inline summary/description and optional Allies stat block from a `GlobalItem` row.

    Supports both:
    - Rich JSON catalogs where `row.effects` is a JSON dict with `summary`,
      `ally_type`, and `stat_block_md`.
    - Legacy CSV catalogs where `row.type` is e.g. `"Vehicle"` or `"Mount"`
      (synthesizes a starter Markdown stat block pre-filled with the CSV stats).
    """
    effects_json = _parse_json_dict(row.effects)
    if effects_json is not None:
        return {
            "summary": str(effects_json.get("summary") or ""),
            "description": row.description or "",
            "ally_type": effects_json.get("ally_type"),
            "stat_block_md": str(effects_json.get("stat_block_md") or ""),
        }

    inferred_type = STAT_BLOCK_ITEM_TYPES.get((row.type or "").strip().lower())
    stat_md = _synthesize_legacy_vehicle_md(row, inferred_type) if inferred_type else ""
    return {
        "summary": row.effects or "",
        "description": row.description or "",
        "ally_type": inferred_type,
        "stat_block_md": stat_md,
    }


async def list_ally_presets(
    session: AsyncSession,
    style: SheetStyle,
    current_user: UserContext,
    *,
    include_styles: Sequence[SheetStyle] | None = None,
    references: Sequence[str] | None = None,
) -> list[StatBlockPreset]:
    """Return combined System Library + Creature Catalog stat blocks for `Allies & Stat Blocks`.

    By default queries only `style` (all source books). Pass `include_styles` to
    cross-browse compatible systems (e.g. D&D 2024 + D&D 2014 + A5e + Voidrunner),
    and `references` to filter to specific source books.

    Shadowdark characters intentionally skip Vehicle items (matching `ally_type_options`).
    """
    target_styles: list[SheetStyle] = list(include_styles) if include_styles else [style]
    multi_system = len(target_styles) > 1
    presets: list[StatBlockPreset] = []
    seen_keys: set[str] = set()

    # 1. System-scoped GlobalAbility stat blocks (e.g., 5e/A5e/Voidrunner Monsters, Shadowrun Threats, Draw Steel Monsters, Daggerheart Adversaries).
    ability_rows = await list_abilities(
        session, target_styles, owner_id=current_user.id, references=references
    )
    for row in ability_rows:
        info = extract_ability_stat_block(row)
        stat_md = (info["stat_block_md"] or "").strip()
        ally_type = info["ally_type"]
        if not stat_md or not ally_type:
            continue
        if ally_type in {"Malice", "Trait"}:
            continue
        if style == SheetStyle.SHADOWDARK and ally_type == "Vehicle":
            continue
        key = f"lib:ability:{row.id}"
        if key in seen_keys:
            continue
        seen_keys.add(key)
        ds_m = info.get("ds_monster")
        dh_adv = info.get("dh_adversary")
        dh_env = info.get("dh_environment")
        a5e_m = info.get("a5e_monster")
        um5_m = info.get("um5_monster")
        ref_tag = (row.reference or "").strip()
        sys_short = short_label_for_style(row.source)
        cr_str = (info.get("cr") or "").strip()
        if not cr_str and row.description:
            m_cr = _DESC_CR_RE.search(row.description)
            if m_cr:
                cr_str = m_cr.group(1)

        extra_meta: dict | None = ds_m
        if ds_m and style == SheetStyle.DRAW_STEEL:
            org_lbl = str(ds_m.get("organization") or "").title()
            ev_val = ds_m.get("ev", 0)
            lvl_val = ds_m.get("level", 1)
            lbl = f"[{ally_type} · L{lvl_val} {org_lbl} · EV {ev_val}] {row.name}"
        elif dh_adv and style == SheetStyle.DAGGERHEART:
            t_val = int(dh_adv.get("tier") or 1)
            adv_t = str(dh_adv.get("adv_type") or "standard").lower()
            diff_val = dh_adv.get("difficulty", 11)
            bp_val = _DH_BP_COST_BY_TYPE.get(adv_t, 2)
            bp_lbl = "1 BP/grp" if adv_t == "minion" else f"{bp_val} BP"
            book_part = f" · {ref_tag}" if ref_tag else ""
            lbl = f"[Adversary · T{t_val} {adv_t.title()} · Diff {diff_val} · {bp_lbl}{book_part}] {row.name}"
            extra_meta = {"kind": "adversary", **dh_adv}
        elif dh_env and style == SheetStyle.DAGGERHEART:
            t_val = int(dh_env.get("tier") or 1)
            env_t = str(dh_env.get("env_type") or "Exploration")
            diff_lbl = str(dh_env.get("difficulty_label") or dh_env.get("difficulty") or "11")
            book_part = f" · {ref_tag}" if ref_tag else ""
            lbl = f"[Environment · T{t_val} {env_t} · Diff {diff_lbl}{book_part}] {row.name}"
            extra_meta = {"kind": "environment", **dh_env}
        elif a5e_m:
            role_raw = str(a5e_m.get("monster_role") or "standard").lower()
            parts = []
            if cr_str:
                parts.append(f"CR {cr_str}")
            if role_raw in {"elite", "horde", "heroic"}:
                parts.append(role_raw.title())
            elif a5e_m.get("legendary"):
                parts.append("Legendary")
            else:
                parts.append(str(ally_type))
            if ref_tag:
                parts.append(ref_tag)
            elif multi_system:
                parts.append(sys_short)
            lbl = f"[{' · '.join(parts)}] {row.name}"
            extra_meta = dict(a5e_m)
        elif um5_m:
            parts = []
            if cr_str:
                parts.append(f"CR {cr_str}")
            cat_lbl = str(um5_m.get("category") or ally_type)
            parts.append(cat_lbl)
            if ref_tag:
                parts.append(ref_tag)
            elif multi_system:
                parts.append(sys_short)
            lbl = f"[{' · '.join(parts)}] {row.name}"
            extra_meta = dict(um5_m)
        else:
            parts = [str(ally_type)]
            if cr_str:
                parts.insert(0, f"CR {cr_str}")
            if ref_tag:
                parts.append(ref_tag)
            elif multi_system:
                parts.append(sys_short)
            lbl = f"[{' · '.join(parts)}] {row.name}"
        presets.append(
            StatBlockPreset(
                key=key,
                label=lbl,
                name=row.name,
                ally_type=str(ally_type),
                body_md=stat_md,
                source_group="Library",
                challenge_rating=cr_str,
                extra_meta=extra_meta,
                source_system=row.source or "",
                source_book=ref_tag,
            )
        )

    # 2. System-scoped GlobalItem stat blocks (e.g., UM5/Voidrunner Vehicles, A5e/5e Mounts & Companions).
    item_rows = await list_items(
        session, target_styles, owner_id=current_user.id, references=references
    )
    for row in item_rows:
        info = extract_item_stat_block(row)
        stat_md = (info["stat_block_md"] or "").strip()
        ally_type = info["ally_type"]
        if not stat_md or not ally_type:
            continue
        if style == SheetStyle.SHADOWDARK and ally_type == "Vehicle":
            continue
        key = f"lib:item:{row.id}"
        if key in seen_keys:
            continue
        seen_keys.add(key)
        ref_tag = (row.reference or "").strip()
        sys_short = short_label_for_style(row.source)
        book_part = f" · {ref_tag}" if ref_tag else (f" · {sys_short}" if multi_system else "")
        presets.append(
            StatBlockPreset(
                key=key,
                label=f"[Library · {ally_type}{book_part}] {row.name}",
                name=row.name,
                ally_type=str(ally_type),
                body_md=stat_md,
                source_group="Library",
                source_system=row.source or "",
                source_book=ref_tag,
            )
        )

    # 3. User-visible Creature Catalog entries (own + public shared creatures).
    creatures = await list_creatures_visible_to(session, current_user)
    for cr in creatures:
        ctype_low = (cr.creature_type or "").lower()
        if "vehicle" in ctype_low:
            inferred_ally_type = "Vehicle"
        elif style == SheetStyle.SHADOWRUN_ANARCHY_2:
            inferred_ally_type = "NPC / Threat"
        else:
            inferred_ally_type = "Companion"
        if style == SheetStyle.SHADOWDARK and inferred_ally_type == "Vehicle":
            continue
        tag = cr.creature_type or inferred_ally_type
        c_role = (getattr(cr, "monster_role", None) or "standard").strip().lower()
        role_meta = {"monster_role": c_role} if c_role and c_role != "standard" else None
        role_labels = {
            "elite": "Elite",
            "horde": "Horde",
            "heroic": "Heroic",
            "minion_1hp": "1-HP Minion",
            "minion_um5": "UM5 Minion",
            "minion_um5_drone": "UM5 Drone",
            "minion_mcdm": "MCDM Minion",
        }
        role_sfx = f" · {role_labels[c_role]}" if c_role in role_labels else ""
        key = f"catalog:creature:{cr.id}"
        presets.append(
            StatBlockPreset(
                key=key,
                label=f"[Creature Catalog · {tag}{role_sfx}] {cr.name}",
                name=cr.name,
                ally_type=inferred_ally_type,
                body_md=cr.body_md or "",
                source_group="Creature Catalog",
                creature_id=cr.id,
                challenge_rating=(cr.challenge_rating or "").strip(),
                extra_meta=role_meta,
                source_system="Creature Catalog",
                source_book="Creature Catalog",
            )
        )

    return presets


async def list_draw_steel_malice_sets(
    session: AsyncSession,
    owner_id: str | None = None,
) -> list[dict]:
    """Return all Draw Steel Malice feature sets (`Basic Malice` + 63 monster family sets)."""
    rows = await list_abilities(session, SheetStyle.DRAW_STEEL, owner_id=owner_id)
    out: list[dict] = []
    for row in rows:
        info = extract_ability_stat_block(row)
        if info.get("ally_type") != "Malice" or not info.get("malice_features"):
            continue
        out.append(
            {
                "name": row.name,
                "monster_family": info.get("monster_family") or row.name.replace(" Malice", ""),
                "features": info["malice_features"],
                "reference": row.reference or "Draw Steel: Monsters",
            }
        )
    # Basic Malice always first, then alphabetical by family.
    out.sort(key=lambda x: (0 if x["monster_family"].lower() == "basic" else 1, x["name"].lower()))
    return out


_TEMPLATE_CATEGORY_ORDER: dict[str, int] = {
    "SRD 5.1 Template": 0,
    "A5e Template": 1,
    "GeneFunk Template": 2,
    "Adversary Trait": 3,
    "Animyst Trait": 4,
    "Additional Equipment": 5,
    "Bespoke Customization": 6,
    "Martial Discipline": 7,
    "Antecedent Mutation": 8,
    "Grenade": 9,
}

_HD_COUNT_RE = re.compile(r"\(\s*(\d{1,3})d(\d{1,2})(?:\s*([+-])\s*(\d{1,4}))?\s*", re.IGNORECASE)
_CR_LADDER: tuple[str, ...] = (
    "0", "1/8", "1/4", "1/2",
    *(str(i) for i in range(1, 31)),
)


async def list_monster_templates(
    session: AsyncSession,
    styles: SheetStyle | Sequence[SheetStyle],
    owner_id: str | None = None,
    *,
    primary_style: SheetStyle | None = None,
) -> list[dict]:
    """Return attachable Monster Templates / Adversary Traits across one or more 5e-family systems."""
    target_styles: list[SheetStyle] = [styles] if isinstance(styles, SheetStyle) else list(styles)
    if not target_styles:
        return []
    prim_val = (primary_style or target_styles[0]).value
    rows = await list_abilities(session, target_styles, owner_id=owner_id)
    out: list[dict] = []
    for row in rows:
        info = extract_ability_stat_block(row)
        tmeta = info.get("template_meta")
        if info.get("ally_type") != "Trait" or not tmeta:
            continue
        cat = str(tmeta.get("category") or "Template")
        ref = (row.reference or "").strip()
        delta_bits = []
        if int(tmeta.get("ac_delta") or 0):
            delta_bits.append(f"+{int(tmeta['ac_delta'])} AC")
        if int(tmeta.get("hp_mult") or 1) > 1:
            delta_bits.append(f"×{int(tmeta['hp_mult'])} HP")
        if tmeta.get("max_hit_dice"):
            delta_bits.append("Max HD")
        if int(tmeta.get("cr_delta") or 0):
            delta_bits.append(f"+{int(tmeta['cr_delta'])} CR")
        if int(tmeta.get("hp_per_hd") or 0):
            delta_bits.append(f"+{int(tmeta['hp_per_hd'])} HP/HD")
        if str(tmeta.get("set_monster_role") or "").lower() == "elite":
            delta_bits.append("Elite")
        if tmeta.get("resistances") and not delta_bits:
            delta_bits.append(f"Res: {tmeta['resistances']}")
        delta_s = f" · {', '.join(delta_bits)}" if delta_bits else ""
        out.append({
            "id": row.id,
            "name": row.name,
            "category": cat,
            "reference": ref,
            "source_system": row.source or "",
            "label": f"[{cat}{delta_s}] {row.name}",
            "body_md": str(tmeta.get("body_md") or info.get("stat_block_md") or ""),
            "ac_delta": int(tmeta.get("ac_delta") or 0),
            "cr_delta": int(tmeta.get("cr_delta") or 0),
            "hp_per_hd": int(tmeta.get("hp_per_hd") or 0),
            "hp_mult": max(1, int(tmeta.get("hp_mult") or 1)),
            "max_hit_dice": bool(tmeta.get("max_hit_dice", False)),
            "cr_formula": str(tmeta.get("cr_formula") or ""),
            "set_monster_role": str(tmeta.get("set_monster_role") or ""),
            "vulnerabilities": str(tmeta.get("vulnerabilities") or ""),
            "resistances": str(tmeta.get("resistances") or ""),
            "immunities": str(tmeta.get("immunities") or ""),
            "condition_immunities": str(tmeta.get("condition_immunities") or ""),
            "prefix_name": str(tmeta.get("prefix_name") or ""),
        })
    out.sort(
        key=lambda x: (
            0 if x["source_system"] == prim_val else 1,
            _TEMPLATE_CATEGORY_ORDER.get(x["category"], 99),
            x["name"].lower(),
        )
    )
    return out


async def list_um5_adversary_traits(
    session: AsyncSession,
    owner_id: str | None = None,
) -> list[dict]:
    """Return all Ultramodern5 Adversary Traits, Equipment & Bespoke Customizations."""
    return await list_monster_templates(session, [SheetStyle.UM5], owner_id=owner_id)


def _step_cr(cr_str: str, steps: int) -> str:
    if not cr_str or steps <= 0:
        return cr_str
    try:
        idx = _CR_LADDER.index(cr_str)
    except ValueError:
        return cr_str
    return _CR_LADDER[min(len(_CR_LADDER) - 1, idx + steps)]


def _merge_csv_terms(base: str, additions: list[str]) -> str:
    parts = [p.strip() for p in (base or "").split(",") if p.strip()]
    seen = {p.lower() for p in parts}
    for add in additions:
        for tok in (add or "").split(","):
            t = tok.strip()
            if t and t.lower() not in seen:
                parts.append(t)
                seen.add(t.lower())
    return ", ".join(parts)


def _cr_to_float(cr_str: str) -> float:
    s = (cr_str or "").strip()
    if not s:
        return 0.0
    if "/" in s:
        num, _, den = s.partition("/")
        try:
            return float(num) / float(den)
        except (ValueError, ZeroDivisionError):
            return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def _parse_con_mod_from_md(body_md: str) -> int:
    """Extract CON modifier from a 5e/A5e Markdown ability table (`|STR|DEX|CON|...`)."""
    lines = [ln.lstrip("> ").strip() for ln in (body_md or "").splitlines()]
    for i in range(len(lines) - 2):
        hdr, sep, val = lines[i], lines[i + 1], lines[i + 2]
        if "|" in hdr and "---" in sep and "|" in val:
            headers = [c.replace("*", "").strip().upper() for c in hdr.strip("|").split("|")]
            values = [c.replace("*", "").strip() for c in val.strip("|").split("|")]
            if "CON" in headers:
                idx = headers.index("CON")
                if idx < len(values):
                    m = re.search(r"\(\s*([+-]?\d+)", values[idx])
                    if m:
                        return int(m.group(1))
                    m_sc = re.search(r"\b(\d{1,2})\b", values[idx])
                    if m_sc:
                        return (int(m_sc.group(1)) - 10) // 2
    return 0


def _mcdm_minion_hp(cr_str: str) -> int:
    """MCDM *Flee, Mortals!* Minion HP by CR (4 at CR 0, 5 at 1/8, 6 at 1/4, 7 at 1/2, 7 + CR for CR 1+)."""
    s = (cr_str or "").strip()
    if s in {"", "0"}:
        return 4
    if s == "1/8":
        return 5
    if s == "1/4":
        return 6
    if s == "1/2":
        return 7
    cr_f = _cr_to_float(s)
    if cr_f < 0.1:
        return 4
    if cr_f < 0.2:
        return 5
    if cr_f < 0.4:
        return 6
    if cr_f < 0.9:
        return 7
    return max(8, 7 + int(round(cr_f)))


def _has_um5_drone_trait(selected_traits: Sequence[dict], base_body_md: str) -> bool:
    """Return True if the UM5 Drone adversary trait (*More Than Expected*, 4:1 minions) is present."""
    for tr in selected_traits:
        tnm = str(tr.get("name") or "").strip().lower()
        tbody = str(tr.get("body_md") or "").lower()
        if tnm == "drone" or tnm.endswith(": drone") or "more than expected" in tbody:
            return True
    return "more than expected" in (base_body_md or "").lower()


def apply_monster_templates_and_scaling(
    *,
    base_name: str,
    base_ac: int,
    base_hp: int,
    base_cr: str,
    base_resistances: str,
    base_immunities: str,
    base_body_md: str,
    selected_traits: Sequence[dict] = (),
    scaling_mode: str = "normal",
    minion_ac: int | None = None,
    minion_hp: int | None = None,
    base_vulnerabilities: str = "",
    base_condition_immunities: str = "",
    base_monster_role: str = "standard",
) -> dict:
    """Apply 5e-family Minion/Horde/Elite scaling and 0+ Monster Templates / Adversary Traits.

    Supported `scaling_mode` values:
    - `"normal"`: keep base AC/HP.
    - `"minion_1hp"`: 1-HP Minion (HP 1; takes no damage on a successful save against half-damage effects; 4:1 CR/XP).
    - `"minion_um5"`: UM5 Minion (listed `minion_ac`/`minion_hp` when available, otherwise `AC - 1, HP // 4`;
      3:1 CR/XP, or 4:1 automatically when the UM5 Drone *More Than Expected* trait is present).
    - `"minion_mcdm"`: MCDM *Flee, Mortals!* Minion (HP 4–7 for CR < 1 or 7 + CR for CR 1+; dies on any attack hit
      or failed save with overkill cleave & group attacks; 5:1 CR 0–4, 8:1 CR 5–8, 10:1 CR 9+).
    - `"a5e_horde"`: Level Up A5e Horde Monster Template (MM2 pp. 265–266: `HP = 8 + CR + CON mod`,
      1 action/round, `+CR` damage bonus, special effects on crit only, `monster_role = "horde"`).
    - `"a5e_elite"`: Level Up A5e Elite Monster conversion (MM1 pp. 7, 508: `2× HP`, Elite Recovery
      when bloodied, `monster_role = "elite"` / counts as 2× encounter CR).
    """
    mode = (scaling_mode or "normal").strip().lower()
    if mode not in {"normal", "minion_1hp", "minion_um5", "minion_mcdm", "a5e_horde", "a5e_elite"}:
        mode = "normal"
    is_minion = mode in {"minion_1hp", "minion_um5", "minion_mcdm"}

    ac = int(base_ac)
    hp = int(base_hp)
    cr = (base_cr or "").strip()
    cr_float = _cr_to_float(cr)
    cr_int = max(0, int(round(cr_float)))
    con_mod = _parse_con_mod_from_md(base_body_md)
    monster_role = (base_monster_role or "standard").strip().lower()
    already_elite = monster_role == "elite"
    already_horde = monster_role == "horde"
    already_mcdm_minion = monster_role == "minion_mcdm"
    has_drone = _has_um5_drone_trait(selected_traits, base_body_md)

    if mode == "minion_um5":
        ac = int(minion_ac) if minion_ac is not None else max(1, ac - 1)
        hp = int(minion_hp) if minion_hp is not None else max(1, hp // 4)
        monster_role = "minion_um5_drone" if has_drone else "minion_um5"
    elif mode == "minion_1hp":
        hp = 1
        monster_role = "minion_1hp"
    elif mode == "minion_mcdm":
        if not already_mcdm_minion:
            hp = _mcdm_minion_hp(cr)
        monster_role = "minion_mcdm"
    elif mode == "a5e_horde":
        if not already_horde:
            hp = max(1, 8 + cr_int + con_mod)
        monster_role = "horde"
    elif mode == "a5e_elite":
        if not already_elite:
            hp = max(1, hp * 2)
        monster_role = "elite"
    elif monster_role == "minion_um5" and has_drone:
        monster_role = "minion_um5_drone"

    # Estimate hit dice formula from base HP line for +HP/HD traits & Max Hit Dice templates (e.g., GeneFunk Legendary)
    hd_count = 0
    max_hd_hp: int | None = None
    m_hd = _HD_COUNT_RE.search(base_body_md or "")
    if m_hd:
        hd_count = int(m_hd.group(1))
        hd_die = int(m_hd.group(2))
        hd_sign = m_hd.group(3)
        hd_bonus = int(m_hd.group(4)) if m_hd.group(4) else 0
        if hd_sign == "-":
            hd_bonus = -hd_bonus
        max_hd_hp = max(1, hd_count * hd_die + hd_bonus)

    ac_add = 0
    hp_add = 0
    hp_mult_total = 1
    use_max_hd = False
    cr_add = 0
    cr_formula = ""
    vuln_adds: list[str] = []
    res_adds: list[str] = []
    imm_adds: list[str] = []
    cimm_adds: list[str] = []

    for tr in selected_traits:
        ac_add += int(tr.get("ac_delta") or 0)
        cr_add += int(tr.get("cr_delta") or 0)
        tm = max(1, int(tr.get("hp_mult") or 1))
        if tm > 1 and not is_minion and mode != "a5e_horde":
            hp_mult_total *= tm
        if tr.get("max_hit_dice") and not is_minion and mode != "a5e_horde":
            use_max_hd = True
        if tr.get("cr_formula"):
            cr_formula = str(tr["cr_formula"])
        if tr.get("set_monster_role") and mode == "normal":
            monster_role = str(tr["set_monster_role"]).strip().lower()
        hp_per_hd = int(tr.get("hp_per_hd") or 0)
        if hp_per_hd and hd_count and not is_minion and mode != "a5e_horde":
            hp_add += hp_per_hd * hd_count
        if tr.get("vulnerabilities"):
            vuln_adds.append(str(tr["vulnerabilities"]))
        if tr.get("resistances"):
            res_adds.append(str(tr["resistances"]))
        if tr.get("immunities"):
            imm_adds.append(str(tr["immunities"]))
        if tr.get("condition_immunities"):
            cimm_adds.append(str(tr["condition_immunities"]))

    ac = max(0, ac + ac_add)
    if mode == "minion_1hp":
        hp = 1
    else:
        if use_max_hd and max_hd_hp is not None:
            hp = max(hp, max_hd_hp)
        hp = max(1, (hp * hp_mult_total) + hp_add)

    if cr_formula == "squad" and cr:
        squad_cr = min(30, max(1, int(math.ceil(cr_float * 4.0)) + 2))
        cr = str(squad_cr)
    if cr and cr_add > 0:
        cr = _step_cr(cr, cr_add)

    vulnerabilities = _merge_csv_terms(base_vulnerabilities, vuln_adds)
    resistances = _merge_csv_terms(base_resistances, res_adds)
    immunities = _merge_csv_terms(base_immunities, imm_adds)
    condition_immunities = _merge_csv_terms(base_condition_immunities, cimm_adds)

    # Suggested display name
    name = (base_name or "").strip()
    if selected_traits:
        primary = str(selected_traits[0].get("prefix_name") or "").strip()
        if not primary:
            primary = str(selected_traits[0].get("name") or "").strip()
            # Strip category prefixes like "Animyst: Ape" -> "Ape", "Alien: Khitin" -> "Khitin"
            if ":" in primary:
                primary = primary.split(":", 1)[1].strip()
            primary = re.sub(r"\s*\(TL\d+[^)]*\)", "", primary).strip()
        if primary and primary.lower() not in name.lower():
            name = f"{primary} {name}"
    if is_minion and "(minion)" not in name.lower():
        name = f"{name} (Minion)"
    elif mode == "a5e_horde" and "(horde)" not in name.lower():
        name = f"{name} (Horde)"
    elif mode == "a5e_elite" and "(elite)" not in name.lower():
        name = f"{name} (Elite)"

    # Append clean Markdown block for Play Mode stat-block viewer
    md = (base_body_md or "").rstrip()
    extra_lines: list[str] = []
    if mode == "minion_um5":
        if has_drone:
            extra_lines.append(
                f"> ***Minion Mode Active (UM5 Drone).*** AC {ac}, HP {hp} (4 Drone minions count as 1 normal creature of the listed CR — *More Than Expected*)."
            )
        else:
            extra_lines.append(
                f"> ***Minion Mode Active.*** AC {ac}, HP {hp} (3 minions count as 1 normal creature of the listed CR)."
            )
    elif mode == "minion_1hp":
        extra_lines.append(
            f"> ***Minion (1-HP Mode).*** AC {ac}, HP 1 (defeated by any hit; takes no damage on a successful saving throw against an effect that deals half damage on a save; 4 minions count as 1 standard creature of the listed CR)."
        )
    elif mode == "minion_mcdm":
        div = 5 if cr_float <= 4.0 else (8 if cr_float <= 8.0 else 10)
        if already_mcdm_minion:
            extra_lines.append(
                f"> ***MCDM Minion (Already Minion).*** Base stat block is already a Minion (HP {hp} kept as-is; {div} minions count as 1 standard creature of CR {cr or '0'})."
            )
        else:
            extra_lines.append(
                f"> ***MCDM Minion (Flee, Mortals! Style).*** AC {ac}, HP {hp} (dies on any attack hit or failed save; "
                f"excess weapon damage cleaves to nearby minions within reach/line; no critical hits or Multiattack; "
                f"up to 5 minions may combine into a Group Attack at +1 to hit per joining minion; "
                f"{div} minions count as 1 standard creature of CR {cr or '0'})."
            )
    elif mode == "a5e_horde":
        if already_horde:
            extra_lines.append(
                f"> ***A5e Horde Monster (Already Horde).*** Base stat block is already a Horde monster (HP {hp} kept as-is)."
            )
        else:
            con_s = f"+{con_mod}" if con_mod >= 0 else str(con_mod)
            dmg_note = f"+{cr_int}" if cr_int > 0 else "+0"
            extra_lines.append(
                f"> ***A5e Horde Monster (MM2).*** HP {hp} (8 + CR {cr or '0'} + CON {con_s}; bloodied {max(1, hp // 2)}). "
                f"Takes 1 simple action per round (no Multiattack, bonus actions, legendary actions, or damaging traits), "
                f"adds **{dmg_note}** to damage rolls, and triggers saving throws or special hit effects only on a critical hit. "
                f"(Encounter value: 40% XP at CR 1–4, 20% XP at CR 5–20.)"
            )
    elif mode == "a5e_elite":
        if already_elite:
            extra_lines.append(
                f"> ***A5e Elite Monster (Already Elite).*** Base stat block is already an Elite monster (HP {hp} kept as-is; not re-doubled)."
            )
        else:
            extra_lines.append(
                f"> ***A5e Elite Monster (MM1).*** HP {hp} (2× base HP; bloodied {max(1, hp // 2)}). "
                f"Counts as two standard monsters of CR {cr or '?'} (2× encounter CR/XP) and deals roughly +50% damage (e.g., extra attack or enhanced bloodied phase)."
            )
            extra_lines.append(">")
            extra_lines.append(
                "> ***Elite Recovery (Bloodied Only).*** When first bloodied (and as a legendary/bloodied action if desired), the creature ends one negative effect currently affecting it. It can do so as long as it has at least 1 hit point, even while unconscious or incapacitated."
            )
    if selected_traits:
        extra_lines.append("> ### Applied Traits / Templates")
        for tr in selected_traits:
            tnm = str(tr.get("name") or "").strip()
            tcat = str(tr.get("category") or "").strip()
            tbody = str(tr.get("body_md") or "").strip()
            if not tnm:
                continue
            tag = f" ({tcat})" if tcat else ""
            paras = [p.strip() for p in tbody.split("\n\n") if p.strip()]
            if paras:
                extra_lines.append(f"> ***{tnm}{tag}.*** {paras[0]}")
                for p in paras[1:]:
                    extra_lines.append(">")
                    for subl in p.splitlines():
                        extra_lines.append(f"> {subl}")
            else:
                extra_lines.append(f"> ***{tnm}{tag}.***")
            extra_lines.append(">")
    if extra_lines:
        while extra_lines and extra_lines[-1] == ">":
            extra_lines.pop()
        sep = "\n> ___\n" if md else ""
        md = f"{md}{sep}" + "\n".join(extra_lines)

    valid_roles = {
        "standard",
        "elite",
        "horde",
        "heroic",
        "minion_1hp",
        "minion_um5",
        "minion_um5_drone",
        "minion_mcdm",
    }
    return {
        "name": name,
        "ac": ac,
        "hp_max": hp,
        "cr": cr,
        "vulnerabilities": vulnerabilities,
        "resistances": resistances,
        "immunities": immunities,
        "condition_immunities": condition_immunities,
        "monster_role": monster_role if monster_role in valid_roles else "standard",
        "body_md": md,
    }


def apply_um5_traits_and_minion(
    *,
    base_name: str,
    base_ac: int,
    base_hp: int,
    base_cr: str,
    base_resistances: str,
    base_immunities: str,
    base_body_md: str,
    selected_traits: Sequence[dict] = (),
    as_minion: bool = False,
    minion_ac: int | None = None,
    minion_hp: int | None = None,
) -> dict:
    """Backwards-compatible UM5 wrapper around `apply_monster_templates_and_scaling`."""
    return apply_monster_templates_and_scaling(
        base_name=base_name,
        base_ac=base_ac,
        base_hp=base_hp,
        base_cr=base_cr,
        base_resistances=base_resistances,
        base_immunities=base_immunities,
        base_body_md=base_body_md,
        selected_traits=selected_traits,
        scaling_mode="minion_um5" if as_minion else "normal",
        minion_ac=minion_ac,
        minion_hp=minion_hp,
    )
