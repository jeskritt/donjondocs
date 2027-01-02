"""
AI Helper Docstring
Purpose: Pure schema -> view_data builder for Draw Steel heroes (`DrawSteelBuilder`). Derives Echelon (1-4), Potency (Weak/Average/Strong), Surge damage, active Kit/Modifier stat bonuses (handling Tactician dual-kit non-stacking rules cleanly), Winded & Dying Stamina thresholds, Recovery Value, grouped skills, and quick rules references with zero DB access.
Interactions:
- `app.schemas.draw_steel.DrawSteelCharacter`: input model.
- `app.builders.__init__.get_builder`: dispatches `SheetStyle.DRAW_STEEL` here.
- `app.ui.components.sheet_draw_steel.*` & `app.ui.components.cards.card_face`: consumes `view_data`.
"""

from __future__ import annotations

import re

from app.schemas.draw_steel import (
    DRAW_STEEL_CHARACTERISTICS,
    DRAW_STEEL_CLASS_DEFAULTS,
    DRAW_STEEL_SKILL_GROUPS,
    DrawSteelCharacter,
    DrawSteelModifier,
)

_TIER_BONUS_RE = re.compile(r"([+-]?\d+)\s*/\s*([+-]?\d+)\s*/\s*([+-]?\d+)")
_SINGLE_BONUS_RE = re.compile(r"^\s*([+-]?\d+)\s*$")
_RANGED_DIST_RE = re.compile(r"\b(ranged)\s+(\d+)\b", re.IGNORECASE)
_MELEE_DIST_RE = re.compile(r"\b(melee)\s+(\d+)\b", re.IGNORECASE)


def echelon_for_level(level: int) -> int:
    """Draw Steel Echelons: L1-3 = 1st, L4-6 = 2nd, L7-9 = 3rd, L10 = 4th."""
    lvl = max(1, min(10, int(level)))
    if lvl <= 3:
        return 1
    if lvl <= 6:
        return 2
    if lvl <= 9:
        return 3
    return 4


