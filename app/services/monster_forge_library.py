"""
AI Helper Docstring
Purpose: Database-backed catalog & Bestiary Ability Extractor service for the 5e Monster Forge. Queries `GlobalWeapon`, `GlobalArmor`, `GlobalSpell`, `list_monster_templates`, and lazily mines & deduplicates thousands of license-clean Traits, Special Actions, Bonus Actions, Reactions, and Legendary Actions from seeded SRD 5.1/5.2, Kobold Press (ToB 1–3, Creature Codex), Level Up: A5e, UM5, and Voidrunner bestiaries.
Interactions:
- `app.services.global_items_service`: reads `GlobalWeapon`, `GlobalArmor`, `GlobalSpell`, `GlobalAbility`.
- `app.services.stat_block_library`: `extract_ability_stat_block`, `list_monster_templates`.
- `app.services.library_browser_service`: `ALL_5E_KEY`, `FIVE_E_CATALOG_STYLES`, `resolve_styles_for_key`.
- `app.ui.components.monster_forge.*`: powers the Equipment, Armor, Spell, Template, and Bestiary Ability drawers.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.char_sheet import GlobalAbility, GlobalArmor, GlobalSpell, GlobalWeapon
from app.rule_systems import FIVE_E_CATALOG_STYLES, SheetStyle, short_label_for_style
from app.schemas.monster_forge import FeatureSection, MonsterFeature
from app.services.creature_parser import parse_stat_block
from app.services.global_items_service import list_abilities, list_armor, list_spells, list_weapons
from app.services.library_browser_service import ALL_5E_KEY, resolve_styles_for_key
from app.services.stat_block_library import extract_ability_stat_block, list_monster_templates
from app.user_context import UserContext

# Default combined fantasy 5e selector key
FANTASY_5E_KEY = "__fantasy_5e__"
FANTASY_5E_STYLES: tuple[SheetStyle, ...] = (
    SheetStyle.DND5E,
    SheetStyle.DND5E_2024,
    SheetStyle.A5E,
)

FORGE_CATALOG_SYSTEM_OPTIONS: dict[str, str] = {
    FANTASY_5E_KEY: "Fantasy 5e (D&D '14 / '24 + A5e)",
    ALL_5E_KEY: "All 5e Systems (Fantasy + Sci-Fi/Modern)",
    SheetStyle.DND5E.value: "D&D 5e (2014 / SRD 5.1)",
    SheetStyle.DND5E_2024.value: "D&D 5e (2024 / SRD 5.2)",
    SheetStyle.A5E.value: "Level Up: Advanced 5e",
    SheetStyle.UM5.value: "Ultramodern5",
    SheetStyle.VOIDRUNNER.value: "Voidrunner",
    SheetStyle.GENEFUNK.value: "GeneFunk 2090",
    SheetStyle.CARBON.value: "Carbon 2185",
}


def resolve_forge_styles(system_key: str) -> list[SheetStyle]:
    if system_key == FANTASY_5E_KEY:
        return list(FANTASY_5E_STYLES)
    if system_key == ALL_5E_KEY:
        return list(FIVE_E_CATALOG_STYLES)
    return resolve_styles_for_key(system_key)


# ---------------------------------------------------------------------------
# Bestiary Ability Extractor (SRD 5.1/5.2, Kobold Press, A5e, UM5, Voidrunner)
# ---------------------------------------------------------------------------

_SECTION_HDR_RE = re.compile(r"^#{2,4}\s+(.+?)\s*$")
_FEAT_LINE_RE = re.compile(r"^\*{2,3}\s*([^*.]+?)(?:\s*\(([^)]+)\))?\.?\s*\*{2,3}\s*(.+)$")
_BASIC_ATK_RE = re.compile(
    r"^\*?(?:Melee or Ranged|Melee|Ranged)\s+(?:Weapon|Spell)\s+Attack\s*:",
    re.IGNORECASE,
)
_DC_RE = re.compile(r"\bDC\s+(\d{1,2})\b")

# Boilerplate or line-wrap fragments to exclude from extracted ability ingredients
_SKIP_NAMES: frozenset[str] = frozenset({
    "multiattack",
    "spellcasting",
    "innate spellcasting",
    "shared spellcasting",
    "psionics",
    "legendary actions",
    "legendary resistance",
    "overrun",
    "shove",
    "disarm",
    "grab on",
    "knockdown",
    "grapple",
    "detect",
    "move",
    "attack",
    "tail attack",
    "claw attack",
    "bite attack",
    "constitution saving throw",
    "dexterity saving throw",
    "strength saving throw",
    "wisdom saving throw",
    "intelligence saving throw",
    "charisma saving throw",
})


@dataclass(frozen=True)
class ExtractedBestiaryAbility:
    """One deduplicated monster trait/action/bonus/reaction/legendary mined from seeded 5e bestiaries."""

    id: str
    name: str
    section: FeatureSection
    recharge: str
    description: str
    source_monster: str
    source_cr: str
    source_book: str
    source_group: str  # "SRD 5e" | "Kobold Press" | "Level Up: A5e" | "Sci-Fi / Modern 5e"
    creature_type: str
    monster_count: int = 1


def _classify_source_group(source_system: str, source_book: str) -> str:
    bk = (source_book or "").lower()
    if "kobold" in bk or "tome of beasts" in bk or "creature codex" in bk:
        return "Kobold Press"
    if source_system == SheetStyle.A5E.value or bk.startswith("a5e"):
        return "Level Up: A5e"
    if source_system in (SheetStyle.DND5E.value, SheetStyle.DND5E_2024.value) or "srd" in bk:
        return "SRD 5e"
    return "Sci-Fi / Modern 5e"


def extract_abilities_from_stat_block(
    body_md: str,
    *,
    monster_name: str,
    source_cr: str = "",
    source_book: str = "",
    source_system: str = "",
    creature_type: str = "",
) -> list[ExtractedBestiaryAbility]:
    """Pure parser that extracts clean non-boilerplate monster abilities from a single 5e Markdown stat block."""
    if not body_md or not body_md.strip():
        return []

    if not creature_type:
        meta = parse_stat_block(body_md)
        creature_type = (meta.get("creature_type") or "").split(",")[0].strip()

    src_group = _classify_source_group(source_system, source_book)
    lines = [re.sub(r"^\s*>?\s*", "", ln).rstrip() for ln in body_md.splitlines()]

    in_body = False
    section: FeatureSection = "trait"
    out: list[ExtractedBestiaryAbility] = []

    for ln in lines:
        s = ln.strip()
        if not s or s.startswith("___"):
            continue
        plain_low = s.replace("*", "").lstrip("- ").lower()
        if plain_low.startswith(("challenge", "cr ")):
            in_body = True
            continue
        m_sec = _SECTION_HDR_RE.match(s)
        if m_sec:
            h_low = m_sec.group(1).strip().lower()
            if "legendary" in h_low:
                section = "legendary_action"
                in_body = True
                continue
            if "lair" in h_low:
                section = "lair_action"
                in_body = True
                continue
            if "bonus action" in h_low:
                section = "bonus_action"
                in_body = True
                continue
            if "reaction" in h_low:
                section = "reaction"
                in_body = True
                continue
            if "action" in h_low:
                section = "action"
                in_body = True
                continue
            if "trait" in h_low:
                section = "trait"
                in_body = True
                continue
            if "prepared / innate" in h_low or "combat" in h_low:
                in_body = False
                continue

        if not in_body:
            continue

        m_feat = _FEAT_LINE_RE.match(s)
        if not m_feat:
            continue
        f_name = m_feat.group(1).strip().rstrip(".")
        f_usage = (m_feat.group(2) or "").strip()
        f_desc = m_feat.group(3).strip()
        f_low = f_name.lower()

        if len(f_name) < 2 or len(f_name) > 56 or len(f_desc) < 24:
            continue
        if f_low in _SKIP_NAMES or "saving throw" in f_low:
            continue
        if f_desc.startswith("Attack:"):
            continue
        # Skip plain basic weapon/natural attacks (keep special save/rider attacks or breath weapons)
        if section == "action" and _BASIC_ATK_RE.match(f_desc) and "saving throw" not in f_desc.lower() and "condition" not in f_desc.lower():
            continue
        # Skip malformed SRD line-wrap fragments starting with lowercase/punctuation
        if not f_name[0].isupper() or "," in f_name:
            continue

        slug = re.sub(r"[^a-z0-9]+", "_", f"{section}_{f_low}").strip("_")
        out.append(
            ExtractedBestiaryAbility(
                id=f"bestiary:{slug}",
                name=f_name,
                section=section,
                recharge=f_usage,
                description=f_desc,
                source_monster=monster_name,
                source_cr=source_cr,
                source_book=source_book or short_label_for_style(source_system),
                source_group=src_group,
                creature_type=creature_type,
            )
        )
    return out


def adapt_bestiary_ability_for_monster(
    ability: ExtractedBestiaryAbility,
    target_monster_name: str,
    *,
    sync_dc_to_cr: bool = True,
) -> MonsterFeature:
    """Convert an extracted bestiary ability into a `MonsterFeature` reskinned for `target_monster_name`."""
    text = ability.description
    src_name = (ability.source_monster or "").strip()
    target_ref = f"the {target_monster_name.strip().lower()}" if target_monster_name.strip() else "this creature"

    if src_name:
        # Replace full source name plus multi-word and single-word suffixes ("the adult cave dragon", "the cave dragon", "the dragon")
        patterns = [rf"\bthe\s+{re.escape(src_name)}\b"]
        tokens = src_name.split()
        for start in range(1, len(tokens)):
            suffix = " ".join(tokens[start:])
            if len(suffix) >= 4:
                patterns.append(rf"\bthe\s+{re.escape(suffix)}\b")
        for pat in patterns:
            def _repl(m: re.Match, ref: str = target_ref) -> str:
                return ref.capitalize() if m.group(0)[0].isupper() else ref
            text = re.sub(pat, _repl, text, flags=re.IGNORECASE)

    if sync_dc_to_cr:
        text = _DC_RE.sub("DC {ac_dc}", text)

    return MonsterFeature(
        section=ability.section,
        name=ability.name,
        recharge=ability.recharge,
        text_template=text,
        source_label=f"{ability.source_book} ({ability.source_monster})",
        is_custom=True,
    )


# In-process cache keyed by global 5e GlobalAbility row count
_BESTIARY_ABILITY_CACHE: dict[str, Any] = {"count": -1, "items": []}


async def list_bestiary_abilities(
    session: AsyncSession,
    user: UserContext,
) -> list[ExtractedBestiaryAbility]:
    """Return deduplicated license-clean monster abilities extracted from all seeded 5e-family bestiaries."""
    source_vals = [s.value for s in FIVE_E_CATALOG_STYLES]
    cnt_stmt = (
        select(func.count())
        .select_from(GlobalAbility)
        .where(GlobalAbility.source.in_(source_vals))
        .where(GlobalAbility.owner_id.is_(None))
    )
    total_count = int((await session.execute(cnt_stmt)).scalar_one() or 0)
    if _BESTIARY_ABILITY_CACHE["count"] == total_count and _BESTIARY_ABILITY_CACHE["items"]:
        return list(_BESTIARY_ABILITY_CACHE["items"])

    rows = await list_abilities(session, FIVE_E_CATALOG_STYLES, owner_id=None)
    # Deduplicate by (normalized_name, section), keeping the clearest/richest description & counting occurrences
    by_key: dict[tuple[str, FeatureSection], ExtractedBestiaryAbility] = {}
    counts: dict[tuple[str, FeatureSection], int] = {}

    for row in rows:
        info = extract_ability_stat_block(row)
        stat_md = (info.get("stat_block_md") or "").strip()
        ally_type = str(info.get("ally_type") or "")
        if not stat_md or ally_type in ("Malice", "Trait", "Vehicle", "Drone", ""):
            continue
        cr_str = str(info.get("cr") or "")
        a5e_m = info.get("a5e_monster") or {}
        ctype = str(a5e_m.get("creature_type") or "")
        extracted = extract_abilities_from_stat_block(
            stat_md,
            monster_name=row.name,
            source_cr=cr_str,
            source_book=row.reference or "",
            source_system=row.source or "",
            creature_type=ctype,
        )
        for ab in extracted:
            key = (ab.name.lower(), ab.section)
            counts[key] = counts.get(key, 0) + 1
            prev = by_key.get(key)
            if prev is None:
                by_key[key] = ab
            elif prev.source_group != "SRD 5e" and ab.source_group == "SRD 5e" and len(ab.description) >= 35:
                # Prefer clean canonical SRD wording when identical trait exists across many books
                by_key[key] = ab

    final: list[ExtractedBestiaryAbility] = []
    for key, ab in by_key.items():
        c = counts.get(key, 1)
        final.append(
            ExtractedBestiaryAbility(
                id=ab.id,
                name=ab.name,
                section=ab.section,
                recharge=ab.recharge,
                description=ab.description,
                source_monster=ab.source_monster,
                source_cr=ab.source_cr,
                source_book=ab.source_book,
                source_group=ab.source_group,
                creature_type=ab.creature_type,
                monster_count=c,
            )
        )
    # Sort most widely used iconic traits first, then alphabetically
    final.sort(key=lambda x: (-x.monster_count, x.name.lower()))
    _BESTIARY_ABILITY_CACHE["count"] = total_count
    _BESTIARY_ABILITY_CACHE["items"] = final
    return list(final)


# ---------------------------------------------------------------------------
# Equipment, Armor, Spell & Template Catalog Loaders for the Forge UI
# ---------------------------------------------------------------------------


async def list_forge_weapons(
    session: AsyncSession,
    system_key: str,
    user: UserContext,
) -> list[dict[str, Any]]:
    """Return deduplicated weapon dicts from `GlobalWeapon` for the selected 5e system scope."""
    styles = resolve_forge_styles(system_key)
    rows: Sequence[GlobalWeapon] = await list_weapons(session, styles, owner_id=user.id)
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for r in rows:
        key = ((r.name or "").strip().lower(), (r.damage or "").strip().lower(), r.source or "")
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "id": r.id,
                "name": r.name,
                "type": r.type or "",
                "damage": r.damage or "1d6",
                "damage_type": r.damage_type or "slashing",
                "range": r.range or "",
                "notes": r.notes or "",
                "source": r.source or "",
                "source_short": short_label_for_style(r.source or ""),
                "reference": r.reference or "",
            }
        )
    return out


async def list_forge_armor(
    session: AsyncSession,
    system_key: str,
    user: UserContext,
) -> list[dict[str, Any]]:
    """Return deduplicated armor & shield dicts from `GlobalArmor` for the selected 5e system scope."""
    styles = resolve_forge_styles(system_key)
    rows: Sequence[GlobalArmor] = await list_armor(session, styles, owner_id=user.id)
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for r in rows:
        key = ((r.name or "").strip().lower(), r.source or "")
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "id": r.id,
                "name": r.name,
                "type": r.type or "",
                "armor_class": r.armor_class or "",
                "base_ac": r.base_ac,
                "dex_cap": r.dex_cap,
                "is_shield": bool(r.is_shield),
                "source": r.source or "",
                "source_short": short_label_for_style(r.source or ""),
                "reference": r.reference or "",
            }
        )
    return out


async def list_forge_spells(
    session: AsyncSession,
    system_key: str,
    user: UserContext,
) -> list[dict[str, Any]]:
    """Return spell dicts from `GlobalSpell` for the selected 5e system scope."""
    styles = resolve_forge_styles(system_key)
    rows: Sequence[GlobalSpell] = await list_spells(session, styles, owner_id=user.id)
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for r in rows:
        lvl = str(r.level or "0").strip()
        key = ((r.name or "").strip().lower(), lvl, r.source or "")
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "id": r.id,
                "name": r.name,
                "level": lvl,
                "school": r.school or "",
                "casting_time": r.casting_time or "",
                "range": r.range or "",
                "duration": r.duration or "",
                "concentration": bool(r.concentration),
                "ritual": bool(r.ritual),
                "rare": bool(getattr(r, "rare", False)),
                "description": r.description or "",
                "source": r.source or "",
                "source_short": short_label_for_style(r.source or ""),
                "reference": r.reference or "",
            }
        )
    return out


async def list_forge_templates(
    session: AsyncSession,
    user: UserContext,
) -> list[dict[str, Any]]:
    """Return all 5e-family System Monster Templates & Adversary Traits."""
    return await list_monster_templates(
        session,
        FIVE_E_CATALOG_STYLES,
        owner_id=user.id,
        primary_style=SheetStyle.DND5E,
    )
