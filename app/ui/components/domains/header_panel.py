"""
AI Helper Docstring
Purpose: Domain header panel component for `/domains/{domain_id}`. Renders static details (Location, Owner/Ruler, Updated-by stamp), customizable stat pills with conflict-safe inline `+/-` adjusters for counters, a collapsible Markdown summary, and Edit Header / Manage Stat Pills dialogs with HTTP 409 OCC conflict handling.
Interactions:
- `app.services.domain_service`: `update_domain_header`, `adjust_domain_stat`.
- `app.ui.domain_sync`: broadcasts header/stat mutations to other connected viewers.
- `app.ui.components.domains.conflict_dialog`: resolves concurrent header saves.
"""

from __future__ import annotations

from typing import Awaitable, Callable

from nicegui import context as nicegui_context, ui

from app.schemas.domain import (
    DOMAIN_TYPE_LABELS,
    DomainDetailOut,
    DomainStatPill,
    DomainUpdate,
)
from app.services.domain_service import (
    DomainConflictError,
    DomainServiceError,
    adjust_domain_stat,
    update_domain_header,
)
from app.services.session import service_session
from app.ui.components.domains.conflict_dialog import open_conflict_dialog
from app.ui.components.sheet.helpers import render_plain_markdown
from app.ui.domain_sync import domain_sync_hub
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success
from app.user_context import UserContext