def parse_damage_tiers(raw: str | None) -> tuple[int, int, int]:
    """Parse a damage bonus string like '+2/+2/+2', '+0/+0/+4', or flat '+1' into a 3-tuple."""
    if not raw:
        return (0, 0, 0)
    text = str(raw)
    match = _TIER_BONUS_RE.search(text)
    if match:
        return (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    single = _SINGLE_BONUS_RE.match(text)
    if single:
        val = int(single.group(1))
        return (val, val, val)
    return (0, 0, 0)


def format_damage_tiers(tiers: tuple[int, int, int]) -> str:
    """Format a non-zero 3-tier damage bonus tuple as '+2/+2/+2' (empty if all zero)."""
    if tiers == (0, 0, 0):
        return ""
    return "/".join(f"+{v}" if v >= 0 else str(v) for v in tiers)


def _normalize_kit_key(name: str) -> str:
    """Normalize a kit name or card category like 'Kit: Shining Armor' -> 'shining armor'."""
    low = (name or "").strip().lower()
    if low.startswith("kit:"):
        low = low[4:].strip()
    return low


def _best_kit_tiers(parsed_list: list[tuple[int, int, int]]) -> tuple[int, int, int]:
    """Under Draw Steel dual-kit rules, take one kit's tier bonus rather than mixing tiers."""
    non_zero = [t for t in parsed_list if t != (0, 0, 0)]
    if not non_zero:
        return (0, 0, 0)
    return max(non_zero, key=lambda t: (sum(t), t[2], t[1], t[0]))


def _aggregate_modifiers(modifiers: list[DrawSteelModifier], echelon: int) -> dict:
    """Aggregate active Kit and non-Kit modifiers.

    Draw Steel dual-kit rule (Tactician Field Arsenal): when two Kits are active,
    each numeric Kit bonus takes the HIGHER of the two Kits rather than summing.
    Non-Kit modifiers (Treasure, Enchantment, Prayer, Augmentation, Ward, Other) stack additively.
    """
    active = [m for m in modifiers if m.active]
    kits = [m for m in active if m.modifier_kind == "Kit"]
    others = [m for m in active if m.modifier_kind != "Kit"]

    def _kit_max(attr: str) -> int:
        return max((int(getattr(m, attr, 0) or 0) for m in kits), default=0)

    def _other_sum(attr: str) -> int:
        return sum(int(getattr(m, attr, 0) or 0) for m in others)

    kit_stamina_per_ech = _kit_max("stamina_per_echelon")
    other_stamina_per_ech = _other_sum("stamina_per_echelon")
    stamina_per_ech = kit_stamina_per_ech + other_stamina_per_ech
    kit_stamina_flat = _kit_max("stamina_bonus")
    other_stamina_flat = _other_sum("stamina_bonus")
    stamina_flat_bonus = kit_stamina_flat + other_stamina_flat
    stamina_kit_bonus = kit_stamina_per_ech * echelon + kit_stamina_flat
    stamina_other_bonus = other_stamina_per_ech * echelon + other_stamina_flat
    stamina_bonus = stamina_kit_bonus + stamina_other_bonus

    recoveries_bonus = _kit_max("recoveries_bonus") + _other_sum("recoveries_bonus")
    recovery_value_bonus = _kit_max("recovery_value_bonus") + _other_sum("recovery_value_bonus")
    speed_bonus = _kit_max("speed_bonus") + _other_sum("speed_bonus")
    stability_bonus = _kit_max("stability_bonus") + _other_sum("stability_bonus")
    disengage_bonus = _kit_max("disengage_bonus") + _other_sum("disengage_bonus")

    kit_melee_dist = _kit_max("melee_distance_bonus")
    other_melee_dist = _other_sum("melee_distance_bonus")
    melee_distance_bonus = kit_melee_dist + other_melee_dist

    kit_ranged_dist = _kit_max("ranged_distance_bonus")
    other_ranged_dist = _other_sum("ranged_distance_bonus")
    ranged_distance_bonus = kit_ranged_dist + other_ranged_dist
    ranged_ally_distance_bonus = _kit_max("ranged_ally_distance_bonus") + _other_sum("ranged_ally_distance_bonus")

    area_bonus = _kit_max("area_bonus") + _other_sum("area_bonus")

    def _split_damage(attr: str) -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]:
        best_kit = _best_kit_tiers([parse_damage_tiers(getattr(m, attr, "")) for m in kits])
        other_parsed = [parse_damage_tiers(getattr(m, attr, "")) for m in others]
        other_sum = (
            sum(t[0] for t in other_parsed),
            sum(t[1] for t in other_parsed),
            sum(t[2] for t in other_parsed),
        )
        total = (
            best_kit[0] + other_sum[0],
            best_kit[1] + other_sum[1],
            best_kit[2] + other_sum[2],
        )
        return best_kit, other_sum, total

    kit_melee_tiers, other_melee_tiers, melee_tiers = _split_damage("melee_damage_bonus")
    kit_ranged_tiers, other_ranged_tiers, ranged_tiers = _split_damage("ranged_damage_bonus")

    active_kits_by_key: dict[str, dict] = {}
    for m in kits:
        key = _normalize_kit_key(m.name)
        if not key:
            continue
        active_kits_by_key[key] = {
            "name": m.name,
            "melee_distance_bonus": int(m.melee_distance_bonus or 0),
            "ranged_distance_bonus": int(m.ranged_distance_bonus or 0),
            "melee_damage_tiers": parse_damage_tiers(m.melee_damage_bonus),
            "ranged_damage_tiers": parse_damage_tiers(m.ranged_damage_bonus),
        }

    card_notes: list[dict[str, str]] = []
    for m in active:
        note_txt = (m.card_note or "").strip()
        scope = m.card_note_scope or "none"
        if note_txt and scope != "none":
            card_notes.append(
                {
                    "source": m.name,
                    "kind": m.modifier_kind,
                    "scope": scope,
                    "note": note_txt,
                }
            )

    return {
        "active_count": len(active),
        "kit_count": len(kits),
        "stamina_per_echelon": stamina_per_ech,
        "stamina_flat_bonus": stamina_flat_bonus,
        "stamina_kit_bonus": stamina_kit_bonus,
        "stamina_other_bonus": stamina_other_bonus,
        "stamina_bonus": stamina_bonus,
        "recoveries_bonus": recoveries_bonus,
        "recovery_value_bonus": recovery_value_bonus,
        "speed_bonus": speed_bonus,
        "stability_bonus": stability_bonus,
        "disengage_bonus": disengage_bonus,
        "kit_melee_distance_bonus": kit_melee_dist,
        "other_melee_distance_bonus": other_melee_dist,
        "melee_distance_bonus": melee_distance_bonus,
        "kit_ranged_distance_bonus": kit_ranged_dist,
        "other_ranged_distance_bonus": other_ranged_dist,
        "ranged_distance_bonus": ranged_distance_bonus,
        "ranged_ally_distance_bonus": ranged_ally_distance_bonus,
        "area_bonus": area_bonus,
        "kit_melee_damage_tiers": kit_melee_tiers,
        "other_melee_damage_tiers": other_melee_tiers,
        "melee_damage_tiers": melee_tiers,
        "kit_ranged_damage_tiers": kit_ranged_tiers,
        "other_ranged_damage_tiers": other_ranged_tiers,
        "ranged_damage_tiers": ranged_tiers,
        "melee_damage_display": format_damage_tiers(melee_tiers),
        "ranged_damage_display": format_damage_tiers(ranged_tiers),
        "other_melee_damage_display": format_damage_tiers(other_melee_tiers),
        "other_ranged_damage_display": format_damage_tiers(other_ranged_tiers),
        "active_kits_by_key": active_kits_by_key,
        "card_notes": card_notes,
    }


