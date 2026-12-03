"""
AI Helper Docstring
Purpose: NiceGUI pages for the Combat Tracker & Encounter Builder (`/combat`) and the standalone System Stat Block pop-out viewer (`/combat/statblock/{encounter_id}/{combatant_id}`). Manages encounter selection, New Blank / Copy Keeps Only / Duplicate Full / Import Keeps / Rename / Delete, system style switching, Setup vs Play mode toggling, and persistence via `combat_service`.
Interactions:
- `app.services.combat_service`: async CRUD, RBAC, duplicate (full & keeps-only).
- `app.services.combat_engine`: `import_keeps_into`.
- `app.ui.components.combat.{setup_view, play_view}`: mode-specific workspaces.
"""

from __future__ import annotations

import asyncio

from nicegui import ui

from app.rule_systems import SheetStyle
from app.schemas.combat import CombatEncounterState, EncounterCreate, EncounterUpdate
from app.schemas.creature import CreatureCreate
from app.services.combat_conditions import is_sra2_style
from app.services.combat_engine import import_keeps_into
from app.services.combat_service import (
    CombatServiceError,
    create_encounter,
    delete_encounter,
    duplicate_encounter,
    ensure_default_encounter,
    get_encounter,
    list_encounters,
    update_encounter,
)
from app.services.creature_parser import parse_stat_block
from app.services.creature_service import create_creature
from app.services.session import service_session
from app.ui.async_helpers import defer_load
from app.ui.auth import current_user_context
from app.ui.components.combat.play_view import render_play_view
from app.ui.components.combat.setup_view import render_setup_view
from app.ui.components.header import build_header
from app.ui.components.sheet.helpers import render_markdown
from app.ui.components.sidebar import build_sidebar
from app.ui.theme import DIALOG_CARD_STYLE, apply_global_styles, notify_error, notify_success


def _row_to_meta(row) -> dict:
    st = CombatEncounterState.model_validate(row.state_data or {})
    return {
        "id": row.id,
        "name": row.name,
        "system_style": row.system_style,
        "state": st,
    }


