"""
AI Helper Docstring
Purpose: NiceGUI component rendering the `System Bestiary` tab on `/creatures`. Provides rich, system-adaptive search & filtering over all ~5,100 seeded stat blocks across 10 rule systems (plus `All 5e Systems` combined mode), paginated inline stat-block expansion with PHB/Dark + 1/2-column controls, dedicated pop-out tab links (`/creatures/library/{row_kind}/{row_id}`), 1-click Clone to User Catalog, and 1-click Clone + Scale/Templates.
Interactions:
- `app.services.library_browser_service`: `BESTIARY_SYSTEM_OPTIONS`, `CR_BUCKET_OPTIONS`, `MONSTER_ROLE_FILTER_OPTIONS`, `list_system_creatures`, `filter_system_creatures`, `sort_system_creatures`.
- `app.ui.components.creature_library_seed`: `build_seeded_creature_payload`, `open_creature_library_seed_dialog`.
- `app.ui.pages.creatures`: mounts this tab and supplies `on_clone_payload(payload)` to open the User Catalog editor.
"""

from __future__ import annotations

from typing import Callable

from nicegui import ui

from app.rule_systems import FIVE_E_CATALOG_STYLES, SheetStyle, short_label_for_style
from app.schemas.char_sheet_global import CREATURE_SIZES, CREATURE_TYPES
from app.services.combat_difficulty import monster_role_badge_label
from app.services.library_browser_service import (
    ALL_5E_KEY,
    BESTIARY_SYSTEM_OPTIONS,
    CR_BUCKET_OPTIONS,
    MONSTER_ROLE_FILTER_OPTIONS,
    SystemCreatureEntry,
    filter_system_creatures,
    is_five_e_key,
    list_system_creatures,
    sort_system_creatures,
)
from app.services.session import service_session
from app.ui.components.creature_library_seed import (
    build_seeded_creature_payload,
    open_creature_library_seed_dialog,
)
from app.ui.components.sheet.helpers import render_markdown
from app.user_context import UserContext

_PAGE_SIZE = 50