def _card_own_kit_info(card, bonuses: dict) -> dict | None:
    """If `card` is a Kit Signature Ability belonging to one of the hero's active kits, return that kit's info."""
    cost_low = str(getattr(card, "cost", "") or "").strip().lower()
    if cost_low != "signature":
        return None
    cat_key = _normalize_kit_key(str(getattr(card, "category", "") or ""))
    if not cat_key:
        return None
    return (bonuses.get("active_kits_by_key") or {}).get(cat_key)


def _is_ally_or_self_target(target_text: str) -> bool:
    """True when an ability's Target targets only you and/or your allies (not enemies/creatures)."""
    low = (target_text or "").strip().lower()
    if not low:
        return False
    if any(tok in low for tok in ("enemy", "enemies", "creature", "object", "foe")):
        return False
    return any(tok in low for tok in ("ally", "allies", "self"))


def effective_draw_steel_distance(card, hero_vd: dict | None) -> tuple[str, str]:
    """Compute display distance for a Draw Steel ability card with active distance bonuses applied.

    Returns `(display_distance, tooltip_breakdown)`.
    - Weapon distance bonuses (`ranged_distance_bonus`, `melee_distance_bonus`) apply to
      abilities tagged with `Weapon` (plus `Ranged` / `Melee`), avoiding double-counting
      a Kit Signature Ability's own baked-in kit distance bonus.
    - Ally-targeting ranged bonuses (`ranged_ally_distance_bonus`, e.g. Delian Knight
      Commander's Ring) apply to `Ranged` abilities targeting only you or your allies.
    """
    meta = getattr(card, "meta", None) or {}
    base_dist = str(meta.get("distance") or "").strip()
    if not base_dist or not hero_vd:
        return base_dist, ""

    tags_lower = {str(t).strip().lower() for t in (getattr(card, "tags", None) or [])}
    bonuses = hero_vd.get("combat_bonuses") or {}
    is_weapon = "weapon" in tags_lower
    is_ranged_ally = "ranged" in tags_lower and _is_ally_or_self_target(str(meta.get("target") or ""))

    if not is_weapon and not is_ranged_ally:
        return base_dist, ""

    own_kit = _card_own_kit_info(card, bonuses) if is_weapon else None

    ranged_delta = 0
    melee_delta = 0
    own_r = 0
    own_m = 0

    if is_weapon:
        kit_r = int(bonuses.get("kit_ranged_distance_bonus") or 0)
        other_r = int(bonuses.get("other_ranged_distance_bonus") or 0)
        own_r = int(own_kit.get("ranged_distance_bonus") or 0) if own_kit else 0
        if "ranged" in tags_lower:
            ranged_delta += max(0, kit_r - own_r) + other_r

        kit_m = int(bonuses.get("kit_melee_distance_bonus") or 0)
        other_m = int(bonuses.get("other_melee_distance_bonus") or 0)
        own_m = int(own_kit.get("melee_distance_bonus") or 0) if own_kit else 0
        if "melee" in tags_lower:
            melee_delta += max(0, kit_m - own_m) + other_m

    if is_ranged_ally:
        ranged_delta += int(bonuses.get("ranged_ally_distance_bonus") or 0)

    if ranged_delta == 0 and melee_delta == 0:
        if own_kit and (own_r or own_m):
            parts = []
            if own_r:
                parts.append(f"Ranged +{own_r}")
            if own_m:
                parts.append(f"Melee +{own_m}")
            return base_dist, f"Includes {own_kit['name']} kit ({', '.join(parts)})"
        return base_dist, ""

    updated = base_dist
    applied_notes: list[str] = []

    if melee_delta and _MELEE_DIST_RE.search(updated):
        def _rep_m(m: re.Match) -> str:
            return f"{m.group(1)} {int(m.group(2)) + melee_delta}"
        updated = _MELEE_DIST_RE.sub(_rep_m, updated)
        applied_notes.append(f"Melee {melee_delta:+d}")

    if ranged_delta and _RANGED_DIST_RE.search(updated):
        def _rep_r(m: re.Match) -> str:
            return f"{m.group(1)} {int(m.group(2)) + ranged_delta}"
        updated = _RANGED_DIST_RE.sub(_rep_r, updated)
        applied_notes.append(f"Ranged {ranged_delta:+d}")

    if not applied_notes:
        return base_dist, ""

    tip = f"Base: {base_dist} ({', '.join(applied_notes)} from Kit/Modifiers)"
    return updated, tip


