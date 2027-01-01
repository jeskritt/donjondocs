"""
AI Helper Docstring
Purpose: NiceGUI pages for the Combat Tracker & Encounter Builder:
- `/combat`: Encounters & Adventures landing page with collapsible Adventure Group cards, drag-and-drop encounter ordering & cross-group moves, per-group & per-encounter `⋮` menus, search/system filtering, and unified single-encounter / Adventure Pack JSON export & import.
- `/combat/{encounter_id}`: Focused Combat Tracker workspace (clean header: Back, Encounter Title, System, Setup | Play, compact `⋮` menu; Setup Mode with `Import Keeps` and Play Mode with drag-reorder & guarded Roll All).
- `/combat/statblock/{encounter_id}/{combatant_id}`: Standalone pop-out System Stat Block viewer.
Interactions:
- `app.services.combat_service`: async CRUD, drag-reorder, duplicate, export/import, RBAC.
- `app.services.combat_io`: sanitized export filenames.
- `app.ui.components.combat.{landing_dialogs, setup_view, play_view}`: dialogs and mode workspaces.
- `app.ui.components.sheet.reorder_ui`: `render_drag_handle`, `wire_cross_container_sortable`.
"""

from __future__ import annotations

import json

from nicegui import context as nicegui_context, ui

from app.rule_systems import SheetStyle
from app.schemas.card_systems import DAGGERHEART_DPCGL_FOOTER, DRAW_STEEL_CREATOR_LICENSE_FOOTER
from app.schemas.combat import CombatEncounterState, EncounterUpdate
from app.schemas.creature import CreatureCreate
from app.services.combat_conditions import is_daggerheart_style, is_draw_steel_style, is_sra2_style
from app.services.combat_engine import import_keeps_into
from app.services.combat_io import export_encounter_filename, export_pack_filename
from app.services.combat_service import (
    CombatServiceError,
    duplicate_encounter,
    export_adventure_pack,
    export_encounter,
    get_encounter,
    list_encounter_groups,
    list_encounters,
    move_and_reorder_encounters,
    save_encounter_state_fast,
    update_encounter,
)
from app.services.creature_parser import parse_stat_block
from app.services.creature_service import create_creature
from app.services.session import service_session
from app.ui.async_helpers import defer_load, single_flight
from app.ui.auth import current_user_context
from app.ui.debounced_saver import (
    DebouncedSaver,
    SaveStatus,
    build_save_status_pill,
    flush_pending_prefix,
    flush_pending_saver,
)
from app.ui.components.combat.landing_dialogs import (
    open_adventure_group_dialog,
    open_delete_adventure_dialog,
    open_delete_encounter_dialog,
    open_import_combat_dialog,
    open_move_encounter_dialog,
    open_new_encounter_dialog,
    open_rename_encounter_dialog,
)
from app.ui.components.combat.play_view import render_play_view
from app.ui.components.combat.setup_view import render_setup_view
from app.ui.components.dice_roller import set_active_dice_system
from app.ui.components.header import build_header
from app.ui.components.sheet.helpers import render_markdown
from app.ui.components.sheet.reorder_ui import (
    render_drag_handle,
    wire_cross_container_sortable,
)
from app.ui.components.sidebar import build_sidebar
from app.ui.theme import DIALOG_CARD_STYLE, apply_global_styles, notify_error, notify_success


def _enc_to_meta(row) -> dict:
    st = CombatEncounterState.model_validate(row.state_data or {})
    return {
        "id": row.id,
        "group_id": row.group_id,
        "name": row.name,
        "sort_order": row.sort_order,
        "system_style": row.system_style,
        "state": st,
        "combatant_count": len(st.combatants),
        "keep_count": sum(1 for c in st.combatants if c.keep),
        "round": st.round,
        "mode": st.mode,
        "updated_at": row.updated_at.strftime("%Y-%m-%d %H:%M") if row.updated_at else "-",
    }


def _grp_to_meta(row) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "sort_order": row.sort_order,
    }


# ---------------------------------------------------------------------------
# 1. Landing Page — /combat
# ---------------------------------------------------------------------------

