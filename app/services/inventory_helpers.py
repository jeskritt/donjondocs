"""Pure helper functions for weapon ammo/magazine tracking and inventory containers.

Shared by both the 5e-family Equipment card (`app.ui.components.sheet.equipment`)
and the Shadowrun: Anarchy 2.0 sheet (`app.ui.components.sheet_anarchy.*`).
All functions operate on plain dicts / primitive strings so they are fast,
framework-agnostic, and thoroughly unit-testable.
"""

from __future__ import annotations

import copy
import re
from typing import Any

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