def matching_card_notes(card, hero_vd: dict | None) -> list[dict[str, str]]:
    """Return active modifier `card_notes` whose `scope` matches this Draw Steel ability card."""
    if not hero_vd or getattr(card, "card_type", "") != "ability":
        return []
    bonuses = hero_vd.get("combat_bonuses") or {}
    notes = bonuses.get("card_notes") or []
    if not notes:
        return []

    tags_lower = {str(t).strip().lower() for t in (getattr(card, "tags", None) or [])}
    target_text = str((getattr(card, "meta", None) or {}).get("target") or "")
    is_ranged_ally = "ranged" in tags_lower and _is_ally_or_self_target(target_text)
    out: list[dict[str, str]] = []
    for item in notes:
        scope = item.get("scope", "none")
        matched = (
            scope == "all_abilities"
            or (scope == "melee_weapon" and "melee" in tags_lower and "weapon" in tags_lower)
            or (scope == "ranged_weapon" and "ranged" in tags_lower and "weapon" in tags_lower)
            or (scope == "ranged_ally" and is_ranged_ally)
            or (scope == "weapon" and "weapon" in tags_lower)
            or (scope == "magic" and "magic" in tags_lower)
            or (scope == "psionic" and "psionic" in tags_lower)
            or (scope == "area" and "area" in tags_lower)
        )
        if matched:
            out.append(item)
    return out


def _kit_included_summary(own_kit: dict, tags_lower: set[str]) -> str:
    """Format a reassuring summary of a Kit Signature Ability's already-baked-in kit bonuses."""
    parts: list[str] = []
    if "melee" in tags_lower:
        m_disp = format_damage_tiers(own_kit.get("melee_damage_tiers", (0, 0, 0)))
        if m_disp:
            parts.append(m_disp)
        m_dist = int(own_kit.get("melee_distance_bonus") or 0)
        if m_dist:
            parts.append(f"Melee +{m_dist}")
    if "ranged" in tags_lower:
        r_disp = format_damage_tiers(own_kit.get("ranged_damage_tiers", (0, 0, 0)))
        if r_disp and r_disp not in parts:
            parts.append(r_disp)
        r_dist = int(own_kit.get("ranged_distance_bonus") or 0)
        if r_dist:
            parts.append(f"Ranged +{r_dist}")
    if not parts:
        return ""
    return f"{own_kit['name']} ({', '.join(parts)}) included"


def draw_steel_live_hint(card, hero_vd: dict | None) -> str:
    """Compute a concise live Kit / Treasure / Potency hint line for a Draw Steel ability card."""
    if not hero_vd:
        return ""
    bits: list[str] = []
    tags_lower = {str(t).strip().lower() for t in (getattr(card, "tags", None) or [])}
    bonuses = hero_vd.get("combat_bonuses") or {}
    own_kit = _card_own_kit_info(card, bonuses)

    if own_kit:
        inc = _kit_included_summary(own_kit, tags_lower)
        if inc:
            bits.append(inc)

    if "weapon" in tags_lower and "strike" in tags_lower:
        if "melee" in tags_lower:
            if own_kit and own_kit.get("melee_damage_tiers", (0, 0, 0)) != (0, 0, 0):
                # Kit signature already bakes in its own kit bonus; only surface extra non-kit mods (e.g. magic sword).
                if bonuses.get("other_melee_damage_display"):
                    bits.append(f"Mod Melee: {bonuses['other_melee_damage_display']}")
            elif bonuses.get("melee_damage_display"):
                bits.append(f"Melee Dmg: {bonuses['melee_damage_display']}")
        if "ranged" in tags_lower:
            if own_kit and own_kit.get("ranged_damage_tiers", (0, 0, 0)) != (0, 0, 0):
                if bonuses.get("other_ranged_damage_display"):
                    bits.append(f"Mod Ranged: {bonuses['other_ranged_damage_display']}")
            elif bonuses.get("ranged_damage_display"):
                bits.append(f"Ranged Dmg: {bonuses['ranged_damage_display']}")

    if "area" in tags_lower and bonuses.get("area_bonus"):
        bits.append(f"Area +{bonuses['area_bonus']}")

    meta = getattr(card, "meta", None) or {}
    combined_text = " ".join(
        str(meta.get(k) or "") for k in ("tier1", "tier2", "tier3", "spend")
    ) + " " + str(getattr(card, "body_md", "") or "")
    pot = hero_vd.get("potency") or {}
    if pot and any(tok in combined_text for tok in ("<", "potency", "Potency")):
        bits.append(f"Potency W {pot.get('weak', 0)} / A {pot.get('average', 0)} / S {pot.get('strong', 0)}")
    return " • ".join(bits)