@ui.page("/combat")
async def combat_landing_page():
    """Encounters & Adventures landing page (mirroring `/characters` & `/creatures`)."""
    user = current_user_context()

    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("Combat Encounters — DonjonDocs")

    build_header()
    build_sidebar()

    state: dict = {
        "loaded": False,
        "groups": [],       # list[dict]
        "encounters": [],   # list[dict]
        "filter_q": "",
        "filter_system": "",
    }

    async def _reload() -> None:
        await flush_pending_prefix("combat:")
        async with service_session() as session:
            grp_rows = await list_encounter_groups(session, user)
            enc_rows = await list_encounters(session, user)
        state["groups"] = [_grp_to_meta(g) for g in grp_rows]
        state["encounters"] = [_enc_to_meta(e) for e in enc_rows]
        state["loaded"] = True
        _content.refresh()

    @single_flight
    async def _duplicate_full(enc: dict) -> None:
        async with service_session() as session:
            try:
                created = await duplicate_encounter(session, enc["id"], user, keeps_only=False)
            except CombatServiceError as exc:
                notify_error(exc.message)
                return
        notify_success(f"Duplicated as '{created.name}'")
        await _reload()

    async def _export_one(enc: dict) -> None:
        async with service_session() as session:
            try:
                data = await export_encounter(session, enc["id"], user)
            except CombatServiceError as exc:
                notify_error(exc.message)
                return
        payload = json.dumps(data, indent=2, default=str).encode("utf-8")
        ui.download(payload, filename=f"{export_encounter_filename(enc['name'])}.json")
        notify_success(f"Exported '{enc['name']}'")

    async def _export_pack(group: dict) -> None:
        async with service_session() as session:
            try:
                data = await export_adventure_pack(session, group["id"], user)
            except CombatServiceError as exc:
                notify_error(exc.message)
                return
        if not data.get("encounters"):
            notify_error(f"Adventure '{group['name']}' has no encounters to export.")
            return
        payload = json.dumps(data, indent=2, default=str).encode("utf-8")
        ui.download(payload, filename=f"{export_pack_filename(group['name'])}.json")
        notify_success(f"Exported Adventure Pack '{group['name']}' ({len(data['encounters'])} encounters)")

    async def _on_drag_encounter(enc_id: str, target_gid: str | None, ordered_ids: list[str]) -> None:
        async with service_session() as session:
            try:
                await move_and_reorder_encounters(session, user, enc_id, target_gid, ordered_ids)
            except CombatServiceError as exc:
                notify_error(exc.message)
                return
        await _reload()

    def _matches_filter(enc: dict, group_name: str = "") -> bool:
        q = (state["filter_q"] or "").strip().lower()
        sys_f = state["filter_system"] or ""
        if sys_f and enc["system_style"] != sys_f:
            return False
        if q and q not in enc["name"].lower() and q not in group_name.lower():
            return False
        return True

    def _render_encounter_row(
        enc: dict,
        drop_col,
        row_el_map: dict[int, str],
        *,
        allow_drag: bool,
    ) -> None:
        with drop_col:
            with ui.row().classes(
                "w-full items-center justify-between gap-2 px-3 py-2 mb-1 rounded "
                "bg-slate-900/75 border border-gray-800 hover:border-indigo-700/70 flex-wrap"
            ) as row:
                row_el_map[row.id] = enc["id"]
                with ui.row().classes("items-center gap-2 flex-1 min-w-[200px] flex-wrap"):
                    if allow_drag:
                        render_drag_handle(
                            handle_class="enc-drag-handle",
                            tooltip="Drag to reorder or move between adventures",
                        )
                    ui.link(enc["name"], f"/combat/{enc['id']}").classes(
                        "text-sm font-semibold text-white hover:text-indigo-300 no-underline"
                    )
                    ui.badge(enc["system_style"], color="blue-grey-4").props("outline").classes("text-[10px] text-slate-300")

                with ui.row().classes("items-center gap-2 flex-wrap"):
                    cnt = enc["combatant_count"]
                    keeps = enc["keep_count"]
                    summary = f"{cnt} combatant{'s' if cnt != 1 else ''}" if cnt else "Empty"
                    if keeps:
                        summary += f" · {keeps} keep{'s' if keeps != 1 else ''}"
                    ui.badge(summary, color="grey-9").classes("text-[11px] font-mono")

                    if enc["mode"] == "play":
                        ui.badge(f"Play · R{enc['round']}", color="indigo-8").classes("text-[10px] font-bold")
                    else:
                        ui.badge("Setup", color="grey-8").props("outline").classes("text-[10px] text-gray-400")

                    ui.label(enc["updated_at"]).classes("text-[11px] text-gray-500 font-mono hidden sm:inline")

                    ui.button(
                        "Open",
                        icon="play_arrow",
                        on_click=lambda eid=enc["id"]: ui.navigate.to(f"/combat/{eid}"),
                    ).props("unelevated dense size=sm color=primary")

                    kebab = ui.button(icon="more_vert", color=None).props(
                        "flat round dense size=sm"
                    ).classes("text-slate-400").tooltip("Encounter actions")
                    with kebab:
                        with ui.menu().classes("bg-slate-900 border border-slate-700 text-white"):
                            ui.menu_item(
                                "Open (Play Mode)",
                                on_click=lambda eid=enc["id"]: ui.navigate.to(f"/combat/{eid}"),
                            ).props("dense")
                            ui.menu_item(
                                "Edit in Setup Mode",
                                on_click=lambda eid=enc["id"]: ui.navigate.to(f"/combat/{eid}?mode=setup"),
                            ).props("dense")
                            ui.menu_item(
                                "Open in New Tab",
                                on_click=lambda eid=enc["id"]: ui.navigate.to(f"/combat/{eid}", new_tab=True),
                            ).props("dense")
                            ui.separator()
                            ui.menu_item(
                                "Copy Keeps Only → New Encounter",
                                on_click=lambda e=enc: open_new_encounter_dialog(
                                    user,
                                    state["groups"],
                                    state["encounters"],
                                    lambda _new_id: _reload(),
                                    seed_keeps_from=e,
                                ),
                            ).props("dense")
                            ui.menu_item(
                                "Duplicate Full Encounter",
                                on_click=lambda e=enc: _duplicate_full(e),
                            ).props("dense")
                            if state["groups"] or enc["group_id"] is not None:
                                ui.menu_item(
                                    "Move to Adventure…",
                                    on_click=lambda e=enc: open_move_encounter_dialog(
                                        user, e, state["groups"], _reload
                                    ),
                                ).props("dense")
                            ui.menu_item(
                                "Rename",
                                on_click=lambda e=enc: open_rename_encounter_dialog(user, e, _reload),
                            ).props("dense")
                            ui.menu_item(
                                "Export (.json)",
                                on_click=lambda e=enc: _export_one(e),
                            ).props("dense")
                            ui.separator()
                            ui.menu_item(
                                "Delete",
                                on_click=lambda e=enc: open_delete_encounter_dialog(user, e, _reload),
                            ).props("dense").classes("text-red-400")

    @ui.refreshable
    def _content():
        if not state["loaded"]:
            with ui.row().classes("w-full justify-center py-12"):
                ui.spinner("dots", size="lg", color="indigo")
            return

        groups = state["groups"]
        encounters = state["encounters"]

        if not groups and not encounters:
            with ui.card().classes("w-full p-10 text-center"):
                ui.icon("sports_martial_arts", size="xl").classes("text-indigo-400 mx-auto mb-2")
                ui.label("No combat encounters yet.").classes("text-lg font-semibold text-slate-200")
                ui.label(
                    "Create a single encounter, organize a full session inside an Adventure group, "
                    "or import an exported encounter / Adventure Pack (.json)."
                ).classes("text-xs text-gray-400 mt-1 mb-4")
                with ui.row().classes("justify-center gap-2"):
                    ui.button(
                        "New Encounter",
                        icon="add",
                        on_click=lambda: open_new_encounter_dialog(
                            user, groups, encounters, lambda _new_id: _reload()
                        ),
                    ).props("unelevated color=primary")
                    ui.button(
                        "New Adventure",
                        icon="create_new_folder",
                        on_click=lambda: open_adventure_group_dialog(user, _reload),
                        color=None,
                    ).props("outline").classes("text-cyan-300")
                    ui.button(
                        "Import (.json)",
                        icon="upload",
                        on_click=lambda: open_import_combat_dialog(user, groups, _reload),
                        color=None,
                    ).props("outline").classes("text-slate-300")
            return

        # --- Filter Bar ---
        with ui.row().classes("w-full items-center gap-3 mb-3 flex-wrap"):
            q_in = ui.input(
                value=state["filter_q"],
                placeholder="Search encounters or adventures…",
                on_change=lambda e: (state.__setitem__("filter_q", e.value or ""), _list_body.refresh()),
            ).props("dense outlined clearable").classes("flex-1 min-w-[220px]")
            with q_in.add_slot("prepend"):
                ui.icon("search", size="xs").classes("text-gray-400")

            sys_opts = {"": "All Systems", **{s.value: s.value for s in SheetStyle}}
            ui.select(
                options=sys_opts,
                value=state["filter_system"],
                label="System",
                on_change=lambda e: (state.__setitem__("filter_system", e.value or ""), _list_body.refresh()),
            ).props("dense outlined dark options-dense").classes("w-56")

        @ui.refreshable
        def _list_body():
            is_filtered = bool((state["filter_q"] or "").strip() or state["filter_system"])
            allow_drag = not is_filtered
            valid_gids = {g["id"] for g in groups}

            zones: list[tuple[ui.column, str | None]] = []
            row_el_map: dict[int, str] = {}
            any_shown = False

            # --- Adventure Group Cards ---
            for g in groups:
                all_members = [e for e in encounters if e["group_id"] == g["id"]]
                visible_members = [e for e in all_members if _matches_filter(e, g["name"])]
                if is_filtered and not visible_members and (state["filter_q"] or "").strip().lower() not in g["name"].lower():
                    continue
                any_shown = True
                with ui.card().classes("w-full p-3 mb-3 border border-cyan-900/60 bg-slate-900/40"):
                    with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-2"):
                        with ui.row().classes("items-center gap-2"):
                            ui.icon("folder_special", size="sm").classes("text-cyan-400")
                            ui.label(g["name"]).classes("text-base font-bold text-white")
                            ui.badge(
                                f"{len(all_members)} encounter{'s' if len(all_members) != 1 else ''}",
                                color="cyan-9",
                            ).classes("text-[10px]")
                        with ui.row().classes("items-center gap-1"):
                            ui.button(
                                icon="add",
                                on_click=lambda gid=g["id"]: open_new_encounter_dialog(
                                    user,
                                    groups,
                                    encounters,
                                    lambda _new_id: _reload(),
                                    default_group_id=gid,
                                ),
                                color=None,
                            ).props("flat round dense size=sm").classes("text-cyan-300").tooltip(
                                f"New encounter in '{g['name']}'"
                            )
                            gkebab = ui.button(icon="more_vert", color=None).props(
                                "flat round dense size=sm"
                            ).classes("text-slate-400").tooltip("Adventure actions")
                            with gkebab:
                                with ui.menu().classes("bg-slate-900 border border-slate-700 text-white"):
                                    ui.menu_item(
                                        "New Encounter in Adventure",
                                        on_click=lambda gid=g["id"]: open_new_encounter_dialog(
                                            user,
                                            groups,
                                            encounters,
                                            lambda _new_id: _reload(),
                                            default_group_id=gid,
                                        ),
                                    ).props("dense")
                                    ui.menu_item(
                                        "Export Adventure Pack (.json)",
                                        on_click=lambda grp=g: _export_pack(grp),
                                    ).props("dense")
                                    ui.menu_item(
                                        "Rename Adventure",
                                        on_click=lambda grp=g: open_adventure_group_dialog(user, _reload, editing=grp),
                                    ).props("dense")
                                    ui.separator()
                                    ui.menu_item(
                                        "Delete Adventure",
                                        on_click=lambda grp=g, cnt=len(all_members): open_delete_adventure_dialog(
                                            user, grp, cnt, _reload
                                        ),
                                    ).props("dense").classes("text-red-400")

                    drop_col = ui.column().classes("w-full gap-0 min-h-[28px]")
                    for enc in visible_members:
                        _render_encounter_row(enc, drop_col, row_el_map, allow_drag=allow_drag)
                    if not visible_members:
                        ui.label(
                            "No encounters match this filter."
                            if is_filtered
                            else "Empty adventure — drag encounters here or click + to add one."
                        ).classes("text-xs text-gray-500 italic py-1 pl-2")
                    zones.append((drop_col, g["id"]))

            # --- Ungrouped Encounters Card ---
            all_ungrouped = [e for e in encounters if not e["group_id"] or e["group_id"] not in valid_gids]
            vis_ungrouped = [e for e in all_ungrouped if _matches_filter(e)]
            if vis_ungrouped or (not is_filtered and (groups or all_ungrouped)):
                any_shown = True
                with ui.card().classes("w-full p-3 mb-3 border border-gray-800 bg-slate-900/20"):
                    with ui.row().classes("w-full items-center justify-between mb-2"):
                        with ui.row().classes("items-center gap-2"):
                            ui.icon("sports_martial_arts", size="xs").classes("text-gray-400")
                            ui.label("Ungrouped Encounters" if groups else "Saved Encounters").classes(
                                "text-sm font-semibold text-gray-200"
                            )
                            ui.badge(str(len(all_ungrouped)), color="grey-8").classes("text-[10px]")
                        if groups and allow_drag:
                            ui.label("Drag encounters into any Adventure above, or reorder").classes(
                                "text-[11px] text-gray-500"
                            )

                    ind_col = ui.column().classes("w-full gap-0 min-h-[28px]")
                    for enc in vis_ungrouped:
                        _render_encounter_row(enc, ind_col, row_el_map, allow_drag=allow_drag)
                    if not vis_ungrouped:
                        ui.label(
                            "All encounters are organized into Adventures — drag here to ungroup."
                        ).classes("text-xs text-gray-500 italic py-1 pl-2")
                    zones.append((ind_col, None))

            if not any_shown:
                ui.label("No encounters match the current filter.").classes("text-sm text-gray-400 italic py-6")
            elif allow_drag and zones:
                wire_cross_container_sortable(
                    zones,
                    row_el_map,
                    "combat-adventure-groups",
                    _on_drag_encounter,
                    handle_class="enc-drag-handle",
                )

        _list_body()

    with ui.column().classes("page-content"):
        # --- Static Header Row (never torn down on _content.refresh) ---
        with ui.row().classes("w-full items-center justify-between flex-wrap gap-3 mb-4"):
            ui.label("Combat Encounters").classes("text-2xl font-bold text-slate-200")
            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.button(
                    "New Adventure",
                    icon="create_new_folder",
                    on_click=lambda: open_adventure_group_dialog(user, _reload),
                    color=None,
                ).props("outline dense").classes("text-cyan-300")
                ui.button(
                    "Import",
                    icon="upload",
                    on_click=lambda: open_import_combat_dialog(user, state["groups"], _reload),
                    color=None,
                ).props("outline dense").classes("text-slate-300")
                ui.button(
                    "New Encounter",
                    icon="add",
                    on_click=lambda: open_new_encounter_dialog(
                        user,
                        state["groups"],
                        state["encounters"],
                        lambda _new_id: _reload(),
                    ),
                ).props("unelevated dense color=primary")
        _content()

    defer_load(_reload)


