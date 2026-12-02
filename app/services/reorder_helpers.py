"""Pure domain helpers for drag-to-reorder, cross-container item moves, and list sorting.

Zero NiceGUI or SQLAlchemy dependencies so every reorder/sort operation is fast
and directly unit-testable. Used by both 5e-family and Shadowrun: Anarchy 2.0
sheet components.
"""

from __future__ import annotations

from typing import Any, Callable, Sequence, TypeVar

T = TypeVar("T")

SPELL_SORT_OPTIONS: dict[str, str] = {
    "level": "Level → Name",
    "name": "Name (A–Z)",
    "prepared": "Prepared first",
    "custom": "Custom (Drag)",
}

MANEUVER_SORT_OPTIONS: dict[str, str] = {
    "degree": "Degree → Name",
    "name": "Name (A–Z)",
    "custom": "Custom (Drag)",
}


def _default_id(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("id", ""))
    return str(getattr(item, "id", ""))


def _default_set_container(item: Any, container_id: str | None) -> Any:
    if isinstance(item, dict):
        out = dict(item)
        out["container_id"] = container_id
        return out
    if hasattr(item, "model_copy"):
        return item.model_copy(update={"container_id": container_id})
    setattr(item, "container_id", container_id)
    return item


def reorder_by_ordered_ids(
    full_list: Sequence[T],
    new_subset_ids: Sequence[str],
    *,
    id_fn: Callable[[T], str] = _default_id,
) -> list[T]:
    """Reorder only the items matching `new_subset_ids` within their existing slots.

    All other items in `full_list` (e.g. other `item_type`s, other ability
    sources, or items hidden by an active filter) remain at their exact original
    indices.
    """
    items = list(full_list)
    by_id = {id_fn(it): it for it in items}
    clean_ids: list[str] = []
    seen: set[str] = set()
    for rid in new_subset_ids:
        if rid in by_id and rid not in seen:
            clean_ids.append(rid)
            seen.add(rid)
    if len(clean_ids) <= 1:
        return items

    slots = [i for i, it in enumerate(items) if id_fn(it) in seen]
    if len(slots) != len(clean_ids):
        return items
    for slot_idx, rid in zip(slots, clean_ids):
        items[slot_idx] = by_id[rid]
    return items


def move_item_to_container_order(
    full_list: Sequence[T],
    item_id: str,
    target_container_id: str | None,
    new_target_order_ids: Sequence[str],
    *,
    id_fn: Callable[[T], str] = _default_id,
    set_container_fn: Callable[[T, str | None], T] = _default_set_container,
) -> list[T]:
    """Move `item_id` into `target_container_id` at the position implied by `new_target_order_ids`.

    Works identically for same-container reorders and cross-container moves
    (including drops into an empty container or between containers and Loose Gear).
    Non-participating items in `full_list` keep their relative order untouched.
    """
    items = list(full_list)
    moved_idx = next((i for i, it in enumerate(items) if id_fn(it) == item_id), None)
    if moved_idx is None:
        return items

    moved_item = set_container_fn(items.pop(moved_idx), target_container_id)

    # Deduplicate destination IDs and ensure moved item is present.
    dest_ids: list[str] = []
    seen: set[str] = set()
    for rid in new_target_order_ids:
        if rid not in seen:
            dest_ids.append(rid)
            seen.add(rid)
    if item_id not in seen:
        dest_ids.append(item_id)

    pos_in_dest = dest_ids.index(item_id)
    remaining_pos_by_id = {id_fn(it): i for i, it in enumerate(items)}

    insert_at: int | None = None
    # Prefer inserting directly before the next sibling present in `items`.
    for sib_id in dest_ids[pos_in_dest + 1:]:
        if sib_id in remaining_pos_by_id:
            insert_at = remaining_pos_by_id[sib_id]
            break
    # Otherwise insert directly after the previous sibling present in `items`.
    if insert_at is None:
        for sib_id in reversed(dest_ids[:pos_in_dest]):
            if sib_id in remaining_pos_by_id:
                insert_at = remaining_pos_by_id[sib_id] + 1
                break
    # Destination container was empty — keep a stable placement at the end.
    if insert_at is None:
        insert_at = len(items)

    items.insert(insert_at, moved_item)
    return reorder_by_ordered_ids(items, dest_ids, id_fn=id_fn)


def sort_subset_in_place(
    full_list: Sequence[T],
    predicate: Callable[[T], bool],
    key_fn: Callable[[T], Any],
    *,
    reverse: bool = False,
) -> list[T]:
    """Sort only elements matching `predicate`, preserving all other slots."""
    items = list(full_list)
    indices = [i for i, it in enumerate(items) if predicate(it)]
    if len(indices) <= 1:
        return items
    sorted_subset = sorted((items[i] for i in indices), key=key_fn, reverse=reverse)
    for idx, val in zip(indices, sorted_subset):
        items[idx] = val
    return items


def sort_spells_for_display(spells: Sequence[dict[str, Any]], mode: str) -> list[dict[str, Any]]:
    """Return spells ordered according to `mode` (`level`, `name`, `prepared`, `custom`)."""
    items = list(spells)
    if mode == "custom":
        return items
    if mode == "name":
        return sorted(items, key=lambda s: ((s.get("name") or "").lower(), int(s.get("level") or 0)))
    if mode == "prepared":
        return sorted(
            items,
            key=lambda s: (0 if s.get("prepared") else 1, int(s.get("level") or 0), (s.get("name") or "").lower()),
        )
    # Default: "level"
    return sorted(items, key=lambda s: (int(s.get("level") or 0), (s.get("name") or "").lower()))


def sort_maneuvers_for_display(maneuvers: Sequence[dict[str, Any]], mode: str) -> list[dict[str, Any]]:
    """Return combat maneuvers ordered according to `mode` (`degree`, `name`, `custom`)."""
    items = list(maneuvers)
    if mode == "custom":
        return items
    if mode == "name":
        return sorted(items, key=lambda m: ((m.get("name") or "").lower(), int(m.get("degree") or 0)))
    # Default: "degree"
    return sorted(items, key=lambda m: (int(m.get("degree") or 0), (m.get("name") or "").lower()))