_LEVEL_SECTION_RE = re.compile(r"\*\*(1st|5th|9th)\s+Level:\*\*", re.IGNORECASE)
_STAMINA_GAIN_RE = re.compile(r"\+(\d+)\s+bonus\s+to\s+stamina\b", re.IGNORECASE)
_STAMINA_INC_RE = re.compile(r"bonus\s+to\s+stamina\s+increases\s+to\s+\+(\d+)", re.IGNORECASE)
_STABILITY_GAIN_RE = re.compile(r"\+(\d+)\s+bonus\s+to\s+stability\b", re.IGNORECASE)
_STABILITY_INC_RE = re.compile(r"bonus\s+to\s+stability\s+increases\s+to\s+\+(\d+)", re.IGNORECASE)
_SPEED_GAIN_RE = re.compile(r"\+(\d+)\s+bonus\s+to\s+speed\b", re.IGNORECASE)
_SPEED_INC_RE = re.compile(r"bonus\s+to\s+speed\s+increases\s+to\s+\+(\d+)", re.IGNORECASE)
_DISENGAGE_GAIN_RE = re.compile(r"\+(\d+)\s+bonus\s+to\s+disengage\b", re.IGNORECASE)
_DISENGAGE_INC_RE = re.compile(r"bonus\s+to\s+disengage\s+increases\s+to\s+\+(\d+)", re.IGNORECASE)
_DMG_GAIN_RE = re.compile(r"\+(\d+)\s+damage\s+bonus\b", re.IGNORECASE)
_DMG_INC_RE = re.compile(r"damage\s+bonus\s+increases\s+to\s+\+(\d+)", re.IGNORECASE)
_MELEE_DIST_INC_RE = re.compile(r"melee\s+distance\s+(?:increases\s+to|by)\s+\+?(\d+)", re.IGNORECASE)
_RANGED_ALLY_DIST_RE = re.compile(
    r"distance\s+of\s+ranged\s+abilities\s+that\s+target\s+only\s+you\s+or\s+your\s+allies\s+increases\s+by\s+\+?(\d+)",
    re.IGNORECASE,
)
_RANGED_DIST_INC_RE = re.compile(r"ranged\s+(?:abilities|distance)[^.]{0,40}?(?:increases?\s+(?:their\s+distance\s+)?(?:to|by))\s+\+?(\d+)", re.IGNORECASE)


