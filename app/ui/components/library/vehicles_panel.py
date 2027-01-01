"""Vehicles, Starships, Drones, Robots & Mounts browser panel for `/library`."""

from __future__ import annotations

from typing import Callable

from nicegui import ui

from app.rule_systems import SheetStyle, short_label_for_style
from app.schemas.creature import CreatureCreate
from app.services._errors import CreatureServiceError
from app.services.creature_parser import parse_stat_block
from app.services.creature_service import create_creature
from app.services.library_browser_service import (
    ALL_5E_KEY,
    SystemVehicleEntry,
    filter_vehicles,
    list_system_vehicles,
)
from app.services.session import service_session
from app.ui.async_helpers import single_flight
from app.ui.components.library._helpers import (
    PAGE_SIZE,
    book_options_for,
    copy_text_button,
    sub_system_options_for,
)
from app.ui.components.sheet.helpers import render_markdown
from app.ui.theme import notify_error, notify_success
from app.user_context import UserContext


def build_vehicles_panel(user: UserContext, system_key: str) -> Callable[[], None]:
    """Mount the Vehicles / Starships / Drones / Mounts tab panel."""
    state: dict = {
        "entries": [],
        "loaded": False,
        "loading": False,
        "search": "",
        "sub_system": "__all__",
        "book": "__all__",
        "category": "__all__",
        "stat_block_only": False,
        "phb_style": system_key != SheetStyle.SHADOWRUN_ANARCHY_2.value,
        "limit": PAGE_SIZE,
        "expanded": set(),
    }

    async def _ensure_loaded() -> None:
        if state["loaded"] or state["loading"]:
            return
        state["loading"] = True
        _results.refresh()
        async with service_session() as session:
            entries = await list_system_vehicles(session, system_key, user)
        state["entries"] = entries
        state["loaded"] = True
        state["loading"] = False
        _filters.refresh()
        _results.refresh()

    @single_flight
    async def _clone_vehicle_to_catalog(entry: SystemVehicleEntry) -> None:
        body = entry.stat_block_md or entry.description or entry.summary
        parsed = parse_stat_block(body)
        async with service_session() as session:
            try:
                rec = await create_creature(
                    session,
                    user,
                    CreatureCreate(
                        name=entry.name,
                        body_md=body,
                        creature_type=parsed.get("creature_type") or entry.category or "Vehicle",
                        size=parsed.get("size") or "",
                        challenge_rating=parsed.get("challenge_rating") or "",
                        habitat="Any",
                        is_public=False,
                        columns=1,
                    ),
                )
            except CreatureServiceError as exc:
                notify_error(exc.message)
                return
        notify_success(f"Cloned {rec.name!r} into Creature Catalog")

    with ui.column().classes("w-full gap-3"):
        with ui.row().classes(
            "w-full items-center gap-2 flex-wrap p-3 rounded-lg bg-[#161623] border border-slate-800"
        ):
            ui.input(
                placeholder="Search vehicles, starships, drones, mounts, or mods…",
                value=state["search"],
                on_change=lambda e: (
                    state.__setitem__("search", e.value or ""),
                    state.__setitem__("limit", PAGE_SIZE),
                    _results.refresh(),
                ),
            ).props("dense outlined dark clearable debounce=300").classes("flex-1 min-w-[220px]")

            ui.checkbox(
                "With stat blocks only",
                value=state["stat_block_only"],
                on_change=lambda e: (
                    state.__setitem__("stat_block_only", bool(e.value)),
                    state.__setitem__("limit", PAGE_SIZE),
                    _results.refresh(),
                ),
            ).props("dense").classes("text-xs text-slate-300")

        @ui.refreshable
        def _filters() -> None:
            if not state["loaded"]:
                return
            entries: list[SystemVehicleEntry] = state["entries"]
            sub_sys_opts = sub_system_options_for(entries, system_key, attr="source_system")
            book_opts = book_options_for(entries, attr="source_book")
            cats = sorted({e.category for e in entries if e.category})
            cat_opts = {"__all__": "All Categories", **{c: c for c in cats}}

            if not sub_sys_opts and len(book_opts) <= 2 and len(cat_opts) <= 2:
                return

            with ui.row().classes(
                "w-full items-center gap-2 flex-wrap px-3 py-2 rounded-lg bg-[#141420] border border-slate-800/80"
            ):
                if sub_sys_opts:
                    ui.select(
                        options=sub_sys_opts,
                        value=state["sub_system"],
                        label="System",
                        on_change=lambda e: (
                            state.__setitem__("sub_system", e.value or "__all__"),
                            state.__setitem__("limit", PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-40")

                if len(book_opts) > 2:
                    ui.select(
                        options=book_opts,
                        value=state["book"] if state["book"] in book_opts else "__all__",
                        label="Source Book",
                        with_input=True,
                        on_change=lambda e: (
                            state.__setitem__("book", e.value or "__all__"),
                            state.__setitem__("limit", PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("min-w-[190px]")

                if len(cat_opts) > 2:
                    ui.select(
                        options=cat_opts,
                        value=state["category"] if state["category"] in cat_opts else "__all__",
                        label="Category",
                        on_change=lambda e: (
                            state.__setitem__("category", e.value or "__all__"),
                            state.__setitem__("limit", PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-48")

        _filters()

        @ui.refreshable
        def _results() -> None:
            if state["loading"] or not state["loaded"]:
                with ui.row().classes("w-full justify-center py-10 items-center gap-2"):
                    ui.spinner("dots", size="md", color="indigo")
                    ui.label("Loading Vehicles & Drones…").classes("text-sm text-slate-400")
                return

            matches = filter_vehicles(
                state["entries"],
                search=state["search"],
                source_system=state["sub_system"],
                source_book=state["book"],
                category=state["category"],
                stat_block_only=state["stat_block_only"],
            )
            shown = matches[: state["limit"]]
            show_sys = system_key == ALL_5E_KEY

            with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
                ui.label(f"Showing {len(shown)} of {len(matches):,} matching entries").classes("text-xs text-slate-400")
                ui.switch(
                    "PHB stat-block style",
                    value=state["phb_style"],
                    on_change=lambda e: (state.__setitem__("phb_style", bool(e.value)), _results.refresh()),
                ).props("dense").classes("text-xs text-slate-300")

            if not shown:
                ui.label("No vehicles match your filters.").classes("text-sm text-slate-400 italic py-4")
                return

            with ui.column().classes("w-full gap-2"):
                for entry in shown:
                    is_open = entry.key in state["expanded"]

                    def _toggle(k=entry.key) -> None:
                        if k in state["expanded"]:
                            state["expanded"].discard(k)
                        else:
                            state["expanded"].add(k)
                        _results.refresh()

                    with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                        with ui.row().classes("w-full items-center justify-between gap-2 cursor-pointer").on("click", _toggle):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                ui.icon("expand_more" if is_open else "chevron_right").classes("text-slate-400")
                                ui.label(entry.name).classes("text-base font-bold text-white")
                                ui.badge(entry.category, color="teal-9")
                                if entry.stat_block_md:
                                    ui.badge("Stat Block", color="indigo-8").props("outline")
                                if entry.value and entry.value not in {"-", "—"}:
                                    ui.label(entry.value).classes("text-xs text-amber-300/90")
                                if show_sys and entry.source_system:
                                    ui.badge(short_label_for_style(entry.source_system), color="blue-grey-8")
                                if entry.source_book:
                                    ui.label(entry.source_book).classes("text-[11px] text-slate-500")

                            with ui.row().classes("items-center gap-1").on("click.stop", lambda: None):
                                if entry.stat_block_md:
                                    with ui.link(
                                        target=f"/creatures/library/{entry.row_kind}/{entry.row_id}",
                                        new_tab=True,
                                    ).classes("no-underline"):
                                        ui.button(icon="open_in_new", color=None).props("flat round dense size=xs").classes(
                                            "text-cyan-300"
                                        ).tooltip("Open stat block in new tab")
                                    ui.button(
                                        icon="library_add",
                                        on_click=lambda e=entry: _clone_vehicle_to_catalog(e),
                                        color=None,
                                    ).props("flat round dense size=xs").classes("text-amber-300").tooltip(
                                        "Clone to Creature Catalog"
                                    )
                                copy_text_button(
                                    lambda e=entry: e.stat_block_md or e.description or e.summary or e.name,
                                    tooltip="Copy text",
                                )

                        if is_open:
                            ui.separator().classes("my-2")
                            meta = []
                            if entry.value and entry.value not in {"-", "—"}:
                                meta.append(f"**Cost:** {entry.value}")
                            if entry.weight and entry.weight not in {"-", "—"}:
                                meta.append(f"**Weight:** {entry.weight}")
                            if meta:
                                render_markdown(" · ".join(meta), classes="w-full text-xs text-slate-400 px-1 mb-1")
                            if entry.stat_block_md:
                                cls = "w-full px-2 py-1 phb" if state["phb_style"] else "w-full px-2 py-1 text-slate-200"
                                render_markdown(entry.stat_block_md, classes=cls)
                            elif entry.description or entry.summary:
                                render_markdown(entry.description or entry.summary, classes="w-full text-sm text-slate-200 px-1")
                            else:
                                ui.label("(no details)").classes("text-xs text-slate-500 italic px-1")

            if len(matches) > len(shown):
                with ui.row().classes("w-full justify-center mt-2"):
                    ui.button(
                        f"Load more ({len(shown)} of {len(matches):,})",
                        icon="expand_more",
                        on_click=lambda: (state.__setitem__("limit", state["limit"] + PAGE_SIZE), _results.refresh()),
                        color=None,
                    ).props("outline no-caps").classes("text-slate-300 border-slate-600")

        _results()

    return _ensure_loaded