# ---------------------------------------------------------------------------
# 2. Focused Combat Tracker Workspace — /combat/{encounter_id}
# ---------------------------------------------------------------------------

@ui.page("/combat/{encounter_id}")
async def combat_workspace_page(encounter_id: str, mode: str | None = None):
    """Focused Setup/Play Combat Tracker workspace for a single saved encounter.

    Opening an existing encounter defaults to Play Mode; newly created or duplicated
    encounters pass `?mode=setup` to open in Setup Mode.
    """
    user = current_user_context()

    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("Combat Tracker — DonjonDocs")

    build_header()
    build_sidebar()

    page_state: dict = {
        "loaded": False,
        "error": None,
        "encounter": None,       # dict from _enc_to_meta
        "group_name": None,      # str | None
        "groups": [],            # list[dict]
        "all_encounters": [],    # list[dict] for Import Keeps / Copy Keeps
        "play_expanded_ids": set(),
        "last_active_slot_id": None,
    }

    def _get_state() -> CombatEncounterState:
        enc = page_state["encounter"]
        return enc["state"] if enc else CombatEncounterState()

    status_updater_ref: dict = {"fn": None}

    def _on_save_status(status: SaveStatus, error: str | None) -> None:
        fn = status_updater_ref.get("fn")
        if callable(fn):
            fn(status, error)
        if status == "error" and error:
            notify_error(error)

    async def _persist_combat_state(payload: CombatEncounterState) -> None:
        async with service_session() as session:
            await save_encounter_state_fast(session, encounter_id, user, payload)

    saver = DebouncedSaver(
        key=f"combat:{encounter_id}",
        persist_fn=_persist_combat_state,
        debounce_seconds=0.4,
        max_wait_seconds=2.0,
        on_status=_on_save_status,
    )
    saver.attach_client(nicegui_context.client)

    async def _reload() -> None:
        await flush_pending_saver(f"combat:{encounter_id}")
        async with service_session() as session:
            try:
                row = await get_encounter(session, encounter_id, user)
            except CombatServiceError as exc:
                page_state["error"] = exc.message
                page_state["loaded"] = True
                _header.refresh()
                _workspace_body.refresh()
                return
            grp_rows = await list_encounter_groups(session, user)
            all_rows = await list_encounters(session, user)

        groups = [_grp_to_meta(g) for g in grp_rows]
        grp_map = {g["id"]: g["name"] for g in groups}
        enc_meta = _enc_to_meta(row)
        was_loaded = page_state["loaded"]
        prev_mode = page_state["encounter"]["state"].mode if page_state["encounter"] else None
        if not was_loaded:
            target_mode = mode if mode in ("setup", "play") else "play"
        else:
            target_mode = prev_mode or enc_meta["state"].mode
        if enc_meta["state"].mode != target_mode:
            enc_meta["state"] = enc_meta["state"].model_copy(update={"mode": target_mode})
        page_state["encounter"] = enc_meta
        page_state["group_name"] = grp_map.get(enc_meta["group_id"]) if enc_meta["group_id"] else None
        page_state["groups"] = groups
        page_state["all_encounters"] = [_enc_to_meta(e) for e in all_rows]
        page_state["error"] = None
        page_state["loaded"] = True
        set_active_dice_system(enc_meta["system_style"])
        _header.refresh()
        _workspace_body.refresh()

    async def _save_state(new_state: CombatEncounterState) -> None:
        enc = page_state["encounter"]
        if enc is None:
            return
        # Optimistic instant UI paint (~0 ms DB wait) + coalesced background single-query UPDATE.
        enc["state"] = new_state
        _workspace_body.refresh()
        saver.schedule(new_state)

    async def _go_back_to_encounters() -> None:
        await saver.flush_now()
        ui.navigate.to("/combat")

    async def _set_mode(new_mode: str, *, sync_header: bool = False) -> None:
        cur = _get_state()
        if cur.mode == new_mode:
            return
        await _save_state(cur.model_copy(update={"mode": new_mode}))
        if sync_header:
            _header.refresh()

    async def _set_system_style(new_style: str) -> None:
        enc = page_state["encounter"]
        if enc is None or enc["system_style"] == new_style:
            return
        enc["system_style"] = new_style
        _workspace_body.refresh()
        await saver.flush_now()
        async with service_session() as session:
            try:
                updated = await update_encounter(
                    session,
                    encounter_id,
                    user,
                    EncounterUpdate(system_style=new_style),
                )
            except CombatServiceError as exc:
                notify_error(exc.message)
                return
        enc["system_style"] = updated.system_style

    @single_flight
    async def _duplicate_full() -> None:
        await saver.flush_now()
        async with service_session() as session:
            try:
                created = await duplicate_encounter(session, encounter_id, user, keeps_only=False)
            except CombatServiceError as exc:
                notify_error(exc.message)
                return
        notify_success(f"Duplicated as '{created.name}'")
        ui.navigate.to(f"/combat/{created.id}?mode=setup")

    async def _open_copy_keeps() -> None:
        enc = page_state["encounter"]
        if enc is None:
            return
        await saver.flush_now()
        open_new_encounter_dialog(
            user,
            page_state["groups"],
            page_state["all_encounters"],
            lambda _new_id: _reload(),
            seed_keeps_from=enc,
        )

    async def _export_this() -> None:
        enc = page_state["encounter"]
        if enc is None:
            return
        await saver.flush_now()
        async with service_session() as session:
            try:
                data = await export_encounter(session, encounter_id, user)
            except CombatServiceError as exc:
                notify_error(exc.message)
                return
        payload = json.dumps(data, indent=2, default=str).encode("utf-8")
        ui.download(payload, filename=f"{export_encounter_filename(enc['name'])}.json")
        notify_success(f"Exported '{enc['name']}'")

    def _open_import_keeps_dialog() -> None:
        enc = page_state["encounter"]
        if enc is None:
            return
        others = [e for e in page_state["all_encounters"] if e["id"] != enc["id"] and e["keep_count"] > 0]
        if not others:
            notify_error("No other encounters with Keep combatants found.")
            return
        opts = {
            e["id"]: f"{e['name']} ({e['keep_count']} keep{'s' if e['keep_count'] != 1 else ''})"
            for e in others
        }
        with ui.context.client.content:
            dlg = ui.dialog()
            dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
        with dlg, ui.card().classes("w-96").style(DIALOG_CARD_STYLE):
            ui.label("Import Keeps from Encounter").classes("text-lg font-bold text-white mb-2")
            src_sel = ui.select(options=opts, value=others[0]["id"], label="Source Encounter").props(
                "dense outlined"
            ).classes("w-full")

            async def _do_import():
                src_enc = next((e for e in others if e["id"] == src_sel.value), None)
                if src_enc is None:
                    dlg.close()
                    return
                updated, added = import_keeps_into(src_enc["state"], _get_state())
                if added == 0:
                    notify_error("All Keeps from that encounter are already present here.")
                    dlg.close()
                    return
                await _save_state(updated)
                notify_success(f"Imported {added} Keep combatant(s) from '{src_enc['name']}'")
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Import Keeps", on_click=_do_import).props("unelevated color=primary")
        dlg.open()

    @ui.refreshable
    def _header():
        enc = page_state["encounter"]
        if not page_state["loaded"] or page_state["error"] or enc is None:
            return
        cur_state: CombatEncounterState = enc["state"]
        ui.page_title(f"{enc['name']} — Combat Tracker")

        # --- Static Encounter Workspace Header (not rebuilt on combat edits) ---
        with ui.row().classes("w-full items-center justify-between flex-wrap gap-3 mb-3"):
            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.button(
                    "Encounters",
                    icon="arrow_back",
                    on_click=_go_back_to_encounters,
                    color=None,
                ).props("flat dense no-caps").classes("text-slate-300 text-xs")
                ui.label(enc["name"]).classes("text-2xl font-bold text-slate-200")
                if page_state["group_name"]:
                    ui.badge(page_state["group_name"], color="cyan-9").props("outline").classes("text-xs")
                ui.button(
                    icon="edit",
                    on_click=lambda: open_rename_encounter_dialog(user, enc, _reload),
                    color=None,
                ).props("flat round dense size=xs").classes("text-slate-400").tooltip("Rename encounter")
                status_updater_ref["fn"] = build_save_status_pill(saver.flush_now)
                if saver.status != "idle":
                    status_updater_ref["fn"](saver.status, saver._last_error)

            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.select(
                    options=[s.value for s in SheetStyle],
                    value=enc["system_style"],
                    label="System",
                    on_change=lambda e: _set_system_style(e.value),
                ).props("dense outlined dark options-dense").classes("w-56")

                ui.toggle(
                    options={"setup": "Setup", "play": "Play"},
                    value=cur_state.mode,
                    on_change=lambda e: _set_mode(e.value),
                ).props("unelevated dense color=grey-9 toggle-color=primary")

                kebab = ui.button(icon="more_vert", color=None).props(
                    "flat round dense size=sm"
                ).classes("text-slate-400").tooltip("Encounter options")
                with kebab:
                    with ui.menu().classes("bg-slate-900 border border-slate-700 text-white"):
                        ui.menu_item(
                            "Copy Keeps Only → New Encounter",
                            on_click=_open_copy_keeps,
                        ).props("dense")
                        ui.menu_item("Duplicate Full Encounter", on_click=_duplicate_full).props("dense")
                        ui.menu_item("Export (.json)", on_click=_export_this).props("dense")

    @ui.refreshable
    def _workspace_body():
        if not page_state["loaded"]:
            with ui.row().classes("w-full justify-center py-12"):
                ui.spinner("dots", size="lg", color="indigo")
            return

        if page_state["error"] or page_state["encounter"] is None:
            with ui.card().classes("w-full max-w-lg mx-auto p-6 text-center mt-8"):
                ui.icon("error_outline", size="lg").classes("text-red-400 mx-auto mb-2")
                ui.label(page_state["error"] or "Encounter not found.").classes("text-slate-200")
                ui.button(
                    "Back to Encounters",
                    icon="arrow_back",
                    on_click=lambda: ui.navigate.to("/combat"),
                ).props("flat color=primary").classes("mt-3")
            return

        enc = page_state["encounter"]
        cur_state: CombatEncounterState = enc["state"]

        if cur_state.mode == "setup":
            render_setup_view(
                encounter_id=enc["id"],
                system_style=enc["system_style"],
                user=user,
                get_state=_get_state,
                save_state=_save_state,
                on_import_keeps=_open_import_keeps_dialog,
            )
        else:
            render_play_view(
                encounter_id=enc["id"],
                system_style=enc["system_style"],
                user=user,
                ui_state=page_state,
                get_state=_get_state,
                save_state=_save_state,
                refresh_view=_workspace_body.refresh,
                on_switch_to_setup=lambda: _set_mode("setup", sync_header=True),
            )

    with ui.column().classes("page-content"):
        _header()
        _workspace_body()

    defer_load(_reload)