@ui.page("/combat")
async def combat_tracker_page():
    """Main Combat Tracker & Encounter Builder workspace."""
    user = current_user_context()

    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("Combat Tracker — DonjonDocs")

    build_header()
    build_sidebar()

    page_state: dict = {
        "loaded": False,
        "encounters": [],      # list[_row_to_meta]
        "active_id": None,     # str
        "play_expanded_ids": set(),
        "last_active_slot_id": None,
    }

    def _active_enc() -> dict | None:
        aid = page_state["active_id"]
        return next((e for e in page_state["encounters"] if e["id"] == aid), None)

    def _get_state() -> CombatEncounterState:
        enc = _active_enc()
        return enc["state"] if enc is not None else CombatEncounterState()

    async def _reload_all(*, select_id: str | None = None) -> None:
        async with service_session() as session:
            rows = await list_encounters(session, user)
            if not rows:
                first = await ensure_default_encounter(session, user)
                rows = [first]
        page_state["encounters"] = [_row_to_meta(r) for r in rows]
        ids = [e["id"] for e in page_state["encounters"]]
        if select_id and select_id in ids:
            page_state["active_id"] = select_id
        elif page_state["active_id"] not in ids:
            page_state["active_id"] = ids[0]
        page_state["loaded"] = True
        _workspace.refresh()

    save_lock = asyncio.Lock()

    async def _save_state(new_state: CombatEncounterState) -> None:
        enc = _active_enc()
        if enc is None:
            return
        target_enc_id = enc["id"]
        # Update in-memory state immediately so rapid clicks (toggling multiple
        # conditions, stepping durations, checking wound boxes) never read stale state.
        enc["state"] = new_state
        async with save_lock:
            latest_state = enc["state"]
            async with service_session() as session:
                try:
                    updated = await update_encounter(
                        session,
                        target_enc_id,
                        user,
                        EncounterUpdate(state_data=latest_state),
                    )
                except CombatServiceError as exc:
                    notify_error(exc.message)
                    return
            if enc["state"] is latest_state:
                enc["state"] = CombatEncounterState.model_validate(updated.state_data or {})
                _workspace.refresh()

    async def _switch_encounter(new_id: str) -> None:
        if not new_id or new_id == page_state["active_id"]:
            return
        page_state["active_id"] = new_id
        page_state["play_expanded_ids"] = set()
        page_state["last_active_slot_id"] = None
        _workspace.refresh()

    async def _set_mode(new_mode: str) -> None:
        cur = _get_state()
        if cur.mode == new_mode:
            return
        await _save_state(cur.model_copy(update={"mode": new_mode}))

    async def _set_system_style(new_style: str) -> None:
        enc = _active_enc()
        if enc is None or enc["system_style"] == new_style:
            return
        async with service_session() as session:
            try:
                updated = await update_encounter(
                    session,
                    enc["id"],
                    user,
                    EncounterUpdate(system_style=new_style),
                )
            except CombatServiceError as exc:
                notify_error(exc.message)
                return
        enc["system_style"] = updated.system_style
        _workspace.refresh()

    def _open_new_encounter_dialog(*, keeps_only: bool = False) -> None:
        cur_enc = _active_enc()
        default_style = cur_enc["system_style"] if cur_enc else SheetStyle.DND5E.value
        title = "Copy Keeps to New Encounter" if keeps_only else "New Blank Encounter"
        default_name = f"{cur_enc['name']} — Next Fight" if (keeps_only and cur_enc) else ""

        with ui.dialog() as dlg, ui.card().classes("w-96").style(DIALOG_CARD_STYLE):
            ui.label(title).classes("text-lg font-bold text-white mb-2")
            nm_in = ui.input(
                "Encounter Name",
                value=default_name,
                placeholder="e.g. Goblin Ambush, Corp Lobby…",
            ).props("dense outlined autofocus").classes("w-full")
            style_in = ui.select(
                options=[s.value for s in SheetStyle],
                value=default_style,
                label="Rule System",
            ).props("dense outlined").classes("w-full mt-2")

            async def _confirm():
                nm = (nm_in.value or "").strip() or "New Encounter"
                async with service_session() as session:
                    try:
                        if keeps_only and cur_enc is not None:
                            created = await duplicate_encounter(
                                session,
                                cur_enc["id"],
                                user,
                                keeps_only=True,
                                new_name=nm,
                            )
                            if created.system_style != style_in.value:
                                created = await update_encounter(
                                    session,
                                    created.id,
                                    user,
                                    EncounterUpdate(system_style=style_in.value),
                                )
                        else:
                            created = await create_encounter(
                                session,
                                user,
                                EncounterCreate(name=nm, system_style=style_in.value),
                            )
                    except CombatServiceError as exc:
                        notify_error(exc.message)
                        return
                notify_success(f"Created encounter {created.name!r}")
                dlg.close()
                await _reload_all(select_id=created.id)

            nm_in.on("keydown.enter", _confirm)
            with ui.row().classes("w-full justify-end gap-2 mt-3"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Create", on_click=_confirm).props("unelevated color=primary")
        dlg.open()

    async def _duplicate_full() -> None:
        cur_enc = _active_enc()
        if cur_enc is None:
            return
        async with service_session() as session:
            created = await duplicate_encounter(session, cur_enc["id"], user, keeps_only=False)
        notify_success(f"Duplicated encounter as {created.name!r}")
        await _reload_all(select_id=created.id)

    def _open_import_keeps_dialog() -> None:
        cur_enc = _active_enc()
        others = [e for e in page_state["encounters"] if cur_enc and e["id"] != cur_enc["id"]]
        if not others:
            notify_error("No other saved encounters to import Keeps from.")
            return
        opts = {e["id"]: f"{e['name']} ({sum(1 for c in e['state'].combatants if c.keep)} keeps)" for e in others}
        with ui.dialog() as dlg, ui.card().classes("w-96").style(DIALOG_CARD_STYLE):
            ui.label("Import Keeps from Another Encounter").classes("text-lg font-bold text-white mb-2")
            src_sel = ui.select(options=opts, value=others[0]["id"], label="Source Encounter").props(
                "dense outlined"
            ).classes("w-full")

            async def _do_import():
                src_enc = next((e for e in others if e["id"] == src_sel.value), None)
                if src_enc is None:
                    dlg.close()
                    return
                updated_state, added = import_keeps_into(src_enc["state"], _get_state())
                if added == 0:
                    notify_error("No new Keep combatants found to import.")
                    dlg.close()
                    return
                await _save_state(updated_state)
                notify_success(f"Imported {added} Keep combatant(s)")
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-3"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Import Keeps", on_click=_do_import).props("unelevated color=primary")
        dlg.open()

    def _open_rename_dialog() -> None:
        cur_enc = _active_enc()
        if cur_enc is None:
            return
        with ui.dialog() as dlg, ui.card().classes("w-80").style(DIALOG_CARD_STYLE):
            ui.label("Rename Encounter").classes("text-lg font-bold text-white mb-2")
            nm_in = ui.input("Name", value=cur_enc["name"]).props("dense outlined autofocus").classes("w-full")

            async def _apply():
                nm = (nm_in.value or "").strip()
                if not nm:
                    notify_error("Name is required.")
                    return
                async with service_session() as session:
                    updated = await update_encounter(session, cur_enc["id"], user, EncounterUpdate(name=nm))
                cur_enc["name"] = updated.name
                dlg.close()
                _workspace.refresh()

            nm_in.on("keydown.enter", _apply)
            with ui.row().classes("w-full justify-end gap-2 mt-3"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Save", on_click=_apply).props("unelevated color=primary")
        dlg.open()

    def _confirm_delete_encounter() -> None:
        cur_enc = _active_enc()
        if cur_enc is None:
            return
        with ui.dialog() as dlg, ui.card().classes("w-80").style(DIALOG_CARD_STYLE):
            ui.label("Delete Encounter").classes("text-lg font-semibold text-red-500 mb-2")
            ui.label(f"Permanently delete {cur_enc['name']!r}?").classes("text-slate-200 text-sm")

            async def _do_delete():
                async with service_session() as session:
                    await delete_encounter(session, cur_enc["id"], user)
                notify_success(f"Deleted {cur_enc['name']!r}")
                dlg.close()
                page_state["active_id"] = None
                await _reload_all()

            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Delete", icon="delete_forever", on_click=_do_delete).props("unelevated color=negative")
        dlg.open()

    @ui.refreshable
    def _workspace():
        if not page_state["loaded"]:
            with ui.row().classes("w-full justify-center py-12"):
                ui.spinner("dots", size="lg", color="indigo")
            return

        enc = _active_enc()
        if enc is None:
            return
        cur_state: CombatEncounterState = enc["state"]

        # --- Top Encounter Builder & Mode Bar ---
        with ui.row().classes("w-full items-center justify-between flex-wrap gap-3 mb-3"):
            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.label("Combat Tracker").classes("text-2xl font-bold text-slate-200")
                enc_options = {
                    e["id"]: f"{e['name']} ({len(e['state'].combatants)})"
                    for e in page_state["encounters"]
                }
                ui.select(
                    options=enc_options,
                    value=enc["id"],
                    label="Encounter",
                    on_change=lambda e: _switch_encounter(e.value),
                ).props("dense outlined dark options-dense").classes("min-w-[220px]")

                # Encounter actions menu (New Blank, Copy Keeps Only, Duplicate Full, Import Keeps, Rename, Delete)
                enc_menu_btn = ui.button("Encounters", icon="folder_open", color=None).props(
                    "outline dense no-caps"
                ).classes("text-slate-300 text-xs")
                with enc_menu_btn, ui.menu().classes("bg-slate-900 border border-slate-700 text-white"):
                    ui.menu_item("New Blank Encounter", on_click=lambda: _open_new_encounter_dialog(keeps_only=False)).props("dense")
                    ui.menu_item("Copy Keeps Only → New Encounter", on_click=lambda: _open_new_encounter_dialog(keeps_only=True)).props("dense")
                    ui.menu_item("Duplicate Full Encounter", on_click=_duplicate_full).props("dense")
                    if len(page_state["encounters"]) > 1:
                        ui.menu_item("Import Keeps from…", on_click=_open_import_keeps_dialog).props("dense")
                    ui.separator()
                    ui.menu_item("Rename Encounter", on_click=_open_rename_dialog).props("dense")
                    ui.menu_item("Delete Encounter", on_click=_confirm_delete_encounter).props("dense").classes("text-red-400")

            with ui.row().classes("items-center gap-3 flex-wrap"):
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

        if cur_state.mode == "setup":
            render_setup_view(
                encounter_id=enc["id"],
                system_style=enc["system_style"],
                user=user,
                get_state=_get_state,
                save_state=_save_state,
            )
        else:
            render_play_view(
                encounter_id=enc["id"],
                system_style=enc["system_style"],
                user=user,
                ui_state=page_state,
                get_state=_get_state,
                save_state=_save_state,
                refresh_view=_workspace.refresh,
            )

    with ui.column().classes("page-content"):
        _workspace()

    defer_load(_reload_all)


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
            with ui.card().classes("w-full max-w-2xl mx-auto mt-6 p-6"):
                ui.label(view_state["error"]).classes("text-red-400 text-base font-semibold")
                ui.button(
                    "Back to Combat Tracker",
                    icon="arrow_back",
                    on_click=lambda: ui.navigate.to("/combat"),
                ).props("flat").classes("text-indigo-400 mt-3")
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
                    icon="arrow_back",
                    on_click=lambda: ui.navigate.to("/combat"),
                    color=None,
                ).props("flat round dense").classes("text-slate-400").tooltip("Back to Combat Tracker")
                ui.label(c.name).classes("text-2xl font-bold text-slate-200")
                ui.badge(view_state["system_style"], color="indigo-9").props("outline")

            with ui.row().classes("items-center gap-2"):
                async def _copy_to_catalog():
                    parsed = parse_stat_block(c.stat_block_md or "")
                    async with service_session() as session:
                        created = await create_creature(
                            session,
                            CreatureCreate(
                                name=c.name,
                                body_md=c.stat_block_md or "",
                                creature_type=parsed.get("creature_type", ""),
                                size=parsed.get("size", ""),
                                challenge_rating=parsed.get("challenge_rating", ""),
                                habitat="Any",
                                is_public=False,
                                columns=1,
                            ),
                            user,
                        )
                    notify_success(f"Saved {created.name!r} to Creature Catalog")

                ui.button("Copy to Creature Catalog", icon="bookmark_add", on_click=_copy_to_catalog, color=None).props(
                    "outline dense no-caps"
                ).classes("text-emerald-300 text-xs")

                ui.switch(
                    "PHB style",
                    value=view_state["phb_style"],
                    on_change=lambda e: (view_state.__setitem__("phb_style", bool(e.value)), _viewer.refresh()),
                ).props("dense")
                if view_state["phb_style"]:
                    ui.toggle(
                        options={1: "1 Col", 2: "2 Col"},
                        value=view_state["columns"],
                        on_change=lambda e: (view_state.__setitem__("columns", int(e.value or 1)), _viewer.refresh()),
                    ).props("dense unelevated size=sm")

        with ui.card().classes("w-full"):
            body = (c.stat_block_md or "").strip()
            if not body:
                ui.label("(no stat block stored for this combatant)").classes("text-gray-500 italic p-4")
            elif view_state["phb_style"]:
                cls = "phb phb-cols-2" if view_state["columns"] == 2 else "phb"
                render_markdown(body, classes=f"w-full px-2 py-1 {cls}")
            else:
                render_markdown(body, classes="w-full px-4 py-3 text-gray-200")

    with ui.column().classes("page-content"):
        _viewer()

    async def _load_cb():
        async with service_session() as session:
            try:
                row = await get_encounter(session, encounter_id, user)
            except CombatServiceError as exc:
                view_state["error"] = exc.message
                _viewer.refresh()
                return
        st = CombatEncounterState.model_validate(row.state_data or {})
        found = next((x for x in st.combatants if x.id == combatant_id), None)
        if found is None:
            view_state["error"] = "Combatant not found in this encounter."
            _viewer.refresh()
            return
        view_state["combatant"] = found
        view_state["system_style"] = row.system_style
        view_state["phb_style"] = not is_sra2_style(row.system_style) and (
            "wound threshold" not in (found.stat_block_md or "").lower()
        )
        _viewer.refresh()

    defer_load(_load_cb)