def modifier_from_treasure_card(card, hero_level: int = 1) -> dict:
    """Best-effort pre-fill of a `DrawSteelModifier` dict from a Draw Steel Treasure card.

    Reads leveled treasure tiers (`1st Level`, `5th Level`, `9th Level`) up to `hero_level`
    so players get an accurate starting point (e.g. +6 flat Stamina at L1-4, +12 at L5-8,
    +21 at L9-10; +1/+2/+3 weapon damage bonus) they can review and tweak in the Modifier editor.
    """
    import uuid

    lvl = max(1, min(10, int(hero_level or 1)))
    body = str(getattr(card, "body_md", "") or "")
    subtype = str(getattr(card, "subtype", "") or "").strip()
    tags_lower = {str(t).strip().lower() for t in (getattr(card, "tags", None) or [])}

    # Split leveled treasure text into active sections for hero_level.
    matches = list(_LEVEL_SECTION_RE.finditer(body))
    active_chunks: list[str] = []
    if matches:
        tier_min = {"1st": 1, "5th": 5, "9th": 9}
        for i, m in enumerate(matches):
            req_lvl = tier_min.get(m.group(1).lower(), 1)
            if lvl >= req_lvl:
                start = m.end()
                end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
                active_chunks.append(body[start:end].strip())
    else:
        active_chunks.append(body)

    stamina_bonus = 0
    stability_bonus = 0
    speed_bonus = 0
    disengage_bonus = 0
    dmg_bonus = 0
    melee_dist = 0
    ranged_dist = 0
    ranged_ally_dist = 0

    for chunk in active_chunks:
        m = _STAMINA_INC_RE.search(chunk) or _STAMINA_GAIN_RE.search(chunk)
        if m:
            stamina_bonus = int(m.group(1))
        m = _STABILITY_INC_RE.search(chunk) or _STABILITY_GAIN_RE.search(chunk)
        if m:
            stability_bonus = int(m.group(1))
        m = _SPEED_INC_RE.search(chunk) or _SPEED_GAIN_RE.search(chunk)
        if m:
            speed_bonus = int(m.group(1))
        m = _DISENGAGE_INC_RE.search(chunk) or _DISENGAGE_GAIN_RE.search(chunk)
        if m:
            disengage_bonus = int(m.group(1))
        m = _DMG_INC_RE.search(chunk) or _DMG_GAIN_RE.search(chunk)
        if m:
            dmg_bonus = int(m.group(1))
        m = _MELEE_DIST_INC_RE.search(chunk)
        if m:
            melee_dist = int(m.group(1))
        m_ally = _RANGED_ALLY_DIST_RE.search(chunk)
        if m_ally:
            ranged_ally_dist = int(m_ally.group(1))
        else:
            m = _RANGED_DIST_INC_RE.search(chunk)
            if m:
                ranged_dist = int(m.group(1))

    is_weapon = subtype.lower() == "weapon" or any("weapon" in t for t in tags_lower)
    is_ranged_only = any(t in tags_lower for t in ("bow", "ranged weapon", "ranged")) and not any(
        t in tags_lower for t in ("light weapon", "medium weapon", "heavy weapon", "polearm", "whip")
    )
    is_implement = subtype.lower() == "implement" or "implement" in tags_lower
    is_armor = subtype.lower() == "armor" or any("armor" in t for t in tags_lower)

    melee_damage_bonus = ""
    ranged_damage_bonus = ""
    card_note = ""
    card_note_scope = "none"

    if dmg_bonus > 0:
        dmg_str = f"+{dmg_bonus}"
        if is_weapon:
            if is_ranged_only:
                ranged_damage_bonus = dmg_str
                card_note_scope = "ranged_weapon"
            else:
                melee_damage_bonus = dmg_str
                card_note_scope = "melee_weapon"
        elif is_implement:
            card_note_scope = "magic"
            card_note = f"+{dmg_bonus} damage to magic/psionic abilities"
        else:
            # e.g. Bracers of Strife or Bloody Hand Wraps
            melee_damage_bonus = dmg_str
            card_note_scope = "weapon"

    # Extract concise reminder sentence (e.g. "Additionally, whenever you deal rolled damage with this weapon, ...")
    if is_weapon and active_chunks:
        first_chunk = active_chunks[0]
        for sent in re.split(r"(?<=[.!?])\s+", first_chunk):
            low_s = sent.lower()
            if "rolled damage" in low_s and "damage bonus" not in low_s:
                clean = re.sub(r"^additionally,\s*", "", sent.strip(), flags=re.IGNORECASE)
                card_note = clean[:140]
                if card_note_scope == "none":
                    card_note_scope = "ranged_weapon" if is_ranged_only else "melee_weapon"
                break

    if ranged_ally_dist > 0 and not card_note:
        card_note = f"+{ranged_ally_dist} distance on ranged ally/self abilities"
        card_note_scope = "ranged_ally"

    return {
        "id": str(uuid.uuid4()),
        "name": str(getattr(card, "title", "") or "").strip(),
        "modifier_kind": "Treasure",
        "weapon_implement": subtype if (is_weapon or is_implement) else "",
        "armor": subtype if is_armor else "",
        "stamina_bonus": stamina_bonus,
        "stamina_per_echelon": 0,
        "recoveries_bonus": 0,
        "recovery_value_bonus": 0,
        "speed_bonus": speed_bonus,
        "stability_bonus": stability_bonus,
        "disengage_bonus": disengage_bonus,
        "melee_damage_bonus": melee_damage_bonus,
        "ranged_damage_bonus": ranged_damage_bonus,
        "melee_distance_bonus": melee_dist,
        "ranged_distance_bonus": ranged_dist,
        "ranged_ally_distance_bonus": ranged_ally_dist,
        "area_bonus": 0,
        "card_note": card_note,
        "card_note_scope": card_note_scope,
        "benefits_md": "\n\n".join(active_chunks) if matches else body,
        "active": True,
    }


