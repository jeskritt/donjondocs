"""
AI Helper Docstring
Purpose: Grouped, collapsible Feature/Building/Follower/Warfare Unit card section for `/domains/{domain_id}`. Supports preset & custom Card Groups (`domain_card_groups`), cross-group SortableJS drag-and-drop (`wire_cross_container_sortable`), search/group/category/status filtering, quick `Qty +/-`, live `"Editing: <username>"` presence indicators, sanitized Markdown bodies, and Edit/Duplicate/Delete actions.
Interactions:
- `app.services.domain_service`: card & group CRUD, `reorder_domain_cards`, `move_domain_card`, `reorder_domain_groups`.
- `app.ui.components.domains.card_dialog`: opens Add/Edit card modal (pre-selecting target group).
- `app.ui.components.sheet.reorder_ui`: `render_drag_handle`, `render_sort_menu`, `wire_sortable_list`, `wire_cross_container_sortable`.
- `app.ui.domain_sync`: reads active per-card editors and broadcasts card/group mutations.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from nicegui import context as nicegui_context, ui

from app.schemas.domain import (
    DOMAIN_CARD_GROUP_PRESETS,
    DOMAIN_CARD_STATUS_LABELS,
    DomainCardCreate,
    DomainCardGroupCreate,
    DomainCardGroupOut,
    DomainCardGroupUpdate,
    DomainCardOut,
    DomainCardUpdate,
    DomainDetailOut,
)
from app.services.domain_service import (
    DomainConflictError,
    DomainServiceError,
    create_domain_card,
    create_domain_group,
    delete_domain_card,
    delete_domain_group,
    move_domain_card,
    reorder_domain_cards,
    reorder_domain_groups,
    update_domain_card,
    update_domain_group,
)
from app.services.session import service_session
from app.ui.async_helpers import single_flight
from app.ui.components.domains.card_dialog import open_card_dialog
from app.ui.components.sheet.helpers import render_plain_markdown
from app.ui.components.sheet.reorder_ui import (
    render_drag_handle,
    render_sort_menu,
    wire_cross_container_sortable,
    wire_sortable_list,
)
from app.ui.domain_sync import domain_sync_hub
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success
from app.user_context import UserContext


_STATUS_BADGE_CLASSES: dict[str, str] = {
    "active": "bg-emerald-900/60 text-emerald-300 border-emerald-700/50",
    "building": "bg-amber-900/60 text-amber-300 border-amber-700/50",
    "planned": "bg-sky-900/60 text-sky-300 border-sky-700/50",
    "inactive": "bg-slate-800 text-slate-400 border-slate-700/60",
}

_GROUP_ICON_OPTIONS: dict[str, str] = {
    "folder": "Folder",
    "fort": "Fort / Stronghold",
    "location_city": "Buildings / Town",
    "apartment": "Facilities",
    "upgrade": "Upgrades",
    "groups": "Followers / Retainers",
    "military_tech": "Units (Warfare)",
    "workspace_premium": "Officers / Titles",
    "bolt": "Domain Powers",
    "handshake": "Factions / Intrigue",
    "shield": "Defenses / Garrison",
    "auto_awesome": "Special / Magic",
    "menu_book": "Notes / Events",
}


def open_group_dialog(
    *,
    domain_id: str,
    user: UserContext,
    client_id: str,
    existing: DomainCardGroupOut | None = None,
    on_saved: Callable[[], Awaitable[None]],
) -> None:
    """Open the Create or Rename Card Group dialog with one-click preset chips."""
    is_edit = existing is not None

    with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
        "w-full max-w-md p-5 gap-3"
    ).style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Rename Card Group" if is_edit else "New Card Group").classes(
                "text-lg font-bold text-slate-100"
            )
            ui.button(icon="close", on_click=dlg.close, color=None).props(
                "flat round dense"
            ).classes("text-slate-400")

        name_in = ui.input(
            label="Group Name *",
            value=existing.name if existing else "",
            placeholder="e.g. Buildings, Upgrades, Followers, Units (Warfare)…",
        ).props("outlined dense dark").classes("w-full")

        icon_sel = ui.select(
            _GROUP_ICON_OPTIONS,
            value=existing.icon if (existing and existing.icon in _GROUP_ICON_OPTIONS) else "folder",
            label="Icon",
        ).props("outlined dense dark").classes("w-full")

        if not is_edit:
            ui.label("Quick Presets").classes(
                "text-[11px] font-semibold uppercase tracking-wider text-slate-400 mt-1"
            )
            with ui.row().classes("w-full gap-1.5 flex-wrap"):
                for preset_name, preset_icon in DOMAIN_CARD_GROUP_PRESETS:
                    def _pick(pn=preset_name, pi=preset_icon) -> None:
                        name_in.set_value(pn)
                        if pi in _GROUP_ICON_OPTIONS:
                            icon_sel.set_value(pi)

                    ui.button(preset_name, icon=preset_icon, on_click=_pick, color=None).props(
                        "outline dense no-caps size=sm"
                    ).classes("text-slate-300 border-slate-700 text-xs px-2")

        @single_flight
        async def _submit() -> None:
            name = (name_in.value or "").strip()
            if not name:
                notify_error("Please enter a group name.")
                return
            icon = icon_sel.value or "folder"
            try:
                async with service_session() as session:
                    if is_edit and existing is not None:
                        await update_domain_group(
                            session,
                            domain_id,
                            existing.id,
                            DomainCardGroupUpdate(name=name, icon=icon),
                            user,
                        )
                    else:
                        await create_domain_group(
                            session,
                            domain_id,
                            DomainCardGroupCreate(name=name, icon=icon),
                            user,
                        )
            except DomainServiceError as exc:
                notify_error(exc.message)
                return

            dlg.close()
            domain_sync_hub.broadcast(
                domain_id,
                "group_updated" if is_edit else "group_created",
                actor_username=user.username,
                exclude_client_id=client_id,
                payload={"name": name},
            )
            notify_success(f"{'Renamed' if is_edit else 'Created'} group '{name}'.")
            await on_saved()

        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes(
                "text-slate-400"
            )
            ui.button(
                "Save" if is_edit else "Create Group",
                icon="save" if is_edit else "create_new_folder",
                on_click=_submit,
                color=None,
            ).props("unelevated no-caps").classes("bg-indigo-600 text-white px-4")

    dlg.open()


def _confirm_delete_group(
    *,
    domain_id: str,
    group: DomainCardGroupOut,
    card_count: int,
    user: UserContext,
    client_id: str,
    on_deleted: Callable[[], Awaitable[None]],
) -> None:
    with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
        "w-full max-w-sm p-5 gap-3"
    ).style(DIALOG_CARD_STYLE):
        ui.label(f"Delete group '{group.name}'?").classes("text-base font-bold text-slate-100")
        msg = (
            f"Its {card_count} {'card' if card_count == 1 else 'cards'} will be kept and moved to Ungrouped."
            if card_count
            else "This empty group will be removed."
        )
        ui.label(msg).classes("text-xs text-slate-400")
        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes(
                "text-slate-400"
            )

            async def _do_delete() -> None:
                try:
                    async with service_session() as session:
                        await delete_domain_group(session, domain_id, group.id, user)
                    dlg.close()
                    domain_sync_hub.broadcast(
                        domain_id,
                        "group_deleted",
                        actor_username=user.username,
                        exclude_client_id=client_id,
                    )
                    notify_success(f"Deleted group '{group.name}'.")
                    await on_deleted()
                except DomainServiceError as exc:
                    notify_error(exc.message)

            ui.button("Delete Group", icon="delete", on_click=_do_delete, color=None).props(
                "unelevated no-caps"
            ).classes("bg-red-600 text-white")

    dlg.open()


def render_domain_cards_section(
    *,
    detail: DomainDetailOut,
    can_edit: bool,
    user: UserContext,
    client_id: str,
    filters: dict,
    on_mutated: Callable[[], Awaitable[None]],
    on_filter_changed: Callable[[], None],
) -> None:
    """Render the card filter toolbar, collapsible Card Groups, and cross-group drag-and-drop."""
    all_groups = detail.groups
    all_cards = detail.cards
    categories = sorted({c.category for c in all_cards if c.category})
    editors_map = domain_sync_hub.get_card_editors(detail.id, exclude_client_id=client_id)
    collapsed_groups: set[str] = filters.setdefault("collapsed_groups", set())

    # Filter toolbar
    with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
        with ui.row().classes("items-center gap-2 flex-wrap flex-1"):
            ui.input(
                placeholder="Search features, buildings, units…",
                value=filters.get("q", ""),
                on_change=lambda e: (filters.__setitem__("q", e.value or ""), on_filter_changed()),
            ).props("outlined dense dark clearable").classes("w-56")

            if all_groups:
                grp_options: dict[str, str] = {"": "All Groups"}
                for g in all_groups:
                    grp_options[g.id] = g.name
                grp_options["__ungrouped__"] = "Ungrouped"
                cur_grp = filters.get("group", "")
                if cur_grp not in grp_options:
                    cur_grp = ""
                    filters["group"] = ""
                ui.select(
                    grp_options,
                    value=cur_grp,
                    on_change=lambda e: (
                        filters.__setitem__("group", e.value or ""),
                        on_filter_changed(),
                    ),
                ).props("outlined dense dark").classes("w-44")

            cat_options = {"": "All Categories", **{cat: cat for cat in categories}}
            cur_cat = filters.get("category", "")
            if cur_cat not in cat_options:
                cur_cat = ""
                filters["category"] = ""
            ui.select(
                cat_options,
                value=cur_cat,
                on_change=lambda e: (
                    filters.__setitem__("category", e.value or ""),
                    on_filter_changed(),
                ),
            ).props("outlined dense dark").classes("w-40")

            status_options = {"": "All Statuses", **DOMAIN_CARD_STATUS_LABELS}
            ui.select(
                status_options,
                value=filters.get("status", ""),
                on_change=lambda e: (
                    filters.__setitem__("status", e.value or ""),
                    on_filter_changed(),
                ),
            ).props("outlined dense dark").classes("w-40")

        with ui.row().classes("items-center gap-2"):
            if can_edit and len(all_cards) >= 2:
                async def _apply_preset(key: str) -> None:
                    if key == "title":
                        ordered = sorted(all_cards, key=lambda c: c.title.lower())
                    elif key == "category":
                        ordered = sorted(
                            all_cards, key=lambda c: (c.category.lower() or "zzz", c.title.lower())
                        )
                    elif key == "level":
                        ordered = sorted(
                            all_cards, key=lambda c: (c.level.lower() or "zzz", c.title.lower())
                        )
                    else:
                        return
                    try:
                        async with service_session() as session:
                            await reorder_domain_cards(
                                session, detail.id, [c.id for c in ordered], user
                            )
                        domain_sync_hub.broadcast(
                            detail.id,
                            "cards_reordered",
                            actor_username=user.username,
                            exclude_client_id=client_id,
                        )
                        await on_mutated()
                    except DomainServiceError as exc:
                        notify_error(exc.message)

                render_sort_menu(
                    [
                        ("Sort by Name (A–Z)", lambda: _apply_preset("title")),
                        ("Sort by Category", lambda: _apply_preset("category")),
                        ("Sort by Level", lambda: _apply_preset("level")),
                    ],
                    tooltip="Persist card sort order",
                )

            if can_edit:
                ui.button(
                    "New Group",
                    icon="create_new_folder",
                    on_click=lambda: open_group_dialog(
                        domain_id=detail.id,
                        user=user,
                        client_id=client_id,
                        existing=None,
                        on_saved=on_mutated,
                    ),
                    color=None,
                ).props("outline no-caps dense").classes(
                    "text-slate-200 border-slate-600 px-3 py-1"
                )
                ui.button(
                    "Add Card",
                    icon="add",
                    on_click=lambda: open_card_dialog(
                        domain_id=detail.id,
                        domain_type=detail.domain_type,
                        groups=all_groups,
                        user=user,
                        client_id=client_id,
                        existing=None,
                        default_group_id=(all_groups[0].id if len(all_groups) == 1 else None),
                        on_saved=on_mutated,
                    ),
                    color=None,
                ).props("unelevated no-caps dense").classes(
                    "bg-indigo-600 text-white px-3 py-1"
                )

    # Filter cards
    q = (filters.get("q") or "").strip().lower()
    grp_f = filters.get("group") or ""
    cat_f = filters.get("category") or ""
    status_f = filters.get("status") or ""
    is_filtered = bool(q or grp_f or cat_f or status_f)

    def _matches(c: DomainCardOut) -> bool:
        if grp_f == "__ungrouped__" and c.group_id is not None:
            return False
        if grp_f and grp_f != "__ungrouped__" and c.group_id != grp_f:
            return False
        if cat_f and c.category != cat_f:
            return False
        if status_f and c.status != status_f:
            return False
        if q and not (
            q in c.title.lower()
            or q in c.category.lower()
            or q in c.level.lower()
            or q in c.cost.lower()
            or q in c.body_md.lower()
        ):
            return False
        return True

    visible_cards = [c for c in all_cards if _matches(c)]
    allow_drag = can_edit and not is_filtered

    # Empty state when neither groups nor cards exist
    if not all_groups and not all_cards:
        with ui.card().classes(
            "w-full p-8 items-center justify-center bg-slate-900/50 "
            "border border-dashed border-slate-700 rounded-xl gap-2"
        ):
            ui.icon("dashboard_customize", size="lg").classes("text-slate-500")
            ui.label("No card groups or cards yet.").classes("text-slate-300 font-medium")
            if can_edit:
                ui.label(
                    "Click 'New Group' (e.g. Buildings, Upgrades, Followers, Units) or 'Add Card' to get started."
                ).classes("text-xs text-slate-500")
        return

    # Flat layout if domain has NO card groups at all
    if not all_groups:
        if not visible_cards:
            ui.label("No cards match the current filters.").classes(
                "text-sm italic text-slate-400 py-4"
            )
            return
        card_id_by_el_id: dict[int, str] = {}
        with ui.element("div").classes(
            "w-full grid grid-cols-1 lg:grid-cols-2 gap-3"
        ) as grid_el:
            for card in visible_cards:
                card_el = _render_single_card(
                    card=card,
                    detail=detail,
                    can_edit=can_edit,
                    allow_drag=allow_drag,
                    active_editors=editors_map.get(card.id, []),
                    user=user,
                    client_id=client_id,
                    on_mutated=on_mutated,
                )
                card_id_by_el_id[card_el.id] = card.id
        if allow_drag and len(card_id_by_el_id) >= 2:
            async def _on_flat_reorder(new_order: list[str]) -> None:
                try:
                    async with service_session() as session:
                        await reorder_domain_cards(session, detail.id, new_order, user)
                    domain_sync_hub.broadcast(
                        detail.id,
                        "cards_reordered",
                        actor_username=user.username,
                        exclude_client_id=client_id,
                    )
                    await on_mutated()
                except DomainServiceError as exc:
                    notify_error(exc.message)

            wire_sortable_list(
                grid_el,
                card_id_by_el_id,
                _on_flat_reorder,
                handle_class="domain-card-drag-handle",
            )
        return

    # Grouped collapsible layout (with cross-group drag-and-drop!)
    cards_by_group: dict[str | None, list[DomainCardOut]] = {g.id: [] for g in all_groups}
    cards_by_group[None] = []
    for c in visible_cards:
        bucket = c.group_id if c.group_id in cards_by_group else None
        cards_by_group[bucket].append(c)

    if is_filtered and not visible_cards:
        ui.label("No cards match the current filters.").classes(
            "text-sm italic text-slate-400 py-4"
        )
        return

    zones: list[tuple[Any, str | None]] = []
    card_id_by_el_id_grouped: dict[int, str] = {}

    async def _move_group(group_index: int, delta: int) -> None:
        target_idx = group_index + delta
        if target_idx < 0 or target_idx >= len(all_groups):
            return
        ids = [g.id for g in all_groups]
        ids[group_index], ids[target_idx] = ids[target_idx], ids[group_index]
        try:
            async with service_session() as session:
                await reorder_domain_groups(session, detail.id, ids, user)
            domain_sync_hub.broadcast(
                detail.id,
                "groups_reordered",
                actor_username=user.username,
                exclude_client_id=client_id,
            )
            await on_mutated()
        except DomainServiceError as exc:
            notify_error(exc.message)

    with ui.column().classes("w-full gap-3"):
        for g_idx, group in enumerate(all_groups):
            grp_cards = cards_by_group.get(group.id, [])
            if is_filtered and grp_f != group.id and not grp_cards:
                continue
            is_collapsed = group.id in collapsed_groups and not is_filtered

            with ui.card().classes(
                "w-full p-3 gap-3 bg-slate-900/55 border border-slate-700/60 rounded-xl"
            ):
                # Group header bar
                with ui.row().classes("w-full items-center justify-between gap-2 no-wrap"):
                    def _toggle_group(gid: str = group.id) -> None:
                        if gid in collapsed_groups:
                            collapsed_groups.discard(gid)
                        else:
                            collapsed_groups.add(gid)
                        on_filter_changed()

                    with ui.row().classes(
                        "items-center gap-2 cursor-pointer flex-1 min-w-0 select-none"
                    ).on("click", _toggle_group):
                        ui.icon(
                            "chevron_right" if is_collapsed else "expand_more", size="sm"
                        ).classes("text-slate-400")
                        ui.icon(group.icon or "folder", size="sm").classes("text-indigo-400")
                        ui.label(group.name).classes("text-base font-bold text-slate-100 truncate")
                        ui.label(str(len(grp_cards))).classes(
                            "px-2 py-0.5 rounded-full text-[11px] font-mono "
                            "bg-slate-800 text-slate-300 border border-slate-700"
                        )

                    if can_edit:
                        with ui.row().classes("items-center gap-1 shrink-0"):
                            ui.button(
                                "Add",
                                icon="add",
                                on_click=lambda g=group: open_card_dialog(
                                    domain_id=detail.id,
                                    domain_type=detail.domain_type,
                                    groups=all_groups,
                                    user=user,
                                    client_id=client_id,
                                    existing=None,
                                    default_group_id=g.id,
                                    on_saved=on_mutated,
                                ),
                                color=None,
                            ).props("flat dense no-caps size=sm").classes(
                                "text-indigo-300 px-2"
                            ).tooltip(f"Add card to {group.name}")

                            with ui.button(icon="more_vert", color=None).props(
                                "flat round dense size=sm"
                            ).classes("text-slate-400"):
                                with ui.menu().classes(
                                    "bg-slate-900 border border-slate-700 text-white"
                                ):
                                    ui.menu_item(
                                        "Rename / Icon",
                                        on_click=lambda g=group: open_group_dialog(
                                            domain_id=detail.id,
                                            user=user,
                                            client_id=client_id,
                                            existing=g,
                                            on_saved=on_mutated,
                                        ),
                                    ).props("dense")
                                    if g_idx > 0:
                                        ui.menu_item(
                                            "Move Group Up",
                                            on_click=lambda idx=g_idx: _move_group(idx, -1),
                                        ).props("dense")
                                    if g_idx < len(all_groups) - 1:
                                        ui.menu_item(
                                            "Move Group Down",
                                            on_click=lambda idx=g_idx: _move_group(idx, 1),
                                        ).props("dense")
                                    ui.separator().classes("opacity-20")
                                    total_in_group = sum(
                                        1 for c in all_cards if c.group_id == group.id
                                    )
                                    ui.menu_item(
                                        "Delete Group",
                                        on_click=lambda g=group, cnt=total_in_group: _confirm_delete_group(
                                            domain_id=detail.id,
                                            group=g,
                                            card_count=cnt,
                                            user=user,
                                            client_id=client_id,
                                            on_deleted=on_mutated,
                                        ),
                                    ).props("dense").classes("text-red-400")

                if not is_collapsed:
                    with ui.element("div").classes(
                        "w-full grid grid-cols-1 lg:grid-cols-2 gap-3 min-h-[40px]"
                    ) as grp_grid:
                        if not grp_cards:
                            ui.label(
                                "Drag cards here or click '+ Add' to add one."
                                if can_edit
                                else "No cards in this group yet."
                            ).classes("text-xs italic text-slate-500 py-2 px-1 col-span-full")
                        for card in grp_cards:
                            card_el = _render_single_card(
                                card=card,
                                detail=detail,
                                can_edit=can_edit,
                                allow_drag=allow_drag,
                                active_editors=editors_map.get(card.id, []),
                                user=user,
                                client_id=client_id,
                                on_mutated=on_mutated,
                            )
                            card_id_by_el_id_grouped[card_el.id] = card.id
                    zones.append((grp_grid, group.id))

        # Ungrouped section (shown if there are ungrouped cards or explicitly filtered)
        ungrouped = cards_by_group.get(None, [])
        if ungrouped or grp_f == "__ungrouped__":
            with ui.card().classes(
                "w-full p-3 gap-3 bg-slate-900/40 border border-dashed border-slate-700/60 rounded-xl"
            ):
                with ui.row().classes("w-full items-center justify-between gap-2"):
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("inbox", size="sm").classes("text-slate-400")
                        ui.label("Ungrouped").classes("text-base font-bold text-slate-300")
                        ui.label(str(len(ungrouped))).classes(
                            "px-2 py-0.5 rounded-full text-[11px] font-mono "
                            "bg-slate-800 text-slate-400 border border-slate-700"
                        )
                with ui.element("div").classes(
                    "w-full grid grid-cols-1 lg:grid-cols-2 gap-3 min-h-[40px]"
                ) as ung_grid:
                    for card in ungrouped:
                        card_el = _render_single_card(
                            card=card,
                            detail=detail,
                            can_edit=can_edit,
                            allow_drag=allow_drag,
                            active_editors=editors_map.get(card.id, []),
                            user=user,
                            client_id=client_id,
                            on_mutated=on_mutated,
                        )
                        card_id_by_el_id_grouped[card_el.id] = card.id
                zones.append((ung_grid, None))

    if allow_drag and zones and card_id_by_el_id_grouped:
        async def _on_cross_move(
            moved_card_id: str,
            target_group_id: str | None,
            new_target_order: list[str],
        ) -> None:
            try:
                async with service_session() as session:
                    await move_domain_card(
                        session,
                        detail.id,
                        moved_card_id,
                        target_group_id,
                        new_target_order,
                        user,
                    )
                domain_sync_hub.broadcast(
                    detail.id,
                    "cards_reordered",
                    actor_username=user.username,
                    exclude_client_id=client_id,
                )
                await on_mutated()
            except DomainServiceError as exc:
                notify_error(exc.message)

        wire_cross_container_sortable(
            zones,
            card_id_by_el_id_grouped,
            group_name=f"domain-cards-{detail.id}",
            on_move=_on_cross_move,
            handle_class="domain-card-drag-handle",
        )


def _render_single_card(
    *,
    card: DomainCardOut,
    detail: DomainDetailOut,
    can_edit: bool,
    allow_drag: bool,
    active_editors: list[str],
    user: UserContext,
    client_id: str,
    on_mutated: Callable[[], Awaitable[None]],
):
    """Render one Domain feature/building/follower/unit card."""
    border_cls = (
        "border-amber-500/60" if active_editors else "border-slate-700/70 hover:border-indigo-500/40"
    )
    with ui.card().classes(
        f"w-full p-4 gap-2.5 bg-slate-900/85 border {border_cls} rounded-xl transition-colors"
    ) as card_el:
        # Card header row
        with ui.row().classes("w-full items-start justify-between gap-2 no-wrap"):
            with ui.row().classes("items-center gap-2 flex-wrap flex-1 min-w-0"):
                if allow_drag:
                    render_drag_handle(
                        handle_class="domain-card-drag-handle",
                        tooltip="Drag to reorder or move between groups",
                    )
                ui.label(card.title).classes(
                    "text-base font-bold text-slate-100 leading-snug"
                )
                if card.quantity != 1:
                    ui.label(f"×{card.quantity}").classes(
                        "px-1.5 py-0.5 rounded text-xs font-mono font-semibold "
                        "bg-indigo-900/70 text-indigo-200 border border-indigo-600/50"
                    )
                if active_editors:
                    names = ", ".join(active_editors)
                    ui.label(f"Editing: {names}").classes(
                        "px-2 py-0.5 rounded-full text-[11px] font-medium "
                        "bg-amber-900/70 text-amber-200 border border-amber-500/50"
                    )

            if can_edit:
                with ui.row().classes("items-center gap-0.5 shrink-0"):
                    async def _bump_qty(delta: int, c: DomainCardOut = card) -> None:
                        new_qty = max(0, c.quantity + delta)
                        if new_qty == c.quantity:
                            return
                        try:
                            async with service_session() as session:
                                await update_domain_card(
                                    session,
                                    detail.id,
                                    c.id,
                                    DomainCardUpdate(
                                        expected_version=c.version, quantity=new_qty
                                    ),
                                    user,
                                )
                            domain_sync_hub.broadcast(
                                detail.id,
                                "card_updated",
                                actor_username=user.username,
                                exclude_client_id=client_id,
                                payload={"title": c.title},
                            )
                            await on_mutated()
                        except DomainConflictError:
                            notify_error("Card changed by another user — refreshing.")
                            await on_mutated()
                        except DomainServiceError as exc:
                            notify_error(exc.message)

                    ui.button(
                        icon="remove",
                        on_click=lambda c=card: _bump_qty(-1, c),
                        color=None,
                    ).props("flat round dense size=xs").classes("text-slate-400").tooltip(
                        "Decrease quantity"
                    )
                    ui.button(
                        icon="add",
                        on_click=lambda c=card: _bump_qty(1, c),
                        color=None,
                    ).props("flat round dense size=xs").classes("text-slate-400").tooltip(
                        "Increase quantity"
                    )

                    ui.button(
                        icon="edit",
                        on_click=lambda c=card: open_card_dialog(
                            domain_id=detail.id,
                            domain_type=detail.domain_type,
                            groups=detail.groups,
                            user=user,
                            client_id=client_id,
                            existing=c,
                            on_saved=on_mutated,
                        ),
                        color=None,
                    ).props("flat round dense size=sm").classes("text-indigo-300").tooltip(
                        "Edit card"
                    )

                    with ui.button(icon="more_vert", color=None).props(
                        "flat round dense size=sm"
                    ).classes("text-slate-400"):
                        with ui.menu().classes("bg-slate-900 border border-slate-700 text-white"):
                            @single_flight
                            async def _dup(c: DomainCardOut = card) -> None:
                                try:
                                    async with service_session() as session:
                                        await create_domain_card(
                                            session,
                                            detail.id,
                                            DomainCardCreate(
                                                group_id=c.group_id,
                                                title=f"{c.title} (Copy)"[:140],
                                                category=c.category,
                                                level=c.level,
                                                cost=c.cost,
                                                upkeep=c.upkeep,
                                                quantity=c.quantity,
                                                status=c.status,
                                                body_md=c.body_md,
                                            ),
                                            user,
                                        )
                                    domain_sync_hub.broadcast(
                                        detail.id,
                                        "card_created",
                                        actor_username=user.username,
                                        exclude_client_id=client_id,
                                    )
                                    notify_success(f"Duplicated '{c.title}'.")
                                    await on_mutated()
                                except DomainServiceError as exc:
                                    notify_error(exc.message)

                            ui.menu_item("Duplicate", on_click=_dup).props("dense")
                            ui.menu_item(
                                "Delete",
                                on_click=lambda c=card: _confirm_delete_card(
                                    detail_id=detail.id,
                                    card=c,
                                    user=user,
                                    client_id=client_id,
                                    on_deleted=on_mutated,
                                ),
                            ).props("dense").classes("text-red-400")

        # Structured metadata chips (Category, Level, Cost, Upkeep, Status)
        with ui.row().classes("w-full items-center gap-1.5 flex-wrap"):
            if card.category:
                ui.label(card.category).classes(
                    "px-2 py-0.5 rounded text-[11px] font-medium "
                    "bg-slate-800 text-slate-200 border border-slate-700"
                )
            if card.level:
                ui.label(card.level).classes(
                    "px-2 py-0.5 rounded text-[11px] font-medium "
                    "bg-purple-950/70 text-purple-200 border border-purple-700/50"
                )
            if card.cost:
                ui.label(f"Cost: {card.cost}").classes(
                    "px-2 py-0.5 rounded text-[11px] font-medium "
                    "bg-amber-950/60 text-amber-200 border border-amber-700/40"
                )
            if card.upkeep:
                ui.label(f"Upkeep: {card.upkeep}").classes(
                    "px-2 py-0.5 rounded text-[11px] font-medium "
                    "bg-slate-800/90 text-slate-300 border border-slate-700/60"
                )
            status_cls = _STATUS_BADGE_CLASSES.get(card.status, _STATUS_BADGE_CLASSES["active"])
            ui.label(DOMAIN_CARD_STATUS_LABELS.get(card.status, card.status)).classes(
                f"px-2 py-0.5 rounded text-[11px] font-medium border {status_cls}"
            )

        # Markdown body (sanitized server-side via nh3)
        if (card.body_md or "").strip():
            ui.separator().classes("opacity-15")
            render_plain_markdown(
                card.body_md,
                classes="w-full text-sm text-slate-200 leading-relaxed",
            )

        # Subtle footer attribution
        if card.updated_by_username:
            ui.label(f"v{card.version} · updated by {card.updated_by_username}").classes(
                "text-[10px] text-slate-500 mt-auto self-end"
            )

    return card_el


def _confirm_delete_card(
    *,
    detail_id: str,
    card: DomainCardOut,
    user: UserContext,
    client_id: str,
    on_deleted: Callable[[], Awaitable[None]],
) -> None:
    with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
        "w-full max-w-sm p-5 gap-3"
    ).style(DIALOG_CARD_STYLE):
        ui.label(f"Delete '{card.title}'?").classes("text-base font-bold text-slate-100")
        ui.label("This removes the card from the domain for all collaborators.").classes(
            "text-xs text-slate-400"
        )
        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes(
                "text-slate-400"
            )

            async def _do_delete() -> None:
                try:
                    async with service_session() as session:
                        await delete_domain_card(session, detail_id, card.id, user)
                    dlg.close()
                    domain_sync_hub.broadcast(
                        detail_id,
                        "card_deleted",
                        actor_username=user.username,
                        exclude_client_id=client_id,
                        payload={"title": card.title},
                    )
                    notify_success(f"Deleted '{card.title}'.")
                    await on_deleted()
                except DomainServiceError as exc:
                    notify_error(exc.message)

            ui.button("Delete", icon="delete", on_click=_do_delete, color=None).props(
                "unelevated no-caps"
            ).classes("bg-red-600 text-white")

    dlg.open()