# ---------------------------------------------------------------------------
# 3. Standalone System Stat Block Viewer — /combat/statblock/{encounter_id}/{combatant_id}
# ---------------------------------------------------------------------------

@ui.page("/combat/statblock/{encounter_id}/{combatant_id}")
async def combat_statblock_page(encounter_id: str, combatant_id: str):
    """Standalone read-only pop-out viewer for a System Library combatant's stat block."""
    user = current_user_context()

    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("Stat Block — DonjonDocs")

    build_header()
    build_sidebar()

    view_state: dict = {
        "combatant": None,
        "system_style": SheetStyle.DND5E.value,
        "error": None,
        "phb_style": True,
        "columns": 1,
    }

    @ui.refreshable
    def _viewer():
        if view_state["error"]:
            with ui.card().classes("w-full max-w-2xl mx-auto p-6 text-center"):
                ui.icon("error_outline", size="lg").classes("text-red-400 mx-auto mb-2")
                ui.label(view_state["error"]).classes("text-slate-200")
                ui.button(
                    "Back to Encounters",
                    icon="arrow_back",
                    on_click=lambda: ui.navigate.to("/combat"),
                ).props("flat color=primary").classes("mt-3")
            return

        c = view_state["combatant"]
        if c is None:
            with ui.row().classes("w-full justify-center py-12"):
                ui.spinner("dots", size="lg", color="indigo")
            return
        ui.page_title(f"{c.name} — Stat Block")

        with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-3"):
            with ui.row().classes("items-center gap-2"):
                ui.button(
                    "Back to Encounter",
                    icon="arrow_back",
                    on_click=lambda: ui.navigate.to(f"/combat/{encounter_id}"),
                    color=None,
                ).props("flat dense no-caps").classes("text-slate-300 text-xs")
                ui.label(c.name).classes("text-2xl font-bold text-slate-200")

            with ui.row().classes("items-center gap-2"):
                ui.toggle(
                    options={True: "PHB Style", False: "Markdown"},
                    value=view_state["phb_style"],
                    on_change=lambda e: (view_state.__setitem__("phb_style", bool(e.value)), _viewer.refresh()),
                ).props("dense unelevated size=sm")
                if view_state["phb_style"]:
                    ui.toggle(
                        options={1: "1 Col", 2: "2 Col"},
                        value=view_state["columns"],
                        on_change=lambda e: (view_state.__setitem__("columns", int(e.value)), _viewer.refresh()),
                    ).props("dense unelevated size=sm")

                @single_flight
                async def _copy_to_catalog():
                    parsed = parse_stat_block(c.stat_block_md or "")
                    async with service_session() as session:
                        try:
                            created = await create_creature(
                                session,
                                user,
                                CreatureCreate(
                                    name=c.name[:120],
                                    body_md=c.stat_block_md or "",
                                    size=parsed.get("size") or "",
                                    creature_type=parsed.get("creature_type") or "",
                                    challenge_rating=parsed.get("challenge_rating") or "",
                                    habitat="Any",
                                    is_public=False,
                                    columns=view_state["columns"],
                                ),
                            )
                        except Exception as exc:
                            notify_error(f"Could not copy to Creature Catalog: {exc}")
                            return
                    notify_success(f"Saved '{created.name}' to your Creature Catalog")

                ui.button(
                    "Copy to Creature Catalog",
                    icon="library_add",
                    on_click=_copy_to_catalog,
                    color=None,
                ).props("outline dense no-caps").classes("text-cyan-300 text-xs")

        with ui.card().classes("w-full max-w-4xl mx-auto p-4"):
            if view_state["phb_style"]:
                col_cls = "stat-block-2col" if view_state["columns"] == 2 else ""
                with ui.element("div").classes(f"stat-block-render w-full {col_cls}"):
                    render_markdown(c.stat_block_md or "*No stat block text stored.*")
            else:
                render_markdown(c.stat_block_md or "*No stat block text stored.*")

        if is_draw_steel_style(view_state["system_style"]):
            ui.label(DRAW_STEEL_CREATOR_LICENSE_FOOTER).classes(
                "text-[11px] text-gray-500 text-center max-w-4xl mx-auto mt-3"
            )
        elif is_daggerheart_style(view_state["system_style"]):
            ui.label(DAGGERHEART_DPCGL_FOOTER).classes(
                "text-[11px] text-gray-500 text-center max-w-4xl mx-auto mt-3"
            )

    async def _load():
        await flush_pending_saver(f"combat:{encounter_id}")
        async with service_session() as session:
            try:
                enc = await get_encounter(session, encounter_id, user)
            except CombatServiceError as exc:
                view_state["error"] = exc.message
                _viewer.refresh()
                return
        st = CombatEncounterState.model_validate(enc.state_data or {})
        found = next((x for x in st.combatants if x.id == combatant_id), None)
        if found is None or not found.stat_block_md:
            view_state["error"] = "Stat block not found in this encounter."
            _viewer.refresh()
            return
        view_state["combatant"] = found
        view_state["system_style"] = enc.system_style
        use_dark_md = (
            is_sra2_style(enc.system_style)
            or is_draw_steel_style(enc.system_style)
            or is_daggerheart_style(enc.system_style)
            or ("wound threshold" in found.stat_block_md.lower())
        )
        view_state["phb_style"] = not use_dark_md
        _viewer.refresh()

    with ui.column().classes("page-content"):
        _viewer()

    defer_load(_load)
