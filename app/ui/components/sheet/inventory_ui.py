"""Shared NiceGUI widgets for weapon ammo/magazine tracking and inventory containers.

Used by both the 5e-family Equipment card (`app.ui.components.sheet.equipment`)
and the Shadowrun: Anarchy 2.0 sheet (`app.ui.components.sheet_anarchy.*`) so
all 9 rule systems get identical, consistent controls.
"""

from __future__ import annotations

import uuid
from typing import Any, Callable

from nicegui import ui

from app.schemas.char_sheet_global import InventoryContainer, WeaponAmmo
from app.services.inventory_helpers import summarize_container_stats
from app.ui.components.sheet.reorder_ui import (
    render_drag_handle,
    wire_cross_container_sortable,
    wire_sortable_list,
)
from app.ui.theme import DIALOG_CARD_STYLE, notify_error

_AMMO_MODE_OPTIONS: dict[str, str] = {
    "none": "None (not tracked)",
    "magazine": "Magazine / Clip (loaded / capacity + Reload)",
    "reserve": "Linked Inventory Item (e.g. Arrows / Bolts)",
    "quantity": "Weapon Quantity +/- (e.g. Throwing Axes / Knives)",
}

_RELOAD_CONSUMES_OPTIONS: dict[str, str] = {
    "magazine": "1 item per reload (Magazines / Power Cells)",
    "round": "1 item per shot (Loose Rounds / Shells)",
}


