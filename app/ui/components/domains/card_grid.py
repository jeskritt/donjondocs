"""
AI Helper Docstring
Purpose: Feature/Facility/Building card grid for `/domains/{domain_id}`. Provides search, category/status filtering, SortableJS drag-and-drop ordering, quick `Qty +/-`, live `"Editing: <username>"` indicators, sanitized Markdown bodies, and Edit/Duplicate/Delete actions.
Interactions:
- `app.services.domain_service`: `create_domain_card`, `update_domain_card`, `delete_domain_card`, `reorder_domain_cards`.
- `app.ui.components.domains.card_dialog`: opens Add/Edit card modal.
- `app.ui.components.sheet.reorder_ui`: `render_drag_handle`, `render_sort_menu`, `wire_sortable_list`.
- `app.ui.domain_sync`: reads active per-card editors and broadcasts card mutations.
"""

from __future__ import annotations

from typing import Awaitable, Callable

from nicegui import context as nicegui_context, ui

from app.schemas.domain import (
    DOMAIN_CARD_STATUS_LABELS,
    DomainCardCreate,
    DomainCardOut,
    DomainCardUpdate,
    DomainDetailOut,
)
from app.services.domain_service import (
    DomainConflictError,
    DomainServiceError,
    create_domain_card,
    delete_domain_card,
    reorder_domain_cards,
    update_domain_card,
)
from app.services.session import service_session
from app.ui.components.domains.card_dialog import open_card_dialog
from app.ui.components.sheet.helpers import render_plain_markdown
from app.ui.components.sheet.reorder_ui import (
    render_drag_handle,
    render_sort_menu,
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
    """Render the card filter toolbar and sortable card list/grid."""
    all_cards = detail.cards
    categories = sorted({c.category for c in all_cards if c.category})
    editors_map = domain_sync_hub.get_card_editors(detail.id, exclude_client_id=client_id)

    # Filter toolbar
    with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
        with ui.row().classes("items-center gap-2 flex-wrap flex-1"):
            ui.input(
                placeholder="Search features, buildings, notes…",
                value=filters.get("q", ""),
                on_change=lambda e: (filters.__setitem__("q", e.value or ""), on_filter_changed()),
            ).props("outlined dense dark clearable").classes("w-60")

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
            ).props("outlined dense dark").classes("w-44")

            status_options = {"": "All Statuses", **DOMAIN_CARD_STATUS_LABELS}
            ui.select(
                status_options,
                value=filters.get("status", ""),
                on_change=lambda e: (
                    filters.__setitem__("status", e.value or ""),
                    on_filter_changed(),
                ),
            ).props("outlined dense dark").classes("w-44")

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
                    "Add Card",
                    icon="add",
                    on_click=lambda: open_card_dialog(
                        domain_id=detail.id,
                        domain_type=detail.domain_type,
                        user=user,
                        client_id=client_id,
                        existing=None,
                        on_saved=on_mutated,
                    ),
                    color=None,
                ).props("unelevated no-caps dense").classes(
                    "bg-indigo-600 text-white px-3 py-1"
                )

    # Apply active filters
    q = (filters.get("q") or "").strip().lower()
    cat_f = filters.get("category") or ""
    status_f = filters.get("status") or ""

    visible_cards = [
        c
        for c in all_cards
        if (not cat_f or c.category == cat_f)
        and (not status_f or c.status == status_f)
        and (
            not q
            or q in c.title.lower()
            or q in c.category.lower()
            or q in c.level.lower()
            or q in c.cost.lower()
            or q in c.body_md.lower()
        )
    ]

    if not all_cards:
        with ui.card().classes(
            "w-full p-8 items-center justify-center bg-slate-900/50 "
            "border border-dashed border-slate-700 rounded-xl gap-2"
        ):
            ui.icon("dashboard_customize", size="lg").classes("text-slate-500")
            ui.label("No feature or building cards yet.").classes("text-slate-300 font-medium")
            if can_edit:
                ui.label(
                    "Click 'Add Card' above to add a Bastion facility, A5e upgrade, Organic Towns building, or custom note."
                ).classes("text-xs text-slate-500")
        return

    if not visible_cards:
        ui.label("No cards match the current filters.").classes(
            "text-sm italic text-slate-400 py-4"
        )
        return

    # Drag-to-reorder enabled when unfiltered and editable
    allow_drag = can_edit and not q and not cat_f and not status_f
    card_id_by_el_id: dict[int, str] = {}

    with ui.element("div").classes(
        "w-full grid grid-cols-1 lg:grid-cols-2 gap-3"
    ) as grid_el:
        for card in visible_cards:
            active_editors = editors_map.get(card.id, [])
            card_el = _render_single_card(
                card=card,
                detail=detail,
                can_edit=can_edit,
                allow_drag=allow_drag,
                active_editors=active_editors,
                user=user,
                client_id=client_id,
                on_mutated=on_mutated,
            )
            card_id_by_el_id[card_el.id] = card.id

    if allow_drag and len(card_id_by_el_id) >= 2:
        async def _on_reorder(new_order: list[str]) -> None:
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
            _on_reorder,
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
    """Render one Domain feature/building card."""
    border_cls = (
        "border-amber-500/60" if active_editors else "border-slate-700/70 hover:border-indigo-500/40"
    )
    with ui.card().classes(
        f"w-full p-4 gap-2.5 bg-slate-900/80 border {border_cls} rounded-xl transition-colors"
    ) as card_el:
        # Card header row
        with ui.row().classes("w-full items-start justify-between gap-2 no-wrap"):
            with ui.row().classes("items-center gap-2 flex-wrap flex-1 min-w-0"):
                if allow_drag:
                    render_drag_handle(
                        handle_class="domain-card-drag-handle",
                        tooltip="Drag to reorder cards",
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
                            async def _dup(c: DomainCardOut = card) -> None:
                                try:
                                    async with service_session() as session:
                                        await create_domain_card(
                                            session,
                                            detail.id,
                                            DomainCardCreate(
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
