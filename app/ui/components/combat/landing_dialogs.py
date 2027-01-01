"""
AI Helper Docstring
Purpose: Modal dialogs for the Combat Encounters & Adventures landing page (`/combat`) and encounter workspace (`/combat/{id}`): New/Rename Adventure Group, New Encounter (with optional seed Keeps), Rename Encounter, Move Encounter to Adventure, Delete Adventure / Encounter confirmations, and unified JSON Import (accepting both single encounters and Adventure Packs).
Interactions:
- `app.services.combat_service`: async CRUD, duplicate, import, and RBAC.
- `app.services.combat_io`: `MAX_IMPORT_BYTES` upload size guard.
- `app.ui.pages.combat`: sole caller.
"""

from __future__ import annotations

import json
import logging
from typing import Awaitable, Callable

from nicegui import ui

from app.rule_systems import SheetStyle
from app.schemas.combat import (
    EncounterCreate,
    EncounterGroupCreate,
    EncounterGroupUpdate,
    EncounterUpdate,
)
from app.services.combat_io import MAX_IMPORT_BYTES
from app.services.combat_service import (
    CombatServiceError,
    create_encounter,
    create_encounter_group,
    delete_encounter,
    delete_encounter_group,
    duplicate_encounter,
    import_combat_payload,
    move_and_reorder_encounters,
    update_encounter,
    update_encounter_group,
)
from app.services.session import service_session
from app.ui.async_helpers import single_flight
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success

logger = logging.getLogger(__name__)

ReloadFn = Callable[[], Awaitable[None]]


def _modal_dialog() -> ui.dialog:
    """Mount dialog directly on `client.content` so parent `@ui.refreshable` redraws never detach it."""
    with ui.context.client.content:
        dlg = ui.dialog()
        dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
    return dlg