def open_edit_header_dialog(
    *,
    detail: DomainDetailOut,
    user: UserContext,
    client_id: str,
    on_saved: Callable[[], Awaitable[None]],
) -> None:
    """Open the Edit Domain Header & Summary dialog with OCC conflict handling."""
    with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
        "w-full max-w-2xl p-5 gap-3"
    ).style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Edit Domain Details").classes("text-lg font-bold text-slate-100")
            ui.button(icon="close", on_click=dlg.close, color=None).props(
                "flat round dense"
            ).classes("text-slate-400")

        name_in = ui.input(label="Domain Name *", value=detail.name).props(
            "outlined dense dark"
        ).classes("w-full")

        with ui.row().classes("w-full gap-2 flex-wrap"):
            type_sel = ui.select(
                DOMAIN_TYPE_LABELS,
                value=detail.domain_type,
                label="Domain Type",
            ).props("outlined dense dark").classes("w-56")
            location_in = ui.input(
                label="Location / Region",
                value=detail.location,
                placeholder="e.g. Northern Coast, Neverwinter Woods",
            ).props("outlined dense dark").classes("flex-1 min-w-[180px]")

        owner_in = ui.input(
            label="Owner / Ruler / Faction",
            value=detail.owner_display,
            placeholder="e.g. The Party, Lord Rickard, The Cipher Council",
        ).props("outlined dense dark").classes("w-full")

        summary_in = ui.textarea(
            label="Overview / Lore / Notes (Markdown)",
            value=detail.summary_md,
            placeholder="Government, history, hooks, turn schedule…",
        ).props("outlined dark rows=7").classes("w-full font-mono text-sm")

        async def _submit(override_version: int | None = None) -> None:
            name = (name_in.value or "").strip()
            if not name:
                notify_error("Domain name cannot be empty.")
                return
            ver = override_version if override_version is not None else detail.version
            try:
                async with service_session() as session:
                    payload = DomainUpdate(
                        expected_version=ver,
                        name=name,
                        domain_type=type_sel.value or detail.domain_type,
                        location=location_in.value or "",
                        owner_display=owner_in.value or "",
                        summary_md=summary_in.value or "",
                    )
                    await update_domain_header(session, detail.id, payload, user)
            except DomainConflictError as conflict:
                latest = conflict.latest
                open_conflict_dialog(
                    subject_label=f"{name} (Header)",
                    message=conflict.message,
                    your_fields=[
                        ("Name", name),
                        ("Type", str(type_sel.value)),
                        ("Location", location_in.value or ""),
                        ("Owner / Ruler", owner_in.value or ""),
                    ],
                    latest_fields=[
                        ("Name", str(latest.get("name", ""))),
                        ("Type", str(latest.get("domain_type", ""))),
                        ("Location", str(latest.get("location", ""))),
                        ("Owner / Ruler", str(latest.get("owner_display", ""))),
                    ],
                    your_markdown=summary_in.value or "",
                    latest_markdown=str(latest.get("summary_md", "")),
                    latest_version=int(latest.get("version", ver + 1)),
                    latest_editor=latest.get("updated_by_username"),
                    on_reload=lambda: _reload_and_close(),
                    on_overwrite=lambda latest_ver: _submit(override_version=latest_ver),
                )
                return
            except DomainServiceError as exc:
                notify_error(exc.message)
                return

            dlg.close()
            domain_sync_hub.broadcast(
                detail.id,
                "header_updated",
                actor_username=user.username,
                exclude_client_id=client_id,
                payload={"name": name},
            )
            notify_success("Domain header updated.")
            await on_saved()

        async def _reload_and_close() -> None:
            dlg.close()
            await on_saved()

        with ui.row().classes("w-full justify-end gap-2 mt-1"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes(
                "text-slate-400"
            )
            ui.button("Save Header", icon="save", on_click=lambda: _submit(), color=None).props(
                "unelevated no-caps"
            ).classes("bg-indigo-600 text-white px-4")

    dlg.open()


def open_manage_stats_dialog(
    *,
    detail: DomainDetailOut,
    user: UserContext,
    client_id: str,
    on_saved: Callable[[], Awaitable[None]],
) -> None:
    """Open the Customize Header Stat Pills modal (add, edit, reorder, delete pills)."""
    draft_stats: list[dict] = [s.model_dump() for s in detail.header_stats]

    with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
        "w-full max-w-2xl p-5 gap-3"
    ).style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between"):
            with ui.column().classes("gap-0"):
                ui.label("Customize Header Stats").classes("text-lg font-bold text-slate-100")
                ui.label(
                    "Counter stats get quick +/- buttons on the sheet; text stats hold labels like 'Adequate' or '3%'."
                ).classes("text-xs text-slate-400")
            ui.button(icon="close", on_click=dlg.close, color=None).props(
                "flat round dense"
            ).classes("text-slate-400")

        @ui.refreshable
        def _rows() -> None:
            if not draft_stats:
                ui.label("No stat pills yet — click Add Stat below.").classes(
                    "text-xs italic text-slate-500 py-2"
                )
                return
            with ui.column().classes("w-full gap-2 max-h-[380px] overflow-y-auto pr-1"):
                for idx, item in enumerate(draft_stats):
                    with ui.row().classes(
                        "w-full items-center gap-2 p-2 rounded-lg bg-slate-900/70 "
                        "border border-slate-700/60 no-wrap"
                    ):
                        ui.input(
                            label="Label",
                            value=item.get("label", ""),
                            on_change=lambda e, i=idx: draft_stats[i].__setitem__("label", e.value),
                        ).props("outlined dense dark").classes("w-36")

                        ui.select(
                            {"counter": "Counter (+/-)", "text": "Text"},
                            value=item.get("kind", "text"),
                            label="Type",
                            on_change=lambda e, i=idx: draft_stats[i].__setitem__("kind", e.value),
                        ).props("outlined dense dark").classes("w-32")

                        ui.input(
                            label="Value",
                            value=str(item.get("value", "")),
                            on_change=lambda e, i=idx: draft_stats[i].__setitem__("value", e.value),
                        ).props("outlined dense dark").classes("flex-1 min-w-[80px]")

                        ui.input(
                            label="Unit",
                            value=item.get("unit", ""),
                            placeholder="gp, SP…",
                            on_change=lambda e, i=idx: draft_stats[i].__setitem__("unit", e.value),
                        ).props("outlined dense dark").classes("w-20")

                        def _remove(i=idx) -> None:
                            draft_stats.pop(i)
                            _rows.refresh()

                        ui.button(icon="delete", on_click=_remove, color=None).props(
                            "flat round dense size=sm"
                        ).classes("text-red-400")

        _rows()

        def _add_row() -> None:
            draft_stats.append(
                DomainStatPill(label="New Stat", value=0, kind="counter", unit="").model_dump()
            )
            _rows.refresh()

        with ui.row().classes("w-full items-center justify-between mt-1"):
            ui.button("Add Stat", icon="add", on_click=_add_row, color=None).props(
                "outline no-caps dense"
            ).classes("text-indigo-300 border-indigo-500/40 px-3")

            with ui.row().classes("gap-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props(
                    "flat no-caps"
                ).classes("text-slate-400")

                async def _save(override_version: int | None = None) -> None:
                    cleaned: list[DomainStatPill] = []
                    for item in draft_stats:
                        lbl = str(item.get("label", "")).strip()
                        if not lbl:
                            continue
                        cleaned.append(DomainStatPill.model_validate(item))
                    ver = override_version if override_version is not None else detail.version
                    try:
                        async with service_session() as session:
                            await update_domain_header(
                                session,
                                detail.id,
                                DomainUpdate(expected_version=ver, header_stats=cleaned),
                                user,
                            )
                    except DomainConflictError as conflict:
                        latest = conflict.latest
                        latest_pills = latest.get("header_stats") or []
                        open_conflict_dialog(
                            subject_label=f"{detail.name} (Header Stats)",
                            message=conflict.message,
                            your_fields=[(s.label, f"{s.value} {s.unit}".strip()) for s in cleaned],
                            latest_fields=[
                                (str(s.get("label", "")), f"{s.get('value', '')} {s.get('unit', '')}".strip())
                                for s in latest_pills
                            ],
                            your_markdown="",
                            latest_markdown="",
                            latest_version=int(latest.get("version", ver + 1)),
                            latest_editor=latest.get("updated_by_username"),
                            on_reload=lambda: _reload_and_close(),
                            on_overwrite=lambda latest_ver: _save(override_version=latest_ver),
                        )
                        return
                    except DomainServiceError as exc:
                        notify_error(exc.message)
                        return

                    dlg.close()
                    domain_sync_hub.broadcast(
                        detail.id,
                        "header_updated",
                        actor_username=user.username,
                        exclude_client_id=client_id,
                    )
                    notify_success("Header stats saved.")
                    await on_saved()

                async def _reload_and_close() -> None:
                    dlg.close()
                    await on_saved()

                ui.button("Save Stats", icon="save", on_click=lambda: _save(), color=None).props(
                    "unelevated no-caps"
                ).classes("bg-indigo-600 text-white px-4")

    dlg.open()


