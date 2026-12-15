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
        "cr": str(meta.get("cr") or (meta.get("a5e_monster") or {}).get("cr") or ""),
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
        if ally_type == "Malice":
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
        key = f"catalog:creature:{cr.id}"
        presets.append(
            StatBlockPreset(
                key=key,
                label=f"[Creature Catalog · {tag}] {cr.name}",
                name=cr.name,
                ally_type=inferred_ally_type,
                body_md=cr.body_md or "",
                source_group="Creature Catalog",
                creature_id=cr.id,
                challenge_rating=(cr.challenge_rating or "").strip(),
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