RULES_REFERENCE: dict[str, object] = {
    "power_roll_tiers": [
        {"tier": "Tier 1", "range": "≤ 11", "note": "Base outcome"},
        {"tier": "Tier 2", "range": "12 – 16", "note": "Standard outcome"},
        {"tier": "Tier 3", "range": "17 +", "note": "High outcome (Nat 19–20 is always a Critical Tier 3)"},
    ],
    "edges_banes": [
        {"modifier": "1 Edge", "effect": "+2 to Power Roll"},
        {"modifier": "2 Edges (Double Edge)", "effect": "Increase outcome by 1 Tier (no +2)"},
        {"modifier": "1 Bane", "effect": "−2 to Power Roll"},
        {"modifier": "2 Banes (Double Bane)", "effect": "Decrease outcome by 1 Tier (no −2)"},
    ],
    "turn_actions": {
        "Move Actions": ["Advance (move up to Speed)", "Disengage (shift up to Disengage value)", "Ride"],
        "Maneuvers": [
            "Aid Attack",
            "Catch Breath (spend 1 Recovery)",
            "Escape Grab",
            "Grab",
            "Knockback",
            "Make or Assist a Test",
            "Search for Hidden Creature",
            "Stand Up",
            "Use Consumable",
        ],
        "Main Actions": [
            "Charge (move + Melee Free Strike / Charge ability)",
            "Defend (double bane on attacks against you until next turn)",
            "Free Strike (Melee or Ranged)",
            "Heal (adjacent ally spends a Recovery or makes a save)",
            "Trade for Maneuver or Move Action",
        ],
    },
}


