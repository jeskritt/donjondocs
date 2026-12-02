"""Reusable drag-to-reorder and sort-menu widgets built on NiceGUI 4 `make_sortable()`.

Shared across 5e-family (`app/ui/components/sheet/*`) and Shadowrun: Anarchy 2.0
(`app/ui/components/sheet_anarchy/*`) sheet lists.

Design notes:
- Drag handles use `.on("click.stop", lambda: None)` so clicking or dragging a
  grip never toggles row details or accordion expansions.
- Nested sortables (e.g. container accordions containing sortable item rows) use
  distinct handle classes (`container-drag-handle` vs `drag-handle`) so SortableJS
  never confuses an item drag with a container drag.
- NiceGUI's `Sortable` moves `e.item` into `e.target` before firing our `on_end`
  callback, so reading `e.target.default_slot.children` gives the exact new DOM
  order without off-by-one index drift.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable, Sequence

from nicegui import ui
from nicegui.events import SortableEventArguments


def render_drag_handle(
    *,
    handle_class: str = "drag-handle",
    tooltip: str = "Drag to reorder",
):
    """Render a subtle grip icon that acts as the SortableJS drag handle."""
    icon = ui.icon("drag_indicator", size="xs").classes(
        f"{handle_class} cursor-grab text-gray-500 hover:text-gray-300 select-none shrink-0"
    )
    icon.on("click.stop", lambda: None)
    if tooltip:
        icon.tooltip(tooltip)
    return icon


def render_sort_menu(
    options: Sequence[tuple[str, Callable[[], Any]]],
    *,
    button_label: str = "Sort",
    tooltip: str = "Sort list",
) -> None:
    """Render a compact `Sort` button opening a menu of persisted one-click sort presets."""
    btn = ui.button(button_label, icon="sort", color=None).props("flat dense no-caps").classes(
        "text-slate-400 text-xs"
    )
    if tooltip:
        btn.tooltip(tooltip)
    with btn:
        with ui.menu().classes("bg-slate-900 border border-slate-700 text-white"):
            for label, callback in options:
                ui.menu_item(label, on_click=callback).props("dense")


def wire_sortable_list(
    container: Any,
    item_id_by_el_id: dict[int, str],
    on_reorder: Callable[[list[str]], Awaitable[None]],
    *,
    handle_class: str = "drag-handle",
) -> None:
    """Attach SortableJS to `container` and invoke `on_reorder(new_ids)` on drop."""
    if len(item_id_by_el_id) < 2:
        return

    async def _on_end(e: SortableEventArguments) -> None:
        if e.source.id == e.target.id and e.old_index == e.new_index:
            return
        new_order = [
            item_id_by_el_id[child.id]
            for child in e.target.default_slot.children
            if child.id in item_id_by_el_id
        ]
        if new_order:
            await on_reorder(new_order)

    container.make_sortable(
        handle=f".{handle_class}",
        animation=0.15,
        on_end=_on_end,
    )


def wire_cross_container_sortable(
    zones: Sequence[tuple[Any, str | None]],
    item_id_by_el_id: dict[int, str],
    group_name: str,
    on_move: Callable[[str, str | None, list[str]], Awaitable[None]],
    *,
    handle_class: str = "drag-handle",
) -> None:
    """Wire multiple container drop zones together with a shared SortableJS `group`.

    Handles both intra-container reorders and cross-container moves (including
    drops into empty containers or between containers and Loose Gear).
    """
    if not zones:
        return
    cid_by_el_id: dict[int, str | None] = {col.id: cid for col, cid in zones}

    async def _on_end(e: SortableEventArguments) -> None:
        if e.source.id == e.target.id and e.old_index == e.new_index:
            return
        moved_id = item_id_by_el_id.get(e.item.id)
        if not moved_id or e.target.id not in cid_by_el_id:
            return
        target_cid = cid_by_el_id[e.target.id]
        new_target_order = [
            item_id_by_el_id[child.id]
            for child in e.target.default_slot.children
            if child.id in item_id_by_el_id
        ]
        await on_move(moved_id, target_cid, new_target_order)

    for col, _cid in zones:
        col.make_sortable(
            options={
                "fallbackOnBody": True,
                "swapThreshold": 0.65,
                "emptyInsertThreshold": 24,
            },
            handle=f".{handle_class}",
            animation=0.15,
            group=group_name,
            on_end=_on_end,
        )