def render_ammo_inline(
    ammo: WeaponAmmo | dict[str, Any] | None,
    reserve_by_id: dict[str, dict[str, Any]],
    on_delta: Callable[[int], Any],
    on_reload: Callable[[], Any],
) -> None:
    """Render compact inline ammo controls for `magazine` or `reserve` modes.

    (`quantity` mode is rendered directly next to the weapon's Qty column.)
    """
    if ammo is None:
        return
    ad = ammo.model_dump() if isinstance(ammo, WeaponAmmo) else dict(ammo)
    mode = ad.get("mode") or "magazine"
    label_text = (ad.get("label") or "").strip()

    if mode == "magazine":
        cur = int(ad.get("loaded") or 0)
        cap = int(ad.get("capacity") or 0)
        linked_id = ad.get("linked_item_id")
        consumes = ad.get("reload_consumes") or "magazine"
        linked = reserve_by_id.get(linked_id) if linked_id else None

        is_empty = cur <= 0
        is_low = (not is_empty) and cap > 0 and cur <= max(1, cap // 4)
        count_cls = (
            "text-red-400 font-bold"
            if is_empty
            else ("text-amber-300 font-semibold" if is_low else "text-emerald-300 font-semibold")
        )
        prefix = f"{label_text} " if label_text else ""
        display = f"{prefix}{cur}/{cap}" if cap > 0 else f"{prefix}{cur}"

        with ui.row().classes("items-center gap-0.5 no-wrap"):
            lbl = ui.label(display).classes(f"text-xs font-mono {count_cls}")
            if is_empty:
                lbl.tooltip("Empty — reload needed!")

            ui.button(
                icon="remove",
                on_click=lambda: on_delta(-1),
            ).props("flat round dense size=xs").classes("text-gray-300").tooltip("Fire / use 1")
            ui.button(
                icon="add",
                on_click=lambda: on_delta(1),
            ).props("flat round dense size=xs").classes("text-gray-300").tooltip("Add 1")

            reload_btn = ui.button(
                icon="refresh",
                on_click=lambda: on_reload(),
            ).props(
                f"flat round dense size=xs color={'negative' if is_empty else ('amber' if is_low else 'cyan')}"
            )
            if linked is not None:
                l_name = linked.get("name", "Ammo")
                l_qty = int(linked.get("quantity") or 0)
                if consumes == "round":
                    reload_btn.tooltip(f"Reload from {l_name} ({l_qty} left, 1/shot)")
                    res_txt = f"({l_qty})"
                else:
                    reload_btn.tooltip(f"Reload: consumes 1 × {l_name} ({l_qty} left)")
                    res_txt = f"×{l_qty}"
                res_cls = "text-red-400" if l_qty <= 0 else "text-gray-400"
                ui.label(res_txt).classes(f"text-[11px] font-mono {res_cls} ml-0.5").tooltip(
                    f"Reserve: {l_name} ({l_qty})"
                )
            elif linked_id:
                reload_btn.tooltip("Linked reserve item missing — edit weapon to relink")
                ui.label("(?!)").classes("text-[11px] text-amber-400 ml-0.5").tooltip(
                    "Linked reserve item not found"
                )
            else:
                reload_btn.tooltip(f"Reload to {cap}/{cap}" if cap > 0 else "Reload")

    elif mode == "reserve":
        linked_id = ad.get("linked_item_id")
        linked = reserve_by_id.get(linked_id) if linked_id else None
        if linked is None:
            ui.label("Link missing").classes("text-xs text-amber-400 italic").tooltip(
                "Edit weapon to link an inventory item"
            )
            return
        l_name = label_text or linked.get("name") or "Ammo"
        l_qty = int(linked.get("quantity") or 0)
        q_cls = "text-red-400 font-bold" if l_qty <= 0 else "text-cyan-300 font-semibold"
        with ui.row().classes("items-center gap-0.5 no-wrap"):
            ui.label(f"{l_name}: {l_qty}").classes(f"text-xs {q_cls}").tooltip(
                f"Linked to inventory item: {linked.get('name')}"
            )
            ui.button(
                icon="remove",
                on_click=lambda: on_delta(-1),
            ).props("flat round dense size=xs").classes("text-gray-300").tooltip("Use 1")
            ui.button(
                icon="add",
                on_click=lambda: on_delta(1),
            ).props("flat round dense size=xs").classes("text-gray-300").tooltip("Recover / add 1")


def build_ammo_form_fields(
    existing_ammo: WeaponAmmo | dict[str, Any] | None,
    reserve_items: list[dict[str, Any]],
    *,
    detected_capacity: int | None = None,
) -> Callable[[], WeaponAmmo | None]:
    """Render conditional Ammo / Count Tracker fields inside a weapon dialog.

    Returns a zero-arg callable that reads the form state into a `WeaponAmmo | None`.
    """
    ad: dict[str, Any] | None = None
    if isinstance(existing_ammo, WeaponAmmo):
        ad = existing_ammo.model_dump()
    elif isinstance(existing_ammo, dict):
        ad = dict(existing_ammo)

    init_mode = (ad.get("mode") if ad else None) or "none"
    init_cap = (ad.get("capacity") if ad else None) or detected_capacity or 15
    init_loaded = ad.get("loaded") if ad and ad.get("loaded") is not None else init_cap
    init_linked = (ad.get("linked_item_id") if ad else None) or ""
    init_consumes = (ad.get("reload_consumes") if ad else None) or "magazine"
    init_label = (ad.get("label") if ad else None) or ""

    reserve_options: dict[str, str] = {"": "— None (unlinked) —"}
    for it in reserve_items:
        iid = it.get("id")
        if iid:
            reserve_options[iid] = f"{it.get('name', 'Item')} (Qty {it.get('quantity', 0)})"
    if init_linked and init_linked not in reserve_options:
        reserve_options[init_linked] = "(Missing linked item)"

    ui.separator().classes("my-2")
    ui.label("Ammo / Count Tracker (optional)").classes("text-xs font-bold text-cyan-300")

    mode_sel = ui.select(
        options=_AMMO_MODE_OPTIONS,
        value=init_mode,
        label="Tracking Mode",
    ).classes("w-full").props("dense outlined dark")

    mag_box = ui.column().classes("w-full gap-1 mt-1")
    with mag_box:
        with ui.row().classes("w-full gap-2"):
            cap_in = ui.number("Mag Capacity", value=init_cap, min=1, step=1).classes("flex-1").props("dense outlined dark")
            loaded_in = ui.number("Loaded", value=init_loaded, min=0, step=1).classes("flex-1").props("dense outlined dark")
        mag_link_sel = ui.select(
            options=reserve_options,
            value=init_linked,
            label="Linked Reserve Item (optional)",
        ).classes("w-full").props("dense outlined dark")
        consumes_sel = ui.select(
            options=_RELOAD_CONSUMES_OPTIONS,
            value=init_consumes,
            label="Reload Consumes",
        ).classes("w-full").props("dense outlined dark")
        mag_label_in = ui.input("Short Label (optional, e.g. 9mm, Shells)", value=init_label).classes("w-full").props("dense outlined dark")

    res_box = ui.column().classes("w-full gap-1 mt-1")
    with res_box:
        res_link_options = {k: v for k, v in reserve_options.items() if k != ""}
        res_link_default = init_linked if init_linked in res_link_options else (next(iter(res_link_options), ""))
        if not res_link_options:
            ui.label("Add an item (e.g. Arrows or Bolts) to Items first, then link it here.").classes(
                "text-xs text-amber-300 italic"
            )
            res_link_sel = None
        else:
            res_link_sel = ui.select(
                options=res_link_options,
                value=res_link_default,
                label="Linked Inventory Item",
            ).classes("w-full").props("dense outlined dark")
        res_label_in = ui.input("Short Label (optional, defaults to item name)", value=init_label).classes("w-full").props("dense outlined dark")

    qty_box = ui.column().classes("w-full gap-1 mt-1")
    with qty_box:
        ui.label(
            "Shows inline -/+ buttons right on this weapon's Qty (ideal for throwing axes, knives, javelins, grenades)."
        ).classes("text-xs text-gray-400")

    def _sync_visibility(_=None):
        m = mode_sel.value or "none"
        mag_box.set_visibility(m == "magazine")
        res_box.set_visibility(m == "reserve")
        qty_box.set_visibility(m == "quantity")
        consumes_sel.set_visibility(bool(mag_link_sel.value))

    mode_sel.on_value_change(_sync_visibility)
    mag_link_sel.on_value_change(_sync_visibility)
    _sync_visibility()

    def _read() -> WeaponAmmo | None:
        m = mode_sel.value or "none"
        if m == "none":
            return None
        if m == "magazine":
            cap = max(1, int(cap_in.value or 1))
            loaded = max(0, min(cap, int(loaded_in.value if loaded_in.value is not None else cap)))
            linked = (mag_link_sel.value or "").strip() or None
            consumes = consumes_sel.value if consumes_sel.value in ("magazine", "round") else "magazine"
            return WeaponAmmo(
                mode="magazine",
                loaded=loaded,
                capacity=cap,
                linked_item_id=linked,
                reload_consumes=consumes,
                label=(mag_label_in.value or "").strip(),
            )
        if m == "reserve":
            linked = (res_link_sel.value or "").strip() if res_link_sel is not None else ""
            if not linked:
                return None
            return WeaponAmmo(
                mode="reserve",
                loaded=0,
                capacity=None,
                linked_item_id=linked,
                reload_consumes="round",
                label=(res_label_in.value or "").strip(),
            )
        return WeaponAmmo(
            mode="quantity",
            loaded=0,
            capacity=None,
            linked_item_id=None,
            reload_consumes="round",
            label="",
        )

    return _read


def render_container_badge(container: InventoryContainer | dict[str, Any] | None) -> None:
    """Render a subtle location/group badge on a weapon/armor row."""
    if container is None:
        return
    name = container.get("name") if isinstance(container, dict) else getattr(container, "name", "")
    kind = container.get("kind", "container") if isinstance(container, dict) else getattr(container, "kind", "container")
    carried = container.get("carried", True) if isinstance(container, dict) else getattr(container, "carried", True)
    if not name:
        return
    is_stored = kind == "container" and not carried
    text = f"{name} (Stored)" if is_stored else name
    color = "amber-10" if is_stored else ("indigo-10" if kind == "category" else "blue-grey-9")
    ui.badge(text, color=color).props("outline" if is_stored else "").classes("text-[10px]").tooltip(
        f"{'Group' if kind == 'category' else 'Container'}: {name}"
        + (" — currently stored / not carried" if is_stored else "")
    )


def build_container_select(
    containers: list[Any],
    initial_id: str | None = None,
    *,
    props: str = "dense",
    classes: str = "w-full",
):
    """Render a `Group / Container` dropdown when the character has at least one group."""
    if not containers:
        return None
    opts: dict[str, str] = {"": "Ungrouped / Loose"}
    for c in containers:
        cid = _attr_or_key(c, "id")
        cname = _attr_or_key(c, "name", "")
        ckind = _attr_or_key(c, "kind", "container")
        carried = bool(_attr_or_key(c, "carried", True))
        if cid:
            opts[cid] = cname + (" (Stored)" if (ckind == "container" and not carried) else "")
    init_val = initial_id if initial_id in opts else ""
    return ui.select(options=opts, value=init_val, label="Group / Container").props(props).classes(classes)


def render_container_move_button(
    current_container_id: str | None,
    containers: list[Any],
    on_move: Callable[[str | None], Any],
) -> None:
    """Render a compact icon button with a dropdown menu to move an item between groups."""
    if not containers:
        return
    btn = ui.button(icon="drive_file_move").props("flat round dense size=sm color=grey").tooltip("Move to group / container")
    with btn:
        with ui.menu().classes("bg-slate-900 border border-slate-700 text-white"):
            is_loose = current_container_id is None
            ui.menu_item(
                ("✓ " if is_loose else "   ") + "Ungrouped / Loose",
                on_click=lambda: on_move(None),
            ).classes("text-xs")
            ui.separator()
            for c in containers:
                cid = c.get("id") if isinstance(c, dict) else c.id
                cname = c.get("name") if isinstance(c, dict) else c.name
                ckind = c.get("kind", "container") if isinstance(c, dict) else getattr(c, "kind", "container")
                carried = c.get("carried", True) if isinstance(c, dict) else c.carried
                prefix = "✓ " if current_container_id == cid else "   "
                suffix = " (Stored)" if (ckind == "container" and not carried) else ""
                ui.menu_item(
                    f"{prefix}{cname}{suffix}",
                    on_click=lambda target_id=cid: on_move(target_id),
                ).classes("text-xs")


_GROUP_KIND_OPTIONS: dict[str, str] = {
    "container": "Physical Container (backpack, scroll case, quiver, trunk)",
    "category": "Category / Group (consumables, recipes, scrolls, camping gear)",
}

_GROUP_PRESETS: tuple[tuple[str, str], ...] = (
    ("Backpack", "container"),
    ("Scroll Case", "container"),
    ("Consumables", "category"),
    ("Scrolls", "category"),
    ("Recipes", "category"),
    ("Camping Gear", "category"),
)


def open_container_dialog(
    existing_containers: list[Any],
    on_save_containers: Callable[[list[dict[str, Any]]], Any],
    *,
    editing: Any = None,
) -> None:
    """Open a dialog to create or edit an InventoryContainer (physical container or logical category)."""
    is_edit = editing is not None
    cur_id = (editing.get("id") if isinstance(editing, dict) else editing.id) if is_edit else None
    cur_name = (editing.get("name") if isinstance(editing, dict) else editing.name) if is_edit else ""
    cur_kind = (
        (editing.get("kind", "container") if isinstance(editing, dict) else getattr(editing, "kind", "container"))
        if is_edit
        else "container"
    )
    cur_notes = (editing.get("notes") if isinstance(editing, dict) else editing.notes) if is_edit else ""
    cur_carried = (
        (editing.get("carried", True) if isinstance(editing, dict) else editing.carried)
        if is_edit
        else True
    )

    with ui.dialog() as dlg, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE):
        ui.label("Edit Group / Container" if is_edit else "New Group / Container").classes("text-lg font-bold text-white mb-2")

        kind_sel = ui.select(
            options=_GROUP_KIND_OPTIONS,
            value=cur_kind if cur_kind in _GROUP_KIND_OPTIONS else "container",
            label="Group Type",
        ).classes("w-full").props("dense outlined dark")

        name_in = ui.input(
            "Group Name*",
            value=cur_name,
            placeholder="e.g. Backpack, Consumables, Recipes, Scrolls, Camping Gear",
        ).classes("w-full mt-2").props("dense outlined dark")

        if not is_edit:
            ui.label("Quick presets:").classes("text-[11px] text-gray-400 mt-2")
            with ui.row().classes("w-full gap-1 flex-wrap"):
                for preset_name, preset_kind in _GROUP_PRESETS:
                    def _pick(n=preset_name, k=preset_kind):
                        name_in.set_value(n)
                        kind_sel.set_value(k)
                    ui.button(preset_name, on_click=_pick).props("outline dense size=xs color=grey-5").classes("text-[11px]")

        notes_in = ui.input(
            "Notes (optional)",
            value=cur_notes,
            placeholder="e.g. Left at camp, 30 lb cap, alchemy ingredients",
        ).classes("w-full mt-2").props("dense outlined dark")
        carried_box = ui.checkbox("Carried on person", value=bool(cur_carried)).classes("mt-1")

        def _sync_carried(_=None):
            carried_box.set_visibility((kind_sel.value or "container") == "container")

        kind_sel.on_value_change(_sync_carried)
        _sync_carried()

        with ui.row().classes("w-full justify-end gap-2 mt-4"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")

            async def _commit():
                nm = (name_in.value or "").strip()
                if not nm:
                    notify_error("Group name is required.")
                    return
                chosen_kind = kind_sel.value if kind_sel.value in ("container", "category") else "container"
                chosen_carried = bool(carried_box.value) if chosen_kind == "container" else True
                source_list = existing_containers() if callable(existing_containers) else existing_containers
                updated = [
                    c.model_dump() if isinstance(c, InventoryContainer) else dict(c)
                    for c in source_list
                ]
                if is_edit:
                    for c in updated:
                        if c.get("id") == cur_id:
                            c["name"] = nm
                            c["kind"] = chosen_kind
                            c["notes"] = (notes_in.value or "").strip()
                            c["carried"] = chosen_carried
                            break
                else:
                    updated.append(
                        InventoryContainer(
                            id=str(uuid.uuid4()),
                            name=nm,
                            kind=chosen_kind,
                            notes=(notes_in.value or "").strip(),
                            carried=chosen_carried,
                        ).model_dump()
                    )
                await on_save_containers(updated)
                dlg.close()

            ui.button("Save" if is_edit else "Create", on_click=_commit).props("unelevated color=primary")
    dlg.open()


def _attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def render_container_accordions(
    *,
    containers: list[Any],
    items: list[Any],
    weapons: list[Any],
    armors: list[Any],
    containers_open: dict[str, bool],
    render_items_fn: Callable[[list[Any]], Any],
    on_toggle_carried: Callable[[str], Any],
    on_edit_container: Callable[[Any], Any],
    on_delete_container: Callable[[str], Any],
    on_reorder_containers: Callable[[list[str]], Any] | None = None,
    on_drag_item: Callable[[str, str | None, list[str]], Any] | None = None,
    drag_group: str = "inventory-items",
    empty_loose_label: str = "No ungrouped items.",
    compact: bool = False,
) -> None:
    """Shared collapsible accordion renderer for physical containers and logical groups.

    Used by both 5e-family (`equipment.py`) and Shadowrun: Anarchy 2.0
    (`identity_gear.py`) so both sheets stay visually and behaviorally aligned.
    Supports optional drag-to-reorder of container accordions (`on_reorder_containers`)
    and drag-between-containers for items (`on_drag_item`).
    """
    valid_cids = {_attr_or_key(c, "id") for c in containers}
    title_cls = "text-xs font-semibold text-white" if compact else "text-sm font-semibold text-white"
    stats_cls = "text-[11px] text-gray-400" if compact else "text-xs text-gray-400"

    zones: list[tuple[Any, str | None]] = []
    all_item_el_map: dict[int, str] = {}
    container_el_map: dict[int, str] = {}

    containers_col = ui.column().classes("w-full gap-0")
    with containers_col:
        for c in containers:
            cid = _attr_or_key(c, "id")
            cname = _attr_or_key(c, "name", "")
            ckind = _attr_or_key(c, "kind", "container")
            cnotes = _attr_or_key(c, "notes", "")
            carried = bool(_attr_or_key(c, "carried", True))
            is_phys = ckind == "container"
            is_stored = is_phys and not carried

            c_items = [it for it in items if _attr_or_key(it, "container_id") == cid]
            c_weapons = [w for w in weapons if _attr_or_key(w, "container_id") == cid]
            c_armors = [a for a in armors if _attr_or_key(a, "container_id") == cid]
            stats_txt = summarize_container_stats(c_items + c_weapons + c_armors)
            is_open = containers_open.get(cid, True)

            with ui.expansion(
                value=is_open,
                on_value_change=lambda e, target_id=cid: containers_open.__setitem__(target_id, bool(e.value)),
            ).props('dense header-class="bg-slate-900/70 rounded px-2 py-1"').classes(
                "w-full mb-1 border border-gray-800 rounded" + (" opacity-75" if is_stored else "")
            ) as exp:
                container_el_map[exp.id] = cid
                with exp.add_slot("header"):
                    with ui.row().classes("w-full items-center justify-between gap-2 no-wrap"):
                        with ui.row().classes(("items-center gap-1.5 flex-wrap") if compact else ("items-center gap-2 flex-wrap")):
                            if on_reorder_containers is not None and len(containers) > 1:
                                render_drag_handle(
                                    handle_class="container-drag-handle",
                                    tooltip="Drag to reorder group",
                                )
                            if is_phys:
                                ui.icon(
                                    "backpack" if carried else "inventory_2",
                                    size="xs",
                                ).classes("text-cyan-400" if carried else "text-amber-400")
                            else:
                                ui.icon("folder", size="xs").classes("text-indigo-400")
                            ui.label(cname).classes(title_cls)
                            ui.label(f"({stats_txt})").classes(stats_cls)
                            if is_stored:
                                ui.badge("Stored", color="amber-9").classes("text-[10px]")
                        with ui.row().classes("items-center gap-0 no-wrap").on("click.stop", lambda: None):
                            if is_phys:
                                ui.button(
                                    icon="luggage" if carried else "warehouse",
                                    on_click=lambda target_id=cid: on_toggle_carried(target_id),
                                ).props("flat round dense size=xs color=grey").tooltip(
                                    "Carried (click to mark Stored)" if carried else "Stored (click to mark Carried)"
                                )
                            ui.button(
                                icon="edit",
                                on_click=lambda cont=c: on_edit_container(cont),
                            ).props("flat round dense size=xs color=primary").tooltip("Edit group")
                            ui.button(
                                icon="delete",
                                on_click=lambda target_id=cid: on_delete_container(target_id),
                            ).props("flat round dense size=xs color=negative").tooltip(
                                "Delete group (items move to Ungrouped)"
                            )
                with ui.column().classes("w-full px-2 py-1 gap-1"):
                    if cnotes:
                        ui.label(cnotes).classes("text-xs text-gray-400 italic")
                    res = render_items_fn(c_items)
                    if isinstance(res, tuple) and len(res) == 2:
                        drop_col, row_map = res
                        zones.append((drop_col, cid))
                        all_item_el_map.update(row_map)
                    if c_weapons or c_armors:
                        with ui.row().classes("w-full items-center gap-1 flex-wrap pt-1 text-xs text-gray-400"):
                            ui.label("Also in this group:").classes("text-gray-500")
                            for sw in c_weapons:
                                ui.badge(f"{_attr_or_key(sw, 'name')} (Weapon)", color="indigo-10").props("outline").classes("text-[10px]")
                            for sa in c_armors:
                                ui.badge(f"{_attr_or_key(sa, 'name')} (Armor)", color="teal-10").props("outline").classes("text-[10px]")

    if on_reorder_containers is not None:
        wire_sortable_list(
            containers_col,
            container_el_map,
            on_reorder_containers,
            handle_class="container-drag-handle",
        )

    loose_items = [
        it for it in items
        if not _attr_or_key(it, "container_id") or _attr_or_key(it, "container_id") not in valid_cids
    ]
    if loose_items or not items or on_drag_item is not None:
        loose_open = containers_open.get("__loose__", True)
        loose_stats = summarize_container_stats(loose_items)
        with ui.expansion(
            value=loose_open,
            on_value_change=lambda e: containers_open.__setitem__("__loose__", bool(e.value)),
        ).props('dense header-class="bg-slate-900/40 rounded px-2 py-1"').classes(
            "w-full mb-1 border border-gray-800/70 rounded"
        ) as lexp:
            with lexp.add_slot("header"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon("person", size="xs").classes("text-gray-400")
                    ui.label("Ungrouped / Loose").classes(
                        "text-xs font-medium text-gray-300" if compact else "text-sm font-medium text-gray-300"
                    )
                    ui.label(f"({loose_stats})").classes(
                        "text-[11px] text-gray-500" if compact else "text-xs text-gray-500"
                    )
            with ui.column().classes("w-full px-2 py-1"):
                if on_drag_item is not None:
                    res = render_items_fn(loose_items)
                    if isinstance(res, tuple) and len(res) == 2:
                        drop_col, row_map = res
                        zones.append((drop_col, None))
                        all_item_el_map.update(row_map)
                elif not loose_items:
                    ui.label(empty_loose_label).classes("text-xs text-gray-500 italic py-1")
                else:
                    render_items_fn(loose_items)

    if on_drag_item is not None and zones:
        wire_cross_container_sortable(zones, all_item_el_map, drag_group, on_drag_item)