def open_adventure_group_dialog(
    user,
    on_saved: ReloadFn,
    *,
    editing: dict | None = None,
) -> None:
    """Create or rename an Adventure / Encounter Group."""
    dlg = _modal_dialog()
    with dlg, ui.card().classes("w-96").style(DIALOG_CARD_STYLE):
        ui.label("Rename Adventure" if editing else "New Adventure / Group").classes(
            "text-lg font-bold text-white mb-2"
        )
        nm_in = ui.input(
            "Adventure Name",
            value=editing["name"] if editing else "",
            placeholder="e.g. Death House, Seattle Run #1…",
        ).props("dense outlined autofocus").classes("w-full")

        @single_flight
        async def _save():
            nm = (nm_in.value or "").strip()
            if not nm:
                notify_error("Adventure name is required.")
                return
            async with service_session() as session:
                try:
                    if editing is not None:
                        await update_encounter_group(
                            session,
                            editing["id"],
                            user,
                            EncounterGroupUpdate(name=nm),
                        )
                        notify_success(f"Renamed adventure to '{nm}'")
                    else:
                        await create_encounter_group(
                            session,
                            user,
                            EncounterGroupCreate(name=nm),
                        )
                        notify_success(f"Created adventure '{nm}'")
                except CombatServiceError as exc:
                    notify_error(exc.message)
                    return
            dlg.close()
            await on_saved()

        nm_in.on("keydown.enter", _save)
        with ui.row().classes("w-full justify-end gap-2 mt-4"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
            ui.button("Save" if editing else "Create", on_click=_save).props("unelevated color=primary")
    dlg.open()


def open_delete_adventure_dialog(
    user,
    group: dict,
    encounter_count: int,
    on_deleted: ReloadFn,
) -> None:
    """Confirm deleting an Adventure Group (default: keep encounters as Ungrouped)."""
    dlg = _modal_dialog()
    with dlg, ui.card().classes("w-96").style(DIALOG_CARD_STYLE):
        ui.label("Delete Adventure").classes("text-lg font-bold text-red-400 mb-2")
        if encounter_count > 0:
            ui.label(
                f"Delete adventure '{group['name']}'? Its {encounter_count} encounter(s) will be moved "
                "to Ungrouped unless you check the option below."
            ).classes("text-sm text-slate-200")
            del_children = ui.checkbox(
                f"Also permanently delete all {encounter_count} encounter(s) in this adventure",
                value=False,
            ).props("dense color=red").classes("mt-2 text-xs text-red-300")
        else:
            ui.label(f"Delete empty adventure '{group['name']}'?").classes("text-sm text-slate-200")
            del_children = None

        async def _confirm():
            wipe = bool(del_children.value) if del_children is not None else False
            async with service_session() as session:
                try:
                    await delete_encounter_group(session, group["id"], user, delete_encounters=wipe)
                except CombatServiceError as exc:
                    notify_error(exc.message)
                    return
            notify_success(f"Deleted adventure '{group['name']}'")
            dlg.close()
            await on_deleted()

        with ui.row().classes("w-full justify-end gap-2 mt-4"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
            ui.button("Delete", icon="delete_forever", on_click=_confirm).props("unelevated color=negative")
    dlg.open()


def open_new_encounter_dialog(
    user,
    groups: list[dict],
    encounters: list[dict],
    on_created: Callable[[str], Awaitable[None]],
    *,
    default_group_id: str | None = None,
    seed_keeps_from: dict | None = None,
) -> None:
    """Create a new encounter (blank or seeded with Keeps from an existing encounter)."""
    is_copy_keeps = seed_keeps_from is not None
    default_style = seed_keeps_from["system_style"] if seed_keeps_from else SheetStyle.DND5E.value
    default_name = f"{seed_keeps_from['name']} — Next Fight" if seed_keeps_from else ""
    init_gid = (
        default_group_id
        if default_group_id is not None
        else (seed_keeps_from["group_id"] if seed_keeps_from else None)
    )

    group_opts: dict[str, str] = {"": "Ungrouped"}
    for g in groups:
        group_opts[g["id"]] = g["name"]

    keeps_sources: dict[str, str] = {"": "None (start blank)"}
    for e in encounters:
        if e["keep_count"] > 0:
            keeps_sources[e["id"]] = f"{e['name']} ({e['keep_count']} keep{'s' if e['keep_count'] != 1 else ''})"

    dlg = _modal_dialog()
    with dlg, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE):
        ui.label("Copy Keeps to New Encounter" if is_copy_keeps else "New Combat Encounter").classes(
            "text-lg font-bold text-white mb-2"
        )
        nm_in = ui.input(
            "Encounter Name",
            value=default_name,
            placeholder="e.g. Gatehouse Ambush, Boss Phase 2…",
        ).props("dense outlined autofocus").classes("w-full")

        grp_in = ui.select(
            options=group_opts,
            value=init_gid if (init_gid and init_gid in group_opts) else "",
            label="Adventure / Group",
        ).props("dense outlined").classes("w-full mt-2")

        seed_in = None
        if not is_copy_keeps and len(keeps_sources) > 1:
            seed_in = ui.select(
                options=keeps_sources,
                value="",
                label="Seed Keep PCs / Party from (optional)",
            ).props("dense outlined").classes("w-full mt-2")

        sys_in = ui.select(
            options=[s.value for s in SheetStyle],
            value=default_style,
            label="Rule System",
        ).props("dense outlined").classes("w-full mt-2")
        if is_copy_keeps:
            sys_in.set_visibility(False)

        open_after_cb = ui.checkbox("Open encounter immediately", value=True).props("dense").classes(
            "mt-2 text-xs text-gray-300"
        )

        @single_flight
        async def _create():
            nm = (nm_in.value or "").strip() or "New Encounter"
            dest_gid = grp_in.value or None
            source_id = seed_keeps_from["id"] if is_copy_keeps else (seed_in.value if seed_in else "")
            async with service_session() as session:
                try:
                    if source_id:
                        created = await duplicate_encounter(
                            session,
                            source_id,
                            user,
                            keeps_only=True,
                            new_name=nm,
                            target_group_id=dest_gid,
                        )
                    else:
                        created = await create_encounter(
                            session,
                            user,
                            EncounterCreate(
                                name=nm,
                                system_style=sys_in.value or SheetStyle.DND5E.value,
                                group_id=dest_gid,
                            ),
                        )
                except CombatServiceError as exc:
                    notify_error(exc.message)
                    return
            notify_success(f"Created '{created.name}'")
            should_open = bool(open_after_cb.value)
            dlg.close()
            if should_open:
                ui.navigate.to(f"/combat/{created.id}?mode=setup")
            else:
                await on_created(created.id)

        nm_in.on("keydown.enter", _create)
        with ui.row().classes("w-full justify-end gap-2 mt-4"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
            ui.button("Create", on_click=_create).props("unelevated color=primary")
    dlg.open()


def open_rename_encounter_dialog(
    user,
    encounter: dict,
    on_saved: ReloadFn,
) -> None:
    """Rename a saved encounter."""
    dlg = _modal_dialog()
    with dlg, ui.card().classes("w-80").style(DIALOG_CARD_STYLE):
        ui.label("Rename Encounter").classes("text-lg font-bold text-white mb-2")
        nm_in = ui.input("Name", value=encounter["name"]).props("dense outlined autofocus").classes("w-full")

        @single_flight
        async def _save():
            nm = (nm_in.value or "").strip()
            if not nm:
                notify_error("Name cannot be empty.")
                return
            async with service_session() as session:
                try:
                    await update_encounter(session, encounter["id"], user, EncounterUpdate(name=nm))
                except CombatServiceError as exc:
                    notify_error(exc.message)
                    return
            notify_success(f"Renamed to '{nm}'")
            dlg.close()
            await on_saved()

        nm_in.on("keydown.enter", _save)
        with ui.row().classes("w-full justify-end gap-2 mt-3"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
            ui.button("Save", on_click=_save).props("unelevated color=primary")
    dlg.open()


def open_move_encounter_dialog(
    user,
    encounter: dict,
    groups: list[dict],
    on_moved: ReloadFn,
) -> None:
    """Fallback dialog to assign an encounter to an Adventure Group or Ungrouped."""
    group_opts: dict[str, str] = {"": "Ungrouped"}
    for g in groups:
        group_opts[g["id"]] = g["name"]

    dlg = _modal_dialog()
    with dlg, ui.card().classes("w-80").style(DIALOG_CARD_STYLE):
        ui.label(f"Move '{encounter['name']}'").classes("text-base font-bold text-white mb-2")
        grp_in = ui.select(
            options=group_opts,
            value=encounter["group_id"] or "",
            label="Destination Adventure",
        ).props("dense outlined").classes("w-full")

        async def _move():
            dest = grp_in.value or None
            async with service_session() as session:
                try:
                    await move_and_reorder_encounters(session, user, encounter["id"], dest)
                except CombatServiceError as exc:
                    notify_error(exc.message)
                    return
            dest_label = group_opts.get(dest or "", "Ungrouped")
            notify_success(f"Moved '{encounter['name']}' to {dest_label}")
            dlg.close()
            await on_moved()

        with ui.row().classes("w-full justify-end gap-2 mt-4"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
            ui.button("Move", on_click=_move).props("unelevated color=primary")
    dlg.open()


def open_delete_encounter_dialog(
    user,
    encounter: dict,
    on_deleted: ReloadFn,
) -> None:
    """Confirm permanently deleting a saved encounter."""
    dlg = _modal_dialog()
    with dlg, ui.card().classes("w-80").style(DIALOG_CARD_STYLE):
        ui.label("Delete Encounter").classes("text-lg font-bold text-red-400 mb-2")
        ui.label(f"Permanently delete '{encounter['name']}'?").classes("text-sm text-slate-200")

        async def _confirm():
            async with service_session() as session:
                try:
                    await delete_encounter(session, encounter["id"], user)
                except CombatServiceError as exc:
                    notify_error(exc.message)
                    return
            notify_success(f"Deleted '{encounter['name']}'")
            dlg.close()
            await on_deleted()

        with ui.row().classes("w-full justify-end gap-2 mt-4"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
            ui.button("Delete", icon="delete_forever", on_click=_confirm).props("unelevated color=negative")
    dlg.open()


def open_import_combat_dialog(
    user,
    groups: list[dict],
    on_imported: ReloadFn,
) -> None:
    """Upload a DonjonDocs single-encounter (.encounter.json) or Adventure Pack (.adventure.json) file."""
    group_opts: dict[str, str] = {"": "Ungrouped"}
    for g in groups:
        group_opts[g["id"]] = g["name"]

    dlg = _modal_dialog()
    with dlg, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE):
        ui.label("Import Encounter / Adventure Pack").classes("text-lg font-bold text-white mb-1")
        ui.label(
            "Upload a .json file exported from DonjonDocs. Single encounters are placed in the "
            "selected Adventure below; Adventure Packs automatically create a new Adventure group."
        ).classes("text-xs text-gray-400 mb-3")

        dest_in = ui.select(
            options=group_opts,
            value="",
            label="Destination for single-encounter imports",
        ).props("dense outlined").classes("w-full mb-3")

        async def _handle_upload(e):
            if e.file.size() > MAX_IMPORT_BYTES:
                notify_error(f"Import file exceeds {MAX_IMPORT_BYTES // (1024 * 1024)} MB limit.")
                return
            try:
                envelope = await e.file.json()
            except (json.JSONDecodeError, UnicodeDecodeError):
                notify_error("Invalid JSON file.")
                return

            dest_gid = dest_in.value or None
            async with service_session() as session:
                try:
                    grp, created = await import_combat_payload(
                        session,
                        user,
                        envelope,
                        target_group_id=dest_gid,
                    )
                except CombatServiceError as exc:
                    notify_error(exc.message)
                    return
                except Exception:
                    logger.exception("combat import failed")
                    notify_error("Combat import failed validation. Is this a valid export?")
                    return

            if grp is not None:
                notify_success(f"Imported adventure '{grp.name}' ({len(created)} encounter{'s' if len(created) != 1 else ''})")
            else:
                notify_success(f"Imported '{created[0].name}'")
            dlg.close()
            await on_imported()

        ui.upload(
            on_upload=_handle_upload,
            max_file_size=MAX_IMPORT_BYTES,
            auto_upload=True,
        ).props("flat accept='.json' add-icon='upload_file'").classes("w-full")

        with ui.row().classes("w-full justify-end mt-3"):
            ui.button("Close", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
    dlg.open()