def render_domain_header_panel(
    *,
    detail: DomainDetailOut,
    can_edit: bool,
    user: UserContext,
    client_id: str,
    summary_expanded: dict[str, bool],
    on_mutated: Callable[[], Awaitable[None]],
) -> None:
    """Render the Domain static details strip, stat pills bar, and summary notes."""
    with ui.card().classes(
        "w-full p-4 gap-3 bg-slate-900/75 border border-slate-700/60 rounded-xl"
    ):
        # Row 1: Static metadata + edit actions
        with ui.row().classes("w-full items-start justify-between gap-3 flex-wrap"):
            with ui.row().classes("items-center gap-4 flex-wrap"):
                if detail.location:
                    with ui.row().classes("items-center gap-1.5 text-sm text-slate-300"):
                        ui.icon("place", size="xs").classes("text-indigo-400")
                        ui.label(detail.location)
                if detail.owner_display:
                    with ui.row().classes("items-center gap-1.5 text-sm text-slate-300"):
                        ui.icon("account_balance", size="xs").classes("text-amber-400")
                        ui.label(detail.owner_display)
                if not detail.location and not detail.owner_display:
                    ui.label("No location or in-world owner set yet.").classes(
                        "text-xs italic text-slate-500"
                    )

            with ui.row().classes("items-center gap-2"):
                if detail.updated_by_username:
                    ui.label(f"Last edited by {detail.updated_by_username}").classes(
                        "text-[11px] text-slate-500"
                    )
                if can_edit:
                    ui.button(
                        "Edit Details",
                        icon="edit",
                        on_click=lambda: open_edit_header_dialog(
                            detail=detail,
                            user=user,
                            client_id=client_id,
                            on_saved=on_mutated,
                        ),
                        color=None,
                    ).props("flat dense no-caps size=sm").classes("text-indigo-300")
                    ui.button(
                        "Stats",
                        icon="tune",
                        on_click=lambda: open_manage_stats_dialog(
                            detail=detail,
                            user=user,
                            client_id=client_id,
                            on_saved=on_mutated,
                        ),
                        color=None,
                    ).props("flat dense no-caps size=sm").classes("text-slate-300")

        # Row 2: Customizable stat pills bar
        if detail.header_stats:
            with ui.row().classes("w-full gap-2 flex-wrap items-stretch"):
                for stat in detail.header_stats:
                    with ui.row().classes(
                        "items-center gap-1.5 px-2.5 py-1.5 rounded-lg "
                        "bg-slate-800/80 border border-slate-700/70"
                    ):
                        with ui.column().classes("gap-0"):
                            ui.label(stat.label).classes(
                                "text-[10px] font-semibold uppercase tracking-wider text-slate-400 leading-tight"
                            )
                            val_display = (
                                f"{stat.value} {stat.unit}".strip()
                                if stat.unit
                                else str(stat.value if stat.value != "" else "—")
                            )
                            ui.label(val_display).classes(
                                "text-sm font-bold text-slate-100 leading-tight"
                            )

                        if can_edit and stat.kind == "counter":
                            async def _adj(delta: int, sid: str = stat.id) -> None:
                                try:
                                    async with service_session() as session:
                                        await adjust_domain_stat(session, detail.id, sid, delta, user)
                                    domain_sync_hub.broadcast(
                                        detail.id,
                                        "header_updated",
                                        actor_username=user.username,
                                        exclude_client_id=client_id,
                                    )
                                    await on_mutated()
                                except DomainServiceError as exc:
                                    notify_error(exc.message)

                            with ui.row().classes("items-center gap-0.5 ml-1"):
                                ui.button(
                                    icon="remove",
                                    on_click=lambda s=stat.id: _adj(-1, s),
                                    color=None,
                                ).props("flat round dense size=xs").classes(
                                    "text-slate-400 hover:text-slate-100"
                                )
                                ui.button(
                                    icon="add",
                                    on_click=lambda s=stat.id: _adj(1, s),
                                    color=None,
                                ).props("flat round dense size=xs").classes(
                                    "text-slate-400 hover:text-slate-100"
                                )

        # Row 3: Collapsible Markdown summary
        if (detail.summary_md or "").strip():
            ui.separator().classes("opacity-15")
            is_open = summary_expanded.get("open", True)

            with ui.expansion(
                "Overview & Chronicle",
                icon="menu_book",
                value=is_open,
                on_value_change=lambda e: summary_expanded.__setitem__("open", bool(e.value)),
            ).props("dense header-class='text-xs font-semibold uppercase tracking-wider text-slate-400 px-0'").classes(
                "w-full"
            ):
                render_plain_markdown(
                    detail.summary_md,
                    classes="w-full text-sm text-slate-200 pt-1",
                )
