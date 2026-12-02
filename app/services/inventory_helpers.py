"""Pure helper functions for weapon ammo/magazine tracking and inventory containers.

Shared by both the 5e-family Equipment card (`app.ui.components.sheet.equipment`)
and the Shadowrun: Anarchy 2.0 sheet (`app.ui.components.sheet_anarchy.*`).
All functions operate on plain dicts / primitive strings so they are fast,
framework-agnostic, and thoroughly unit-testable.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

CARBON_BLOOD_TOX_BY_TIER: dict[int, int] = {
    0: 0,
    1: 1,
    2: 2,
    3: 4,
    4: 6,
    5: 8,
}

# Magazine / reload capacity extractors across all supported rulesets:
#   - UM5:        "Mag (30 rounds)", "Mag+ (15 rounds)", "Breech (6 rounds)",
#                 "Load(40 rounds)", "Cap&Ball (5 shots)", "Muzzle (1 shot)",
#                 "Clip (8 rounds)", "Drum (50 rounds)", "Tube (6 shells)",
#                 "Belt (100 rounds)", "Mag (2 M-cell)", "Cyl (6 rounds)"
#   - GeneFunk:   "reload (15)", "Reload (6)"
#   - Voidrunner: "reload (20 shots)", "reload (1 shot)"
#   - Carbon:     "Ammo: 9mm | 17 Shots, Light", "30 Shots (2 Handed)"
_MAG_RELOAD_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:mag\+?|breech|load|cap\s*&\s*ball|muzzle|clip|drum|tube|belt"
        r"|cyl(?:inder)?|box|hopper|chamber|tank|battery|cell)\s*\(\s*(\d+)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\breload\s*\(\s*(\d+)\b", re.IGNORECASE),
    re.compile(r"\bholds\s+(\d+)\b", re.IGNORECASE),
    re.compile(r"\b(\d+)\s+shots?\b", re.IGNORECASE),
)

_THROWN_RE = re.compile(r"\bthrown\b", re.IGNORECASE)
_WEIGHT_NUM_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(lb|lbs|lb\.|kg|g|oz)?\b", re.IGNORECASE)

_CONTAINER_NAME_KEYWORDS: tuple[str, ...] = (
    "backpack",
    "bag of holding",
    "bandolier",
    "case",
    "chest",
    "duffel",
    "haversack",
    "pack",
    "pouch",
    "quiver",
    "sack",
    "saddlebag",
    "satchel",
    "scroll case",
    "trunk",
    "vial",
)

# Keywords indicating an item is ammunition (even when `type` is generic like "Gear").
_AMMO_NAME_KEYWORDS: tuple[str, ...] = (
    "arrow",
    "bolt",
    "bullet",
    "dart",
    "flechette",
    "keg",
    "magazine",
    "microjet",
    "needle",
    "pellet",
    "rocket",
    "round",
    "shell",
    "shot",
    "slug",
)

# Whole-unit reload containers/cells: still detect pack size, but default to Qty=1
# (whole mags/cells) instead of unpacking to individual shots. Word-boundary
# matched so "Caseless round" does NOT match "case".
_WHOLE_UNIT_RELOAD_RE = re.compile(
    r"\b(?:magazine|clip|cell|keg|tank|quiver|case|pouch|box)s?\b",
    re.IGNORECASE,
)

# Bundle-size extractors for library ammo items:
#   1) "Arrows (20)", "Minigun Keg (30 shots)"            -> trailing (N [shots])
#   2) "High Penetration Bodkin (TL1+, 5)"                -> (prefix, N)
#   3) "Caster cell (light/medium/heavy caster; 20)"      -> (prefix; N)
#   4) "GPS Bullets (10mm x10)"                           -> (prefix xN)
#   5) effects "QTY 20; Fits/dmg: 1d4-1d6"                -> QTY N in effects
# Evaluated only on the trailing `(...)` slice found via `rfind("(")` so all
# matching is strictly O(N) with zero polynomial backtracking.
_BUNDLE_PAREN_ONLY_NUM_RE = re.compile(
    r"^\s*(\d+)\s*(?:shots?|rounds?|arrows?|bolts?|darts?|needles?|bullets?|shells?)?\s*$",
    re.IGNORECASE,
)
_BUNDLE_PAREN_SEP_NUM_RE = re.compile(
    r"(?:,|;|\bx|×)\s*(\d+)\s*(?:shots?|rounds?)?\s*$",
    re.IGNORECASE,
)
_BUNDLE_EFFECTS_QTY_RE = re.compile(r"\bQTY\s+(\d+)\b", re.IGNORECASE)


def parse_ammo_bundle(
    name: str | None,
    item_type: str | None = None,
    effects: str | None = None,
) -> tuple[int | None, str, bool]:
    """Detect a library ammunition bundle's pack size and clean unpacked name.

    Returns ``(pack_size, unpacked_name, default_unpack)``:
      - ``pack_size``: integer > 1 if the item represents a multi-round bundle, else None.
      - ``unpacked_name``: item name with the trailing bundle count stripped (e.g.
        ``"Arrows (20)"`` -> ``"Arrows"``,
        ``"Arrows / Bolts — High Penetration Bodkin (TL1+, 5)"`` ->
        ``"Arrows / Bolts — High Penetration Bodkin (TL1+)"``).
      - ``default_unpack``: True for loose rounds (arrows, bolts, bullets, shells,
        needles, darts); False for whole-unit reload items (magazines, clips, cells,
        kegs, tanks) so they default to Qty 1 unless the player chooses to unpack.
    """
    raw_name = (name or "").strip()
    if not raw_name:
        return None, "", False

    low_name = raw_name.lower()
    low_type = (item_type or "").strip().lower()
    is_ammo = (
        "ammo" in low_type
        or "ammunition" in low_type
        or any(kw in low_name for kw in _AMMO_NAME_KEYWORDS)
    )
    if not is_ammo:
        return None, raw_name, False

    pack_size: int | None = None
    unpacked_name = raw_name

    if raw_name.endswith(")"):
        open_idx = raw_name.rfind("(")
        if open_idx != -1:
            inner = raw_name[open_idx + 1 : -1]
            prefix_outside = raw_name[:open_idx].strip()
            m = _BUNDLE_PAREN_ONLY_NUM_RE.match(inner)
            if m:
                val = int(m.group(1))
                if val > 1:
                    pack_size = val
                    unpacked_name = prefix_outside
            else:
                # Match only the trailing separator + count (no leading wildcard -> O(N)).
                m2 = _BUNDLE_PAREN_SEP_NUM_RE.search(inner)
                if m2:
                    inner_prefix = inner[: m2.start()].strip()
                    val = int(m2.group(1))
                    if inner_prefix and val > 1:
                        pack_size = val
                        unpacked_name = f"{prefix_outside} ({inner_prefix})"

    if pack_size is None and effects:
        m3 = _BUNDLE_EFFECTS_QTY_RE.search(str(effects))
        if m3:
            val = int(m3.group(1))
            if val > 1:
                pack_size = val
                unpacked_name = raw_name

    if pack_size is None:
        return None, raw_name, False

    is_whole_unit = bool(_WHOLE_UNIT_RELOAD_RE.search(low_name))
    return pack_size, unpacked_name, (not is_whole_unit)


def parse_weapon_magazine_capacity(notes: str | None) -> int | None:
    """Return a positive magazine/reload capacity parsed from weapon properties, or None."""
    if not notes:
        return None
    for pat in _MAG_RELOAD_PATTERNS:
        m = pat.search(notes)
        if m:
            try:
                val = int(m.group(1))
                if val > 0:
                    return val
            except ValueError:
                continue
    return None


def is_thrown_weapon(notes: str | None) -> bool:
    """Return True if weapon properties mention the Thrown property."""
    return bool(notes and _THROWN_RE.search(notes))


def looks_like_container_item(name: str | None, is_container_flag: bool = False) -> bool:
    """Return True if a library item is flagged as a container or named like a bag/pack/case."""
    if is_container_flag:
        return True
    low = (name or "").strip().lower()
    if not low:
        return False
    return any(kw in low for kw in _CONTAINER_NAME_KEYWORDS)


def default_ammo_for_weapon_notes(notes: str | None) -> dict[str, Any] | None:
    """Build a default `WeaponAmmo` dict when magazine capacity is detected, else None."""
    cap = parse_weapon_magazine_capacity(notes)
    if cap is None:
        return None
    return {
        "mode": "magazine",
        "loaded": cap,
        "capacity": cap,
        "linked_item_id": None,
        "reload_consumes": "magazine",
        "label": "",
    }


def _find_by_id(entries: list[dict[str, Any]], entry_id: str | None) -> dict[str, Any] | None:
    if not entry_id:
        return None
    for entry in entries:
        if entry.get("id") == entry_id:
            return entry
    return None


def adjust_weapon_ammo(
    weapons: list[dict[str, Any]],
    weapon_id: str,
    delta: int,
    reserve_items: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]] | None, str | None]:
    """Adjust a weapon's tracked ammo/count by ``delta`` (typically -1 or +1).

    Works for both:
      - 5e-family (pass ``inventory`` as ``weapons`` and ``reserve_items=None`` —
        the same list holds both weapons and reserve items).
      - Shadowrun: Anarchy 2.0 (pass ``weapons`` and ``equipment`` as separate lists).

    Returns ``(updated_weapons, updated_reserve_items_or_None, notice_or_None)``.
    """
    same_list = reserve_items is None
    w_list = copy.deepcopy(weapons)
    r_list = w_list if same_list else copy.deepcopy(reserve_items)

    weapon = _find_by_id(w_list, weapon_id)
    if weapon is None:
        return w_list, (None if same_list else r_list), "Weapon not found."

    ammo = weapon.get("ammo")
    if not isinstance(ammo, dict):
        return w_list, (None if same_list else r_list), None

    mode = ammo.get("mode") or "magazine"
    notice: str | None = None

    if mode == "magazine":
        cur = int(ammo.get("loaded") or 0)
        cap = ammo.get("capacity")
        nxt = cur + int(delta)
        if cap is not None:
            nxt = max(0, min(int(cap), nxt))
        else:
            nxt = max(0, nxt)
        ammo["loaded"] = nxt
    elif mode == "reserve":
        target = _find_by_id(r_list, ammo.get("linked_item_id"))
        if target is None:
            notice = "Linked ammo item not found in inventory."
        else:
            cur = int(target.get("quantity") or 0)
            target["quantity"] = max(0, cur + int(delta))
    elif mode == "quantity":
        cur = int(weapon.get("quantity") or 0)
        weapon["quantity"] = max(0, cur + int(delta))

    return w_list, (None if same_list else r_list), notice


def reload_weapon_ammo(
    weapons: list[dict[str, Any]],
    weapon_id: str,
    reserve_items: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]] | None, str | None, bool]:
    """Reload a magazine-mode weapon, optionally consuming from a linked reserve item.

    Returns ``(updated_weapons, updated_reserve_items_or_None, notice_or_None, changed)``.
    """
    same_list = reserve_items is None
    w_list = copy.deepcopy(weapons)
    r_list = w_list if same_list else copy.deepcopy(reserve_items)

    weapon = _find_by_id(w_list, weapon_id)
    if weapon is None:
        return w_list, (None if same_list else r_list), "Weapon not found.", False

    ammo = weapon.get("ammo")
    if not isinstance(ammo, dict) or ammo.get("mode") != "magazine":
        return w_list, (None if same_list else r_list), None, False

    cap = ammo.get("capacity")
    if not cap or int(cap) <= 0:
        return w_list, (None if same_list else r_list), "Set a magazine capacity first.", False
    cap_int = int(cap)
    cur = int(ammo.get("loaded") or 0)

    if cur >= cap_int:
        return w_list, (None if same_list else r_list), "Magazine is already full.", False

    linked_id = ammo.get("linked_item_id")
    if not linked_id:
        ammo["loaded"] = cap_int
        return w_list, (None if same_list else r_list), None, True

    target = _find_by_id(r_list, linked_id)
    if target is None:
        return w_list, (None if same_list else r_list), "Linked ammo item not found in inventory.", False

    item_name = target.get("name") or "ammo"
    qty = int(target.get("quantity") or 0)
    if qty <= 0:
        return w_list, (None if same_list else r_list), f"Out of {item_name}!", False

    consumes = ammo.get("reload_consumes") or "magazine"
    if consumes == "round":
        needed = cap_int - cur
        taken = min(needed, qty)
        ammo["loaded"] = cur + taken
        target["quantity"] = qty - taken
        if ammo["loaded"] < cap_int:
            return (
                w_list,
                (None if same_list else r_list),
                f"Partial reload (+{taken}); out of {item_name}.",
                True,
            )
        return w_list, (None if same_list else r_list), None, True

    # Default: "magazine" — 1 reserve item per reload (Magazines / Clips / Power Cells).
    target["quantity"] = qty - 1
    ammo["loaded"] = cap_int
    return w_list, (None if same_list else r_list), None, True


def parse_weight_value(weight_str: str | None) -> tuple[float, str] | None:
    """Parse a numeric weight string into ``(number, unit)`` or None if non-numeric."""
    if not weight_str:
        return None
    m = _WEIGHT_NUM_RE.match(weight_str)
    if not m:
        return None
    val = float(m.group(1))
    raw_unit = (m.group(2) or "lb").lower().rstrip(".")
    if raw_unit == "lbs":
        raw_unit = "lb"
    return val, raw_unit


def summarize_container_stats(items: list[Any]) -> str:
    """Build a compact '(N items • X lb)' badge string for a container header."""
    count = len(items)
    noun = "item" if count == 1 else "items"
    total_weight = 0.0
    units: set[str] = set()
    any_weight = False
    for it in items:
        w_str = it.get("weight") if isinstance(it, dict) else getattr(it, "weight", None)
        qty = int((it.get("quantity") if isinstance(it, dict) else getattr(it, "quantity", 1)) or 0)
        parsed = parse_weight_value(w_str)
        if parsed is not None:
            val, unit = parsed
            units.add(unit)
            total_weight += val * max(qty, 0)
            any_weight = True
    if any_weight and len(units) == 1:
        unit = next(iter(units))
        w_fmt = f"{total_weight:g}"
        return f"{count} {noun} • {w_fmt} {unit}"
    return f"{count} {noun}"


def remove_container_and_unassign(
    containers: list[dict[str, Any]],
    item_lists: list[list[dict[str, Any]]],
    container_id: str,
) -> tuple[list[dict[str, Any]], list[list[dict[str, Any]]]]:
    """Remove ``container_id`` and clear ``container_id`` on any items assigned to it."""
    new_containers = [copy.deepcopy(c) for c in containers if c.get("id") != container_id]
    new_lists: list[list[dict[str, Any]]] = []
    for lst in item_lists:
        copied = copy.deepcopy(lst)
        for entry in copied:
            if entry.get("container_id") == container_id:
                entry["container_id"] = None
        new_lists.append(copied)
    return new_containers, new_lists


# ---------------------------------------------------------------------------
# Armor, Weapon Mastery, and Upgrade/Augmentation metadata parsing
# (Pure domain logic shared by CLI ingestion and the Equipment UI.)
# ---------------------------------------------------------------------------

_DEX_CAP_PATTERNS = (
    re.compile(r"^\s*\+?\s*Dex(?:\s*mod)?\s*$", re.IGNORECASE),
    re.compile(r"unlimited", re.IGNORECASE),
)


def parse_armor_stats(
    armor_type: str | None,
    armor_class: str | None,
    max_dex: str | None,
) -> tuple[int | None, int | None, bool]:
    """Extract ``(base_ac, dex_cap, is_shield)`` from armor type / AC / Max Dex strings."""
    is_shield = (armor_type or "").strip().lower() in {"shield", "helmet"}
    ac_str = (armor_class or "").strip()

    if is_shield:
        m = re.match(r"^\+?\s*(\d+)", ac_str)
        return (int(m.group(1)) if m else 0, None, True)

    m = re.match(r"^(\d+)", ac_str)
    base_ac = int(m.group(1)) if m else None

    cap_raw = (max_dex or "").strip()
    ac_mentions_dex = bool(re.search(r"dex", ac_str, re.IGNORECASE))
    is_light = (armor_type or "").strip().lower() == "light"

    if not cap_raw or cap_raw in {"-", "—"}:
        dex_cap = None if (is_light or ac_mentions_dex) else 0
    elif any(p.search(cap_raw) for p in _DEX_CAP_PATTERNS):
        dex_cap = None
    else:
        try:
            dex_cap = int(cap_raw)
        except ValueError:
            dex_cap = None

    return base_ac, dex_cap, False


_ARMOR_STR_REQ_RE = re.compile(r"\b(\d+)\b")
_TRUTHY_STEALTH_DISADV = frozenset({"yes", "true", "disadvantage", "disadv", "1"})


def parse_armor_strength_req(raw: str | int | None) -> int | None:
    """Parse a numeric Strength requirement from strings like ``'Str 15'`` or ``'13'``.

    Returns ``None`` for blank, ``'-'``, ``'—'``, or non-positive values.
    """
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw > 0 else None
    text = str(raw).strip()
    if not text or text in {"-", "—", "none", "None"}:
        return None
    m = _ARMOR_STR_REQ_RE.search(text)
    if not m:
        return None
    val = int(m.group(1))
    return val if val > 0 else None


def parse_armor_stealth_disadv(raw: Any) -> bool:
    """Return True if a catalog or item stealth-disadvantage field indicates Disadvantage."""
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return False
    text = str(raw).strip().lower()
    if not text or text in {"-", "—", "no", "false", "none", "0"}:
        return False
    return text in _TRUTHY_STEALTH_DISADV or "disadv" in text


# SRD 5.2 (D&D 5e 2024) & UM5 2024 optional Weapon Mastery quick-reference descriptions.
WEAPON_MASTERY_DESCRIPTIONS: dict[str, str] = {
    "Cleave": "On a melee hit, make one extra melee attack (no ability mod to damage unless negative) against a second creature within 5 ft. of the first and within your reach (once per turn).",
    "Graze": "On a miss, deal damage equal to the ability modifier used for the attack roll (same damage type).",
    "Nick": "Make the extra Light-property attack as part of the Attack action instead of a Bonus Action (once per turn).",
    "Precision": "UM5 2024: If this weapon forces a saving throw, increase the save DC by 2.",
    "Push": "On a hit, push a Large or smaller creature up to 10 feet straight away from you.",
    "Sap": "On a hit, the target has Disadvantage on its next attack roll before the start of your next turn.",
    "Slow": "On a hit that deals damage, reduce the target's Speed by 10 feet until the start of your next turn.",
    "Topple": "On a hit, force a Constitution save (DC 8 + attack ability mod + PB) or knock the target Prone.",
    "Unique": "UM5 2024: Unlocks this weapon's unique tech properties (e.g. laser, plasma, magnetic, organic) and any level-based bonuses.",
    "Vex": "On a hit that deals damage, gain Advantage on your next attack roll against that creature before the end of your next turn.",
}

_MASTERY_RE = re.compile(r"(?:\|\s*)?Mastery:\s*([A-Za-z]+)", re.IGNORECASE)


def extract_weapon_mastery(item_notes: str | None, explicit: str | None = None) -> str | None:
    """Return the weapon's Mastery property name from explicit field or item_notes."""
    if explicit and explicit.strip():
        return explicit.strip()
    if not item_notes:
        return None
    m = _MASTERY_RE.search(item_notes)
    return m.group(1).strip().title() if m else None