class DrawSteelBuilder:
    """Pure schema → view_data builder for `DrawSteelCharacter`."""

    def __init__(self, character: DrawSteelCharacter):
        self.c = character

    def build(self) -> dict:
        c = self.c
        echelon = echelon_for_level(c.level)

        char_scores: dict[str, int] = {
            key: int(getattr(c, key, 0)) for key, _, _ in DRAW_STEEL_CHARACTERISTICS
        }
        highest_char = max(char_scores.values()) if char_scores else 0

        # Potency characteristic: explicit override -> class default -> highest characteristic.
        potency_attr = c.potency_characteristic.strip().lower()
        if potency_attr not in char_scores:
            cls_defaults = DRAW_STEEL_CLASS_DEFAULTS.get(c.hero_class, {})
            potency_attr = str(cls_defaults.get("potency_attr", ""))
        potency_base = char_scores[potency_attr] if potency_attr in char_scores else highest_char
        potency = {
            "base_attr": potency_attr.title() if potency_attr in char_scores else "Highest",
            "base_value": potency_base,
            "weak": potency_base - 2,
            "average": potency_base - 1,
            "strong": potency_base,
        }

        surge_damage = max(1, highest_char)
        mod_totals = _aggregate_modifiers(c.modifiers, echelon)

        effective_stamina_max = max(1, c.stamina_max + mod_totals["stamina_bonus"])
        effective_recoveries_max = max(0, c.recoveries_max + mod_totals["recoveries_bonus"])
        winded_threshold = effective_stamina_max // 2
        dying_limit = -winded_threshold
        recovery_value = (
            c.recovery_value_override
            if c.recovery_value_override is not None
            else max(1, (effective_stamina_max // 3) + mod_totals["recovery_value_bonus"])
        )

        if c.stamina_current <= dying_limit:
            stamina_state = "dead"
            stamina_label = "Dead"
        elif c.stamina_current <= 0:
            stamina_state = "dying"
            stamina_label = "Dying"
        elif c.stamina_current <= winded_threshold:
            stamina_state = "winded"
            stamina_label = "Winded"
        else:
            stamina_state = "healthy"
            stamina_label = "Healthy"

        total_speed = max(0, c.base_speed + mod_totals["speed_bonus"])
        total_stability = c.base_stability + mod_totals["stability_bonus"]
        total_disengage = max(0, c.base_disengage + mod_totals["disengage_bonus"])

        # Group hero skills into the 5 official Draw Steel groups plus Custom.
        owned_lower = {s.strip().lower(): s.strip() for s in c.skills if s.strip()}
        notes_lower = {
            k.strip().lower(): v.strip()
            for k, v in (c.skill_notes or {}).items()
            if k.strip() and v.strip()
        }
        known_lower: set[str] = set()
        skills_by_group: list[dict] = []
        for group_name, canonical_list in DRAW_STEEL_SKILL_GROUPS.items():
            entries = []
            for skill_name in canonical_list:
                low = skill_name.lower()
                known_lower.add(low)
                entries.append(
                    {
                        "name": skill_name,
                        "proficient": low in owned_lower,
                        "note": notes_lower.get(low, ""),
                    }
                )
            skills_by_group.append({"group": group_name, "skills": entries})

        custom_skills = [
            orig for low, orig in owned_lower.items() if low not in known_lower
        ]
        # Canonical display map for annotated skills (trained or untrained)
        canonical_name_by_lower = {
            sk.lower(): sk
            for group_list in DRAW_STEEL_SKILL_GROUPS.values()
            for sk in group_list
        }
        annotated_skills = []
        for raw_k, raw_v in (c.skill_notes or {}).items():
            k_clean = raw_k.strip()
            v_clean = raw_v.strip()
            if not k_clean or not v_clean:
                continue
            low = k_clean.lower()
            annotated_skills.append(
                {
                    "key": raw_k,
                    "name": canonical_name_by_lower.get(low, owned_lower.get(low, k_clean)),
                    "proficient": low in owned_lower,
                    "note": v_clean,
                }
            )
        annotated_skills.sort(key=lambda x: x["name"].lower())

        xp_next_level = (c.level * 16) if c.level < 10 else None

        characteristics_list = [
            {
                "key": key,
                "label": label,
                "code": code,
                "value": char_scores[key],
                "display": f"+{char_scores[key]}" if char_scores[key] >= 0 else str(char_scores[key]),
            }
            for key, label, code in DRAW_STEEL_CHARACTERISTICS
        ]

        class_display = f"{c.hero_class} ({c.subclass})" if c.subclass else c.hero_class
        echelon_ordinal = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}[echelon]

        return {
            "style": c.style.value,
            "top_bar": {
                "name": c.name,
                "ancestry": c.ancestry,
                "hero_class": c.hero_class,
                "subclass": c.subclass,
                "class_display": class_display,
                "level": c.level,
                "echelon": echelon,
                "echelon_label": f"{echelon_ordinal} Echelon",
                "xp": c.xp,
                "xp_next_level": xp_next_level,
                "victories": c.victories,
                "stamina_current": c.stamina_current,
                "stamina_max": effective_stamina_max,
                "stamina_temp": c.stamina_temp,
                "stamina_state": stamina_state,
                "stamina_label": stamina_label,
                "recoveries_current": c.recoveries_current,
                "recoveries_max": effective_recoveries_max,
                "recovery_value": recovery_value,
                "heroic_resource_name": c.heroic_resource_name or "Heroic Resource",
                "heroic_resource_current": c.heroic_resource_current,
                "surges": c.surges,
                "surge_damage": surge_damage,
                "hero_tokens": c.hero_tokens,
            },
            "characteristics": characteristics_list,
            "characteristics_map": char_scores,
            "highest_characteristic": highest_char,
            "potency": potency,
            "vitals": {
                "stamina_current": c.stamina_current,
                "stamina_base_max": c.stamina_max,
                "stamina_kit_bonus": mod_totals["stamina_kit_bonus"],
                "stamina_other_bonus": mod_totals["stamina_other_bonus"],
                "stamina_mod_bonus": mod_totals["stamina_bonus"],
                "stamina_max": effective_stamina_max,
                "stamina_temp": c.stamina_temp,
                "winded": winded_threshold,
                "dying_limit": dying_limit,
                "stamina_state": stamina_state,
                "stamina_label": stamina_label,
                "recoveries_current": c.recoveries_current,
                "recoveries_base_max": c.recoveries_max,
                "recoveries_bonus": mod_totals["recoveries_bonus"],
                "recoveries_max": effective_recoveries_max,
                "recovery_value": recovery_value,
                "recovery_value_bonus": mod_totals["recovery_value_bonus"],
                "recovery_value_override": c.recovery_value_override,
                "heroic_resource_name": c.heroic_resource_name or "Heroic Resource",
                "heroic_resource_current": c.heroic_resource_current,
                "surges": c.surges,
                "surge_damage": surge_damage,
            },
            "tactical": {
                "size": c.size,
                "speed": total_speed,
                "base_speed": c.base_speed,
                "speed_bonus": mod_totals["speed_bonus"],
                "stability": total_stability,
                "base_stability": c.base_stability,
                "stability_bonus": mod_totals["stability_bonus"],
                "disengage": total_disengage,
                "base_disengage": c.base_disengage,
                "disengage_bonus": mod_totals["disengage_bonus"],
                "immunities": list(c.immunities),
                "weaknesses": list(c.weaknesses),
            },
            "combat_bonuses": mod_totals,
            "skills_by_group": skills_by_group,
            "custom_skills": custom_skills,
            "skill_notes_map": notes_lower,
            "annotated_skills": annotated_skills,
            "rules_reference": RULES_REFERENCE,
        }