def build_system_bestiary_tab(
    user: UserContext,
    on_clone_payload: Callable[[dict[str, str]], None],
) -> Callable[[], None]:
    """Mount the System Bestiary tab UI and return an async-safe `ensure_loaded()` trigger."""

    state: dict = {
        "system_key": ALL_5E_KEY,
        "loaded_key": None,
        "loading": False,
        "entries": [],          # list[SystemCreatureEntry]
        "search": "",
        "search_body": False,
        "sub_system": "__all__",
        "source_book": "__all__",
        "ally_type": "__all__",
        "cr_bucket": "__all__",
        "creature_type": "__all__",
        "size": "__all__",
        "monster_role": "__all__",
        "ds_level": "__all__",
        "ds_org": "__all__",
        "ds_family": "__all__",
        "dh_tier": "__all__",
        "dh_subtype": "__all__",
        "sort_by": "name",
        "limit": _PAGE_SIZE,
        "expanded": set(),
        "phb_style": True,
        "columns": 1,
    }

    async def _load_system(system_key: str) -> None:
        state["loading"] = True
        state["system_key"] = system_key
        state["limit"] = _PAGE_SIZE
        state["expanded"].clear()
        _results.refresh()
        async with service_session() as session:
            rows = await list_system_creatures(session, system_key, user)
        state["entries"] = rows
        state["loaded_key"] = system_key
        state["loading"] = False
        # Default SRA2 to dark mode, fantasy/5e to PHB parchment
        state["phb_style"] = system_key != SheetStyle.SHADOWRUN_ANARCHY_2.value
        _secondary_filters.refresh()
        _results.refresh()

    async def _ensure_loaded() -> None:
        if state["loaded_key"] != state["system_key"] and not state["loading"]:
            await _load_system(state["system_key"])

    def _reset_subfilters() -> None:
        state["sub_system"] = "__all__"
        state["source_book"] = "__all__"
        state["ally_type"] = "__all__"
        state["cr_bucket"] = "__all__"
        state["creature_type"] = "__all__"
        state["size"] = "__all__"
        state["monster_role"] = "__all__"
        state["ds_level"] = "__all__"
        state["ds_org"] = "__all__"
        state["ds_family"] = "__all__"
        state["dh_tier"] = "__all__"
        state["dh_subtype"] = "__all__"
        state["sort_by"] = "name"
        state["limit"] = _PAGE_SIZE
        state["expanded"].clear()

    def _filtered_entries() -> list[SystemCreatureEntry]:
        filtered = filter_system_creatures(
            state["entries"],
            search=state["search"],
            source_system=state["sub_system"],
            source_book=state["source_book"],
            ally_type=state["ally_type"],
            cr_bucket=state["cr_bucket"],
            creature_type=state["creature_type"],
            size=state["size"],
            monster_role=state["monster_role"],
            ds_level=state["ds_level"],
            ds_org=state["ds_org"],
            ds_family=state["ds_family"],
            dh_tier=state["dh_tier"],
            dh_subtype=state["dh_subtype"],
            search_body=bool(state["search_body"]),
        )
        return sort_system_creatures(filtered, state["sort_by"])

    def _clone_direct(entry: SystemCreatureEntry) -> None:
        if entry.preset is None:
            return
        try:
            st = SheetStyle(entry.source_system)
        except ValueError:
            st = SheetStyle.DND5E
        payload = build_seeded_creature_payload(entry.preset, st)
        on_clone_payload(payload)

    async def _clone_with_templates(entry: SystemCreatureEntry) -> None:
        try:
            st = SheetStyle(entry.source_system)
        except ValueError:
            st = SheetStyle.DND5E
        await open_creature_library_seed_dialog(
            user,
            on_clone_payload,
            default_style=st,
            initial_preset_key=entry.key,
        )

    # -----------------------------------------------------------------------
    # Primary filter bar (stable outside `_results` so typing keeps focus)
    # -----------------------------------------------------------------------
    with ui.column().classes("w-full gap-3"):
        with ui.row().classes(
            "w-full items-center gap-2 flex-wrap p-3 rounded-lg bg-[#161623] border border-slate-800"
        ):
            async def _on_system_change(e) -> None:
                new_key = str(e.value or ALL_5E_KEY)
                if new_key == state["system_key"] and state["loaded_key"] == new_key:
                    return
                _reset_subfilters()
                await _load_system(new_key)

            ui.select(
                options=BESTIARY_SYSTEM_OPTIONS,
                value=state["system_key"],
                label="Rule System",
                on_change=_on_system_change,
            ).props("dense outlined dark options-dense").classes("min-w-[260px]")

            search_in = ui.input(
                placeholder="Search name, type, family, or source book…",
                value=state["search"],
            ).props("dense outlined dark clearable debounce=300").classes("flex-1 min-w-[220px]")
            search_in.on_value_change(
                lambda e: (
                    state.__setitem__("search", e.value or ""),
                    state.__setitem__("limit", _PAGE_SIZE),
                    _results.refresh(),
                )
            )

            body_chk = ui.checkbox(
                "Search stat-block text",
                value=state["search_body"],
                on_change=lambda e: (
                    state.__setitem__("search_body", bool(e.value)),
                    state.__setitem__("limit", _PAGE_SIZE),
                    _results.refresh(),
                ),
            ).props("dense").classes("text-xs text-slate-300")
            body_chk.tooltip("Also match inside trait names, attacks, spells, and descriptions")

        @ui.refreshable
        def _secondary_filters() -> None:
            entries: list[SystemCreatureEntry] = state["entries"]
            sys_key = state["system_key"]
            is_5e = is_five_e_key(sys_key)
            is_ds = sys_key == SheetStyle.DRAW_STEEL.value
            is_dh = sys_key == SheetStyle.DAGGERHEART.value

            books = sorted({e.source_book for e in entries if e.source_book})
            book_opts = {"__all__": f"All Books ({len(books)})" if books else "All Books", **{b: b for b in books}}

            kinds = sorted({e.ally_type for e in entries if e.ally_type})
            kind_opts = {"__all__": "All Categories", **{k: k for k in kinds}}

            with ui.row().classes(
                "w-full items-center gap-2 flex-wrap px-3 py-2 rounded-lg bg-[#141420] border border-slate-800/80"
            ):
                if sys_key == ALL_5E_KEY:
                    sub_sys_opts = {"__all__": "All 5e Systems"}
                    present = {e.source_system for e in entries}
                    for s in FIVE_E_CATALOG_STYLES:
                        if s.value in present:
                            sub_sys_opts[s.value] = short_label_for_style(s)
                    ui.select(
                        options=sub_sys_opts,
                        value=state["sub_system"] if state["sub_system"] in sub_sys_opts else "__all__",
                        label="System",
                        on_change=lambda e: (
                            state.__setitem__("sub_system", e.value or "__all__"),
                            state.__setitem__("limit", _PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-40")

                ui.select(
                    options=book_opts,
                    value=state["source_book"] if state["source_book"] in book_opts else "__all__",
                    label="Source Book",
                    with_input=True,
                    on_change=lambda e: (
                        state.__setitem__("source_book", e.value or "__all__"),
                        state.__setitem__("limit", _PAGE_SIZE),
                        _results.refresh(),
                    ),
                ).props("dense outlined dark options-dense").classes("min-w-[200px]")

                if len(kinds) > 1:
                    ui.select(
                        options=kind_opts,
                        value=state["ally_type"] if state["ally_type"] in kind_opts else "__all__",
                        label="Category",
                        on_change=lambda e: (
                            state.__setitem__("ally_type", e.value or "__all__"),
                            state.__setitem__("limit", _PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-40")

                if is_5e:
                    ui.select(
                        options=CR_BUCKET_OPTIONS,
                        value=state["cr_bucket"],
                        label="CR Range",
                        on_change=lambda e: (
                            state.__setitem__("cr_bucket", e.value or "__all__"),
                            state.__setitem__("limit", _PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-36")

                    present_types = sorted({e.creature_type for e in entries if e.creature_type})
                    type_opts = {"__all__": "All Types", **{t: t for t in (present_types or list(CREATURE_TYPES))}}
                    ui.select(
                        options=type_opts,
                        value=state["creature_type"] if state["creature_type"] in type_opts else "__all__",
                        label="Creature Type",
                        with_input=True,
                        on_change=lambda e: (
                            state.__setitem__("creature_type", e.value or "__all__"),
                            state.__setitem__("limit", _PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-40")

                    present_sizes = [s for s in CREATURE_SIZES if any(e.size == s for e in entries)]
                    size_opts = {"__all__": "All Sizes", **{s: s for s in (present_sizes or list(CREATURE_SIZES))}}
                    ui.select(
                        options=size_opts,
                        value=state["size"] if state["size"] in size_opts else "__all__",
                        label="Size",
                        on_change=lambda e: (
                            state.__setitem__("size", e.value or "__all__"),
                            state.__setitem__("limit", _PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-36")

                    ui.select(
                        options=MONSTER_ROLE_FILTER_OPTIONS,
                        value=state["monster_role"],
                        label="Role",
                        on_change=lambda e: (
                            state.__setitem__("monster_role", e.value or "__all__"),
                            state.__setitem__("limit", _PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-36")

                elif is_ds:
                    lvls = sorted({e.ds_level for e in entries if e.ds_level is not None})
                    lvl_opts = {"__all__": "All Levels", **{str(v): f"Level {v}" for v in lvls}}
                    ui.select(
                        options=lvl_opts,
                        value=state["ds_level"],
                        label="Level",
                        on_change=lambda e: (
                            state.__setitem__("ds_level", e.value or "__all__"),
                            state.__setitem__("limit", _PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-36")

                    orgs = sorted({e.ds_organization for e in entries if e.ds_organization})
                    org_opts = {"__all__": "All Orgs", **{o: o.title() for o in orgs}}
                    ui.select(
                        options=org_opts,
                        value=state["ds_org"],
                        label="Organization",
                        on_change=lambda e: (
                            state.__setitem__("ds_org", e.value or "__all__"),
                            state.__setitem__("limit", _PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-40")

                    fams = sorted({e.ds_family for e in entries if e.ds_family})
                    fam_opts = {"__all__": "All Families", **{f: f for f in fams}}
                    ui.select(
                        options=fam_opts,
                        value=state["ds_family"],
                        label="Monster Family",
                        with_input=True,
                        on_change=lambda e: (
                            state.__setitem__("ds_family", e.value or "__all__"),
                            state.__setitem__("limit", _PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-44")

                elif is_dh:
                    tiers = sorted({e.dh_tier for e in entries if e.dh_tier is not None})
                    tier_opts = {"__all__": "All Tiers", **{str(t): f"Tier {t}" for t in tiers}}
                    ui.select(
                        options=tier_opts,
                        value=state["dh_tier"],
                        label="Tier",
                        on_change=lambda e: (
                            state.__setitem__("dh_tier", e.value or "__all__"),
                            state.__setitem__("limit", _PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-36")

                    subs = sorted({e.dh_subtype for e in entries if e.dh_subtype})
                    sub_opts = {"__all__": "All Types", **{s: s for s in subs}}
                    ui.select(
                        options=sub_opts,
                        value=state["dh_subtype"],
                        label="Type",
                        on_change=lambda e: (
                            state.__setitem__("dh_subtype", e.value or "__all__"),
                            state.__setitem__("limit", _PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-40")

                # Sort selector
                sort_opts = {"name": "Name (A–Z)"}
                if is_5e:
                    sort_opts["cr_asc"] = "CR (Low → High)"
                    sort_opts["cr_desc"] = "CR (High → Low)"
                elif is_ds:
                    sort_opts["level_asc"] = "Level (Low → High)"
                elif is_dh:
                    sort_opts["tier_asc"] = "Tier (1 → 4)"
                ui.select(
                    options=sort_opts,
                    value=state["sort_by"] if state["sort_by"] in sort_opts else "name",
                    label="Sort",
                    on_change=lambda e: (
                        state.__setitem__("sort_by", e.value or "name"),
                        _results.refresh(),
                    ),
                ).props("dense outlined dark options-dense").classes("w-40")

        _secondary_filters()

        @ui.refreshable
        def _results() -> None:
            if state["loading"] or state["loaded_key"] != state["system_key"]:
                with ui.row().classes("w-full justify-center py-10 items-center gap-2"):
                    ui.spinner("dots", size="md", color="indigo")
                    ui.label("Loading System Bestiary…").classes("text-sm text-slate-400")
                return

            matches = _filtered_entries()
            total = len(matches)
            shown = matches[: state["limit"]]
            show_sys_badge = state["system_key"] == ALL_5E_KEY

            # Status + viewing style bar
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
                ui.label(
                    f"Showing {len(shown)} of {total:,} matching stat blocks"
                    if total
                    else "No matching stat blocks."
                ).classes("text-xs text-slate-400")
                with ui.row().classes("items-center gap-3"):
                    ui.switch(
                        "PHB style",
                        value=state["phb_style"],
                        on_change=lambda e: (
                            state.__setitem__("phb_style", bool(e.value)),
                            _results.refresh(),
                        ),
                    ).props("dense").classes("text-xs text-slate-300")
                    if state["phb_style"]:
                        ui.toggle(
                            options={1: "1 Col", 2: "2 Col"},
                            value=state["columns"],
                            on_change=lambda e: (
                                state.__setitem__("columns", int(e.value or 1)),
                                _results.refresh(),
                            ),
                        ).props("dense unelevated size=xs")

            if not shown:
                with ui.card().classes("w-full p-8 items-center text-center bg-[#161623] border border-slate-800"):
                    ui.label("No creatures match your current filters. Try clearing a filter or broadening your search.").classes(
                        "text-sm text-slate-400"
                    )
                return

            with ui.column().classes("w-full gap-2"):
                for entry in shown:
                    _render_entry_card(entry, show_sys_badge=show_sys_badge)

            if total > len(shown):
                def _load_more() -> None:
                    state["limit"] += _PAGE_SIZE
                    _results.refresh()

                with ui.row().classes("w-full justify-center mt-2"):
                    ui.button(
                        f"Load more ({len(shown)} of {total:,})",
                        icon="expand_more",
                        on_click=_load_more,
                        color=None,
                    ).props("outline no-caps").classes("text-slate-300 border-slate-600")

        def _render_entry_card(entry: SystemCreatureEntry, *, show_sys_badge: bool) -> None:
            is_open = entry.key in state["expanded"]
            is_5e_entry = is_five_e_key(entry.source_system)

            def _toggle() -> None:
                if entry.key in state["expanded"]:
                    state["expanded"].discard(entry.key)
                else:
                    state["expanded"].add(entry.key)
                _results.refresh()

            with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                with ui.row().classes("w-full items-center justify-between gap-2 cursor-pointer").on("click", _toggle):
                    with ui.row().classes("items-center gap-2 flex-wrap"):
                        ui.icon("expand_more" if is_open else "chevron_right").classes("text-slate-400")
                        ui.label(entry.name).classes("text-base font-bold text-white")

                        if entry.cr:
                            ui.badge(f"CR {entry.cr}", color="amber").props("text-color=black")
                        elif entry.ds_level is not None:
                            ui.badge(f"Lvl {entry.ds_level}", color="pink-8")
                            if entry.ds_organization:
                                ui.badge(entry.ds_organization.title(), color="indigo-8")
                            if entry.ds_ev is not None:
                                ui.badge(f"EV {entry.ds_ev}", color="amber-9").props("outline")
                        elif entry.dh_tier is not None:
                            ui.badge(f"Tier {entry.dh_tier}", color="purple-8")
                            if entry.dh_subtype:
                                ui.badge(entry.dh_subtype, color="indigo-8")
                            if entry.dh_difficulty:
                                ui.badge(f"Diff {entry.dh_difficulty}", color="amber-9").props("outline")

                        if entry.size:
                            ui.badge(entry.size, color="grey-8")
                        if entry.creature_type:
                            ui.badge(entry.creature_type, color="indigo-8")
                        elif entry.ally_type and entry.ally_type not in {"Monster", "Adversary"}:
                            ui.badge(entry.ally_type, color="teal-9")

                        role_lbl = monster_role_badge_label(entry.monster_role)
                        if role_lbl:
                            ui.badge(role_lbl, color="amber-9").props("outline")
                        if entry.legendary:
                            ui.badge("Legendary", color="deep-orange-8").props("outline")
                        if entry.ds_family:
                            ui.badge(entry.ds_family, color="blue-grey-4").props("outline")

                        if show_sys_badge and entry.source_system:
                            ui.badge(short_label_for_style(entry.source_system), color="blue-grey-8")
                        if entry.source_book:
                            ui.label(entry.source_book).classes("text-[11px] text-slate-500")

                    with ui.row().classes("items-center gap-1").on("click.stop", lambda: None):
                        with ui.link(
                            target=f"/creatures/library/{entry.row_kind}/{entry.row_id}",
                            new_tab=True,
                        ).classes("no-underline"):
                            ui.button(icon="open_in_new", color=None).props("flat round dense").classes(
                                "text-cyan-300"
                            ).tooltip("Open stat block in new tab")
                        ui.button(
                            icon="library_add",
                            on_click=lambda e=entry: _clone_direct(e),
                            color=None,
                        ).props("flat round dense").classes("text-amber-300").tooltip(
                            "Clone into User Creature Catalog"
                        )
                        if is_5e_entry:
                            ui.button(
                                icon="hardware",
                                on_click=lambda e=entry: ui.navigate.to(f"/creatures/forge?from_bestiary={e.row_kind}:{e.row_id}"),
                                color=None,
                            ).props("flat round dense").classes("text-emerald-300").tooltip(
                                "Open in 5e Monster Forge (rescale CR / reskin)"
                            )
                            ui.button(
                                icon="tune",
                                on_click=lambda e=entry: _clone_with_templates(e),
                                color=None,
                            ).props("flat round dense").classes("text-indigo-300").tooltip(
                                "Clone with Minion/Elite scaling & Templates…"
                            )

                if is_open:
                    ui.separator().classes("my-2")
                    body = (entry.body_md or "").strip()
                    if not body:
                        ui.label("(empty stat block)").classes("text-slate-500 italic px-2 py-1")
                    elif state["phb_style"]:
                        cls = "phb phb-cols-2" if state["columns"] == 2 else "phb"
                        render_markdown(body, classes=f"w-full px-2 py-1 {cls}")
                    else:
                        render_markdown(body, classes="w-full px-3 py-2 text-slate-200")

        _results()

    return _ensure_loaded
