"""Combat Maneuvers browser panel (Level Up: A5e & Voidrunner) for `/library`."""

from __future__ import annotations

from typing import Callable

from nicegui import ui

from app.rule_systems import short_label_for_style
from app.services.global_items_service import list_combat_maneuvers
from app.services.library_browser_service import (
    ALL_5E_KEY,
    filter_maneuvers,
    resolve_styles_for_key,
)
from app.services.session import service_session
from app.ui.components.library._helpers import (
    PAGE_SIZE,
    book_options_for,
    copy_text_button,
    sub_system_options_for,
)
from app.ui.components.sheet.helpers import render_markdown
from app.user_context import UserContext


def build_maneuvers_panel(user: UserContext, system_key: str) -> Callable[[], None]:
    """Mount the Combat Maneuvers browser panel and return `ensure_loaded()`."""
    state: dict = {
        "rows": [],
        "loaded": False,
        "loading": False,
        "search": "",
        "sub_system": "__all__",
        "book": "__all__",
        "tradition": "__all__",
        "tier": "__all__",
        "activation": "__all__",
        "limit": PAGE_SIZE,
        "expanded": set(),
    }

    async def _ensure_loaded() -> None:
        if state["loaded"] or state["loading"]:
            return
        state["loading"] = True
        _results.refresh()
        styles = resolve_styles_for_key(system_key)
        async with service_session() as session:
            rows = list(await list_combat_maneuvers(session, styles, owner_id=user.id))
        state["rows"] = rows
        state["loaded"] = True
        state["loading"] = False
        _filters.refresh()
        _results.refresh()

    def _copy_text(r) -> str:
        hdr = f"{r.name} (Degree {r.tier} {r.tradition})"
        meta = f"Exertion: {r.exertion or '—'} | Activation: {r.activation or '—'}"
        return f"{hdr}\n{meta}\n\n{r.description or ''}".strip()

    with ui.column().classes("w-full gap-3"):
        with ui.row().classes(
            "w-full items-center gap-2 flex-wrap p-3 rounded-lg bg-[#161623] border border-slate-800"
        ):
            ui.input(
                placeholder="Search maneuver name, tradition, or effect…",
                value=state["search"],
                on_change=lambda e: (
                    state.__setitem__("search", e.value or ""),
                    state.__setitem__("limit", PAGE_SIZE),
                    _results.refresh(),
                ),
            ).props("dense outlined dark clearable debounce=300").classes("flex-1 min-w-[220px]")

        @ui.refreshable
        def _filters() -> None:
            if not state["loaded"]:
                return
            rows = state["rows"]
            sub_sys_opts = sub_system_options_for(rows, system_key)
            book_opts = book_options_for(rows)
            trads = sorted({(r.tradition or "").strip() for r in rows if (r.tradition or "").strip()})
            trad_opts = {"__all__": "All Traditions", **{t: t for t in trads}}
            tiers = sorted({str(r.tier).strip() for r in rows if str(r.tier or "").strip()}, key=lambda x: (0, int(x)) if x.isdigit() else (1, x))
            tier_opts = {"__all__": "All Degrees", **{t: f"Degree {t}" for t in tiers}}
            acts = sorted({(r.activation or "").strip() for r in rows if (r.activation or "").strip()})
            act_opts = {"__all__": "All Activations", **{a: a for a in acts}}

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

                ui.select(
                    options=trad_opts,
                    value=state["tradition"] if state["tradition"] in trad_opts else "__all__",
                    label="Tradition",
                    with_input=True,
                    on_change=lambda e: (
                        state.__setitem__("tradition", e.value or "__all__"),
                        state.__setitem__("limit", PAGE_SIZE),
                        _results.refresh(),
                    ),
                ).props("dense outlined dark options-dense").classes("w-52")

                ui.select(
                    options=tier_opts,
                    value=state["tier"] if state["tier"] in tier_opts else "__all__",
                    label="Degree",
                    on_change=lambda e: (
                        state.__setitem__("tier", e.value or "__all__"),
                        state.__setitem__("limit", PAGE_SIZE),
                        _results.refresh(),
                    ),
                ).props("dense outlined dark options-dense").classes("w-36")

                if len(act_opts) > 2:
                    ui.select(
                        options=act_opts,
                        value=state["activation"] if state["activation"] in act_opts else "__all__",
                        label="Activation",
                        on_change=lambda e: (
                            state.__setitem__("activation", e.value or "__all__"),
                            state.__setitem__("limit", PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-40")

        _filters()

        @ui.refreshable
        def _results() -> None:
            if state["loading"] or not state["loaded"]:
                with ui.row().classes("w-full justify-center py-10 items-center gap-2"):
                    ui.spinner("dots", size="md", color="indigo")
                    ui.label("Loading Combat Maneuvers…").classes("text-sm text-slate-400")
                return

            matches = filter_maneuvers(
                state["rows"],
                search=state["search"],
                source_system=state["sub_system"],
                source_book=state["book"],
                tradition=state["tradition"],
                tier=state["tier"],
                activation=state["activation"],
            )
            shown = matches[: state["limit"]]
            show_sys = system_key == ALL_5E_KEY

            ui.label(f"Showing {len(shown)} of {len(matches):,} matching combat maneuvers").classes(
                "text-xs text-slate-400"
            )
            if not shown:
                ui.label("No combat maneuvers match your filters.").classes("text-sm text-slate-400 italic py-4")
                return

            with ui.column().classes("w-full gap-2"):
                for r in shown:
                    is_open = r.id in state["expanded"]

                    def _toggle(rid=r.id) -> None:
                        if rid in state["expanded"]:
                            state["expanded"].discard(rid)
                        else:
                            state["expanded"].add(rid)
                        _results.refresh()

                    with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                        with ui.row().classes("w-full items-center justify-between gap-2 cursor-pointer").on("click", _toggle):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                ui.icon("expand_more" if is_open else "chevron_right").classes("text-slate-400")
                                ui.label(r.name).classes("text-base font-bold text-white")
                                if r.tier:
                                    ui.badge(f"Degree {r.tier}", color="amber").props("text-color=black")
                                if r.tradition:
                                    ui.badge(r.tradition, color="indigo-8")
                                if r.exertion:
                                    ui.badge(f"{r.exertion} Exertion", color="rose-9").props("outline")
                                if r.activation:
                                    ui.badge(r.activation, color="teal-9").props("outline")
                                if show_sys and r.source:
                                    ui.badge(short_label_for_style(r.source), color="blue-grey-8")
                                if r.reference:
                                    ui.label(r.reference).classes("text-[11px] text-slate-500")

                            with ui.row().classes("items-center gap-1").on("click.stop", lambda: None):
                                copy_text_button(lambda row=r: _copy_text(row), tooltip="Copy maneuver text")

                        if is_open:
                            ui.separator().classes("my-2")
                            if (r.description or "").strip():
                                render_markdown(r.description, classes="w-full text-sm text-slate-200 px-1")
                            else:
                                ui.label("(no description)").classes("text-xs text-slate-500 italic")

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