def strip_mastery_from_notes(item_notes: str | None) -> str:
    """Remove trailing '| Mastery: X' from properties text when rendered as a badge."""
    if not item_notes:
        return ""
    return _MASTERY_RE.sub("", item_notes).strip(" |,")


_UPGRADE_ITEM_TYPES = frozenset({
    "Bioware Upgrade",
    "Cybernetic Upgrade",
    "Daemon Upgrade",
    "Tier 0 Augmentation",
    "Tier 1 Augmentation",
    "Tier 2 Augmentation",
    "Tier 3 Augmentation",
    "Tier 4 Augmentation",
    "Tier 5 Augmentation",
})


def is_upgrade_row(row: Any) -> bool:
    """Return True if a GlobalItem row represents a GeneFunk Upgrade or Carbon Augmentation."""
    rtype = (getattr(row, "type", None) or "").strip()
    return rtype in _UPGRADE_ITEM_TYPES or rtype.endswith("Augmentation") or rtype.endswith("Upgrade")


def parse_upgrade_meta(row: Any) -> dict[str, Any]:
    """Parse structured metadata from a GeneFunk upgrade or Carbon 2185 augmentation row."""
    meta: dict[str, Any] = {}
    raw = getattr(row, "effects", None)
    if isinstance(raw, str) and raw.strip().startswith("{"):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                meta = parsed
        except json.JSONDecodeError:
            pass
    rtype = (getattr(row, "type", None) or "").strip()
    inferred_cat = rtype.replace(" Upgrade", "").strip() if rtype.endswith("Upgrade") else "Cybernetic"
    tier = int(meta["tier"]) if meta.get("tier") is not None else None
    btox = (
        int(meta["blood_toxicity"])
        if meta.get("blood_toxicity") is not None
        else (CARBON_BLOOD_TOX_BY_TIER.get(tier) if tier is not None else None)
    )
    return {
        "summary": str(meta.get("summary") or (raw if isinstance(raw, str) and not raw.strip().startswith("{") else "") or ""),
        "category": str(meta.get("category") or inferred_cat or "Cybernetic"),
        "brand": str(meta.get("brand") or ""),
        "counts_toward_cap": bool(meta.get("counts_toward_cap", True)),
        "damage_reduction": int(meta["damage_reduction"]) if meta.get("damage_reduction") is not None else None,
        "tier": tier,
        "blood_toxicity": btox,
        "stacks_dr": bool(meta.get("stacks_dr", False)),
    }
